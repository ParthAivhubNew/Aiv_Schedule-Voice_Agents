"""F-4: every row shows a town. A company with a postcode but no town gets one from the postcode: the ONS Postcode Directory's local authority
when it is loaded, else the town most companies in the same postcode district carry. The row says it was worked out, never presenting it as filed."""
from __future__ import annotations

import re
from typing import Any, Dict, List

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession


def _district(postcode: str) -> str:
    return str(postcode or "").strip().upper().split(" ")[0]


async def fill(db: AsyncSession, cards: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Fills `region` on cards that have a postcode and no town; marks them `region_derived`. Two small queries at most, for the rows that need it."""
    from app.models.models import BusinessRecord as B
    from app.models.models import PostcodeLookup as PL

    need = [c for c in cards if not str(c.get("region") or "").strip() and str(c.get("postcode") or "").strip()]
    if not need:
        return cards
    by_pc = {}
    codes = list({str(c["postcode"]).strip().upper() for c in need})
    try:
        for pc, la in (await db.execute(select(PL.postcode, PL.local_authority).where(PL.postcode.in_(codes)))).all():
            if la:
                by_pc[pc] = la
        districts = sorted({_district(c["postcode"]) for c in need if re.fullmatch(r"[A-Z]{1,2}\d[A-Z\d]?", _district(c["postcode"]))})
        by_district: Dict[str, str] = {}
        if districts:
            od = func.split_part(B.postcode, " ", 1).label("od")
            rows = (await db.execute(select(od, B.region, func.count())
                                     .where(or_(*[B.postcode.like(d + " %") for d in districts]), B.region.isnot(None), B.region != "")
                                     .group_by(od, B.region))).all()
            best: Dict[str, int] = {}
            for d, region, n in rows:
                if int(n) > best.get(d, 0):
                    best[d], by_district[d] = int(n), region
    except Exception as err:
        import logging

        logging.getLogger(__name__).warning("town fill skipped: %s", err)
        await db.rollback()
        return cards
    for c in need:
        pc = str(c["postcode"]).strip().upper()
        town = by_pc.get(pc) or by_district.get(_district(pc)) or ""
        if town:
            c["region"] = town.title() if town.isupper() and len(town) > 3 else town
            c["region_derived"] = True
    return cards
