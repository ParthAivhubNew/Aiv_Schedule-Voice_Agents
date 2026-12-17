"""Deals: one fixed pipeline on the lead stages (interested, meeting, won, lost). A booked meeting opens a deal by itself; winning or losing a
deal moves the company's stage too, so the two never disagree. Reports are worked out from the deals alone."""
from __future__ import annotations

import logging
import uuid
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import Deal, LeadAccount

logger = logging.getLogger(__name__)

STAGES = [("interested", "Interested"), ("meeting", "Meeting booked"), ("won", "Won"), ("lost", "Lost")]
STAGE_IDS = [s for s, _ in STAGES]
CLOSED = ("won", "lost")
MAX_VALUE = 1_000_000_000


class DealError(ValueError):
    pass


def out(d: Deal, company: str = "") -> Dict[str, Any]:
    return {"id": d.id, "lead_id": d.lead_id, "company": company, "name": d.name, "value": d.value or 0, "currency": d.currency or "GBP",
            "stage": d.stage, "close_date": d.close_date.isoformat() if d.close_date else None, "source": d.source,
            "created_at": d.created_at.isoformat() + "Z" if d.created_at else None, "closed_at": d.closed_at.isoformat() + "Z" if d.closed_at else None}


def _value(v: Any) -> float:
    try:
        n = float(v or 0)
    except (TypeError, ValueError):
        raise DealError("The value must be a number.")
    if n < 0 or n > MAX_VALUE:
        raise DealError("The value must be between 0 and 1,000,000,000.")
    return round(n, 2)


def _date(v: Any) -> Optional[date]:
    if not v:
        return None
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        raise DealError("The close date must look like 2027-03-31.")


async def _sync_stage(db: AsyncSession, d: Deal) -> None:
    lead = await db.get(LeadAccount, d.lead_id)
    if lead is not None and d.stage in ("meeting", "won", "lost") and lead.stage not in ("do_not_contact",):
        lead.stage = d.stage


async def create(db: AsyncSession, *, lead_id: str, name: str = "", value: Any = 0, stage: str = "interested", close_date: Any = None,
                 source: str = "manual", meeting_id: str = "", owner_id: str = "") -> Deal:
    lead = await db.get(LeadAccount, lead_id)
    if lead is None:
        raise DealError("That company isn't in your leads.")
    if stage not in STAGE_IDS:
        raise DealError("That stage isn't on the pipeline.")
    now = datetime.utcnow()
    d = Deal(id=f"dl_{uuid.uuid4().hex[:14]}", lead_id=lead_id, name=(name or lead.name or "Deal").strip()[:160], value=_value(value), stage=stage,
             close_date=_date(close_date), source=source, meeting_id=meeting_id, owner_id=owner_id, created_at=now, updated_at=now,
             closed_at=now if stage in CLOSED else None)
    db.add(d)
    await _sync_stage(db, d)
    await db.flush()
    return d


async def update(db: AsyncSession, deal_id: str, changes: Dict[str, Any]) -> Deal:
    d = await db.get(Deal, deal_id)
    if d is None:
        raise DealError("That deal isn't there any more.")
    if "stage" in changes and changes["stage"] is not None:
        if changes["stage"] not in STAGE_IDS:
            raise DealError("That stage isn't on the pipeline.")
        if changes["stage"] != d.stage:
            d.stage = changes["stage"]
            d.closed_at = datetime.utcnow() if d.stage in CLOSED else None
            await _sync_stage(db, d)
    if changes.get("name") is not None:
        d.name = str(changes["name"]).strip()[:160] or d.name
    if changes.get("value") is not None:
        d.value = _value(changes["value"])
    if "close_date" in changes:
        d.close_date = _date(changes["close_date"])
    d.updated_at = datetime.utcnow()
    await db.flush()
    return d


async def listing(db: AsyncSession, stage: str = "", limit: int = 500) -> List[Dict[str, Any]]:
    q = select(Deal, LeadAccount.name).join(LeadAccount, LeadAccount.id == Deal.lead_id, isouter=True).order_by(Deal.updated_at.desc())
    if stage:
        q = q.where(Deal.stage == stage)
    return [out(d, n or "") for d, n in (await db.execute(q.limit(max(1, min(limit, 2000))))).all()]


async def from_meeting(db: AsyncSession, meeting: Dict[str, Any]) -> Optional[Deal]:
    """A booked meeting opens a deal for its company, unless that company already has an open deal (then it moves to Meeting booked)."""
    lead_id = str(meeting.get("lead_id") or "")
    if not lead_id or await db.get(LeadAccount, lead_id) is None:
        return None
    open_deal = (await db.execute(select(Deal).where(Deal.lead_id == lead_id, Deal.stage.notin_(CLOSED)).limit(1))).scalars().first()
    if open_deal is not None:
        if open_deal.stage == "interested":
            return await update(db, open_deal.id, {"stage": "meeting"})
        return open_deal
    return await create(db, lead_id=lead_id, stage="meeting", source="meeting", meeting_id=str(meeting.get("id") or ""))


async def on_meeting_booked(org_id: str, event: str, data: Dict[str, Any]) -> None:
    from app.database import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        if await from_meeting(db, data.get("meeting") or {}) is not None:
            await db.commit()


def register() -> None:
    from app.services import connections as C

    C.subscribe("meeting.booked", on_meeting_booked)


async def report(db: AsyncSession, days: int = 90) -> Dict[str, Any]:
    """The pipeline now (count and value per stage), and over the last `days`: deals won and lost, their value, the win rate, the average
    days to win, and where won deals came from."""
    deals = (await db.execute(select(Deal))).scalars().all()
    since = datetime.utcnow() - timedelta(days=max(1, min(days, 730)))
    stages = {s: {"stage": s, "label": label, "count": 0, "value": 0.0} for s, label in STAGES}
    for d in deals:
        stages[d.stage]["count"] += 1
        stages[d.stage]["value"] += d.value or 0
    closed = [d for d in deals if d.stage in CLOSED and d.closed_at and d.closed_at >= since]
    won = [d for d in closed if d.stage == "won"]
    by_source: Dict[str, Dict[str, Any]] = {}
    for d in won:
        s = by_source.setdefault(d.source or "manual", {"source": d.source or "manual", "count": 0, "value": 0.0})
        s["count"] += 1
        s["value"] += d.value or 0
    days_to_win = [(d.closed_at - d.created_at).days for d in won if d.created_at]
    return {
        "pipeline": [{**v, "value": round(v["value"], 2)} for v in stages.values()],
        "open_value": round(sum(v["value"] for k, v in stages.items() if k not in CLOSED), 2),
        "days": days, "won": len(won), "lost": len(closed) - len(won), "won_value": round(sum(d.value or 0 for d in won), 2),
        "win_rate": round(100 * len(won) / len(closed)) if closed else None,
        "avg_days_to_win": round(sum(days_to_win) / len(days_to_win)) if days_to_win else None,
        "won_by_source": sorted(by_source.values(), key=lambda x: -x["value"]),
    }
