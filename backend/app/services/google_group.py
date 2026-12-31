"""D-22: businesses Google knows in the searched place that no register here lists. Read live for the screen only: nothing is stored, cached,
counted in the results or exported (rule L-1)."""
from __future__ import annotations

import logging
import re
from typing import Any, Dict, List, Optional, Tuple

import httpx
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import BusinessRecord as B
from app.models.models import CompanyTradingName
from app.services import data_access as DA
from app.services import exclusion_categories, optouts, org_rules, places, search_synonyms, site_check

logger = logging.getLogger("google_group")

NOTE = ("Shown live from Google. These are not matched to a register we hold. They are not saved, not counted in the results and can't be downloaded. "
        "Phone numbers here have not been checked against TPS.")
ONE_PLACE = "Search in one town or area to see what Google lists there."
NEEDS_TRADE = "Google can't search by industry code. Add a trade, such as garages, then try again."
RULES = "Your organisation's rules only allow businesses that can be checked on a register, so Google's list is not available."
COMPANIES_ONLY = "This search is for registered companies only, so Google's list is not available."
_FIELDS = ("places.displayName,places.formattedAddress,places.location,places.internationalPhoneNumber,places.websiteUri,"
           "places.businessStatus,places.googleMapsUri")
_POSTCODE = re.compile(r"\b([A-Z]{1,2}[0-9][A-Z0-9]?)\s?([0-9][A-Z]{2})\b")


class Refused(ValueError):
    """This search can't be put to Google; the message says why."""


def place_of(f: Dict[str, Any]) -> places.Place:
    named = f.get("areas") or f.get("towns") or []
    if len(named) != 1:
        raise Refused(ONE_PLACE)
    found = places.find(named[0]) or next(iter(places.choices(named[0])), None)
    if found is None:
        raise Refused(ONE_PLACE)
    return found


def looked_for(f: Dict[str, Any]) -> str:
    """The trade in words, as a person would type it into Google."""
    codes = {str(c) for c in f.get("sic_codes") or []}
    typed = [*(f.get("sector") or []), *(f.get("keyword") or [])]
    trades = [search_synonyms.LABELS.get(g, g).lower() for g, (_w, sics) in search_synonyms.GROUPS.items() if sics and set(sics) <= codes]
    # The trade's everyday name before a register's own label: Google reads "restaurants" better than "Restaurant/Cafe/Canteen".
    words = typed or trades[:2] or list(f.get("industry_types") or []) or ([f["name_contains"]] if f.get("name_contains") else [])
    if not words and codes:
        raise Refused(NEEDS_TRADE)
    trade = " or ".join(words[:3]) or "businesses"
    special = str(f.get("speciality") or "").strip()  # a kind no register records ("Indian vegetarian"): Google is asked for it by name
    return (f"{special} {trade}" if special else trade)[:120]


def check_rules(f: Dict[str, Any], policy: Any) -> None:
    """Google gives no company number, status or industry code, so rules that need one can't be applied to its rows."""
    if f.get("legal_form") == "company" or f.get("company_types") or f.get("company_category"):
        raise Refused(COMPANIES_ONLY)
    if policy.geo_none or policy._levels_on:
        raise Refused(RULES)
    out = [r for r in policy.org_rules if r.get("mode") == "exclude"]
    if any(r["kind"] in ("ch_number_only", "status_only") for r in out):
        raise Refused(RULES)
    if any(r["kind"] == "sic" and str(c).startswith(str(r["value"])) for r in out for c in f.get("sic_codes") or []):
        raise Refused(RULES)


def _left_out(name: str, postcode: str, f: Dict[str, Any], policy: Any) -> bool:
    if org_rules.record_reasons(B(name=name), policy.org_rules):
        return True
    words = [w for item in f.get("exclude_items") or [] for w in exclusion_categories.expand(item)[0]] + list(f.get("not_keyword") or [])
    for r in policy.org_rules:
        if r.get("mode") != "exclude":
            continue
        if r["kind"] == "category":
            words += exclusion_categories.expand(str(r["value"]))[0]
        if r["kind"] == "postcode" and DA._in_district(postcode, str(r["value"]).upper()):
            return True
    return any(re.search(r"\b" + org_rules._fragment(w.lower()) + r"\b", name.lower()) for w in words if w)


async def _held(db: AsyncSession, postcodes: List[str]) -> Dict[str, List[str]]:
    """The names, trading names included, of every business already held at these postcodes."""
    from app.services import business_records as BR

    await BR._check_trading_index(db)
    await BR._custom_plans(db)
    here = B.postcode.in_(postcodes)
    if BR._TRADING_IX[1] is not False:
        here = or_(here, B.trading_postcode.in_(postcodes))
    out: Dict[str, List[str]] = {}
    at: Dict[str, List[str]] = {}
    for i, name, registered, trades in (await db.execute(select(B.id, B.name, B.postcode, B.trading_postcode).where(here))).all():
        at[i] = [p for p in (registered, trades) if p]
        for p in at[i]:
            out.setdefault(p, []).append(name or "")
    T = CompanyTradingName
    for i, name in (await db.execute(select(T.business_record_id, T.name).where(T.business_record_id.in_(select(B.id).where(here))))).all():
        for p in at.get(i, []):
            out.setdefault(p, []).append(name)
    return out


async def ask_google(text: str, place: places.Place) -> Tuple[Optional[List[Dict[str, Any]]], str]:
    """(places, outcome); None when Google did not answer."""
    from app.services.enrichment_service import Answer, _google_failure, call_provider

    west, south, east, north = places.bounds(place)
    body = {"textQuery": text, "regionCode": "GB", "pageSize": 20,
            "locationRestriction": {"rectangle": {"low": {"latitude": south, "longitude": west}, "high": {"latitude": north, "longitude": east}}}}

    async def ask(client: httpx.AsyncClient, key: str) -> Answer:
        resp = await client.post("https://places.googleapis.com/v1/places:searchText", headers={"X-Goog-Api-Key": key, "X-Goog-FieldMask": _FIELDS}, json=body)
        if resp.status_code != 200:
            logger.warning(f"[google_group] refused ({resp.status_code}): {resp.text[:300]}")  # Google's own reason: a key that is restricted, or an API not switched on
            return Answer(outcome=_google_failure(resp.status_code), status=resp.status_code)
        found = resp.json().get("places") or []
        return Answer(found, outcome="found" if found else "none", status=200)

    res = await call_provider("google_places", "text_search", ask, feature="google_view", looked_for=text, timeout=10.0)
    if res.outcome not in ("found", "none"):
        return None, res.outcome
    return res.data or [], res.outcome


async def rows(db: AsyncSession, f: Dict[str, Any], place: places.Place, policy: Any, found: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    lock = policy.geo_districts or policy.locked_districts
    keep: List[Dict[str, Any]] = []
    for p in found:
        name, address = (p.get("displayName") or {}).get("text") or "", p.get("formattedAddress") or ""
        at, code = p.get("location") or {}, _POSTCODE.search(address.upper())
        if not name or not code or p.get("businessStatus") == "CLOSED_PERMANENTLY" or at.get("latitude") is None or at.get("longitude") is None:
            continue
        postcode = f"{code.group(1)} {code.group(2)}"
        if not places.holds(place, at["latitude"], at["longitude"]):
            continue
        if any(ds and not any(DA._in_district(postcode, d) for d in ds) for ds in (lock, policy.user_districts)):
            continue
        if _left_out(name, postcode, f, policy):
            continue
        keep.append({"name": name, "address": address, "postcode": postcode, "phone": p.get("internationalPhoneNumber") or "",
                     "website": p.get("websiteUri") or "", "maps_url": p.get("googleMapsUri") or ""})
    if not keep:
        return []
    held = await _held(db, sorted({r["postcode"] for r in keep}))
    known = lambda r: any(site_check.same_business(n, r["name"]) for n in held.get(r["postcode"], []))
    if f.get("speciality"):
        # Asked for a kind the register does not record: a place already held is still an answer, so it is shown and marked instead of hidden.
        keep = [{**r, "on_register": True} if known(r) else r for r in keep]
    else:
        keep = [r for r in keep if not known(r)]
    _, opted_out = await optouts.blocked(db, [], [r["phone"] for r in keep if r["phone"]])
    return [r for r in keep if not r["phone"] or optouts.phone_key(r["phone"]) not in opted_out]
