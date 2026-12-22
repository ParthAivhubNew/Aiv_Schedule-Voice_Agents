"""Finding and checking leads in the public API.

One job does the whole thing: find companies (by words, place or a drawn area), look up their contacts,
save them as leads and check them (company, email, phone). The cost is shown first (estimate_only) and the
credits are the app's own. Contact lists a customer brings themselves go through the same checks.
"""
from __future__ import annotations

import asyncio
import logging
import math
import re
import time
import uuid
from datetime import datetime, timedelta
from typing import Any, Dict, List, Literal, Optional, Union

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.core.tenancy import org_scope
from app.database import AsyncSessionLocal, get_db
from app.models.models import BusinessRecord, CompanyContactPoint, LeadAccount, Prospect, PublicObject
from app.public_api import links
from app.public_api.core import V1Route, authorize, fail, is_test, page_args, page_of

logger = logging.getLogger("public_api.leads")
router = APIRouter(prefix="/leads", tags=["Leads"], route_class=V1Route)

MAX_AREA_STEPS = 40
MAX_WEB_LOOKUPS = 100
STALLED_AFTER = timedelta(minutes=45)
SANDBOX = "lead_test_"
_TASKS: set = set()
_FILTER_KEYS = ("keyword", "sector", "sic_codes", "towns", "postcode_prefixes", "size_bands", "status")


# ── Request bodies ───────────────────────────────────────────────────────────
class SearchIn(BaseModel):
    keyword: Optional[Union[str, List[str]]] = Field(None, description="Words in the company name or what it does")
    sector: Optional[Union[str, List[str]]] = Field(None, description="e.g. plumbing, accountancy")
    sic_codes: Optional[List[str]] = Field(None, description="Industry codes")
    towns: Optional[List[str]] = Field(None, description="Towns or cities")
    postcode_prefixes: Optional[List[str]] = Field(None, description="e.g. SW1, M1")
    size_bands: Optional[List[Literal["micro", "small", "medium_large", "dormant"]]] = None
    status: Optional[str] = Field(None, description="Company status. Default: active only")
    area: Optional[List[List[float]]] = Field(None, description="A drawn area: three or more [lat, lng] corners")
    limit: int = Field(25, ge=1, le=200, description="How many companies to find")
    contacts: Literal["none", "officers", "web"] = Field("officers", description="officers: the registered directors (free). web: also look for phones, websites and team on the web (costs credits)")
    checks: List[Literal["company", "email", "phone"]] = Field(default_factory=list, description="Check each company, its contact's email, and its phone number")
    estimate_only: bool = Field(False, description="Show what it would cost without starting")


class LeadIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=200, description="Company name")
    phone: Optional[str] = None
    email: Optional[str] = None
    website: Optional[str] = None
    contact_name: Optional[str] = None
    contact_title: Optional[str] = None
    industry: Optional[str] = None
    region: Optional[str] = None
    notes: Optional[str] = None


class ImportIn(BaseModel):
    """Either one lead (name, phone, email, company, notes: the original form) or a list in `leads`."""
    leads: Optional[List[LeadIn]] = Field(None, max_length=500)
    checks: List[Literal["company", "email", "phone"]] = Field(default_factory=list)
    estimate_only: bool = False
    name: Optional[str] = Field(None, description="One lead (original form)")
    phone: Optional[str] = None
    email: Optional[str] = None
    company: Optional[str] = None
    notes: Optional[str] = None


# ── Cost ─────────────────────────────────────────────────────────────────────
def _clean_filters(body: SearchIn) -> Dict[str, Any]:
    from app.services import business_records

    raw = {k: getattr(body, k) for k in _FILTER_KEYS if getattr(body, k) not in (None, [], "")}
    return business_records.normalize_filters(raw)


async def estimate(db: AsyncSession, companies: int, contacts: str, checks: List[str], with_contact: Optional[int] = None) -> Dict[str, Any]:
    """The most a job could cost, per step, and whether the balance covers it. Charges nothing."""
    from app.services import company_check as cc
    from app.services import company_check_job as CCJ
    from app.services import credits as K
    from app.services import number_check as NC

    rates = await K.rates(db)
    ready = await CCJ.readiness()
    named = companies if with_contact is None else with_contact
    parts = {"web_contacts": 0, "company_check": 0, "email_check": 0, "phone_check": 0}
    if contacts == "web":
        parts["web_contacts"] = int(math.ceil(min(companies, MAX_WEB_LOOKUPS) * float(rates["lead_lookup"]["credits"])))
    want_company = bool({"company", "email"} & set(checks))
    priced = cc.price_parts(rates, companies, named, registry=ready["registry"] and want_company, deep=ready["deep"] and want_company,
                            email=ready["email"] and "email" in checks)
    parts["company_check"] = priced["registry"] + priced["deep"]
    parts["email_check"] = priced["email"]
    if "phone" in checks:
        parts["phone_check"] = int(math.ceil(companies / NC.PER_CREDIT * float(rates["lead_phone_check"]["credits"])))
    total = sum(parts.values())
    balance = await K.wallet_balance(db, "leadgen") + (await K.wallet_balance(db, "voice") if "phone" in checks else 0)
    enforced = bool((await K.org_settings(db))["enforce"])
    return {"credits_at_most": total, "breakdown": parts, "balance": balance, "enforced": enforced,
            "can_afford": (not enforced) or balance >= total,
            "available": {"company_check": ready["registry"], "email_check": ready["email"], "deep_search": ready["deep"]},
            "note": "These are upper limits. You are charged only for what is actually used."}


# ── Searching ────────────────────────────────────────────────────────────────
async def _find(db: AsyncSession, filters: Dict[str, Any], area: Optional[List[List[float]]], limit: int, progress) -> List[BusinessRecord]:
    from app.services import business_records, lead_filters, search_resolve

    if not area:
        # The same answer the app gives for the same filters: nearby words and, when nothing fits, the closest companies, said so.
        out, _understood, relaxed = await search_resolve.resolve(
            db, filters, None, lambda f: business_records.search_filtered(db, f, limit=limit, offset=0, stats=False))
        if relaxed:
            await progress(lead_filters.closest_note(relaxed))
        return list(out["rows"])
    rows: List[BusinessRecord] = []
    scan: Optional[int] = 0
    for step in range(MAX_AREA_STEPS):
        # No exclude list: `scan` already walks forward through the area, and excluding rows would shrink the set it counts over
        # and make each step skip companies that were never read.
        out = await business_records.search_in_area(db, filters, area, scan=scan or 0)
        rows += out["rows"]
        scan = out.get("next_scan")
        await progress(f"Looking inside the area ({len(rows)} found so far)")
        if scan is None or len(rows) >= limit:
            break
    await db.commit()  # keeps the postcode points just looked up
    return rows[:limit]


async def _patch(job_id: str, **fields: Any) -> None:
    async with AsyncSessionLocal() as db:
        o = await db.get(PublicObject, job_id)
        if o:
            o.data = {**(o.data or {}), **fields}
            await db.commit()


async def _contacts_for(db: AsyncSession, biz: BusinessRecord, mode: str, web_budget: List[int]) -> List[Dict[str, Any]]:
    from app.api.enrichment import _can_research, _charge_leads
    from app.services import company_contacts as CC
    from fastapi import HTTPException

    if mode == "none":
        return []
    try:
        if not biz.officers:
            await CC.refresh_from_registry(db, biz)
    except Exception as err:
        logger.debug(f"[leads] registry contacts skipped for {biz.id}: {err}")
    out = [{"name": o.get("name", ""), "role": o.get("role", ""), "source": "registry"} for o in CC.active_officers(biz.officers)]
    if mode == "web" and web_budget[0] > 0:
        try:
            await _can_research(db)
            web = await CC.web_contacts(db, biz)
            await db.commit()
            if web.get("found") and not web.get("cached"):
                await _charge_leads(db, 1, f"Contacts for {biz.name}")
            web_budget[0] -= 1
            for t in (web.get("team") or [])[:10]:
                out.append({"name": t.get("name", ""), "role": t.get("title", ""), "source": "web",
                            "email": t.get("email") or None, "phone": t.get("phone") or None})
            if web.get("website") and not (biz.website or biz.domain):
                out.append({"name": "", "role": "", "source": "web", "website": web["website"]})
            for ph in (web.get("phones") or [])[:1]:
                out.append({"name": "", "role": "", "source": "web", "phone": ph})
            if not web.get("website") and not (biz.website or biz.domain):
                from app.services import lead_filters

                page = lead_filters.card(biz).get("listing_page") or {}
                if page.get("url"):  # no site of its own: the company's exact page on a directory or social site, never given as "website"
                    out.append({"name": "", "role": "", "source": "listing", "listing": {k: page[k] for k in ("url", "site", "confirmed") if k in page}})
        except HTTPException:
            web_budget[0] = 0  # out of credits: the rest are done without the web step
        except Exception as err:
            logger.debug(f"[leads] web contacts skipped for {biz.id}: {err}")
    await db.commit()
    return out


async def _save_leads(db: AsyncSession, rows: List[BusinessRecord], contacts: Dict[str, List[Dict[str, Any]]]) -> Dict[str, str]:
    """Save found companies as leads (skipping ones already saved). Returns business id -> lead id."""
    from app.api.lead_accounts import AccountIn, AccountsIn, save_accounts

    have = {a.business_record_id: a.id for a in (await db.execute(
        select(LeadAccount).where(LeadAccount.business_record_id.in_([r.id for r in rows])))).scalars().all()}
    fresh = []
    for r in rows:
        if r.id in have:
            continue
        people = [c for c in contacts.get(r.id, []) if c.get("name")]
        fresh.append(AccountIn(name=r.name, website=r.website or r.domain or "", phone=r.phone or "", email=r.email or "",
                               contact_name=people[0]["name"] if people else "", contact_title=people[0].get("role", "") if people else "",
                               industry=(r.sic_text or r.industry or "").split(" | ")[0], region=r.postcode or r.region or "",
                               source="scout", business_record_id=r.id))
    if fresh:
        await save_accounts(db, AccountsIn(accounts=fresh), "")
    return {a.business_record_id: a.id for a in (await db.execute(
        select(LeadAccount).where(LeadAccount.business_record_id.in_([r.id for r in rows])))).scalars().all()}


async def _company_checks(job_id: str, lead_ids: List[str], include_email: bool) -> None:
    """Run the app's company check over the saved leads and wait for it."""
    from app.services import company_check_job as CCJ

    async with AsyncSessionLocal() as db:
        accounts = list((await db.execute(select(LeadAccount).where(LeadAccount.id.in_(lead_ids)))).scalars().all())
        started = await CCJ.start(db, accounts, include_email)
    if started.get("error"):
        await _patch(job_id, check_error=started["error"])
        return
    check_id = started["job"]["job_id"]
    await _patch(job_id, stage="checking", check_job=check_id)
    deadline = time.time() + 40 * 60
    while time.time() < deadline:
        doc = await CCJ.get_job(check_id)
        await _patch(job_id, progress={"done": doc.get("done", 0), "total": doc.get("total", len(lead_ids))})
        if doc.get("status") != "running":
            await _patch(job_id, charged=(doc.get("charged") or {}).get("total", 0))
            return
        await asyncio.sleep(3)


async def _phone_checks(job_id: str, lead_ids: List[str]) -> Dict[str, Any]:
    """The carrier check on each lead's phone (the app's number check, charged the same way)."""
    from app.services import credits as K
    from app.services import number_check as NC

    async with AsyncSessionLocal() as db:
        accounts = list((await db.execute(select(LeadAccount).where(LeadAccount.id.in_(lead_ids)))).scalars().all())
        items = [{"key": a.id, "phone": a.phone, "names": [a.name, a.contact_name or ""]} for a in accounts if (a.phone or "").strip()]
        if not items:
            return {}
        rows = NC.prepare(items, await NC.do_not_call_numbers(db))
        todo = NC.plan(rows, await NC.cached_answers(db, [r["phone"] for r in rows if not r["status"]]))
        todo = todo[:NC.MAX_PER_RUN]
        if todo:
            ok, why = await K.can_start(db, "lead_phone_check", len(todo) / NC.PER_CREDIT)
            if not ok:
                await _patch(job_id, check_error=why)
            else:
                answered = await NC.look_up(todo)
                await NC.remember(db, todo)
                if answered:
                    await K.charge(db, "lead_phone_check", answered / NC.PER_CREDIT, f"numcheck:{uuid.uuid4().hex[:16]}", f"Number check: {answered} numbers")
                await db.commit()
        return {r["key"]: NC.public(r) for r in rows}


async def _run(org: str, job_id: str) -> None:
    """The whole job, in the background. Never raises: a failure is written on the job."""
    try:
        with org_scope(org):
            async with AsyncSessionLocal() as db:
                job = await db.get(PublicObject, job_id)
                p = dict(job.data["params"])

            async def progress(msg: str) -> None:
                await _patch(job_id, message=msg)

            lead_ids: List[str] = list(p.get("lead_ids") or [])
            contacts: Dict[str, List[Dict[str, Any]]] = {}
            biz_of: Dict[str, str] = {}
            if p["mode"] == "search":
                await _patch(job_id, stage="searching", message="Finding companies")
                async with AsyncSessionLocal() as db:
                    rows = await _find(db, p["filters"], p.get("area"), p["limit"], progress)
                    await _patch(job_id, found=len(rows), message=f"{len(rows)} companies found")
                    if p["contacts"] != "none" and rows:
                        await _patch(job_id, stage="contacts", progress={"done": 0, "total": len(rows)})
                        budget = [MAX_WEB_LOOKUPS]
                        for i, biz in enumerate(rows, 1):
                            contacts[biz.id] = await _contacts_for(db, biz, p["contacts"], budget)
                            if i % 5 == 0 or i == len(rows):
                                await _patch(job_id, progress={"done": i, "total": len(rows)})
                    save = bool(p["checks"]) or p.get("save")
                    if save and rows:
                        await _patch(job_id, stage="saving")
                        biz_of = await _save_leads(db, rows, contacts)
                        lead_ids = list(biz_of.values())
                    await _patch(job_id, contacts={k: v for k, v in contacts.items()},
                                 companies=[{"id": r.id} for r in rows], lead_ids=lead_ids, biz_of=biz_of)
            if lead_ids and ({"company", "email"} & set(p["checks"])):
                await _company_checks(job_id, lead_ids, "email" in p["checks"])
            phone_results: Dict[str, Any] = {}
            if lead_ids and "phone" in p["checks"]:
                await _patch(job_id, stage="checking", message="Checking phone numbers")
                phone_results = await _phone_checks(job_id, lead_ids)
            await _patch(job_id, status="done", stage="done", message="Done", phone_checks=phone_results, finished_at=datetime.utcnow().isoformat() + "Z")
    except Exception as err:
        logger.exception(f"[public-api] lead job {job_id} failed")
        msg = "That search is too broad to finish. Add a town or a narrower sector and try again." if "statement timeout" in str(err).lower() \
            else "The job stopped early. Whatever was found so far is kept."
        try:
            with org_scope(org):
                await _patch(job_id, status="failed", stage="failed", message=msg, error=msg)
        except Exception:
            pass
    finally:
        await _after_job(org, job_id)


async def _after_job(org: str, job_id: str) -> None:
    from app.services.webhook_dispatcher import dispatch_event

    try:
        with org_scope(org):
            async with AsyncSessionLocal() as db:
                o = await db.get(PublicObject, job_id)
                if o:
                    dispatch_event(org, "leads.ready", {"search": await job_view(db, o, org, include_results=False)})
    except Exception as err:
        logger.debug(f"[public-api] leads.ready skipped: {err}")


# ── What a customer sees ─────────────────────────────────────────────────────
def _lead(acc: LeadAccount, biz: Optional[BusinessRecord], people: List[Dict[str, Any]], phone: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    v = acc.verification or {}
    checks: Dict[str, Any] = {}
    if v:
        checks["company"] = {"result": v.get("verdict"), "reasons": v.get("reasons") or []}
        em = v.get("email") or {}
        checks["email"] = {"state": em.get("state"), "address": em.get("found") or None, "note": em.get("note") or ""}
        checks["website"] = {"state": (v.get("website") or {}).get("state")}
        if not phone:
            checks["phone"] = {"state": (v.get("phone") or {}).get("state"), "note": (v.get("phone") or {}).get("note") or ""}
    if phone:
        checks["phone"] = {"state": phone.get("status"), "line_type": phone.get("line_type"), "carrier": phone.get("carrier"), "match": phone.get("match")}
    from app.services import data_policy as DP

    gone = DP.restricted_fields(acc, biz)  # Google and Apollo values are never returned to API callers
    out = {
        "id": acc.id, "name": acc.name, "registration_number": (biz.registration_number if biz else "") or "",
        "status": (biz.status if biz else "") or "", "address": (biz.address if biz else "") or "", "postcode": (biz.postcode if biz else "") or "",
        "industry": acc.industry or "", "website": acc.website or "", "phone": acc.phone or "", "email": acc.email or "",
        "contacts": people, "checks": checks, "source": acc.source or "", "created_at": (acc.created_at.isoformat() + "Z") if acc.created_at else None,
    }
    return _mask(out, gone)


async def job_view(db: AsyncSession, o: PublicObject, org: str, include_results: bool = True, limit: int = 25, offset: int = 0) -> Dict[str, Any]:
    d = dict(o.data or {})
    status = d.get("status", "running")
    if status == "running" and o.updated_at and datetime.utcnow() - o.updated_at > STALLED_AFTER:
        status = "failed"
        d["message"] = "The job stopped (the server restarted). Start it again; leads already found are saved."
    out: Dict[str, Any] = {
        "id": o.id, "status": status, "stage": d.get("stage"), "message": d.get("message", ""), "progress": d.get("progress"),
        "found": d.get("found", len(d.get("lead_ids") or [])), "estimate": d.get("estimate"),
        "credits_charged": d.get("charged"), "error": d.get("error") or d.get("check_error"),
        "created_at": (o.created_at.isoformat() + "Z") if o.created_at else None,
    }
    if d.get("test"):
        out["test"] = True
    if not include_results:
        return out
    ids = list(d.get("lead_ids") or [])
    if d.get("test"):
        out["results"] = page_of(d["sandbox_results"][offset: offset + limit + 1], limit, offset)
        return out
    biz_of = {v: k for k, v in (d.get("biz_of") or {}).items()}
    if ids:
        accs = {a.id: a for a in (await db.execute(select(LeadAccount).where(LeadAccount.id.in_(ids[offset: offset + limit + 1])))).scalars().all()}
        biz_ids = [a.business_record_id for a in accs.values() if a.business_record_id]
        bizs = {b.id: b for b in (await db.execute(select(BusinessRecord).where(BusinessRecord.id.in_(biz_ids)))).scalars().all()} if biz_ids else {}
        rows = [_lead(accs[i], bizs.get(accs[i].business_record_id), (d.get("contacts") or {}).get(biz_of.get(i, ""), []),
                      (d.get("phone_checks") or {}).get(i)) for i in ids[offset: offset + limit + 1] if i in accs]
    elif d.get("companies"):  # found but not saved: plain companies, no checks
        from app.services import lead_filters

        found = [c["id"] for c in d["companies"]][offset: offset + limit + 1]
        bizs = {b.id: b for b in (await db.execute(select(BusinessRecord).where(BusinessRecord.id.in_(found)))).scalars().all()}
        rows = []
        for i in found:
            b = bizs.get(i)
            if b:
                c = lead_filters.card(b)
                rows.append({"id": None, "name": c["name"], "registration_number": c["registration_number"], "status": c["status"],
                             "address": c["address"], "postcode": c["postcode"], "industry": c["industry"], "website": c["website"],
                             "phone": c["phone"], "email": c["email"], "contacts": (d.get("contacts") or {}).get(i, []), "checks": {}, "source": "search"})
    else:
        rows = []
    out["results"] = page_of(rows, limit, offset)
    return out


def _sandbox_job(db: AsyncSession, body: SearchIn) -> PublicObject:
    place = ((body.towns or [""])[0] or "Testville").title()
    word = (body.keyword if isinstance(body.keyword, str) else (body.keyword or [""])[0]) or (body.sector if isinstance(body.sector, str) else "") or "Sample"
    checks = set(body.checks)
    results = []
    for i in range(1, min(body.limit, 5) + 1):
        contact = {"name": "Alex Test", "role": "director", "source": "registry"}
        results.append({
            "id": f"lead_test_{i}", "name": f"{word.title()} {place} Ltd {i}", "registration_number": f"TEST{i:04d}", "status": "active",
            "address": f"{i} High Street, {place}", "postcode": "TE1 1ST", "industry": word, "website": f"https://example{i}.test",
            "phone": f"+4420790000{i:02d}", "email": f"hello@example{i}.test", "contacts": [] if body.contacts == "none" else [contact],
            "checks": {**({"company": {"result": "verified", "reasons": ["Test result"]}} if checks & {"company", "email"} else {}),
                       **({"email": {"state": "verified", "address": f"alex@example{i}.test", "note": "Test result"}} if "email" in checks else {}),
                       **({"phone": {"state": "mobile" if i % 2 else "landline", "line_type": "test", "carrier": "Test Carrier"}} if "phone" in checks else {})},
            "source": "test"})
    return PublicObject(id=f"{SANDBOX}{uuid.uuid4().hex[:10]}", kind="sandbox_lead_job", data={
        "test": True, "status": "done", "stage": "done", "message": "Done (test data)", "found": len(results), "sandbox_results": results,
        "estimate": None, "charged": 0})


# ── Routes ───────────────────────────────────────────────────────────────────
@router.post("/searches", status_code=202)
async def create_search(body: SearchIn, request: Request, db: AsyncSession = Depends(get_db)):
    """Find companies, get their contacts and check them in one job. Use estimate_only to see the cost first."""
    ctx = await authorize(request, db, "leads:search", "leads")
    org = ctx["org_id"]
    filters = _clean_filters(body)
    if not body.area and not any(filters.get(k) for k in ("keyword", "sector", "sic_codes", "towns", "postcode_prefixes")):
        fail(422, "need_a_filter", "Add at least a keyword, sector, SIC code, town, postcode or a drawn area to search.")
    if body.area and (len(body.area) < 3 or any(len(pt) != 2 for pt in body.area)):
        fail(422, "invalid_area", "An area needs three or more [lat, lng] corners.")
    contacts = "officers" if ("email" in body.checks and body.contacts == "none") else body.contacts
    if is_test(ctx):
        if body.estimate_only:
            return {"estimate": {"credits_at_most": 0, "breakdown": {}, "can_afford": True, "note": "Test keys are free."}}
        o = _sandbox_job(db, body)
        db.add(o)
        await db.commit()
        from app.services.webhook_dispatcher import dispatch_event

        dispatch_event(org, "leads.ready", {"search": await job_view(db, o, org, include_results=False)}, test=True)
        return await job_view(db, o, org)
    est = await estimate(db, body.limit, contacts, body.checks)
    if body.estimate_only:
        return {"estimate": est, "filters": filters}
    if not est["can_afford"]:
        fail(402, "insufficient_credits", "You do not have enough Leads credits for everything you asked for. "
             "Ask for fewer companies or checks, or top up.", estimate=est, top_up_url=links.fix_url("billing"))
    o = PublicObject(id=f"lsearch_{uuid.uuid4().hex[:12]}", kind="lead_job", data={
        "status": "running", "stage": "queued", "message": "Starting", "estimate": est,
        "params": {"mode": "search", "filters": filters, "area": body.area, "limit": body.limit, "contacts": contacts,
                   "checks": body.checks, "save": bool(body.checks)}})
    db.add(o)
    await db.commit()
    task = asyncio.get_running_loop().create_task(_run(org, o.id))
    _TASKS.add(task)
    task.add_done_callback(_TASKS.discard)
    return await job_view(db, o, org, include_results=False)


@router.get("/searches/{search_id}")
async def get_search(search_id: str, request: Request, limit: int = 25, cursor: str = "", db: AsyncSession = Depends(get_db)):
    """Progress while it runs; the companies, contacts and check results (paged) once there are some."""
    ctx = await authorize(request, db, "leads:search", "leads")
    o = await db.get(PublicObject, search_id)
    if not o or o.kind not in ("lead_job", "sandbox_lead_job"):
        fail(404, "not_found", f"Search '{search_id}' not found.")
    lim, off = page_args(limit, cursor)
    return await job_view(db, o, ctx["org_id"], True, lim, off)


@router.post("")
async def import_leads(body: ImportIn, request: Request, db: AsyncSession = Depends(get_db)):
    """Add your own leads. One lead (name, phone, email, company, notes), or a list in `leads`, optionally checked."""
    ctx = await authorize(request, db, "leads:search", "leads")
    org = ctx["org_id"]
    if not body.leads:
        if not (body.name or "").strip():
            fail(422, "invalid_request", "Send `leads` (a list) or `name` (one lead).")
        # The original form: one lead for calling, saved as a prospect.
        note = "\n".join(x for x in ((f"Company: {body.company.strip()}" if body.company else ""), (body.notes or "").strip()) if x)
        p = Prospect(id=f"p_{uuid.uuid4().hex[:10]}", name=body.name.strip(), phone=body.phone or "", email=body.email or "", note=note,
                     status="queued", created_at=datetime.utcnow())
        db.add(p)
        await db.commit()
        await db.refresh(p)
        # Pass this lead_id to call.start or meeting.book and the call and the meeting are saved against the same contact.
        return {"lead_id": p.id, "name": p.name, "phone": p.phone, "company": body.company or "", "status": p.status,
                "created_at": p.created_at.isoformat()}
    if is_test(ctx):
        results = [{"id": f"lead_test_{i}", "name": x.name, "phone": x.phone or "", "email": x.email or "", "website": x.website or "",
                    "contacts": [], "checks": {c: {"state": "verified"} for c in body.checks}, "source": "test"} for i, x in enumerate(body.leads, 1)]
        return {"added": len(results), "skipped": 0, "data": results, "estimate": None}
    est = await estimate(db, len(body.leads), "none", body.checks, with_contact=sum(1 for x in body.leads if len((x.contact_name or "").split()) >= 2))
    if body.estimate_only:
        return {"estimate": est}
    if not est["can_afford"]:
        fail(402, "insufficient_credits", "You do not have enough credits for those checks.", estimate=est, top_up_url=links.fix_url("billing"))
    from app.api.lead_accounts import AccountIn, AccountsIn, save_accounts

    saved = await save_accounts(db, AccountsIn(accounts=[AccountIn(
        name=x.name, website=x.website or "", phone=x.phone or "", email=x.email or "", contact_name=x.contact_name or "",
        contact_title=x.contact_title or "", industry=x.industry or "", region=x.region or "", notes=x.notes or "", source="import")
        for x in body.leads]), "")
    ids = [a["id"] for a in saved["accounts"]]
    if not body.checks:
        return {"added": saved["added"], "skipped": saved["skipped"], "data": saved["accounts"]}
    names = {x.name.strip().lower() for x in body.leads}
    everyone = [a.id for a in (await db.execute(select(LeadAccount))).scalars().all() if (a.name or "").strip().lower() in names]
    o = PublicObject(id=f"lsearch_{uuid.uuid4().hex[:12]}", kind="lead_job", data={
        "status": "running", "stage": "queued", "message": "Starting checks", "estimate": est, "lead_ids": everyone,
        "params": {"mode": "import", "checks": body.checks, "lead_ids": everyone, "contacts": "none"}})
    db.add(o)
    await db.commit()
    task = asyncio.get_running_loop().create_task(_run(org, o.id))
    _TASKS.add(task)
    task.add_done_callback(_TASKS.discard)
    from fastapi.responses import JSONResponse

    return JSONResponse(await job_view(db, o, org, include_results=False) | {"added": saved["added"], "skipped": saved["skipped"]}, status_code=202)


@router.get("")
async def list_leads(request: Request, q: str = "", limit: int = 25, cursor: str = "", db: AsyncSession = Depends(get_db)):
    """Your saved leads, newest first, with any check results."""
    ctx = await authorize(request, db, "leads:search", "leads")
    lim, off = page_args(limit, cursor)
    if is_test(ctx):
        return page_of([], lim, off)
    query = select(LeadAccount).order_by(LeadAccount.created_at.desc())
    if q.strip():
        like = f"%{q.strip()}%"
        query = query.where(LeadAccount.name.ilike(like) | LeadAccount.domain.ilike(like) | LeadAccount.email.ilike(like))
    accs = (await db.execute(query.offset(off).limit(lim + 1))).scalars().all()
    biz_ids = [a.business_record_id for a in accs if a.business_record_id]
    bizs = {b.id: b for b in (await db.execute(select(BusinessRecord).where(BusinessRecord.id.in_(biz_ids)))).scalars().all()} if biz_ids else {}
    return page_of([_lead(a, bizs.get(a.business_record_id), [], None) for a in accs], lim, off)


# ── Lists, contacts for one company, and finding one person's email ─────────────────────────────
class ListBody(BaseModel):
    name: str = Field("", max_length=80)
    ids: List[str] = Field(default_factory=list, description="Saved lead ids to put in the list")


class ListChange(BaseModel):
    name: Optional[str] = Field(None, max_length=80)
    add: List[str] = Field(default_factory=list)
    remove: List[str] = Field(default_factory=list)


class CompanyContactsIn(BaseModel):
    include_web: bool = Field(False, description="Also look on the web for a website and phone. Costs 1 Leads credit, only when something is found.")


class EmailFindIn(BaseModel):
    first_name: str = Field(..., min_length=1, max_length=80)
    last_name: str = Field(..., min_length=1, max_length=80)
    company_name: str = Field("", max_length=200)
    domain: str = Field(..., min_length=3, max_length=200, description="The company's web address, e.g. example.com")


async def _app_call(coro):
    """Run one of the app's own handlers and turn its plain-words refusals into this API's errors."""
    from fastapi import HTTPException

    try:
        return await coro
    except HTTPException as err:
        code = {402: "insufficient_credits", 404: "not_found", 409: "already_exists"}.get(err.status_code, "invalid_request")
        fail(err.status_code if err.status_code in (400, 402, 404, 409, 502, 503) else 422, code, str(err.detail))


@router.get("/lists")
async def lists_get(request: Request, db: AsyncSession = Depends(get_db)):
    """Your lists of saved leads, with the lead ids in each."""
    from app.api.lead_lists import all_lists

    ctx = await authorize(request, db, "leads:search", "leads")
    if is_test(ctx):
        return {"lists": [], "simulated": True}
    return await all_lists(db)


@router.post("/lists", status_code=201)
async def lists_create(body: ListBody, request: Request, db: AsyncSession = Depends(get_db)):
    from app.api.lead_lists import ListIn, create

    ctx = await authorize(request, db, "leads:search", "leads")
    if is_test(ctx):
        return {"list": {"id": "lst_test", "name": body.name, "ids": body.ids}, "simulated": True}
    return await _app_call(create(ListIn(name=body.name, ids=body.ids), request, db))


@router.patch("/lists/{list_id}")
async def lists_change(list_id: str, body: ListChange, request: Request, db: AsyncSession = Depends(get_db)):
    """Rename a list, and add or remove leads."""
    from app.api.lead_lists import ListPatch, change

    ctx = await authorize(request, db, "leads:search", "leads")
    if is_test(ctx):
        return {"list": {"id": list_id, "name": body.name or "", "ids": body.add}, "simulated": True}
    return await _app_call(change(list_id, ListPatch(name=body.name, add=body.add, remove=body.remove), db))


@router.delete("/lists/{list_id}")
async def lists_delete(list_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    """Delete a list. The leads in it stay saved."""
    from app.api.lead_lists import delete

    ctx = await authorize(request, db, "leads:search", "leads")
    if is_test(ctx):
        return {"ok": True, "simulated": True}
    return await _app_call(delete(list_id, db))


@router.post("/companies/{company_id}/contacts")
async def company_contacts_get(company_id: str, body: CompanyContactsIn, request: Request, db: AsyncSession = Depends(get_db)):
    """The people on a company's official record (free), what we hold for it, and, if asked, website and phone found on the web.
    `company_id` is the `id` of a company in search results."""
    from app.api.lead_accounts import ContactsIn, company_contacts

    ctx = await authorize(request, db, "leads:search", "leads")
    if is_test(ctx):
        return {"company": {"id": company_id, "name": "Test Ltd"}, "officers": [], "stored": {}, "web": None, "simulated": True}
    return await _app_call(company_contacts(company_id, ContactsIn(include_web=body.include_web), db))


@router.get("/companies/{company_id}/logo")
async def company_logo_get(company_id: str, request: Request, website: str = "", db: AsyncSession = Depends(get_db)):
    """The company's logo as a small image (`image`, a data: address), read from its own website by our server like the logos in Leads.
    `website` (for example the one its LinkedIn page shows) is used when the record has none. `blocked: true` when the company asked us
    to remove its logo: show no logo from anywhere. Free."""
    import base64

    from app.api.lead_accounts import company_logo
    from app.services import lead_filters, logos

    ctx = await authorize(request, db, "leads:search", "leads")
    if is_test(ctx):
        return {"image": "", "simulated": True}
    res = await _app_call(company_logo(company_id, db))  # also refuses a company outside this person's areas
    b = await _store_company(db, company_id)
    card = lead_filters.card(b)
    own = card["website"] or card["web_website"] or ""
    other = (website or "").strip()[:300]
    for site in (own, other):
        if site and await logos.is_blocked(db, site):
            return {"image": "", "blocked": True}
    got = (res.body, res.media_type) if res.status_code == 200 and res.body else None
    if got is None and other and not own:
        got = await logos.logo_for(other)
    if not got:
        return {"image": ""}
    return {"image": f"data:{got[1]};base64,{base64.b64encode(got[0]).decode()}"}


def site_domain(value: str) -> str:
    """example.com from a web address of any shape (scheme, www, path, port)."""
    v = re.sub(r"^[a-z][a-z0-9+.-]*://", "", (value or "").strip().lower())
    v = re.split(r"[/?#:]", v, maxsplit=1)[0]
    return v[4:] if v.startswith("www.") else v


def _mask(card: Dict[str, Any], gone: set) -> Dict[str, Any]:
    """A restricted value is returned as null with a `restricted: true` marker beside it."""
    if gone:
        card["restricted"] = {f: True for f in sorted(gone)}
        for f in gone:
            card[f] = None
    return card


def _company_card(b: BusinessRecord, saved: Optional[LeadAccount]) -> Dict[str, Any]:
    from app.services import data_policy as DP

    people = [{"name": str(o.get("name") or "")[:120], "role": str(o.get("role") or "")[:80]}
              for o in (b.officers or []) if isinstance(o, dict) and o.get("name")][:5]
    out = {
        "id": b.id, "name": b.name, "registration_number": b.registration_number or "", "domain": b.domain or "", "website": b.website or "",
        "phone": b.phone or "", "email": b.email or "", "address": b.address or "", "industry": b.industry or "", "status": b.status or "",
        "category": b.company_category or "", "size": b.size_band or "", "founded": b.incorporation_date or "",
        "about": (b.description or "")[:280], "people": people,
        "saved": {"id": saved.id, "stage": getattr(saved, "stage", "") or ""} if saved else None,
    }
    return _mask(out, DP.restricted_fields(b))


@router.get("/lookup")
async def company_lookup(request: Request, domain: str = "", name: str = "", number: str = "", loose: int = 0, db: AsyncSession = Depends(get_db)):
    """The company behind a web page: by its web address first, then by name. A name must be the company's whole name (legal ending
    aside) and the company must not have another website; `number` is the UK company number the page shows, tried between the two; `loose=1` (a name typed by hand) also allows names that contain it. Free, from
    what the platform already holds (nothing is searched on the web and no credits are used). `saved` says whether it is already one of
    your leads."""
    from app.services import business_records as BR
    from app.services.site_check import is_listing_host

    ctx = await authorize(request, db, "leads:search", "leads")
    d, n = site_domain(domain), " ".join((name or "").split())[:120]
    if not d and len(n) < 2:
        fail(422, "invalid_request", "Send `domain` (the page's web address) or `name` (at least two letters).")
    if is_test(ctx):
        return {"matches": [], "matched_by": "", "simulated": True}
    rows: List[BusinessRecord] = []
    matched_by = ""
    if d and is_listing_host(d) and not d.endswith((".nhs.uk", ".gov.uk")):  # a social, search or directory site is never the company itself
        if not loose and re.sub(r"[^a-z0-9]", "", n.lower()) in d.split("."):
            n = ""
        d = number = ""
    if d:
        rows = list((await db.execute(select(BusinessRecord).where(BusinessRecord.domain.in_([d, "www." + d]))
                                      .order_by(BusinessRecord.rank_score.desc().nullslast()).limit(3))).scalars().all())
        matched_by = "domain" if rows else ""
    reg = number.strip().upper().zfill(8)
    if not rows and re.fullmatch(r"[A-Z]{2}\d{6}|\d{8}", reg) and reg.strip("0"):
        rows = list((await db.execute(select(BusinessRecord).where(BusinessRecord.registration_number == reg).limit(1))).scalars().all())
        matched_by = "number" if rows else ""
    if not rows and len(n) >= 2:
        try:
            found = await BR.search_filtered(db, {"name_contains": n}, limit=3 if loose else 12, stats=False, broaden=False, apply_policy=False)  # a named-company lookup
            rows = list(found["rows"])
            if not loose:  # "Claude" from a tab title is not THE CLAUDE JESSETT TRUST
                key = BR.company_match_key(n)
                rows = [b for b in rows if BR.company_match_key(b.name) == key and not (d and b.domain and site_domain(b.domain) != d)][:3]
            matched_by = "name" if rows else ""
        except ValueError:
            rows = []
    from app.services import org_rules

    left = await org_rules.excluded_record_ids(db, [b.id for b in rows])  # the exclusion list holds for a lookup too
    rows = [b for b in rows if b.id not in left]
    matched_by = matched_by if rows else ""
    ids = [b.id for b in rows]
    mine = {a.business_record_id: a for a in (await db.execute(select(LeadAccount).where(LeadAccount.business_record_id.in_(ids)))).scalars().all()} if ids else {}
    return {"matches": [_company_card(b, mine.get(b.id)) for b in rows], "matched_by": matched_by}


class SenderIn(BaseModel):
    email: str = Field(..., max_length=200, description="The sender's email address")
    name: str = Field("", max_length=120)


@router.post("/email/sender")
async def email_sender(body: SenderIn, request: Request, db: AsyncSession = Depends(get_db)):
    """Who sent the email open in Gmail, from what you and the platform already hold: their company (by the address's domain; not for
    free mail like gmail.com), your saved lead, the journeys they are in, and whether they opted out. Free."""
    from app.models.models import EmailCampaign, EmailEnrollment
    from app.services import optouts as OO
    from app.services import org_rules
    from app.services.inbound_forms import FREE_EMAIL
    from app.services.site_check import is_listing_host

    ctx = await authorize(request, db, "leads:search", "leads")
    addr = body.email.strip().lower()
    if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", addr):
        fail(422, "invalid_request", "Send `email`: the sender's email address.")
    if is_test(ctx):
        return {"email": addr, "company": None, "saved": None, "journeys": [], "opted_out": False, "simulated": True}
    domain = addr.split("@", 1)[1]
    biz = None
    own_domain = domain not in FREE_EMAIL and (domain.endswith((".nhs.uk", ".gov.uk")) or not is_listing_host(domain))
    if own_domain:
        biz = (await db.execute(select(BusinessRecord).where(BusinessRecord.domain.in_([domain, "www." + domain]))
                                .order_by(BusinessRecord.rank_score.desc().nullslast()).limit(1))).scalars().first()
        if biz is not None and await org_rules.excluded_record_ids(db, [biz.id]):
            biz = None
    saved = (await db.execute(select(LeadAccount).where(LeadAccount.email == addr).limit(1))).scalars().first()
    if saved is None and biz is not None:
        saved = (await db.execute(select(LeadAccount).where(LeadAccount.business_record_id == biz.id).limit(1))).scalars().first()
    if saved is None and own_domain:
        saved = (await db.execute(select(LeadAccount).where(LeadAccount.domain == domain).limit(1))).scalars().first()
    rows = (await db.execute(select(EmailEnrollment, EmailCampaign.name).join(EmailCampaign, EmailCampaign.id == EmailEnrollment.campaign_id)
                             .where(EmailEnrollment.email == addr).order_by(EmailEnrollment.created_at.desc()).limit(5))).all()
    same = saved if saved is not None and biz is not None and saved.business_record_id == biz.id else None
    return {"email": addr, "company": _company_card(biz, same) if biz is not None else None,
            "saved": {"id": saved.id, "name": saved.name, "stage": getattr(saved, "stage", "") or ""} if saved is not None else None,
            "journeys": [{"id": e.campaign_id, "name": n or "", "status": e.status} for e, n in rows],
            "opted_out": bool((await OO.blocked(db, [addr], []))[0])}


class JourneyPeopleIn(BaseModel):
    people: List[Dict[str, Any]] = Field(..., min_length=1, max_length=200, description="Who to add: {email, company, lead_id}. lead_id is a saved lead's id.")
    dry_run: bool = Field(False, description="Show who would be added or kept out, without adding anyone")
    start_at: Optional[datetime] = Field(None, description="Start them on this day and time instead of now (up to 60 days ahead; a running journey only)")


@router.get("/journeys")
async def journeys_get(request: Request, db: AsyncSession = Depends(get_db)):
    """Your journeys (email and call sequences) that are not archived, newest first."""
    from app.services import journeys as J

    ctx = await authorize(request, db, "leads:search", "leads")
    if is_test(ctx):
        return {"journeys": [], "simulated": True}
    rows = await J.list_journeys(db, ctx["org_id"])
    return {"journeys": [{"id": j["id"], "name": j["name"], "status": j["status"], "steps": j["step_count"]} for j in rows if not j.get("archived")]}


@router.post("/journeys/{journey_id}/people")
async def journey_add_people(journey_id: str, body: JourneyPeopleIn, request: Request, db: AsyncSession = Depends(get_db)):
    """Add people to a journey. The journey's own rules apply: bad addresses, people already in it, the do-not-email list and people
    in another running journey are kept out, and each is counted in `skipped`."""
    from app.models.models import EmailCampaign
    from app.services import journeys as J

    ctx = await authorize(request, db, "email:write", "leads")
    if is_test(ctx):
        return {"added": 0, "skipped": {}, "simulated": True, "dry_run": body.dry_run}
    camp = (await db.execute(select(EmailCampaign).where(EmailCampaign.id == journey_id))).scalars().first()
    if camp is None:
        fail(404, "not_found", "That email campaign is not there any more.")
    try:
        start = None
        if body.start_at is not None:
            from datetime import timezone

            start = body.start_at.astimezone(timezone.utc).replace(tzinfo=None) if body.start_at.tzinfo else body.start_at
            if start > datetime.utcnow() + timedelta(days=60):
                fail(422, "invalid_request", "A start can be up to 60 days ahead.")
        out = await J.enrol(db, camp, body.people, ctx["org_id"], dry_run=body.dry_run, start_at=start)
    except J.JourneyError as err:
        fail(422, "invalid_request", str(err))
    if not body.dry_run:
        await db.commit()
    return {**out, "dry_run": body.dry_run}


@router.post("/email-find")
async def email_find(body: EmailFindIn, request: Request, db: AsyncSession = Depends(get_db)):
    """Find one named person's work email at a company. 1 Leads credit when one is found, nothing when not."""
    from app.services.enrichment_waterfall import lookup_person_waterfall

    ctx = await authorize(request, db, "leads:search", "leads")
    if is_test(ctx):
        return {"found": True, "email": f"{body.first_name}.{body.last_name}@{body.domain}".lower(), "verification_status": "verified", "simulated": True}
    result = await lookup_person_waterfall(db=db, org_id=ctx["org_id"], first_name=body.first_name, last_name=body.last_name,
                                           company_name=body.company_name, domain=body.domain, mission_id=None, prospect_id=None)
    if result.get("error") == "insufficient_credits":
        fail(402, "insufficient_credits", result["detail"], top_up_url=links.fix_url("billing"))
    if result.get("error") in ("bad_input", "not_configured"):
        fail(422 if result["error"] == "bad_input" else 503, result["error"], result["detail"])
    return result


class LinkedInPersonIn(BaseModel):
    url: str = Field(..., max_length=400, description="The LinkedIn profile's address (linkedin.com/in/...)")
    name: str = Field("", max_length=300)
    headline: str = Field("", max_length=600)
    title: str = Field("", max_length=400)
    company_name: str = Field("", max_length=400)
    company_linkedin: str = Field("", max_length=400)
    location: str = Field("", max_length=300)


class LinkedInCompanyIn(BaseModel):
    url: str = Field(..., max_length=400, description="The LinkedIn company page's address (linkedin.com/company/...)")
    name: str = Field("", max_length=300)
    website: str = Field("", max_length=400)


def _simulated_person(body: LinkedInPersonIn) -> Dict[str, Any]:
    return {"id": "lp_test", "url": body.url, "name": body.name, "title": body.title, "headline": body.headline, "company_name": body.company_name,
            "location": body.location, "company": None, "email": "", "email_missed": False, "seen_count": 1, "can_find_email": True, "simulated": True}


@router.post("/linkedin/people")
async def linkedin_person(body: LinkedInPersonIn, request: Request, db: AsyncSession = Depends(get_db)):
    """The person on the LinkedIn profile open in the extension: what the page shows is kept in the shared people store, then the person
    is returned as this organisation sees them (company, saved lead, any email it found). Free."""
    from app.services import linkedin_people as LP

    ctx = await authorize(request, db, "leads:search", "leads")
    if is_test(ctx):
        return {"person": _simulated_person(body)}
    try:
        person = await LP.record_read(db, body.model_dump(), ctx["org_id"])
    except LP.LinkedInError as err:
        fail(422, "invalid_request", str(err))
    out = await LP.card(db, person)
    await db.commit()
    if out.get("suppressed"):
        fail(404, "not_found", "This person can't be shown.")
    return {"person": out}


@router.post("/linkedin/people/{person_id}/email")
async def linkedin_person_email(person_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    """The work email of a person from the LinkedIn people store. Free when this organisation already found it; otherwise 1 Leads credit
    when one is found, nothing when not."""
    from app.models.models import LinkedInPerson
    from app.services import linkedin_people as LP

    ctx = await authorize(request, db, "leads:search", "leads")
    if is_test(ctx):
        return {"found": True, "email": "test.person@example.com", "status": "verified", "charged": False, "simulated": True}
    person = (await db.execute(select(LinkedInPerson).where(LinkedInPerson.id == person_id))).scalars().first()
    if person is None or person.suppressed:
        fail(404, "not_found", "That person isn't known any more. Open their profile again.")
    try:
        out = await LP.find_email(db, person, ctx["org_id"])
    except LP.LinkedInError as err:
        fail(422, "invalid_request", str(err))
    if out.get("error") == "insufficient_credits":
        fail(402, "insufficient_credits", out.get("detail") or "Not enough credits.", top_up_url=links.fix_url("billing"))
    if out.get("error") in ("not_configured", "not_in_plan"):
        fail(503 if out["error"] == "not_configured" else 422, out["error"], out.get("detail", ""))
    if out.get("error"):
        fail(422, "invalid_request", out.get("detail") or "The email couldn't be looked for.")
    return out


@router.post("/linkedin/people/{person_id}/phone")
async def linkedin_person_phone(person_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    """A person's direct or mobile number from the licensed business data. The answer arrives a few minutes later (`pending: true`
    until then; ask again or reopen the profile). Free when this organisation already has it; credits only when a number arrives."""
    from app.models.models import LinkedInPerson
    from app.services import linkedin_people as LP

    ctx = await authorize(request, db, "leads:search", "leads")
    if is_test(ctx):
        return {"found": False, "pending": True, "simulated": True}
    person = (await db.execute(select(LinkedInPerson).where(LinkedInPerson.id == person_id))).scalars().first()
    if person is None or person.suppressed:
        fail(404, "not_found", "That person isn't known any more. Open their profile again.")
    try:
        out = await LP.find_phone(db, person, ctx["org_id"], links.public_base().rstrip("/") + "/api/hooks/person-phone")
    except LP.LinkedInError as err:
        fail(422, "invalid_request", str(err))
    if out.get("error") == "insufficient_credits":
        fail(402, "insufficient_credits", out.get("detail") or "Not enough credits.", top_up_url=links.fix_url("billing"))
    return out


async def _person_account(db: AsyncSession, person):
    """The lead to save for a person from the LinkedIn store: their company with them as its contact, or None when the company isn't known."""
    from app.api.lead_accounts import AccountIn
    from app.services import linkedin_people as LP

    seen = await LP.card(db, person)
    company = seen.get("company") or {}
    name = company.get("name") or person.company_name
    if not name:
        return None
    return AccountIn(name=name, website=company.get("website") or "", phone=company.get("phone") or "", email=seen.get("email") or "",
                     contact_name=person.name, contact_title=person.title, industry=company.get("industry") or "", source="linkedin",
                     source_url=person.url, business_record_id=company.get("id") or "", linkedin_url=person.url)


@router.post("/linkedin/people/{person_id}/save")
async def linkedin_person_save(person_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    """Save the person's company as one of your leads, with the person as its contact and their profile address. A company already saved
    keeps what it has; only its blanks are filled."""
    from app.api.lead_accounts import AccountsIn, save_accounts
    from app.models.models import LinkedInPerson

    ctx = await authorize(request, db, "leads:search", "leads")
    if is_test(ctx):
        return {"saved": {"id": "lead_test", "stage": "new"}, "simulated": True}
    person = (await db.execute(select(LinkedInPerson).where(LinkedInPerson.id == person_id))).scalars().first()
    if person is None or person.suppressed:
        fail(404, "not_found", "That person isn't known any more. Open their profile again.")
    item = await _person_account(db, person)
    if item is None:
        fail(422, "invalid_request", "The person's company isn't known, so there is nothing to save it under.")
    out = await save_accounts(db, AccountsIn(accounts=[item]), "")
    row = (out.get("accounts") or [{}])[0]
    return {"saved": {"id": row.get("id", ""), "stage": row.get("stage", "new")}, "added": out.get("added", 0)}


class LinkedInSearchIn(BaseModel):
    url: str = Field("", max_length=1000, description="The LinkedIn search page's address")
    people: List[LinkedInPersonIn] = Field(..., min_length=1, max_length=25, description="The people listed on the page, as shown")


class LinkedInSaveManyIn(BaseModel):
    ids: List[str] = Field(..., min_length=1, max_length=25, description="People from linkedin.search to save")
    list_name: str = Field("", max_length=120, description="Put the saved companies in this list (made if it doesn't exist yet)")


@router.post("/linkedin/search")
async def linkedin_search(body: LinkedInSearchIn, request: Request, db: AsyncSession = Depends(get_db)):
    """The people on a LinkedIn search results page open in the extension: each is kept, and returned with their company when known. Free."""
    from app.services import linkedin_people as LP

    ctx = await authorize(request, db, "leads:search", "leads")
    if is_test(ctx):
        return {"people": [], "simulated": True}
    try:
        people = await LP.record_search(db, [p.model_dump() for p in body.people], ctx["org_id"])
    except LP.LinkedInError as err:
        fail(422, "invalid_request", str(err))
    await db.commit()
    return {"people": people}


@router.post("/linkedin/people/save-many")
async def linkedin_people_save_many(body: LinkedInSaveManyIn, request: Request, db: AsyncSession = Depends(get_db)):
    """Save several people from a LinkedIn search page as leads in one go (their companies, with them as contacts), optionally into a list.
    People whose company isn't known are counted in `no_company` and not saved."""
    from app.api.lead_accounts import AccountsIn, save_accounts
    from app.models.models import LinkedInPerson

    ctx = await authorize(request, db, "leads:search", "leads")
    if is_test(ctx):
        return {"added": 0, "matched": 0, "no_company": 0, "simulated": True}
    people = (await db.execute(select(LinkedInPerson).where(LinkedInPerson.id.in_(body.ids), LinkedInPerson.suppressed.is_(False)))).scalars().all()
    items = [a for a in [await _person_account(db, p) for p in people] if a is not None]
    if not items:
        return {"added": 0, "matched": 0, "no_company": len(people)}
    out = await save_accounts(db, AccountsIn(accounts=items, list_name=" ".join(body.list_name.split())), "")
    return {"added": out.get("added", 0), "matched": out.get("matched", 0), "no_company": len(people) - len(items)}


@router.post("/linkedin/company")
async def linkedin_company(body: LinkedInCompanyIn, request: Request, db: AsyncSession = Depends(get_db)):
    """The company on the LinkedIn company page open in the extension: by its website, then its LinkedIn page, then its name. A match
    that has no LinkedIn page yet keeps this one for everyone. Free. The answer has the same shape as company.lookup."""
    from app.services import contact_points as CP
    from app.services import linkedin_lookup as LI
    from app.services import linkedin_people as LP
    from app.services import org_rules

    ctx = await authorize(request, db, "leads:search", "leads")
    page = LP.company_page(body.url)
    if not page:
        fail(422, "invalid_request", "That isn't a LinkedIn company page address.")
    if is_test(ctx):
        return {"matches": [], "matched_by": "", "simulated": True}
    biz, matched_by = None, ""
    d = site_domain(body.website)
    if d and "linkedin.com" not in d:
        biz = (await db.execute(select(BusinessRecord).where(BusinessRecord.domain.in_([d, "www." + d]))
                                .order_by(BusinessRecord.rank_score.desc().nullslast()).limit(1))).scalars().first()
        matched_by = "domain" if biz else ""
    if biz is None:
        norm = CP.norm("linkedin", page)
        row = (await db.execute(select(CompanyContactPoint.business_record_id).where(CompanyContactPoint.kind == "linkedin",
                                                                                     CompanyContactPoint.norm == norm).limit(1))).first() if norm else None
        if row:
            biz = (await db.execute(select(BusinessRecord).where(BusinessRecord.id == row[0]))).scalars().first()
            matched_by = "linkedin" if biz else ""
    if biz is None and len(LP.clip(body.name, 160)) >= 2:
        biz = await LP._by_name(db, LP.clip(body.name, 160))
        matched_by = "name" if biz else ""
    if biz is None or biz.id in await org_rules.excluded_record_ids(db, [biz.id]):
        return {"matches": [], "matched_by": ""}
    held = ((biz.raw_data or {}).get("linkedin") or {}).get("company") or {}
    if not held.get("url") and page not in (held.get("rejected") or []) and matched_by != "name":
        LI.pasted(biz, "", page)  # a page read by a website or page-address match: kept on the shared record
        await db.commit()
        await CP.sync_safely(db, biz)
    saved = (await db.execute(select(LeadAccount).where(LeadAccount.business_record_id == biz.id))).scalars().first()
    return {"matches": [_company_card(biz, saved)], "matched_by": matched_by}


LINKEDIN_RULES = {
    "version": 1,
    "person": {
        "name": ["main h1", "h1"],
        "headline": ["main .text-body-medium.break-words", "main [data-generated-suggestion-target]", ".pv-text-details__left-panel .text-body-medium"],
        "location": ["main .text-body-small.inline.t-black--light.break-words", ".pv-text-details__left-panel .text-body-small"],
        "company_button": ["main button[aria-label^='Current company']", "main [aria-label^='Current company']"],
        "company_link": ["main a[href*='/company/'][data-field='experience_company_logo']", "main section a[href*='/company/']"],
        "title_from_experience": ["main section [data-view-name='profile-component-entity'] .t-bold span[aria-hidden='true']"],
    },
    "search": {
        "item": ["li.reusable-search__result-container", "[data-view-name='search-entity-result-universal-template']", "main div[data-chameleon-result-urn]"],
        "link": ["a.app-aware-link[href*='/in/']", "a[href*='/in/']"],
        "name": ["span.entity-result__title-text a span[aria-hidden='true']", "a[href*='/in/'] span[aria-hidden='true']"],
        "headline": [".entity-result__primary-subtitle", "div.t-14.t-black.t-normal"],
        "location": [".entity-result__secondary-subtitle", "div.t-14.t-normal:not(.t-black)"],
    },
    "company": {
        "name": ["main h1", "h1"],
        "website": ["a[data-test-id='about-us__website']", "main a[href^='http'][rel*='noopener'][class*='link-without-visited-state']"],
    },
}


class LinkedInTasksIn(BaseModel):
    url: str = Field(..., max_length=500)


class LinkedInTaskDoneIn(BaseModel):
    status: str = Field("done", pattern="^(done|skipped)$")


class LinkedInDraftIn(BaseModel):
    page: Optional[LinkedInPersonIn] = None


class LinkedInMessageIn(BaseModel):
    page: LinkedInPersonIn
    kind: Literal["message", "connect"] = "message"
    goal: str = Field("", max_length=300)


@router.post("/linkedin/tasks")
async def linkedin_tasks(body: LinkedInTasksIn, request: Request, db: AsyncSession = Depends(get_db)):
    """Your open LinkedIn tasks for the profile that is open: what to do there, with any text ready to copy."""
    from app.services import journeys as J
    from app.services import linkedin_people as LP

    ctx = await authorize(request, db, "leads:search", "leads")
    if is_test(ctx):
        return {"tasks": [], "simulated": True}
    return {"tasks": await J.linkedin_tasks_for(db, LP.profile_key(body.url)[0])}


@router.get("/linkedin/tasks/due")
async def linkedin_tasks_due(request: Request, db: AsyncSession = Depends(get_db)):
    """Your open LinkedIn tasks due by the end of today, soonest first (the extension's home)."""
    from datetime import datetime, time as dtime

    from app.services import journeys as J

    ctx = await authorize(request, db, "leads:search", "leads")
    if is_test(ctx):
        return {"tasks": [], "simulated": True}
    return {"tasks": await J.linkedin_tasks_due(db, datetime.combine(datetime.utcnow().date(), dtime.max))}


async def _linkedin_task(db: AsyncSession, task_id: str):
    from app.models.models import JourneyTask

    task = (await db.execute(select(JourneyTask).where(JourneyTask.id == task_id, JourneyTask.kind == "linkedin_task"))).scalars().first()
    if task is None:
        fail(404, "not_found", "That LinkedIn task isn't there any more.")
    return task


@router.post("/linkedin/tasks/{task_id}/done")
async def linkedin_task_done(task_id: str, body: LinkedInTaskDoneIn, request: Request, db: AsyncSession = Depends(get_db)):
    """Mark a LinkedIn task done (or skipped). The person moves on to the next step of their email campaign."""
    from app.services import journeys as J

    ctx = await authorize(request, db, "email:write", "leads")
    if is_test(ctx):
        return {"task": {"id": task_id, "status": body.status}, "simulated": True}
    await _linkedin_task(db, task_id)
    try:
        out = await J.complete_task(db, task_id, body.status, "linkedin")
    except J.JourneyError as err:
        fail(422, "invalid_request", str(err))
    await db.commit()
    return {"task": out}


@router.post("/linkedin/tasks/{task_id}/draft")
async def linkedin_task_draft(task_id: str, body: LinkedInDraftIn, request: Request, db: AsyncSession = Depends(get_db)):
    """AI text for the task (a connection note, a message or a comment idea), saved on the task. You send it yourself on LinkedIn."""
    from app.services import journeys as J

    ctx = await authorize(request, db, "email:write", "leads")
    if is_test(ctx):
        return {"text": "Hello, I work with businesses like yours and would be glad to connect.", "reason": "", "simulated": True}
    await _linkedin_task(db, task_id)
    try:
        out = await J.draft_linkedin(db, ctx, task_id, body.page.model_dump() if body.page else None)
    except J.JourneyError as err:
        fail(422, "invalid_request", str(err))
    await db.commit()
    return out


@router.post("/linkedin/draft")
async def linkedin_draft(body: LinkedInMessageIn, request: Request, db: AsyncSession = Depends(get_db)):
    """AI text for the profile open on LinkedIn, a message or a connection note, from your business profile and what the page shows.
    Nothing is sent: you send it yourself on LinkedIn."""
    from app.api import email_outreach as EO
    from app.services import email_writer as W

    ctx = await authorize(request, db, "email:write", "leads")
    if is_test(ctx):
        return {"text": "Hello, I work with businesses like yours and would be glad to connect.", "reason": "", "simulated": True}
    pg = body.page
    person = {"name": pg.name, "title": pg.title, "headline": pg.headline, "company": pg.company_name, "location": pg.location}
    if not (pg.name or pg.headline):
        fail(422, "invalid_request", "The page doesn't show who this is yet.")
    profile = await EO._profile(db, ctx, need=False)
    await W.spend_allowance(db, ctx["org_id"])
    got = await W.linkedin_note(db, profile, person, body.kind, goal=body.goal.strip())
    await db.commit()
    return {"text": got["text"], "reason": got["reason"]}


@router.get("/linkedin/address")
async def linkedin_address(request: Request, url: str = "", db: AsyncSession = Depends(get_db)):
    """The person or company behind a LinkedIn address, from what is already held: a profile gives the person (when known) and their
    company, a company page gives the company. Free; nothing is fetched from LinkedIn."""
    from app.services import linkedin_people as LP

    ctx = await authorize(request, db, "leads:search", "leads")
    if not (LP.profile_key(url)[0] or LP.company_page(url)):
        fail(422, "invalid_request", "Send `url`: a LinkedIn profile (linkedin.com/in/...) or company page (linkedin.com/company/...).")
    if is_test(ctx):
        return {"kind": "person", "person": None, "business_id": "", "business_name": "", "simulated": True}
    return await LP.by_address(db, url[:500])


@router.get("/linkedin/rules")
async def linkedin_rules(request: Request, db: AsyncSession = Depends(get_db)):
    """Where the extension finds each field on a LinkedIn page: data only (CSS selectors, tried in order), kept here so a LinkedIn
    page change is fixed without a new extension."""
    await authorize(request, db, "leads:search", "leads")
    return LINKEDIN_RULES


async def _record_company(db: AsyncSession, company_id: str, account_id: str):
    from app.services import lead_notes as N

    if not (company_id or account_id):
        fail(422, "invalid_request", "Send `company_id` (a company's id) or `account_id` (your saved lead's id).")
    company = await N.resolve(db, company_id[:64], account_id[:64])
    if not (company.business_ids or company.leads):
        fail(404, "not_found", "That company isn't there any more.")
    return company


def _colleagues(b: Optional[BusinessRecord], seen: List[Any], saved_urls: set) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for p in seen:
        out.append({"id": p.id, "name": p.name, "title": p.title or p.headline or "", "linkedin_url": p.url, "on_record": False,
                    "saved": p.url.rstrip("/").lower() in saved_urls})
    from app.services.linkedin_people import same_full_name

    for o in (b.officers or []) if b is not None else []:
        if not (isinstance(o, dict) and o.get("name") and not o.get("resigned_on")):
            continue
        role = str(o.get("role") or "")[:80]
        twin = next((x for x in out if same_full_name(x["name"], str(o["name"]))), None)
        if twin is not None:  # one person: their LinkedIn row (or first register row) carries every register role
            twin["register_roles"] = [*twin.get("register_roles", []), *([role] if role and role not in twin.get("register_roles", []) else [])]
            twin["on_record"] = True
            continue
        out.append({"id": "", "name": str(o["name"])[:120], "title": role, "linkedin_url": "", "on_record": True, "saved": False,
                    "register_roles": [role] if role else []})
    return out[:25]


class PersonFindIn(BaseModel):
    name: str = Field(..., min_length=2, max_length=200, description="The person's name, as on the official register or as written")
    company_id: str = Field(..., max_length=64, description="The `id` of their company in the company store")


@router.post("/people/find")
async def person_find(body: PersonFindIn, request: Request, db: AsyncSession = Depends(get_db)):
    """Someone at a company, from what Outreach already holds: their card when their LinkedIn profile is known, otherwise a clean
    LinkedIn search (first and last name and the company's main words) to find them with. Free."""
    from app.services import linkedin_people as LP

    ctx = await authorize(request, db, "leads:search", "leads")
    if is_test(ctx):
        return {"person": None, "first_name": "", "last_name": "", "search_url": "", "simulated": True}
    b = await _store_company(db, body.company_id)
    first, last = LP.register_name(body.name)
    known = await LP.find_known(db, body.name, b.id)
    return {"person": await LP.card(db, known) if known else None, "first_name": first, "last_name": last, "company_name": b.name,
            "search_url": LP.linkedin_search_url(first, last, b.name) if first else ""}


@router.get("/record")
async def lead_record(request: Request, company_id: str = "", account_id: str = "", db: AsyncSession = Depends(get_db)):
    """Everything your team holds on one company, for the browser extension: whether it is saved (stage, lists, journeys), its fit
    with your ideal customer, team notes, latest activity, the people known there and the CRMs it can be sent to. Free."""
    from app.api.lead_lists import _caller, all_lists
    from app.api.lead_notes import journeys_of
    from app.core.tenancy import current_org
    from app.models.models import LinkedInPerson
    from app.services import business_records as BR, connections as C, crm_sync as CRM, fit_score as FS, icp as ICP, lead_notes as N

    ctx = await authorize(request, db, "leads:search", "leads")
    if is_test(ctx):
        return {"saved": None, "lists": [], "journeys": [], "fit": None, "record": "", "filled": {}, "notes": [], "activity": [], "colleagues": [], "crm": [], "simulated": True}
    company = await _record_company(db, company_id, account_id)
    biz_id = sorted(company.business_ids)[0] if company.business_ids else ""
    b = await db.get(BusinessRecord, biz_id) if biz_id else None
    lead = company.leads[0] if company.leads else None
    me = await _caller(db)
    lead_ids = {x.id for x in company.leads}
    lists = [{"id": l["id"], "name": l.get("name") or "Untitled list"} for l in (await all_lists(db)).get("lists", []) if lead_ids & set(l.get("ids") or [])]
    journeys = (await journeys_of(db, company))["journeys"]
    fit = None
    if b is not None:
        icp = await ICP.context(db)
        got = FS.fit(b, icp[0], FS.signals(b), FS.contacts_of(b), icp[1]) if icp else None
        fit = {"score": got["score"], "reasons": got.get("reasons", [])[:4]} if got else None
    notes = (await N.notes_for(db, company, me["id"] if me else "", bool(me and me["admin"])))["notes"][:10]
    activity: List[Dict[str, Any]] = []
    for x in company.leads[:3]:
        activity += await C.timeline(db, lead_id=x.id, registry_id=x.registry_id or "", limit=8)
    activity = sorted({a["id"]: a for a in activity}.values(), key=lambda a: a["at"] or "", reverse=True)[:8]
    seen = list((await db.execute(select(LinkedInPerson).where(LinkedInPerson.business_id == biz_id, LinkedInPerson.suppressed.is_(False))
                                  .order_by(LinkedInPerson.last_seen_at.desc()).limit(15))).scalars().all()) if biz_id else []
    crm = [{"provider": c["provider"], "name": c["name"]} for c in await CRM.status(db, current_org()) if c["connected"]]
    urls = [p.url.rstrip("/") for p in seen]
    saved_urls = {u.rstrip("/").lower() for (u,) in (await db.execute(select(LeadAccount.linkedin_url).where(LeadAccount.linkedin_url.in_(urls + [u + "/" for u in urls])))).all() if u} if urls else set()
    from app.models.models import SiteVisit

    visits = list((await db.execute(select(SiteVisit).where(SiteVisit.lead_id.in_(list(lead_ids))).order_by(SiteVisit.at.desc()).limit(5))).scalars().all()) if lead_ids else []
    ver = (lead.verification or {}) if lead else {}
    owner = None
    if lead and lead.owner_id:
        from app.models.models import Operator

        op = await db.get(Operator, lead.owner_id)
        owner = {"id": lead.owner_id, "name": (op.name or op.username) if op else ""}
    return {
        "saved": {"id": lead.id, "name": lead.name, "stage": lead.stage or "new", "email": lead.email or "", "phone": lead.phone or "",
                  "owner": owner, "next_action": lead.next_action or "", "next_action_at": lead.next_action_at.isoformat() + "Z" if lead.next_action_at else None} if lead else None,
        "lists": lists, "journeys": [{"id": j["id"], "name": j["name"], "status": j["person_status"]} for j in journeys],
        "fit": fit, "record": BR.profile_of(b.rank_score) if b is not None else "",
        "filled": BR.filled_parts(b) if b is not None else {},
        "notes": [{k: n[k] for k in ("id", "text", "author_name", "created_at")} for n in notes],
        "activity": [{"kind": a["kind"], "summary": (a["summary"] or "")[:200], "at": a["at"]} for a in activity],
        "colleagues": _colleagues(b, seen, saved_urls), "crm": crm,
        "signals": [{"label": x["label"], "detail": x.get("detail", "")} for x in FS.signals(b)][:5] if b is not None else [],
        "visits": [{"url": v.url, "title": v.title or "", "at": v.at.isoformat() + "Z" if v.at else None} for v in visits],
        "checks": {f: {"state": str((ver.get(f) or {}).get("state") or ""), "note": str((ver.get(f) or {}).get("note") or "")[:160]}
                   for f in ("email", "phone") if isinstance(ver.get(f), dict)},
    }


class RecordNoteIn(BaseModel):
    company_id: str = Field("", max_length=64)
    account_id: str = Field("", max_length=64)
    text: str = Field(..., max_length=2000)


@router.post("/record/notes", status_code=201)
async def lead_record_note(body: RecordNoteIn, request: Request, db: AsyncSession = Depends(get_db)):
    """A team note on the company, shared with everyone in your organisation and shown on its timeline."""
    from app.api.lead_lists import _caller
    from app.api.lead_notes import _on_timeline
    from app.core.tenancy import current_org
    from app.models.models import LeadNote
    from app.services import lead_notes as N

    ctx = await authorize(request, db, "leads:search", "leads")
    try:
        text = N.clean_text(body.text)
    except N.NoteError as err:
        fail(422, "invalid_request", str(err))
    if is_test(ctx):
        return {"note": {"id": "ln_test", "text": text, "author_name": "Test", "created_at": None}, "simulated": True}
    company = await _record_company(db, body.company_id, body.account_id)
    me = await _caller(db)
    row = LeadNote(org_id=current_org(), target_kind="company", person_key="", text=text, author_user_id=me["id"] if me else "",
                   author_name=((me["name"] or me["username"]) if me else "")[:120], **company.key)
    db.add(row)
    await db.flush()
    await _on_timeline(db, company, row, "")
    await db.commit()
    return {"note": {"id": row.id, "text": row.text, "author_name": row.author_name or "You", "created_at": N.iso(row.created_at)}}


class RecordFlagIn(BaseModel):
    account_id: str = Field(..., max_length=64)
    field: Literal["email", "phone"]
    value: str = Field(..., min_length=3, max_length=200)


@router.post("/record/flag")
async def lead_record_flag(body: RecordFlagIn, request: Request, db: AsyncSession = Depends(get_db)):
    """Report a saved lead's email address or phone number as wrong. It is marked as not working (a phone for 30 days, for everyone)
    and the report is kept on the lead's timeline."""
    from app.api.lead_lists import _caller
    from app.services import connection_handlers as H, connections as C

    ctx = await authorize(request, db, "leads:search", "leads")
    if is_test(ctx):
        return {"ok": True, "simulated": True}
    lead = await db.get(LeadAccount, body.account_id)
    if not lead:
        fail(404, "not_found", "Save the lead first, then report its details.")
    value = body.value.strip()
    if body.field == "phone":
        await H.mark_wrong_number(db, lead, value)
    else:
        ver = dict(lead.verification or {})
        if value.lower() == (lead.email or "").strip().lower():
            ver["email"] = {"state": "invalid", "verified": False, "note": "Reported as wrong from the browser extension"}
            lead.verification = ver
    me = await _caller(db)
    who = (me["name"] or me["username"]) if me else "Someone in your team"
    await C.record_event(db, "status", lead_id=lead.id, registry_id=lead.registry_id or "", summary=f"{who} reported the {body.field} {value} as wrong"[:500])
    await db.commit()
    return {"ok": True}


class RecordCrmIn(BaseModel):
    account_id: str = Field(..., max_length=64)
    provider: Literal["salesforce", "hubspot"]


@router.post("/record/crm")
async def lead_record_crm(body: RecordCrmIn, request: Request, db: AsyncSession = Depends(get_db)):
    """Send one saved lead (the company, its contact, deals and recent activity) to your connected CRM. Sent again, it is updated."""
    from app.core.tenancy import current_org
    from app.services import crm_sync as CRM

    ctx = await authorize(request, db, "leads:search", "leads")
    if is_test(ctx):
        return {"sent": {}, "simulated": True}
    if not await db.get(LeadAccount, body.account_id):
        fail(404, "not_found", "Save the lead first, then send it to your CRM.")
    try:
        sent = await CRM.sync(db, current_org(), body.provider, lead_ids=[body.account_id])
    except CRM.CrmError as err:
        fail(400, "invalid_request", str(err))
    await db.commit()
    return {"sent": sent, "crm": CRM.NAMES[body.provider]}


async def _store_company(db: AsyncSession, company_id: str) -> BusinessRecord:
    b = await db.get(BusinessRecord, company_id[:64]) if company_id else None
    if b is None:
        fail(404, "not_found", "That company isn't in the company store.")
    return b


@router.get("/record/news")
async def lead_record_news(request: Request, company_id: str = "", force: int = 0, db: AsyncSession = Depends(get_db)):
    """One recent news line about the company (looked for at most once a week). Looked for by itself only for companies that fit your
    ideal customer well; `force=1` looks for any company when the person asks."""
    from app.services import company_news as CN, fit_score as FS, icp as ICP

    ctx = await authorize(request, db, "leads:search", "leads")
    if is_test(ctx):
        return {"headline": "", "simulated": True}
    b = await _store_company(db, company_id)
    icp = await ICP.context(db)
    got = FS.fit(b, icp[0], FS.signals(b), FS.contacts_of(b), icp[1]) if icp else None
    out = await CN.news_for(db, b, (got or {}).get("score"), force=bool(force))
    await db.commit()
    return {k: out[k] for k in ("headline", "url", "source", "at", "skipped") if out.get(k) is not None}


@router.get("/record/similar")
async def lead_record_similar(request: Request, company_id: str = "", industry: str = "", place: str = "", db: AsyncSession = Depends(get_db)):
    """Up to six companies in the same main trade and area, best records first. A company with no record (seen only on LinkedIn) is
    matched by its industry words and town instead. Free."""
    ctx = await authorize(request, db, "leads:search", "leads")
    if is_test(ctx):
        return {"companies": [], "simulated": True}
    b = await _store_company(db, company_id) if company_id else None
    return {"companies": [{"id": r.id, "name": r.name, "industry": r.industry or "", "address": r.address or "", "website": r.website or r.domain or ""}
                          for r in await _similar_rows(db, b, 6, industry, place)]}


def trade_phrases(industry: str) -> List[str]:
    """LinkedIn's industry as trade searches, most exact first: "Wholesale Building Materials" -> that, then "Building Materials"."""
    words = re.findall(r"[A-Za-z][A-Za-z'&-]+", str(industry or ""))[:6]
    words = [w for w in words if w.lower() not in ("and", "the", "of", "for", "&")]
    return [" ".join(words[i:]) for i in range(len(words)) if len(words) - i >= (2 if len(words) > 1 else 1)][:3]


def town_of(place: str) -> str:
    return str(place or "").split(",")[0].strip()[:60]


async def _similar_rows(db: AsyncSession, b: Optional[BusinessRecord], limit: int, industry: str = "", place: str = "") -> List[BusinessRecord]:
    from app.services import business_records as BR

    own = [b.id] if b is not None else []
    if b is not None and not str(b.sic_codes or "").strip():
        twin = await BR.prefer_register(db, b.name, b, b.postcode or "")  # a web-found copy borrows the register record's trade code
        if twin is not None and twin.id != b.id:
            own.append(twin.id)
            b = twin

    async def search(filters: Dict[str, Any]) -> List[BusinessRecord]:
        try:
            found = await BR.search_filtered(db, filters, limit=limit + 1, exclude_ids=own or None, stats=False, broaden=False)
        except ValueError:
            return []
        return [r for r in found["rows"] if r.id not in own][:limit]

    sic = next((c for c in str(b.sic_codes or "").split("|") if c.strip()), "").strip() if b is not None else ""
    area = re.match(r"[A-Za-z]{1,2}", str(b.postcode or "").strip()) if b is not None else None
    if sic:
        if area:
            rows = await search({"sic_codes": [sic[:5]], "postcode_prefixes": [area.group(0).upper()]})
            if rows:
                return rows
        rows = await search({"sic_codes": [sic[:5]]})
        if rows:
            return rows
    town = town_of(place) or (str(b.region or "").strip()[:60] if b is not None else "")
    for phrase in trade_phrases(industry or (b.industry if b is not None else "")):
        where: List[Dict[str, Any]] = []
        if area:
            where.append({"postcode_prefixes": [area.group(0).upper()]})
        if town:
            where.append({"towns": [town]})
        where.append({})
        for at in where:
            rows = await search({"sector": [phrase], **at})
            if rows:
                return rows
    return []


ROLE_AREAS = {"finance", "financial", "accounts", "operations", "sales", "marketing", "commercial", "people", "hr", "technology", "it", "digital",
              "practice", "office", "production", "engineering", "estates", "property", "procurement", "purchasing", "customer", "growth"}
ROLE_LEVELS = {"director", "head", "manager", "owner", "founder", "partner", "ceo", "cfo", "coo", "cto", "md", "chief", "chair", "chairman",
               "president", "principal", "proprietor", "secretary", "lead"}


def _role_words(title: str) -> tuple:
    words = set(re.findall(r"[a-z]+", str(title or "").lower()))
    return words & ROLE_AREAS, words & ROLE_LEVELS


def _role_match(title: str, areas: set, levels: set) -> int:
    got_areas, got_levels = _role_words(title)
    if areas and not (got_areas & areas):
        return 0
    if not areas and levels and not (got_levels & levels):
        return 0
    return len(got_areas & areas) * 2 + len(got_levels & levels)


@router.get("/record/similar-people")
async def lead_record_similar_people(request: Request, company_id: str = "", title: str = "", industry: str = "", place: str = "",
                                     db: AsyncSession = Depends(get_db)):
    """People in a role like this one (by job title) at similar companies: same main trade and postcode area. Seen on LinkedIn first,
    then officers on the official register. With no title, the directors. Free."""
    from app.models.models import LinkedInPerson

    ctx = await authorize(request, db, "leads:search", "leads")
    if is_test(ctx):
        return {"people": [], "simulated": True}
    b = await _store_company(db, company_id) if company_id else None
    rows = await _similar_rows(db, b, 15, industry, place)
    if not rows:
        return {"people": []}
    by_id = {r.id: r for r in rows}
    bosses = {"director", "owner", "founder", "partner", "md", "ceo"}
    areas, levels = _role_words(title) if title.strip() else (set(), bosses)
    seen = (await db.execute(select(LinkedInPerson).where(LinkedInPerson.business_id.in_(list(by_id)), LinkedInPerson.suppressed.is_(False))
                             .order_by(LinkedInPerson.last_seen_at.desc()).limit(200))).scalars().all()
    urls = [p.url.rstrip("/") for p in seen]
    saved_urls = {u.rstrip("/").lower() for (u,) in (await db.execute(select(LeadAccount.linkedin_url).where(LeadAccount.linkedin_url.in_(urls + [u + "/" for u in urls])))).all() if u} if urls else set()
    found: List[tuple] = []
    for p in seen:
        score = _role_match(p.title or p.headline, areas, levels)
        if score:
            co = by_id[p.business_id]
            found.append((score + 10, {"id": p.id, "name": p.name, "title": p.title or p.headline or "", "company_id": co.id, "company_name": co.name,
                                       "linkedin_url": p.url, "on_record": False, "saved": p.url.rstrip("/").lower() in saved_urls}))
    names = {x[1]["name"].lower() for x in found}
    for co in rows:
        for o in co.officers or []:
            if not (isinstance(o, dict) and o.get("name")) or o.get("resigned_on") or str(o["name"]).lower() in names:
                continue
            score = len(_role_words(str(o.get("role") or ""))[1] & (levels or {"director"}))  # small firms: the directors are who to reach
            if score:
                found.append((score, {"id": "", "name": str(o["name"])[:120], "title": str(o.get("role") or "")[:80], "company_id": co.id,
                                      "company_name": co.name, "linkedin_url": "", "on_record": True, "saved": False}))
    found.sort(key=lambda x: -x[0])
    if not found and title.strip():  # nobody in that role on file nearby: the decision makers at the same companies instead
        out = await lead_record_similar_people(request, company_id, "", industry, place, db)
        return {**out, "role_matched": False}
    return {"people": [x[1] for x in found[:12]], "role_matched": bool(title.strip())}


class RecordCallIn(BaseModel):
    company_id: str = Field("", max_length=64)
    account_id: str = Field("", max_length=64)
    outcome: Literal["no_answer", "voicemail", "interested", "not_now", "wrong_number", "do_not_contact"]
    note: str = Field("", max_length=1000)


@router.post("/record/call", status_code=201)
async def lead_record_call(body: RecordCallIn, request: Request, db: AsyncSession = Depends(get_db)):
    """Log a call you made yourself: what came of it and a note. It shows on the company's activity for the whole team."""
    from app.api.lead_lists import _caller
    from app.core.tenancy import current_org
    from app.models.models import BusinessActivity
    from app.services import connection_handlers as H, connections as C, territory as T

    ctx = await authorize(request, db, "leads:search", "leads")
    if is_test(ctx):
        return {"ok": True, "simulated": True}
    company = await _record_company(db, body.company_id, body.account_id)
    me = await _caller(db)
    who = ((me["name"] or me["username"]) if me else "")[:120]
    words = T.OUTCOMES[body.outcome][0]
    note = body.note.strip()
    if company.business_ids:
        db.add(BusinessActivity(org_id=current_org(), business_id=sorted(company.business_ids)[0], kind="call", note=note, outcome=body.outcome,
                                by_id=me["id"] if me else "", by_name=who, client_id=f"ext_{uuid.uuid4().hex[:16]}"))
    for lead in company.leads[:3]:
        await C.record_event(db, "call", lead_id=lead.id, registry_id=lead.registry_id or "",
                             summary=(f"{who or 'Someone'} logged a call: {words}" + (f". {note}" if note else ""))[:500])
        if body.outcome == "wrong_number" and lead.phone:
            await H.mark_wrong_number(db, lead, lead.phone)
    await db.commit()
    return {"ok": True, "outcome": words}


class RecordFollowUpIn(BaseModel):
    account_id: str = Field(..., max_length=64)
    due_at: datetime
    what: str = Field("Follow up", max_length=200)


@router.post("/record/followup")
async def lead_record_followup(body: RecordFollowUpIn, request: Request, db: AsyncSession = Depends(get_db)):
    """A reminder to follow up with a saved lead on a day and time. It shows as the lead's next action in Outreach."""
    from datetime import timezone

    from app.services import connections as C

    ctx = await authorize(request, db, "leads:search", "leads")
    if is_test(ctx):
        return {"ok": True, "simulated": True}
    lead = await db.get(LeadAccount, body.account_id)
    if not lead:
        fail(404, "not_found", "Save the lead first, then set a reminder.")
    due = body.due_at.astimezone(timezone.utc).replace(tzinfo=None) if body.due_at.tzinfo else body.due_at
    if due > datetime.utcnow() + timedelta(days=366):
        fail(422, "invalid_request", "A reminder can be up to a year ahead.")
    lead.next_action_at, lead.next_action = due, body.what.strip()[:200] or "Follow up"
    if not lead.owner_id:
        from app.core.tenancy import current_actor

        lead.owner_id = current_actor() or ""
    await C.record_event(db, "status", lead_id=lead.id, registry_id=lead.registry_id or "", summary=f"Reminder set: {lead.next_action} on {due:%d %b %Y %H:%M} UTC")
    await db.commit()
    return {"ok": True, "next_action": lead.next_action, "next_action_at": due.isoformat() + "Z"}


async def _team(db: AsyncSession) -> Dict[str, str]:
    from app.models.models import Operator

    rows = (await db.execute(select(Operator).where(Operator.is_active.is_(True)).order_by(Operator.name).limit(200))).scalars().all()
    return {o.id: o.name or o.username for o in rows}


class RecordOwnerIn(BaseModel):
    account_id: str = Field(..., max_length=64)
    owner_id: str = Field("", max_length=64, description="A team member's id, \"me\", or empty for nobody")


@router.post("/record/owner")
async def lead_record_owner(body: RecordOwnerIn, request: Request, db: AsyncSession = Depends(get_db)):
    """Who on the team looks after a saved lead. The team list comes with the answer, to choose from."""
    from app.core.tenancy import current_actor
    from app.services import connections as C

    ctx = await authorize(request, db, "leads:search", "leads")
    if is_test(ctx):
        return {"owner": None, "team": [], "simulated": True}
    lead = await db.get(LeadAccount, body.account_id)
    if not lead:
        fail(404, "not_found", "Save the lead first, then choose who looks after it.")
    team = await _team(db)
    want = current_actor() if body.owner_id == "me" else body.owner_id
    if want and want not in team:
        fail(422, "invalid_request", "That person isn't an active member of your team.")
    if want != (lead.owner_id or ""):
        lead.owner_id = want or ""
        await C.record_event(db, "status", lead_id=lead.id, registry_id=lead.registry_id or "",
                             summary=f"Looked after by {team[want]}" if want else "Nobody looks after it now")
        await db.commit()
    return {"owner": {"id": want, "name": team[want]} if want else None, "team": [{"id": k, "name": v} for k, v in team.items()]}


@router.get("/followups")
async def lead_followups(request: Request, who: Literal["mine", "everyone"] = "mine", when: Literal["overdue", "today", "week", "all"] = "week",
                         db: AsyncSession = Depends(get_db)):
    """Saved leads with a follow-up due: yours or everyone's, overdue, due today, this week or any time. Soonest first, at most 50."""
    from app.core.tenancy import current_actor

    ctx = await authorize(request, db, "leads:search", "leads")
    if is_test(ctx):
        return {"data": [], "simulated": True}
    now = datetime.utcnow()
    end_of_today = now.replace(hour=23, minute=59, second=59)
    q = select(LeadAccount).where(LeadAccount.next_action_at.isnot(None))
    if when == "overdue":
        q = q.where(LeadAccount.next_action_at < now)
    elif when == "today":
        q = q.where(LeadAccount.next_action_at <= end_of_today)
    elif when == "week":
        q = q.where(LeadAccount.next_action_at <= end_of_today + timedelta(days=6))
    me = current_actor()
    if who == "mine" and me:
        q = q.where(LeadAccount.owner_id == me)
    rows = (await db.execute(q.order_by(LeadAccount.next_action_at).limit(50))).scalars().all()
    team = await _team(db) if rows else {}
    return {"data": [{"account_id": r.id, "name": r.name, "next_action": r.next_action or "Follow up", "due_at": r.next_action_at.isoformat() + "Z",
                      "overdue": r.next_action_at < now, "owner": team.get(r.owner_id or "", "")} for r in rows]}


@router.post("/followups/{account_id}/done")
async def lead_followup_done(account_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    """Marks a lead's follow-up as done: it leaves the list and the lead's timeline says so."""
    from app.services import connections as C

    ctx = await authorize(request, db, "leads:search", "leads")
    if is_test(ctx):
        return {"ok": True, "simulated": True}
    lead = await db.get(LeadAccount, account_id[:64])
    if not lead:
        fail(404, "not_found", "That lead isn't saved.")
    if lead.next_action_at is not None:
        what = lead.next_action or "Follow up"
        lead.next_action_at, lead.next_action = None, ""
        await C.record_event(db, "status", lead_id=lead.id, registry_id=lead.registry_id or "", summary=f"Done: {what}"[:200])
        await db.commit()
    return {"ok": True}


class RecordDealIn(BaseModel):
    account_id: str = Field(..., max_length=64)
    name: str = Field("", max_length=160)
    value: float = Field(0, ge=0)
    stage: Literal["interested", "meeting", "won", "lost"] = "interested"
    close_date: Optional[str] = Field(None, max_length=10, description="YYYY-MM-DD")


@router.post("/record/deal", status_code=201)
async def lead_record_deal(body: RecordDealIn, request: Request, db: AsyncSession = Depends(get_db)):
    """Open a deal for a saved lead: a name, value, stage and expected close date. It shows under Leads > Deals."""
    from app.core.tenancy import current_actor
    from app.services import deals as D

    ctx = await authorize(request, db, "leads:search", "leads")
    if is_test(ctx):
        return {"deal": {"id": "deal_test", "name": body.name}, "simulated": True}
    if not await db.get(LeadAccount, body.account_id):
        fail(404, "not_found", "Save the lead first, then open a deal.")
    try:
        d = await D.create(db, lead_id=body.account_id, name=body.name, value=body.value, stage=body.stage, close_date=body.close_date,
                           owner_id=current_actor() or "")
    except D.DealError as err:
        fail(422, "invalid_request", str(err))
    await db.commit()
    return {"deal": D.out(d)}


@router.get("/record/kit")
async def lead_record_kit(request: Request, account_id: str = "", db: AsyncSession = Depends(get_db)):
    """What helps you write an email: your saved email templates, your booking link (for this lead when one is given) and the CRMs
    a sent email can be logged to."""
    from app.core.tenancy import current_org
    from app.models.models import EmailTemplate
    from app.public_api import book_page

    ctx = await authorize(request, db, "leads:search", "leads")
    if is_test(ctx):
        return {"templates": [], "booking_link": "", "crm": [], "simulated": True}
    from app.services import crm_sync as CRM

    rows = (await db.execute(select(EmailTemplate).order_by(EmailTemplate.updated_at.desc()).limit(50))).scalars().all()
    lead = await db.get(LeadAccount, account_id[:64]) if account_id else None
    crm = [{"provider": c["provider"], "name": c["name"]} for c in await CRM.status(db, current_org()) if c["connected"]] if lead else []
    return {"templates": [{"id": t.id, "name": t.name, "subject": t.subject or "", "body": (t.body_text or "")[:10000]} for t in rows],
            "booking_link": book_page.booking_url(current_org(), lead_id=lead.id if lead else ""), "crm": crm}
