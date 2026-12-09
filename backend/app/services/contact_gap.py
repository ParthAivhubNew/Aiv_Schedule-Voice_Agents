"""AI-7: when a search that asks for a phone and/or an email finds nobody, say what IS held and what could be looked up, without spending anything."""
from __future__ import annotations

import math
from typing import Any, Dict, Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.services import business_records as BR

CONTACT_KEYS = ("has_phone", "has_email", "has_email_or_phone")


def wants_contact(filters: Dict[str, Any]) -> bool:
    return any(filters.get(k) for k in CONTACT_KEYS)


async def contact_gap(db: AsyncSession, filters: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """None when the search asks for no contact. Otherwise counts, on the rest of the search, who holds a phone, an email, both, and who could be looked up,
    with the sentence to show and the one free change that would give a list ("remove": the filters to drop)."""
    if not wants_contact(filters):
        return None
    rest = {k: v for k, v in filters.items() if k not in CONTACT_KEYS}
    conds = BR._filter_conditions(BR.normalize_filters(rest))
    B = BR.BusinessRecord
    has_phone = func.coalesce(B.phone, "") != ""
    has_email = func.coalesce(B.email, "") != ""
    row = (await db.execute(select(
        func.count(),
        func.count().filter(has_phone & has_email),
        func.count().filter(has_phone),
        func.count().filter(has_email),
    ).select_from(B).where(*conds))).one()
    base, both, phone, email = (int(x or 0) for x in row)
    asked_phone, asked_email = bool(filters.get("has_phone")), bool(filters.get("has_email"))
    if filters.get("has_email_or_phone") and not (asked_phone or asked_email):
        held = phone + email - both
        missing = base - held
    elif asked_phone and asked_email:
        held, missing = both, base - both
    elif asked_phone:
        held, missing = phone, base - phone
    else:
        held, missing = email, base - email
    from app.services import credits

    rate = float(((await credits.rates(db)).get("lead_lookup") or {}).get("credits", 5))
    price = int(math.ceil(missing * rate))
    parts = []
    if asked_phone and asked_email:
        parts.append(f"{both:,} have both")
    elif filters.get("has_email_or_phone") and not (asked_phone or asked_email):
        parts.append(f"{held:,} have a phone or an email")
    if asked_phone and asked_email:
        parts += [f"{phone:,} have a phone we hold", f"{email:,} have an email we hold"]
    elif asked_phone:
        parts.append(f"{phone:,} have a phone we hold")
    elif asked_email:
        parts.append(f"{email:,} have an email we hold")
    if missing:
        parts.append(f"{missing:,} could be looked up for about {price:,} credits")
    remove: list = []
    label = ""
    if asked_phone and asked_email:
        if phone and phone >= email:
            remove, label = ["has_email"], f"Show the {phone:,} with a phone"
        elif email:
            remove, label = ["has_phone"], f"Show the {email:,} with an email"
    elif base and not held:
        remove, label = list(k for k in CONTACT_KEYS if filters.get(k)), f"Show the {base:,} without that filter"
    return {"base": base, "both": both, "phone": phone, "email": email, "missing": missing, "credits": price, "held": held,
            "text": f"Nobody has everything asked for: {' · '.join(parts)}." if parts else "", "remove": remove, "offer": label}
