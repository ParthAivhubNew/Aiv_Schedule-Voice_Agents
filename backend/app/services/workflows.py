"""Workflows: "when X happens, do Y", across Leads, Voice and Social.

A workflow is an event, optional filters on who it applies to, and a flow of blocks: actions, if/else, waits and stops. It lives in the
organisation's connection settings. The event bus (services/connections.py) hands every call, booking, reply, open and saved company
here; each enabled workflow that matches starts a run on the lead behind the event.

Every run is saved (WorkflowRun) with a line per block, so the person can see what happened and why something did not run. A wait parks
the run until its time; a background loop resumes it. A block that fails stops that run where it is and can be retried. Actions only use
what the person already has (a stage, a list, a note, their own mailbox, their own webhook) and are skipped, with a line in the run, when
a plan or a block says no. Nothing here spends credits.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import uuid
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenancy import org_scope, system_scope
from app.database import AsyncSessionLocal
from app.models.models import LeadAccount, Notification, WorkflowRun
from app.services import connection_handlers as H
from app.services import connections as C

logger = logging.getLogger("workflows")

# event -> what it is called, which plugin it comes from, whether a lead is behind it, and the outcomes it can be filtered on.
CALL_OUTCOMES = ["meeting_booked", "callback_requested", "contacted", "left_voicemail", "no_answer", "rejected", "wrong_number", "do_not_call"]
REPLY_KINDS = ["interested", "question", "not_interested", "unsubscribe"]
EVENT_INFO: Dict[str, Dict[str, Any]] = {
    "call.completed": {"label": "A call finished", "plugin": "voice", "lead": True, "outcomes": CALL_OUTCOMES, "hint": "When a call ends"},
    "call.needs_human": {"label": "A call needs a person", "plugin": "voice", "lead": True, "outcomes": [], "hint": "When the AI asks for a person"},
    "meeting.booked": {"label": "A meeting was booked", "plugin": "voice", "lead": True, "outcomes": [], "hint": "When a meeting is booked"},
    "campaign.reply": {"label": "Someone replied to an email", "plugin": "leads", "lead": True, "outcomes": REPLY_KINDS, "hint": "When someone replies"},
    "email.opened": {"label": "Someone opened an email", "plugin": "leads", "lead": True, "outcomes": [], "hint": "When an email is opened"},
    "lead.created": {"label": "A company was saved", "plugin": "leads", "lead": True, "outcomes": [], "hint": "When a company is saved"},
    "site.visited": {"label": "Someone from your emails visited your website", "plugin": "leads", "lead": True, "outcomes": [], "hint": "When a person you emailed opens your website"},
    "contact.job_changed": {"label": "A saved contact changed jobs", "plugin": "leads", "lead": True, "outcomes": [], "hint": "When a saved contact's LinkedIn shows a new company"},
    "campaign.completed": {"label": "An email campaign finished sending", "plugin": "leads", "lead": False, "outcomes": [], "hint": "When a campaign finishes"},
    "post.published": {"label": "A post went live", "plugin": "social", "lead": False, "outcomes": [], "hint": "When a post goes live"},
    "list.imported": {"label": "A list received new companies", "plugin": "leads", "lead": False, "outcomes": [], "hint": "When a list is saved or imported"},
    "check.completed": {"label": "A company check finished", "plugin": "leads", "lead": False, "outcomes": [], "hint": "When a check finishes"},
    "enrich.completed": {"label": "An enrich finished", "plugin": "leads", "lead": False, "outcomes": [], "hint": "When an enrich finishes"},
    "territory.logged": {"label": "A visit, call, letter or note was logged in My territory", "plugin": "leads", "lead": False,
                         "outcomes": ["no_answer", "voicemail", "interested", "not_now", "wrong_number", "ceased_trading", "joined", "do_not_contact"],
                         "kinds": ["visit", "call", "letter", "note"], "hint": "When you log a visit, call, letter or note"},
}
TERRITORY_EVENT = "territory.logged"
LIST_EVENTS = ("list.imported", "check.completed", "enrich.completed")  # events that carry a list name: an action with no list typed uses that one
MAX_CHAIN = 3  # automated checks that each start the next one: after three in a row the workflows stop answering, so two rules can never loop
EVENTS: Dict[str, str] = {k: v["label"] for k, v in EVENT_INFO.items()}

# action -> label; needs_lead: it works on the lead behind the event (and is skipped when an event has none)
ACTION_INFO: Dict[str, Dict[str, Any]] = {
    "set_stage": {"label": "Move the lead to a stage", "needs_lead": True},
    "add_to_list": {"label": "Add the lead to a list", "needs_lead": True},
    "follow_up": {"label": "Plan a follow-up for the lead", "needs_lead": True},
    "notify": {"label": "Send me a notification", "needs_lead": False},
    "send_email": {"label": "Send the lead an email", "needs_lead": True},
    "webhook": {"label": "Send the details to my own web address (webhook)", "needs_lead": False},
    "add_dnc": {"label": "Add the lead to the do-not-contact list", "needs_lead": True},
    "add_note": {"label": "Add a note to the lead's timeline", "needs_lead": True},
    # Work on a whole list. Leave the list name empty to use the list behind the event. The two that cost credits stop and ask for approval
    # (the price is shown first), run inside the daily limit for automated steps, and the run waits for the check to end before the next block.
    "check_list": {"label": "Check the list (asks me to approve the price)", "needs_lead": False, "paid": True},
    "enrich_list": {"label": "Enrich the list (asks me to approve the price)", "needs_lead": False, "paid": True},
    "ask_campaign": {"label": "Tell me the list is ready for an email campaign", "needs_lead": False},
    # My territory: they work on the business the visit, call, letter or note was logged on, for the person who logged it.
    "territory_follow_up": {"label": "Plan a follow-up on the business", "needs_lead": False, "territory": True},
    "territory_note": {"label": "Add a note to the business", "needs_lead": False, "territory": True},
}
TERRITORY_ACTIONS = {"territory_follow_up", "territory_note"}
# An advisor's own workflows (Improvement 2.3): one trigger, and only steps that cost nothing and contact nobody. No webhook (it could send
# the organisation's data out), no email (it would skip the territory's contact rules), no paid step (shared credits), no do-not-contact
# (it closes the business for the whole organisation), no ifs (their conditions read saved companies).
OWN_EVENTS = {TERRITORY_EVENT}
OWN_ACTIONS = {"notify", "territory_follow_up", "territory_note"}
OWN_BLOCKS = {"action", "wait", "stop"}
MAX_OWN = 10
PAID_ACTIONS = {"check_list": "run_check", "enrich_list": "run_enrich"}
ADMIN_ACTOR = {"operator_id": "", "is_admin": True}  # a workflow belongs to the organisation, so it may use any of its lists
ACTIONS: Dict[str, str] = {k: v["label"] for k, v in ACTION_INFO.items()}
STAGES = ["new", "contacted", "interested", "meeting", "won", "lost", "do_not_contact"]

# Who a workflow applies to. op "is"/"is_not" compare a choice; "contains" matches part of the text; yes/no for "has" fields.
CONDITION_FIELDS: Dict[str, Dict[str, Any]] = {
    "stage": {"label": "Stage", "ops": ["is", "is_not"], "values": STAGES},
    "industry": {"label": "Industry", "ops": ["contains", "not_contains"]},
    "region": {"label": "Town or area", "ops": ["contains", "not_contains"]},
    "has_email": {"label": "Has an email address", "ops": ["is"], "values": ["yes", "no"]},
    "has_phone": {"label": "Has a phone number", "ops": ["is"], "values": ["yes", "no"]},
    "in_list": {"label": "Is in the list", "ops": ["is", "is_not"]},
}
MAX_RULES = 30
MAX_BLOCKS = 25
MAX_DEPTH = 2
MAX_WAIT_HOURS = 24 * 30
DEFAULT_PER_DAY = 100
KEEP_RUNS_DAYS = 45
DUPLICATE = "duplicate"


# ── Saving a workflow ───────────────────────────────────────────────────────
# What people and models call a comparison, said the way the engine says it.
_OP_WORDS = {"equals": "is", "equal": "is", "==": "is", "=": "is", "eq": "is", "is_equal_to": "is", "not_equals": "is_not", "not_equal": "is_not", "!=": "is_not",
             "ne": "is_not", "isnt": "is_not", "is not": "is_not", "includes": "contains", "has": "contains", "does_not_contain": "not_contains",
             "excludes": "not_contains", "not contains": "not_contains"}


def clean_condition(raw: Any) -> Optional[Dict[str, str]]:
    raw = raw if isinstance(raw, dict) else {}
    field = str(raw.get("field") or "")
    spec = CONDITION_FIELDS.get(field)
    op = _OP_WORDS.get(str(raw.get("op") or "").strip().lower(), str(raw.get("op") or ""))
    value = str(raw.get("value") or "").strip()[:120]
    if not spec or op not in spec["ops"] or not value:
        return None
    if spec.get("values") and value not in spec["values"]:
        return None
    return {"field": field, "op": op, "value": value}


def _clean_pos(raw: Any) -> Optional[Dict[str, int]]:
    """Where a card was dragged to on the builder canvas (display only; it never changes what runs). None when it is not a place."""
    if not isinstance(raw, dict):
        return None
    try:
        x, y = int(raw.get("x")), int(raw.get("y"))
    except (TypeError, ValueError):
        return None
    return {"x": min(max(x, 0), 20000), "y": min(max(y, 0), 20000)}


def _clean_blocks(raw: Any, depth: int, count: List[int], trusted: frozenset = frozenset()) -> Optional[List[Dict[str, Any]]]:
    """The flow in the shape the engine runs, or None when a block is not valid. Old rules (a plain list of actions) read as the same flow."""
    out: List[Dict[str, Any]] = []
    for b in raw if isinstance(raw, list) else []:
        b = b if isinstance(b, dict) else {}
        count[0] += 1
        if count[0] > MAX_BLOCKS:
            return None
        kind = str(b.get("type") or "action")
        if kind == "wait":
            try:
                hours = int(b.get("hours"))
            except (TypeError, ValueError):
                return None
            if not 1 <= hours <= MAX_WAIT_HOURS:
                return None
            out.append({"type": "wait", "hours": hours})
        elif kind == "stop":
            out.append({"type": "stop"})
        elif kind == "if":
            cond = clean_condition(b.get("cond"))
            if cond is None or depth >= MAX_DEPTH:
                return None
            then, other = _clean_blocks(b.get("then"), depth + 1, count, trusted), _clean_blocks(b.get("else"), depth + 1, count, trusted)
            if then is None or other is None or not (then or other):
                return None
            out.append({"type": "if", "cond": cond, "then": then, "else": other})
        elif kind == "action":
            action = str(b.get("action") or "")
            value = str(b.get("value") or "").strip()[:2000]
            if action not in ACTION_INFO:
                return None
            if action == "set_stage" and value not in STAGES:
                return None
            if action in ("add_to_list", "notify", "send_email", "add_note", "follow_up", "webhook", "territory_note") and not value:
                return None
            step: Dict[str, Any] = {"type": "action", "action": action, "value": value, "subject": str(b.get("subject") or "")[:200]}
            if action in ("follow_up", "territory_follow_up"):
                try:
                    step["days"] = min(max(int(b.get("days") if b.get("days") is not None else 1), 0), 365)
                except (TypeError, ValueError):
                    return None
            if action == "webhook":
                from app.services.webhook_dispatcher import url_problem

                if not value.lower().startswith(("https://", "http://")):
                    return None
                # An address this workflow already holds is not looked up again (a DNS blip must not drop it or block every later save).
                if value not in trusted and url_problem(value):
                    return None
            out.append(step)
        else:
            return None
        pos = _clean_pos(b.get("pos"))
        if pos and out:
            out[-1]["pos"] = pos
    return out


def _has_action(blocks: List[Dict[str, Any]], action: str) -> bool:
    return any((b.get("type") == "action" and b.get("action") == action) or (b.get("type") == "if" and (_has_action(b.get("then") or [], action) or _has_action(b.get("else") or [], action)))
               for b in blocks)


def _kinds_used(blocks: List[Dict[str, Any]]) -> set:
    """Every block type and action in the flow, ifs included: {("action", "notify"), ("wait", ""), ...}."""
    out: set = set()
    for b in blocks:
        out.add((b.get("type", "action"), b.get("action", "") if b.get("type", "action") == "action" else ""))
        if b.get("type") == "if":
            out |= _kinds_used(b.get("then") or []) | _kinds_used(b.get("else") or [])
    return out


def _webhook_urls(blocks: Any) -> set:
    out: set = set()
    for b in blocks if isinstance(blocks, list) else []:
        if not isinstance(b, dict):
            continue
        if b.get("type", "action") == "action" and b.get("action") == "webhook" and b.get("value"):
            out.add(str(b["value"]))
        out |= _webhook_urls(b.get("then")) | _webhook_urls(b.get("else"))
    return out


def _clean_id(raw: Any) -> str:
    """A client-supplied id kept to safe characters and 64 long; a new one when nothing usable is left."""
    given = re.sub(r"[^A-Za-z0-9_-]", "", str(raw or ""))[:64]
    return given or f"wf_{uuid.uuid4().hex[:8]}"


def clean_workflow(raw: Dict[str, Any], trusted: frozenset = frozenset(), own: bool = False) -> Optional[Dict[str, Any]]:
    """A workflow in the shape the engine runs, or None when it is not valid. Looks up web addresses (DNS), so call it off the event loop
    (see clean_all). trusted holds addresses already saved, which are not looked up again. own: an advisor's own workflow, held to
    OWN_EVENTS, OWN_ACTIONS and OWN_BLOCKS."""
    event = str(raw.get("event") or "")
    info = EVENT_INFO.get(event)
    if info is None or (own and event not in OWN_EVENTS):
        return None
    when = raw.get("when") or {}
    outcome = str(when.get("outcome") or "")
    if outcome and outcome not in info["outcomes"]:
        return None
    kind = str(when.get("kind") or "")
    if kind and kind not in info.get("kinds", []):
        return None
    flow = _clean_blocks(raw.get("do"), 0, [0], trusted)
    if not flow:
        return None
    used = _kinds_used(flow)
    if event != TERRITORY_EVENT and any(a in TERRITORY_ACTIONS for _, a in used):
        return None  # these work on the business behind a territory entry, which no other event has
    if own and (any(t not in OWN_BLOCKS for t, _ in used) or any(a and a not in OWN_ACTIONS for _, a in used) or raw.get("conditions")):
        return None
    if (event == "check.completed" and _has_action(flow, "check_list")) or (event == "enrich.completed" and _has_action(flow, "enrich_list")):
        return None  # a check that starts a check when it ends never stops
    conditions = []
    for c in (raw.get("conditions") or [])[:6]:
        cond = clean_condition(c)
        if cond is None:
            return None
        conditions.append(cond)
    lim = raw.get("limits") if isinstance(raw.get("limits"), dict) else {}
    reenroll = str(lim.get("reenroll") or "every")
    if reenroll not in ("every", "once", "days"):
        reenroll = "every"
    if reenroll == "every" and event == "email.opened" and _has_action(flow, "send_email"):
        reenroll = "once"  # an email that is opened sends an email that is opened: without a limit it never stops
    try:
        per_day = min(max(int(lim.get("per_day") or DEFAULT_PER_DAY), 1), 1000)
        days = min(max(int(lim.get("days") or 7), 1), 365)
    except (TypeError, ValueError):
        return None
    cleaned = {"id": _clean_id(raw.get("id")), "name": str(raw.get("name") or "").strip()[:80] or "Untitled workflow",
               "enabled": bool(raw.get("enabled", True)), "event": event,
               "when": {**({"outcome": outcome} if outcome else {}), **({"kind": kind} if kind else {})}, "conditions": conditions,
               "do": flow, "limits": {"reenroll": reenroll, "days": days, "per_day": per_day}}
    trigger_pos = _clean_pos(raw.get("trigger_pos"))
    if trigger_pos:
        cleaned["trigger_pos"] = trigger_pos
    return cleaned


def _mask_url(url: str) -> str:
    from urllib.parse import urlparse

    u = urlparse(url)
    return f"{u.scheme}://{u.hostname}/…" if u.scheme and u.hostname else "…"


def _mask_blocks(blocks: Any) -> Any:
    out = []
    for b in blocks if isinstance(blocks, list) else []:
        if not isinstance(b, dict):
            out.append(b)
            continue
        b = dict(b)
        if b.get("action") == "webhook" and b.get("value"):
            b["value"] = _mask_url(str(b["value"]))
        if b.get("type") == "if":
            b["then"], b["else"] = _mask_blocks(b.get("then")), _mask_blocks(b.get("else"))
        out.append(b)
    return out


def mask_webhooks(w: Dict[str, Any]) -> Dict[str, Any]:
    """The workflow with each webhook address cut to its host: the path and query often hold the secret."""
    return {**w, "do": _mask_blocks(w.get("do"))}


async def get_workflows(db: AsyncSession) -> List[Dict[str, Any]]:
    """The organisation's workflows (advisors' own ones are kept apart: see own_workflows)."""
    from app.models.models import ConnectionRules

    row = await db.get(ConnectionRules, "default")
    return [w for w in ((row.rules or {}).get("workflows") or []) if isinstance(w, dict)] if row else []


async def advisor_workflows(db: AsyncSession) -> Dict[str, List[Dict[str, Any]]]:
    """{owner id: their own workflows}, each carrying owner_id."""
    from app.models.models import ConnectionRules

    row = await db.get(ConnectionRules, "default")
    held = ((row.rules or {}).get("advisor_workflows") or {}) if row else {}
    return {o: [{**w, "owner_id": o} for w in (ws or []) if isinstance(w, dict)] for o, ws in held.items() if isinstance(ws, list)}


async def own_workflows(db: AsyncSession, owner: str) -> List[Dict[str, Any]]:
    return (await advisor_workflows(db)).get(owner, [])


async def all_workflows(db: AsyncSession) -> List[Dict[str, Any]]:
    """What the engine runs: the organisation's workflows and every advisor's own."""
    return await get_workflows(db) + [w for ws in (await advisor_workflows(db)).values() for w in ws]


async def _locked_rules(db: AsyncSession):
    """The rules row, locked until commit, so two saves at once (an admin and an advisor, or two advisors) can't undo each other."""
    from app.models.models import ConnectionRules

    return (await db.execute(select(ConnectionRules).where(ConnectionRules.id == "default").with_for_update())).scalars().first()


async def save_own(db: AsyncSession, owner: str, items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Replace one advisor's own workflows. Raises ValueError naming the first one that isn't allowed. Ids stay unique across everyone's."""
    from app.models.models import ConnectionRules

    if len(items) > MAX_OWN:
        raise ValueError(f"You can have up to {MAX_OWN} workflows of your own. Delete one first.")
    loop = asyncio.get_running_loop()
    clean: List[Dict[str, Any]] = []
    for item in items:
        w = await loop.run_in_executor(None, lambda i=item: clean_workflow(i, own=True))
        if w is None:
            name = str((item or {}).get("name") or "A workflow")
            raise ValueError(f"“{name}” isn't complete or uses a step you can't use. Your workflows start when you log something in My territory, "
                             "and can plan a follow-up, add a note, wait, or send you a reminder.")
        clean.append(w)
    row = await _locked_rules(db)
    rules = dict(row.rules or {}) if row else {}
    held = dict(rules.get("advisor_workflows") or {})
    taken = {w.get("id") for w in rules.get("workflows") or [] if isinstance(w, dict)}
    taken |= {w.get("id") for o, ws in held.items() if o != owner for w in (ws or []) if isinstance(w, dict)}
    locked = {w.get("id") for w in held.get(owner) or [] if isinstance(w, dict) and w.get("off_by_admin")}
    seen: set = set()
    for w in clean:
        if w["id"] in taken or w["id"] in seen:
            w["id"] = f"wf_{uuid.uuid4().hex[:8]}"
        seen.add(w["id"])
        if w["id"] in locked:  # only the administrator's switch turns it back on
            w["enabled"], w["off_by_admin"] = False, True
    held[owner] = clean
    rules["advisor_workflows"] = held
    if row is None:
        db.add(ConnectionRules(id="default", rules=rules))
    else:
        row.rules = rules
    await db.commit()
    return [{**w, "owner_id": owner} for w in clean]


async def set_own_enabled(db: AsyncSession, workflow_id: str, enabled: bool) -> Optional[Dict[str, Any]]:
    """Switch one advisor's workflow on or off (an administrator's switch); the workflow, or None when there is no such one."""
    row = await _locked_rules(db)
    rules = dict(row.rules or {}) if row else {}
    held = dict(rules.get("advisor_workflows") or {})
    for owner, ws in held.items():
        for i, w in enumerate(ws or []):
            if isinstance(w, dict) and w.get("id") == workflow_id:
                ws = list(ws)
                ws[i] = {**w, "enabled": bool(enabled), "off_by_admin": not enabled}
                held[owner] = ws
                rules["advisor_workflows"] = held
                row.rules = rules
                await db.commit()
                return {**ws[i], "owner_id": owner}
    return None


async def clean_all(db: AsyncSession, items: List[Dict[str, Any]]) -> List[Optional[Dict[str, Any]]]:
    """Every item cleaned (None where one is not valid), the address lookups done once and off the event loop. Ids are unique within the list."""
    trusted: set = set()
    for w in await get_workflows(db):
        trusted |= _webhook_urls(w.get("do"))
    frozen = frozenset(trusted)
    loop = asyncio.get_running_loop()
    out = [await loop.run_in_executor(None, clean_workflow, i, frozen) for i in items[:MAX_RULES]]
    seen: set = set()
    for w in out:
        if w is not None:
            if w["id"] in seen:
                w["id"] = f"wf_{uuid.uuid4().hex[:8]}"
            seen.add(w["id"])
    return out


async def save_workflows(db: AsyncSession, items: List[Dict[str, Any]], cleaned: Optional[List[Optional[Dict[str, Any]]]] = None) -> List[Dict[str, Any]]:
    """Save the workflows. Pass cleaned (from clean_all) when the caller already checked them, so the lookups are not done twice."""
    from app.models.models import ConnectionRules

    clean = [w for w in (cleaned if cleaned is not None else await clean_all(db, items)) if w]
    row = await _locked_rules(db)
    rules = dict(row.rules or {}) if row else {}
    rules["workflows"] = clean
    if row is None:
        db.add(ConnectionRules(id="default", rules=rules))
    else:
        row.rules = rules
    await db.commit()
    return clean


# ── Matching ────────────────────────────────────────────────────────────────
def matches(rule: Dict[str, Any], event: str, data: Dict[str, Any]) -> bool:
    if not rule.get("enabled") or rule.get("event") != event:
        return False
    if rule.get("owner_id") and str(data.get("by_id") or "") != rule["owner_id"]:
        return False  # an advisor's workflow answers only to what that advisor logs
    if event == TERRITORY_EVENT:
        when = rule.get("when") or {}
        return (not when.get("kind") or str(data.get("kind") or "") == when["kind"]) and (not when.get("outcome") or str(data.get("outcome") or "") == when["outcome"])
    want = (rule.get("when") or {}).get("outcome")
    if not want:
        return True
    if event == "call.completed":
        return str(data.get("outcome") or "") == want
    if event == "campaign.reply":
        return str((data.get("reply") or {}).get("category") or "") == want
    return True


def _email_of(event: str, data: Dict[str, Any]) -> str:
    if event == "campaign.reply":
        return str((data.get("reply") or {}).get("email") or "")
    if event == "meeting.booked":
        return str((data.get("meeting") or {}).get("email") or "")
    if event == "email.opened":
        return str(data.get("email") or "")
    return ""


async def _list_ids(db: AsyncSession, name: str) -> set:
    """The ids in one list. The lists are read once per session (one event) and read again after a block adds to a list."""
    from app.api.lead_lists import _load

    cache = db.info.get("wf_lists")
    if cache is None:
        cache = db.info["wf_lists"] = {}
        for l in await _load(db):
            cache.setdefault(str(l.get("name", "")).strip().lower(), set()).update(l.get("ids", []))
    return cache.get((name or "").strip().lower(), set())


async def check(db: AsyncSession, cond: Dict[str, str], lead: Optional[LeadAccount]) -> bool:
    """Whether one filter holds for this lead. With no lead behind the event, a filter on the lead cannot hold, and "is not" / "does not contain" does."""
    if lead is None:
        return cond["op"] in ("is_not", "not_contains")
    field, op, value = cond["field"], cond["op"], cond["value"]
    if field == "stage":
        got = (lead.stage or "new") == value
    elif field in ("industry", "region"):
        got = value.lower() in (getattr(lead, field) or "").lower()
        return got if op == "contains" else not got
    elif field in ("has_email", "has_phone"):
        has = bool((lead.email if field == "has_email" else lead.phone) or "")
        return has == (value == "yes")
    elif field == "in_list":
        got = lead.id in await _list_ids(db, value)
    else:
        return False
    return got if op == "is" else not got


def describe_condition(cond: Dict[str, str]) -> str:
    spec = CONDITION_FIELDS.get(cond["field"], {})
    ops = {"is": "is", "is_not": "is not", "contains": "contains", "not_contains": "does not contain"}
    return f"{spec.get('label', cond['field'])} {ops.get(cond['op'], cond['op'])} {cond['value']}"


# ── Doing the blocks ────────────────────────────────────────────────────────
def _fill(text: str, lead: Optional[LeadAccount], data: Optional[Dict[str, Any]] = None) -> str:
    if lead is not None:
        return H.fill(text, lead)
    name = str((data or {}).get("business_name") or "")
    return re.sub(r"\{\{\s*(business|company)\s*\}\}", name or "the business", text or "") if name or "{{" in (text or "") else (text or "")


async def _territory_action(db: AsyncSession, step: Dict[str, Any], rule: Dict[str, Any], data: Dict[str, Any], dry: bool) -> str:
    """Plan a follow-up on, or add a note to, the business a territory entry was logged on, as the person who logged it."""
    from app.models.models import BusinessActivity

    act_id, biz_id, who = str(data.get("activity_id") or ""), str(data.get("business_id") or ""), str(data.get("by_id") or "")
    if not act_id or not biz_id:
        return "skipped: no territory entry behind this event"
    name = str(data.get("business_name") or "the business")
    if step["action"] == "territory_follow_up":
        days = int(step.get("days") or 0)
        due = (datetime.utcnow() + timedelta(days=days)).date()
        if dry:
            return f"would plan a follow-up on {name} for {due.strftime('%d %b')}"
        row = await db.get(BusinessActivity, act_id)
        if row is None or row.deleted_at is not None:
            return "skipped: the entry was deleted"
        if row.follow_up_due is not None and row.follow_up_done_at is None:
            return f"kept the follow-up already set for {row.follow_up_due.strftime('%d %b')}"
        row.follow_up_due, row.follow_up_done_at = due, None
        return f"planned a follow-up on {name} for {due.strftime('%d %b')}"
    text = _fill(step["value"], None, data)[:1000]
    if dry:
        return f"would add a note to {name}: “{text[:200]}”"
    db.add(BusinessActivity(id=f"act_{uuid.uuid4().hex[:16]}", business_id=biz_id, kind="note", note=text, by_id=who,
                            by_name=f"{data.get('by_name') or 'You'} (workflow: {rule.get('name') or 'workflow'})"[:200]))
    return f"added a note to {name}"


async def run_action(db: AsyncSession, org_id: str, lead: Optional[LeadAccount], step: Dict[str, Any], rule: Dict[str, Any], dry: bool = False,
                     event: str = "", data: Optional[Dict[str, Any]] = None) -> str:
    """One action. Returns a short result for the run. With dry set, nothing is changed: it says what it would do."""
    action, value = step["action"], step["value"]
    if action in TERRITORY_ACTIONS:
        return await _territory_action(db, step, rule, data or {}, dry)
    if ACTION_INFO[action]["needs_lead"] and lead is None:
        return "skipped: this event has no lead behind it"
    would = "would " if dry else ""
    if action == "set_stage":
        if not dry:
            await C.change_stage(db, lead, value, via="workflow", note=rule.get("name") or "")
        return f"{would}set stage to {value.replace('_', ' ')}" + (f" (it is {(lead.stage or 'new').replace('_', ' ')} now)" if dry else "")
    if action == "add_note":
        if not dry:
            await C.record_event(db, "note", lead_id=lead.id, ref_id=f"{rule['id']}:{uuid.uuid4().hex[:6]}", summary=_fill(value, lead)[:500])
        return f"would add a note to the timeline: “{_fill(value, lead)[:200]}”" if dry else "add a note"
    if action == "notify":
        if not dry:
            # An advisor's own workflow tells only them; the organisation's tells everyone, as before.
            db.add(Notification(id=f"n_{uuid.uuid4().hex[:8]}", text=_fill(value, lead, data)[:300], type="info", time="Just now",
                                link={"app": "leads", "id": lead.id} if lead is not None else {"app": "leads", "view": "territory"} if (data or {}).get("business_id") else None,
                                operator_id=rule.get("owner_id") or None))
        return f"would send you: “{_fill(value, lead, data)[:200]}”" if dry else "send you a notification"
    if action == "follow_up":
        days = int(step.get("days") or 0)
        if not dry:
            lead.next_action = _fill(value, lead)[:200]
            lead.next_action_at = datetime.utcnow() + timedelta(days=days)
        due = f", due {(datetime.utcnow() + timedelta(days=days)).strftime('%d %b')}" if dry else ""
        return f"{would}plan a follow-up “{_fill(value, lead)[:60]}” in {days} day{'s' if days != 1 else ''}{due}"
    if action == "add_dnc":
        if not dry:
            await C.add_block(db, phone=lead.phone, email=lead.email, registry_id=lead.registry_id or "", name=lead.name,
                              reason=f"Workflow: {rule['name']}", source="manual")
            await C.change_stage(db, lead, "do_not_contact", via="workflow", note=rule.get("name") or "")
        return f"would add {lead.name} to do-not-contact: no app contacts them again" if dry else "add to do-not-contact"
    if action == "add_to_list":
        if not dry:
            from app.api.lead_lists import put_in_list

            await put_in_list(db, "", value, [lead.id])
            db.info.pop("wf_lists", None)
        return f"{would}add to the list {value}"
    if action == "send_email":
        if dry:
            return f"would email {lead.email or 'the lead (no address)'}: subject “{(step.get('subject') or 'Following up')[:80]}”, message “{_fill(value, lead)[:200]}”"
        ent = await H.entitled(db, org_id)
        if not ent.get("leads"):
            return "skipped: sending needs the Leads plan"
        res = await H.send_lead_email(db, org_id, lead, step.get("subject") or "Following up", _fill(value, lead), f"workflow:{rule['id']}")
        return "email sent" if res.get("status") == "sent" else f"email skipped: {res.get('why') or res.get('reason') or res.get('status')}"
    if action == "webhook":
        if dry:
            return f"would send {lead.name if lead else 'the details'} (name, email, phone, stage) to {_mask_url(value)}"
        return await _post_webhook(value, rule, event, lead, data or {})
    if action == "ask_campaign":
        name = value.strip() or str((data or {}).get("list_name") or "")
        if not name:
            return "skipped: no list behind this event"
        if not dry:
            # Starting a campaign is always the person's own step: this only tells them the list is ready.
            db.add(Notification(id=f"n_{uuid.uuid4().hex[:8]}", text=f"“{name}” is ready. Open Email campaigns to start the campaign when you want to."[:300], type="info", time="Just now", link=None))
        return f"{would}tell you “{name}” is ready for an email campaign"
    return "unknown action"


async def _post_webhook(url: str, rule: Dict[str, Any], event: str, lead: Optional[LeadAccount], data: Dict[str, Any]) -> str:
    from urllib.parse import urlparse

    import httpx

    from app.services.webhook_dispatcher import check_url

    problem, ip = await asyncio.get_running_loop().run_in_executor(None, check_url, url)
    if problem:
        return f"not sent: {problem}"
    body = {"workflow": rule["name"], "event": event, "at": datetime.utcnow().isoformat() + "Z",
            "lead": {"id": lead.id, "name": lead.name, "email": lead.email, "phone": lead.phone, "stage": lead.stage, "industry": lead.industry, "region": lead.region} if lead else None}
    target, extra = url, {}
    if ip:  # connect to the address that was checked, not to whatever the name points at now
        u = urlparse(url)
        netloc = f"[{ip}]" if ":" in ip else ip
        if u.port:
            netloc += f":{u.port}"
        target = u._replace(netloc=netloc).geturl()
        extra = {"headers": {"Host": u.netloc.rsplit("@", 1)[-1]}, "extensions": {"sni_hostname": u.hostname}}
    try:
        async with httpx.AsyncClient(timeout=8, follow_redirects=False) as c:
            r = await c.post(target, json=body, **extra)
        if not 200 <= r.status_code < 300:
            raise RuntimeError(f"your address answered {r.status_code}")
        return f"sent to your web address ({r.status_code})"
    except httpx.HTTPError as err:
        raise RuntimeError(f"could not reach your address ({type(err).__name__})")


def _line(label: str, result: str = "", ok: bool = True) -> Dict[str, Any]:
    return {"at": datetime.utcnow().isoformat() + "Z", "label": label, "result": result, "ok": ok}


def _action_label(step: Dict[str, Any]) -> str:
    return ACTION_INFO.get(step.get("action"), {}).get("label", step.get("action", "Action"))


CHECK_POLL_MINUTES = 1


async def _paid_block(db: AsyncSession, run: WorkflowRun, step: Dict[str, Any], queue: List[Dict[str, Any]], log: List[Dict[str, Any]], dry: bool) -> Optional[str]:
    """A check or enrich of a list. Three moments, one per call: (1) stop with the price and wait for the person's approval; (2) once approved,
    start the check job and park the run; (3) when the run wakes, see whether the job ended, and carry on or park again.
    Returns None to carry on with the next block, or the status to stop with (the caller has `queue` and `log` as they should be saved)."""
    from app.services import agent_runs as AR
    from app.services import company_check_job as job

    if step.get("type") == "await_job":
        doc = await job.get_job(step["job_id"])
        if doc.get("status") == "running":
            run.resume_at = datetime.utcnow() + timedelta(minutes=CHECK_POLL_MINUTES)
            queue.insert(0, step)
            return "waiting"
        try:
            log.append(_line(step["label"], await AR.settle_paid(db, step["tool"], step["started"], doc)))
            return None
        except AR.StepStopped as why:
            queue.insert(0, {**step["step"], "approved": False})  # Try again asks for approval again
            log.append(_line(step["label"], str(why), ok=False))
            return "failed"
    action = step["action"]
    tool = PAID_ACTIONS[action]
    label = _action_label(step)
    name = str(step.get("value") or "").strip()
    if not name:
        log.append(_line(label, "skipped: no list behind this event"))
        return None
    if dry:
        log.append(_line(label, f"would show the price of “{name}” and wait for your approval"))
        return None
    if not step.get("approved"):
        q = await AR.quote_paid(db, tool, name, ADMIN_ACTOR)
        queue.insert(0, {**step, "quote": q})
        log.append(_line(label, q["problem"] or f"waiting for your approval: up to {q['credits']} credits on {q['companies']} companies", ok=not q["problem"]))
        db.add(Notification(id=f"n_{uuid.uuid4().hex[:8]}", text=f"A workflow needs your approval to {label.split(' (')[0].lower()} “{name}”: open Workflows."[:300], type="info", time="Just now", link=None))
        return "approval"
    try:
        started = await AR.start_paid(db, tool, name, ADMIN_ACTOR, chain=int(step.get("chain") or 0))
    except AR.StepStopped as why:
        queue.insert(0, {**step, "approved": False})  # Try again asks for approval again
        log.append(_line(label, str(why), ok=False))
        return "failed"
    queue.insert(0, {"type": "await_job", "job_id": started["job_id"], "tool": tool, "label": label.split(" (")[0], "step": {k: v for k, v in step.items() if k not in ("quote", "approved")},
                     "started": {"quote": started["quote"], "list": started["list"], "companies": started["companies"]}})
    log.append(_line(label.split(" (")[0], f"started on {started['companies']} companies in “{started['list']}” (up to {started['quote']['credits']} credits)"))
    run.resume_at = datetime.utcnow() + timedelta(minutes=CHECK_POLL_MINUTES)
    return "waiting"


async def answer_approval(db: AsyncSession, run: WorkflowRun, action: str) -> str:
    """The person's answer to a run that shows a price: "approve" carries on (the check starts), "decline" ends the run there. Returns "" or why not."""
    from app.services import agent_runs as AR

    queue = [dict(s) for s in (run.queue or [])]
    if run.status != "approval" or not queue or queue[0].get("action") not in PAID_ACTIONS:
        return "That run is not waiting for your approval."
    head = queue[0]
    if action == "decline":
        run.status, run.queue, run.resume_at = "stopped", [], None
        run.log = list(run.log or []) + [_line("Stopped", f"You stopped here: the price of “{head.get('value')}” was not approved, so nothing was spent on it or on the blocks after it.")]
        run.updated_at = datetime.utcnow()
        return ""
    q = await AR.quote_paid(db, PAID_ACTIONS[head["action"]], str(head.get("value") or ""), ADMIN_ACTOR)  # the price may have moved
    if q["problem"]:
        head["quote"] = q
        run.queue = [head] + queue[1:]
        run.log = list(run.log or []) + [_line(_action_label(head), q["problem"], ok=False)]
        return q["problem"]
    head["approved"] = True
    run.queue = [head] + queue[1:]
    run.log = list(run.log or []) + [_line("Approved", f"you approved up to {q['credits']} credits")]
    if not await continue_run(db, run):
        return "That run is already going."
    return ""


async def advance(db: AsyncSession, org_id: str, run: WorkflowRun, rule: Dict[str, Any], lead: Optional[LeadAccount], dry: bool = False,
                  event: str = "", data: Optional[Dict[str, Any]] = None, plan: Optional[Dict[str, Any]] = None) -> None:
    """Carry a run forward from where it stands until it ends, waits or a block fails. The run keeps what is still to do, so a wait or a retry picks up there."""
    queue = [dict(s) for s in (run.queue or [])]
    log = list(run.log or [])
    status = "done"
    while queue:
        step = queue.pop(0)
        kind = step.get("type", "action")
        if kind == "stop":
            log.append(_line("Stop", "The workflow ended here."))
            queue = []
            break
        if kind == "wait":
            hours = int(step["hours"])
            if dry:
                log.append(_line("Wait", f"would wait {hours} hour{'s' if hours != 1 else ''}"))
                continue
            run.resume_at = datetime.utcnow() + timedelta(hours=hours)
            log.append(_line("Wait", f"until {run.resume_at.strftime('%d %b %H:%M')} UTC"))
            status = "waiting"
            break
        if kind == "if":
            n = len(plan["decisions"]) if plan is not None else 0
            # A trial can choose which way each if goes (to show every path); a real run always asks the company.
            yes = plan["forced"][n] if plan is not None and n < len(plan["forced"]) else await check(db, step["cond"], lead)
            if plan is not None:
                plan["decisions"].append(yes)
            log.append(_line(f"If {describe_condition(step['cond'])}", "yes" if yes else "no"))
            queue = [dict(s) for s in (step["then"] if yes else step["else"])] + queue
            continue
        if kind == "await_job" or (kind == "action" and step.get("action") in PAID_ACTIONS):
            done = await _paid_block(db, run, step, queue, log, dry)
            if done is not None:
                status = done
                break
            continue
        try:
            log.append(_line(_action_label(step), await run_action(db, org_id, lead, step, rule, dry, event, data)))
        except Exception as err:
            logger.warning("[workflow] %s: %s failed: %s", rule.get("name"), step.get("action"), err)
            log.append(_line(_action_label(step), str(err)[:200] or "it did not finish", ok=False))
            queue.insert(0, step)
            status = "failed"
            break
    run.log, run.queue, run.status = log, queue, status
    if status != "waiting":
        run.resume_at = None
    run.updated_at = datetime.utcnow()


def _key(rule: Dict[str, Any], event: str, data: Dict[str, Any], lead: Optional[LeadAccount]) -> str:
    # Meetings, campaigns and posts arrive nested ({"meeting": {...}}), so their id is one level down; without it a second one looked like a repeat.
    nested = next((data[k].get("id") for k in ("meeting", "campaign", "post", "reply") if isinstance(data.get(k), dict) and data[k].get("id")), "")
    key = f"{rule['id']}:{event}:{data.get('id') or data.get('call_id') or nested or ''}:{lead.id if lead else ''}"
    if len(key) <= 240:
        return key
    # Cutting a long key short could make two different events look the same; a hash of the whole key cannot.
    return key[:180] + ":" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:32]


async def _blocked_why(db: AsyncSession, rule: Dict[str, Any], lead: Optional[LeadAccount], key: str) -> str:
    """Why this workflow should not start for this lead now, or ''."""
    if (await db.execute(select(func.count()).select_from(WorkflowRun).where(WorkflowRun.event_key == key))).scalar():
        return DUPLICATE
    lim = rule.get("limits") or {}
    today = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    started = (await db.execute(select(func.count()).select_from(WorkflowRun).where(WorkflowRun.workflow_id == rule["id"], WorkflowRun.created_at >= today,
                                                                                      WorkflowRun.status != "skipped"))).scalar() or 0
    if started >= int(lim.get("per_day") or DEFAULT_PER_DAY):
        return f"today's limit of {lim.get('per_day') or DEFAULT_PER_DAY} runs was reached"
    if lead is not None and lim.get("reenroll") in ("once", "days"):
        q = select(func.count()).select_from(WorkflowRun).where(WorkflowRun.workflow_id == rule["id"], WorkflowRun.lead_id == lead.id, WorkflowRun.status != "skipped")
        if lim["reenroll"] == "days":
            q = q.where(WorkflowRun.created_at >= datetime.utcnow() - timedelta(days=int(lim.get("days") or 7)))
        if (await db.execute(q)).scalar():
            return "this lead already went through it" if lim["reenroll"] == "once" else f"this lead went through it in the last {lim.get('days')} days"
    return ""


def _bind(blocks: List[Dict[str, Any]], list_name: str, chain: int) -> List[Dict[str, Any]]:
    """The flow for one run of a list event: an action that works on a list and has no list typed takes the list behind the event, and a
    check or enrich remembers how many automated checks came before it (see MAX_CHAIN). Done when the run starts, because a wait loses the event."""
    out: List[Dict[str, Any]] = []
    for b in blocks:
        b = dict(b)
        if b.get("type", "action") == "action" and b.get("action") in ("check_list", "enrich_list", "ask_campaign"):
            if not str(b.get("value") or "").strip():
                b["value"] = list_name
            b["chain"] = chain
        elif b.get("type") == "if":
            b["then"], b["else"] = _bind(b.get("then") or [], list_name, chain), _bind(b.get("else") or [], list_name, chain)
        out.append(b)
    return out


def territory_context(data: Dict[str, Any]) -> Dict[str, Any]:
    """What a territory run keeps, so a step after a wait still knows its business and entry."""
    return {k: str(data.get(k) or "") for k in ("activity_id", "business_id", "business_name", "by_id", "by_name", "kind", "outcome")}


async def on_event(org_id: str, event: str, data: Dict[str, Any]) -> None:
    """The bus handler: start a run of every matching workflow, on the lead behind the event."""
    async with AsyncSessionLocal() as db:
        rules = [r for r in await all_workflows(db) if matches(r, event, data)]
        if not rules:
            return
        lead = None
        if EVENT_INFO.get(event, {}).get("lead"):
            lead = await C.lead_for(db, lead_id=str(data.get("lead_id") or (data.get("meeting") or {}).get("lead_id") or ""), phone=str(data.get("to") or ""), email=_email_of(event, data))
            if lead is None:
                # No company matched (a call to a number we do not hold, say). Say so in Activity instead of showing nothing.
                for rule in rules:
                    key = _key(rule, event, data, None)
                    if (await _blocked_why(db, rule, None, key)) == DUPLICATE:
                        continue
                    db.add(WorkflowRun(workflow_id=rule["id"], workflow_name=rule["name"], event=event, event_key=key, lead_id="", lead_name="", status="skipped",
                                       queue=[], log=[_line("Skipped", "no company in your list matches this event", ok=True)]))
                await db.commit()
                return
        chain = int(data.get("chain") or 0)
        for rule in rules:
            key = _key(rule, event, data, lead)
            why = await _blocked_why(db, rule, lead, key)
            if why == DUPLICATE:  # the same event again (a retry on our side): it already ran, so there is nothing to record
                continue
            if not why and chain >= MAX_CHAIN:
                why = f"checks started by workflows already followed each other {MAX_CHAIN} times, so this one waits for a person"
            if not why:
                for cond in rule.get("conditions") or []:
                    if not await check(db, cond, lead):
                        why = f"it did not match: {describe_condition(cond)}"
                        break
            run = WorkflowRun(workflow_id=rule["id"], workflow_name=rule["name"], event=event, event_key=key, lead_id=lead.id if lead else "",
                              lead_name=(lead.name if lead else str(data.get("business_name") or ""))[:200], status="skipped" if why else "running",
                              context=territory_context(data) if event == TERRITORY_EVENT else None,
                              queue=[] if why else (_bind(rule["do"], str(data.get("list_name") or ""), chain + 1) if event in LIST_EVENTS else list(rule["do"])),
                              log=[_line("Skipped", why, ok=True)] if why else [])
            db.add(run)
            await db.flush()
            if not why:
                await advance(db, org_id, run, rule, lead, event=event, data=data)
            # One commit per workflow: if a later one fails and the bus tries the event again, this one is already saved and counts as a duplicate.
            await db.commit()


def register() -> None:
    for ev in EVENT_INFO:
        C.subscribe(ev, on_event)


# ── Waiting runs, retries, and trying a workflow without changing anything ─────
async def _rule_of(db: AsyncSession, run: WorkflowRun) -> Optional[Dict[str, Any]]:
    return next((r for r in await all_workflows(db) if r["id"] == run.workflow_id), None)


async def _owner_left_why(db: AsyncSession, rule: Dict[str, Any], ctx: Dict[str, Any]) -> str:
    """Why an advisor's run must not go on after a wait: the advisor left, lost their territory, or the business is no longer in it. '' to go on."""
    from app.models.models import Operator, OperatorDataScope
    from app.services import territory as T

    op = await db.get(Operator, rule["owner_id"])
    if op is None or op.is_active is False:
        return "The person whose workflow this is no longer has an account."
    scope = (await db.execute(select(OperatorDataScope).where(OperatorDataScope.operator_id == rule["owner_id"]))).scalars().first()
    districts = [str(d).upper() for d in ((scope.districts if scope else None) or []) if str(d).strip()]
    if not districts:
        return "The person whose workflow this is no longer has a territory."
    try:
        await T.guard_business(db, str(op.org_id or ""), districts, ctx.get("business_id") or "")
    except T.TerritoryProblem:
        return "The business is no longer in their territory."
    return ""


async def continue_run(db: AsyncSession, run: WorkflowRun) -> bool:
    """Resume a waiting run, or retry a failed one, from the block it stopped at. False when another worker or request took it first."""
    # Take the run with one UPDATE that only matches while it still has the status we saw: of two callers, one gets the row and the other gets nothing.
    took = (await db.execute(update(WorkflowRun).where(WorkflowRun.id == run.id, WorkflowRun.status == run.status).values(status="running")
                             .returning(WorkflowRun.id).execution_options(synchronize_session=False))).first()
    if took is None:
        return False
    # The UPDATE above changed the row behind the object's back. Without this, a run that was "waiting" and goes straight back to "waiting"
    # (a wait after a wait, or a check still going) looks unchanged to the session and the row stays "running".
    await db.refresh(run, attribute_names=["status"])
    rule = await _rule_of(db, run)
    if rule is None or not rule.get("enabled"):
        run.status, run.queue, run.resume_at = "stopped", [], None
        run.log = list(run.log or []) + [_line("Stopped", "The workflow was turned off or deleted.")]
        return True
    lead = await db.get(LeadAccount, run.lead_id) if run.lead_id else None
    if run.lead_id and lead is None:
        run.status, run.queue, run.resume_at = "stopped", [], None
        run.log = list(run.log or []) + [_line("Stopped", "The company was deleted.")]
        return True
    ctx = dict(run.context or {})
    if rule.get("owner_id"):
        why = await _owner_left_why(db, rule, ctx)
        if why:
            run.status, run.queue, run.resume_at = "stopped", [], None
            run.log = list(run.log or []) + [_line("Stopped", why)]
            return True
    run.status = "running"
    await advance(db, run.org_id or "", run, rule, lead, event=run.event or "", data=ctx or None)
    return True


MAX_RESUME_FAILURES = 5
_RESUME_FAILED = "Could not continue"


async def _note_resume_failure(run_id: str, org: str, err: Exception) -> None:
    """A run that fails outside its blocks (the database, a missing row) is tried again by the loop; after a few tries it is marked failed."""
    try:
        with org_scope(org):
            async with AsyncSessionLocal() as db:
                run = await db.get(WorkflowRun, run_id)
                if run is None:
                    return
                log = list(run.log or []) + [_line(_RESUME_FAILED, str(err)[:200] or "it did not finish", ok=False)]
                run.log = log
                if sum(1 for l in log if l.get("label") == _RESUME_FAILED) >= MAX_RESUME_FAILURES:
                    run.status, run.resume_at = "failed", None
                    run.log = log + [_line("Stopped", "It could not continue after several tries. Use Retry once the problem is fixed.", ok=False)]
                run.updated_at = datetime.utcnow()
                await db.commit()
    except Exception as note_err:
        logger.warning("[workflow] could not record the failure of run %s: %s", run_id, note_err)


async def resume_due(limit: int = 50) -> int:
    """Runs whose wait is over, across every organisation (called by the background loop)."""
    with system_scope():
        async with AsyncSessionLocal() as db:
            due = (await db.execute(select(WorkflowRun.id, WorkflowRun.org_id).where(WorkflowRun.status == "waiting", WorkflowRun.resume_at <= datetime.utcnow())
                                    .order_by(WorkflowRun.resume_at).limit(limit))).all()
    done = 0
    for run_id, org in due:
        try:
            with org_scope(org):
                async with AsyncSessionLocal() as db:
                    run = await db.get(WorkflowRun, run_id)
                    if run is not None and run.status == "waiting" and await continue_run(db, run):
                        await db.commit()
                        done += 1
        except Exception as err:
            logger.warning("[workflow] could not resume run %s: %s", run_id, err)
            await _note_resume_failure(run_id, org, err)
    return done


async def prune() -> None:
    with system_scope():
        async with AsyncSessionLocal() as db:
            from sqlalchemy import delete

            await db.execute(delete(WorkflowRun).where(WorkflowRun.created_at < datetime.utcnow() - timedelta(days=KEEP_RUNS_DAYS), WorkflowRun.status.notin_(["waiting", "running", "approval"])))
            await db.commit()


async def workflow_loop() -> None:
    n = 0
    while True:
        try:
            await resume_due()
            n += 1
            if n % 120 == 0:  # about hourly
                await prune()
        except asyncio.CancelledError:
            raise
        except Exception as err:
            logger.warning("[workflow] loop error: %s", err)
        await asyncio.sleep(30)


async def test_run(db: AsyncSession, org_id: str, rule: Dict[str, Any], lead: LeadAccount) -> List[Dict[str, Any]]:
    """What the workflow would do for this lead, line by line. Nothing is changed, sent or saved."""
    return (await test_paths(db, org_id, rule, lead, []))[0]


async def test_paths(db: AsyncSession, org_id: str, rule: Dict[str, Any], lead: LeadAccount, forced: List[bool]) -> Any:
    """Like test_run, but the first ifs go the way `forced` says (True is yes) instead of the company's answer. Returns (log, decisions): the way every if went,
    so a caller that wants to show all the paths knows how many ifs there were and can ask again with the other answer."""
    cleaned = (await clean_all(db, [rule]))[0]
    if cleaned is None:
        raise ValueError("This workflow is not complete yet.")
    # A list step with no name works on the list behind the event. A trial has no real event, so it names a stand-in instead of saying "skipped".
    def name_lists(blocks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        out = []
        for b in blocks:
            if b.get("type") == "if":
                b = {**b, "then": name_lists(b["then"]), "else": name_lists(b["else"])}
            elif b.get("type", "action") == "action" and (b.get("action") in PAID_ACTIONS or b.get("action") == "ask_campaign") and not b.get("value"):
                b = {**b, "value": "your list"}
            out.append(b)
        return out

    cleaned = {**cleaned, "do": name_lists(cleaned["do"])}
    # Events with no company behind them (a post, a list) run with none, exactly as they would for real: steps that need a company say so.
    who = lead if EVENT_INFO[cleaned["event"]]["lead"] else None
    probe = WorkflowRun(workflow_id=cleaned["id"], workflow_name=cleaned["name"], event=cleaned["event"], lead_id=who.id if who else "", lead_name=who.name if who else "", queue=list(cleaned["do"]), log=[])
    sample = {"activity_id": "sample", "business_id": "sample", "business_name": lead.name} if cleaned["event"] == TERRITORY_EVENT else None
    for cond in cleaned["conditions"]:
        ok = await check(db, cond, who)
        probe.log = list(probe.log) + [_line(f"Only if {describe_condition(cond)}", "yes" if ok else "no, so it would not run")]
        if not ok:
            return probe.log, []
    plan = {"forced": list(forced), "decisions": []}
    await advance(db, org_id, probe, cleaned, who, dry=True, plan=plan, data=sample)
    return probe.log, plan["decisions"]


# Made-up companies to try a workflow on. They differ in stage, email and industry so an if or a filter can go either way. They are never saved.
SAMPLE_COMPANIES: Dict[str, Dict[str, str]] = {
    "sample_1": {"name": "Zenga Electrical Ltd", "stage": "contacted", "email": "david@zenga-electrical.example", "phone": "+441110000001", "industry": "Electrical and trades", "region": "UK"},
    "sample_2": {"name": "Brighton Cafe Ltd", "stage": "interested", "email": "hannah@brighton-cafe.example", "phone": "", "industry": "Hospitality", "region": "UK"},
    "sample_3": {"name": "Northgate Dental", "stage": "new", "email": "", "phone": "+441110000003", "industry": "Healthcare", "region": "UK"},
}


def sample_company(key: str) -> Optional[LeadAccount]:
    s = SAMPLE_COMPANIES.get(key)
    return LeadAccount(id=key, **s) if s else None


# ── Ready-made workflows ────────────────────────────────────────────────────
def _a(action: str, value: str = "", **kw: Any) -> Dict[str, Any]:
    return {"type": "action", "action": action, "value": value, **kw}


TEMPLATES: List[Dict[str, Any]] = [
    {"id": "t_pipeline", "name": "Check, enrich, then tell me the list is ready", "about": "When a list is saved or imported: checks it, enriches it, then tells you it is ready for an email campaign. Each step that costs credits shows its price and waits for your approval, and you start the campaign yourself.",
     "event": "list.imported", "when": {}, "do": [_a("check_list", ""), _a("enrich_list", ""), _a("ask_campaign", "")]},
    {"id": "t_check_only", "name": "Check every new list and tell me", "about": "Checks each list as soon as it is saved or imported, then tells you. The check shows its price and waits for your approval, so nothing is spent without a yes.",
     "event": "list.imported", "when": {}, "do": [_a("check_list", ""), _a("notify", "The check on your list is done.")]},
    {"id": "t_after_check", "name": "Enrich the list once its check is done", "about": "When a company check finishes, enriches the same list and then tells you it is ready for an email campaign. The enrich shows its price and waits for your approval.",
     "event": "check.completed", "when": {}, "do": [_a("enrich_list", ""), _a("ask_campaign", "")]},
    {"id": "t_ready", "name": "Tell me when a list is ready to email", "about": "When an enrich finishes, tells you the list is ready for an email campaign. You start the campaign yourself.",
     "event": "enrich.completed", "when": {}, "do": [_a("ask_campaign", "")]},
    {"id": "t_new_company", "name": "Note and tell me about each new company", "about": "When a company is saved, adds a note to its timeline and tells you.",
     "event": "lead.created", "when": {}, "do": [_a("add_note", "Saved to the workspace."), _a("notify", "{{company}} was saved.")]},
    {"id": "t_meeting", "name": "Move to Meeting and plan the prep", "about": "Moves the lead to Meeting, reminds you to prepare the day before, and tells you.",
     "event": "meeting.booked", "when": {}, "do": [_a("set_stage", "meeting"), _a("follow_up", "Prepare for the meeting with {{company}}", days=1), _a("notify", "A meeting was booked with {{company}}.")]},
    {"id": "t_crm", "name": "Send it to my own system", "about": "Posts the lead's details to a web address you give (your CRM or a Zapier hook).",
     "event": "meeting.booked", "when": {}, "do": [_a("webhook", "")]},
    {"id": "t_interested", "name": "Tell me and plan a follow-up", "about": "When someone replies interested, you are told at once and a follow-up is planned.",
     "event": "campaign.reply", "when": {"outcome": "interested"}, "do": [_a("set_stage", "interested"), _a("notify", "{{company}} replied and is interested."), _a("follow_up", "Reply to {{company}}", days=1)]},
    {"id": "t_unsub", "name": "Never contact them again", "about": "Puts anyone who unsubscribes on the do-not-contact list.",
     "event": "campaign.reply", "when": {"outcome": "unsubscribe"}, "do": [_a("add_dnc", "Unsubscribed")]},
    {"id": "t_callback", "name": "Plan the call back", "about": "Plans a callback for tomorrow and tells you.",
     "event": "call.completed", "when": {"outcome": "callback_requested"}, "do": [_a("follow_up", "Call {{company}} back", days=1), _a("notify", "{{company}} asked for a callback.")]},
    {"id": "t_noanswer", "name": "Try again in two days", "about": "Plans another try in two days.",
     "event": "call.completed", "when": {"outcome": "no_answer"}, "do": [_a("follow_up", "Try {{company}} again", days=2)]},
    {"id": "t_dnc", "name": "Stop contacting them", "about": "Adds anyone who asked not to be called to the do-not-contact list.",
     "event": "call.completed", "when": {"outcome": "do_not_call"}, "do": [_a("add_dnc", "Asked not to be called")]},
]
# For an advisor's own workflows (My territory).
OWN_TEMPLATES: List[Dict[str, Any]] = [
    {"id": "t_terr_not_now", "name": "Not now: follow up in two weeks", "about": "When you log \"Spoke: not now\" on a visit or a call, plans a follow-up in 14 days, so it shows in Follow-ups due.",
     "event": TERRITORY_EVENT, "when": {"outcome": "not_now"}, "do": [_a("territory_follow_up", "", days=14)]},
    {"id": "t_terr_no_answer", "name": "Nobody in: try again in a week", "about": "When a visit or a call gets no answer, plans another try in 7 days.",
     "event": TERRITORY_EVENT, "when": {"outcome": "no_answer"}, "do": [_a("territory_follow_up", "", days=7)]},
    {"id": "t_terr_interested", "name": "Interested: remind me in three days", "about": "When someone is interested, waits three days and sends you a reminder to get back to them.",
     "event": TERRITORY_EVENT, "when": {"outcome": "interested"}, "do": [{"type": "wait", "hours": 72}, _a("notify", "Get back to {{business}}: they were interested three days ago.")]},
    {"id": "t_terr_letter", "name": "Letter sent: follow up in ten days", "about": "When you log a letter, plans a follow-up visit or call in 10 days.",
     "event": TERRITORY_EVENT, "when": {"kind": "letter"}, "do": [_a("territory_follow_up", "", days=10)]},
]


# ── The assistants can write one, for the person to turn on ──────────────────
def workflow_tool() -> Dict[str, Any]:
    from app.services.assistant_engine import tool

    ev = "; ".join(f"{k} = {v['label']}" + (f" (outcome one of {', '.join(v['outcomes'])})" if v["outcomes"] else "") for k, v in EVENT_INFO.items())
    act = "; ".join(f"{k} = {v['label']}" for k, v in ACTION_INFO.items())
    return tool("create_workflow", "USE when the person wants something to happen automatically every time something else happens (\"when a call ends with a callback, plan a follow-up\"). "
                "It shows the workflow on screen for them to turn on; nothing runs until they do. Events: " + ev + ". Actions: " + act + ". "
                "For list work (events list.imported, check.completed, enrich.completed) use check_list, enrich_list and ask_campaign: their value is a list name, or empty for the list behind the event; "
                "check_list and enrich_list show their price and wait for the person to approve, and a workflow never starts a campaign by itself (ask_campaign only tells the person). "
                "Each step is {action, value, days?} (set_stage value is a stage: " + ", ".join(STAGES) + "; follow_up value is the text and days the wait; webhook value is a web address), "
                "{type:'wait', hours}, {type:'stop'} or {type:'if', cond:{field,op,value}, then:[...], else:[...]}. Conditions: {field, op, value} with field one of stage, industry, region, has_email, has_phone, in_list and op one of is, is_not, contains, not_contains (has_email and has_phone take value yes or no).",
                {"name": {"type": "string"}, "event": {"type": "string", "enum": list(EVENT_INFO)}, "outcome": {"type": "string", "description": "only for the events that list outcomes"},
                 "conditions": {"type": "array", "items": {"type": "object"}}, "steps": {"type": "array", "items": {"type": "object"}}}, ["name", "event", "steps"])


async def make_workflow_card(t: Any, args: Dict[str, Any]) -> None:
    import time as _time

    t0 = _time.time()
    raw = {"name": args.get("name"), "event": args.get("event"), "when": {"outcome": args.get("outcome") or ""}, "conditions": args.get("conditions") or [],
           "do": args.get("steps") or [], "enabled": True}
    rule = await asyncio.get_running_loop().run_in_executor(None, clean_workflow, raw)
    if rule is None:
        logger.warning("[workflow] the assistant wrote a workflow that was not valid: %s", args)
        t.notes.append("That workflow was not valid: check the event, its outcome, and that every step has what it needs (a stage, a list name, a web address). Fix it and try again, or ask the person.")
        return
    t.proposals[:] = [p for p in t.proposals if p["kind"] != "workflow"]  # asked twice in one answer: the last wording wins
    t.proposals.append({"id": f"p{len(t.proposals)}", "kind": "workflow", "title": rule["name"], "detail": "Turns on only when you press the button.", "params": {"rule": rule}})
    t.steps.append({"label": "Wrote a workflow for you to turn on", "detail": rule["name"], "ms": int((_time.time() - t0) * 1000)})
    t.notes[:] = [n for n in t.notes if not n.startswith("A workflow ")]
    t.notes.append(f"A workflow '{rule['name']}' is on screen. It runs only once the person presses Turn on. Say in one sentence what it does.")
