"""What research adds beyond contact details: reasons to get in touch and a first line, written from what was found."""
from __future__ import annotations

import logging
from typing import Any, Dict, List

from sqlalchemy import select

logger = logging.getLogger(__name__)

_SYSTEM = (
    "You help a UK salesperson open a conversation with a business. Use ONLY the facts given about the business; never invent "
    "numbers, customers, awards or news. Write in plain British English. Each talking point is one short sentence (under 25 words) "
    "that links a fact about the business to why it might want to talk now. The opener is one friendly first line for a call or "
    "email (under 30 words) that mentions one real fact. If the seller's business is given, tie the points to what it sells; if not, "
    "keep them general. Never mention prices, AI or where the facts came from."
)
_SCHEMA = {
    "type": "object",
    "properties": {
        "points": {"type": "array", "items": {"type": "string"}, "maxItems": 3},
        "opener": {"type": "string"},
    },
    "required": ["points", "opener"],
}


async def seller_line(db) -> str:
    """What the person's own business sells, from its company profile and services. Empty when it is not filled in."""
    from app.models.models import CompanyProfile, Service

    try:
        cp = (await db.execute(select(CompanyProfile).where(CompanyProfile.id == "default"))).scalars().first()
        services = list((await db.execute(select(Service))).scalars().all())[:6]
    except Exception as err:
        logger.debug("seller profile unreadable: %s", err)
        return ""
    bits = [f"Company: {cp.name}" if cp is not None and (cp.name or "").strip() else "",
            f"What they sell: {cp.pitch}" if cp is not None and (getattr(cp, "pitch", "") or "").strip() else "",
            "Services: " + "; ".join(f"{s.name}: {s.desc}" for s in services) if services else ""]
    return "\n".join(b for b in bits if b)


def site_words(site: Dict[str, Any]) -> List[str]:
    out = []
    if site.get("software"):
        out.append("Uses " + ", ".join(site["software"]))
    if site.get("mtd"):
        out.append("Mentions Making Tax Digital")
    if site.get("hiring"):
        out.append("Hiring")
    if site.get("bcorp"):
        out.append("Says it is a certified B Corp")
    if site.get("team_size"):
        out.append(f"Team of about {site['team_size']}")
    return out


async def talking_points(db, *, name: str, overview: str, site: Dict[str, Any], industry: str = "", region: str = "") -> Dict[str, Any]:
    """{points: [up to 3], opener} from the summary and website signals; empty when there is nothing real to go on."""
    facts = [f"Business: {name}", f"Industry: {industry}" if industry else "", f"Area: {region}" if region else "",
             f"What it does: {overview}" if overview else "", *("Its website: " + w for w in site_words(site or {}))]
    facts = [f for f in facts if f]
    if not overview and not site_words(site or {}):
        return {}
    seller = await seller_line(db)
    from app.services import llm_gateway

    text = "About the business to contact:\n" + "\n".join(facts) + ("\n\nThe seller's own business:\n" + seller if seller else "")
    try:
        got = await llm_gateway.extract_structured(system_prompt=_SYSTEM, user_text=text, schema=_SCHEMA, tool_name="talking_points",
                                                   db=db, scope="leadgen", max_tokens=400)
    except Exception as err:
        logger.debug("talking points failed for %s: %s", name, err)
        return {}
    points = [str(p).strip()[:240] for p in (got or {}).get("points") or [] if str(p).strip()][:3]
    opener = str((got or {}).get("opener") or "").strip()[:300]
    return {"points": points, "opener": opener} if points or opener else {}
