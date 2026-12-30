"""Email campaigns in the public API: the AI drafts a sequence, someone approves it, and only then does it send.

A campaign made here stays a draft until it is approved (by link, email, the app's Start button or the API).
It uses the app's own campaign, mailbox, suppression and sending rules, and the same credits per email sent.
"""
from __future__ import annotations

import asyncio
import html
import logging
import re
import time
import uuid
from datetime import datetime
from types import SimpleNamespace
from typing import Any, Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.core.tenancy import org_scope
from app.database import AsyncSessionLocal, get_db
from app.models.models import (EmailCampaign, EmailEnrollment, EmailMailbox, EmailMessage, EmailSequenceStep, LeadAccount, PublicObject)
from app.public_api import links
from app.public_api.core import V1Route, app_call, authorize, fail, is_test, page_args, page_of

logger = logging.getLogger("public_api.email")
router = APIRouter(prefix="/email", tags=["Email campaigns"], route_class=V1Route)

SANDBOX = "cp_test_"
SENDING = ("warming", "active", "graduated")
SEND_STATUSES = ("connected", "warming", "active", "graduated")  # one-to-one email may go from any of these (no warm-up wait)
TEST_MAILBOX = {"id": "mb_test", "email": "test@example.com"}  # what a test key sees
REASON_TEXT = {
    "paused": "it is paused", "connection_failed": "its login is failing", "warmup_not_started": "its warm-up has not been started",
    "spf_missing": "its SPF record is missing", "dkim_missing": "its DKIM record is missing (or choose to send without it in the app)",
    "daily_cap_reached": "it has reached its daily limit",
}


def daily_ceiling(m: EmailMailbox) -> int:
    """How many one-to-one emails a mailbox may send in a day (the same ceiling /v1/email/send has always used)."""
    return max(m.max_daily_target or 40, 40)


def mailbox_block(m: EmailMailbox, sent_today: int) -> Optional[str]:
    """Why a one-to-one email cannot go from this mailbox now (a reason code), or None when it can."""
    if m.status in ("paused", "disabled"):
        return "paused"
    if m.status not in SEND_STATUSES:
        return "connection_failed"
    if not m.spf_verified:
        return "spf_missing"
    if not (m.dkim_verified or m.dkim_override):
        return "dkim_missing"
    if sent_today >= daily_ceiling(m):
        return "daily_cap_reached"
    return None


def mailbox_state(m: EmailMailbox, reason: Optional[str]) -> str:
    """sending | warming_up | paused | not_started | needs_attention."""
    if m.status in ("paused", "disabled"):
        return "paused"
    if m.status == "error" or reason in ("spf_missing", "dkim_missing", "connection_failed"):
        return "needs_attention"
    if m.status == "connected":
        return "not_started"
    return "warming_up" if m.status == "warming" else "sending"


def mailbox_view(m: EmailMailbox, sent_today: int) -> Dict[str, Any]:
    reason = mailbox_block(m, sent_today)
    return {"id": m.id, "email": m.email, "status": mailbox_state(m, reason), "can_send": reason is None,
            "reason": (f"{REASON_TEXT[reason][0].upper()}{REASON_TEXT[reason][1:]}" if reason else None), "reason_code": reason,
            "daily_cap": daily_ceiling(m), "sent_today": sent_today,
            "spf": "ok" if m.spf_verified else "missing",
            "dkim": "ok" if m.dkim_verified else ("skipped" if m.dkim_override else "missing")}


def mailbox_settings_url() -> str:
    return f"{links.public_base()}/leadgen/mailboxes"


async def sent_today_by_mailbox(db: AsyncSession, boxes: List[EmailMailbox]) -> Dict[str, int]:
    from app.services.email_dispatcher import day_log

    return {m.id: (await day_log(db, m.id)).sent_count or 0 for m in boxes}


def find_mailbox(boxes: List[Any], mailbox_id: Optional[str] = None, address: Optional[str] = None) -> Optional[Any]:
    """The mailbox the caller named, by id or by address (any letter case). Both given must be the same one (422).
    Only this company's mailboxes are in `boxes`, so another company's is found as 'not there'. None when nothing was named."""
    mailbox_id, address = (mailbox_id or "").strip(), (address or "").strip().lower()
    if not mailbox_id and not address:
        return None
    by_id = next((m for m in boxes if m.id == mailbox_id), None) if mailbox_id else None
    by_addr = next((m for m in boxes if (m.email or "").lower() == address), None) if address else None
    if (mailbox_id and by_id is None) or (address and by_addr is None):
        fail(422, "mailbox_not_found", "No mailbox with that id or address is connected.",
             valid=[{"id": m.id, "email": m.email} for m in boxes])
    if by_id is not None and by_addr is not None and by_id.id != by_addr.id:
        fail(422, "mailbox_mismatch", "`mailbox_id` and `from` name different mailboxes. Send one of them, or make them the same mailbox.",
             mailbox_id=by_id.id, from_mailbox_id=by_addr.id)
    return by_id or by_addr


async def _visible_mailboxes(db: AsyncSession, ctx: Dict[str, Any]) -> List[Any]:
    """The company's mailboxes, or the one pretend mailbox a test key has."""
    if is_test(ctx):
        return [SimpleNamespace(**TEST_MAILBOX)]
    return list((await db.execute(select(EmailMailbox).order_by(EmailMailbox.created_at))).scalars().all())
MAX_LEADS = 1000
_TASKS: set = set()


# ── Request bodies ───────────────────────────────────────────────────────────
class StepIn(BaseModel):
    subject: str = Field("", max_length=300)
    body: str = Field(..., min_length=1, max_length=10000, description="Use {{firstName}}, {{lastName}} and {{company}} to personalise")
    delay_days: int = Field(0, ge=0, le=60, description="Days to wait after the email before it (ignored for the first email)")


class LeadIn(BaseModel):
    email: str
    first_name: str = ""
    last_name: str = ""
    company: str = ""
    facts: List[str] = Field(default_factory=list, max_length=8, description="What you know about this company, one short sentence each. The opening line is written only from these and the company register")
    company_number: str = Field("", max_length=40, description="The company registration number, so we can match the company register exactly")
    website: str = Field("", max_length=200, description="The company website, used to match the company register when it belongs to exactly one registered company")


class ScheduleIn(BaseModel):
    sending_window_start: str = "09:00"
    sending_window_end: str = "17:00"
    days_of_week: List[int] = Field(default_factory=lambda: [1, 2, 3, 4, 5], description="1 = Monday ... 7 = Sunday")
    min_delay_seconds: int = Field(120, ge=30, le=3600, description="Pause between two emails from the same mailbox")


class CreateIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    goal: Optional[str] = Field(None, max_length=2000, description="What the emails should achieve; the AI writes them. Leave out if you send your own `steps`.")
    audience: Optional[str] = Field(None, max_length=500, description="Who they go to, e.g. practice managers")
    emails: int = Field(3, ge=1, le=5, description="How many emails in the sequence (AI-written)")
    personalise: bool = Field(False, description="Write an opening line for each person from their `facts` and the company register. 1 Leads credit per 5 lines written; a line the facts don't back up is dropped and not charged")
    sender_name: Optional[str] = Field(None, max_length=80)
    steps: Optional[List[StepIn]] = Field(None, max_length=8, description="Your own emails instead of AI-written ones")
    leads: Optional[List[LeadIn]] = Field(None, max_length=MAX_LEADS)
    lead_ids: Optional[List[str]] = Field(None, max_length=MAX_LEADS, description="Saved leads (GET /v1/leads) that have an email")
    mailbox_ids: Optional[List[str]] = Field(None, description="Which mailboxes send (ids from GET /v1/email/mailboxes). Default: your ready mailboxes")
    mailbox_id: Optional[str] = Field(None, description="The same, for a single mailbox")
    schedule: ScheduleIn = Field(default_factory=ScheduleIn)
    approvers: Optional[List[str]] = Field(None, max_length=10, description="Emails to ask for approval instead of your usual approvers")


class RegenerateIn(BaseModel):
    instruction: str = Field(..., min_length=3, max_length=1000, description="What to change, e.g. shorter and less formal")


class EditIn(BaseModel):
    name: Optional[str] = Field(None, max_length=120)
    steps: Optional[List[StepIn]] = Field(None, max_length=8)
    schedule: Optional[ScheduleIn] = None
    regenerate: Optional[RegenerateIn] = None
    action: Optional[Literal["pause", "resume"]] = None


class DecisionIn(BaseModel):
    decision: Literal["approve", "reject"]
    note: Optional[str] = Field(None, max_length=1000)


# ── Helpers ──────────────────────────────────────────────────────────────────
def _by(ctx: Dict[str, Any]) -> str:
    return f"api:{(ctx.get('name') or 'key')[:40]}"


async def _approval(db: AsyncSession, campaign_id: str) -> Optional[PublicObject]:
    return await db.get(PublicObject, f"emailappr_{campaign_id}")


def public_status(camp: EmailCampaign, appr: Optional[PublicObject]) -> str:
    a = (appr.data or {}).get("status") if appr else None
    if a == "drafting":
        return "drafting"
    if a == "failed":
        return "failed"
    if camp.status == "running":
        return "sending"
    if camp.status == "paused":
        return "paused" if a == "approved" else "needs_approval"
    if camp.status == "completed":
        return "completed"
    return {"needs_approval": "needs_approval", "rejected": "rejected", "approved": "approved"}.get(a or "", "needs_approval")


async def view(db: AsyncSession, camp: EmailCampaign, org: str) -> Dict[str, Any]:
    from app.api.email_outreach import _campaign_out

    appr = await _approval(db, camp.id)
    d = dict(appr.data or {}) if appr else {}
    out = await _campaign_out(db, camp, False)
    boxes = (await db.execute(select(EmailMailbox).where(EmailMailbox.id.in_(camp.mailbox_ids or [])))).scalars().all() if camp.mailbox_ids else []
    active = (out.get("lead_status") or {}).get("active", 0)
    lines = [{"email": e.email, "company": e.company, "line": (e.vars or {}).get("personal_line", ""), "based_on": (e.vars or {}).get("line_facts") or []}
             for e in (await db.execute(select(EmailEnrollment).where(EmailEnrollment.campaign_id == camp.id).order_by(EmailEnrollment.created_at))).scalars().all()
             if (e.vars or {}).get("personal_line")]
    return {
        "id": camp.id, "name": camp.name, "status": public_status(camp, appr),
        "steps": [{"step": s["step"], "subject": s["subject"], "body": s["body"], "delay_days": s["delay_days"]} for s in out["steps"]],
        "leads": out["leads"], "lead_status": out["lead_status"], "skipped": d.get("skipped") or {},
        "mailboxes": [{"id": m.id, "email": m.email, "status": m.status} for m in boxes],
        "mailbox_ids": list(camp.mailbox_ids or []),
        "schedule": {"sending_window_start": camp.sending_window_start, "sending_window_end": camp.sending_window_end,
                     "days_of_week": camp.days_of_week or [], "min_delay_seconds": camp.min_delay_seconds},
        "stats": {"sent": out["sent"], "replied": out["replied"], "bounced": out["bounced"], "reply_rate": out["reply_rate"]},
        "estimated_credits": active * len(out["steps"]),
        "approved_by": d.get("approved_by"), "note": d.get("note"), "error": d.get("error"),
        "warnings": d.get("warnings") or [],  # anything in the AI-written emails the facts you gave do not back up: check before approving
        "personal_lines": lines[:200],  # the opening line written for each person, with the facts it came from
        "preview_url": links.preview_url("campaign", camp.id, org), "created_at": out["created_at"],
    }


async def _campaign(db: AsyncSession, campaign_id: str) -> EmailCampaign:
    camp = (await db.execute(select(EmailCampaign).where(EmailCampaign.id == campaign_id))).scalars().first()
    if not camp:
        fail(404, "not_found", f"Campaign '{campaign_id}' not found.")
    return camp


# ── Writing the emails (the app's own AI drafter) ────────────────────────────
async def draft_steps(db: AsyncSession, ctx: Dict[str, Any], goal: str, audience: str, count: int, sender: str,
                      current: Optional[List[Dict[str, str]]] = None, instruction: str = "", personalise: bool = False) -> List[Dict[str, Any]]:
    """Write (or rewrite) the sequence. Raises ApiError when the writing AI is unavailable: never invented copy."""
    from app.api.email_outreach import _profile
    from app.services import email_writer as W

    # The writer may use only: the organisation's company profile, and what this request says (goal, audience,
    # sender). Anything else it adds, such as a figure or a customer name, is caught and reported as a warning.
    profile = await _profile(db, ctx, need=False)
    profile["sender_name"] = sender or profile.get("sender_name") or ""
    profile["sells"] = profile.get("sells") or goal
    profile["audience"] = audience or profile.get("audience") or ""
    try:
        if current and instruction:
            out = []
            for i, have in enumerate(current):
                r = await W.refine(db, profile, have["subject"], have["body"], "custom", instruction)
                out.append({"subject": r["subject"] if i == 0 or have["subject"] else "", "body": r["body"], "delay_days": 0 if i == 0 else (3 if i == 1 else 4),
                            "warnings": r["warnings"]})
            return out
        steps = await W.draft_sequence(db, profile, f"Audience: {audience}" if audience else "", count=count, personalise=personalise, goal=goal)
    except W.WriterUnavailable:
        fail(502, "ai_unavailable", "The writing AI is not available right now, so nothing was written. Try again in a minute, or send your own `steps`.")
    return [{"subject": (s["subject"] or f"Following up ({i})")[:300], "body": s["body"], "delay_days": s["delay_days"], "warnings": s["warnings"]}
            for i, s in enumerate(steps, 1)]


async def _store_steps(db: AsyncSession, camp: EmailCampaign, steps: List[Dict[str, Any]]) -> None:
    from app.api.email_outreach import StepBody, _save_steps

    await _save_steps(db, camp, [StepBody(delay_days=s.get("delay_days", 0), delay_hours=0, subject=s["subject"], body=s["body"]) for s in steps])


async def _set_approval(db: AsyncSession, campaign_id: str, **fields: Any) -> PublicObject:
    appr = await _approval(db, campaign_id)
    if appr is None:
        appr = PublicObject(id=f"emailappr_{campaign_id}", kind="email_approval", data={"sent": []})
        db.add(appr)
        await db.flush()
    appr.data = {**(appr.data or {}), **fields}
    return appr


async def _background_draft(org: str, ctx: Dict[str, Any], campaign_id: str, goal: str, audience: str, count: int, sender: str,
                            current: Optional[List[Dict[str, str]]] = None, instruction: str = "", personalise: bool = False,
                            write_emails: bool = True) -> None:
    from app.public_api.core import ApiError

    try:
        with org_scope(org):
            async with AsyncSessionLocal() as db:
                camp = await _campaign(db, campaign_id)
                warnings: List[str] = []
                if write_emails:
                    try:
                        steps = await draft_steps(db, ctx, goal, audience, count, sender, current, instruction, personalise)
                    except ApiError as err:
                        await _set_approval(db, campaign_id, status="failed", error=err.message)
                        await db.commit()
                        return
                    await _store_steps(db, camp, steps)
                    warnings = [f"Email {i}: {w}" for i, s in enumerate(steps, 1) for w in s.get("warnings", [])]
                if personalise:
                    warnings += await _write_lines(db, ctx, camp, sender, goal, audience)
                await _set_approval(db, campaign_id, status="needs_approval", error=None, warnings=warnings)
                await db.commit()
    except Exception:
        logger.exception(f"[public-api] drafting campaign {campaign_id} failed")
        try:
            with org_scope(org):
                async with AsyncSessionLocal() as db:
                    await _set_approval(db, campaign_id, status="failed", error="The emails could not be written. Try again.")
                    await db.commit()
        except Exception:
            pass


async def _write_lines(db: AsyncSession, ctx: Dict[str, Any], camp: EmailCampaign, sender: str, goal: str, audience: str) -> List[str]:
    """An opening line for each person, from their own facts and the company register. Returns notes for the approver.
    Charged only for lines actually written; nothing is written for someone we hold no facts about."""
    from types import SimpleNamespace as NS

    from app.api.email_outreach import _profile
    from app.models.models import EmailSequenceStep
    from app.services import credits as credit
    from app.services import email_writer as W

    await db.flush()  # the emails just saved must be visible to the query below
    steps = (await db.execute(select(EmailSequenceStep).where(EmailSequenceStep.campaign_id == camp.id))).scalars().all()
    if not any(re.search(r"\{\{\s*personal_?line\s*\}\}", f"{s.subject}\n{s.body_template}", re.I) for s in steps):
        return ["Opening lines were skipped: none of the emails uses {{personal_line}}."]
    profile = await _profile(db, ctx, need=False)
    profile["sender_name"] = sender or profile.get("sender_name") or ""
    profile["sells"] = profile.get("sells") or goal
    profile["audience"] = audience or profile.get("audience") or ""
    enrolled = (await db.execute(select(EmailEnrollment).where(EmailEnrollment.campaign_id == camp.id))).scalars().all()
    todo, owners = [], []
    for e in enrolled:
        extra = dict(e.vars or {})
        biz = await W.register_match(db, extra.get("company_number", ""), extra.get("website", ""), e.email)
        acct = NS(name=e.company or "", contact_name=f"{e.first_name} {e.last_name}".strip(), contact_title="", region="", industry="", research=None)
        facts = W.recipient_facts(acct, biz, extra.get("facts"))
        if facts:
            todo.append((acct, facts))
            owners.append(e)
    if not todo:
        return ["No opening lines were written: none of your leads has facts, and none matched the company register."]
    ref = f"email_write:{camp.id}"
    ok, _why = await credit.hold(db, [{"item": "lead_email_write", "quantity": len(todo) / W.PER_CREDIT, "ref": ref, "note": "Opening lines for a campaign (held)"}])
    if not ok:
        await db.commit()
        return ["Opening lines were skipped: not enough Leads credits. Top up and ask for a rewrite to try again."]
    results = await W.personalise_many(db, profile, todo)
    made = 0
    for e, r in zip(owners, results):
        if r["line"]:
            e.vars = {**(e.vars or {}), "personal_line": r["line"], "line_facts": r["facts"]}
            made += 1
    await credit.release(db, [ref])
    await credit.charge(db, "lead_email_write", made / W.PER_CREDIT, ref, f"Opening lines for a campaign: {made}")
    await db.commit()
    notes = []
    if made < len(enrolled):
        notes.append(f"{made} of {len(enrolled)} people got an opening line. The others had nothing solid to write from, so their emails open without one.")
    return notes


def _spawn(coro) -> None:
    task = asyncio.get_running_loop().create_task(coro)
    _TASKS.add(task)
    task.add_done_callback(_TASKS.discard)


# ── Actions shared by the routes and the preview page ────────────────────────
async def create_campaign(db: AsyncSession, request: Request, ctx: Dict[str, Any], body: CreateIn) -> Dict[str, Any]:
    from app.api.email_outreach import LeadBody, LeadsBody, add_leads
    from app.models.models import CompanyProfile

    org = ctx["org_id"]
    if not body.steps and not (body.goal or "").strip():
        fail(422, "invalid_request", "Send a `goal` (the AI writes the emails) or your own `steps`.")
    if not body.leads and not body.lead_ids:
        fail(422, "no_leads", "Send `leads` (with emails) or `lead_ids` (saved leads that have an email).")
    schedule = body.schedule
    hm = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
    if not (hm.match(schedule.sending_window_start) and hm.match(schedule.sending_window_end)) or schedule.sending_window_start >= schedule.sending_window_end:
        fail(422, "invalid_schedule", "Sending hours must be like 09:00 to 17:00.")
    if not schedule.days_of_week or any(d not in range(1, 8) for d in schedule.days_of_week):
        fail(422, "invalid_schedule", "Pick at least one sending day (1 = Monday ... 7 = Sunday).")

    asked = [x for x in dict.fromkeys([*(body.mailbox_ids or []), *([body.mailbox_id] if body.mailbox_id else [])]) if (x or "").strip()]
    visible = await _visible_mailboxes(db, ctx)
    for one in asked:  # a mailbox that is not this company's is answered as if it did not exist
        find_mailbox(visible, mailbox_id=one)
    if is_test(ctx):
        return await _sandbox_create(db, ctx, body)

    mailboxes = visible
    ids = [m.id for m in mailboxes if (not asked and m.status in SENDING) or (asked and m.id in asked)]
    if not mailboxes or not ids:
        fail(422, "no_mailbox", "Connect a mailbox first (Email, Mailboxes), and start its warm-up. Then try again.",
             fix_url=links.fix_url("mailboxes"))

    leads: List[Dict[str, str]] = [x.model_dump() for x in (body.leads or [])]
    if body.lead_ids:
        for acc in (await db.execute(select(LeadAccount).where(LeadAccount.id.in_(body.lead_ids)))).scalars().all():
            if (acc.email or "").strip():
                parts = (acc.contact_name or "").split()
                leads.append({"email": acc.email, "first_name": parts[0] if parts else "", "last_name": " ".join(parts[1:]), "company": acc.name or ""})

    camp = EmailCampaign(id=f"cp_{uuid.uuid4().hex[:12]}", name=body.name.strip()[:120], status="draft", mailbox_ids=ids, timezone_policy="org",
                         sending_window_start=schedule.sending_window_start, sending_window_end=schedule.sending_window_end,
                         days_of_week=sorted(set(schedule.days_of_week)), min_delay_seconds=schedule.min_delay_seconds,
                         max_delay_seconds=schedule.min_delay_seconds)
    db.add(camp)
    await db.flush()
    added = await add_leads(camp.id, LeadsBody(leads=[LeadBody(**x) for x in leads]), SimpleNamespace(state=SimpleNamespace(auth=ctx)), db)
    if not added["added"]:
        await db.delete(camp)  # nothing to send to: do not leave an empty draft behind
        await db.commit()
        fail(422, "no_leads", "None of those leads could be added (bad addresses, duplicates or people on your do-not-email list).",
             skipped=added["skipped"])
    approvers = [e.strip() for e in (body.approvers or []) if "@" in e]
    prof = (await db.execute(select(CompanyProfile).where(CompanyProfile.id == "default"))).scalars().first()
    sender = (body.sender_name or (prof.name if prof and prof.name else "") or ctx.get("name") or "The team").strip()
    base = {"sent": [], "approvers": approvers, "skipped": added["skipped"], "goal": body.goal or "", "audience": body.audience or "", "sender": sender,
            "count": body.emails, "personalise": body.personalise}
    if body.steps:
        await _store_steps(db, camp, [s.model_dump() for s in body.steps])
        await _set_approval(db, camp.id, status="drafting" if body.personalise else "needs_approval", **base)
    else:
        await _set_approval(db, camp.id, status="drafting", **base)
    await db.commit()
    if not body.steps:
        _spawn(_background_draft(org, ctx, camp.id, body.goal or "", body.audience or "", body.emails, sender, personalise=body.personalise))
    elif body.personalise:  # their own emails, with opening lines written for the people on the list
        _spawn(_background_draft(org, ctx, camp.id, body.goal or "", body.audience or "", len(body.steps), sender, personalise=True, write_emails=False))
    return await view(db, camp, org)


async def edit_campaign(db: AsyncSession, ctx: Dict[str, Any], camp: EmailCampaign, body: EditIn) -> None:
    appr = await _approval(db, camp.id)
    d = dict((appr.data or {}) if appr else {})
    if d.get("status") == "drafting":
        fail(409, "still_writing", "The AI is still writing this campaign. Edit it when it finishes.")
    if body.action:
        if body.action == "pause":
            if camp.status == "running":
                camp.status = "paused"
        else:
            if d.get("status") != "approved":
                fail(409, "not_approved", "This campaign has not been approved, so it cannot start.")
            await _ready_to_send(db, camp)
            camp.status = "running"
    changed = False
    if body.name:
        camp.name = body.name.strip()[:120]
    if body.schedule:
        s = body.schedule
        camp.sending_window_start, camp.sending_window_end = s.sending_window_start, s.sending_window_end
        camp.days_of_week, camp.min_delay_seconds, camp.max_delay_seconds = sorted(set(s.days_of_week)), s.min_delay_seconds, s.min_delay_seconds
        changed = True
    if body.steps:
        await _store_steps(db, camp, [x.model_dump() for x in body.steps])
        changed = True
    if body.regenerate:
        from app.api.email_outreach import _campaign_out

        current = [{"subject": s["subject"], "body": s["body"]} for s in (await _campaign_out(db, camp))["steps"]]
        await _set_approval(db, camp.id, status="drafting", error=None)
        camp.status = "draft" if camp.status != "running" else "paused"
        await db.commit()
        _spawn(_background_draft(ctx["org_id"], ctx, camp.id, d.get("goal", ""), d.get("audience", ""), max(1, len(current)), d.get("sender", "The team"),
                                 current, body.regenerate.instruction, personalise=bool(d.get("personalise")), write_emails=True))
        return
    if changed:  # approval covers what was reviewed: a change sends it back, and sending stops until it is approved again
        if camp.status == "running":
            camp.status = "paused"
        await _set_approval(db, camp.id, status="needs_approval", approved_by=None, note=None)
    await db.commit()


async def _ready_to_send(db: AsyncSession, camp: EmailCampaign) -> None:
    from app.services import credits as K

    boxes = (await db.execute(select(EmailMailbox).where(EmailMailbox.id.in_(camp.mailbox_ids or [])))).scalars().all()
    if not any(b.status in SENDING for b in boxes):
        fail(409, "mailbox_not_ready", "None of this campaign's mailboxes is ready to send. Start its warm-up in the app first.",
             fix_url=mailbox_settings_url(), mailboxes=[{"id": b.id, "email": b.email, "status": b.status} for b in boxes])
    active = (await db.execute(select(EmailEnrollment.id).where(EmailEnrollment.campaign_id == camp.id, EmailEnrollment.status == "active"))).scalars().all()
    if not active:
        fail(409, "no_leads", "There are no leads left to email.")
    ok, why = await K.can_start(db, "email_send", len(active))
    if not ok:
        fail(402, "insufficient_credits", why, needed=len(active), top_up_url=links.fix_url("billing"))


async def decide(db: AsyncSession, camp: EmailCampaign, decision: str, by: str, note: str = "") -> None:
    appr = await _approval(db, camp.id)
    d = (appr.data or {}) if appr else {}
    status = d.get("status")
    if status == "drafting":
        fail(409, "still_writing", "The AI is still writing this campaign. Approve it once it is ready.")
    if status == "failed":
        fail(409, "failed", "The emails could not be written. Ask for them again first.")
    if decision == "approve":
        if status == "approved" and camp.status in ("running", "completed"):
            return
        if status == "rejected":
            fail(409, "rejected", "This campaign was rejected. Edit it first; it then goes back for approval.")
        await _ready_to_send(db, camp)
        camp.status = "running"
        await _set_approval(db, camp.id, status="approved", approved_by=by, note=None)
    else:
        if camp.status == "running":
            fail(409, "already_sending", "This campaign is already sending. Pause it instead.")
        await _set_approval(db, camp.id, status="rejected", approved_by=None, note=(note or "").strip()[:1000] or f"Rejected by {by}")
    await db.commit()


def note_started_in_app(campaign_id: str) -> None:
    """Called when someone presses Start in the app: that is an approval too, so the API sees it."""
    async def mark() -> None:
        try:
            async with AsyncSessionLocal() as db:
                appr = await _approval(db, campaign_id)
                if appr is not None and (appr.data or {}).get("status") != "approved":
                    appr.data = {**appr.data, "status": "approved", "approved_by": "app", "note": None}
                    await db.commit()
        except Exception as err:
            logger.debug(f"[public-api] app start not recorded: {err}")
    try:
        asyncio.get_running_loop().create_task(mark())
    except RuntimeError:
        pass


# ── Test mode ────────────────────────────────────────────────────────────────
def _sandbox_view(o: PublicObject, org: str) -> Dict[str, Any]:
    d = dict(o.data or {})
    sending = d["status"] == "sending"
    done = sending and time.time() - d.get("approved_s", 0) >= _sandbox_seconds()
    n_steps, n_leads = len(d["steps"]), d["leads"]
    status = "completed" if done else d["status"]
    sent = n_steps * n_leads if done else (n_leads if sending else 0)
    return {"id": o.id, "name": d["name"], "status": status, "steps": d["steps"], "leads": n_leads, "lead_status": {"active": 0 if done else n_leads},
            "skipped": {}, "mailboxes": [{"id": "mb_test", "email": "sender@example.test", "status": "active"}], "mailbox_ids": ["mb_test"], "schedule": d["schedule"],
            "stats": {"sent": sent, "replied": 1 if done else 0, "bounced": 0, "reply_rate": round(100 / sent, 1) if done and sent else 0.0},
            "estimated_credits": n_leads * n_steps, "approved_by": d.get("approved_by"), "note": d.get("note"), "error": None,
            "preview_url": links.preview_url("campaign", o.id, org), "created_at": d["created_at"], "test": True}


def _sandbox_seconds() -> float:
    import os

    try:
        return float(os.getenv("PUBLIC_API_SANDBOX_CALL_SECONDS", "8"))
    except ValueError:
        return 8.0


async def _sandbox_create(db: AsyncSession, ctx: Dict[str, Any], body: CreateIn) -> Dict[str, Any]:
    org = ctx["org_id"]
    n_leads = len(body.leads or []) + len(body.lead_ids or [])
    steps = [{"step": i, "subject": s.subject or f"Test subject {i}", "body": s.body, "delay_days": 0 if i == 1 else s.delay_days}
             for i, s in enumerate(body.steps or [], 1)] or \
            [{"step": i, "subject": f"[Test] {body.name} ({i})", "body": f"Hi {{{{firstName}}}},\n\n[Test email {i}] {body.goal or ''}\n\n{body.sender_name or 'The team'}",
              "delay_days": 0 if i == 1 else 3} for i in range(1, body.emails + 1)]
    o = PublicObject(id=f"{SANDBOX}{uuid.uuid4().hex[:10]}", kind="sandbox_campaign", data={
        "name": body.name, "status": "needs_approval", "steps": steps, "leads": n_leads, "created_at": datetime.utcnow().isoformat() + "Z",
        "schedule": body.schedule.model_dump()})
    db.add(o)
    await db.commit()
    from app.services.webhook_dispatcher import dispatch_event

    out = _sandbox_view(o, org)
    dispatch_event(org, "campaign.ready", {"campaign": out}, test=True)
    return out


async def _sandbox_decide(db: AsyncSession, o: PublicObject, org: str, decision: str, by: str, note: str) -> Dict[str, Any]:
    from app.services.webhook_dispatcher import dispatch_event

    d = dict(o.data or {})
    if d["status"] == "sending":
        fail(409, "already_sending", "This campaign is already sending.")
    if decision == "approve":
        d.update(status="sending", approved_by=by, approved_s=time.time(), note=None)
    else:
        d.update(status="rejected", note=note or None)
    o.data = d
    await db.commit()
    out = _sandbox_view(o, org)
    if decision == "approve":
        dispatch_event(org, "campaign.approved", {"campaign": out}, test=True)
        asyncio.get_running_loop().call_later(_sandbox_seconds(), lambda: dispatch_event(org, "campaign.completed", {"campaign": _sandbox_view(o, org)}, test=True))
    return out


# ── Routes ───────────────────────────────────────────────────────────────────
@router.post("/campaigns", status_code=202)
async def create(body: CreateIn, request: Request, db: AsyncSession = Depends(get_db)):
    """Draft an email campaign. The AI writes the sequence (or you send your own); it sends only after it is approved."""
    ctx = await authorize(request, db, "email:write", "leads")
    return await create_campaign(db, request, ctx, body)


@router.get("/campaigns/{campaign_id}")
async def get_one(campaign_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    ctx = await authorize(request, db, "email:write", "leads")
    if campaign_id.startswith(SANDBOX):
        o = await db.get(PublicObject, campaign_id)
        if not o:
            fail(404, "not_found", f"Campaign '{campaign_id}' not found.")
        return _sandbox_view(o, ctx["org_id"])
    out = await view(db, await _campaign(db, campaign_id), ctx["org_id"])
    from app.api.email_outreach import list_replies

    replies = (await list_replies(SimpleNamespace(state=SimpleNamespace(auth=ctx)), "", db))["replies"]
    camp_name = out["name"]
    out["replies"] = [{"email": r["email"], "name": r["name"], "company": r["company"], "category": r["category"], "text": r["text"],
                       "replied_at": r["replied_at"]} for r in replies if r["campaign"] == camp_name][:50]
    return out


@router.get("/campaigns")
async def list_campaigns(request: Request, status: Optional[str] = None, limit: int = 20, cursor: str = "", db: AsyncSession = Depends(get_db)):
    """Campaigns made through the API, newest first."""
    ctx = await authorize(request, db, "email:write", "leads")
    lim, off = page_args(limit, cursor)
    if is_test(ctx):
        rows = (await db.execute(select(PublicObject).where(PublicObject.kind == "sandbox_campaign").order_by(PublicObject.created_at.desc())
                                 .offset(off).limit(lim + 1))).scalars().all()
        items = [_sandbox_view(o, ctx["org_id"]) for o in rows]
    else:
        ids = [o.id.removeprefix("emailappr_") for o in (await db.execute(
            select(PublicObject).where(PublicObject.kind == "email_approval").order_by(PublicObject.created_at.desc())
            .offset(off).limit((lim + 1) * (3 if status else 1)))).scalars().all()]
        camps = {c.id: c for c in (await db.execute(select(EmailCampaign).where(EmailCampaign.id.in_(ids)))).scalars().all()} if ids else {}
        items = [await view(db, camps[i], ctx["org_id"]) for i in ids if i in camps]
    if status:
        items = [i for i in items if i["status"] == status]
    return page_of(items, lim, off)


@router.patch("/campaigns/{campaign_id}")
async def edit(campaign_id: str, body: EditIn, request: Request, db: AsyncSession = Depends(get_db)):
    """Change the emails or schedule, have the AI rewrite them, or pause / resume. A change sends it back for approval."""
    ctx = await authorize(request, db, "email:write", "leads")
    org = ctx["org_id"]
    if not any([body.name, body.steps, body.schedule, body.regenerate, body.action]):
        fail(422, "nothing_to_change", "Send at least one thing to change (name, steps, schedule, regenerate or action).")
    if campaign_id.startswith(SANDBOX):
        o = await db.get(PublicObject, campaign_id)
        if not o:
            fail(404, "not_found", f"Campaign '{campaign_id}' not found.")
        d = dict(o.data or {})
        if body.name:
            d["name"] = body.name
        if body.steps:
            d["steps"] = [{"step": i, "subject": s.subject, "body": s.body, "delay_days": 0 if i == 1 else s.delay_days} for i, s in enumerate(body.steps, 1)]
        if body.schedule:
            d["schedule"] = body.schedule.model_dump()
        if body.regenerate:
            d["steps"] = [{**s, "body": f"[Test rewrite] {body.regenerate.instruction}"} for s in d["steps"]]
        if body.action == "pause" and d["status"] == "sending":
            d["status"] = "paused"
        if body.action == "resume" and d["status"] == "paused":
            d["status"] = "sending"
        elif body.steps or body.schedule or body.regenerate:
            d["status"] = "needs_approval"
        o.data = d
        await db.commit()
        return _sandbox_view(o, org)
    camp = await _campaign(db, campaign_id)
    await edit_campaign(db, ctx, camp, body)
    await db.refresh(camp)
    return await view(db, camp, org)


class SendIn(BaseModel):
    to: str = Field(..., max_length=254, description="Who it goes to")
    subject: str = Field(..., min_length=1, max_length=300)
    body: str = Field(..., min_length=1, max_length=10000, description="Use {{firstName}}, {{lastName}} and {{company}} to personalise")
    first_name: str = Field("", max_length=80)
    last_name: str = Field("", max_length=80)
    company: str = Field("", max_length=160)
    model_config = {"populate_by_name": True}
    mailbox_id: Optional[str] = Field(None, description="Send from this mailbox (its id from GET /v1/email/mailboxes). Default: the best one that can send")
    from_: Optional[str] = Field(None, alias="from", max_length=254, description="Send from the mailbox with this address (any letter case). Use this or mailbox_id; if you send both they must be the same mailbox")
    to_is_a_person: bool = Field(False, description="True if this is a named person's own address (UK PECR: they need to have agreed to hear from you first)")
    send_at: Optional[datetime] = Field(None, description="Send it later, at this time (ISO 8601, up to 30 days ahead). Left out: sent now")


DIRECT_DAILY_LIMIT = 25  # one-to-one emails an organisation may send through the API in a day


async def _entity_for(db: AsyncSession, to: str, body: SendIn) -> str:
    """corporate or individual for one one-off email. A saved company is judged by the register like everywhere else; an address we hold
    nothing on is a company only when the name given has Ltd, LLP, PLC or similar and the mailbox is not a personal webmail one."""
    from app.models.models import BusinessRecord, LeadAccount
    from app.services import send_readiness as SR

    if body.to_is_a_person:
        return "individual"
    acc = (await db.execute(select(LeadAccount).where(func.lower(LeadAccount.email) == to).limit(1))).scalars().first()
    if acc is not None:
        from app.services import org_rules

        if acc.business_record_id and await org_rules.accounts_excluded(db, [acc.id]):
            fail(403, "excluded", "That company is left out by your organisation's exclusion list, so nothing was sent.")
        biz = await db.get(BusinessRecord, acc.business_record_id) if acc.business_record_id else None
        d = SR.eligibility(acc, biz, address=to)
        if not d["ok"]:
            fail(422, "cannot_send", f"{d['reason']}, so nothing was sent.")
        return "corporate" if d["email"] else "individual"
    return "corporate" if SR.has_legal_suffix(body.company) and not SR.is_webmail(to) else "individual"


@router.post("/send", status_code=201)
async def send_one(body: SendIn, request: Request, db: AsyncSession = Depends(get_db)):
    """Send one email to one person now. No warm-up wait and no sending hours, because it is one personal message,
    not a campaign. It still checks the do-not-email list, adds the unsubscribe link, counts against the mailbox's
    daily limit and credits, and needs permission to approve sending (`email:approve`)."""
    from datetime import date

    from app.api.email_outreach import _EMAIL
    from app.services.email_dispatcher import day_log, send_cold_email
    from app.services.email_worker import render

    ctx = await authorize(request, db, "email:approve", "leads")
    org = ctx["org_id"]
    to = body.to.strip().lower()
    if not _EMAIL.match(to):
        fail(422, "invalid_email", "That is not a valid email address.")
    if is_test(ctx):
        find_mailbox(await _visible_mailboxes(db, ctx), body.mailbox_id, body.from_)
        return {"id": f"em_test_{uuid.uuid4().hex[:12]}", "status": "sent", "to": to, "from": "test@example.com", "mailbox_id": "mb_test", "test": True}

    later = None
    if body.send_at is not None:
        from datetime import timedelta, timezone

        from app.services import scheduled_sends as SS

        later = body.send_at.astimezone(timezone.utc).replace(tzinfo=None) if body.send_at.tzinfo else body.send_at
        if later <= datetime.utcnow() + timedelta(minutes=1):
            later = None  # a time already here is sent now
        elif later > datetime.utcnow() + SS.MAX_AHEAD:
            fail(422, "invalid_request", "An email can be scheduled up to 30 days ahead.")
    start = datetime.combine(datetime.utcnow().date(), datetime.min.time())  # sent_at is stored in UTC, so the day starts at UTC midnight
    sent_today = len([m for m in (await db.execute(select(EmailMessage).where(
        EmailMessage.campaign_id == "", EmailMessage.is_warmup.is_(False), EmailMessage.sent_at >= start))).scalars().all()])
    if later is None and sent_today >= DIRECT_DAILY_LIMIT:
        fail(429, "daily_limit", f"You have sent {DIRECT_DAILY_LIMIT} one-to-one emails today, which is the limit. Try again tomorrow, or use a campaign.")

    boxes = list((await db.execute(select(EmailMailbox))).scalars().all())
    today = {} if later else await sent_today_by_mailbox(db, boxes)  # today's use doesn't stop an email for another day
    chosen = find_mailbox(boxes, body.mailbox_id, body.from_)  # 422 mailbox_not_found / mailbox_mismatch
    mailbox = None
    if chosen is not None:
        reason = mailbox_block(chosen, today.get(chosen.id, 0))
        if reason:
            fail(422, "mailbox_cannot_send", f"{chosen.email} cannot send right now: {REASON_TEXT[reason]}.",
                 reason=reason, mailbox_id=chosen.id, email=chosen.email, fix_url=mailbox_settings_url())
        mailbox = chosen
    else:
        rank = {"active": 0, "graduated": 0, "warming": 1, "connected": 2}
        ready = sorted([m for m in boxes if mailbox_block(m, today.get(m.id, 0)) is None], key=lambda m: rank.get(m.status, 3))
        mailbox = ready[0] if ready else None
    if not mailbox:
        fail(422, "no_mailbox_can_send", "No mailbox can send yet. Connect one under Mailboxes and add its SPF record (and DKIM, or choose to send without it).",
             fix_url=mailbox_settings_url(), mailboxes=[{"id": m.id, "email": m.email, "reason": mailbox_block(m, today.get(m.id, 0))} for m in boxes])

    who = SimpleNamespace(first_name=body.first_name, last_name=body.last_name, company=body.company, email=to, vars=None)
    entity = await _entity_for(db, to, body)
    if later is not None:
        from app.core.tenancy import current_actor

        row = await SS.schedule(db, to=to, subject=body.subject, body=body.body, first_name=body.first_name, last_name=body.last_name,
                                company=body.company, mailbox_id=mailbox.id, entity=entity, send_at=later, by=current_actor() or "")
        await db.commit()
        return {"id": row.id, "status": "scheduled", "to": to, "from": mailbox.email, "mailbox_id": mailbox.id, "send_at": later.isoformat() + "Z"}
    result = await send_cold_email(db, org, mailbox, to, render(body.subject, who), render(body.body, who), entity_type=entity)
    await db.commit()
    if result["status"] == "sent":
        await log_sent(db, to, render(body.subject, who), result.get("id", ""))
    status = result["status"]
    if status == "sent":
        return {"id": result["id"], "status": "sent", "to": to, "from": mailbox.email, "mailbox_id": mailbox.id, "message_id": result["message_id"]}
    if status == "suppressed":
        fail(422, "do_not_email", "That address is on your do-not-email list, so nothing was sent.", reason=result.get("reason"))
    if status == "blocked_pecr":
        fail(422, "needs_consent", result.get("reason") or "A person's own address needs their consent first.")
    if status == "insufficient_credits":
        fail(402, "insufficient_credits", result.get("reason") or "Not enough Leads credits.")
    fail(502, "send_failed", f"The mailbox could not send it: {result.get('reason') or 'unknown error'}. Nothing was recorded as sent.")


async def log_sent(db: AsyncSession, to: str, subject: str, message_id: str) -> None:
    """A one-off email on the lead's timeline, so the team (and a CRM it is sent to) sees it. The send is committed first, and a failure
    here is only logged: the email has gone, so the caller must not be told otherwise."""
    from app.services import connections as C

    await db.commit()
    try:
        lead = await C.lead_for(db, email=to)
        if lead:
            await C.record_event(db, "email", lead_id=lead.id, registry_id=lead.registry_id or "", ref_id=f"sent:{message_id}", summary=f"Sent: {subject}"[:200])
            await db.commit()
    except Exception as err:
        await db.rollback()
        logger.warning("sent email %s not put on the timeline: %s", message_id, err)


@router.get("/activity")
async def email_activity(request: Request, since: Optional[str] = None, opens: bool = False, db: AsyncSession = Depends(get_db)):
    """What people did with your emails since a moment (at most a day back): replies and visits to your site from an email,
    and opens when asked for (opens are unreliable: some mail apps open every email). Newest first, at most 20."""
    from datetime import timedelta

    from app.models.models import SiteVisit

    ctx = await authorize(request, db, "email:write", "leads")
    now = datetime.utcnow()
    try:
        start = datetime.fromisoformat(str(since).rstrip("Z")) if since else now - timedelta(minutes=5)
    except ValueError:
        fail(422, "invalid_since", "since must be a date and time, like 2026-12-19T09:30:00Z.")
    start = max(start.replace(tzinfo=None), now - timedelta(days=1))
    if is_test(ctx):
        return {"data": [], "now": now.isoformat() + "Z"}
    out: List[Dict[str, Any]] = []
    replies = (await db.execute(select(EmailMessage).where(EmailMessage.is_warmup.is_(False), EmailMessage.replied_at > start)
                                .order_by(EmailMessage.replied_at.desc()).limit(20))).scalars().all()
    for m in replies:
        if m.reply_category == "ooo":
            continue
        out.append({"id": "reply:" + m.id, "kind": "reply", "at": m.replied_at.isoformat() + "Z", "email": m.recipient_email,
                    "subject": m.subject or "", "detail": (m.reply_snippet or "")[:160], "category": m.reply_category or ""})
    seen = set()
    visits = (await db.execute(select(SiteVisit).where(SiteVisit.at > start, SiteVisit.email != "", SiteVisit.enrollment_id != "").order_by(SiteVisit.at.desc()).limit(50))).scalars().all()
    for v in visits:
        if v.email in seen:
            continue
        seen.add(v.email)
        out.append({"id": "visit:" + v.id, "kind": "visit", "at": v.at.isoformat() + "Z", "email": v.email, "subject": v.title or v.url, "detail": v.url})
    if opens:
        opened = (await db.execute(select(EmailMessage).where(EmailMessage.is_warmup.is_(False), EmailMessage.last_opened_at > start,
                                                              EmailMessage.status != "replied").order_by(EmailMessage.last_opened_at.desc()).limit(20))).scalars().all()
        for m in opened:
            out.append({"id": f"open:{m.id}:{m.open_count}", "kind": "open", "at": m.last_opened_at.isoformat() + "Z", "email": m.recipient_email,
                        "subject": m.subject or "", "detail": ""})
    out.sort(key=lambda e: e["at"], reverse=True)
    return {"data": out[:20], "now": now.isoformat() + "Z"}


@router.get("/scheduled")
async def scheduled_list(request: Request, db: AsyncSession = Depends(get_db)):
    """One-off emails waiting to be sent later, soonest first."""
    from app.services import scheduled_sends as SS

    ctx = await authorize(request, db, "email:approve", "leads")
    if is_test(ctx):
        return {"data": []}
    rows = [SS.view(r) for r in await SS.waiting(db)]
    return {"data": sorted(rows, key=lambda r: r["send_at"] or "")}


@router.delete("/scheduled/{scheduled_id}")
async def scheduled_cancel(scheduled_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    """Cancel an email that is waiting to be sent later. One already sent can't be cancelled."""
    from app.services import scheduled_sends as SS

    ctx = await authorize(request, db, "email:approve", "leads")
    if is_test(ctx):
        return {"ok": True}
    row = await db.get(PublicObject, scheduled_id)
    if row is None or row.kind != SS.KIND:
        fail(404, "not_found", "That scheduled email isn't there.")
    if (row.data or {}).get("status") != "waiting":
        fail(409, "already_sent", "It has already been sent or stopped, so it can't be cancelled.")
    row.data = {**(row.data or {}), "status": "cancelled"}
    await db.commit()
    return {"ok": True}


@router.get("/mailboxes")
async def list_mailboxes(request: Request, db: AsyncSession = Depends(get_db)):
    """Your connected mailboxes with their ids, so you can choose which one sends (`mailbox_id` on /send,
    `mailbox_ids` on a campaign). Never includes passwords, tokens or any other secret."""
    ctx = await authorize(request, db, "email:write", "leads")
    if is_test(ctx):
        return {"data": [{"id": "mb_test", "email": "test@example.com", "status": "sending", "can_send": True, "reason": None, "reason_code": None,
                          "daily_cap": 40, "sent_today": 0, "spf": "ok", "dkim": "ok"}]}
    boxes = await _visible_mailboxes(db, ctx)
    today = await sent_today_by_mailbox(db, boxes)
    return {"data": [mailbox_view(m, today.get(m.id, 0)) for m in boxes]}


class MailboxConnectIn(BaseModel):
    return_url: str = Field(..., max_length=2000, description="One of your registered return URLs. The popup ends here.")
    email: Optional[str] = Field(None, max_length=200, description="Open the page for this address only")


class WarmupIn(BaseModel):
    action: Literal["start", "pause", "skip"] = Field(..., description="start warm-up, pause the mailbox, or skip warm-up for an already warm one")


async def _own_mailbox(db: AsyncSession, ctx: Dict[str, Any], mailbox_id: str) -> None:
    if mailbox_id not in {m.id for m in await _visible_mailboxes(db, ctx)}:
        fail(404, "mailbox_not_found", "No connected mailbox has that id.")


@router.post("/mailboxes/connect")
async def mailbox_connect(body: MailboxConnectIn, request: Request, db: AsyncSession = Depends(get_db)):
    """Start connecting a mailbox. Open `connect_url` in a popup: the user types the mailbox login on our page (you never see it),
    and the popup ends at your return_url with ?status=connected&provider=mailbox&mailbox_id=."""
    from app.models.models import PartnerLink
    from app.public_api.social import _partner_of
    from app.services import approval_mail
    from app.services import partners as PT

    ctx = await authorize(request, db, "email:write", "leads")
    partner = await _partner_of(db, ctx)
    if not partner:
        fail(403, "partner_only", "Connecting a mailbox from your own page is for keys issued through the partner program.")
    try:
        url = PT.check_return_url(partner, body.return_url)
    except PT.PartnerError as err:
        fail(err.status, err.code, err.message)
    if PT._origin(url) not in (partner.allowed_origins or []):
        fail(422, "return_url_origin_not_allowed", "The return_url's web address must also be one of your allowed web addresses.")
    expires = int(time.time()) + 1800
    iso = datetime.utcfromtimestamp(expires).isoformat() + "Z"
    if is_test(ctx):
        sep = "&" if "?" in url else "?"
        return {"connect_url": f"{url}{sep}status=connected&provider=mailbox&mailbox_id=mb_test", "expires_at": iso, "simulated": True}
    link = (await db.execute(select(PartnerLink).where(PartnerLink.key_id == str(ctx.get("key_id") or ""), PartnerLink.status == "active"))).scalars().first()
    token = approval_mail.sign({"k": "mailbox_connect", "i": partner.id, "o": ctx["org_id"], "r": url, "op": getattr(link, "operator_id", "") or "",
                                "e": (body.email or "").strip().lower(), "x": expires})
    return {"connect_url": f"{links.public_base()}/api/p/{token}", "expires_at": iso}


@router.get("/mailboxes/{mailbox_id}")
async def mailbox_get(mailbox_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    """One mailbox in full: status, what blocks sending, DNS checks and the records to add. No secrets."""
    from app.api.email_outreach import _mailbox, _mailbox_out

    ctx = await authorize(request, db, "email:write", "leads")
    if is_test(ctx):
        return {"mailbox": {**TEST_MAILBOX, "status": "active", "can_send": True, "blockers": []}, "simulated": True}
    await _own_mailbox(db, ctx, mailbox_id)
    return {"mailbox": _mailbox_out(await _mailbox(db, mailbox_id), None)}


@router.post("/mailboxes/{mailbox_id}/check")
async def mailbox_check(mailbox_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    """Check the mailbox's SPF, DKIM, DMARC and MX records now."""
    from app.api.email_outreach import audit_mailbox_dns

    ctx = await authorize(request, db, "email:write", "leads")
    if is_test(ctx):
        return {"mailbox": {**TEST_MAILBOX, "status": "active", "can_send": True, "blockers": []}, "simulated": True}
    await _own_mailbox(db, ctx, mailbox_id)
    return await audit_mailbox_dns(mailbox_id, request, None, db)


@router.post("/mailboxes/{mailbox_id}/warmup")
async def mailbox_warmup(mailbox_id: str, body: WarmupIn, request: Request, db: AsyncSession = Depends(get_db)):
    from app.api.email_outreach import WarmupBody, set_warmup

    ctx = await authorize(request, db, "email:write", "leads")
    if is_test(ctx):
        return {"mailbox": {**TEST_MAILBOX, "status": "warming" if body.action == "start" else "active", "can_send": True, "blockers": []}, "simulated": True}
    await _own_mailbox(db, ctx, mailbox_id)
    return await set_warmup(mailbox_id, WarmupBody(action=body.action), request, db)


@router.delete("/mailboxes/{mailbox_id}")
async def mailbox_disconnect(mailbox_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    from app.api.email_outreach import _mailbox, delete_mailbox
    from app.services.webhook_dispatcher import dispatch_event

    ctx = await authorize(request, db, "email:write", "leads")
    if is_test(ctx):
        return {"ok": True, "simulated": True}
    await _own_mailbox(db, ctx, mailbox_id)
    email = (await _mailbox(db, mailbox_id)).email
    out = await delete_mailbox(mailbox_id, request, db)
    dispatch_event(ctx["org_id"], "email.mailbox.disconnected", {"mailbox_id": mailbox_id, "email": email, "org_id": ctx["org_id"]})
    return out


@router.get("/messages")
async def list_sent(request: Request, status: Optional[Literal["sent", "replied", "bounced", "failed"]] = None, campaign_id: str = "", mailbox_id: str = "",
                    kind: Optional[Literal["campaign", "one_to_one"]] = None, q: str = "", limit: int = 20, cursor: str = "", db: AsyncSession = Depends(get_db)):
    """Emails that were sent (warm-up traffic left out), newest first, with what became of each: sent, replied or bounced."""
    from app.api.email_outreach import sent_rows

    ctx = await authorize(request, db, "email:write", "leads")
    if is_test(ctx):
        return {"data": [], "next_cursor": None}
    lim, off = page_args(limit, cursor)
    got = await sent_rows(db, mailbox_id=mailbox_id, campaign_id=campaign_id, status=status or "", kind=kind or "", q=q, limit=lim + 1, offset=off)
    return page_of(got["messages"], lim, off)


@router.get("/messages/{message_id}")
async def get_sent(message_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    """One sent email as it went out, with the reply or the bounce reason if there was one."""
    from app.api.email_outreach import sent_detail

    ctx = await authorize(request, db, "email:write", "leads")
    found = None if is_test(ctx) else await sent_detail(db, message_id)
    if not found:
        fail(404, "not_found", f"Email '{message_id}' not found.")
    return found


@router.post("/campaigns/{campaign_id}/decision")
async def decision(campaign_id: str, body: DecisionIn, request: Request, db: AsyncSession = Depends(get_db)):
    """Approve to launch, or reject. This is the only way a campaign starts sending."""
    ctx = await authorize(request, db, "email:approve", "leads")
    org = ctx["org_id"]
    if campaign_id.startswith(SANDBOX):
        o = await db.get(PublicObject, campaign_id)
        if not o:
            fail(404, "not_found", f"Campaign '{campaign_id}' not found.")
        return await _sandbox_decide(db, o, org, body.decision, _by(ctx), body.note or "")
    camp = await _campaign(db, campaign_id)
    await decide(db, camp, body.decision, _by(ctx), body.note or "")
    await db.refresh(camp)
    return await view(db, camp, org)


# ── Results: how a campaign did, the replies, and who must not be emailed ───────────────────────
class CategoryIn(BaseModel):
    category: Literal["interested", "question", "not_interested", "ooo", "unsubscribe"]


class SuppressIn(BaseModel):
    email: str = Field(..., max_length=200, description="An address, or a whole domain like example.com")


@router.get("/campaigns/{campaign_id}/results")
async def campaign_results(campaign_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    """How a campaign did: sent, opened, replied and bounced, overall and for each email in the sequence, and what the replies were.
    Opens are counted when an email's tracking picture loads and some mail apps block it, so opens are a minimum, never an exact count."""
    from collections import Counter

    ctx = await authorize(request, db, "email:write", "leads")
    now = datetime.utcnow().isoformat() + "Z"
    zero = {"sent": 0, "opened": 0, "replied": 0, "bounced": 0, "failed": 0, "open_rate": None, "reply_rate": None, "bounce_rate": None}
    if is_test(ctx) or campaign_id.startswith(SANDBOX):
        return {"campaign_id": campaign_id, "totals": zero, "by_step": [], "reply_categories": {}, "as_of": now, "simulated": True}
    camp = await _campaign(db, campaign_id)
    from app.services import journeys as J

    msgs = (await db.execute(select(EmailMessage).where(EmailMessage.campaign_id == camp.id, EmailMessage.is_warmup.is_(False)))).scalars().all()
    sent = [m for m in msgs if m.status not in ("queued", "failed")]
    n = len(sent)
    count = lambda pred: sum(1 for m in sent if pred(m))
    opened, replied, bounced = count(lambda m: (m.open_count or 0) > 0 or m.status == "replied"), count(lambda m: m.status == "replied"), count(lambda m: m.status == "bounced")
    pct = lambda v: round(100 * v / n, 1) if n else None
    totals = {"sent": n, "opened": opened, "replied": replied, "bounced": bounced, "failed": sum(1 for m in msgs if m.status == "failed"),
              "open_rate": pct(opened), "reply_rate": pct(replied), "bounce_rate": pct(bounced)}
    by_step = [r for r in await J.step_results(db, camp) if r["sent"] or r["failed"]]
    cats = Counter((m.reply_category or "uncategorised") for m in msgs if m.status == "replied")
    return {"campaign_id": camp.id, "name": camp.name, "status": camp.status, "totals": totals, "by_step": by_step,
            "reply_categories": dict(cats), "as_of": now}


@router.get("/replies")
async def replies_list(request: Request, category: str = "", db: AsyncSession = Depends(get_db)):
    """Replies to your campaign emails, newest first: who, what they said, which campaign and how it was sorted."""
    from app.api.email_outreach import list_replies

    ctx = await authorize(request, db, "email:write", "leads")
    if is_test(ctx):
        return {"replies": [], "simulated": True}
    return await app_call(list_replies(request, category, db))


@router.post("/replies/{message_id}/category")
async def reply_categorize(message_id: str, body: CategoryIn, request: Request, db: AsyncSession = Depends(get_db)):
    """Sort a reply. `unsubscribe` also stops all further email to that person."""
    from app.api.email_outreach import CategoryBody, set_reply_category

    ctx = await authorize(request, db, "email:write", "leads")
    if is_test(ctx):
        return {"ok": True, "simulated": True}
    return await app_call(set_reply_category(message_id, CategoryBody(category=body.category), request, db))


@router.get("/suppression")
async def suppression_list(request: Request, db: AsyncSession = Depends(get_db)):
    """The do-not-email list: addresses and domains no campaign will email."""
    from app.api.email_outreach import list_suppressions

    ctx = await authorize(request, db, "email:write", "leads")
    if is_test(ctx):
        return {"suppressions": [], "simulated": True}
    return await app_call(list_suppressions(request, db))


@router.post("/suppression", status_code=201)
async def suppression_add(body: SuppressIn, request: Request, db: AsyncSession = Depends(get_db)):
    from app.api.email_outreach import SuppressionBody, add_suppression

    ctx = await authorize(request, db, "email:write", "leads")
    if is_test(ctx):
        return {"ok": True, "simulated": True}
    return await app_call(add_suppression(SuppressionBody(email=body.email), request, db))


@router.delete("/suppression/{entry_id}")
async def suppression_remove(entry_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    from app.api.email_outreach import remove_suppression

    ctx = await authorize(request, db, "email:write", "leads")
    if is_test(ctx):
        return {"ok": True, "simulated": True}
    return await app_call(remove_suppression(entry_id, request, db))
