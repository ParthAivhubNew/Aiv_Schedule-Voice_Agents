"""Plans the assistants make with a person, and the background runner that carries them out.

A plan is a list of steps, each one tool in one plugin (Leads, Voice or Social). The person agrees the plan in the chat and presses Run;
only then does anything happen. Steps that read run on their own; saving companies to a list (free) runs on its own; a step that costs
credits, sends or places something is a "gate": the run waits there until the person has done it on its screen and says so.

A run is saved, so it carries on when the panel is closed or the page changes. It can be paused, resumed and cancelled. If the server
restarts mid-run the run is marked interrupted and can be resumed; nothing is silently lost.
"""
from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime
from typing import Any, Dict, List, Optional

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.core import permissions as P
from app.core.tenancy import org_scope
from app.models.models import AgentRun

logger = logging.getLogger("agent_runs")

MAX_STEPS = 12
STEP_TIMEOUT_S = 90
SECTION = {"leads": "leadgen", "voice": "calling", "social": "scheduler"}
PLUGIN_NAME = {"leads": "Leads", "voice": "Voice", "social": "Social"}

# plugin -> tool -> (kind, what it does in a few words). read: only reads. do: changes data but is free. gate: costs credits, sends or places
# something, so the person does it on its screen. go is where the person is taken for a gate. paid: costs credits but the person approves the
# quoted price in the chat and the run does it, inside the organisation's daily automation limit (services/automation_cap.py).
CATALOG: Dict[str, Dict[str, Dict[str, Any]]] = {
    "leads": {
        "search_companies": {"kind": "read", "does": "search the UK company register with filters (free)"},
        "my_data": {"kind": "read", "does": "read the person's own pipeline, campaigns, replies, mailboxes or follow-ups (topic)"},
        "show_credits": {"kind": "read", "does": "read the credits left"},
        "add_to_list": {"kind": "do", "does": "save the companies of the latest search step into a list (list_name, how_many up to 200); free"},
        "company_details": {"kind": "read", "does": "read everything about one saved company (name)"},
        "check_list": {"kind": "gate", "does": "check a saved list's websites, phones and emails (costs credits; list_name)", "go": "#/leadgen/lists"},
        "start_campaign": {"kind": "gate", "does": "set up an email campaign to a list (list_name)", "go": "#/leadgen/outreach"},
        "search_web": {"kind": "gate", "does": "search public web pages for more businesses (costs credits; query)", "go": "#/leadgen/find_leads"},
        "journey_draft": {"kind": "do", "does": "write a DRAFT email campaign of emails, calls and tasks from the business profile (goal, audience, emails, channels); free, nothing is sent"},
        "journey_report": {"kind": "read", "does": "read how one email campaign is doing (journey)"},
        "journey_people": {"kind": "gate", "does": "add a saved list to an email campaign (journey, list_name); the person confirms", "go": "#/leadgen/outreach"},
        "journey_run": {"kind": "gate", "does": "start an email campaign (journey); the person presses Start", "go": "#/leadgen/outreach"},
        "run_check": {"kind": "paid", "does": "check a saved list against the company register, its emails and its phone numbers (costs credits; list_name). Shows its price for the person to approve, then runs on its own inside the daily limit"},
        "run_enrich": {"kind": "paid", "does": "enrich a saved list: search the web for contacts and social pages (costs credits; list_name). Shows its price for the person to approve, then runs on its own inside the daily limit"},
    },
    "voice": {
        "call_results": {"kind": "read", "does": "read how calls went (days, outcome)"},
        "find_call": {"kind": "read", "does": "find one call and read its summary (query)"},
        "voice_setup": {"kind": "read", "does": "read the phone numbers and the AI caller's state"},
        "call_lists": {"kind": "read", "does": "read the call lists"},
        "call_schedules": {"kind": "read", "does": "read the scheduled calls"},
        "knowledge_search": {"kind": "read", "does": "search the person's uploaded documents (question)"},
        "build_call_list": {"kind": "do", "does": "make a call list from a Leads list: only people with a phone number (leads_list, call_list_name); free"},
        "show_credits": {"kind": "read", "does": "read the calling credits left"},
        "schedule_calls": {"kind": "gate", "does": "schedule or start calls to a call list (the person does it on the Meetings and callbacks screen)", "go": "#/voice/schedule"},
    },
    "social": {
        "post_overview": {"kind": "read", "does": "read posts by status and what goes out next"},
        "post_results": {"kind": "read", "does": "read how published posts did (days)"},
        "my_accounts": {"kind": "read", "does": "read the connected social accounts"},
        "post_details": {"kind": "read", "does": "read one post (query)"},
        "show_credits": {"kind": "read", "does": "read the Social credits left"},
        "plan_posts": {"kind": "gate", "does": "plan and write posts in the post planner (request: topic, channels and dates)", "go": "#/scheduler/plan"},
    },
}

AGENT_PROMPT = (
    " When the person wants something to happen automatically every time something else happens (a call ends, someone replies or opens an email, a meeting is booked, a company is saved), "
    "call create_workflow with it: you do not need a campaign or an email campaign for that, and the person turns it on from the card. "
    "When the person wants a job with several steps, or one that needs more than one plugin, first talk it through: ask what is missing, suggest options and say the plan "
    "in plain words. When they agree (or tell you to go ahead), call propose_plan with the full ordered steps: nothing runs until they press Run on the plan. "
    "A step runs one tool of any plugin. Steps that send or place something wait for the person to do them on their screen. "
    "To check or enrich a saved list use run_check or run_enrich, not check_list: each shows its price in a popup first: if the person approves it runs by itself, inside the daily limit for automated steps; if they do not, the whole plan stops there."
    "For a list that is not saved yet, put add_to_list before it. Starting an email campaign always stays the person's own step. "
    "After propose_plan say in one sentence that the plan is on screen and they can ask for changes or press Run. If they ask for a change call propose_plan again with the "
    "revised steps and replace_run_id. If a single answer needs another plugin's data, call use_plugin so they can approve first: the button asks that plugin's assistant and brings its answer back into this chat."
)


def _catalog_text() -> str:
    return " ".join(f"{PLUGIN_NAME[p]}: " + "; ".join(f"{t} = {v['does']}" for t, v in tools.items()) + "." for p, tools in CATALOG.items())


def plan_tools() -> List[Dict[str, Any]]:
    from app.services.assistant_engine import tool

    step = {"type": "object", "properties": {
        "plugin": {"type": "string", "enum": list(CATALOG)}, "tool": {"type": "string"},
        "args": {"type": "object", "description": "the tool's own arguments"}, "label": {"type": "string", "description": "what this step does, in a few plain words"}},
        "required": ["plugin", "tool", "label"]}
    return [
        tool("propose_plan", "USE only after talking the job through with the person and they agree: shows the plan on screen for them to run. Tools by plugin: " + _catalog_text(),
             {"title": {"type": "string"}, "steps": {"type": "array", "items": step}, "replace_run_id": {"type": "string", "description": "when the person asks to change the plan that is on screen, pass \"latest\" so it is replaced instead of added"}},
             ["title", "steps"]),
        tool("use_plugin", "USE when answering needs another plugin's data (for example a Voice question that needs Leads): shows a button asking the person to switch, and the other plugin's assistant answers.",
             {"plugin": {"type": "string", "enum": list(CATALOG)}, "task": {"type": "string", "description": "what to ask that plugin, in plain words"}}, ["plugin", "task"]),
    ]


def run_json(r: AgentRun) -> Dict[str, Any]:
    return {"id": r.id, "title": r.title, "origin": r.origin, "status": r.status, "cursor": r.cursor or 0, "summary": r.summary or "",
            "steps": list(r.steps or []),
            "created_at": r.created_at.isoformat() if r.created_at else None, "updated_at": r.updated_at.isoformat() if r.updated_at else None}


def _need(kind: str) -> str:
    return P.FULL if kind in ("do", "paid") else P.VIEW


def check_steps(raw: Any, perms: Dict[str, str]) -> tuple[List[Dict[str, Any]], str]:
    """The cleaned steps, or why the plan cannot be used (said to the model, in plain words)."""
    if not isinstance(raw, list) or not raw:
        return [], "A plan needs at least one step."
    if len(raw) > MAX_STEPS:
        return [], f"A plan can have at most {MAX_STEPS} steps. Make it shorter or split it."
    out: List[Dict[str, Any]] = []
    for i, s in enumerate(raw):
        s = s if isinstance(s, dict) else {}
        plugin, name = str(s.get("plugin") or ""), str(s.get("tool") or "")
        spec = CATALOG.get(plugin, {}).get(name)
        if not spec:
            return [], f"Step {i + 1}: there is no tool '{name}' in {PLUGIN_NAME.get(plugin, plugin or 'that plugin')}. Use only the listed tools."
        if not P.allows(perms, SECTION[plugin], _need(spec["kind"])):
            return [], f"Step {i + 1}: this person cannot use {PLUGIN_NAME[plugin]} that way, so leave it out and tell them."
        args = s.get("args") if isinstance(s.get("args"), dict) else {}
        out.append({"i": i, "plugin": plugin, "tool": name, "args": args, "label": str(s.get("label") or name.replace("_", " "))[:120], "kind": spec["kind"],
                    "state": "pending", "result": "", "ms": 0, **({"go": spec["go"]} if spec.get("go") else {})})
    return out, ""


async def make_plan(db: AsyncSession, t: Any, args: Dict[str, Any], origin: str) -> None:
    """The propose_plan tool: saves the plan (a new one, or a changed one) and puts it on screen as a card. Runs nothing."""
    t0 = time.time()
    actor = getattr(t, "actor", None) or {}
    if not actor.get("operator_id"):
        t.notes.append("Plans are not available here.")
        return
    steps, why = check_steps(args.get("steps"), actor.get("perms") or {})
    if why:
        t.notes.append(f"The plan was not made. {why}")
        return
    title = str(args.get("title") or "Plan")[:120]
    run: Optional[AgentRun] = None
    rid = str(args.get("replace_run_id") or "")
    # The model sometimes writes the same plan twice in one answer, worded a little differently: that is one plan, the last wording.
    earlier = next((p for p in t.proposals if p["kind"] == "plan_run"), None)
    if earlier:
        rid = earlier["params"]["run"]["id"]
    if rid:
        old = await db.get(AgentRun, rid)
        if old is None:  # the model does not know the id ("latest", "previous"...): it means the plan that is on screen now
            old = (await db.execute(select(AgentRun).where(AgentRun.operator_id == actor["operator_id"], AgentRun.status == "planned")
                                    .order_by(AgentRun.created_at.desc()).limit(1))).scalars().first()
        if old and old.operator_id == actor["operator_id"] and old.status == "planned":
            run = old
            run.title, run.steps = title, steps
    if run is None:
        run = AgentRun(operator_id=actor["operator_id"], origin=origin, title=title, steps=steps, status="planned", actor={"operator_id": actor["operator_id"], "perms": actor.get("perms") or {}})
        db.add(run)
    await db.commit()
    await db.refresh(run)
    card = {"id": earlier["id"] if earlier else f"p{len(t.proposals)}", "kind": "plan_run", "title": title, "detail": f"{len(steps)} steps. Nothing runs until you press Run.", "params": {"run": run_json(run)}}
    step = {"label": "Wrote a plan for you to run", "detail": f"{title}: {len(steps)} steps", "ms": int((time.time() - t0) * 1000)}
    if earlier:
        t.proposals[t.proposals.index(earlier)] = card
        t.steps[:] = [s for s in t.steps if s["label"] != step["label"]]
    else:
        t.proposals.append(card)
    t.steps.append(step)
    t.notes[:] = [n for n in t.notes if not n.startswith("The plan '")]  # one note, whatever the number of times it was written
    t.notes.append(f"The plan '{title}' with {len(steps)} steps is on screen. Nothing runs until the person presses Run; they can still ask for changes.")


async def make_switch(t: Any, args: Dict[str, Any], origin: str) -> None:
    t0 = time.time()
    plugin, task = str(args.get("plugin") or ""), str(args.get("task") or "").strip()[:500]
    actor = getattr(t, "actor", None) or {}
    if plugin not in CATALOG or plugin == origin or not task:
        t.notes.append("There is nothing to switch to. Answer from what you have, or ask the person what they mean.")
        return
    if not P.allows(actor.get("perms") or {}, SECTION[plugin], P.VIEW):
        t.notes.append(f"This person cannot use {PLUGIN_NAME[plugin]}, so tell them that plainly.")
        return
    if any(p["kind"] == "switch" and p["params"]["plugin"] == plugin for p in t.proposals):
        return  # one button per plugin is enough, however many times it was asked for
    t.proposals.append({"id": f"p{len(t.proposals)}", "kind": "switch", "title": f"This needs {PLUGIN_NAME[plugin]}",
                        "detail": f"Switch and ask the {PLUGIN_NAME[plugin]} assistant: {task}", "params": {"plugin": plugin, "task": task}})
    t.steps.append({"label": f"Needs {PLUGIN_NAME[plugin]}", "detail": task[:80], "ms": int((time.time() - t0) * 1000)})
    t.notes.append(f"A button is on screen. Pressing it asks the {PLUGIN_NAME[plugin]} assistant the question and its answer comes back into this chat; it does not open {PLUGIN_NAME[plugin]}. Say that in one sentence.")


# ── Running a step ──────────────────────────────────────────────────────────
class _Sink:
    """Collects what a plugin tool reports, so the run can keep a short result per step."""

    def __init__(self, db: AsyncSession):
        self.db = db
        self.steps: List[Dict[str, Any]] = []
        self.proposals: List[Dict[str, Any]] = []
        self.notes: List[str] = []
        self.actor: Dict[str, Any] = {}
        self.filters: Dict[str, Any] = {}
        self.found: Optional[Dict[str, Any]] = None

    def step(self, label: str, detail: str, t0: float) -> None:
        self.steps.append({"label": label, "detail": detail, "ms": int((time.time() - t0) * 1000)})

    def propose(self, kind: str, title: str, detail: str, params: Dict[str, Any]) -> None:
        self.proposals.append({"id": f"p{len(self.proposals)}", "kind": kind, "title": title, "detail": detail, "params": params})


def _digest(sink: _Sink) -> str:
    text = "; ".join(f"{s['label']}: {s['detail']}" if s.get("detail") else s["label"] for s in sink.steps) or ""
    notes = " ".join(n for n in sink.notes if not n.startswith("A proposal"))
    return (text + (" | " + notes if notes else ""))[:900]


async def _save_to_list(db: AsyncSession, ctx: Dict[str, Any], args: Dict[str, Any]) -> str:
    from app.api import lead_accounts as LAcc
    from app.services import business_records, lead_filters

    filters = ctx.get("filters") or {}
    if not filters:
        return "There was no search before this step, so nothing was saved."
    how_many = min(max(int(args.get("how_many") or 25), 1), 200)
    name = str(args.get("list_name") or "Assistant list").strip()[:80] or "Assistant list"
    found = await business_records.search_filtered(db, filters, limit=how_many, exclude_ids=[], stats=False)
    rows = [lead_filters.card(r) for r in found["rows"]]
    accounts = [LAcc.AccountIn(name=c.get("name") or "", website=c.get("website") or "", phone=c.get("phone") or "", email=c.get("email") or "", industry=c.get("industry") or "",
                               region=c.get("region") or "", source="scout", business_record_id=c.get("id") or "",
                               notes=" · ".join(str(x) for x in (c.get("registration_number") and f"Reg no. {c['registration_number']}", c.get("status"), c.get("postcode")) if x)) for c in rows]
    if not accounts:
        return "The search found no companies, so nothing was saved."
    res = await LAcc.save_accounts(db, LAcc.AccountsIn(accounts=accounts, list_name=name), "")
    return f"Saved {res['added']} new companies to “{name}” ({res['matched']} were already saved and were added to the list too)."


async def run_step(db: AsyncSession, run: AgentRun, step: Dict[str, Any], actor: Dict[str, Any]) -> str:
    plugin, name, args = step["plugin"], step["tool"], dict(step.get("args") or {})
    if step["kind"] == "paid":
        return await _run_paid(db, step, actor)
    ctx = dict(run.ctx or {})
    sink = _Sink(db)
    sink.actor = actor
    if plugin == "leads":
        from app.api import lead_assistant as LA

        if name == "add_to_list":
            return await _save_to_list(db, ctx, args)
        t = LA._Turn(LA.AskIn(message="run"), [])
        t.filters = ctx.get("filters") or {}
        await LA._run_tool(db, t, name, args)
        if t.found:
            ctx["filters"] = t.found["filters"]
            run.ctx = ctx
        sink.steps, sink.notes = t.steps, t.notes
        return _digest(sink)
    from app.api import plugin_assistant as PA
    from app.services.assistant_engine import Turn

    if plugin == "voice" and name == "build_call_list":
        built = await PA.call_list_rows(db, str(args.get("leads_list") or ""))
        if not built["found"]:
            return f"There is no Leads list called “{args.get('leads_list', '')}”, so no call list was made."
        if not built["rows"]:
            return f"None of the {built['left_out']} companies in “{built['name']}” has a phone number, so no call list was made."
        made = await PA.create_call_list(db, str(args.get("call_list_name") or built["name"]), built["rows"], actor.get("operator_id", ""))
        return f"Made the call list “{made.name}” with {len(built['rows'])} people" + (f" ({built['left_out']} left out: no phone number)." if built["left_out"] else ".")
    spec = PA.SPECS["voice" if plugin == "voice" else "social"]
    t = Turn(db, "run")
    await spec.handlers[name](t, args)
    sink.steps, sink.notes = t.steps, t.notes
    return _digest(sink)


# ── Steps that cost credits and are approved in the chat ────────────────────
PAID_TIMEOUT_S = 3600
POLL_S = 3
MAX_COMPANIES = 5000
# what each paid tool asks of the check job: (email, web, phone, social)
PAID_OPTIONS = {"run_check": dict(include_email=True, include_web=False, include_phone=True, include_social=False),
                "run_enrich": dict(include_email=True, include_web=True, include_phone=False, include_social=True)}


class StepStopped(Exception):
    """A step that cannot go on, with the reason in plain words for the person."""


async def _list_accounts(db: AsyncSession, actor: Dict[str, Any], name: str) -> tuple[str, List[Any]]:
    """(the list's name, its companies) for one of the person's own lists; an admin may use any list. Raises StepStopped when there is none."""
    from sqlalchemy import select as _select

    from app.api import lead_lists as LL
    from app.models.models import LeadAccount

    wanted = " ".join(str(name or "").split()).lower()
    lists = await LL._load(db)
    hit = next((l for l in lists if l["name"].lower() == wanted and (actor.get("is_admin") or (l.get("owner_id") and l.get("owner_id") == actor.get("operator_id")))), None)
    if not hit:
        raise StepStopped(f"There is no list called “{name}” that you can use, so nothing was checked.")
    ids = await LL._existing(db, hit["ids"])
    if not ids:
        raise StepStopped(f"“{hit['name']}” has no companies in it, so nothing was checked.")
    if len(ids) > MAX_COMPANIES:
        raise StepStopped(f"“{hit['name']}” has {len(ids)} companies. A check takes at most {MAX_COMPANIES}: split the list first.")
    rows: List[Any] = []
    for n in range(0, len(ids), 500):
        rows += list((await db.execute(_select(LeadAccount).where(LeadAccount.id.in_(ids[n:n + 500])))).scalars().all())
    return hit["name"], rows


async def quote_step(db: AsyncSession, step: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    return await quote_paid(db, step["tool"], (step.get("args") or {}).get("list_name", ""), actor)


async def quote_paid(db: AsyncSession, tool: str, list_name: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """What a paid step (run_check or run_enrich on a list) would cost at most, and whether it may run now. Charges and counts nothing.
    `problem` is empty when it may run. Used by plans and by Workflows."""
    from app.services import automation_cap, company_check_job as job

    try:
        name, accounts = await _list_accounts(db, actor, list_name)
    except StepStopped as why:
        return {"list": str(list_name), "companies": 0, "credits": 0, "balance": 0, "cap": 0, "cap_left": 0, "problem": str(why)}
    opts = PAID_OPTIONS[tool]
    est = await job.estimate(db, accounts, opts["include_email"], opts["include_web"], opts["include_phone"], opts["include_social"], False, None, None)
    credits = int(est["max_credits"].get("total") or 0)
    cap = await automation_cap.status(db)
    problem = ""
    if credits > int(est["balance"]):
        problem = f"This needs up to {credits} credits and you have {est['balance']}. Top up, or choose a shorter list."
    elif credits > cap["left"]:
        problem = (f"This needs up to {credits} credits, but only {cap['left']} of today's {cap['cap']} credit limit for automated steps is left. "
                   "An admin can raise the limit, or you can run it from its screen.")
    return {"list": name, "companies": len(accounts), "credits": credits, "balance": int(est["balance"]), "cap": cap["cap"], "cap_left": cap["left"], "problem": problem}


async def start_paid(db: AsyncSession, tool: str, list_name: str, actor: Dict[str, Any], chain: int = 0) -> Dict[str, Any]:
    """Price the step again, count it against today's limit and start the check job. Returns {job_id, quote, list, companies, doc}.
    Raises StepStopped (with nothing spent or counted) when it cannot start. The job runs in the background."""
    from app.services import automation_cap, company_check_job as job

    name, accounts = await _list_accounts(db, actor, list_name)
    q = await quote_paid(db, tool, list_name, actor)
    if q["problem"]:
        raise StepStopped(q["problem"])
    counted = await automation_cap.take(db, q["credits"])
    if counted is None:
        raise StepStopped("Today's limit for automated steps was used up by something else while this waited. Nothing was spent.")
    opts = PAID_OPTIONS[tool]
    source = {"list": name, "kind": "enrich" if tool == "run_enrich" else "check", "chain": int(chain)}
    try:
        started = await job.start(db, accounts, opts["include_email"], opts["include_web"], opts["include_phone"], opts["include_social"], source=source)
    except Exception:
        await automation_cap.give_back(db, q["credits"])
        raise
    if started.get("error"):
        await automation_cap.give_back(db, q["credits"])
        raise StepStopped(f"{started['error']} Nothing was spent.")
    return {"job_id": started["job"]["job_id"], "quote": q, "list": name, "companies": len(accounts), "doc": started["job"]}


async def settle_paid(db: AsyncSession, tool: str, started: Dict[str, Any], doc: Dict[str, Any]) -> str:
    """When the check job has ended: hand back what it did not use (only what it really cost counts toward the day) and say how it went.
    Raises StepStopped when it did not finish."""
    from app.services import automation_cap

    q = started["quote"]
    spent = int(((doc.get("charged") or {}).get("total")) or 0) if doc.get("charged") else q["credits"]
    if spent < q["credits"]:
        await automation_cap.give_back(db, q["credits"] - spent)
    if doc.get("status") == "running":
        raise StepStopped("The check is still going after an hour. It carries on by itself: see Check companies for how it ends.")
    if doc.get("status") in ("error", "stalled"):
        raise StepStopped("The check stopped before it finished. Credits for what was not done are returned.")
    verb = "Enriched" if tool == "run_enrich" else "Checked"
    counts = ", ".join(f"{n} {k}" for k, n in (doc.get("counts") or {}).items() if n)
    return f"{verb} {doc.get('done', started['companies'])} of {started['companies']} companies in “{started['list']}”" + (f" ({counts})" if counts else "") + f". Used {spent} credits of today's {q['cap']}."


async def _run_paid(db: AsyncSession, step: Dict[str, Any], actor: Dict[str, Any]) -> str:
    """The approved paid step in a plan: starts the check and waits for it to end."""
    from app.services import company_check_job as job

    started = await start_paid(db, step["tool"], (step.get("args") or {}).get("list_name", ""), actor)
    waited = 0
    doc: Dict[str, Any] = started["doc"]
    while doc.get("status") == "running" and waited < PAID_TIMEOUT_S:
        await asyncio.sleep(POLL_S)
        waited += POLL_S
        doc = await job.get_job(started["job_id"])
    return await settle_paid(db, step["tool"], started, doc)


async def approve_step(db: AsyncSession, run: AgentRun, action: str, actor: Dict[str, Any]) -> str:
    """The person's answer to a step waiting for approval: "approve" or "decline". Returns "" or the reason it could not be approved."""
    steps = [dict(s) for s in run.steps or []]
    if run.cursor >= len(steps) or steps[run.cursor]["state"] != "approval":
        return "That step is not waiting for your approval."
    if action == "approve":
        q = await quote_step(db, steps[run.cursor], actor)  # the price may have moved since it was shown
        if q["problem"]:
            steps[run.cursor]["quote"] = q
            run.steps = steps
            await db.commit()
            return q["problem"]
        steps[run.cursor]["state"] = "approved"
        steps[run.cursor]["quote"] = q
        run.steps = steps
    else:  # not approved: the plan stops right here, and the run says so
        at = steps[run.cursor]
        credits = int((at.get("quote") or {}).get("credits") or 0)
        steps[run.cursor].update(state="skipped", result="You stopped here: the price was not approved, so nothing was spent.")
        for later in steps[run.cursor + 1:]:
            later.update(state="skipped", result=f"Not run: you stopped the plan at “{at['label']}”.")
        run.steps, run.cursor = steps, len(steps)
        _finish(run, "cancelled")
        run.summary = (f"You stopped the plan at “{at['label']}”" + (f" (up to {credits} credits)" if credits else "") + ": it was not approved, so nothing was spent on it or on the steps after it.")[:1500]
        await db.commit()
        return ""
    await start(db, run)
    return ""


# ── The runner ──────────────────────────────────────────────────────────────
_tasks: Dict[str, asyncio.Task] = {}
_gen: Dict[str, int] = {}  # the newest driver's number per run: a driver that is no longer the newest stops after its current step


def _with(steps: List[Dict[str, Any]], idx: int, **changes: Any) -> List[Dict[str, Any]]:
    out = [dict(s) for s in steps or []]
    out[idx].update(changes)
    return out


def _finish(run: AgentRun, status: str) -> None:
    run.status = status
    run.finished_at = datetime.utcnow()
    done = [s for s in run.steps or [] if s["state"] == "done"]
    run.summary = (f"{len(done)} of {len(run.steps or [])} steps done. " + " ".join(f"{s['label']}: {s['result'][:160]}" for s in done if s.get("result")))[:1500]


async def _drive(run_id: str, org_id: str, gen: int = 0, before: Optional[asyncio.Task] = None) -> None:
    from app.database import AsyncSessionLocal

    if before is not None and not before.done():
        await asyncio.wait({before})  # the older driver finishes its step and stops; two never work on one run at once
    with org_scope(org_id):
        async with AsyncSessionLocal() as db:
            try:
                while True:
                    run = await db.get(AgentRun, run_id)
                    if run is None:
                        return
                    await db.refresh(run)
                    if run.status != "running" or _gen.get(run_id, gen) != gen:
                        return
                    steps = [dict(s) for s in run.steps or []]
                    if (run.cursor or 0) >= len(steps):
                        _finish(run, "done")
                        await db.commit()
                        return
                    idx = run.cursor
                    step = steps[idx]
                    if step["kind"] == "gate":
                        step["state"] = "waiting"
                        run.steps, run.status = steps, "waiting"
                        await db.commit()
                        return
                    if step["kind"] == "paid" and step["state"] != "approved":  # nothing is spent until the person approves the quoted price
                        step["quote"] = await quote_step(db, step, run.actor or {})
                        step["state"] = "approval"
                        run.steps, run.status = steps, "waiting"
                        await db.commit()
                        return
                    step["state"] = "running"
                    run.steps = steps
                    await db.commit()
                    t0 = time.time()
                    outcome, failed = "", False
                    try:
                        outcome = await asyncio.wait_for(run_step(db, run, step, run.actor or {}), PAID_TIMEOUT_S + 300 if step["kind"] == "paid" else STEP_TIMEOUT_S)
                    except asyncio.CancelledError:
                        await db.rollback()
                        run = await db.get(AgentRun, run_id)
                        run.steps = _with(run.steps, idx, state="skipped", result="Stopped before it finished.")
                        await db.commit()
                        raise
                    except Exception as err:  # one step failing stops the run where it is, so nothing after it happens on a wrong footing
                        logger.warning("agent run %s step %s failed: %s", run_id, step["tool"], err)
                        await db.rollback()
                        run = await db.get(AgentRun, run_id)
                        outcome, failed = (str(err) if isinstance(err, StepStopped) else f"This step did not finish ({type(err).__name__})."), True
                    # new lists each time: a list that was already saved and is then changed in place looks unchanged to the database layer
                    run.steps = _with(run.steps, idx, state="failed" if failed else "done", result=outcome, ms=int((time.time() - t0) * 1000))
                    await db.refresh(run, attribute_names=["status"])
                    if failed:
                        run.status = "failed"
                        run.finished_at = datetime.utcnow()
                    else:
                        run.cursor = idx + 1
                    await db.commit()
                    if failed:
                        return
            except asyncio.CancelledError:
                raise
            except Exception as err:
                logger.error("agent run %s crashed: %s", run_id, err)
            finally:
                if _gen.get(run_id, gen) == gen:  # an older driver leaving must not unregister the newer one
                    _tasks.pop(run_id, None)
                    _gen.pop(run_id, None)


def spawn(run: AgentRun) -> None:
    """Start driving a run. Pause then a quick resume used to find the old driver still alive, skip the start, and then the old driver
    exited: the run stayed "running" with nobody driving it. Now a new driver always starts, waits for the old one to stop, and takes over."""
    old = _tasks.get(run.id)
    gen = _gen.get(run.id, 0) + 1
    _gen[run.id] = gen
    _tasks[run.id] = asyncio.get_running_loop().create_task(_drive(run.id, run.org_id or "", gen, old))


async def start(db: AsyncSession, run: AgentRun) -> None:
    run.status = "running"
    run.finished_at = None
    await db.commit()
    spawn(run)


async def pause(db: AsyncSession, run: AgentRun) -> None:
    if run.status in ("running", "waiting"):
        run.status = "paused"  # the loop sees this before its next step; the step in progress finishes first
        await db.commit()


async def cancel(db: AsyncSession, run: AgentRun) -> None:
    if run.status in ("done", "cancelled"):
        return
    run.status = "cancelled"
    run.finished_at = datetime.utcnow()
    # A step that was waiting for the person's approval will never be answered now: it must not keep offering Approve.
    run.steps = [({**s, "state": "skipped", "result": "Cancelled before it was approved, so nothing was spent."} if s.get("state") == "approval" else s) for s in run.steps or []]
    await db.commit()
    task = _tasks.get(run.id)
    if task and not task.done():
        task.cancel()


async def resolve_gate(db: AsyncSession, run: AgentRun, action: str) -> None:
    steps = [dict(s) for s in run.steps or []]
    if run.cursor >= len(steps) or steps[run.cursor]["state"] != "waiting":
        return
    steps[run.cursor]["state"] = "done" if action == "done" else "skipped"
    steps[run.cursor]["result"] = "You did this one." if action == "done" else "You skipped this one."
    run.steps, run.cursor = steps, run.cursor + 1
    await start(db, run)


async def resume(db: AsyncSession, run: AgentRun) -> None:
    steps = [dict(s) for s in run.steps or []]
    if run.cursor < len(steps) and steps[run.cursor]["state"] in ("failed", "running", "skipped") and steps[run.cursor]["kind"] != "gate":
        steps[run.cursor]["state"], steps[run.cursor]["result"] = "pending", ""
        run.steps = steps
    await start(db, run)


async def mark_interrupted() -> int:
    """At startup: a run that was mid-step when the server stopped is not running any more. It can be resumed."""
    from sqlalchemy import update

    from app.core.tenancy import system_scope
    from app.database import AsyncSessionLocal

    with system_scope():
        async with AsyncSessionLocal() as db:
            res = await db.execute(update(AgentRun).where(AgentRun.status == "running").values(status="interrupted"))
            await db.commit()
            return res.rowcount or 0
