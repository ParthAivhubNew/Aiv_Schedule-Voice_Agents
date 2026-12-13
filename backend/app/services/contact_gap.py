"""AI-7: when a search that asks for a phone and/or an email finds nobody, say what IS held and offer the one free change that gives a list.

The companies are counted through business_records.matching, the same path the list itself uses (the organisation's own rules, the
"contacted in the last 90 days" exclusion, the widening to side activities), so "Show the 402" always shows 402. It once counted the bare
filters instead and offered numbers the list could not show (tester, 13 Dec).

No total price is quoted: "402 could be looked up for about 2,010 credits" read as a bill. Looking contacts up is the person's own choice,
one company at a time or the ones they pick, so the sentence gives the price per company."""
from __future__ import annotations

from typing import Any, Dict, Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.services import business_records as BR

CONTACT_KEYS = ("has_phone", "has_email", "has_email_or_phone")
COUNT_SECONDS = 8  # a figure that takes longer than this is left out: the empty list says enough on its own
NAMES = {"has_email_or_phone": "Has phone or email", "has_phone": "Has phone", "has_email": "Has email"}


def wants_contact(filters: Dict[str, Any]) -> bool:
    return any(filters.get(k) for k in CONTACT_KEYS)


def _companies(n: int) -> str:
    return f"{n:,} {'company' if n == 1 else 'companies'}"


async def _counts(db: AsyncSession, rest: Dict[str, Any]) -> Optional[tuple]:
    """(all, both, with a phone, with an email) of the companies the rest of the search means, or None if counting took too long."""
    B = BR.BusinessRecord
    has_phone = func.coalesce(B.phone, "") != ""
    has_email = func.coalesce(B.email, "") != ""
    rows: Dict[int, tuple] = {}

    async def count(db_: AsyncSession, where) -> int:
        row = (await db_.execute(select(func.count(), func.count().filter(has_phone & has_email), func.count().filter(has_phone),
                                        func.count().filter(has_email)).select_from(B).where(where))).one()
        rows[id(where)] = tuple(int(x or 0) for x in row)
        return rows[id(where)][0]

    async def work():
        where, _n, _broadened = await BR.matching(db, rest, count=count)
        return rows.get(id(where))

    got, ok = await BR._within(db, COUNT_SECONDS, work)
    return got if ok else None


async def contact_gap(db: AsyncSession, filters: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """None when the search asks for no contact, or when the rest of the search finds nobody either (the empty list says that). Otherwise the
    counts, the sentence to show and the one free change that would give a list ("remove": the filters to drop, "offer": the button)."""
    if not wants_contact(filters):
        return None
    rest = BR.normalize_filters({k: v for k, v in filters.items() if k not in CONTACT_KEYS})
    got = await _counts(db, rest)
    if not got:
        return None
    base, both, phone, email = got
    if not base:
        return None
    asked_phone, asked_email = bool(filters.get("has_phone")), bool(filters.get("has_email"))
    either = bool(filters.get("has_email_or_phone")) and not (asked_phone or asked_email)
    from app.services import credits

    rate = float(((await credits.rates(db)).get("lead_lookup") or {}).get("credits", 5))
    each = f"{rate:g} credit{'' if rate == 1 else 's'} a company"
    if asked_phone and asked_email:
        held = both
        text = (f"None of the {_companies(base)} that match the rest of your search has both a phone and an email on file: "
                f"{phone:,} {'has' if phone == 1 else 'have'} a phone, {email:,} {'has' if email == 1 else 'have'} an email.")
        if phone and phone >= email:
            remove, offer = ["has_email"], f"Show the {phone:,} with a phone"
        elif email:
            remove, offer = ["has_phone"], f"Show the {email:,} with an email"
        else:
            remove, offer = ["has_phone", "has_email"], f"Show all {base:,}"
    else:
        key = "has_email_or_phone" if either else ("has_phone" if asked_phone else "has_email")
        held = (phone + email - both) if either else (phone if asked_phone else email)
        what = "a phone or an email" if either else ("a phone" if asked_phone else "an email")
        text = f"None of the {_companies(base)} that match the rest of your search has {what} on file yet."
        remove, offer = [k for k in CONTACT_KEYS if filters.get(k)], f"Show the {base:,} without “{NAMES[key]}”"
        if held:  # the list and this count disagree (data changed in between): say nothing rather than something wrong
            return None
    text += f" Get contacts can look up the ones you pick ({each})."
    asked = "both" if asked_phone and asked_email else ("either" if either else ("phone" if asked_phone else "email"))
    return {"base": base, "both": both, "phone": phone, "email": email, "held": held, "credits_each": rate, "asked": asked,
            "text": text, "remove": remove, "offer": offer}
