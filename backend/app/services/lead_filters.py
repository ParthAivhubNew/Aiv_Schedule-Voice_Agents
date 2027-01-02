"""Turns what a user types in the Find Leads chat into the same structured filters the filter
panel uses, so the chat and the panel are one search, not two. The model only ever fills in the
filter shape (see business_records.normalize_filters, which drops anything else); the companies
that come back are always read from the company store, never written by the model.
"""
from __future__ import annotations

import logging
import re
from typing import Any, Dict, List, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.services import business_records, llm_gateway, number_limits

logger = logging.getLogger("lead_filters")

_SCHEMA = {
    "type": "object",
    "properties": {
        "action": {"type": "string", "enum": ["search", "remove", "chat"],
                   "description": "'search' = find companies, or change/narrow the current search. 'remove' = drop "
                                  "named companies from the current results. 'chat' = anything else (advice, a "
                                  "question, small talk) -- no search should run."},
        "keyword": {"type": "array", "items": {"type": "string"},
                    "description": "Only carry over the current 'keyword' filter unchanged; never set it yourself."},
        "sector": {"type": "array", "items": {"type": "string"},
                   "description": "The trade the person asked for, ALWAYS set when they named one: the trade word AND its "
                                  "close synonyms as they appear in an official industry (SIC) description, e.g. accountants -> "
                                  "['accountants', 'accounting', 'bookkeeping']; cafes -> ['cafe', 'coffee shop']. Lower-case. "
                                  "Do not add a different trade unless asked (for example, do not add 'restaurant' when asked for 'cafes'). "
                                  "It matches companies whose MAIN activity (or name) is the trade."},
        "include_secondary_activity": {"type": "boolean",
                                       "description": "Only if the person asks to include companies that do the trade as a side "
                                                      "activity (a second SIC code), not just as their main business."},
        "sic_codes": {"type": "array", "items": {"type": "string"}, "description": "Only if the user gave SIC codes."},
        "towns": {"type": "array", "items": {"type": "string"},
                  "description": "Every UK place the person named, each on its own: towns, cities, and areas or villages too ('Langley, Slough' -> "
                                 "['Langley', 'Slough']). Never leave a smaller place out. "
                                 "Expand a region only if the user named one (e.g. 'Greater Manchester')."},
        "postcode_prefixes": {"type": "array", "items": {"type": "string"}, "description": "e.g. EC1, M1, SW"},
        "local_authorities": {"type": "array", "items": {"type": "string"}, "description": "a council or local authority the person named, exactly as the council is called, e.g. Cherwell, Oxford, Westminster. Not a county. "
                                                                                       "Companies are filed by town, not by council: ALWAYS also put the council's main towns in towns "
                                                                                       "(Cherwell -> Banbury, Bicester, Kidlington; West Oxfordshire -> Witney, Carterton, Chipping Norton)."},
        "near_place": {"type": "object", "properties": {"place": {"type": "string"}, "miles": {"type": "number"}},
                       "description": "A distance search: 'within 10 miles of Banbury', 'near Witney', 'around OX16'. place = the town, postcode district or postcode exactly as said; "
                                      "miles = the number said, or 10 if none. Then leave towns and postcode_prefixes empty for that place."},
        "status": {"type": "string", "description": "Leave empty for Active. 'any' only if the user asks to include "
                                                     "closed/dissolved companies."},
        "company_category": {"type": "string", "description": "e.g. 'Private Limited Company', 'PLC', 'LLP'"},
        "size_bands": {"type": "array", "items": {"type": "string", "enum": ["micro", "small", "medium_large", "dormant"]},
                       "description": "From the company's filed accounts. 'small business' -> micro+small."},
        "min_age_years": {"type": "number", "description": "'established', 'for 10+ years' -> 10"},
        "max_age_years": {"type": "number", "description": "'new', 'startups', 'recently founded' -> 2"},
        "employees_min": {"type": "integer", "description": "Fewest employees, from the filed accounts: '20 employees and over' -> 20, 'more than 10 employees' -> 11. Never a size band."},
        "employees_max": {"type": "integer", "description": "Most employees: 'under 50 staff' -> 49, 'up to 10 employees' -> 10."},
        "include_no_employees": {"type": "boolean", "description": "True only if the person asks to include companies with no employee figure."},
        "include_contacted": {"type": "boolean", "description": "True only if the person asks to include companies they already contacted or have in a campaign (left out by default)."},
        "contacted_days": {"type": "integer", "description": "How many days back 'already contacted' looks; 90 unless the person names another number."},
        "include_holding": {"type": "boolean", "description": "True only if the person asks to include head offices, holding companies, dormant companies or residents' management companies (all left out by default)."},
        "name_contains": {"type": "string"},
        "speciality": {"type": "string",
                       "description": "A kind, cuisine or style of the trade that no company register records, in the person's own words with "
                                      "spelling corrected: 'Indian vegetarian' (restaurants), 'vegan' (cafes), 'wedding' (photographers), "
                                      "'emergency' (plumbers). ALWAYS set it when the person asks for one, and still set the trade in 'sector'. "
                                      "Never the trade itself, a place, a size or anything another filter covers."},
        "not_keyword": {"type": "array", "items": {"type": "string"},
                        "description": "Words to LEAVE OUT: companies whose name or trade has any of them ('exclude churches and "
                                       "schools' -> ['church', 'school']). Lower-case, singular. Only what the person asked to leave out."},
        "not_towns": {"type": "array", "items": {"type": "string"}, "description": "Towns to leave out."},
        "not_company_category": {"type": "array", "items": {"type": "string"},
                                 "description": "Legal forms to leave out, as the register words them, e.g. 'Registered Society', "
                                                "'Royal Charter Company', 'LLP'."},
        "exclude_charities": {"type": "boolean", "description": "True if the person wants charities left out."},
        "exclude_items": {"type": "array", "items": {"type": "string"},
                          "description": "Anything else to leave out that is a SIC code (56101), a postcode district (BN45), a company "
                                         "number (01234567) or a word. Prefer not_keyword for plain words."},
        "include_non_business": {"type": "boolean", "description": "True only if the person asks to include schools or community places."},
        "legal_form": {"type": "string", "enum": ["", "company", "sole"],
                       "description": "'sole' if they ask for sole traders / businesses with no company number, 'company' for registered companies only."},
        "has_website": {"type": "boolean"}, "has_email": {"type": "boolean"}, "has_phone": {"type": "boolean"},
        "has_email_or_phone": {"type": "boolean", "description": "Only companies with an email or a phone number (either one is enough)."},
        "not_used": {"type": "array", "items": {"type": "string"},
                     "description": "Conditions the person asked for that none of these fields can hold ('family-run', 'with parking'), each copied word for word "
                                    "from the message. Leave out polite words and anything you did put in a field."},
        "remove_names": {"type": "array", "items": {"type": "string"},
                         "description": "For action 'remove': the company names the user wants gone."},
    },
    "required": ["action"],
}

_SYSTEM = (
    "You convert a message in a UK B2B lead-search chat into search filters. You are given the filters "
    "currently applied. When the user changes or narrows the search, return the FULL updated set of filters "
    "(keep every current filter they did not change; replace the ones they did). Fill a field only with what "
    "the user said or clearly implied -- never invent a town, a sector or a number. If the message is not about "
    "finding or removing companies, return action 'chat' and no filters."
)

_SEARCH_HINT = re.compile(
    r"\b(find|search|show|list|get|give|look(ing)? for|need|want|only|exclude|excluding|except|leave out|not|no|remove|drop|without|"
    r"narrow|add|also|instead|in|near|around|older|newer|micro|small|startup|established)\b", re.I)


# Filters the model's schema has no field for: the person's own picks are kept when it returns the full set without them.
_CARRY = ("industry_types", "near", "signals", "new_company_days", "new_director_days", "saved", "notes", "enriched", "record_sources", "site",
          "tps_checked", "tps_status", "has_google_data", "data_from")


def _elsewhere(message: str, filters: Dict[str, Any], current: Dict[str, Any]) -> bool:
    """The sentence names a new place, so the distance on screen ("within 10 miles of Banbury") is over."""
    from app.services import place_reader

    return bool(place_reader._ANYWHERE.search(message)) or any(
        str(x).lower() not in {str(c).lower() for c in current.get(k) or []} for k in ("towns", "postcode_prefixes", "local_authorities") for x in filters.get(k) or [])


async def apply_near(filters: Dict[str, Any], near_place: Any) -> str:
    """Puts "within 10 miles of Banbury" on the filters as districts, in place of the town itself. Returns the note for it, "" when no distance was
    asked for. Raises icp.IcpError, in words for the person, when the place cannot be looked up."""
    if not isinstance(near_place, dict) or not str(near_place.get("place") or "").strip():
        return ""
    from app.services import icp as ICP
    from app.services import places

    got = await ICP.districts_near(str(near_place["place"]), near_place.get("miles") or 10)
    around = places.key(near_place["place"])
    filters["areas"] = [a for a in filters.get("areas") or [] if places.key(a.split(",")[0]) not in around]  # the distance says it already
    spelled = {str(near_place["place"]).strip().lower(), got["label"].lower()}
    for key in ("towns", "postcode_prefixes"):
        if filters.get(key):
            filters[key] = [x for x in filters[key] if str(x).strip().lower() not in spelled]
    filters["near"] = {"postcode": got["label"], "miles": got["miles"], "districts": got["districts"]}
    return f"Within {got['miles']:g} miles of {got['label']}"


async def interpret(db: AsyncSession, message: str, current: Optional[Dict[str, Any]] = None, *, scope: str = "leadgen", force: bool = False) -> Dict[str, Any]:
    """-> {"action": "search"|"remove"|"chat", "filters": {...normalised...}, "remove_names": [...]}.
    Never raises: if the model can't be reached the answer is 'chat', so the user simply gets a
    conversational reply rather than an error or a made-up search."""
    current = business_records.normalize_filters(current or {}) if current else {}
    # force: the person typed into a box meant for filters ("dentists Leeds"), so a missing verb is no reason to skip the model.
    if not (message or "").strip() or not (force or _SEARCH_HINT.search(message)):
        return {"action": "chat", "filters": current, "remove_names": []}
    try:
        data = await llm_gateway.extract_structured(
            system_prompt=_SYSTEM, user_text=f"Current filters: {current or 'none'}\n\nMessage: {message}",
            schema=_SCHEMA, tool_name="set_lead_filters", db=db, scope=scope, max_tokens=500,
        )
    except Exception as err:
        logger.warning(f"[lead_filters] couldn't parse '{message[:80]}': {err}")
        data = None
    if not data:
        return {"action": "chat", "filters": current, "remove_names": []}
    action = data.get("action") if data.get("action") in ("search", "remove", "chat") else "chat"
    if action == "chat":
        return {"action": "chat", "filters": current, "remove_names": []}
    remove_names = [str(n).strip() for n in (data.get("remove_names") or []) if str(n).strip()]
    if action == "remove":
        return {"action": "remove", "filters": current, "remove_names": remove_names}
    filters = business_records.normalize_filters({k: v for k, v in data.items() if k in business_records.FILTER_KEYS})
    for key in _CARRY:
        if current.get(key) and not filters.get(key) and not (key == "near" and _elsewhere(message, filters, current)):
            filters[key] = current[key]
    # A status the person set (any, or closed companies) stays unless the model returned one itself.
    if not data.get("status") and current.get("status") not in (None, "", "Active"):
        filters["status"] = current["status"]
    # "any status" is a deliberate ask; a blank status from the model must never widen the search.
    from app.services import icp, search_check, search_guard

    listed = await business_records.bcorp_listed(db) if search_guard.asks_bcorp(message) else False
    checked = search_guard.guard(message, filters, current, bcorp_listed=listed)  # the same code check the chat assistant uses: one set of rules for every way of searching
    if checked.refuse or checked.clarify:
        return {"action": "chat", "filters": current, "remove_names": [], "refuse": checked.refuse, "clarify": checked.clarify}
    try:
        near = await apply_near(checked.filters, data.get("near_place"))
    except icp.IcpError as err:
        return {"action": "chat", "filters": current, "remove_names": [], "refuse": str(err)}
    final = business_records.normalize_filters(checked.filters)
    return {"action": "search", "filters": final, "remove_names": [], "changes": checked.changes + ([near] if near else []),
            "unused": search_check.unused(message, final, data.get("not_used") or [])}


def _own_site(biz) -> str:
    from app.services import site_check

    site = biz.website or biz.domain or ""
    return site if site_check.plausible_site(biz.name, site, strict=False) else ""



def _web_site(biz) -> str:
    from app.services import site_check

    cw = (biz.raw_data or {}).get("contacts_web") or {}
    site = str(cw.get("website") or "")
    if cw.get("guardrail"):
        return site  # the guardrail already weighed this site against the company; a name-shape check here would hide right answers
    return site if site_check.plausible_site(biz.name, site) else ""


def _restricted(biz) -> Dict[str, bool]:
    from app.services import data_policy as DP

    cw = (biz.raw_data or {}).get("contacts_web") or {}
    web = DP.is_restricted(cw.get("source"))
    own = DP.restricted_fields(biz)
    return {"website": "website" in own, "phone": "phone" in own, "email": "email" in own,
            "web_website": web and bool(cw.get("website")), "web_phone": web and bool(cw.get("phones")), "web_email": web and bool(cw.get("emails"))}


def _provenance(biz) -> Dict[str, Any]:
    from app.services import data_policy as DP

    sources = {}
    for field in DP.FIELDS:
        src = DP.record_source(biz, field, default="") if str(getattr(biz, field, "") or "").strip() else ""
        if src:
            sources[field] = src
    return {"field_sources": sources, "restricted_note": DP.payload_flags(biz)["note"]}


def _more_contacts(biz, kind: str, shown: str) -> List[str]:
    """The other phones or emails a web lookup found (after the guardrail), not the one already shown, at most ten."""
    cw = (biz.raw_data or {}).get("contacts_web") or {}
    if not cw.get("guardrail"):
        return []

    def key(v: str) -> str:
        return re.sub(r"\D", "", v)[-10:] if kind == "phones" else v.strip().lower()

    seen = {key(str(shown))} if shown else set()
    out: List[str] = []
    for v in cw.get(kind) or []:
        v = str(v or "").strip()
        if v and key(v) not in seen:
            seen.add(key(v))
            out.append(v)
    return out[:10]


REGISTER_NAMES = (("ds_ico", "ICO register"), ("ds_food_hygiene", "Food hygiene register"), ("ds_cqc", "CQC register"), ("ds_nhs_ods", "NHS register"))


def register_of(biz) -> str:
    """The official register that lists a business with no Companies House number (D-1), "" for a company or a business no register lists."""
    if re.fullmatch(r"[A-Z0-9]{8}", (biz.registration_number or "").strip()):
        return ""
    ids = {s.get("source_id") for s in (biz.sources or []) if isinstance(s, dict)}
    return next((name for sid, name in REGISTER_NAMES if sid in ids), "")


def card(biz) -> Dict[str, Any]:
    """One company as the Find Leads table shows it. Every field is copied from the stored record
    (nothing computed by a model), and `tier` says how far to trust it."""
    from app.services import trading_places
    from app.services.social_lookup import links_of

    sic_first = (biz.sic_text or biz.industry or "").split(" | ")[0].replace("|", ", ")  # one format: "Homecare agencies, Supported living"
    tier = biz.confidence_tier or "scraped"
    if tier == "verified_registry" and not (biz.registration_number or "").strip():
        tier = "premises_listing"  # listed as a premises (a food register, say), not matched to a company number: never shown as "verified"
    where = trading_places.view(biz)
    region = where["region"]
    if region.isupper() and len(region) > 3:
        region = region.title()
    return {
        "id": biz.id, "name": biz.name, "registration_number": biz.registration_number or "", "register": register_of(biz),
        "status": biz.status or "", "industry": sic_first, "sic_text": biz.sic_text or "",
        **where, "region": region,
        "company_category": biz.company_category or "", "incorporation_date": biz.incorporation_date or "",
        "employees": biz.employees, "employees_on": biz.employees_on.isoformat() if biz.employees_on else "", "employees_source": biz.employees_source or "",
        "size_band": biz.size_band or "", "website": _own_site(biz), "phone": biz.phone or "",
        "email": biz.email or "", "tier": tier, "source_count": len(biz.sources or []),
        "has_officers": bool(biz.officers), "profile": business_records.profile_of(biz.rank_score), "complete": business_records.filled_parts(biz),
        # Found by a web lookup and not yet vouched for by any registry: shown labelled, never mixed into the fields above.
        "web_website": _web_site(biz),
        # When a website, phone or email lookup last ran and found nothing: the table says "not found" instead of offering the untried button.
        "missed": dict((biz.raw_data or {}).get("lookups_missed") or {}),
        # The public pages we hold for the company (LinkedIn, Facebook, X): each is an icon in the Links column. Empty when not found yet.
        "links": links_of(biz.raw_data),
        # Only a phone the guardrail passed is shown. A lookup from before it existed (no `guardrail` mark) holds phones nobody checked.
        "web_email": (lambda cw: str(next(iter(cw.get("emails") or []), "") or "") if cw.get("guardrail") else "")((biz.raw_data or {}).get("contacts_web") or {}),
        "web_phone": (lambda cw: str(next(iter(cw.get("phones") or []), "") or "") if cw.get("guardrail") else "")((biz.raw_data or {}).get("contacts_web") or {}),
        "more_phones": (lambda cw, own: _more_contacts(biz, "phones", own or str(next(iter(cw.get("phones") or []), "") or "")))((biz.raw_data or {}).get("contacts_web") or {}, biz.phone or str((((biz.raw_data or {}).get("business_confirmed") or {}).get("phone")) or "")),
        "more_emails": (lambda cw, own: _more_contacts(biz, "emails", own or str(next(iter(cw.get("emails") or []), "") or "")))((biz.raw_data or {}).get("contacts_web") or {}, biz.email or ""),
        # A phone or website the business itself gave through a form we emailed it (only where that question was marked to be shared).
        "confirmed_phone": str(((biz.raw_data or {}).get("business_confirmed") or {}).get("phone") or ""),
        "confirmed_website": str(((biz.raw_data or {}).get("business_confirmed") or {}).get("website") or ""),
        # No website of its own: the company's exact page on a directory or social site, labelled with the site and whether the page was confirmed.
        "listing_page": {k: v for k, v in ((biz.raw_data or {}).get("listing_page") or {}).items() if k in ("url", "site", "kind", "confirmed", "how", "why", "at", "also_seen")},

        # View-only values (Google): shown here, never exported. The web_* flags follow the lookup's own source.
        "restricted": _restricted(biz),
        # Where the phone, website and email came from, so the results show the source mark under the name like the lists do.
        **_provenance(biz),
    }


def describe(filters: Dict[str, Any]) -> List[str]:
    """Plain-English chips for the filters actually applied, shown to the user so nothing is hidden."""
    chips: List[str] = []
    if filters.get("keyword"):
        chips.append("Name or sector: " + ", ".join(filters["keyword"]))
    if filters.get("sector"):
        chips.append("Sector: " + ", ".join(filters["sector"]))
    if filters.get("sic_codes"):
        from app.services import search_synonyms

        chips.append(search_synonyms.sic_label(filters["sic_codes"]))
    if filters.get("site"):
        names = {"bcorp": "says it is a B Corp", "mtd": "mentions Making Tax Digital", "hiring": "is hiring", "software": "names accounting software"}
        chips.append("Own website: " + ", ".join(names.get(k, k) for k in filters["site"]))
    if filters.get("widened_from"):
        chips.append("Also including: " + ", ".join(w.get("term", "") for w in filters["widened_from"]))
    if filters.get("speciality"):
        chips.append(f"Asked for: {filters['speciality']} (not recorded on the register)")
    if filters.get("industry_types"):
        chips.append("Industry type: " + ", ".join(filters["industry_types"]))
    if filters.get("areas"):
        chips.append("Area: " + "; ".join(filters["areas"]))
    if filters.get("towns"):
        chips.append("Town: " + ", ".join(t.title() for t in filters["towns"]))
    if filters.get("local_authorities"):
        chips.append("Local authority: " + ", ".join(filters["local_authorities"]))
    if filters.get("area_kind"):
        chips.append("Area: " + str(filters["area_kind"]).title())
    if filters.get("imd_deciles"):
        chips.append("Deprivation decile: " + ", ".join(str(d) for d in filters["imd_deciles"]) + " (1 = most deprived)")
    if filters.get("postcode_prefixes"):
        from app.services import search_guard

        chips.append(search_guard.county_label(filters["postcode_prefixes"]) or "Postcode: " + ", ".join(p.upper() for p in filters["postcode_prefixes"]))
    chips.append("Status: " + ("any" if str(filters.get("status", "")).lower() == "any" else filters.get("status", "Active")))
    if filters.get("company_category"):
        chips.append("Type: " + filters["company_category"])
    if filters.get("size_bands"):
        chips.append("Size (filed accounts): " + ", ".join(filters["size_bands"]))
    if filters.get("company_types"):
        from app.services.fit_score import COMPANY_TYPES

        chips.append("Type: " + ", ".join(COMPANY_TYPES[t][0] for t in filters["company_types"] if t in COMPANY_TYPES))
    if filters.get("exclude_charities"):
        chips.append("No charities")
    if filters.get("exclude_items"):
        chips.append("Leaving out: " + ", ".join(filters["exclude_items"][:8]) + (" ..." if len(filters["exclude_items"]) > 8 else ""))
    if filters.get("legal_form"):
        chips.append("Registered companies only" if filters["legal_form"] == "company" else "Sole traders (no company number)")
    if filters.get("record_sources"):
        names = {"ch": "Companies House", "charity": "Charity Commission", "oscr": "Scottish Charity Regulator", "food": "Food hygiene register", "care": "Care register (CQC)", "ico": "Data protection register (ICO)", "nhs": "NHS practices", "gpg": "Gender pay gap", "bcorp": "Certified B Corp (B Lab list)", "other": "Imported or web-found"}
        chips.append("Records from: " + ", ".join(names.get(k, k) for k in filters["record_sources"]))
    if filters.get("min_age_years") is not None:
        chips.append(f"Age: {filters['min_age_years']:g}+ years")
    if filters.get("max_age_years") is not None:
        chips.append(f"Age: under {filters['max_age_years']:g} year{'' if filters['max_age_years'] == 1 else 's'}")
    if not filters.get("include_contacted"):
        chips.append(f"Excluding companies contacted in the last {int(filters.get('contacted_days') or business_records.CONTACTED_DAYS)} days or in a campaign")
    if not business_records.wants_holding(filters):
        chips.append("Excluding head offices, holding & dormant")
    lo_e, hi_e = filters.get("employees_min"), filters.get("employees_max")
    if lo_e is not None or hi_e is not None:
        chips.append(f"Employees: {number_limits.words(lo_e, hi_e)} (filed accounts)" + (", and companies with no figure" if filters.get("include_no_employees") else ""))
    if filters.get("name_contains"):
        chips.append("Name has: " + filters["name_contains"])
    if filters.get("notes") == "only":
        chips.append("Has notes")
    both = bool(filters.get("has_email") and filters.get("has_phone"))
    for key, label in (("has_website", "Has website"), ("has_email", "Has email"), ("has_phone", "Has phone"), ("has_email_or_phone", "Has email or phone")):
        if filters.get(key) and not (both and key in ("has_email", "has_phone")):
            chips.append(label)
    if both:
        chips.append("Has phone AND email")
    if filters.get("tps_status"):
        chips.append("Phone is on TPS or CTPS" if filters["tps_status"] == "listed" else "Phone is not on TPS or CTPS")
    elif filters.get("tps_checked"):
        chips.append("Phone checked against TPS/CTPS")
    if filters.get("has_google_data"):
        chips.append("Includes Google data")
    if filters.get("data_from"):
        names = {"register": "Official register", "web": "Web search", "google": "Google", "enrichment": "Apollo"}
        chips.append("Data from: " + ", ".join(names.get(k, k) for k in filters["data_from"]))
    if filters.get("include_secondary_activity"):
        chips.append("Including side activities")
    for key, label in (("not_keyword", "Not about"), ("not_towns", "Not in"), ("not_company_category", "Not type")):
        if filters.get(key):
            chips.append(label + ": " + ", ".join(filters[key]))
    # Phase 4 / 7d
    if filters.get("near"):
        n = filters["near"]
        chips.append(f"Within {n['miles']:g} miles of {n.get('postcode') or 'the postcode'}")
    if filters.get("signals"):
        from app.services import fit_score as FS

        days = {"new_director": f" ({filters.get('new_director_days') or FS.NEW_DIRECTOR_DAYS} days)", "accounts_due": f" ({FS.DUE_SOON_DAYS} days)"}
        if filters.get("new_company_days"):  # plan 16, step 1.2: a window other than the year
            days["new_company"] = f" ({filters['new_company_days']} days)"
        names = {"new_director": "New director", "accounts_due": "Accounts due soon", "filed_late": "Accounts overdue", "new_company": "New company"}
        chips += [names[k] + days.get(k, "") for k in filters["signals"] if k in names]
    if filters.get("saved"):
        chips.append("Already in your lists" if filters["saved"] == "only" else "Not in any of your lists")
    if filters.get("enriched"):
        chips.append("Enriched" if filters["enriched"] == "only" else "Not enriched yet")
    return chips


def closest_note(dropped: List[str]) -> str:
    """What to tell the person when nothing matched every filter and the nearest companies are shown instead."""
    return "No company matched every filter, so these are the closest: the search no longer requires " + ", ".join(dropped)


FEW_WEBSITES = 100


def website_note(filters: Dict[str, Any], total: int) -> str:
    """Why "Has website" leaves so few: the register holds no websites, only companies already looked up have one."""
    if not (filters or {}).get("has_website") or total >= FEW_WEBSITES:
        return ""
    have = "No company in this list has" if not total else f"Only {total:,} {'company' if total == 1 else 'companies'} in this list {'has' if total == 1 else 'have'}"
    return f"{have} a website on file. The register itself does not hold websites; use Find website on a company to look one up."


def broadened_note(filters: Dict[str, Any]) -> str:
    """What to tell the person when a trade search took in side activities (see business_records.matching)."""
    trade = ", ".join(list(filters.get("keyword") or []) + list(filters.get("sector") or []) + list(filters.get("sic_codes") or [])) or "this trade"
    return f"Few companies have {trade} as their main activity, so this also includes companies that list it as a side activity"
