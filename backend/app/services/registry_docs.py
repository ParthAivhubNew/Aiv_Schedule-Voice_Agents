"""Full registry API replies per company (the registry_docs table): save, read, and the on-demand full read when a company is opened."""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Any, Dict, Optional

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import BusinessRecord, RegistryDoc

logger = logging.getLogger("registry_docs")

FRESH_DAYS = 30


async def save(db: AsyncSession, company_number: str, docs: Dict[str, Dict[str, Any]], source_id: str = "") -> int:
    now = datetime.utcnow()
    rows = [{"company_number": company_number, "kind": kind, "payload": d.get("json"), "http_status": int(d.get("status") or 200),
             "source_id": source_id, "fetched_at": now} for kind, d in (docs or {}).items() if isinstance(d, dict)]
    if not rows:
        return 0
    stmt = insert(RegistryDoc).values(rows)
    stmt = stmt.on_conflict_do_update(index_elements=["company_number", "kind"],
                                      set_={c: stmt.excluded[c] for c in ("payload", "http_status", "source_id", "fetched_at")})
    await db.execute(stmt)
    return len(rows)


async def load(db: AsyncSession, company_number: str) -> Dict[str, Dict[str, Any]]:
    rows = (await db.execute(select(RegistryDoc).where(RegistryDoc.company_number == company_number))).scalars().all()
    return {r.kind: {"status": r.http_status, "json": r.payload, "fetched_at": r.fetched_at} for r in rows}


def is_fresh(read_at: Optional[datetime]) -> bool:
    return bool(read_at) and datetime.utcnow() - read_at < timedelta(days=FRESH_DAYS)


async def read_extras(db: AsyncSession, number: str, source, docs: Dict[str, Dict[str, Any]]) -> bool:
    """Read filing history, plus charges and insolvency when the profile says there are any, save them, and stamp the company
    (when the profile was read too). Returns whether it read."""
    from app.services import data_source_connector as connector

    try:
        got = await connector.fetch_registry(source, number, connector.extra_kinds((docs.get("profile") or {}).get("json")))
    except connector.ConnectorError as err:
        logger.warning(f"[registry_docs] extras for {number} not read: {err}")
        return False
    await save(db, number, got, source_id=source.id)
    if "profile" in docs:
        await db.execute(update(BusinessRecord).where(BusinessRecord.registration_number == number).values(registry_read_at=datetime.utcnow()))
    return True


def read_extras_later(biz, source, docs: Dict[str, Dict[str, Any]]) -> bool:
    """After an on-demand lookup saved profile/officers/owners, the extras are read in the background so the page never waits on them.
    Skipped when a full read is under FRESH_DAYS old. Returns whether a read was started."""
    number = biz.registration_number
    if not _later_on or not number or is_fresh(getattr(biz, "registry_read_at", None)) or number in _running:
        return False
    src = SimpleNamespace(**{k: getattr(source, k, None) for k in ("id", "name", "kind", "base_url", "auth_type", "api_key", "config")})

    async def run() -> None:
        from app.database import AsyncSessionLocal

        try:
            async with AsyncSessionLocal() as s:
                if await read_extras(s, number, src, docs):
                    await s.commit()
        except Exception as err:
            logger.warning(f"[registry_docs] background extras for {number} failed: {err}")
        finally:
            _running.discard(number)

    try:
        task = asyncio.get_running_loop().create_task(run())
    except RuntimeError:
        return False
    _running.add(number)
    _pending.add(task)
    task.add_done_callback(_pending.discard)
    return True


_running: set = set()
_pending: set = set()
_later_on = True  # tests switch this off (tests/conftest.py), like the other background writes
