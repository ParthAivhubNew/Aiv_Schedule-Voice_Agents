"""Check companies: validate a saved list against our records, the company registers and the web.

Start it from Saved Accounts with some rows ticked, or with Select all. The cost is shown first
(the most it could be); the run goes on in the background and the page follows its progress.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import Text, cast, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.models import LeadAccount
from app.services import check_picks, company_check_job as job

router = APIRouter(prefix="/leads/checks", tags=["Leads"])

MAX_COMPANIES = 5000


class CheckIn(BaseModel):
    ids: List[str] = []
    all: bool = False  # every saved company (Select all), whatever page it is on
    pending_only: bool = False  # only companies whose register check is still pending
    include_email: bool = False
    include_web: bool = False  # also run the live web search for companies not researched yet
    include_web_all: bool = False  # Enrich contact: search the web again for companies already researched too
    sources: Optional[List[str]] = None  # the data sources ticked in the box (ids from GET /sources); None = every source that is on
    include_social: bool = False  # also look for the LinkedIn, Facebook, X and Instagram pages (2 credits for each page found)
    include_phone: bool = True  # ask the phone network whether each number is real (1 credit per 5 numbers)
    # Source ids to ask even where the run would skip them (our records already know the company, the email on file matches, searched
    # or screened recently). Each must also be ticked in `sources`; any other id is ignored. Plan 17, A2.
    force: Optional[List[str]] = None


async def _accounts(db: AsyncSession, body: CheckIn) -> List[LeadAccount]:
    if not body.all and not body.ids:
        raise HTTPException(status_code=400, detail="Pick at least one company to check.")
    q = select(LeadAccount).order_by(LeadAccount.created_at.desc())
    if not body.all:
        q = q.where(LeadAccount.id.in_(body.ids))
    rows = list((await db.execute(q)).scalars().all())
    if body.pending_only:
        rows = [a for a in rows if (a.verification or {}).get("pending_registry")]
    if len(rows) > MAX_COMPANIES:
        raise HTTPException(status_code=400, detail=f"Check at most {MAX_COMPANIES} companies at a time.")
    return rows


@router.get("/sources")
async def data_sources(db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    """The data sources behind each step of a check, and whether each is switched on for this organisation. Read only."""
    from app.core.tenancy import current_org
    from app.services import connector_catalog as CC

    return await CC.enrich_sources(db, current_org())


@router.post("/estimate")
async def estimate(body: CheckIn, db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    """What a check would cost at most, and which checks can run right now. Charges nothing."""
    return await job.estimate(db, await _accounts(db, body), body.include_email, body.include_web, body.include_phone, body.include_social, body.include_web_all, body.sources, body.force)


@router.post("")
async def start_check(body: CheckIn, db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    started = await job.start(db, await _accounts(db, body), body.include_email, body.include_web, body.include_phone, body.include_social, body.include_web_all, body.sources, body.force)
    if started.get("error"):
        raise HTTPException(status_code=402 if "credits" in started["error"].lower() else 409, detail=started["error"])
    return started


@router.post("/account/{account_id}")
async def check_one(account_id: str, db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    """Check one company and wait for the answer: its register status, website, email and phone (each number is
    asked of the phone network). Used by Improve this company, so one button leaves the company fully checked."""
    import asyncio

    from app.api.lead_accounts import _out, _registry_for, _screened

    row = (await db.execute(select(LeadAccount).where(LeadAccount.id == account_id))).scalars().first()
    if not row:
        raise HTTPException(status_code=404, detail="That account is not in your saved accounts.")
    from app.services import data_access as DA

    await DA.guard_account(db, row)
    started = await job.start(db, [row], True, False, True)
    if started.get("error"):
        raise HTTPException(status_code=402 if "credits" in started["error"].lower() else 409, detail=started["error"])
    task = job._TASKS.get(started["job"]["job_id"])
    if task:
        try:
            await asyncio.wait_for(asyncio.shield(task), timeout=90)
        except asyncio.TimeoutError:
            pass  # still running: the list picks up the result when it lands
    await db.refresh(row)
    return await _screened(db, _out(row, await _registry_for(db, account_id)))


class AcceptIn(BaseModel):
    ids: List[str]
    fields: List[str] = []  # empty = every open fix


@router.post("/fixes/accept")
async def accept_fixes(body: AcceptIn, db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    """Apply the fixes a check suggested, for one company or many (Accept all fixes on a list)."""
    from app.services import check_fixes

    if not body.ids:
        raise HTTPException(status_code=400, detail="Pick at least one company.")
    rows = (await db.execute(select(LeadAccount).where(LeadAccount.id.in_(body.ids[:MAX_COMPANIES])))).scalars().all()
    applied = sum(check_fixes.accept(a, body.fields) for a in rows)
    await db.commit()
    return {"applied": applied}


class PickIn(BaseModel):
    field: str
    value: str = ""
    skip: bool = False
    none: bool = False  # none of the options is theirs: the question is closed and nothing is saved


@router.get("/picks")
async def list_picks(db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    """Every company where a check found several options and is waiting for the person to choose."""
    rows = (await db.execute(select(LeadAccount).where(cast(LeadAccount.verification, Text).like('%"pick"%')))).scalars().all()
    cards = check_picks.as_cards(rows)
    return {"picks": cards, "count": len(cards)}


class BestIn(BaseModel):
    job_id: str = ""  # only the picks this check left; empty = every open pick
    ids: List[str] = []  # only these companies; empty = all


# Declared before /picks/{account_id} so "best" is not read as a company id.
@router.post("/picks/best")
async def accept_best(body: BestIn, db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    """Accept all best guesses: save the top option of every open pick."""
    q = select(LeadAccount).where(cast(LeadAccount.verification, Text).like('%"pick"%'))
    if body.ids:
        q = q.where(LeadAccount.id.in_(body.ids[:MAX_COMPANIES]))
    rows = (await db.execute(q)).scalars().all()
    chosen = []
    for acc in rows:
        if body.job_id and (acc.verification or {}).get("job_id") != body.job_id:
            continue
        chosen += [{"account_id": acc.id, "field": f, "value": v} for f, v in check_picks.choose_best(acc)]
    await db.commit()
    return {"accepted": len(chosen), "chosen": chosen}


@router.post("/picks/{account_id}")
async def answer_pick(account_id: str, body: PickIn, db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    acc = (await db.execute(select(LeadAccount).where(LeadAccount.id == account_id))).scalars().first()
    if not acc or body.field not in check_picks.FIELDS:
        raise HTTPException(status_code=404, detail="That company or field isn't here any more.")
    from app.services import data_access as DA

    await DA.guard_account(db, acc)
    try:
        if body.skip:
            check_picks.skip(acc, body.field)
            chosen = ""
        elif body.none:
            check_picks.none_of_these(acc, body.field)
            chosen = ""
        else:
            chosen = check_picks.choose(acc, body.field, body.value)
    except check_picks.PickError as err:
        raise HTTPException(status_code=409, detail=str(err))
    await db.commit()
    from app.api.lead_accounts import forget_pages, saved_card

    forget_pages()
    return {"ok": True, "chosen": chosen, "company_id": acc.business_record_id or "", "company": await saved_card(db, acc.business_record_id)}


@router.get("/latest")
async def latest() -> Dict[str, Any]:
    found = await job.latest_job() or None
    return {"job": found, "locked_ids": sorted(await job.locked_ids()) if found and found.get("status") == "running" else []}


@router.get("/{job_id}")
async def progress(job_id: str) -> Dict[str, Any]:
    doc = await job.get_job(job_id)
    if not doc:
        raise HTTPException(status_code=404, detail="That check isn't in your history.")
    return {"job": doc}


@router.post("/{job_id}/pause")
async def pause(job_id: str) -> Dict[str, Any]:
    doc = await job.set_paused(job_id, True)
    if not doc:
        raise HTTPException(status_code=404, detail="That check isn't in your history.")
    return {"job": doc}


@router.post("/{job_id}/resume")
async def resume(job_id: str) -> Dict[str, Any]:
    doc = await job.set_paused(job_id, False)
    if not doc:
        raise HTTPException(status_code=404, detail="That check isn't in your history.")
    return {"job": doc}


@router.post("/{job_id}/cancel")
async def cancel(job_id: str) -> Dict[str, Any]:
    doc = await job.request_cancel(job_id)
    if not doc:
        raise HTTPException(status_code=404, detail="That check isn't in your history.")
    return {"job": doc}
