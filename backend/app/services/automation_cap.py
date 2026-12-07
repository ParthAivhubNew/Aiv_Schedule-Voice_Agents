"""The most credits that automation (the assistants' plans, and later Workflows) may spend for one organisation in one UK calendar day.

Only automated spending is counted: a person pressing a button on a screen is not limited by this. The cap never goes above the wallet,
which is checked separately. An admin sets it; until then the default applies. The day's total is kept in one settings document per
organisation and changed under a row lock, so two runs can never both spend the last of the day's room.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, Optional
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenancy import current_org
from app.services import credits as credit

DEFAULT_CAP = 1000
MAX_CAP = 100000
UK = ZoneInfo("Europe/London")


def _key() -> str:
    return f"automation_cap:{current_org()}"


def today() -> str:
    return datetime.now(UK).strftime("%Y-%m-%d")


async def _lock(db: AsyncSession) -> None:
    from app.models.models import AppSetting

    q = select(AppSetting.id).where(AppSetting.id == _key()).with_for_update()
    if (await db.execute(q)).first() is None:
        db.add(AppSetting(id=_key(), data={}))
        await db.flush()
        await db.execute(q)


def _read(doc: Dict[str, Any]) -> Dict[str, Any]:
    cap = doc.get("cap")
    cap = DEFAULT_CAP if not isinstance(cap, int) or cap < 0 else min(cap, MAX_CAP)
    used = int(doc.get("used") or 0) if doc.get("day") == today() else 0  # a new day starts at zero
    return {"cap": cap, "used": used, "left": max(cap - used, 0), "day": today()}


async def status(db: AsyncSession) -> Dict[str, Any]:
    return _read(await credit._get_doc(db, _key()))


async def set_cap(db: AsyncSession, cap: int) -> Dict[str, Any]:
    if cap < 0 or cap > MAX_CAP:
        raise ValueError(f"The daily limit must be between 0 and {MAX_CAP} credits.")
    await _lock(db)
    doc = await credit._get_doc(db, _key())
    doc["cap"] = int(cap)
    await credit._put_doc(db, _key(), doc)
    await db.commit()
    return _read(doc)


async def take(db: AsyncSession, credits: int) -> Optional[Dict[str, Any]]:
    """Count `credits` against today. Returns the new status, or None (nothing counted) when that would go over the cap. Commits."""
    credits = max(int(credits), 0)
    await _lock(db)
    doc = await credit._get_doc(db, _key())
    now = _read(doc)
    if credits > now["left"]:
        await db.commit()  # releases the lock; nothing was counted. (Not a rollback: a workflow run may be half written in this session.)
        return None
    doc.update({"day": now["day"], "used": now["used"] + credits})
    await credit._put_doc(db, _key(), doc)
    await db.commit()
    return _read(doc)


async def give_back(db: AsyncSession, credits: int) -> None:
    """A step that was counted but did not run (or cost less than it was counted for) hands the difference back. Commits."""
    credits = max(int(credits), 0)
    if not credits:
        return
    await _lock(db)
    doc = await credit._get_doc(db, _key())
    if doc.get("day") == today():
        doc["used"] = max(int(doc.get("used") or 0) - credits, 0)
        await credit._put_doc(db, _key(), doc)
    await db.commit()
