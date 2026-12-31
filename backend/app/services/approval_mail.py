"""Post approval by email.

Every post waits for approval before it can go live. The organisation's approvers (Company
Profile → Post approver emails) get one email for each posting day, with all of that day's posts
and a signed link to a review page where they approve or reject each one. Opening the link never
changes anything (mail scanners open links); only the buttons on the page do.

After each publishing round the approvers get one results email: what went live, what failed
and which posts missed their slot because nobody approved them in time.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import html
import json
import logging
import re
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.config import settings
from app.models.models import SocialEmail, SocialPost, SocialSchedule
from app.services.org_settings import load_org

logger = logging.getLogger("approval_mail")

WAITING = "awaiting_approval"
REJECTED = "rejected"
MISSED = "approval_missed"
APPROVED_STATES = ("approved", "scheduled")
WRITING_STATES = ("queued", "writing", "imaging")

# A post's email goes out once it has not changed for this long, so a post being edited is not sent after every save.
QUIET_WAIT_S = 120
# ...unless it is due soon.
URGENT_MS = 30 * 60 * 1000
# A day's email waits for the rest of that day's posts to be written, but not longer than this.
DAY_WAIT_S = 20 * 60
# Publishing waits for these emails, so a big plan is spread over several rounds, soonest day first.
MAX_DAYS_PER_ROUND = 10
# A slot counts as missed once it is this far in the past without approval.
MISSED_GRACE_MS = 10 * 60 * 1000
LINK_TTL_S = 30 * 24 * 3600

from app.services.social_publisher import TITLES as CHANNEL_TITLES  # noqa: E402

# post id -> when it last became ready for review or changed (in memory; after a restart
# posts simply wait one more QUIET_WAIT_S).
_changed_at: Dict[str, float] = {}


def note_change(post_id: str) -> None:
    _changed_at[post_id] = time.time()


# ── Signed links ────────────────────────────────────────────────────────────

def _key() -> bytes:
    return hashlib.sha256(("post-approval-links:" + (settings.SECRET_KEY or "")).encode("utf-8")).digest()


def sign(payload: Dict[str, Any]) -> str:
    body = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode("utf-8")).decode("ascii").rstrip("=")
    mac = hmac.new(_key(), body.encode("ascii"), hashlib.sha256).hexdigest()[:32]
    return f"{body}.{mac}"


def verify(token: str) -> Optional[Dict[str, Any]]:
    try:
        body, mac = str(token or "").strip().rsplit(".", 1)
        want = hmac.new(_key(), body.encode("ascii"), hashlib.sha256).hexdigest()[:32]
        if not hmac.compare_digest(mac, want):
            return None
        data = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        if not isinstance(data, dict) or float(data.get("x") or 0) < time.time():
            return None
        return data
    except Exception:
        return None


# ── Helpers ─────────────────────────────────────────────────────────────────

# A held approval email goes out at the latest this long before the post's slot, so approvers have time to answer.
LATEST_MAIL_BEFORE_MS = 60 * 60 * 1000
_HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def clean_mail_rule(raw: Any, tz: str) -> Optional[Dict[str, Any]]:
    """When the approval email for a post should go out, as the person asked for it:
    {"at": "2026-12-28 09:00"} (a moment), {"daysBefore": 2, "time": "09:00"} or {"hoursBefore": 3}.
    Stored as {"atMs"}, {"daysBefore", "time"} or {"hoursBefore"}; None means as soon as the post is written."""
    if not isinstance(raw, dict) or not raw:
        return None
    from app.services.org_settings import org_instant_ms

    if raw.get("atMs"):
        try:
            return {"atMs": float(raw["atMs"])}
        except (TypeError, ValueError):
            return None
    at = str(raw.get("at") or "").strip().replace("T", " ")
    if at:
        day, _, clock = at.partition(" ")
        ms = org_instant_ms(day[:10], clock[:5] if _HHMM.match(clock[:5]) else "09:00", tz)
        return {"atMs": ms} if ms else None
    try:
        if raw.get("daysBefore") is not None:
            days = max(0, min(60, int(raw["daysBefore"])))
            clock = str(raw.get("time") or "").strip()[:5]
            return {"daysBefore": days, **({"time": clock} if _HHMM.match(clock) else {})}
        if raw.get("hoursBefore") is not None:
            return {"hoursBefore": max(0.0, min(24.0 * 60, float(raw["hoursBefore"])))}
    except (TypeError, ValueError):
        return None
    return None


def mail_at_ms(post: SocialPost, due_ms: float, tz: str) -> Optional[float]:
    """When this post's approval email may go out; None = now. Never later than LATEST_MAIL_BEFORE_MS before the slot."""
    rule = getattr(post, "approval_mail", None)
    if not isinstance(rule, dict) or not rule or getattr(post, "asap", False):
        return None
    at: Optional[float] = None
    if rule.get("atMs"):
        at = float(rule["atMs"])
    elif due_ms and rule.get("hoursBefore") is not None:
        at = due_ms - float(rule["hoursBefore"]) * 3600 * 1000
    elif due_ms and rule.get("daysBefore") is not None:
        import zoneinfo
        from datetime import timedelta

        from app.services.org_settings import org_instant_ms

        local = datetime.fromtimestamp(due_ms / 1000.0, zoneinfo.ZoneInfo(tz))
        day = (local - timedelta(days=int(rule["daysBefore"]))).strftime("%Y-%m-%d")
        at = org_instant_ms(day, rule.get("time") or local.strftime("%H:%M"), tz)
    if not at:
        return None
    if due_ms:
        at = min(at, due_ms - LATEST_MAIL_BEFORE_MS)
    return at


def needs_review(post: SocialPost) -> bool:
    return (
        post.status == WAITING
        and not post.approval_requested_at
        and post.gen_state not in WRITING_STATES
        and bool((post.copy or "").strip())
    )


def _channel(post: SocialPost) -> str:
    ch = (post.channels or ["linkedin"])[0]
    return CHANNEL_TITLES.get(str(ch).lower(), str(ch).title())


def _when(due_ms: float, tz: str, time_format: str) -> str:
    if not due_ms:
        return "No time set"
    import zoneinfo

    local = datetime.fromtimestamp(due_ms / 1000.0, zoneinfo.ZoneInfo(tz))
    clock = local.strftime("%I:%M %p").lstrip("0") if time_format == "12h" else local.strftime("%H:%M")
    return f"{local.strftime('%a %d %b')} · {clock}"


ASAP_DAY = "asap"


def _day_key(post: SocialPost, due_ms: float, tz: str) -> str:
    """The posting day a post is approved with, in the organisation's timezone."""
    if post.asap:
        return ASAP_DAY
    if not due_ms:
        return ""
    import zoneinfo

    return datetime.fromtimestamp(due_ms / 1000.0, zoneinfo.ZoneInfo(tz)).strftime("%Y-%m-%d")


def _day_label(key: str) -> str:
    if key == ASAP_DAY:
        return "Goes out once approved"
    return datetime.strptime(key, "%Y-%m-%d").strftime("%A %d %B").replace(" 0", " ") if key else "No date set"


def _post_when(post: SocialPost, due_ms: float, org: Dict[str, Any]) -> str:
    return "Goes out once approved" if post.asap else _when(due_ms, org["timezone"], org["timeFormat"])


def _excerpt(text: str, n: int = 280) -> str:
    t = " ".join(str(text or "").split())
    return t if len(t) <= n else t[: n - 1].rstrip() + "…"


def _brand_name(profile_name: Optional[str]) -> str:
    return (profile_name or "").strip() or "Your company"


async def _company_name(db: AsyncSession) -> str:
    from app.models.models import CompanyProfile

    prof = (await db.execute(select(CompanyProfile).where(CompanyProfile.id == "default"))).scalars().first()
    return _brand_name(prof.name if prof else "")


async def _send(db: AsyncSession, to: str, subject: str, html_body: str, text_body: str) -> Dict[str, Any]:
    from app.services.calendar_service import calendar_service

    try:
        res = await calendar_service.send_outbound_email(db, to, subject, html_body, text_body=text_body)
    except Exception as err:  # never let mail break publishing
        logger.warning(f"[Approval mail] send to {to} failed: {err}")
        res = {"ok": False, "error": str(err)[:300]}
    if not res.get("ok") and not await calendar_service._mail_accounts_ready(db):
        # The organisation has no mailbox of its own: send from the platform mailbox instead.
        from app.core.mailer import send_system_email

        res = await send_system_email(to, subject, html_body, text_body)
    return res


def company_mail(company: str, title: str, paragraphs: List[str], button: Optional[Dict[str, str]] = None,
                 extra_html: str = "", note: str = "", preheader: str = "") -> Dict[str, str]:
    """A message sent on a company's behalf, in the platform's one email design."""
    from app.core.mailer import render

    name = _brand_name(company)
    return render(title, paragraphs, button, footer=f"Sent for {html.escape(name)}.", note=note,
                  preheader=preheader, extra_html=extra_html,
                  reason=f"You are getting this because you are an approver or contact for {html.escape(name)}.")


def _log_row(req_id: str, kind: str, to: str, subject: str, post_ids: List[str], res: Dict[str, Any], extra: Optional[Dict[str, Any]] = None) -> SocialEmail:
    return SocialEmail(
        id=req_id,
        post_id=post_ids[0] if post_ids else "",
        subject=subject[:250],
        from_addr=str(res.get("from") or ""),
        to_addr=to,
        date=datetime.utcnow().isoformat() + "Z",
        status="sent" if res.get("ok") else "failed",
        post_data={"kind": kind, "postIds": post_ids, "error": None if res.get("ok") else res.get("error"), **(extra or {})},
    )


def _page(title: str, body: str) -> str:
    return f"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title>
<style>
body{{margin:0;background:#F8F7F4;font-family:-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;color:#12141C}}
.wrap{{max-width:680px;margin:0 auto;padding:24px 16px 48px}}
h1{{font-size:20px;margin:0 0 4px}} .sub{{color:#5B6170;font-size:13px;margin-bottom:18px}}
.card{{background:#fff;border:1px solid #E6E3DC;border-radius:14px;padding:14px;margin-bottom:14px}}
.meta{{font-size:12px;color:#5B6170;margin-bottom:6px}} .head{{font-weight:700;font-size:15px;margin-bottom:8px}}
.cap{{white-space:pre-wrap;font-size:14px;line-height:1.5;margin-top:10px}}
img{{max-width:100%;border-radius:10px;display:block;background:#0f1115}}
.row{{display:flex;gap:8px;flex-wrap:wrap;margin-top:12px;align-items:flex-start}}
button{{height:40px;padding:0 16px;border-radius:10px;border:1px solid #E6E3DC;background:#fff;font-weight:700;font-size:14px;cursor:pointer}}
.ok{{background:#12141C;color:#fff;border-color:#12141C}} .no{{color:#B42318;border-color:#F3D1CD}}
textarea{{width:100%;box-sizing:border-box;border:1px solid #E6E3DC;border-radius:10px;padding:8px;font:inherit;font-size:13px}}
.pill{{display:inline-block;font-size:12px;font-weight:700;border-radius:99px;padding:3px 10px;background:#F1EFEA}}
.good{{color:#0F766E}} .bad{{color:#B42318}}
details summary{{cursor:pointer;color:#B42318;font-weight:700;font-size:14px;margin-top:4px}}
</style></head><body><div class="wrap">{body}</div></body></html>"""


# ── Approval requests ───────────────────────────────────────────────────────

async def _schedules_for(db: AsyncSession, posts: List[SocialPost]) -> Dict[str, SocialSchedule]:
    ids = {p.schedule_id for p in posts if p.schedule_id}
    if not ids:
        return {}
    rows = (await db.execute(select(SocialSchedule).where(SocialSchedule.id.in_(ids)))).scalars().all()
    return {s.id: s for s in rows}


def _by_recipient(posts: List[SocialPost], schedules: Dict[str, SocialSchedule], org_emails: List[str], field: str) -> Dict[str, List[SocialPost]]:
    """email -> posts. A schedule's own list (approvers or results) replaces the organisation's."""
    out: Dict[str, List[SocialPost]] = {}
    for p in posts:
        sched = schedules.get(p.schedule_id or "")
        emails = (getattr(sched, field, None) or []) if sched else []
        for email in emails or org_emails:
            out.setdefault(email, []).append(p)
    return out


def _days_to_send(ready: List[SocialPost], writing_days: set, now_ms: float, due_of: Callable[[SocialPost], float], tz: str) -> List[List[SocialPost]]:
    """The days whose email can go out now, soonest first: every post of the day written and left alone for a while."""
    now = time.time()
    days: Dict[str, List[SocialPost]] = {}
    for p in ready:
        days.setdefault(_day_key(p, due_of(p), tz), []).append(p)
    out = []
    for key, posts in days.items():
        age = {p.id: now - _changed_at.setdefault(p.id, now) for p in posts}
        waited = max(age.values()) >= DAY_WAIT_S
        if key == ASAP_DAY:
            send = posts if key not in writing_days or waited else []
        elif any((due_of(p) or float("inf")) - now_ms < URGENT_MS for p in posts):
            send = posts
        else:
            quiet = [p for p in posts if age[p.id] >= QUIET_WAIT_S]
            send = quiet if waited or (len(quiet) == len(posts) and key not in writing_days) else []
        if send:
            out.append(send)
    return out[:MAX_DAYS_PER_ROUND]


async def request_approvals(db: AsyncSession, now_ms: float, due_of: Callable[[SocialPost], float], public_base: str, force: bool = False) -> int:
    """Email the approvers about posts ready for review, one email per posting day. Returns how many posts were sent."""
    org = await load_org(db)
    tz = org["timezone"]
    rows = (await db.execute(
        select(SocialPost).where(SocialPost.status == WAITING, SocialPost.approval_requested_at.is_(None))
    )).scalars().all()
    # "Right now" posts are due already; they go out as soon as someone approves them.
    rows = [p for p in rows if p.asap or (due_of(p) or float("inf")) > now_ms]
    # Held until the time the person asked for ("send me the approvals on Monday 9am"); "Send again" sends them anyway.
    if not force:
        rows = [p for p in rows if (mail_at_ms(p, due_of(p), tz) or 0) <= now_ms]
    from app.api.scheduler import _missing_networks, _publishable_networks

    # A post no account can send is a draft: its approvers are asked once an account is connected.
    can = await _publishable_networks(db) if rows else None
    rows = [p for p in rows if not _missing_networks(p.channels or [], can)]
    ready = [p for p in rows if needs_review(p)]
    schedules = await _schedules_for(db, ready)
    recipients = _by_recipient(ready, schedules, org["approverEmails"], "approver_emails")
    ready = [p for p in ready if any(p in ps for ps in recipients.values())]
    if not ready:
        return 0
    ready.sort(key=lambda p: due_of(p) or float("inf"))
    if force:
        by_day: Dict[str, List[SocialPost]] = {}
        for p in ready:
            by_day.setdefault(_day_key(p, due_of(p), tz), []).append(p)
        days = list(by_day.values())
    else:
        writing_days = {_day_key(p, due_of(p), tz) for p in rows if p.gen_state in WRITING_STATES}
        days = _days_to_send(ready, writing_days, now_ms, due_of, tz)
    company = await _company_name(db)
    sent = 0
    from app.services import brand_kit

    for day in days:
        shown = await brand_kit.shown_media(db, day, public_base)
        stamp = datetime.utcnow().replace(microsecond=0)
        # Claimed and saved before sending, so two rounds at once or a crash midway never mail the same post twice.
        mine = []
        for p in day:
            claimed = await db.execute(
                update(SocialPost)
                .where(SocialPost.id == p.id, SocialPost.status == WAITING, SocialPost.approval_requested_at.is_(None))
                .values(approval_requested_at=stamp).execution_options(synchronize_session=False)
            )
            if claimed.rowcount:
                mine.append(p)
        await db.commit()
        for p in mine:
            await db.refresh(p)
            _changed_at.pop(p.id, None)
        for email, theirs in recipients.items():
            posts = [p for p in mine if p in theirs]
            if not posts:
                continue
            req_id = f"apr_{uuid.uuid4().hex[:16]}"
            token = sign({"r": req_id, "m": email, "x": int(time.time()) + LINK_TTL_S})
            link = f"{public_base.rstrip('/')}/api/scheduler/review?t={token}"
            subject, html_body, text_body = _approval_email(company, posts, link, org, due_of, shown)
            res = await _send(db, email, subject, html_body, text_body)
            db.add(_log_row(req_id, "approval", email, subject, [p.id for p in posts], res, {"requestedAt": stamp.isoformat()}))
            await db.commit()
        sent += len(mine)
    if sent:
        logger.info(f"[Approval mail] Asked for approval of {sent} post(s), one email per posting day.")
    return sent


def _approval_email(company: str, posts: List[SocialPost], link: str, org: Dict[str, Any], due_of, shown: Dict[str, List[Dict[str, Any]]]) -> tuple:
    """(subject, html, text) for one posting day."""
    n = len(posts)
    one = n == 1
    day = _day_label(_day_key(posts[0], due_of(posts[0]), org["timezone"]))
    if one:
        p = posts[0]
        subject = f"{company}: approve \"{_excerpt(p.title or 'Post', 80)}\" ({_channel(p)}, {_post_when(p, due_of(p), org)})"
        title = "A post is waiting for your approval"
        lead = "It goes live only if you approve it. If it is not approved by its publish time, it is skipped."
    else:
        subject = f"{company}: approve {n} posts ({day})"
        title = f"{n} posts are waiting for your approval"
        lead = f"<strong>{html.escape(day)}</strong>. Each post goes live only if you approve it. Any not approved by its publish time is skipped."
    blocks, lines = [], []
    for p in posts:
        meta = f"{_channel(p)} · {_post_when(p, due_of(p), org)}"
        copy = str(p.copy or "").strip()
        copy = _excerpt(copy) if not one else copy if len(copy) <= 3000 else copy[:2999].rstrip() + "…"
        pic = next((str(m["url"]) for m in shown.get(p.id) or [] if m["kind"] == "image"), "")
        img = (f'<img src="{html.escape(pic)}" alt="" width="{320 if one else 160}" style="width:100%;max-width:{320 if one else 160}px;border-radius:8px;display:block;margin:10px 0">'
               if pic.startswith("http") else "")
        blocks.append(
            f'<div style="border:1px solid #E3E7F2;border-radius:12px;padding:14px 16px;margin:0 0 12px">'
            f'<div style="font-size:12px;color:#6B7280">{html.escape(meta)}</div>'
            f'<div style="font-weight:700;font-size:15px;color:#12141C;margin:3px 0 4px">{html.escape(p.title or "Post")}</div>{img}'
            f'<div style="font-size:13px;line-height:1.5;color:#3B4252;white-space:pre-wrap">{html.escape(copy)}</div></div>'
        )
        lines.append(f"{meta}: {p.title or 'Post'}\n\n{copy}")
    label = "Review and approve" if one else f"Review the {n} posts"
    msg = company_mail(company, title, [lead], {"label": label, "url": link}, extra_html="".join(blocks),
                       note=f"Times are in {html.escape(org['timezone'])}.", preheader=_excerpt(", ".join(p.title or "Post" for p in posts), 90))
    text_body = f"{title} at {company}.\n\n{label}: {link}\n\n" + "\n\n".join(lines) + "\n\n" + re.sub(r"<[^>]+>", "", html.unescape(lead))
    return subject, msg["html"], text_body


# ── Review page ─────────────────────────────────────────────────────────────

@asynccontextmanager
async def link_session(db: AsyncSession, token: str):
    """A session in the organisation a signed mail link belongs to: the visitor has no sign-in, so without this only the default organisation's rows are visible."""
    from app.core.tenancy import current_org, org_scope, system_scope
    from app.database import AsyncSessionLocal

    data = verify(token) or {}
    model, key = (SocialEmail, data.get("r")) if data.get("r") else (SocialSchedule, data.get("s"))
    owner = ""
    if key:
        with system_scope():
            async with AsyncSessionLocal() as sdb:
                owner = (await sdb.execute(select(model.org_id).where(model.id == str(key)))).scalar() or ""
    if not owner or owner == current_org():
        yield db
        return
    with org_scope(owner):
        async with AsyncSessionLocal() as odb:
            yield odb


async def _request(db: AsyncSession, token: str):
    data = verify(token)
    if not data:
        return None, None
    row = (await db.execute(select(SocialEmail).where(SocialEmail.id == str(data.get("r") or "")))).scalars().first()
    if not row or (row.post_data or {}).get("kind") != "approval":
        return None, None
    return data, row


def _post_state(post: Optional[SocialPost], requested_at: str) -> str:
    """Why a post in this email can or cannot be acted on from it."""
    if not post:
        return "gone"
    stamp = post.approval_requested_at.isoformat() if post.approval_requested_at else ""
    if post.status == WAITING and stamp == requested_at:
        return "waiting"
    if post.status == WAITING:
        return "changed"
    return post.status or ""


def _state_text(post: SocialPost, state: str) -> str:
    if state == "gone":
        return '<span class="pill bad">Deleted</span>'
    if state == "changed":
        return '<span class="pill">Changed since this email. A newer email has it.</span>'
    if state in APPROVED_STATES:
        by = html.escape(post.approved_by or "")
        return f'<span class="pill good">Approved{(" by " + by) if by and by != "app" else ""}</span>'
    if state == REJECTED:
        note = html.escape(post.review_note or "")
        return f'<span class="pill bad">Rejected</span>{("<div class=meta style=margin-top:6px>" + note + "</div>") if note else ""}'
    if state == MISSED:
        return '<span class="pill bad">Publish time passed before approval</span>'
    if state == "published":
        return '<span class="pill good">Posted</span>'
    if state == "publishing":
        return '<span class="pill">Posting now</span>'
    if state == "failed":
        return '<span class="pill bad">Approved, but publishing failed</span>'
    return f'<span class="pill">{html.escape(state)}</span>'


_REVIEW_CSS = """<style>
body{background:#EEF1F8}.wrap{max-width:600px}
.rv h1{font-size:24px;letter-spacing:-.3px;margin:8px 0 6px}.rv h2{font-size:16px;margin:26px 0 10px}
.rv .card{border-color:#E3E7F2;border-radius:16px;padding:20px;margin-bottom:16px}
.rv .head{font-size:18px;margin:2px 0 12px}.rv .cap{font-size:15px;overflow-wrap:anywhere}
.rv video{max-width:100%;border-radius:10px;display:block}
.rv .more{display:grid;grid-template-columns:repeat(4,1fr);gap:8px;margin-top:8px}.rv .more img{aspect-ratio:1;object-fit:cover;width:100%}
.rv .fc{margin-top:14px;padding:10px 12px;background:#F4F6FB;border-radius:10px;font-size:13px;line-height:1.5;white-space:pre-wrap;overflow-wrap:anywhere}
.rv .act{margin-top:18px;border-top:1px solid #E3E7F2;padding-top:16px}
.rv button{height:46px;font-size:15px;border-radius:12px}
.rv .ok{width:100%;background:#3457D5;border-color:#3457D5}
.rv details{margin-top:12px;text-align:center}.rv details summary{display:inline-block;padding:6px 10px}
.rv details form{text-align:left;margin-top:8px}.rv .no{width:100%;margin-top:8px}
.rv .done{display:flex;gap:12px;justify-content:space-between;align-items:center;padding:14px 18px;margin-bottom:10px;flex-wrap:wrap}
.rv .done .head{font-size:14px;margin:0}.rv .all{text-align:center}.rv .all p{margin:0 0 12px;font-size:14px;color:#5B6170}
.rv .note{border-color:#0F766E;background:#F0FAF8}
</style>"""


def _review_form(token: str, post_id: str, action: str, inner: str) -> str:
    return (f'<form method="post" action="review"><input type="hidden" name="t" value="{html.escape(token)}">'
            f'<input type="hidden" name="post" value="{html.escape(post_id)}"><input type="hidden" name="action" value="{action}">{inner}</form>')


def _media_html(media: List[Dict[str, Any]]) -> str:
    big, small = "", []
    for m in media:
        url = str(m["url"])
        if not url.startswith(("http", "/")):
            continue
        src = html.escape(url)
        if m["kind"] == "video":
            big += f'<video src="{src}" controls preload="metadata"></video>'
        elif not big:
            big = f'<img src="{src}" alt="">'
        else:
            small.append(f'<img src="{src}" alt="">')
    return big + (f'<div class="more">{"".join(small)}</div>' if small else "")


def _waiting_card(post: SocialPost, token: str, when: str, media: List[Dict[str, Any]]) -> str:
    comment = (post.first_comment or "").strip()
    return (
        f'<div class="card"><div class="meta">{html.escape(_channel(post))} · {html.escape(when)}</div>'
        f'<div class="head">{html.escape(post.title or "Post")}</div>{_media_html(media)}'
        f'<div class="cap">{html.escape(post.copy or "")}</div>'
        + (f'<div class="fc"><strong>First comment</strong><br>{html.escape(comment)}</div>' if comment else "")
        + '<div class="act">' + _review_form(token, post.id, "approve", '<button class="ok" type="submit">Approve</button>')
        + "<details><summary>Reject</summary>"
        + _review_form(token, post.id, "reject", '<textarea name="note" rows="3" aria-label="What should change?" placeholder="What should change? (optional)"></textarea>'
                                                 '<button class="no" type="submit">Reject this post</button>')
        + "</details></div></div>"
    )


async def review_page(db: AsyncSession, token: str, due_of, notice: str = "") -> str:
    data, row = await _request(db, token)
    if not row:
        return _page("Link not valid", "<h1>This link is no longer valid</h1><div class='sub'>It has expired or was changed. Open the post scheduler to review posts, or use the newest approval email.</div>")
    ids = list((row.post_data or {}).get("postIds") or [])
    requested_at = str((row.post_data or {}).get("requestedAt") or "")
    posts = (await db.execute(select(SocialPost).where(SocialPost.id.in_(ids)))).scalars().all()
    posts = sorted(posts, key=lambda p: (due_of(p) or float("inf"), ids.index(p.id)))
    org = await load_org(db)
    company = await _company_name(db)
    state = {p.id: _post_state(p, requested_at) for p in posts}
    waiting = [p for p in posts if state[p.id] == "waiting"]
    handled = [p for p in posts if state[p.id] != "waiting"]
    n = len(waiting)
    from app.services import brand_kit

    shown = await brand_kit.shown_media(db, waiting)
    days: Dict[str, List[SocialPost]] = {}
    for p in waiting:
        days.setdefault(_day_key(p, due_of(p), org["timezone"]), []).append(p)
    title = f"{n} posts to approve" if n > 1 else "1 post to approve" if n else "All done"
    sub = f"{html.escape(company)} · times in {html.escape(org['timezone'])}" if n else "Nothing is left to review here. You can close this page."
    if len(days) == 1 and n > 1:
        sub = f"{html.escape(_day_label(next(iter(days))))} · {sub}"
    # Emails sent before they were grouped by day can hold several days.
    lists = "".join(
        (f"<h2>{html.escape(_day_label(key))}</h2>" if len(days) > 1 else "")
        + "".join(_waiting_card(p, token, _post_when(p, due_of(p), org), shown.get(p.id) or []) for p in group)
        for key, group in days.items())
    approve_all = ""
    if n > 1:
        approve_all = ('<div class="card all"><p>Happy with every post above?</p>'
                       + _review_form(token, "all", "approve", f'<button class="ok" type="submit">Approve all {n} posts</button>') + "</div>")
    done = "".join(
        f'<div class="card done"><div><div class="head">{html.escape(p.title or "Post")}</div>'
        f'<div class="meta" style="margin:2px 0 0">{html.escape(_channel(p))} · {html.escape(_post_when(p, due_of(p), org))}</div></div>'
        f"<div>{_state_text(p, state[p.id])}</div></div>" for p in handled)
    if done and n:
        done = "<h2>Already handled</h2>" + done
    banner = f'<div class="card note"><strong>{html.escape(notice)}</strong></div>' if notice else ""
    foot = f'<div class="sub" style="text-align:center;margin-top:20px">Reviewing as {html.escape(str(data.get("m") or ""))}</div>'
    return _page(title, f'{_REVIEW_CSS}<div class="rv"><h1>{title}</h1><div class="sub">{sub}</div>{banner}{lists}{approve_all}{done}{foot}</div>')


async def review_action(db: AsyncSession, token: str, action: str, post_id: str, note: str) -> str:
    """Apply an approve/reject from the review page. Returns a short notice."""
    data, row = await _request(db, token)
    if not row:
        return ""
    ids = list((row.post_data or {}).get("postIds") or [])
    requested_at = str((row.post_data or {}).get("requestedAt") or "")
    targets = ids if post_id == "all" else [post_id] if post_id in ids else []
    posts = (await db.execute(select(SocialPost).where(SocialPost.id.in_(targets)))).scalars().all() if targets else []
    who = str(data.get("m") or "email")
    if action == "approve":
        from app.services.social_rules import email_approver_refusal

        refused = await email_approver_refusal(db, who, getattr(row, "org_id", None))  # the company's rule on who may approve
        if refused:
            return refused
    from app.api.scheduler import _missing_networks, _publishable_networks

    can = await _publishable_networks(db) if action == "approve" else None
    done, no_account = 0, ""
    for p in posts:
        if _post_state(p, requested_at) != "waiting":
            continue
        missing = _missing_networks(p.channels or [], can)
        if missing:
            no_account = missing
            continue
        if action == "approve":
            p.status = "approved"
            p.approved_by = who
            p.approved_at = datetime.utcnow()
            p.review_note = None
        elif action == "reject":
            p.status = REJECTED
            p.approved_by = None
            p.approved_at = None
            p.review_note = (f"{who}: " + note.strip()[:1000]) if note.strip() else f"Rejected by {who}"
        else:
            continue
        done += 1
    if not done and no_account:
        return f"Not approved, because it could not go out: {no_account}"
    if not done:
        return "Nothing changed: those posts were already handled or changed since this email."
    row.status = "acted"
    await db.commit()
    verb = "Approved" if action == "approve" else "Rejected"
    return f"{verb} {done} post{'s' if done != 1 else ''}." + (f" The rest could not be approved: {no_account}" if no_account else "")


# ── Results ─────────────────────────────────────────────────────────────────

async def send_results(db: AsyncSession, published: List[SocialPost], failed: List[SocialPost], missed: List[SocialPost], due_of) -> None:
    """One email per publishing round that did something, to every approver."""
    if not (published or failed or missed):
        return
    org = await load_org(db)
    schedules = await _schedules_for(db, published + failed + missed)
    recipients = _by_recipient(published + failed + missed, schedules, org["approverEmails"], "result_emails")
    company = await _company_name(db)
    for email, posts in recipients.items():
        mine = set(p.id for p in posts)
        await _send_result(
            db, email, company, org, due_of,
            [p for p in published if p.id in mine], [p for p in failed if p.id in mine], [p for p in missed if p.id in mine],
        )
    await db.commit()


async def _send_result(db: AsyncSession, email: str, company: str, org: Dict[str, Any], due_of,
                       published: List[SocialPost], failed: List[SocialPost], missed: List[SocialPost]) -> None:
    parts = []
    if published:
        parts.append(f"{len(published)} posted")
    if failed:
        parts.append(f"{len(failed)} failed")
    if missed:
        parts.append(f"{len(missed)} missed approval")
    subject = f"{company} posts: " + ", ".join(parts)

    def block(title: str, posts: List[SocialPost], colour: str, detail) -> str:
        if not posts:
            return ""
        rows = "".join(
            f'<li style="margin-bottom:6px"><strong>{html.escape(p.title or "Post")}</strong> '
            f'<span style="color:#5B6170">({html.escape(_channel(p))} · {html.escape(_when(due_of(p), org["timezone"], org["timeFormat"]))})</span>'
            f'{detail(p)}</li>'
            for p in posts[:50]
        )
        return f'<h3 style="font-size:15px;color:{colour};margin:16px 0 6px">{title}</h3><ul style="padding-left:18px;margin:0">{rows}</ul>'

    def err(p: SocialPost) -> str:
        errs = [str(r.get("error")) for r in (p.publish_results or []) if isinstance(r, dict) and not r.get("ok") and r.get("error")]
        return f'<div style="color:#B42318;font-size:12px">{html.escape("; ".join(errs)[:300])}</div>' if errs else ""

    def links(p: SocialPost) -> str:
        urls = [str(r.get("url")) for r in (p.publish_results or []) if isinstance(r, dict) and r.get("ok") and r.get("url")]
        return "".join(f' <a href="{html.escape(u)}">View</a>' for u in urls[:3])

    html_body = company_mail(
        company, "How your scheduled posts went",
        [", ".join(parts).capitalize() + "."],
        extra_html=(block("Posted", published, "#0F766E", links) + block("Failed", failed, "#B42318", err)
                    + block("Missed: not approved before the publish time", missed, "#B45309", lambda p: "")),
        note="Open the post scheduler to retry, reschedule or approve.")["html"]
    text_body = "\n".join(
        [f"Posted: {p.title}" for p in published]
        + [f"Failed: {p.title}" for p in failed]
        + [f"Missed approval: {p.title}" for p in missed]
    )
    res = await _send(db, email, subject, html_body, text_body)
    db.add(_log_row(f"res_{uuid.uuid4().hex[:16]}", "result", email, subject, [p.id for p in published + failed + missed], res))


# ── Schedule end reminder ───────────────────────────────────────────────────

EXTEND_MONTHS = 3


async def send_schedule_reminder(db: AsyncSession, s: SocialSchedule, public_base: str, tz: str) -> None:
    """Two weeks before a repeating schedule ends: ask whether to keep it going. If nobody
    answers, it simply ends on its end date."""
    org = await load_org(db)
    to = (s.result_emails or []) or (s.approver_emails or []) or org["approverEmails"]
    if not to:
        return
    company = await _company_name(db)
    subject = f"{company}: schedule \"{s.theme}\" ends on {s.end_date}"
    for email in to:
        token = sign({"s": s.id, "e": s.end_date, "m": email, "x": int(time.time()) + LINK_TTL_S})
        link = f"{public_base.rstrip('/')}/api/scheduler/schedule-extend?t={token}"
        html_body = company_mail(
            company, f'"{s.theme}" ends on {s.end_date or ""}',
            ["After that no new posts are made for it. Posts already made stay as they are."],
            {"label": f"Keep it going {EXTEND_MONTHS} more months", "url": link},
            note="Do nothing to let it end. You can also change the end date in the post scheduler.")["html"]
        text_body = f'"{s.theme}" ends on {s.end_date}. Keep it going {EXTEND_MONTHS} more months: {link}\nDo nothing to let it end.'
        res = await _send(db, email, subject, html_body, text_body)
        db.add(_log_row(f"rem_{uuid.uuid4().hex[:16]}", "reminder", email, subject, [], res, {"scheduleId": s.id}))


async def _extend_target(db: AsyncSession, token: str):
    data = verify(token)
    if not data or not data.get("s"):
        return None, None
    s = (await db.execute(select(SocialSchedule).where(SocialSchedule.id == str(data["s"])))).scalars().first()
    return data, s


async def extend_page(db: AsyncSession, token: str, notice: str = "") -> str:
    data, s = await _extend_target(db, token)
    if not s:
        return _page("Link not valid", "<h1>This link is no longer valid</h1><div class='sub'>The schedule was deleted or the link expired.</div>")
    banner = f'<div class="card" style="border-color:#0F766E"><strong>{html.escape(notice)}</strong></div>' if notice else ""
    if s.end_date != data.get("e"):
        action = f"<div class='card'>This schedule now ends on {html.escape(s.end_date or '')}. Nothing to do here.</div>"
    else:
        from app.services.schedule_engine import add_months, parse_date

        new_end = add_months(parse_date(s.end_date), EXTEND_MONTHS).isoformat()
        action = (
            f"<div class='card'>Ends on <strong>{html.escape(s.end_date or '')}</strong>. Keep it going until {new_end}?"
            f"<form method='post' action='schedule-extend' class='row'><input type='hidden' name='t' value='{html.escape(token)}'>"
            f"<button class='ok' type='submit'>Keep it going until {new_end}</button></form></div>"
        )
    return _page("Keep the schedule going", f"<h1>{html.escape(s.theme)}</h1><div class='sub'>{html.escape(s.focus or '')[:300]}</div>{banner}{action}")


async def extend_action(db: AsyncSession, token: str) -> str:
    from app.services.schedule_engine import add_months, parse_date

    data, s = await _extend_target(db, token)
    if not s or s.end_date != data.get("e"):
        return ""
    s.end_date = add_months(parse_date(s.end_date), EXTEND_MONTHS).isoformat()
    s.reminder_sent_at = None
    if s.status == "ended":
        s.status = "active"
        s.ended_reason = None
    await db.commit()
    return f"Done. It now runs until {s.end_date}."


async def mail_status(db: AsyncSession) -> Dict[str, Any]:
    """Latest approval email outcome, for the Approvals window."""
    org = await load_org(db)
    rows = (await db.execute(select(SocialEmail).order_by(SocialEmail.created_at.desc()).limit(300))).scalars().all()
    rows = [r for r in rows if (r.post_data or {}).get("kind") == "approval"]
    waiting = (await db.execute(
        select(SocialPost.id, SocialPost.approval_requested_at).where(SocialPost.status == WAITING, SocialPost.approval_requested_at.is_not(None))
    )).all()
    asked = {pid: at.isoformat() for pid, at in waiting}
    failed: Dict[str, str] = {}  # address -> error, only for a waiting post's current request
    for r in rows:
        current = any(asked.get(pid) == r.post_data.get("requestedAt") for pid in r.post_data.get("postIds") or [])
        if r.status == "failed" and current:
            failed.setdefault(r.to_addr, r.post_data.get("error") or "Not sent")
    return {
        "approvers": org["approverEmails"],
        "lastSentAt": rows[0].date if rows else None,
        "failed": [{"to": to, "error": error} for to, error in failed.items()],
    }
