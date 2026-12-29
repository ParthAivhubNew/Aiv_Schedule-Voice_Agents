"""The views that sit across all three plugins: pipeline, what to do next, search, one inbox, exports,
merging duplicates, workflow rules, the setup checklist, and filling in links for data that already exists.
"""
from __future__ import annotations

import csv
import io
import logging
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import func, or_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.core import permissions as P
from app.core.auth_middleware import current
from app.core.tenancy import current_org
from app.database import get_db
from app.services import data_policy as DP
from app.services import meeting_access
from app.models.models import (
    BusinessRecord,
    CallLog,
    ContactEvent,
    ContactRegistry,
    CreditEntry,
    EmailApproval,
    EmailEnrollment,
    EmailMailbox,
    EmailMessage,
    EmailSendLog,
    LeadAccount,
    LiveCall,
    Meeting,
    Prospect,
    SocialEngager,
    SocialPost,
)
from app.services import connections as C
from app.services import workflows as W
from app.services.identity import lead_phone, match_lead_to_registry

router = APIRouter(tags=["Connections"])
W.register()  # workflow rules listen to the event bus from the moment the app starts


def allowed(request: Request, section: str, level: str = "view") -> bool:
    ctx = current(request)
    return bool(ctx.get("is_admin")) or P.allows(ctx.get("perms") or {}, section, level)


def require(request: Request, section: str, level: str = "view") -> None:
    if not allowed(request, section, level):
        raise HTTPException(status_code=403, detail="Your role doesn't include this. Ask an admin.")


def iso(d: Optional[datetime]) -> Optional[str]:
    return d.isoformat() + "Z" if d else None


# ── Signals per lead: opens, engagement, replies ────────────────────────────
async def lead_signals(db: AsyncSession, leads: List[LeadAccount]) -> Dict[str, Dict[str, Any]]:
    since = datetime.utcnow() - timedelta(days=30)
    emails = {a.email.lower(): a.id for a in leads if a.email}
    opens: Dict[str, int] = {}
    last_open: Dict[str, datetime] = {}
    replies: Dict[str, int] = {}
    if emails:
        rows = (await db.execute(select(EmailMessage.recipient_email, func.sum(EmailMessage.open_count), func.max(EmailMessage.last_opened_at),
                                        func.count(EmailMessage.replied_at)).where(
            EmailMessage.is_warmup.is_(False), EmailMessage.created_at >= since,
            func.lower(EmailMessage.recipient_email).in_(list(emails))).group_by(EmailMessage.recipient_email))).all()
        for addr, n, last, rep in rows:
            lid = emails.get((addr or "").lower())
            if lid:
                opens[lid] = int(n or 0)
                if last:
                    last_open[lid] = last
                replies[lid] = int(rep or 0)
    posts = dict((await db.execute(select(ContactEvent.lead_id, func.count(ContactEvent.id)).where(
        ContactEvent.kind == "post", ContactEvent.at >= since, ContactEvent.lead_id.is_not(None)).group_by(ContactEvent.lead_id))).all())
    return {a.id: {"opens": opens.get(a.id, 0), "last_open": last_open.get(a.id), "engagements": int(posts.get(a.id, 0)),
                   "replies": replies.get(a.id, 0)} for a in leads}


# ── Pipeline (X-4) ──────────────────────────────────────────────────────────
def verified(a: LeadAccount) -> bool:
    v = a.verification or {}
    return (v.get("email") or {}).get("state") in C.GOOD_EMAIL_STATES or (v.get("phone") or {}).get("state") in ("ok", "verified")


@router.get("/together/pipeline")
async def pipeline(request: Request, db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    """Found -> Verified -> Contacted -> Interested -> Meeting -> Won, counted across whatever the organisation owns."""
    rows = (await db.execute(select(LeadAccount))).scalars().all()
    rank = {s: i for i, s in enumerate(C.STAGE_ORDER)}
    reached = lambda a, s: rank.get(a.stage or "new", 0) >= rank[s]
    live = [a for a in rows if (a.stage or "new") not in ("lost", "do_not_contact")]
    steps = [
        ("found", "Found", len(rows)),
        ("verified", "Verified", sum(1 for a in rows if verified(a))),
        ("contacted", "Contacted", sum(1 for a in rows if reached(a, "contacted") or a.last_contact_at)),
        ("interested", "Interested", sum(1 for a in live if reached(a, "interested"))),
        ("meeting", "Meeting", sum(1 for a in live if reached(a, "meeting"))),
        ("won", "Won", sum(1 for a in live if reached(a, "won"))),
    ]
    out, prev = [], None
    for key, label, n in steps:
        out.append({"key": key, "label": label, "count": n, "of_previous": round(100 * n / prev) if prev else None})
        prev = n or None
    meetings_from_posts = (await db.execute(select(func.count(Meeting.id)).where(Meeting.source_post_id.is_not(None)))).scalar() or 0
    return {"stages": out, "lost": sum(1 for a in rows if a.stage == "lost"), "do_not_contact": sum(1 for a in rows if a.stage == "do_not_contact"),
            "meetings_from_posts": int(meetings_from_posts)}


# ── Per-lead connection fields, score and warm flag (VL-10, VL-11, LV-11) ───
@router.get("/together/leads")
async def leads_with_connections(db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    from app.api.connected import connection_fields, history_bucket

    rows = (await db.execute(select(LeadAccount))).scalars().all()
    rules = await C.get_rules(db)
    sig = await lead_signals(db, rows)
    from app.services import contact_status as CS

    status = await CS.for_businesses(db, [a.business_record_id for a in rows if a.business_record_id])  # the one stored answer, shown beside the old fields
    out = {}
    for a in rows:
        s = sig[a.id]
        a._last_open = s["last_open"]
        f = connection_fields(a)
        f.update(history=history_bucket(a, int(rules["recontact_days"])), opens=s["opens"], engagements=s["engagements"],
                 score=C.score_lead(a, opens=s["opens"], engagements=s["engagements"], replies=s["replies"]),
                 warm=bool(rules["warm_lead_prompt"]) and (C.is_warm(a, s["opens"], int(rules["warm_opens"])) or (s["engagements"] > 0 and (a.stage or "new") in ("new", "contacted"))))
        f["contact"] = status.get(a.business_record_id) if a.business_record_id else None
        out[a.id] = f
    return {"leads": out}


# ── What to do next (X-5) ───────────────────────────────────────────────────
@router.get("/together/next-actions")
async def next_actions(request: Request, limit: int = 5, db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    ent = (await C.availability(db, current_org()))["plugins"]
    rules = await C.get_rules(db)
    rows = (await db.execute(select(LeadAccount))).scalars().all()
    sig = await lead_signals(db, rows)
    now = datetime.utcnow()
    items: List[Dict[str, Any]] = []
    can_call = bool(ent.get("voice") and ent.get("leads"))
    for a in rows:
        s = sig[a.id]
        a._last_open = s["last_open"]
        if a.next_action_at and a.next_action_at <= now + timedelta(days=1) and (a.stage or "") not in ("do_not_contact", "lost"):
            items.append({"kind": "callback", "priority": 100 if a.next_action_at <= now else 80, "lead_id": a.id, "title": f"{a.next_action or 'Follow up'}: {a.name}",
                          "detail": f"Planned for {a.next_action_at:%a %d %b %H:%M}", "action": "call" if can_call else "open", "locked": not can_call})
        elif rules["warm_lead_prompt"] and C.is_warm(a, s["opens"], int(rules["warm_opens"])):
            items.append({"kind": "warm", "priority": 70 + min(s["opens"], 10), "lead_id": a.id, "title": f"{a.name} opened your email {s['opens']} times",
                          "detail": "A call now is likely to land well.", "action": "call" if can_call else "open", "locked": not can_call})
        elif (a.stage or "") == "interested" and (not a.last_contact_at or a.last_contact_at < now - timedelta(days=3)):
            items.append({"kind": "follow_up", "priority": 60, "lead_id": a.id, "title": f"Follow up with {a.name}", "detail": "Interested, but quiet for 3 days.", "action": "open", "locked": False})
        if a.suggestions:
            items.append({"kind": "suggestions", "priority": 40, "lead_id": a.id, "title": f"{len(a.suggestions)} update(s) found for {a.name}", "detail": "Found on a call. Accept or ignore.", "action": "open", "locked": False})
    for m in (await db.execute(meeting_access.only_visible(select(Meeting), request).where(Meeting.status == "needs_outcome").limit(20))).scalars().all():
        items.append({"kind": "meeting_outcome", "priority": 75, "lead_id": m.lead_id or "", "title": f"Record how the meeting with {m.prospect} went", "detail": f"{m.date} {m.time}", "action": "meeting", "meeting_id": m.id, "locked": False})
    items.sort(key=lambda i: -i["priority"])
    return {"items": items[: max(1, min(limit, 20))], "total": len(items), "plugins": ent}


# ── Phase 6: the Today strip on Home ────────────────────────────────────────
TODAY_LINKS = {"replies": "#/leadgen/mail", "approvals": "#/leadgen/outreach", "meetings": "#/voice/schedule", "bounces": "#/leadgen/mailboxes", "credits": "#/leadgen/subscription"}


async def replies_waiting(db: AsyncSession, now: datetime) -> int:
    """Interested or question replies from the last 60 days that nobody has acted on since they came in.
    The reply's own "Replied:" line on the timeline does not count as acting."""
    rows = (await db.execute(select(EmailMessage.reply_from, EmailMessage.recipient_email, EmailMessage.replied_at).where(
        EmailMessage.status == "replied", EmailMessage.is_warmup.is_(False), EmailMessage.reply_category.in_(("interested", "question")),
        EmailMessage.replied_at >= now - timedelta(days=60)))).all()
    if not rows:
        return 0
    emails = {(f or r or "").strip().lower() for f, r, _ in rows if (f or r)}
    leads = {a.email.strip().lower(): a.id for a in (await db.execute(select(LeadAccount).where(func.lower(LeadAccount.email).in_(list(emails))))).scalars().all() if a.email}
    last: Dict[str, datetime] = {}
    if leads:
        for lid, at in (await db.execute(select(ContactEvent.lead_id, func.max(ContactEvent.at)).where(
                ContactEvent.lead_id.in_(list(leads.values())), ~ContactEvent.summary.like("Replied%")).group_by(ContactEvent.lead_id))).all():
            last[lid] = at
    n = 0
    for f, r, at in rows:
        lid = leads.get((f or r or "").strip().lower())
        if not (lid and last.get(lid) and at and last[lid] > at):
            n += 1
    return n


@router.get("/together/today")
async def today(db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    """Five numbers for the top of Home. A number appears only for a plugin the organisation has; credits always do."""
    from app.services import credits as CR

    ent = (await C.availability(db, current_org()))["plugins"]
    now = datetime.utcnow()
    out: Dict[str, Any] = {"links": {}}
    if ent.get("leads"):
        out["replies_waiting"] = await replies_waiting(db, now)
        out["approvals_waiting"] = int((await db.execute(select(func.count(EmailApproval.id)).where(EmailApproval.status == "pending"))).scalar() or 0)
        since = (now - timedelta(days=7)).date().isoformat()
        sent, bounced = (await db.execute(select(func.coalesce(func.sum(EmailSendLog.campaign_sent_count), 0), func.coalesce(func.sum(EmailSendLog.bounced_count), 0))
                                          .where(EmailSendLog.date >= since))).one()
        out["bounce_rate_7d"] = round(min(1.0, int(bounced) / int(sent)), 4) if int(sent) else 0.0
        out["sent_7d"] = int(sent)
        from app.models.models import JourneyTask

        end_of_day = now.replace(hour=23, minute=59, second=59)
        out["tasks_overdue"] = int((await db.execute(select(func.count(JourneyTask.id)).where(JourneyTask.status == "open", JourneyTask.due_at < now))).scalar() or 0)
        out["tasks_today"] = int((await db.execute(select(func.count(JourneyTask.id)).where(JourneyTask.status == "open", JourneyTask.due_at >= now, JourneyTask.due_at <= end_of_day))).scalar() or 0)
        out["links"].update(replies=TODAY_LINKS["replies"], approvals=TODAY_LINKS["approvals"], bounces=TODAY_LINKS["bounces"], tasks="#/leadgen/outreach")
    if ent.get("voice"):
        monday = datetime(now.year, now.month, now.day) - timedelta(days=now.weekday())
        out["meetings_this_week"] = int((await db.execute(select(func.count(Meeting.id)).where(Meeting.created_at >= monday, Meeting.created_at < monday + timedelta(days=7)))).scalar() or 0)
        out["links"]["meetings"] = TODAY_LINKS["meetings"]
        out["calls_7d"] = int((await db.execute(select(func.count(CallLog.id)).where(CallLog.created_at >= now - timedelta(days=7)))).scalar() or 0)
        out["links"]["calls"] = "#/voice/logs"
    if ent.get("social"):
        # Home's Social card (plan 13): what waits for a yes, and what is lined up to go out.
        out["posts_to_approve"] = int((await db.execute(select(func.count(SocialPost.id)).where(SocialPost.status == "awaiting_approval"))).scalar() or 0)
        out["posts_scheduled"] = int((await db.execute(select(func.count(SocialPost.id)).where(SocialPost.status.in_(("approved", "scheduled"))))).scalar() or 0)
        out["links"].update(posts_to_approve="#/scheduler/plan", posts_scheduled="#/scheduler/plan")
    used = (await db.execute(select(func.coalesce(func.sum(CreditEntry.amount), 0)).where(CreditEntry.amount < 0, CreditEntry.created_at >= now - timedelta(days=7)))).scalar() or 0
    out["credits_used_7d"] = abs(int(used))
    out["credits_left"] = CR.C(await CR.balance(db))
    out["links"]["credits"] = TODAY_LINKS["credits"]
    return out


# ── One day across every app ────────────────────────────────────────────────
@router.get("/together/agenda")
async def agenda_for_day(request: Request, date: str = "", focus: str = "", db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    """Everything happening on a date for the company, from every app it has, with the `focus` app's items first.
    Every calendar in the product shows this, so no app has to be opened to see what another has planned."""
    import re

    from app.services import agenda as A
    from app.services.org_settings import org_timezone
    from app.services.timezone_service import now_in

    tz = await org_timezone(db)
    day = (date or "").strip() or now_in(tz).strftime("%Y-%m-%d")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
        raise HTTPException(status_code=400, detail="date must look like 2026-10-21.")
    try:
        datetime.fromisoformat(day)
    except ValueError:
        raise HTTPException(status_code=400, detail="That is not a real date.")
    ent = (await C.availability(db, current_org()))["plugins"]
    return await A.day(db, day, (focus or "").strip().lower(), ent, tz, meeting_access.only_owner(request))


@router.get("/together/agenda-month")
async def agenda_for_month(request: Request, month: str = "", db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    """Per-day counts of what each app has planned, for the month grids of every calendar."""
    import re

    from app.services import agenda as A
    from app.services.org_settings import org_timezone
    from app.services.timezone_service import now_in

    tz = await org_timezone(db)
    value = (month or "").strip() or now_in(tz).strftime("%Y-%m")
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", value):
        raise HTTPException(status_code=400, detail="month must look like 2026-10.")
    ent = (await C.availability(db, current_org()))["plugins"]
    return await A.month(db, value, ent, tz, meeting_access.only_owner(request))


@router.get("/together/calendar")
async def calendar_between(request: Request, start: str = "", end: str = "", db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    """Everything between two dates from every app the company has, for the "Meetings & availability" page."""
    from datetime import date

    from app.services.calendar_span import MAX_DAYS, span
    from app.services.org_settings import org_timezone

    try:
        first, last = date.fromisoformat(start), date.fromisoformat(end)
    except ValueError:
        raise HTTPException(status_code=400, detail="start and end must look like 2026-10-21.")
    if last < first or (last - first).days >= MAX_DAYS:
        raise HTTPException(status_code=400, detail=f"Ask for at most {MAX_DAYS} days at a time.")
    ent = (await C.availability(db, current_org()))["plugins"]
    return await span(db, first.isoformat(), last.isoformat(), ent, await org_timezone(db), meeting_access.only_owner(request), meeting_access.viewer(request)[1])


# ── Search (X-9) ────────────────────────────────────────────────────────────
@router.get("/together/search")
async def search(request: Request, q: str = "", db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    term = q.strip()
    if len(term) < 2:
        return {"query": term, "groups": []}
    like = f"%{term.lower()}%"
    groups: List[Dict[str, Any]] = []
    if allowed(request, "leadgen"):
        rows = (await db.execute(select(LeadAccount).where(or_(func.lower(LeadAccount.name).like(like), func.lower(LeadAccount.contact_name).like(like),
                                                                func.lower(LeadAccount.email).like(like), LeadAccount.phone.like(f"%{term}%"),
                                                                func.lower(LeadAccount.domain).like(like))).limit(8))).scalars().all()
        groups.append({"kind": "lead", "label": "Companies and people", "items": [{"id": a.id, "title": a.name, "detail": a.contact_name or a.email or a.phone, "stage": a.stage or "new"} for a in rows]})
    if allowed(request, "calling"):
        logs = (await db.execute(select(CallLog).where(or_(func.lower(CallLog.canonical_name).like(like), func.lower(CallLog.person_canonical).like(like))).order_by(CallLog.created_at.desc()).limit(8))).scalars().all()
        groups.append({"kind": "call", "label": "Calls", "items": [{"id": c.id, "title": c.canonical_name, "detail": f"{c.outcome} · {c.started_at}", "lead_id": c.lead_id or ""} for c in logs]})
    if allowed(request, "calcom"):
        ms = (await db.execute(meeting_access.only_visible(select(Meeting), request).where(or_(func.lower(Meeting.prospect).like(like), func.lower(Meeting.attendee_email).like(like))).order_by(Meeting.created_at.desc()).limit(8))).scalars().all()
        groups.append({"kind": "meeting", "label": "Meetings", "items": [{"id": m.id, "title": m.prospect, "detail": f"{m.date} {m.time} · {m.status}", "lead_id": m.lead_id or ""} for m in ms]})
    if allowed(request, "scheduler"):
        ps = (await db.execute(select(SocialPost).where(or_(func.lower(SocialPost.title).like(like), func.lower(SocialPost.copy).like(like))).limit(8))).scalars().all()
        groups.append({"kind": "post", "label": "Posts", "items": [{"id": p.id, "title": p.title, "detail": p.status} for p in ps]})
    return {"query": term, "groups": [g for g in groups if g["items"]]}


# ── One inbox (X-7) ─────────────────────────────────────────────────────────
@router.get("/together/inbox")
async def inbox(request: Request, limit: int = 40, db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    """Replies, calls that need a person, meeting requests and post comments, newest first, with the contact beside each."""
    items: List[Dict[str, Any]] = []
    leads_by_email: Dict[str, LeadAccount] = {}
    if allowed(request, "email"):
        try:
            replies = (await db.execute(select(EmailMessage).where(EmailMessage.status == "replied", EmailMessage.is_warmup.is_(False))
                                        .order_by(EmailMessage.replied_at.desc()).limit(30))).scalars().all()
            for r in replies:
                lead = leads_by_email.get(r.reply_from) or await C.lead_for(db, email=r.reply_from or r.recipient_email)
                kind = "meeting_request" if r.reply_category in ("interested", "question") else "reply"
                items.append({"type": kind, "id": r.id, "title": f"{r.reply_from or r.recipient_email}: {r.subject}"[:160], "text": r.reply_snippet or "",
                              "category": r.reply_category or "", "at": iso(r.replied_at), "lead_id": lead.id if lead else "", "lead_name": lead.name if lead else ""})
        except Exception as err:  # one source being down must not empty the whole inbox
            logging.getLogger("connections").warning("inbox: %s skipped: %s", 'email', err)
            await db.rollback()
    if allowed(request, "calling"):
        try:
            for c in (await db.execute(select(LiveCall).where(LiveCall.state == "human_review", LiveCall.ended.is_(False)).limit(10))).scalars().all():
                items.append({"type": "needs_human", "id": c.id, "title": f"{c.prospect} needs a person on the call", "text": c.flag or "", "at": iso(c.created_at), "lead_id": c.lead_id or "", "lead_name": c.prospect})
            for l in (await db.execute(select(CallLog).where(CallLog.outcome == "callback_requested").order_by(CallLog.created_at.desc()).limit(10))).scalars().all():
                items.append({"type": "callback", "id": l.id, "title": f"{l.canonical_name} asked for a call back", "text": l.summary or "", "at": iso(l.created_at), "lead_id": l.lead_id or "", "lead_name": l.canonical_name})
        except Exception as err:  # one source being down must not empty the whole inbox
            logging.getLogger("connections").warning("inbox: %s skipped: %s", 'calling', err)
            await db.rollback()
    if allowed(request, "scheduler"):
        try:
            for e in (await db.execute(select(SocialEngager).where(SocialEngager.kind.in_(("comment", "reply"))).order_by(SocialEngager.at.desc()).limit(15))).scalars().all():
                items.append({"type": "comment", "id": e.id, "title": f"{e.name or e.handle} on your {e.network.title()} post", "text": e.text, "at": iso(e.at), "lead_id": e.lead_id or "", "lead_name": e.name or e.handle})
        except Exception as err:  # one source being down must not empty the whole inbox
            logging.getLogger("connections").warning("inbox: %s skipped: %s", 'scheduler', err)
            await db.rollback()
    items.sort(key=lambda i: i["at"] or "", reverse=True)
    return {"items": items[: max(1, min(limit, 100))]}


# ── Export (X-16) ───────────────────────────────────────────────────────────
def _csv(rows: List[List[Any]], withheld: Optional[int] = None) -> Response:
    buf = io.StringIO()
    w = csv.writer(buf)
    for r in rows:
        w.writerow([("'" + str(c) if isinstance(c, str) and c and c[:1] in "=+-@" else c) for c in r])  # a cell can never run as a formula
    headers = {"Content-Disposition": 'attachment; filename="contacts.csv"'}
    if withheld is not None:
        headers["X-Withheld-Count"] = str(withheld)
    return Response(buf.getvalue(), media_type="text/csv", headers=headers)


def found_where(a: LeadAccount, rec: Any = None) -> tuple:
    """("Companies House register" | the website host | "", date) for a saved company. Imported and typed-in companies have no outside source."""
    from urllib.parse import urlparse

    from app.services import journeys as J

    where, day = J.source_parts(a, rec)
    if where:  # the same source the email's {{source_line}} names
        return where.removeprefix("the "), day.isoformat() if day else ""
    when = a.created_at.date().isoformat() if a.created_at else ""
    for src in (getattr(rec, "sources", None) or []):
        key = f"{src.get('source_type', '')} {src.get('source_id', '')}".lower()
        if "companies" in key or src.get("source_type") == "bulk_csv":
            return "Companies House register", (str(src.get("confirmed_at") or "")[:10] or when)
    if (a.source or "") in ("import", "manual"):
        return "", ""
    host = urlparse(a.source_url or "").netloc.removeprefix("www.")
    return host, when if host else ""


@router.get("/contacts/export.csv")
async def export_contacts(request: Request, db: AsyncSession = Depends(get_db)):
    """One row per saved company with the totals of every touch."""
    require(request, "leadgen")
    leads = (await db.execute(select(LeadAccount).order_by(LeadAccount.name))).scalars().all()
    counts: Dict[str, Dict[str, int]] = {}
    for lid, kind, n in (await db.execute(select(ContactEvent.lead_id, ContactEvent.kind, func.count(ContactEvent.id)).where(ContactEvent.lead_id.is_not(None)).group_by(ContactEvent.lead_id, ContactEvent.kind))).all():
        counts.setdefault(lid, {})[kind] = int(n)
    # Phase 7c: where each company came from, so a customer can show the source if asked.
    recs = {r.id: r for r in (await db.execute(select(BusinessRecord).where(BusinessRecord.id.in_([a.business_record_id for a in leads if a.business_record_id] or [""])))).scalars().all()}
    rows: List[List[Any]] = [["Company", "Contact", "Email", "Phone", "Website", "Stage", "Last call outcome", "Last contacted", "Emails", "Calls", "Meetings", "Posts", "Notes", "Source",
                              "Where found", "Found on", "Saved by", "Saved on", "restricted_values_withheld"]]
    withheld = 0
    for a in leads:
        c = counts.get(a.id, {})
        where, found = found_where(a, recs.get(a.business_record_id or ""))
        gone = DP.restricted_fields(a, recs.get(a.business_record_id or ""))  # Google and Apollo values are never downloaded
        withheld += len(gone)
        rows.append([a.name, a.contact_name, "" if "email" in gone else a.email, "" if "phone" in gone else a.phone, "" if "website" in gone else a.website, a.stage or "new", a.last_call_outcome or "", a.last_contact_at.date().isoformat() if a.last_contact_at else "",
                     c.get("email", 0), c.get("call", 0), c.get("meeting", 0), c.get("post", 0), c.get("note", 0), a.source,
                     where, found, (a.custom or {}).get("saved_by", "") if isinstance(a.custom, dict) else "", a.created_at.date().isoformat() if a.created_at else "",
                     len(gone)])
    return _csv(rows, withheld)


@router.get("/contacts/{contact_id}/export.csv")
async def export_one(contact_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    require(request, "leadgen")
    lead = await db.get(LeadAccount, contact_id)
    if not lead:
        raise HTTPException(status_code=404, detail="That company doesn't exist any more.")
    events = await C.timeline(db, lead_id=lead.id, registry_id=lead.registry_id or "", limit=500)
    rows: List[List[Any]] = [["When", "Kind", "What happened", "Company"]] + [[e["at"], e["kind"], e["summary"], lead.name] for e in reversed(events)]
    return _csv(rows)


# ── Duplicates and merging (X-1) ────────────────────────────────────────────
@router.get("/contacts/duplicates")
async def duplicates(request: Request, db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    require(request, "leadgen")
    rows = (await db.execute(select(LeadAccount))).scalars().all()
    by_key: Dict[str, List[LeadAccount]] = {}
    for a in rows:
        for k in C.duplicate_key(a):
            by_key.setdefault(k, []).append(a)
    seen, groups = set(), []
    for k, members in by_key.items():
        ids = tuple(sorted({m.id for m in members}))
        if len(ids) < 2 or ids in seen:
            continue
        seen.add(ids)
        groups.append({"match": k.split(":")[0], "key": k.split(":", 1)[1], "members": [
            {"id": m.id, "name": m.name, "email": m.email, "phone": m.phone, "website": m.website, "stage": m.stage or "new", "created_at": iso(m.created_at)} for m in members]})
    return {"groups": groups[:100]}


class MergeIn(BaseModel):
    keep_id: str
    merge_ids: List[str]


@router.post("/contacts/merge")
async def merge(body: MergeIn, request: Request, db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    """Fold other records into the kept one. It keeps its own values, gains what it was missing, and takes over every
    list place, timeline entry, call, meeting and campaign slot."""
    require(request, "leadgen", "full")
    from app.api import lead_lists as L

    keep = await db.get(LeadAccount, body.keep_id)
    others = [o for o in [await db.get(LeadAccount, i) for i in dict.fromkeys(body.merge_ids)] if o and o.id != body.keep_id]
    if not keep or not others:
        raise HTTPException(status_code=404, detail="Pick a company to keep and at least one other to merge into it.")
    ids = {o.id for o in others}
    for o in others:
        for field, value in C.merge_plan(keep, o).items():
            setattr(keep, field, value)
        keep.registry_id = keep.registry_id or o.registry_id
        keep.last_contact_at = max([d for d in (keep.last_contact_at, o.last_contact_at) if d], default=None)
        keep.last_called_at = max([d for d in (keep.last_called_at, o.last_called_at) if d], default=None)
        if C.STAGE_ORDER.index(o.stage if o.stage in C.STAGE_ORDER else "new") > C.STAGE_ORDER.index(keep.stage if keep.stage in C.STAGE_ORDER else "new"):
            await C.change_stage(db, keep, o.stage, via="merge")
        if o.stage == "do_not_contact":
            await C.change_stage(db, keep, "do_not_contact", via="merge")
    for model, col in ((ContactEvent, ContactEvent.lead_id), (CallLog, CallLog.lead_id), (Meeting, Meeting.lead_id), (Prospect, Prospect.lead_id),
                       (EmailEnrollment, EmailEnrollment.lead_id), (LiveCall, LiveCall.lead_id), (SocialEngager, SocialEngager.lead_id)):
        for row in (await db.execute(select(model).where(col.in_(ids)))).scalars().all():
            row.lead_id = keep.id
    lists = await L._load(db)
    for l in lists:
        if ids & set(l["ids"]):
            l["ids"] = list(dict.fromkeys([keep.id if i in ids else i for i in l["ids"]]))
    await L._save(db, lists)
    for o in others:
        await db.delete(o)
    await C.record_event(db, "note", lead_id=keep.id, ref_id=f"merge:{'+'.join(sorted(ids))}", summary=f"Merged {len(others)} duplicate record(s) into this one")
    await db.commit()
    return {"kept": keep.id, "merged": len(others)}


# ── Workflow rules (X-8) ────────────────────────────────────────────────────
async def need_any_plan(request: Request, db: AsyncSession = Depends(get_db)) -> None:
    """Workflows belong to the whole company, so any live plan or credit balance (Leads, Voice or Social) opens them; with none, they stay shut."""
    from app.api.billing import _has_active_plan
    from app.services import credits as K

    ctx = current(request)
    covered = await _has_active_plan(db, await K.wallets(db), ctx.get("org_id", ""))
    if not any(covered.values()):
        raise HTTPException(status_code=403, detail="Workflows need a plan. Choose a plan or buy a top-up to unlock them.")


class WorkflowsIn(BaseModel):
    workflows: List[Dict[str, Any]] = []


async def _run_stats(db: AsyncSession):
    """workflow id -> {runs, failed, waiting, skipped, last}, as a function."""
    from sqlalchemy import func

    from app.models.models import WorkflowRun

    counts: Dict[str, Dict[str, Any]] = {}
    for wid, status, n, last in (await db.execute(select(WorkflowRun.workflow_id, WorkflowRun.status, func.count(), func.max(WorkflowRun.created_at))
                                                   .group_by(WorkflowRun.workflow_id, WorkflowRun.status))).all():
        c = counts.setdefault(wid, {"runs": 0, "failed": 0, "waiting": 0, "skipped": 0, "last": None})
        if status != "skipped":
            c["runs"] += n
        c["skipped"] += n if status == "skipped" else 0
        c["failed"] += n if status == "failed" else 0
        c["waiting"] += n if status in ("waiting", "approval") else 0
        c["last"] = max([x for x in (c["last"], last) if x], default=None)

    def stats(wid: str) -> Dict[str, Any]:
        c = counts.get(wid) or {"runs": 0, "failed": 0, "waiting": 0, "skipped": 0, "last": None}
        return {**c, "last": (c["last"].isoformat() + "Z") if c["last"] else None}

    return stats


async def _owner_names(db: AsyncSession, ids: List[str]) -> Dict[str, str]:
    from app.models.models import Operator

    if not ids:
        return {}
    return {i: (n or u or "") for i, n, u in (await db.execute(select(Operator.id, Operator.name, Operator.username).where(Operator.id.in_(ids)))).all()}


@router.get("/together/workflows", dependencies=[Depends(need_any_plan)])
async def get_workflows(request: Request, db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    stats = await _run_stats(db)
    flows = await W.get_workflows(db)
    full = allowed(request, "company", "full")
    if not full:  # a web address can carry a token: people who cannot edit see the host only
        flows = [W.mask_webhooks(w) for w in flows]
    out = {"workflows": [{**w, "stats": stats(w["id"])} for w in flows],
           "events": W.EVENTS, "actions": W.ACTIONS, "stages": W.STAGES, "call_outcomes": W.CALL_OUTCOMES, "reply_kinds": W.REPLY_KINDS,
           "event_info": W.EVENT_INFO, "action_info": W.ACTION_INFO, "condition_fields": W.CONDITION_FIELDS, "templates": W.TEMPLATES,
           "territory_outcomes": _territory_outcomes()}
    if full:  # administrators see every advisor's own workflows, and can switch them off
        held = [w for ws in (await W.advisor_workflows(db)).values() for w in ws]
        names = await _owner_names(db, sorted({w["owner_id"] for w in held}))
        out["advisor_workflows"] = [{**w, "owner_name": names.get(w["owner_id"], ""), "stats": stats(w["id"])} for w in held]
    return out


def _territory_outcomes() -> Dict[str, str]:
    from app.services import territory as T

    return {code: words for code, (words, _kinds) in T.OUTCOMES.items()}


async def _advisor(request: Request, db: AsyncSession) -> str:
    """The caller, when they have a territory of their own: only they can have their own workflows."""
    from app.models.models import OperatorDataScope

    ctx = current(request)
    me = str(ctx.get("operator_id") or "")
    if ctx.get("type") == "api_key" or not me:
        raise HTTPException(status_code=403, detail="Your own workflows are for signed-in people.")
    scope = (await db.execute(select(OperatorDataScope).where(OperatorDataScope.operator_id == me))).scalars().first()
    if not scope or not [d for d in (scope.districts or []) if str(d).strip()]:
        raise HTTPException(status_code=403, detail="Your own workflows start from what you log in My territory, and you don't have a territory yet. Ask your administrator to set one up.")
    return me


def _own_meta() -> Dict[str, Any]:
    """The editor's choices for an advisor: the one trigger and the steps they may use."""
    return {"events": {k: W.EVENTS[k] for k in W.OWN_EVENTS}, "actions": {k: W.ACTIONS[k] for k in W.OWN_ACTIONS},
            "event_info": {k: W.EVENT_INFO[k] for k in W.OWN_EVENTS}, "action_info": {k: W.ACTION_INFO[k] for k in W.OWN_ACTIONS},
            "stages": W.STAGES, "call_outcomes": [], "reply_kinds": [], "condition_fields": {}, "templates": W.OWN_TEMPLATES,
            "territory_outcomes": _territory_outcomes(), "own": True, "max": W.MAX_OWN}


@router.get("/together/my-workflows", dependencies=[Depends(need_any_plan)])
async def get_my_workflows(request: Request, db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    me = await _advisor(request, db)
    stats = await _run_stats(db)
    return {"workflows": [{**w, "stats": stats(w["id"])} for w in await W.own_workflows(db, me)], **_own_meta()}


@router.put("/together/my-workflows", dependencies=[Depends(need_any_plan)])
async def put_my_workflows(body: WorkflowsIn, request: Request, db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    me = await _advisor(request, db)
    try:
        return {"workflows": await W.save_own(db, me, body.workflows)}
    except ValueError as err:
        await db.rollback()
        raise HTTPException(status_code=400, detail=str(err))


@router.get("/together/my-workflows/runs", dependencies=[Depends(need_any_plan)])
async def my_workflow_runs(request: Request, workflow_id: str = "", db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    from app.models.models import WorkflowRun

    me = await _advisor(request, db)
    ids = [w["id"] for w in await W.own_workflows(db, me)]
    if workflow_id:
        ids = [i for i in ids if i == workflow_id]
    if not ids:
        return {"runs": []}
    q = select(WorkflowRun).where(WorkflowRun.workflow_id.in_(ids)).order_by(WorkflowRun.created_at.desc()).limit(60)
    return {"runs": [_run_out(r) for r in (await db.execute(q)).scalars().all()]}


@router.post("/together/my-workflows/runs/{run_id}/cancel", dependencies=[Depends(need_any_plan)])
async def cancel_my_workflow_run(run_id: str, request: Request, db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    me = await _advisor(request, db)
    run = await _run_or_404(db, run_id)
    if run.workflow_id not in {w["id"] for w in await W.own_workflows(db, me)}:
        raise HTTPException(status_code=404, detail="That run was not found.")
    if run.status not in ("waiting", "failed", "approval"):
        raise HTTPException(status_code=409, detail="That run is not waiting.")
    run.status, run.queue, run.resume_at = "stopped", [], None
    run.log = list(run.log or []) + [W._line("Stopped", "You stopped it.")]
    await db.commit()
    return {"run": _run_out(run)}


class MyWorkflowTestIn(BaseModel):
    workflow: Dict[str, Any]
    force: List[bool] = []


@router.post("/together/my-workflows/test", dependencies=[Depends(need_any_plan)])
async def test_my_workflow(body: MyWorkflowTestIn, request: Request, db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    """Try one of your own workflows on a made-up business: says what each step would do. Nothing is changed."""
    await _advisor(request, db)
    if W.clean_workflow(body.workflow, own=True) is None:
        raise HTTPException(status_code=400, detail="This workflow is not complete yet, or uses a step you can't use.")
    lead = W.sample_company("sample_1")
    try:
        log, decisions = await W.test_paths(db, current_org(), body.workflow, lead, body.force[:8])
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err))
    return {"lead": {"id": lead.id, "name": lead.name, "stage": lead.stage or "new"}, "sample": True, "log": log, "decisions": decisions}


class EnabledIn(BaseModel):
    enabled: bool


@router.put("/together/advisor-workflows/{workflow_id}/enabled", dependencies=[Depends(need_any_plan)])
async def set_advisor_workflow(workflow_id: str, body: EnabledIn, db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    """An administrator switches an advisor's own workflow on or off."""
    w = await W.set_own_enabled(db, workflow_id, body.enabled)
    if w is None:
        raise HTTPException(status_code=404, detail="That workflow isn't there any more.")
    return {"workflow": w}


@router.put("/together/workflows", dependencies=[Depends(need_any_plan)])
async def put_workflows(body: WorkflowsIn, db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    # Check everything before anything is written, so a workflow that fails the rules can never take the saved ones with it.
    if len(body.workflows) > W.MAX_RULES:
        raise HTTPException(status_code=400, detail=f"You can have up to {W.MAX_RULES} workflows. Delete one first.")
    cleaned = await W.clean_all(db, body.workflows)  # the address lookups happen here, once, off the event loop
    for item, ok in zip(body.workflows, cleaned):
        if ok is None:
            name = str((item or {}).get("name") or "A workflow")
            raise HTTPException(status_code=400, detail=f"“{name}” isn't complete or isn't allowed. Check that it has an event and at least one step with everything filled in (a web address must be a public https address).")
    return {"workflows": await W.save_workflows(db, body.workflows, cleaned=cleaned)}


def _run_out(r: Any) -> Dict[str, Any]:
    return {"id": r.id, "workflow_id": r.workflow_id, "workflow_name": r.workflow_name, "event": r.event, "lead_id": r.lead_id, "lead_name": r.lead_name,
            "status": r.status, "log": r.log or [], "resume_at": (r.resume_at.isoformat() + "Z") if r.resume_at else None,
            "approval": next((s.get("quote") for s in (r.queue or [])[:1] if r.status == "approval" and isinstance(s, dict)), None),
            "created_at": (r.created_at.isoformat() + "Z") if r.created_at else None}


@router.get("/together/workflow-runs", dependencies=[Depends(need_any_plan)])
async def workflow_runs(request: Request, workflow_id: str = "", status: str = "", limit: int = 50, db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    """The newest runs, optionally of one workflow or one status: what ran, what each block said, and why something was skipped."""
    from app.models.models import WorkflowRun

    q = select(WorkflowRun).order_by(WorkflowRun.created_at.desc()).limit(min(max(limit, 1), 200))
    if not allowed(request, "company", "full"):  # advisors' own runs name businesses in their territories: only administrators see those here
        q = q.where(WorkflowRun.workflow_id.in_([w["id"] for w in await W.get_workflows(db)] or [""]))
    if workflow_id:
        q = q.where(WorkflowRun.workflow_id == workflow_id)
    if status:
        q = q.where(WorkflowRun.status == status)
    return {"runs": [_run_out(r) for r in (await db.execute(q)).scalars().all()]}


async def _run_or_404(db: AsyncSession, run_id: str) -> Any:
    from app.models.models import WorkflowRun

    run = await db.get(WorkflowRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="That run was not found.")
    return run


@router.post("/together/workflow-runs/{run_id}/retry", dependencies=[Depends(need_any_plan)])
async def retry_workflow_run(run_id: str, db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    run = await _run_or_404(db, run_id)
    if run.status != "failed":
        raise HTTPException(status_code=409, detail="Only a run that stopped on a failed step can be retried.")
    if not await W.continue_run(db, run):
        raise HTTPException(status_code=409, detail="That run is already being retried.")
    await db.commit()
    return {"run": _run_out(run)}


@router.post("/together/workflow-runs/{run_id}/cancel", dependencies=[Depends(need_any_plan)])
async def cancel_workflow_run(run_id: str, db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    run = await _run_or_404(db, run_id)
    if run.status not in ("waiting", "failed", "approval"):
        raise HTTPException(status_code=409, detail="That run is not waiting.")
    run.status, run.queue, run.resume_at = "stopped", [], None
    run.log = list(run.log or []) + [W._line("Stopped", "You stopped it.")]
    await db.commit()
    return {"run": _run_out(run)}


class ApprovalIn(BaseModel):
    action: str


@router.post("/together/workflow-runs/{run_id}/approve", dependencies=[Depends(need_any_plan)])
async def approve_workflow_run(run_id: str, body: ApprovalIn, request: Request, db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    """The answer to a workflow run that shows the price of a check or enrich: approve (the check starts, inside today's limit) or decline (the run ends, nothing is spent)."""
    require(request, "company", "full")
    if body.action not in ("approve", "decline"):
        raise HTTPException(status_code=400, detail="Say approve or decline.")
    run = await _run_or_404(db, run_id)
    why = await W.answer_approval(db, run, body.action)
    await db.commit()
    if why:
        raise HTTPException(status_code=409, detail=why)
    await db.refresh(run)
    return {"run": _run_out(run)}


class WorkflowTestIn(BaseModel):
    workflow: Dict[str, Any]
    lead_id: str = ""
    force: List[bool] = []  # which way the first ifs go, to show a path the company would not take


@router.post("/together/workflows/test", dependencies=[Depends(need_any_plan)])
async def test_workflow(body: WorkflowTestIn, db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    """Try a workflow on one of your companies: says what each block would do. Nothing is changed or sent."""
    from app.core.tenancy import current_org

    sample = body.lead_id.startswith("sample_")
    if sample:
        lead = W.sample_company(body.lead_id)
    else:
        lead = await db.get(LeadAccount, body.lead_id) if body.lead_id else (await db.execute(select(LeadAccount).order_by(LeadAccount.created_at.desc()).limit(1))).scalars().first()
    if lead is None:
        # Nothing saved (or that company is gone): walk the first made-up company through instead. It is never added to the database.
        sample, lead = True, W.sample_company("sample_1")
    try:
        log, decisions = await W.test_paths(db, current_org(), body.workflow, lead, body.force[:8])
        return {"lead": {"id": lead.id, "name": lead.name, "stage": lead.stage or "new"}, "sample": sample, "log": log, "decisions": decisions}
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err))


@router.get("/together/workflows/test-companies", dependencies=[Depends(need_any_plan)])
async def test_companies(db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    """The latest saved companies, to pick one to try a workflow on."""
    rows = (await db.execute(select(LeadAccount).order_by(LeadAccount.created_at.desc()).limit(8))).scalars().all()
    return {"companies": [{"id": r.id, "name": r.name, "stage": r.stage or "new"} for r in rows],
            "samples": [{"id": k, "name": v["name"], "stage": v["stage"]} for k, v in W.SAMPLE_COMPANIES.items()]}


# ── Meetings that did not happen (LC-6, VC-3) ───────────────────────────────
@router.post("/meetings/{meeting_id}/no-show")
async def mark_no_show(meeting_id: str, request: Request, db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    """The other person did not come. Records it and runs the follow-ups switched on in Settings -> Connections."""
    from app.services.connection_jobs import after_no_show

    require(request, "calcom", "full")
    m = await db.get(Meeting, meeting_id)
    if not m:
        raise HTTPException(status_code=404, detail="That meeting doesn't exist any more.")
    m.outcome = "no_show"
    m.status = "no_show"
    done = await after_no_show(db, current_org(), m)
    await db.commit()
    return {"meeting_id": m.id, "followed_up": done}


@router.post("/together/weekly-summary/send")
async def send_weekly_now(request: Request, db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    """Email this week's numbers to the person who asked, whatever their notification choices are."""
    from app.core.mailer import render, send_system_email
    from app.models.models import Operator

    ent = (await C.availability(db, current_org()))["plugins"]
    nums = await weekly_numbers(db)
    labels = [("new_leads", "New companies saved", "leads"), ("emails_sent", "Emails sent", "leads"), ("replies", "Replies", "leads"),
              ("calls", "Calls made", "voice"), ("conversations", "Conversations", "voice"), ("meetings", "Meetings booked", "voice"),
              ("posts", "Posts published", "social")]
    lines = [f"<b>{nums[k]}</b> {label.lower()}" for k, label, plugin in labels if ent.get(plugin)]
    if not lines:
        raise HTTPException(status_code=400, detail="Add a plugin first. There is nothing to summarise yet.")
    op = await db.get(Operator, current(request).get("operator_id"))
    to = (getattr(op, "email", "") or "").strip()
    if not to:
        raise HTTPException(status_code=400, detail="Your account has no email address. Add one in your profile first.")
    msg = render("Your last 7 days across Outreach", lines, None)
    res = await send_system_email(to, "Your last 7 days across Outreach", msg["html"], msg["text"])
    if not res.get("ok"):
        raise HTTPException(status_code=502, detail="We couldn't send the email just now. Try again in a minute.")
    return {"sent": True, "to": to, "lines": len(lines)}


# ── Reactions that failed (so nothing is lost silently) ─────────────────────
@router.get("/together/failed-events")
async def failed_events(request: Request, db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    from app.models.models import PublicObject

    require(request, "company")
    rows = (await db.execute(select(PublicObject).where(PublicObject.kind == "dead_letter").order_by(PublicObject.created_at.desc()).limit(50))).scalars().all()
    return {"events": [{"id": r.id, "event": (r.data or {}).get("event"), "handler": (r.data or {}).get("handler"),
                        "error": (r.data or {}).get("error"), "at": (r.data or {}).get("at")} for r in rows]}


@router.post("/together/failed-events/{event_id}/retry")
async def retry_failed_event(event_id: str, request: Request, db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    from app.models.models import PublicObject

    require(request, "company", "full")
    row = await db.get(PublicObject, event_id)
    if not row or row.kind != "dead_letter":
        raise HTTPException(status_code=404, detail="That item is already gone.")
    d = row.data or {}
    handler = next((h for h in C.handlers_for(d.get("event", "")) if h.__name__ == d.get("handler")), None)
    if handler is None:
        await db.delete(row)
        await db.commit()
        return {"ok": True, "ran": False}
    error = await C.run_handler(handler, current_org(), d["event"], d.get("payload") or {})
    if error:
        raise HTTPException(status_code=502, detail=f"It failed again: {error}")
    await db.delete(row)
    await db.commit()
    return {"ok": True, "ran": True}


# ── Setup checklist (X-15) ──────────────────────────────────────────────────
@router.get("/together/checklist")
async def checklist(db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    from app.models.models import CompanyProfile, ConnectionRules

    ent = (await C.availability(db, current_org()))["plugins"]
    row = await db.get(ConnectionRules, "default")
    chosen = dict(row.rules or {}) if row else {}
    profile = (await db.execute(select(CompanyProfile).limit(1))).scalars().first()
    mailbox = (await db.execute(select(EmailMailbox.id).where(EmailMailbox.status.in_(("warming", "graduated", "active"))).limit(1))).first()
    steps = [
        {"key": "calendar", "label": "Set your working hours and calendar", "done": bool(profile and getattr(profile, "weekday_start", None)), "needs": ["voice"]},
        {"key": "call_window", "label": "Choose your calling hours", "done": bool(profile and getattr(profile, "call_hours_policy", None)), "needs": ["voice"]},
        {"key": "mailbox", "label": "Connect a mailbox", "done": bool(mailbox), "needs": ["leads"]},
        {"key": "gap", "label": "Choose how long to wait before contacting a company again", "done": "recontact_days" in chosen, "needs": []},
        {"key": "followups", "label": "Decide which follow-ups run by themselves", "done": any(k in chosen for k in ("interested_email", "no_answer_email", "stop_on_booking")), "needs": []},
    ]
    for s in steps:
        s["available"] = all(ent.get(p) for p in s["needs"])
    return {"steps": steps, "done": sum(1 for s in steps if s["done"] or not s["available"]), "total": len(steps)}


# ── Weekly summary (X-16) ───────────────────────────────────────────────────
async def weekly_numbers(db: AsyncSession, days: int = 7) -> Dict[str, int]:
    since = datetime.utcnow() - timedelta(days=days)
    calls = (await db.execute(select(func.count(CallLog.id)).where(CallLog.created_at >= since))).scalar() or 0
    spoke = (await db.execute(select(func.count(CallLog.id)).where(CallLog.created_at >= since, CallLog.outcome.in_(("contacted", "meeting_booked", "callback_requested"))))).scalar() or 0
    meetings = (await db.execute(select(func.count(Meeting.id)).where(Meeting.created_at >= since))).scalar() or 0
    emails = (await db.execute(select(func.count(EmailMessage.id)).where(EmailMessage.created_at >= since, EmailMessage.is_warmup.is_(False)))).scalar() or 0
    replies = (await db.execute(select(func.count(EmailMessage.id)).where(EmailMessage.replied_at >= since))).scalar() or 0
    leads = (await db.execute(select(func.count(LeadAccount.id)).where(LeadAccount.created_at >= since))).scalar() or 0
    posts = (await db.execute(select(func.count(SocialPost.id)).where(SocialPost.status == "published", SocialPost.created_at >= since))).scalar() or 0
    return {"new_leads": int(leads), "emails_sent": int(emails), "replies": int(replies), "calls": int(calls), "conversations": int(spoke),
            "meetings": int(meetings), "posts": int(posts)}


@router.get("/together/weekly-summary")
async def weekly_summary(db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    ent = (await C.availability(db, current_org()))["plugins"]
    nums = await weekly_numbers(db)
    shown = {"new_leads": ent.get("leads"), "emails_sent": ent.get("leads"), "replies": ent.get("leads"), "calls": ent.get("voice"),
             "conversations": ent.get("voice"), "meetings": ent.get("voice"), "posts": ent.get("social")}
    return {"numbers": {k: v for k, v in nums.items() if shown.get(k)}, "days": 7}


# ── Filling in links for data that already exists (P1 backfill) ─────────────
@router.post("/together/backfill")
async def backfill(request: Request, dry_run: bool = True, db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    """Links existing call targets and call logs to saved companies by phone, and saved companies to contact records.
    Never overwrites a link that is already there. Run with dry_run=true first to see the counts."""
    require(request, "company", "full")
    leads = (await db.execute(select(LeadAccount))).scalars().all()
    by_phone = {}
    for a in leads:
        d = C.normalize_phone_digits(lead_phone(a))
        if len(d) >= 9:
            by_phone.setdefault(d, a)
    registry = [{"id": r.id, "canonical_name": r.canonical_name, "aliases": r.aliases or [], "phones": r.phones or [], "websites": r.websites or [],
                 "do_not_call": bool(r.do_not_call)} for r in (await db.execute(select(ContactRegistry))).scalars().all()]
    counts = {"prospects_linked": 0, "calls_linked": 0, "leads_matched_to_contacts": 0}
    for p in (await db.execute(select(Prospect).where(Prospect.lead_id.is_(None)))).scalars().all():
        hit = by_phone.get(C.normalize_phone_digits(p.phone or ""))
        if hit:
            counts["prospects_linked"] += 1
            if not dry_run:
                p.lead_id = hit.id
    for c in (await db.execute(select(CallLog).where(CallLog.lead_id.is_(None)))).scalars().all():
        reg = c.registry_id
        hit = None
        if reg:
            hit = next((a for a in leads if a.registry_id == reg), None)
        if hit is None and c.canonical_name:
            hit = next((a for a in leads if (a.name or "").strip().lower() == c.canonical_name.strip().lower()), None)
        if hit:
            counts["calls_linked"] += 1
            if not dry_run:
                c.lead_id = hit.id
    for a in leads:
        if a.registry_id:
            continue
        m = match_lead_to_registry(a, registry)
        if m and m.get("registryId"):
            counts["leads_matched_to_contacts"] += 1
            if not dry_run:
                a.registry_id = m["registryId"]
    if not dry_run:
        await db.commit()
    return {"dry_run": dry_run, **counts}
