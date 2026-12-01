"""Which imported companies have ended (plan 16, step 1.4): after a list is imported, every row is checked in the background, free.

- A row with a company number (its own, or the number of the register record it was matched to) is asked of Companies House itself, a batch at
  a time and paced to the register's limit. Our own copy is weeks old and holds almost no dissolved companies, so it is not trusted for this.
- A row the register did not answer for, linked to a record whose stored status has ended, is marked from our records instead, and says so.
- A row that a check already looked at (any verdict) is left alone: a person's own check, or the live answer at save, always wins.

An ended row gets the same verdict a full "Check & improve" gives ("problem"), so the existing screens show it as ended and the sends, journeys
and call lists leave it out. Nothing is charged: Companies House and our own records are free.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from typing import Any, Dict, List

from sqlalchemy import select

from app.core.tenancy import org_scope

logger = logging.getLogger("ended_check")

MAX_IDS = 20_000  # one import's rows; a bigger file is checked up to here
CHUNK = 40  # numbers asked of the register at a time (company_check.live_status)
CHUNK_SECONDS = 40.0  # 40 numbers at the register's pace take about 22 seconds
_TASKS: set = set()


def _mark(row: Any, reason: str, source: str) -> None:
    row.verification = {"verdict": "problem", "reasons": [reason], "source": source, "checked_at": datetime.utcnow().isoformat() + "Z",
                        "pending_registry": False}


async def check(db, ids: List[str]) -> Dict[str, int]:
    """Marks the ended companies among these saved companies. {checked, ended, live, records}. Commits after each batch."""
    from app.models.models import BusinessRecord, LeadAccount
    from app.services import company_check as cc
    from app.services import normalise

    out = {"checked": 0, "ended": 0, "live": 0, "records": 0}
    ids = list(dict.fromkeys(i for i in ids if i))[:MAX_IDS]
    for start in range(0, len(ids), CHUNK):
        rows = (await db.execute(select(LeadAccount).where(LeadAccount.id.in_(ids[start:start + CHUNK])))).scalars().all()
        rows = [r for r in rows if not (r.verification or {}).get("verdict")]  # already checked: left as it is
        if not rows:
            continue
        linked = {r.business_record_id for r in rows if r.business_record_id}
        records = {b.id: b for b in (await db.execute(select(BusinessRecord).where(BusinessRecord.id.in_(linked)))).scalars().all()} if linked else {}
        number_of = {}
        for r in rows:
            rec = records.get(r.business_record_id or "")
            number = normalise.company_number(r.registration_number) or normalise.company_number(getattr(rec, "registration_number", "") if rec else "")
            if number:
                number_of[r.id] = number
        try:
            live = await cc.live_status(list(number_of.values()), limit=CHUNK, seconds=CHUNK_SECONDS) if number_of else {}
        except Exception as err:  # the register can't be reached: our records still answer, and a later check can try again
            logger.warning("[ended_check] live status failed: %s", err)
            live = {}
        for r in rows:
            out["checked"] += 1
            answer = live.get(number_of.get(r.id, ""))
            rec = records.get(r.business_record_id or "")
            if answer and cc.is_ended(answer.get("status")):
                _mark(r, f"Company register: {answer['status']} (checked live)", "live_registry")
                out["ended"] += 1
                out["live"] += 1
            elif not answer and rec is not None and cc.is_ended(rec.status):
                _mark(r, f"Company register: {rec.status} (from our records, not checked live)", "records")
                out["ended"] += 1
                out["records"] += 1
        await db.commit()
    return out


async def _run(org: str, ids: List[str]) -> None:
    from app.database import AsyncSessionLocal

    try:
        with org_scope(org):
            async with AsyncSessionLocal() as db:
                got = await check(db, ids)
        logger.info("[ended_check] %s: %s", org, got)
    except Exception as err:
        logger.warning("[ended_check] %s failed: %s: %s", org, type(err).__name__, err)


def start(org: str, ids: List[str]) -> int:
    """Starts the check in the background and says how many rows it will look at."""
    ids = list(dict.fromkeys(i for i in ids if i))[:MAX_IDS]
    if ids:
        task = asyncio.create_task(_run(org, ids))
        _TASKS.add(task)
        task.add_done_callback(_TASKS.discard)
    return len(ids)
