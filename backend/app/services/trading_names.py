"""D-22: the names a business trades under. The ICO register lists them beside the registered name, so "Maple Dental Clinic" finds Marah Limited.
Kept in a small table of their own: a search reads its index, never the full register rows."""
from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List

from sqlalchemy import delete, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import BusinessRecord, CompanyTradingName

FIELDS = {"ds_ico": "Trading_names"}  # source -> the column of its own file
MOST = 40
_T_A = re.compile(r"^\s*(?:t\s?/\s?a|trading as)\b[\s:.\-]*", re.I)


def norm(name: Any) -> str:
    return re.sub(r"[\W_]+", "", str(name or "").lower())[:200]


def split(value: Any, registered: str = "") -> List[str]:
    """"Finlux|Servis|" -> both names. The registered name itself is left out."""
    from app.services.business_records import company_match_key

    own = {norm(registered), company_match_key(registered)}
    out: Dict[str, str] = {}
    for part in re.split(r"[|\r\n]+", str(value or "")):
        name = re.sub(r"\s+", " ", _T_A.sub("", part)).strip(" ,;")[:200]
        if len(norm(name)) >= 2 and "@" not in name and norm(name) not in own and company_match_key(name) not in own:
            out.setdefault(norm(name), name)
    return list(out.values())[:MOST]


async def replace(db: AsyncSession, source: str, by_id: Dict[str, List[str]]) -> int:
    """Sets the trading names `source` lists for these companies. Names it no longer lists are dropped."""
    from sqlalchemy.dialects.postgresql import insert

    T = CompanyTradingName
    if not by_id:
        return 0
    rows = [{"business_record_id": i, "norm": norm(n), "name": n, "source": source} for i, names in by_id.items() for n in names]
    gone = delete(T).where(T.source == source, T.business_record_id.in_(list(by_id)))
    if rows:
        gone = gone.where(tuple_(T.business_record_id, T.norm).notin_([(r["business_record_id"], r["norm"]) for r in rows]))
    await db.execute(gone)
    for i in range(0, len(rows), 2000):
        stmt = insert(T).values(rows[i:i + 2000])
        await db.execute(stmt.on_conflict_do_update(index_elements=["business_record_id", "norm"], set_={"name": stmt.excluded.name}))
    return len(rows)


async def add_batch(db: AsyncSession, source: str, listed: Dict[str, List[str]]) -> int:
    """`listed`: identity hash -> the trading names of the rows a bulk load just wrote."""
    if not listed:
        return 0
    found = (await db.execute(select(BusinessRecord.identity_hash, BusinessRecord.id).where(BusinessRecord.identity_hash.in_(list(listed))))).all()
    return await replace(db, source, {i: listed[h] for h, i in found})


async def attach(db: AsyncSession, cards: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Adds `trading_names` to the companies on a page."""
    ids = [c["id"] for c in cards if c.get("id")]
    if not ids:
        return cards
    T = CompanyTradingName
    names: Dict[str, List[str]] = {}
    for i, n in (await db.execute(select(T.business_record_id, T.name).where(T.business_record_id.in_(ids)).order_by(T.name))).all():
        names.setdefault(i, []).append(n)
    for c in cards:
        c["trading_names"] = names.get(c.get("id"), [])
    return cards


def matched(card: Dict[str, Any], words: Iterable[str]) -> str:
    """The trading name that holds one of the searched words, when the registered name does not; else ""."""
    low = [w for w in (str(x).strip().lower() for x in words) if w]
    if any(w in str(card.get("name") or "").lower() for w in low):
        return ""
    return next((n for n in card.get("trading_names") or [] if any(w in n.lower() for w in low)), "")
