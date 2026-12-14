"""Error codes for AI work: what users see, and what Outreach staff are told.

Users see the code and a plain message (never the provider, its key or its raw error). Staff
see the code with the full detail: an owner-portal banner and one digest email to staff admins (send_digest),
for the codes only staff can fix (our key or provider account, a model that is gone, anything
unknown). Failed AI work is never charged.

USR-.. are on the user's side (they can fix it); AI-.. are ours.
"""
from __future__ import annotations

import logging
import os
import re
import uuid
from datetime import datetime, timedelta
from html import escape
from typing import Any, Dict, List, Optional
from urllib.parse import quote

from sqlalchemy.future import select

logger = logging.getLogger("ai_errors")

CODES: Dict[str, str] = {
    "USR-01": "Not enough credits. Top up, or write fewer posts at once.",
    "USR-02": "Too many posts in one go. Split the plan into smaller batches.",
    "USR-03": "The AI's safety rules blocked this topic. Change the wording and try again.",
    "USR-04": "The brief is too long. Shorten it and try again.",
    "USR-05": "Your company profile is missing. Fill it in (name and what you do) so the AI can write for you.",
    "USR-06": "Too many AI jobs are running for your company. Wait for one to finish and try again.",
    "AI-01": "The AI service is busy right now. Nothing was charged; try again in a few minutes.",
    "AI-02": "The AI service is unavailable on our side. Nothing was charged; our team has been told.",
    "AI-03": "The AI model is unavailable. Nothing was charged; our team has been told.",
    "AI-04": "The AI took too long to answer. Nothing was charged; try again.",
    "AI-99": "Something went wrong. Nothing was charged; our team has been told.",
    # Staff only (never shown to customers).
    "BILL-01": "Call minutes we charged and Telnyx's billed minutes disagree for a month.",
    "DS-01": "A Data Source run stalled (no progress for a while) and was paused automatically.",
    "DS-02": "A register that is updated on a schedule (Food Hygiene, ICO, Charity Commission) is more than three days overdue.",
    "DS-03": "A register's scheduled update failed. It is tried again by itself at the next check.",
    "USR-07": "Your credits couldn't be checked just now, so a larger job was not started. Try again in a minute.",
    "USR-08": "Your plan's fair-use limit for this billing period is reached, so paid lookups are paused. Top up to carry on.",
    "USR-09": "This is more than your plan allows. Upgrade your plan for more.",
    "CAP-01": "A company has used most or all of its plan's fair-use cost cap for this billing period.",
    "PRICE-01": "A paid provider is being used with no price set, so its cost counts as $0 in margins and reports. Set it on Model Pricing.",
    "CON-01": "A company pressed Test on a Leads connector and the provider's check failed. Check the key on the Providers page.",
    "PRV-01": "An outside provider failed several times in a row, so the app stopped calling it for a few minutes (it tries again by itself). Check its key and balance on the Providers page.",
    "BUD-01": "A supplier has used most or all of its monthly budget. See Providers → Monthly budgets; with \"pause at the limit\" on, it is no longer called.",
    "SIGN-01": "Many new companies signed up in the last hour. Check they are real people; past SIGNUP_MAX_PER_HOUR, sign-up pauses for the hour.",
    "CFG-01": "The server's settings have problems to fix before a public launch (Stripe test keys, a weak signing key...). See GET /admin-api/config-check.",
    "BL-01": "Stripe's messages are arriving late or not at all: a company kept needing its plan or credits put right after renewals, or the webhook has gone quiet. The daily check already fixed what it found.",
    "CRED-01": "A company's credits failed the nightly check (added, used and expired do not add up).",
    "REG-01": "The Companies House live feed has gone quiet. The monthly change reports depend on it.",
    "BAL-01": "A provider account we pay for is running low. Top it up before it runs out.",
    "BAL-02": "A provider account we pay for is almost empty: calls or lookups on it stop when it runs out.",
}
STAFF_CODES = {"AI-02": "urgent", "AI-03": "alert", "AI-99": "alert", "DS-01": "alert", "DS-02": "alert", "DS-03": "alert", "BL-01": "alert", "PRICE-01": "alert", "CAP-01": "alert", "CON-01": "alert", "CFG-01": "alert", "SIGN-01": "alert", "PRV-01": "alert", "BUD-01": "alert",
               "CRED-01": "alert", "REG-01": "alert", "BAL-01": "alert", "BAL-02": "urgent"}
ALERTS_KEY = "staff_alerts"
MAX_ALERTS = 100
DIGEST_EVERY = timedelta(hours=1)  # one email with every new alert in this time; an urgent one goes at the next tick
DIGEST_TICK_SECONDS = 300
_PAGE_BY_PREFIX = {"PRICE": "balances", "BAL": "balances", "BUD": "providers", "PRV": "providers", "CON": "providers",
                   "BL": "billing", "BILL": "billing", "SIGN": "clients"}
_CLIENT_PREFIXES = ("CAP", "CRED", "BL")

_RULES = [
    ("USR-03", r"safety|content[ _-]?policy|content_filter|moderation|flagged|refus|not allowed to generate|nsfw"),
    ("USR-04", r"context[ _-]?length|too many tokens|maximum context|prompt is too long|too long"),
    ("AI-04", r"timed? ?out|timeout|no reply within|no image within|deadline"),
    ("AI-02", r"\b401\b|\b403\b|invalid[ _-]?(api[ _-]?)?key|unauthori[sz]ed|authentication|incorrect api key|"
              r"insufficient[ _-]?quota|billing|credit balance|payment required|\b402\b|no key|not available right now"),
    ("AI-03", r"model.{0,40}(not found|does not exist|unavailable|deprecated|decommission|not supported)|unknown model|"
              r"model_not_found"),
    ("AI-01", r"\b429\b|\b5\d\d\b|rate[ _-]?limit|overloaded|busy|unavailable|temporar|connection|try again"),
]


def classify(detail: str) -> str:
    """The code for a provider error's text."""
    text = (detail or "").lower()
    for code, pattern in _RULES:
        if re.search(pattern, text):
            return code
    return "AI-99"


def message(code: str, ref: str = "") -> str:
    """What the user sees: "AI-01: The AI service is busy…" (AI-99 with its reference)."""
    text = f"{code}: {CODES.get(code, CODES['AI-99'])}"
    return f"{text} Reference {ref}." if ref else text


def code_of(text: Optional[str]) -> str:
    m = re.match(r"\s*((?:USR|AI)-\d\d)\b", text or "")
    return m.group(1) if m else ""


def new_ref() -> str:
    return f"ERR-{uuid.uuid4().hex[:8].upper()}"


async def failure(detail: str, what: str = "AI work") -> str:
    """The user's message for a failed AI job. An unknown error gets a reference the user can
    quote, and staff are told with it (provider key and model problems are reported as they
    happen, by provider_failed, even when the backup saves the job)."""
    code = classify(detail)
    ref = new_ref() if code == "AI-99" else ""
    logger.warning(f"[ai-errors] {code} {ref} {what}: {detail}")
    if code == "AI-99":
        await alert_staff(code, f"{what}: {detail}", ref=ref)
    return message(code, ref)


async def provider_failed(kind: str, slot: str, detail: str) -> None:
    """A provider slot failed (platform_ai.note): staff are told when it is a key, account or
    model problem, whether or not the backup then did the work."""
    code = classify(detail)
    if code in ("AI-02", "AI-03"):
        await alert_staff(code, f"{kind} AI ({slot}): {detail}")


# ── Staff alerts ───────────────────────────────────────────────────────────
async def alert_staff(code: str, detail: str, *, ref: str = "", org_id: Optional[str] = None) -> None:
    """Record an alert for the owner portal banner; staff get it in the next digest email (send_digest),
    never one email per alert. Own session; never raises."""
    from app.core.tenancy import current_org, system_scope
    from app.database import AsyncSessionLocal
    from app.services.credits import _get_doc, _put_doc

    org = org_id or current_org()
    now = datetime.utcnow()
    try:
        with system_scope():
            async with AsyncSessionLocal() as db:
                await _lock_alerts(db)
                doc = await _get_doc(db, ALERTS_KEY)
                items: List[Dict[str, Any]] = list(doc.get("items") or [])
                text = str(detail)[:1000]
                # The same alert again while the last one is still unseen (a restart re-running the config check, say) updates
                # that one: how many times, and when it was last seen. A new reference is a new incident, so it gets its own row.
                same = next((a for a in items if not a.get("seen") and a.get("code") == code and a.get("org") == org
                             and a.get("detail") == text and (a.get("ref") or "") == (ref or "")), None)
                if same:
                    items.remove(same)
                    same.setdefault("first_at", same.get("at"))
                    same["count"] = int(same.get("count") or 1) + 1
                    same["at"] = now.isoformat(timespec="seconds")
                    items.insert(0, same)
                else:
                    items.insert(0, {"id": uuid.uuid4().hex[:12], "code": code, "level": STAFF_CODES.get(code, "alert"),
                                     "org": org, "detail": text, "ref": ref, "at": now.isoformat(timespec="seconds"),
                                     "seen": False, "mailed": False})
                doc["items"] = items[:MAX_ALERTS]
                await _put_doc(db, ALERTS_KEY, doc)
                await db.commit()
    except Exception as err:
        logger.warning(f"[ai-errors] could not record a staff alert: {err}")


async def _staff_emails() -> List[str]:
    """Every active staff_admin, plus the bootstrap STAFF_ADMIN_EMAIL if set -- the same owner
    list credit_awards.py emails for spend-limit notices, so a low-balance alert never depends
    on one person's inbox or one env var nobody rotates when staff changes."""
    from app.core.tenancy import system_scope
    from app.database import AsyncSessionLocal
    from app.models.models import StaffUser

    out = [(os.getenv("STAFF_ADMIN_EMAIL") or "").strip()]
    try:
        with system_scope():
            async with AsyncSessionLocal() as db:
                out += [s.email for s in (await db.execute(select(StaffUser).where(
                    StaffUser.role == "staff_admin", StaffUser.is_active.is_not(False)))).scalars().all()]
    except Exception as err:
        logger.warning(f"[ai-errors] could not list staff admins: {err}")
    seen, uniq = set(), []
    for e in out:
        e = (e or "").strip().lower()
        if e and e not in seen:
            seen.add(e)
            uniq.append(e)
    return uniq


def _webhook_url() -> str:
    """Where Stripe must send its messages. Written out when the server knows its own address; no <angle brackets>, an email drops them."""
    from app.config import settings

    base = (settings.PUBLIC_BASE_URL or "").rstrip("/")
    return f"{base}/api/billing/webhook" if base else "https://YOUR-DOMAIN/api/billing/webhook (your site's address, then /api/billing/webhook)"


def alert_page(code: str, org: str) -> str:
    """The owner-portal page that deals with an alert: /admin/<this>."""
    prefix = code.split("-")[0]
    if prefix in _CLIENT_PREFIXES and org and org != "platform":
        return f"clients/{quote(org, safe='')}"
    return _PAGE_BY_PREFIX.get(prefix, "dashboard")


def _digest_line(a: Dict[str, Any], base: str) -> str:
    code, org = a.get("code", ""), a.get("org") or ""
    urgent = a.get("level") == "urgent"
    head = f'<b style="color:{"#C0262D" if urgent else "#12141C"}">{escape(code)}</b>'
    who = f" &middot; {escape(org)}" if org else ""
    times = f" &middot; {int(a['count'])} times" if int(a.get("count") or 1) > 1 else ""
    ref = f" &middot; Reference {escape(a['ref'])}" if a.get("ref") else ""
    link = (f' &middot; <a href="{escape(f"{base}/admin/{alert_page(code, org)}", quote=True)}" style="color:#3457D5;font-weight:600">Open issue page</a>'
            if base else "")
    out = f"{head}{who}{times}{ref}{link}<br>{escape(CODES.get(code, ''))}<br><span style=\"color:#5B6070\">{escape(str(a.get('detail') or '')[:500])}</span>"
    if code.startswith("BL"):
        out += f"<br><span style=\"color:#5B6070\">In Stripe open Developers &rarr; Webhooks: the endpoint must be {escape(_webhook_url())} and its signing secret must be STRIPE_WEBHOOK_SECRET on the server.</span>"
    return out


async def _lock_alerts(db) -> None:
    """Holds the alerts row so alert_staff and send_digest never overwrite each other's write."""
    from app.models.models import AppSetting

    await db.execute(select(AppSetting.id).where(AppSetting.id == ALERTS_KEY).with_for_update())


async def send_digest(force: bool = False) -> int:
    """One email with every alert not yet mailed, at most every DIGEST_EVERY (an urgent one goes now); returns how many."""
    from app.core.tenancy import system_scope
    from app.database import AsyncSessionLocal
    from app.services.credits import _get_doc, _put_doc

    now = datetime.utcnow()
    with system_scope():
        async with AsyncSessionLocal() as db:
            await _lock_alerts(db)
            doc = await _get_doc(db, ALERTS_KEY)
            pending = [a for a in doc.get("items") or [] if not a.get("seen") and a.get("mailed") is False]
            if not pending:
                return 0
            last = doc.get("digest_at")
            due = force or not last or datetime.fromisoformat(last) <= now - DIGEST_EVERY or any(a.get("level") == "urgent" for a in pending)
            if not due:
                return 0
            for a in pending:
                a["mailed"] = True
            doc["digest_at"] = now.isoformat()
            await _put_doc(db, ALERTS_KEY, doc)
            await db.commit()
    await _email_digest(pending)
    return len(pending)


async def _email_digest(items: List[Dict[str, Any]]) -> None:
    recipients = await _staff_emails()
    if not recipients:
        return
    try:
        from app.config import settings
        from app.core.mailer import render_owner, send_system_email

        items = sorted(items, key=lambda a: (a.get("level") != "urgent", a.get("at") or ""))
        urgent = sum(1 for a in items if a.get("level") == "urgent")
        n = len(items)
        subject = f"{'URGENT: ' if urgent else ''}Outreach: {n} new alert{'s' if n != 1 else ''} to look at"
        base = (settings.PUBLIC_BASE_URL or "").rstrip("/")
        intro = (f"{n} alert{'s' if n != 1 else ''} came in since the last email"
                 + (f", {urgent} of them urgent" if urgent else "") + ". Each has a link to the page where it is fixed.")
        lines = [intro, *(_digest_line(a, base) for a in items)]
        msg = render_owner(subject, lines, page="dashboard", button_label="See every alert")
        for to in recipients:
            await send_system_email(to, subject, msg["html"], msg["text"])
    except Exception as err:
        logger.warning(f"[ai-errors] staff digest email failed: {err}")


async def alerts(db) -> List[Dict[str, Any]]:
    from app.services.credits import _get_doc

    return list((await _get_doc(db, ALERTS_KEY)).get("items") or [])


async def dismiss(db, alert_id: str) -> int:
    """Mark one alert seen ("all": every alert). Returns how many."""
    from app.services.credits import _get_doc, _put_doc

    doc = await _get_doc(db, ALERTS_KEY)
    n = 0
    for a in doc.get("items") or []:
        if not a.get("seen") and (alert_id == "all" or a.get("id") == alert_id):
            a["seen"] = True
            n += 1
    if n:
        await _put_doc(db, ALERTS_KEY, doc)
    return n
