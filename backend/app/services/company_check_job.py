"""Runs a company check over a whole list in the background, with progress, cancel and fair charging.

The job's state is one small settings document per run (so any server process can answer a progress
question, and a restart never leaves a hold behind for long). Credits for the paid steps are held up
front at the most they could cost, then released and replaced by one charge for what was really used,
rounded up once per step.
"""
from __future__ import annotations

import asyncio
import logging
import time
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import select

from app.core.tenancy import current_org, org_scope
from app.services import check_fixes, check_picks, page_identity
from app.services import company_check as cc
from app.services import credits as credit

logger = logging.getLogger("company_check_job")

_TASKS: Dict[str, "asyncio.Task"] = {}
FLUSH_EVERY = 10
CHECK_TIMEOUT_S = 120  # one company never holds the whole run up longer than this
POLL_SECONDS = 2.0
SOCIAL_PER_COMPANY = 4  # LinkedIn, Facebook, X, Instagram
_STEPS = (("registry", "check_registry", "Registry check"), ("deep", "google_deep_search", "Deep web search"),
          ("email", "check_email", "Contact email check"), ("web", "lead_lookup", "Web research"), ("summary", "lead_summary", "Company summary"),
          ("phone", "lead_phone_check", "Phone check"), ("social", "lead_social", "Social pages"), ("tps", "lead_tps_check", "TPS/CTPS check"))
PER_FIVE = ("phone", "tps")  # steps priced per 5 numbers
TPS_SOURCE = "provero_tps"  # the TPS and CTPS screening source in the data sources list
CH_REGISTER = "ds_companies_house"  # Companies House as the data sources list names it under our records


def tally_trail(total: Dict[str, Any], trail: Dict[str, Any]) -> Dict[str, Any]:
    """Adds one company's trail (what each source did for it) to the run's totals: per step, how many companies it was asked about,
    how many it found something for (and by whom), and why it was skipped for the rest. For our records, which registers held them."""
    for step, t in (trail or {}).items():
        row = total.setdefault(step, {"asked": 0, "found": 0, "skipped": {}, "by": {}, "sources": {}})
        if t.get("state") == "asked":
            row["asked"] += 1
            if t.get("forced"):
                row["forced"] = row.get("forced", 0) + 1  # asked again because the person chose to (plan 17, A2)
            if t.get("via"):
                via = row.setdefault("via", {})
                via[t["via"]] = via.get(t["via"], 0) + 1
            if t.get("found"):
                row["found"] += 1
                if t.get("by"):
                    row["by"][t["by"]] = row["by"].get(t["by"], 0) + 1
                for src in t.get("sources") or []:
                    row["sources"][src] = row["sources"].get(src, 0) + 1
        elif t.get("state") == "skipped":
            why = t.get("why") or "other"
            row["skipped"][why] = row["skipped"].get(why, 0) + 1
            if t.get("on"):  # the oldest date our copy of the register was updated, among the companies it was skipped for
                row["on"] = min(row.get("on") or t["on"], t["on"])
    return total


RESULTS_KEPT = 300  # the companies a run window lists one by one; a bigger run shows its totals and the first 300


def _key(org_id: str, job_id: str) -> str:
    return f"checkjob:{org_id}:{job_id}"


def _latest_key(org_id: str) -> str:
    return f"checkjob_latest:{org_id}"


def _ids_key(org_id: str, job_id: str) -> str:
    return f"checkids:{org_id}:{job_id}"


async def _read(key: str) -> Dict[str, Any]:
    from app.database import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        return await credit._get_doc(db, key)


async def _write(key: str, doc: Dict[str, Any]) -> None:
    from app.database import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        await credit._put_doc(db, key, doc)
        await db.commit()


def _expire_if_stalled(doc: Dict[str, Any]) -> Dict[str, Any]:
    """A run whose server stopped (a restart) never finishes on its own; call it stalled."""
    if doc.get("status") == "running":
        try:
            if datetime.utcnow() - datetime.fromisoformat(doc["updated_at"]) > cc.STALL_AFTER:
                doc["status"] = "stalled"
        except Exception:
            pass
    return doc


async def get_job(job_id: str) -> Dict[str, Any]:
    return _expire_if_stalled(await _read(_key(current_org(), job_id)))


async def latest_job() -> Dict[str, Any]:
    pointer = await _read(_latest_key(current_org()))
    return await get_job(pointer["job_id"]) if pointer.get("job_id") else {}


async def locked_ids() -> set:
    """Ids of the companies in the check that is running now: they can be edited, but not deleted or taken out of a list
    until it ends, so the numbers it reports stay true."""
    org = current_org()
    pointer = await _read(_latest_key(org))
    if not pointer.get("job_id"):
        return set()
    doc = await get_job(pointer["job_id"])
    if doc.get("status") != "running":
        return set()
    return set((await _read(_ids_key(org, pointer["job_id"]))).get("ids") or [])


async def request_cancel(job_id: str) -> Dict[str, Any]:
    org = current_org()
    doc = await _read(_key(org, job_id))
    if doc.get("status") == "running":
        doc["cancel"] = True
        await _write(_key(org, job_id), doc)
    return _expire_if_stalled(doc)


async def set_paused(job_id: str, paused: bool) -> Dict[str, Any]:
    """Pause or resume a running check. Held credits stay held; companies already checked keep their results."""
    org = current_org()
    doc = await _read(_key(org, job_id))
    if doc.get("status") == "running":
        doc["pause"] = bool(paused)
        await _write(_key(org, job_id), doc)
    return _expire_if_stalled(doc)


async def readiness() -> Dict[str, Any]:
    """Which checks can run right now (a register, the deep web search and the email finders each
    need a key saved by staff). The cost shown to the user only counts steps that can really run."""
    from app.services.enrichment_service import google_places_key
    from app.services.enrichment_waterfall import finder_keys

    sources = await cc.live_sources()
    from app.services.telnyx_client import platform_key

    finders = list(await finder_keys())  # the finders with a key, in the order they are tried
    try:
        from app.services import call_permission as CP

        tps = bool((await CP.provider()).configured())
    except Exception:
        tps = False
    return {"sources": sources, "registry": bool(sources), "deep": bool(await google_places_key()), "email": bool(finders), "finders": finders,
            "phone": bool(platform_key()), "tps": tps}


_FINDER_IDS = {"key_apollo": "apollo"}  # a source id from the sources list -> the finder's own id


def apply_selection(ready: Dict[str, Any], selected: Optional[List[str]]) -> Dict[str, Any]:
    """The run's readiness with only the ticked sources left on. None means nothing was ticked or unticked: every source that is on is used.
    Ids are the ones GET /leads/checks/sources lists."""
    if selected is None:
        ready["only_finders"] = None
        ready["tps"] = False  # TPS screening is paid for on its own, so it runs only when ticked
        return ready
    chosen = set(selected)
    # Companies House can be ticked by its connector id or by its register id (ds_companies_house, the one the box lists under our
    # records). Ticked by its register id, only Companies House itself is asked live, not the other registers.
    if "companies_house" not in chosen:
        ready["sources"] = [s for s in ready.get("sources") or [] if getattr(s, "id", "") == CH_REGISTER and CH_REGISTER in chosen]
        ready["registry"] = bool(ready["sources"])
    if "key_google_places" not in chosen:
        ready["deep"] = False
    if "telnyx_lookup" not in chosen:
        ready["phone"] = False
    finders = [f for f in (ready.get("finders") or []) if f in chosen or any(_FINDER_IDS.get(i) == f for i in chosen)]
    ready["finders"] = finders
    ready["only_finders"] = finders
    ready["email"] = bool(finders)
    ready["web_on"] = "key_tavily" in chosen
    ready["tps"] = bool(ready.get("tps")) and TPS_SOURCE in chosen
    return ready


# A source the person can force to be asked where the run would skip it -> the step it forces (plan 17, A2). Any e-mail finder's own id
# forces the finder step too.
FORCE_STEPS = {CH_REGISTER: "register", "companies_house": "register", "key_google_places": "deep", "key_tavily": "research",
               "key_apollo": "finder", TPS_SOURCE: "screening"}


def apply_force(ready: Dict[str, Any], selected: Optional[List[str]], force: Optional[List[str]]) -> Tuple[List[str], set]:
    """The forced source ids that count (each must also be ticked; None ticked means every source that is on), and the steps they force.
    ready: the run's readiness after apply_selection, whose finders are the e-mail finders that can run."""
    if not force:
        return [], set()
    ticked = None if selected is None else set(selected)
    finders = set(ready.get("finders") or [])
    kept, steps = [], set()
    for sid in force:
        step = FORCE_STEPS.get(sid) or ("finder" if sid in finders else None)
        if not step or (ticked is not None and sid not in ticked) or sid in kept:
            continue
        kept.append(sid)
        steps.add(step)
    return kept, steps


def run_sources(ready: Dict[str, Any], options: Dict[str, Any], names: Optional[Dict[str, str]] = None) -> List[Dict[str, str]]:
    """The places this run really asks, in the order a company meets them, named for the screen. Only what can run now is listed,
    so the count shown to the person is the true number of sources being checked. names: {source id: name} from the Enrich window's
    list (source_names), so a source keeps the name the Data sources screen gives it (plan 17, A1)."""
    names = names or {}
    out = [{"key": "records", "label": "Our records"}]
    if ready.get("sources"):
        out.append({"key": "register", "label": "Company register"})
    if ready.get("deep"):
        out.append({"key": "web", "label": names.get("key_google_places") or "Web search"})  # the deep search is a Google Places lookup
    if options.get("web"):
        out.append({"key": "research", "label": "Web research"})
    out += [{"key": "website", "label": "Company website"}, {"key": "email", "label": "Email address"}, {"key": "phone", "label": "Phone number"}]
    if options.get("email"):
        # Apollo is named where it is one of the finders that can answer (the owner asked, 2026-12-01); any other finder stays unnamed.
        out.append({"key": "finder", "label": "Contact email finder", "providers": ["apollo"] if "apollo" in (ready.get("finders") or []) else []})
    if options.get("social"):
        out.append({"key": "social", "label": "Social pages"})
    if options.get("tps"):
        out.append({"key": "screening", "label": names.get(TPS_SOURCE) or "TPS and CTPS screening"})
    return out


async def search_on() -> bool:
    """Whether this company's rules let a web search engine be used. Social pages are found by a web search, so with it off
    only the company's own website is read (free), and the most a run can cost leaves social pages out."""
    try:
        from app.services.enrichment_service import _source_allowed

        return bool(await _source_allowed("search_engines"))
    except Exception:
        return True


def social_trail(record_found: bool, pages: int, searching: bool) -> Dict[str, Any]:
    """What the social pages step did for one company: found pages (from any source), searched and found none, or why it couldn't search."""
    if not record_found:
        return {"state": "skipped", "why": "no_record"}
    if pages:
        return {"state": "asked", "found": True}
    if not searching:
        return {"state": "skipped", "why": "search_off"}
    return {"state": "asked", "found": False}


async def _director_rows(db, accounts: List[Any], register_on: bool) -> int:
    """How many companies with no contact the finders can still look up by a director: a director is kept on their register
    record, or (with the register in the run) the record's officers have never been read and will be read during the run."""
    if db is None or not accounts:
        return 0
    from app.models.models import BusinessRecord

    ids = [a.business_record_id for a in accounts if getattr(a, "business_record_id", None)]
    if not ids:
        return 0
    rows = (await db.execute(select(BusinessRecord.id, BusinessRecord.officers, BusinessRecord.people_checked_at, BusinessRecord.registration_number)
                             .where(BusinessRecord.id.in_(ids)))).all()
    n = 0
    for _id, officers, checked, number in rows:
        if isinstance(officers, list) and (officers or checked):
            n += 1 if cc.director_contact(officers) else 0
        elif register_on and number:
            n += 1
    return n


async def _uk_numbers(db, account_ids: List[str]) -> List[str]:
    """Every UK number held on these companies (their own and the ones research found), each once, as TPS screening needs them."""
    from app.api.lead_accounts import card_numbers
    from app.api.tps_check import UK, _clean
    from app.models.models import LeadAccount

    rows = (await db.execute(select(LeadAccount).where(LeadAccount.id.in_(account_ids)))).scalars().all() if account_ids else []
    raw = [n for r in rows for n in card_numbers({"phone": r.phone, "research": r.research if isinstance(r.research, dict) else {}})]
    return [n for n in _clean(raw) if n.startswith(UK)]


async def _numbers_to_screen(db, account_ids: List[str], forced: bool) -> int:
    """How many UK numbers on these companies TPS screening would ask about: the ones not screened recently, or every one when forced."""
    numbers = await _uk_numbers(db, account_ids)
    if forced or not numbers:
        return len(numbers)
    from app.api.tps_check import _plan

    return len((await _plan(db, numbers))[1])


async def own_key_steps() -> List[str]:
    """Steps that run on a key the organisation saved itself, so no credits are taken for them (services/source_access.py): the deep web
    search on its own Google key; web research and social pages on its own Tavily key."""
    from app.services import source_access as SA

    out: List[str] = []
    if not (await SA.access("google")).charge:
        out.append("deep")
    if not (await SA.access("search_engines")).charge:
        out += ["web", "social"]
    return out


async def estimate(db, accounts: List[Any], include_email: bool, include_web: bool = False, include_phone: bool = False, include_social: bool = False, web_all: bool = False, selected: Optional[List[str]] = None,
                   force: Optional[List[str]] = None) -> Dict[str, Any]:
    ready = apply_selection(await readiness(), selected)
    forced, steps = apply_force(ready, selected, force)
    web_all = web_all or "research" in steps  # forced web research searches again where a search ran before
    include_web = include_web and ready.get("web_on", True)
    rates = await credit.rates(db)
    with_contact = sum(1 for a in accounts if len((a.contact_name or "").split()) >= 2)
    if include_email and ready.get("email"):
        with_contact += await _director_rows(db, [a for a in accounts if len((a.contact_name or "").split()) < 2], bool(ready.get("sources")))
    web_rows = (len(accounts) if web_all else sum(1 for a in accounts if not page_identity.researched(a))) if include_web else 0  # Enrich contact searches again even where a search ran before
    phone_rows = sum(1 for a in accounts if cc.phone_shape(a.phone or "") == "ok") if include_phone and ready.get("phone") else 0
    social_pages = len(accounts) * SOCIAL_PER_COMPANY if include_social and await search_on() else 0  # no web search: nothing to pay for
    # TPS screening, when ticked: every UK number on file now that wasn't screened recently. Forced, the recent ones are asked (and
    # charged) again too.
    tps_numbers = await _numbers_to_screen(db, [a.id for a in accounts], "screening" in steps) if ready.get("tps") else 0
    parts = cc.price_parts(rates, len(accounts), with_contact, registry=ready["registry"], deep=ready["deep"],
                           email=include_email and ready["email"], web_rows=web_rows, phone_rows=phone_rows, social_pages=social_pages, tps_numbers=tps_numbers)
    own = await own_key_steps()
    if own:
        for step in own:
            if step in parts:
                parts[step] = 0
        parts["total"] = sum(v for k, v in parts.items() if k != "total")
    return {"own_key_steps": own, "force": forced, "companies": len(accounts), "with_contact": with_contact, "web_rows": web_rows, "phone_rows": phone_rows, "social_pages": social_pages,
            "tps_numbers": tps_numbers, "ready": {k: ready[k] for k in ("registry", "deep", "email", "phone", "tps") if k in ready},
            "max_credits": parts, "balance": await credit.wallet_balance(db, "leadgen"),
            "rates": {i: rates[i]["credits"] for i in ("check_registry", "google_deep_search", "check_email", "lead_lookup", "lead_phone_check", "lead_social", "lead_tps_check") if i in rates}}


async def start(db, accounts: List[Any], include_email: bool, include_web: bool = False, include_phone: bool = False, include_social: bool = False, web_all: bool = False, selected: Optional[List[str]] = None,
                force: Optional[List[str]] = None, source: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Hold the credits and start the run. Returns {error} when it can't start. `source` ({list, kind, chain}) says which list an automated run
    (an assistant plan or a workflow) is working on, and is passed on in the check.completed / enrich.completed event."""
    org = current_org()
    pointer = await _read(_latest_key(org))
    if pointer.get("job_id"):
        running = await get_job(pointer["job_id"])
        if running.get("status") == "running":
            return {"error": "A check is already running. Let it finish or cancel it first."}
    if not accounts:
        return {"error": "Pick at least one company to check."}
    est = await estimate(db, accounts, include_email, include_web, include_phone, include_social, web_all, selected, force)
    job_id = f"chk_{uuid.uuid4().hex[:12]}"
    held = []
    for step, item, label in _STEPS:
        if est["max_credits"].get(step, 0) > 0:  # a summary-only research is covered by the web research held above
            qty = {"email": est["with_contact"], "web": est["web_rows"], "phone": est["phone_rows"] / 5, "social": est["social_pages"], "tps": est["tps_numbers"] / 5}.get(step, len(accounts))
            held.append({"item": item, "quantity": qty, "ref": f"{job_id}:{step}", "note": f"{label} (held for a company check)"})
    ok, why = await credit.hold(db, held)
    if not ok:
        await db.rollback()
        return {"error": why}
    await db.commit()
    ready = apply_selection(await readiness(), selected)
    forced, steps = apply_force(ready, selected, force)
    include_web = include_web and ready.get("web_on", True)
    doc = {"job_id": job_id, "org_id": org, "status": "running", "total": len(accounts), "done": 0, "cancel": False,
           "options": {"email": bool(include_email and ready["email"]), "web": bool(include_web), "web_all": bool(include_web and web_all), "phone": bool(include_phone and ready.get("phone")), "social": bool(include_social), "tps": bool(ready.get("tps")),
                       "force": forced, "force_steps": sorted(steps)}, "max_credits": est["max_credits"],
           "counts": {v: 0 for v in cc.VERDICTS}, "used": {s: 0 for s, _, _ in _STEPS}, "charged": None, "rates": est.get("rates") or {},
           "ready": est["ready"], "started_at": datetime.utcnow().isoformat(), "updated_at": datetime.utcnow().isoformat()}
    from app.services.reveals import actor_name

    doc["by"] = await actor_name(db)
    listed = await _listed_sources(db, org)
    doc["sources"] = run_sources(ready, doc["options"], source_names(listed))
    doc["selected"] = selected  # the ticked data sources, so "add more sources" can offer the rest
    doc["picked"] = _picked_names(listed, selected)  # their names, for "what each source did" after the run
    doc["trail"] = {}
    doc["source"] = dict(source or {})
    await _write(_key(org, job_id), doc)
    await _write(_ids_key(org, job_id), {"ids": [a.id for a in accounts]})
    await _write(_latest_key(org), {"job_id": job_id})
    rows = [cc._account_row(a) for a in accounts]
    _TASKS[job_id] = asyncio.create_task(_run(org, job_id, rows, ready, doc, [h["ref"] for h in held]))
    return {"job": doc}


async def _listed_sources(db, org: str) -> Dict[str, List[Dict[str, Any]]]:
    """The Enrich window's sources per step (connector_catalog.enrich_sources). Empty when the list can't be read."""
    try:
        from app.services.connector_catalog import enrich_sources

        return await enrich_sources(db, org)
    except Exception as err:
        logger.warning(f"[company_check] source names unread: {err}")
        return {}


def source_names(listed: Dict[str, List[Dict[str, Any]]]) -> Dict[str, str]:
    """{source id: the name the Enrich window and the Data sources screen give it}."""
    return {s["id"]: s["name"] for items in (listed or {}).values() for s in items or [] if s.get("id")}


def _picked_names(listed: Dict[str, List[Dict[str, Any]]], selected: Optional[List[str]]) -> List[Dict[str, str]]:
    """The ticked data sources as {id, name, step} in the order the box lists them. Empty when nothing was ticked or the list can't be read."""
    if not selected:
        return []
    out, seen = [], set()
    for step, items in listed.items():
        for s in items or []:
            if s["id"] in selected and s["id"] not in seen:
                seen.add(s["id"])
                out.append({"id": s["id"], "name": s["name"], "step": step})
    return out


async def _screen_numbers(job_id: str, doc: Dict[str, Any]) -> None:
    """TPS and CTPS screening for every UK number on the run's companies, once the rest of the run is done (so numbers it found are
    screened too). Numbers screened recently are not asked again or charged; the answers are saved where the TPS check saves them."""
    from app.api.tps_check import MAX_PER_RUN, _plan, summary
    from app.database import AsyncSessionLocal
    from app.services import call_permission as CP

    row = {"asked": 0, "found": 0, "skipped": {}, "by": {}, "sources": {}}
    ids = (await _read(_ids_key(doc["org_id"], job_id))).get("ids") or []
    async with AsyncSessionLocal() as db:
        numbers = await _uk_numbers(db, ids)
        rows, todo = await _plan(db, numbers)
        if not numbers:
            row["skipped"]["no_phone"] = len(ids)
        if "screening" in (doc["options"].get("force_steps") or []) and len(numbers) > len(todo):
            row["forced"] = len(numbers) - len(todo)  # screened recently, asked again because the person chose to (and charged)
            todo = list(numbers)
        if len(numbers) > len(todo):
            row["skipped"]["checked_recently"] = len(numbers) - len(todo)
        prov = await CP.provider()
        if todo and prov.configured():
            answers: Dict[str, Any] = {}
            for i in range(0, len(todo), MAX_PER_RUN):
                answers.update(await prov.screen(todo[i:i + MAX_PER_RUN]))
            now = datetime.utcnow()
            for n, res in answers.items():
                await CP.save_screening(db, n, res.get("tps", "unknown"), bool(res.get("ctps")), prov.name, now)
            await db.commit()
            row["asked"], row["found"] = len(todo), len(answers)
            doc["used"]["tps"] = doc["used"].get("tps", 0) + len(answers)
            if getattr(prov, "error", ""):
                row["skipped"]["couldnt_check"] = len(todo) - len(answers)
            rows, _ = await _plan(db, numbers)
        elif todo:
            row["skipped"]["not_set_up"] = len(todo)
    row["result"] = summary(rows)
    doc.setdefault("trail", {})["screening"] = row


async def _run(org: str, job_id: str, rows: List[Dict[str, Any]], ready: Dict[str, Any], doc: Dict[str, Any], refs: List[str]) -> None:
    key = _key(org, job_id)
    try:
        with org_scope(org):
            now: Dict[str, Dict[str, Any]] = {}  # what each worker is on right now, shown on the screen so a long step never looks stuck

            def report(row: Dict[str, Any], step: str, source: str = "") -> None:
                now[row["id"]] = {"id": row["id"], "name": row["name"], "contact": row.get("contact_name", ""), "step": step, "source": source}
                doc["now"] = list(now.values())

            ctx = cc.Context(
                org_id=org, job_id=job_id, report=report, registry_sources=ready["sources"], paces={s.id: cc.Pace() for s in ready["sources"]},
                deep_ready=ready["deep"], finders=ready.get("only_finders"), find_emails=doc["options"]["email"], check_phones=doc["options"].get("phone", False),
                find_contacts=True, phone_sem=asyncio.Semaphore(6), phone_client=_phone_client() if doc["options"].get("phone") else None,
                web_sem=asyncio.Semaphore(10), dns_sem=asyncio.Semaphore(20), deep_sem=asyncio.Semaphore(4), email_sem=asyncio.Semaphore(3),
                force=set(doc["options"].get("force_steps") or []), by=doc.get("by", ""))
            queue: "asyncio.Queue[Dict[str, Any]]" = asyncio.Queue()
            snapshot = {r["id"]: r for r in rows}  # the companies as they were when the check began

            for r in rows:
                queue.put_nowait(r)
            pending: List[tuple] = []
            lock = asyncio.Lock()
            state = {"cancelled": False, "paused": False, "polled": 0.0}

            async def flush(force: bool = False) -> None:
                async with lock:
                    if not force and len(pending) < FLUSH_EVERY:
                        return
                    batch, pending[:] = list(pending), []
                    if batch:
                        # each company's outcome, newest first, for the run window and "See these companies"
                        doc["results"] = (list(reversed(await _save_results(batch, snapshot))) + (doc.get("results") or []))[:RESULTS_KEPT]
                    cur = await _read(key)
                    if cur.get("cancel"):
                        state["cancelled"] = True
                    state["paused"] = bool(cur.get("pause")) and not state["cancelled"]
                    doc["cancel"] = bool(cur.get("cancel"))
                    doc["pause"] = state["paused"]
                    doc["updated_at"] = datetime.utcnow().isoformat()
                    state["polled"] = time.monotonic()
                    await _write(key, doc)

            async def worker() -> None:
                while not state["cancelled"]:
                    # Look for a pause or cancel every few seconds, not only after a batch is saved,
                    # so pressing either takes effect quickly. While paused nothing new is started,
                    # what is already finished is saved, and the run keeps its heartbeat so it is not
                    # mistaken for a stalled one.
                    if time.monotonic() - state["polled"] > POLL_SECONDS:
                        await flush(force=True)
                    if state["paused"]:
                        await asyncio.sleep(1.0)
                        continue
                    try:
                        row = queue.get_nowait()
                    except asyncio.QueueEmpty:
                        return
                    report(row, "Starting")
                    try:
                        result = await asyncio.wait_for(cc.check_row(row, ctx), timeout=CHECK_TIMEOUT_S)
                    except Exception as err:
                        logger.warning(f"[company_check] {row['name']} failed: {err}")
                        result = {"verdict": "unclear", "reasons": ["The check couldn't finish for this company"], "stages": [],
                                  "spent": {"registry": 0, "deep": 0, "email": 0, "phone": 0}, "email": {"state": "unchecked"},
                                  "phone": {"state": "unchecked"}, "website": {"state": "unchecked"},
                                  "checked_at": datetime.utcnow().isoformat() + "Z", "job_id": job_id, "pending_registry": False}
                    trail = result.setdefault("trail", {})
                    research_forced = "research" in ctx.force
                    if doc["options"].get("web") and (doc["options"].get("web_all") or research_forced or not row.get("researched")):
                        report(row, "Searching the web for people, phones and emails", "research")
                        level = await _web_research(row["id"], result)
                        result.setdefault("spent", {}).update({"web": 1 if level == "filled" else 0, "summary": 1 if level == "summary" else 0})
                        trail["research"] = {"state": "asked", "found": bool(level)}
                        if research_forced and row.get("researched") and not doc["options"].get("web_all"):
                            trail["research"]["forced"] = True
                    elif doc["options"].get("web"):
                        trail["research"] = {"state": "skipped", "why": "researched_before"}
                    if doc["options"].get("social"):
                        report(row, "Looking for social pages", "social")
                        result.setdefault("spent", {})["social"], trail["social"] = await _find_socials(row["id"], row.get("business_record_id") or result.get("record_id") or "")
                    tally_trail(doc.setdefault("trail", {}), trail)
                    now.pop(row["id"], None)
                    doc["now"] = list(now.values())
                    doc["recent"] = ([{"name": row["name"], "contact": row.get("contact_name", ""), "verdict": result["verdict"],
                                       "note": (result.get("reasons") or [""])[0]}] + (doc.get("recent") or []))[:6]
                    doc["done"] += 1
                    doc["counts"][result["verdict"]] = doc["counts"].get(result["verdict"], 0) + 1
                    for step, n in result.get("spent", {}).items():
                        doc["used"][step] = doc["used"].get(step, 0) + n
                    if cc.nothing_new(result):
                        doc["nothing_new"] = doc.get("nothing_new", 0) + 1  # searched, nothing found, nothing charged
                    if result.get("findings"):
                        doc["found"] = ([{"id": row["id"], "name": row["name"], "contact": row.get("contact_name", ""), "findings": result["findings"]}] + (doc.get("found") or []))[:80]
                    pending.append((row["id"], result))
                    await flush()

            await asyncio.gather(*[worker() for _ in range(cc.WORKERS)])
            await flush(force=True)
            if doc["options"].get("tps") and not state["cancelled"]:
                doc["now"] = [{"id": "tps", "name": "Every number found", "step": "Screening against TPS and CTPS", "source": "screening"}]
                await _write(key, doc)
                try:
                    await _screen_numbers(job_id, doc)
                except Exception as err:
                    logger.warning(f"[company_check] TPS screening for {job_id} skipped: {err}")
                    doc.setdefault("trail", {})["screening"] = {"asked": 0, "found": 0, "skipped": {"couldnt_check": 1}, "by": {}, "sources": {}}
                doc["now"] = []
            doc["status"] = "cancelled" if state["cancelled"] else "done"
            await _settle(job_id, refs, doc)
    except Exception as err:
        logger.exception(f"[company_check] run {job_id} failed")
        doc["status"] = "error"
        doc["error"] = "The check stopped early. Companies already checked keep their results."
        try:
            with org_scope(org):
                await _settle(job_id, refs, doc)
        except Exception:
            pass
    finally:
        doc["updated_at"] = datetime.utcnow().isoformat()
        try:
            await _write(key, doc)
        except Exception:
            logger.warning("[company_check] final progress not saved")
        _TASKS.pop(job_id, None)
        _announce(org, job_id, doc)


def _announce(org: str, job_id: str, doc: Dict[str, Any]) -> None:
    """A check that finished tells the workflows: check.completed, or enrich.completed when it searched the web for contacts."""
    if doc.get("status") != "done":
        return
    try:
        from app.services import connections as C

        src = doc.get("source") or {}
        opts = doc.get("options") or {}
        kind = src.get("kind") or ("enrich" if opts.get("web") or opts.get("social") else "check")
        C.emit(org, f"{kind}.completed", {"id": job_id, "kind": kind, "list_name": src.get("list", ""), "done": doc.get("done", 0), "total": doc.get("total", 0),
                                         "chain": int(src.get("chain") or 0)}, event_id=job_id)
    except Exception as err:
        logger.warning(f"[company_check] could not announce {job_id}: {err}")


def _phone_client():
    from app.services.telnyx_client import TelnyxClient, platform_key

    return TelnyxClient(platform_key())


async def _web_research(account_id: str, result: Dict[str, Any]) -> str:
    """The live web search for one company, as part of the same run: "filled", "summary" or "" (see research_into).
    A failure here never fails the company's check."""
    from app.api.lead_accounts import _apply_shared_record, research_into
    from app.database import AsyncSessionLocal
    from app.models.models import LeadAccount

    try:
        async with AsyncSessionLocal() as db:
            acc = (await db.execute(select(LeadAccount).where(LeadAccount.id == account_id))).scalars().first()
            if not acc:
                return ""
            await _apply_shared_record(db, acc)
            before = {"phone": acc.phone or "", "email": acc.email or "", "website": acc.website or ""}
            found = await research_into(db, acc, by=result.get("checked_by", ""))
            if found:
                check_picks.add_picks(acc, before, result)  # several phones or emails: keep them for the person to choose
                for fld in ("phone", "email", "website"):
                    now_value = (getattr(acc, fld, "") or "").strip()
                    if now_value and now_value != before[fld]:
                        result.setdefault("findings", []).append({"field": fld, "value": now_value, "source": "Web research"})
            await db.commit()
            return found
    except Exception as err:
        logger.warning(f"[company_check] web research failed for {account_id}: {err}")
        return ""


async def _find_socials(account_id: str, record_id: str) -> Tuple[int, Dict[str, Any]]:
    """Look for the company's LinkedIn, Facebook, X and Instagram pages, one search each, after reading its own website's links (free).
    Returns how many pages were found by a new search (the only case that is charged) and what the step did (social_trail).
    A failure never fails the company's check."""
    from app.api import lead_accounts as LA
    from app.database import AsyncSessionLocal
    from app.models.models import BusinessRecord, LeadAccount
    from app.services import linkedin_lookup as LI
    from app.services import social_lookup as SL

    found = 0
    pages = 0
    try:
        searching = await search_on()
        async with AsyncSessionLocal() as db:
            if not record_id:
                acc = (await db.execute(select(LeadAccount).where(LeadAccount.id == account_id))).scalars().first()
                record_id = (acc.business_record_id if acc else "") or ""
            biz = (await db.execute(select(BusinessRecord).where(BusinessRecord.id == record_id))).scalars().first() if record_id else None
            if not biz:
                return 0, social_trail(False, 0, searching)
            try:
                await SL.read_own_site(biz)
            except Exception as err:
                logger.warning(f"[company_check] own-site links failed for {biz.name}: {err}")
            for network in ("linkedin", *SL.NETWORKS):
                try:
                    r = await (LI.find(db, biz) if network == "linkedin" else SL.find(db, biz, network))
                except Exception as err:
                    logger.warning(f"[company_check] {network} lookup failed for {biz.name}: {err}")
                    continue
                if r.get("url"):
                    pages += 1
                if r.get("url") and r.get("searched"):
                    found += 1
            await db.commit()
            try:
                await LA.CP.sync_safely(db, biz)
            except Exception:
                pass
            LA.forget_pages()
    except Exception as err:
        logger.warning(f"[company_check] social pages failed for {account_id}: {err}")
        return found, {"state": "skipped", "why": "couldnt_check"}
    return found, social_trail(True, pages, searching)


_WATCHED = ("name", "website", "phone", "email", "contact_name")


_NEW_FIELDS = ("website", "phone", "email", "contact_name", "linkedin_url")
_SOURCE_WORDS = {"check": "Company website", "web": "Web research", "deep": "Google Places API", "research": "Web research"}


def company_outcome(acc: Any, was: Dict[str, Any], result: Dict[str, Any]) -> Dict[str, Any]:
    """What one run did for one company, for the run window: each detail that was blank before and is filled now (with who gave it),
    and what was confirmed about the details it already had (the mail server answers, the phone network knows the line, the site is up)."""
    found_by = {f.get("field"): f.get("source") for f in result.get("findings") or []}
    sources = getattr(acc, "field_sources", None) or {}
    new = []
    for f in _NEW_FIELDS:
        now = (getattr(acc, f, "") or "").strip()
        if now and not (was.get(f) or "").strip():
            src = found_by.get(f) or sources.get(f) or ""
            new.append({"field": f, "value": now, "source": _SOURCE_WORDS.get(src, src)})
    checks = {}
    for f in ("email", "phone", "website"):
        part = result.get(f) or {}
        if part.get("note") and part.get("state") not in (None, "", "unchecked", "skipped"):
            checks[f] = {"state": part.get("state"), "note": part["note"]}
    return {"id": acc.id, "name": acc.name or "", "contact": acc.contact_name or "", "verdict": result.get("verdict", "unclear"),
            "note": (result.get("reasons") or [""])[0], "new": new, "checks": checks}


async def _save_results(batch: List[tuple], snapshot: Optional[Dict[str, Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
    from app.database import AsyncSessionLocal
    from app.models.models import LeadAccount

    ids = [i for i, _ in batch]
    batch_spent = {i: (r.get("spent") or {}) for i, r in batch}
    outcomes: List[Dict[str, Any]] = []
    async with AsyncSessionLocal() as db:
        rows = {a.id: a for a in (await db.execute(select(LeadAccount).where(LeadAccount.id.in_(ids)))).scalars().all()}
        for acc_id, result in batch:
            acc = rows.get(acc_id)
            if not acc:
                continue
            searched_nothing = cc.nothing_new(result)
            result = {k: v for k, v in result.items() if k != "spent"}
            if "web" in (batch_spent.get(acc_id) or {}):
                result["web_searched"] = True  # the web was searched in this run: what the screen says when nothing came back
                result["nothing_new"] = searched_nothing
                if batch_spent[acc_id].get("web") or batch_spent[acc_id].get("summary"):
                    cc.add_live_signal(result, "web research")  # the web search found it: one more sign it is operating now
            # The person may have edited the company while it was being checked. What they typed is never overwritten: the check
            # keeps its result about the value it read, noted as such, and anything it would have filled in is offered, not applied.
            was = (snapshot or {}).get(acc_id) or {}
            edited = [f for f in _WATCHED if f in was and (getattr(acc, f, "") or "") != was[f]]
            if edited:
                result["edited_during_check"] = edited
            for fix in result.get("fixes") or []:
                if fix["field"] in edited:
                    fix["applied"] = False
                    continue
                # A blank field is filled right away; a value the user gave is only ever offered (see check_fixes).
                if fix["kind"] == "fill" and not getattr(acc, fix["field"], ""):
                    check_fixes.set_field(acc, fix["field"], fix["to"], fix.get("source") or "check")
                    fix["applied"] = True
            acc.verification = result
            await _settle_record(db, acc, result)
            outcomes.append(company_outcome(acc, was, result))
        await db.commit()
    return outcomes


async def _settle_record(db, acc, result: Dict[str, Any]) -> None:
    """After a check: link the company to the register's record, mark a record Live when enough signs agree, and say so when the organisation's
    exclusion rules still leave it out. The link goes to the register record (it has a Companies House number) when the check found one and the
    company was linked to nothing, or only to a web-search find, which has no status or number and which the rules would leave out."""
    from app.models.models import BusinessRecord
    from app.services import business_records as BRS
    from app.services import org_rules
    from app.services import tenant_policy as TP

    rid = result.get("record_id")
    if rid and acc.business_record_id != rid:
        cur = await db.get(BusinessRecord, acc.business_record_id) if acc.business_record_id else None
        new = await db.get(BusinessRecord, rid)
        if cur is None or (not BRS.is_register_record(cur) and BRS.is_register_record(new)):
            acc.business_record_id = rid
    rec = await db.get(BusinessRecord, acc.business_record_id) if acc.business_record_id else None
    if rec is None:
        return
    live = result.get("live") or {}
    if live.get("state") == "live" and not BRS.is_register_record(rec) and (rec.live_state or "") != "live":
        rec.live_state = "live"  # several separate signs: it counts as Active and as registered for the exclusion rules
        result["reasons"] = list(result.get("reasons") or []) + ["Looks live, though it is not on Companies House: " + ", ".join(live.get("signals") or [])]
    try:
        if await org_rules.excluded_record_ids(db, [rec.id]):
            why = [text for _, text in org_rules.record_reasons(rec, (await TP.org_effective(db)).org_rules)]
            note = org_rules.EXCLUDED_PREFIX + (", ".join(why) if why else "its register record does not meet them")
            result["excluded"] = note
            result["reasons"] = list(result.get("reasons") or []) + [note]
    except Exception as err:  # the explanation is a courtesy: it never fails the check
        logger.debug(f"[company_check] exclusion note skipped: {err}")


async def _settle(job_id: str, refs: List[str], doc: Dict[str, Any]) -> None:
    """Give back every held credit, then charge what the run really used (once per step)."""
    from app.database import AsyncSessionLocal

    charged = {}
    own = set(await own_key_steps())  # steps that ran on the company's own key: nothing is charged for them
    async with AsyncSessionLocal() as db:
        await credit.release(db, refs)
        card = await credit.rates(db)  # the one price table: a ledger line is named as the price list names it
        for step, item, label in _STEPS:
            label = card.get(item, {}).get("label") or label
            used = int(doc["used"].get(step, 0))
            if used > 0 and step != "registry" and step not in own:  # the register check is free
                try:
                    what = "numbers" if step in PER_FIVE else "email found" if step == "email" else "company"
                    charged[step] = await credit.charge(db, item, used / 5 if step in PER_FIVE else used, f"{job_id}:{step}", f"{label}: {used} {what}")
                except Exception as err:
                    logger.warning(f"[company_check] charge for {step} skipped: {err}")
                    charged[step] = 0
        await db.commit()
    doc["charged"] = {**charged, "total": sum(charged.values())}
