"""Leads: the companies a user saved (Saved Accounts, Decision Makers, Account Dossiers).

Accounts come from Find Leads, the AI Assistant, a spreadsheet import, a web form, a call, social media, the API or the
user (services/source_catalog.ORIGINS). Only what a search, a research run or the user supplied is stored: nothing is made up.
Each company sees only its own accounts (lead_accounts is a tenant table, see core/tenancy).
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import uuid
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.enrichment import _can_deep_search, _can_research, _charge_deep_search, _charge_leads
from app.database import get_db
from app.models.models import BusinessRecord, LeadAccount
from app.services import company_check, lead_cleaner, next_action, normalise, send_readiness
from app.services import business_lookup, business_records, site_check, source_catalog
from app.services import audit
from app.services import data_access as DA
from app.services import check_picks, contact_names, page_identity, search_guard
from app.services import tenant_policy as TP
from app.services import contact_points as CP
from app.services import reveals as RV
from app.services import social_lookup as SL
from app.services.person_record import drop_named_emails, is_person_account, is_role_inbox
from app.services.timezone_service import normalize_phone
from app.services.enrichment_service import _host_of, enrich_prospect_intelligence, host_listed, looks_like_person_name, search_deeper, search_google_places

logger = logging.getLogger("lead_accounts")

router = APIRouter(prefix="/leads", tags=["Leads"])

MAX_PER_REQUEST = 2000
_FIELDS = ("name", "website", "phone", "email", "contact_name", "contact_title", "industry", "region", "notes")


class AccountIn(BaseModel):
    name: str = ""
    website: str = ""
    phone: str = ""
    email: str = ""
    contact_name: str = ""
    contact_title: str = ""
    industry: str = ""
    region: str = ""
    notes: str = ""
    source: str = "manual"
    source_url: str = ""
    business_record_id: str = ""  # set when saved from the company store, so the dossier shows its registry facts
    registration_number: str = ""
    postcode: str = ""
    address: str = ""
    country: str = ""
    linkedin_url: str = ""
    custom: Dict[str, Any] = {}  # extra columns the user kept from an imported file


class AccountsIn(BaseModel):
    accounts: List[AccountIn]
    list_id: str = ""  # put every saved or already-saved company in this list...
    list_name: str = ""  # ...or in the list with this name (made if it doesn't exist yet)
    on_existing: str = "fill"  # a company already saved, when it comes from an import: "fill" its blanks, "skip" it untouched, or "update" it from the file
    dry_run: bool = False  # only count what would be added and what is already saved: nothing is written


class AccountPatch(BaseModel):
    name: Optional[str] = None
    website: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    contact_name: Optional[str] = None
    contact_title: Optional[str] = None
    industry: Optional[str] = None
    region: Optional[str] = None
    notes: Optional[str] = None


def _domain(website: str) -> str:
    host = _host_of(website or "")
    return host[4:] if host.startswith("www.") else host


def _clean(value: Any, limit: int = 300) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]


def _phone(value: Any) -> str:
    """A phone with any web-link encoding undone ("%2002033717939" becomes "02033717939")."""
    from app.services.enrichment_service import clean_tel

    return _clean(clean_tel(value), 60)


MAX_CUSTOM_COLUMNS = 30
_RESERVED_COLUMNS = {"name", "website", "phone", "email", "contact", "contact_name", "contact_title", "industry", "region", "notes",
                     "registration_number", "postcode", "address", "country", "linkedin_url"}


def clean_custom(raw: Any) -> Optional[Dict[str, str]]:
    """The extra columns a user kept: plain-text names (up to 40 characters) and values (up to 500),
    at most MAX_CUSTOM_COLUMNS of them. Anything else is dropped."""
    if not isinstance(raw, dict):
        return None
    out: Dict[str, str] = {}
    for key, value in raw.items():
        name = _clean(key, 40)
        if not name or name.lower() in _RESERVED_COLUMNS or name in out or isinstance(value, (dict, list)):
            continue
        out[name] = _clean(value, 500)
        if len(out) >= MAX_CUSTOM_COLUMNS:
            break
    return out or None


def _registry_out(biz: BusinessRecord) -> Dict[str, Any]:
    """The shared, cross-organisation facts about this company (see BusinessRecord) -- registry
    status/category/dates plus officers and who actually controls it, when a live lookup has
    fetched that far. Kept under its own key so it's visually distinct from this organisation's
    own notes/contact info above, which stays private to them."""
    return {
        "registration_number": biz.registration_number or "", "status": biz.status or "",
        "company_category": biz.company_category or "", "incorporation_date": biz.incorporation_date or "",
        "officers": biz.officers or [], "significant_control": biz.significant_control or [],
        "confidence_tier": biz.confidence_tier or "", "source_count": len(biz.sources or []),
    }


QUALITY_FIELDS = ("website", "phone", "email", "contact_name")  # what "complete" means for a company's contact details


def _found(a: LeadAccount) -> Dict[str, Any]:
    """What we added to this company beyond what was saved, and how complete it is now and was before:
    fields a web search or a check filled in, plus the extra people, emails and phones that research
    turned up. A field the user had is never listed as found."""
    r = page_identity.usable(a.research) or {}
    filled: Dict[str, Dict[str, Any]] = {f["field"]: {**f, "how": "web"} for f in ((a.research or {}).get("filled") or []) if f.get("field")}
    for fx in (a.verification or {}).get("fixes") or []:
        if fx.get("kind") == "fill" and fx.get("applied") and fx.get("field") and fx["field"] not in filled:
            filled[fx["field"]] = {"field": fx["field"], "value": fx.get("to", ""), "how": "check"}
    have = lambda f: bool((getattr(a, f, "") or "").strip())
    new = [v for v in filled.values() if have(v["field"])]
    new_fields = {v["field"] for v in new}
    extra = {"people": len(r.get("team") or r.get("people") or []), "emails": len(r.get("emails") or []), "phones": len(r.get("phones") or []),
             "socials": len(r.get("socials") or {}), "offices": len(r.get("other_offices") or [])}
    after = sum(1 for f in QUALITY_FIELDS if have(f))
    before = after - sum(1 for f in QUALITY_FIELDS if f in new_fields)
    pct = lambda n: round(100 * n / len(QUALITY_FIELDS))
    return {"filled": new, "extra": extra, "had": [f for f in QUALITY_FIELDS if have(f) and f not in new_fields],
            "before_pct": pct(before), "after_pct": pct(after), "new_count": len(new) + sum(extra.values())}


# Where a saved company's blank fields can be read from its linked register record, best first. Website, phone and email the
# register holds are masked until this organisation opens them (see reveals), so a masked card gives "" for those; what a paid
# lookup found (web_*) or the business confirmed is already shown to everyone and is used as it is.
RECORD_FILL = {
    "website": ("website", "confirmed_website", "web_website"),
    "phone": ("phone", "confirmed_phone", "web_phone"),
    "email": ("email", "web_email"),
    "industry": ("industry",),
    "region": ("region",),
    "postcode": ("postcode",),
    "address": ("address",),
    "registration_number": ("registration_number",),
}

# What "how complete" means for a saved company: one place, used by the list and the company panel.
COMPLETENESS_FIELDS = (("website", "Website"), ("phone", "Phone"), ("email", "Email"), ("address", "Address"),
                       ("industry", "Industry"), ("people", "People"), ("size", "Size"))


def held_values(card: Dict[str, Any]) -> Dict[str, str]:
    """The values a (masked) register card offers for each RECORD_FILL field. Blank ones are left out."""
    out: Dict[str, str] = {}
    for field, keys in RECORD_FILL.items():
        value = next((str(card.get(k) or "").strip() for k in keys if str(card.get(k) or "").strip()), "")
        if value:
            out[field] = value
    return out


def record_values(biz: Optional[BusinessRecord], seen: Optional[set] = None) -> Dict[str, str]:
    """What the linked register record holds for a saved company, masked for this organisation. With `seen` unknown,
    every register-held contact counts as not opened yet."""
    if not biz:
        return {}
    from app.services import lead_filters

    return held_values(RV.mask_card(lead_filters.card(biz), seen or set()))


def fill_blanks(item: "AccountIn", held: Dict[str, str]) -> List[str]:
    """Fills the blank fields of a company being saved from what its register record holds. What was sent always wins."""
    filled = []
    for field, value in held.items():
        if value and not str(getattr(item, field, "") or "").strip():
            setattr(item, field, value)
            filled.append(field)
    return filled


def apply_place_from_file(row: Any, item: Any, overwrite: bool) -> List[str]:
    """Where a company is, taken from the file row onto a company that was already saved. The postcode decides which areas can see the company, so a
    file with corrected postcodes must be able to move it: blanks are always filled, and "update from the file" overwrites. The company number is only
    ever filled when blank. Returns the fields changed."""
    changed: List[str] = []
    wanted = (("postcode", normalise.postcode(item.postcode), True), ("address", _clean(item.address, 300), True), ("country", _clean(item.country, 60), True),
              ("linkedin_url", _clean(item.linkedin_url, 300), True), ("registration_number", normalise.company_number(item.registration_number), False))
    for field, value, may_overwrite in wanted:
        have = (getattr(row, field) or "").strip()
        if value and value != have and (not have or (overwrite and may_overwrite)):
            setattr(row, field, value)
            changed.append(field)
    return changed


def completeness(values: Dict[str, Any]) -> Dict[str, Any]:
    """How complete a company's record is: the share of COMPLETENESS_FIELDS that hold something, and which are missing."""
    present = {k: bool(values.get(k)) for k, _ in COMPLETENESS_FIELDS}
    have = [label for k, label in COMPLETENESS_FIELDS if present[k]]
    missing = [label for k, label in COMPLETENESS_FIELDS if not present[k]]
    return {"pct": round(100 * len(have) / len(COMPLETENESS_FIELDS)), "have": have, "missing": missing}


def _completeness_of(a: LeadAccount, shown: Dict[str, str], biz: Optional[BusinessRecord]) -> Dict[str, Any]:
    r = page_identity.usable(a.research) or {}
    people = bool((a.contact_name or "").strip() or (biz is not None and biz.officers) or r.get("team") or r.get("people"))
    size = bool(biz is not None and biz.size_band and biz.size_band != "unknown")
    return completeness({**shown, "phone": shown.get("phone") or r.get("phones"), "email": shown.get("email") or r.get("emails"),
                         "address": shown.get("address") or shown.get("postcode"), "people": people, "size": size})


def _on_file(biz: Optional[BusinessRecord], held: Dict[str, str], own: Dict[str, str]) -> List[str]:
    """Website, phone or email the register holds for this company that is not shown yet because this organisation has not opened it.
    The list says "On file" for these instead of looking empty; opening the company shows the value."""
    if not biz:
        return []
    from app.services import lead_filters

    full = held_values(lead_filters.card(biz))
    return [k for k in ("website", "phone", "email") if full.get(k) and not own.get(k) and not held.get(k)]


def _registry_contact(biz: Optional[BusinessRecord]) -> Optional[Dict[str, str]]:
    """The first current director or officer the register lists: public register facts, shown as the contact until someone is saved."""
    if not biz or not biz.officers:
        return None
    from app.services import company_contacts as CC

    current = CC.active_officers(biz.officers)
    first = next((o for o in current if o.get("first_name") and o.get("last_name")), current[0] if current else None)
    if not first:
        return None
    joined = " ".join(x for x in (first.get("first_name"), first.get("last_name")) if x)
    name = normalise.person_name(joined or first.get("name") or "")
    return {"name": name, "role": str(first.get("role") or "")} if name else None


def _provenance(a: LeadAccount, biz: Optional[BusinessRecord]) -> Dict[str, Any]:
    """Where each phone, website and email came from, and which are view-only (never exported, never sent to API callers). Values stay in the payload."""
    from app.services import data_policy

    flags = data_policy.payload_flags(a, biz)
    return {"field_sources": a.field_sources or {}, "restricted": flags["restricted"], "restricted_note": flags["note"]}


def _out(a: LeadAccount, biz: Optional[BusinessRecord] = None, seen: Optional[set] = None) -> Dict[str, Any]:
    """One saved company as the screens show it. Blank fields are read through the link to its register record (masked for
    this organisation), so what we hold shows from the start and later finds on the record show too. `from_record` names them."""
    from app.api.connected import connection_fields

    held = record_values(biz, seen)
    own = {"website": a.website or "", "phone": _phone(a.phone), "email": a.email or "", "industry": a.industry or "",
           "region": a.region or "", "postcode": a.postcode or "", "address": a.address or "", "registration_number": a.registration_number or ""}
    from_record = [k for k, v in own.items() if not v and held.get(k)]
    on_file = _on_file(biz, held, own)
    shown = {k: (v or (_phone(held[k]) if k == "phone" and held.get(k) else held.get(k, ""))) for k, v in own.items()}
    elig = send_readiness.eligibility(a, biz)
    conn = connection_fields(a)
    reg = _registry_contact(biz)
    step = next_action.decide({
        "status": (biz.status if biz else "") or "", "verdict": (a.verification or {}).get("verdict", ""), "stage": conn["stage"],
        "open_picks": len(check_picks.open_picks(a)),
        "last_contact_at": conn["last_contact_at"] or conn["last_called_at"], "email_ok": bool(elig["ok"] and elig["email"] and shown["email"]),
        "has_email": bool(shown["email"]), "has_phone": bool(shown["phone"]), "director": (a.contact_name or (reg or {}).get("name") or "")})
    return {"next_step": step, "found": _found(a), "connection": conn,
        "from_record": from_record, "on_file": on_file, "registry_contact": reg, "completeness": _completeness_of(a, shown, biz),
        "id": a.id, "name": a.name, "domain": a.domain or _domain(shown["website"]), "website": shown["website"], "phone": shown["phone"],
        "email": shown["email"], "contact_name": a.contact_name or "", "contact_title": a.contact_title or "",
        "contact_check": contact_names.check(a.contact_name, shown["email"], biz.officers if biz else None, a.name),
        "industry": shown["industry"], "region": shown["region"], "notes": a.notes or "", "source": a.source or "manual",
        "source_url": a.source_url or "", "business_record_id": a.business_record_id or "", "research": contact_names.with_full_names(drop_named_emails(page_identity.usable(a.research)), biz.officers if biz else None) or None,
        "researched_at": a.researched_at.isoformat() + "Z" if a.researched_at else None, "researched_by": a.researched_by or "",
        "research_history": [{**h, "research": drop_named_emails(h.get("research"))} for h in (a.research_history or []) if isinstance(h, dict) and page_identity.proven(h.get("research"))],
        "verification": check_picks.shown_check(a), "custom": a.custom or {},
        "registration_number": shown["registration_number"], "postcode": shown["postcode"], "address": shown["address"],
        "country": a.country or "", "linkedin_url": a.linkedin_url or "", "import_flags": a.import_flags or [],
        "consent_basis": a.consent_basis or "",
        "send_block": {"code": elig["code"], "reason": elig["reason"]} if not elig["ok"] else None,
        "send_warning": None,
        "email_route": {"group": elig["group"], "email": elig["email"], "reason": elig["reason"]} if elig["ok"] else None,
        "retention_flagged": bool(a.retention_flagged_at),
        "created_at": a.created_at.isoformat() + "Z" if a.created_at else None,
        "registry": _registry_out(biz) if biz else None,
        "kind": "person" if is_person_account(a) else "company",
        **_provenance(a, biz),
    }


def _research_people(card: Dict[str, Any]) -> List[Dict[str, Any]]:
    r = card.get("research") if isinstance(card.get("research"), dict) else {}
    return [t for key in ("team", "people") for t in (r.get(key) or []) if isinstance(t, dict)]


def _research_offices(card: Dict[str, Any]) -> List[Dict[str, Any]]:
    r = card.get("research") if isinstance(card.get("research"), dict) else {}
    return [o for o in (r.get("other_offices") or []) if isinstance(o, dict)]


def _research_phones(card: Dict[str, Any]) -> List[str]:
    r = card.get("research") if isinstance(card.get("research"), dict) else {}
    return [p for p in (r.get("phones") or []) if isinstance(p, str)]


def card_numbers(card: Dict[str, Any]) -> List[str]:
    """Every phone number held on one card: its own, each extra number research found, each person's and each other office's."""
    card = {**card, "research": page_identity.usable(card.get("research")) or {}}
    nums = [card.get("phone") or ""] + _research_phones(card) + [t.get("phone") or "" for t in _research_people(card)] + [o.get("phone") or "" for o in _research_offices(card)]
    return [str(n) for n in nums if n]


async def with_screening(db: AsyncSession, cards: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Adds the shared TPS/CTPS result (null, or {status, ctps, checked_at}) to every number on each card, from one bulk read:
    `phone_screening` for the company's own phone, `research.phones_screening` (one entry per `research.phones` entry, same order), and
    `phone_screening` on each team member, person and other office that has a phone. Cards are changed in place and returned."""
    from app.services import call_permission as CPERM

    found = await CPERM.screening_map(db, [n for c in cards for n in card_numbers(c)])

    def look(raw: Any) -> Optional[Dict[str, Any]]:
        return found.get(normalize_phone(str(raw))) if raw else None

    def mark(items: Any) -> Any:
        return [({**t, "phone_screening": look(t.get("phone"))} if isinstance(t, dict) else t) for t in items]

    for c in cards:
        c["phone_screening"] = look(c.get("phone"))
        r = c.get("research")
        if isinstance(r, dict):
            extra = {k: mark(r[k]) for k in ("team", "people", "other_offices") if isinstance(r.get(k), list)}
            if isinstance(r.get("phones"), list):
                extra["phones_screening"] = [look(p) if isinstance(p, str) else None for p in r["phones"]]
            c["research"] = {**r, **extra}
    return cards


def contact_notes(card: Dict[str, Any]) -> Dict[str, str]:
    """Why a phone or email carries a warning on the row: shown, never hidden. TPS/CTPS from the shared screening result, and sole traders ask first."""
    notes: Dict[str, str] = {}
    screen = card.get("phone_screening") or {}
    if card.get("phone") and (screen.get("status") == "listed" or screen.get("ctps")):
        notes["phone"] = "On the TPS/CTPS register: do not call for sales"
    if not str(card.get("registration_number") or "").strip():  # the same meaning as the Sole traders filter: no company number
        for kind in ("phone", "email"):
            if card.get(kind) and kind not in notes:
                notes[kind] = "Sole trader: ask first"
    return notes


async def _screened(db: AsyncSession, card: Dict[str, Any]) -> Dict[str, Any]:
    return (await with_screening(db, [card]))[0]


async def _account(db: AsyncSession, account_id: str, enrich: bool = False) -> LeadAccount:
    """A saved company. Reading, editing and removing it is open to everyone in the organisation; `enrich` (a check, a search, research)
    is refused with a clear message when it is outside the person's areas. The exclusion list applies either way."""
    row = (await db.execute(select(LeadAccount).where(LeadAccount.id == account_id))).scalars().first()
    if not row:
        raise HTTPException(status_code=404, detail="That account is not in your saved accounts.")
    if enrich:
        await DA.guard_account(db, row)  # outside this person's areas: 403 with a clear message
    else:
        await DA.guard_excluded(db, row.business_record_id)
    return row


async def _registry_for(db: AsyncSession, account_id: str, enrich: bool = False) -> Optional[BusinessRecord]:
    row = await _account(db, account_id, enrich=enrich)
    if not row.business_record_id:
        return None
    return (await db.execute(select(BusinessRecord).where(BusinessRecord.id == row.business_record_id))).scalars().first()


# How many big list reads (an opening list: every company within a person's limits) may run at once, and how many of those may be background
# work (the warm-up, a list finished after the person stopped waiting). On 2026-12-02 ten ran side by side on the 4-core database, each took
# 30-110 s instead of 2, and paging looked broken. More wait their turn here instead of slowing everyone in the database.
_HEAVY = asyncio.Semaphore(3)
_BACKGROUND = asyncio.Semaphore(1)
_PAGE_CACHE: Dict[str, Any] = {}  # one page of results for these filters -> (when, answer, ttl). Public company facts only, so it is shared.
_PAGE_TTL = 300.0
# The opening list (no filters) changes slowly, and its rows are read fresh each time it is served: only its order is kept. An hour, so lists
# kept in Redis are still good after a restart and the warm-up (every 15 minutes, see warm_browse_pages) refreshes a few at a time, not
# all at once (all at once after a restart slowed everyone's first list on 2026-12-02).
_BROWSE_TTL = 3600.0


def _page_key(filters, sort, limit, offset, drop_terms, default_on=False, policy_key="") -> str:
    import json

    # "main-activity": a trade now matches a company's main activity first (see business_records.matching), so pages kept
    # under the older any-activity rule are never served again.
    return json.dumps(["main-activity-v2", filters, sort, limit, offset, drop_terms, business_records._RANKING[1], default_on, policy_key], sort_keys=True, default=str)  # default_on: a page opened by default carries a note a typed search does not


# A kept opening page is refreshed by the warm-up when it has less than this long to live: the warm-up runs every 15 minutes, so an opening
# list is always ready instead of lapsing between two warm-ups.
_REFRESH_LEFT = 1020.0
FIT_PENDING_NOTE = "Best fit is still being worked out for this list, so it shows best match for now and switches by itself when it's ready"


async def _kept(key: str):
    """A kept page as (when, answer, ttl): from memory, or an opening page kept in Redis before a restart (put back in memory)."""
    import time

    from app.services import page_store

    hit = _PAGE_CACHE.get(key)
    if hit and time.monotonic() - hit[0] < hit[2]:
        return hit
    got = await page_store.get(key)
    if got and got[0] < _BROWSE_TTL:
        hit = (time.monotonic() - got[0], got[1], _BROWSE_TTL)
        _PAGE_CACHE[key] = hit
        return hit
    return None


async def _keep(key: str, answer: Dict[str, Any], ttl: float) -> None:
    """Keep a page in memory; an opening page also goes to Redis, so a restart doesn't empty it (page_store)."""
    import time

    from app.services import page_store

    if len(_PAGE_CACHE) > 500:
        _PAGE_CACHE.clear()
    _PAGE_CACHE[key] = (time.monotonic(), answer, ttl)
    if ttl == _BROWSE_TTL:
        await page_store.put(key, answer, ttl)


def _key_for(shown_filters: Dict[str, Any], body: "SearchIn", default_on: bool, policy, fit_ctx) -> str:
    """The key a page is kept under: its filters, sort, size and place, the organisation's policy and, in fit order, its ICP."""
    return _page_key(shown_filters, body.sort, body.limit, body.offset, body.drop_terms, default_on,
                     policy.cache_key() + (_fit_key(fit_ctx) if body.sort == "fit" else ""))


def forget_pages() -> None:
    """A company's details changed: forget the kept pages of typed searches, whose cards carry the old details. The opening pages
    (kept for _BROWSE_TTL and read ahead, see warm_area_pages) stay: their rows are read fresh each time one is served."""
    for k in [k for k, v in _PAGE_CACHE.items() if v[2] != _BROWSE_TTL]:
        _PAGE_CACHE.pop(k, None)


async def warm_browse_pages() -> None:
    """Read the opening list (every company, best first) for the usual page sizes into the page cache, so the first person to
    open Find Leads after a restart does not wait for the whole register to be sorted."""
    import time

    from app.database import AsyncSessionLocal
    from app.services import lead_filters

    opening, _ = business_records.with_default_browse({})
    done: set = set()
    for limit in (25, 50, 100):
        if limit == 50:
            # Each person's own opening list at 25 rows, in the order their screen opens, comes before the larger shared pages: after a
            # restart that is the list someone is waiting for (plan: Find Leads never waits on a cold Best fit read).
            await warm_area_pages(first=True, done=done)
        async with _BACKGROUND, AsyncSessionLocal() as db:
            out = await business_records.opening_page(db, opening, limit=limit, offset=0, sort="best")
            cards = [lead_filters.card(r) for r in out["rows"]]
        if not cards:
            continue  # an empty register (before an import) must never be remembered as "no companies"
        answer = {"companies": cards, "total": out["total"], "total_capped": out.get("total_capped", False), "filters": out["filters"],
                  "chips": _browse_chips(lead_filters.describe(out["filters"]), True, out), "points": {}, "next_scan": None, "understood": [],
                  "tiers": None, "saved_total": None, "total_all": None, "ranked": out.get("ranked", True), "timing_ms": out.get("timing_ms"),
                  "query_filters": out["filters"], "relaxed": []}
        await _keep(_page_key(out["filters"], "best", limit, 0, [], True), answer, _BROWSE_TTL)
    await warm_area_pages(done=done)


async def warm_area_pages(first: bool = False, done: Optional[set] = None) -> None:
    """The opening list of each person with their own areas or their organisation's rules, read ahead (every 15 minutes, with the list above), in the order their
    screen opens on: Best fit when their organisation has an ICP, else best match. People with the same areas and rules share one
    reading. Someone who has not signed in for 30 days is left out; their list is read when they next open it."""
    from app.core import tenancy
    from app.database import AsyncSessionLocal
    from app.models.models import Operator
    from app.services import icp as ICP

    since = datetime.utcnow() - timedelta(days=30)
    with tenancy.system_scope():
        async with AsyncSessionLocal() as db:
            people = (await db.execute(select(Operator.id, Operator.org_id).where(
                Operator.is_active.is_(True), Operator.org_id.isnot(None), Operator.last_login_at >= since)
                .order_by(Operator.last_login_at.desc()))).all()  # the people most likely to open it now come first
    done = set() if done is None else done
    for op_id, org_id in people:
        try:
            with tenancy.org_scope(org_id), tenancy.actor_scope(op_id), tenancy.scope_actor(op_id):
                async with AsyncSessionLocal() as db:
                    policy = await TP.effective(db)
                    if not policy.cache_key():
                        continue  # no rules and no areas: the shared opening list above is theirs
                    # Best fit when the organisation has an ICP, else best match; both are read when there is one, because the
                    # screen may ask for either. Every page size the screen offers is read, so a person who chose 50 or 100 rows
                    # is not left with a cold read on their first open.
                    sorts = ["fit", "best"] if await ICP.context(db) else ["best"]
                    if first:  # the first pass: only the list their screen opens on, at the usual size
                        sorts = sorts[:1]
                    for sort in sorts:
                        for size in ((25,) if first else (25, 50, 100)):
                            if (policy.cache_key(), sort, size) in done:
                                continue
                            done.add((policy.cache_key(), sort, size))
                            token = business_records.SEARCH_TIMEOUT.set("120s")  # no one is waiting on this reading
                            try:
                                async with _BACKGROUND:
                                    await _search_companies(SearchIn(filters={}, sort=sort, limit=size, offset=0), db, refresh=True)
                            finally:
                                business_records.SEARCH_TIMEOUT.reset(token)
        except Exception as err:
            logger.warning(f"[FindLeads] Area warm-up for {op_id} failed: {err}")


def _browse_chips(chips: List[str], default_on: bool, out: Dict[str, Any]) -> List[str]:
    """What the person is told when the list is not exactly what they asked for: software companies as the starting point, or a sort that fell back."""
    chips = list(chips)
    if default_on:
        chips.append("Every company on the register, trading companies with the fullest records first. Add an industry, town or name to search anything else.")
    if out.get("sort_asked") == "name" and out.get("sort_used") not in ("name", "register"):  # register order says so itself (slow_note)
        chips.append("A to Z is not ready for the whole register yet, so this is newest first. Add an industry or town to sort by name.")
    return chips


def _fit_in_order(cards: List[Dict[str, Any]], sort: str) -> List[Dict[str, Any]]:
    """The page in the order of the fit score printed on it. The server orders the whole search by an SQL copy of the score (business_records.
    fit_order) that cannot see everything the shown score does (a verified email, a new director), so two rows can swap; this puts the page right
    and keeps the server's order among equal scores."""
    if sort != "fit":
        return cards
    return sorted(cards, key=lambda c: -float(((c.get("fit") or {}).get("score")) or 0))


async def _overlay_held(db: AsyncSession, cards: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """A company already in one of your lists shows the phone, email and website you hold for it (contact_view: the one rule every screen
    uses), so search never offers a paid lookup for a detail you have. `held` names which ones came from your own list. A value a web
    search found but did not save is never shown here as the company's phone or email."""
    from app.models.models import LeadAccount
    from app.services import contact_view as CV

    ids = [c["id"] for c in cards if c.get("id")]
    if not ids:
        return cards
    rows = (await db.execute(select(LeadAccount).where(LeadAccount.business_record_id.in_(ids)))).scalars().all()
    return CV.overlay_all(cards, rows)


class SearchIn(BaseModel):
    filters: Dict[str, Any] = {}
    limit: int = 25
    offset: int = 0
    exclude_ids: List[str] = []
    area: Optional[List[List[float]]] = None  # a drawn map area: [[lat, lng], ...] corners
    scan: int = 0  # with an area: where this step starts reading the districts it touches (see search_in_area)
    drop_terms: List[str] = []  # words the user removed from "how your words were read" (see phrase_understanding)
    sort: str = "best"  # best (filled-in and well-known first), newest, name, employees, age, distance
    title: str = ""  # People tab only: a job title word, like "director"
    widen: bool = False  # with an area: the typed words found nothing when counted, so the nearby words are used (see /search/area-count)


def _refuse_bad_filters(filters):
    """Wildcard-only words, negative ages and swapped ages are refused on what was typed, before anything is tidied away."""
    try:
        business_records.check_filters(filters)
    except ValueError as err:
        raise HTTPException(status_code=422, detail=str(err))


_OPENING_LOCKS: Dict[str, asyncio.Lock] = {}  # one reading of an opening list at a time; the others wait and are served what it kept


def _fit_key(fit_ctx) -> str:
    """The organisation and its ICP, for a page kept in Best fit order: another organisation, or a changed ICP, never reads it."""
    import json

    from app.core.tenancy import current_org

    if not fit_ctx:
        return ""
    return f"fit:{current_org()}:" + hashlib.sha1(json.dumps(list(fit_ctx), sort_keys=True, default=str).encode()).hexdigest()[:16]


async def _log_search(db: AsyncSession, body: SearchIn, answer: Dict[str, Any]) -> None:
    """One audit row per search the person made (first page only, and only when something was asked for): who, the filters, how many it found, when.
    Only the person's id is kept, no name or email."""
    from app.core.tenancy import current_actor

    try:
        if body.offset or not business_records.has_narrowing(business_records.normalize_filters(body.filters)):
            return
        await audit.record(db, "search.find", actor_id=current_actor(), detail={"filters": json.loads(json.dumps(answer.get("filters") or {}, default=str)), "total": answer.get("total")})
        await db.commit()
    except Exception as err:
        logger.warning(f"[audit] search not logged: {err}")


async def _unless_gone(request: Request, work):
    """Run a search, and stop it when the browser has gone (the person changed a filter, pressed Stop or left the page). Without this
    every search already superseded ran to its end, up to 25 s each, so a few quick filter changes left the database busy with
    answers nobody would read and the search that mattered waited behind them. Cancelling the task cancels its running query."""
    task = asyncio.ensure_future(work)
    try:
        while True:
            done, _ = await asyncio.wait({task}, timeout=0.5)
            if done:
                return task.result()
            if await request.is_disconnected():
                raise HTTPException(status_code=499, detail="The search was cancelled.")
    finally:
        if not task.done():
            task.cancel()
            try:
                await task
            except BaseException:  # the cancellation itself, or whatever the query raised while stopping
                pass


@router.post("/search")
async def search_companies(body: SearchIn, request: Request, db: AsyncSession = Depends(get_db)):
    answer = await _unless_gone(request, _routed_search(body, db))
    await _log_search(db, body, answer)
    return answer


async def _routed_search(body: SearchIn, db: AsyncSession):
    """Find Leads' search. The opening list (nothing asked for) is the same for everyone with the same areas and rules, and reading a
    person's areas can take half a minute when the rows are not in memory (Brighton's 30 districts hold 72,000 companies): it is read
    once and kept (see _page_key and warm_area_pages), with a longer time limit, and people opening it at the same moment wait for that
    one reading instead of each starting their own (four at once made every one of them run out of time)."""
    opening = not body.area and not body.exclude_ids and business_records.with_default_browse(body.filters)[1]
    if not opening:
        return await _search_companies(body, db)
    import json

    from app.services import icp as ICP

    policy = await TP.effective(db)
    fit_ctx = await ICP.context(db) if body.sort == "fit" else None
    fit = _fit_key(fit_ctx) if body.sort == "fit" else ""
    if fit_ctx and not body.offset and not await _opening_ready(body, policy, fit_ctx):
        # Best fit isn't worked out for this list yet (after a restart it took 50-71 s, longer than the browser waits). It is worked out
        # in the background, and the best-match list answers now; the screen asks again and switches when Best fit is ready.
        _finish_opening_in_background(body)
        best = body.model_copy(update={"sort": "best"})
        best_key = json.dumps([policy.cache_key(), "", "best", body.limit, body.offset, body.drop_terms], default=str)
        async with _OPENING_LOCKS.setdefault(best_key, asyncio.Lock()):
            answer = await _search_companies(best, db)
        return {**answer, "fit_pending": True, "fit_pending_note": FIT_PENDING_NOTE}
    key = json.dumps([policy.cache_key(), fit, body.sort, body.limit, body.offset, body.drop_terms], default=str)
    if len(_OPENING_LOCKS) > 500:
        _OPENING_LOCKS.clear()
    # The first page may take up to a minute when it isn't kept; a later page is the same list further on and gets the usual 25 s.
    token = business_records.SEARCH_TIMEOUT.set("25s" if body.offset else "60s")
    try:
        async with _OPENING_LOCKS.setdefault(key, asyncio.Lock()):
            return await _search_companies(body, db)
    except HTTPException as err:
        if err.status_code != 504:
            raise
        if body.offset:  # only the first page is finished in the background: later pages piled up two-minute reads nobody waited for
            raise HTTPException(status_code=503, detail="That page is taking too long just now. Try again in a moment.")
        _finish_opening_in_background(body)
        raise HTTPException(status_code=503, detail="Your list is still being prepared. Try again in a minute.")
    finally:
        business_records.SEARCH_TIMEOUT.reset(token)


_OPENING_BG: Dict[str, Any] = {}  # opening-list reads already running in the background, by the same key a page is kept under


def _finish_opening_in_background(body: "SearchIn") -> None:
    """A cold opening read ran out of time for the person waiting. Let it finish with the longer limit, with no one waiting, so it is kept
    and their next try is served from it. The task copies this request's organisation and person."""
    from app.database import AsyncSessionLocal

    key = f"{body.sort}:{body.limit}:{body.offset}:{body.drop_terms}"
    from app.core import tenancy

    key = f"{tenancy.current_org()}:{tenancy.current_actor()}:{key}"
    running = _OPENING_BG.get(key)
    if running and not running.done():
        return

    async def work():
        token = business_records.SEARCH_TIMEOUT.set("120s")
        try:
            async with _BACKGROUND, AsyncSessionLocal() as db:
                await _search_companies(body.model_copy(), db)
        except Exception as err:
            logger.warning(f"[FindLeads] Background opening read failed: {err}")
        finally:
            business_records.SEARCH_TIMEOUT.reset(token)
            _OPENING_BG.pop(key, None)

    _OPENING_BG[key] = asyncio.create_task(work())


async def _opening_ready(body: "SearchIn", policy, fit_ctx) -> bool:
    """Whether this opening list is already worked out and kept (in memory, or in Redis from before a restart)."""
    filters, default_on = business_records.with_default_browse(dict(body.filters or {}))
    return bool(await _kept(_key_for(business_records.normalize_filters(filters), body, default_on, policy, fit_ctx)))


async def with_distance(db: AsyncSession, cards: List[Dict[str, Any]], filters: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Straight-line miles from the postcode a "near" search is drawn around, for the Distance column. Nothing is added when there is no such place."""
    import math

    from app.services import geocoding

    centre = await business_records.near_centre(db, filters)
    if not centre or not cards:
        return cards
    points = await geocoding.geocode(db, [c.get("postcode") for c in cards])
    out = []
    for c in cards:
        pt = points.get(geocoding.norm_postcode(c.get("postcode")))
        if not pt:
            out.append(c)
            continue
        dy = (pt[0] - centre[0]) * 69.0
        dx = (pt[1] - centre[1]) * 69.0 * math.cos(math.radians(centre[0]))
        out.append({**c, "distance_miles": round(math.hypot(dx, dy), 1)})
    return out


async def _search_companies(body: SearchIn, db: AsyncSession, refresh: bool = False):
    """The Apollo-style filter search over the shared company store (the same one the chat runs).
    Free: it reads our own data and calls no paid service -- credits are only used when contacts
    are looked up. Every row is a stored record with its trust tier; nothing here is generated."""
    from app.services import icp as ICP
    from app.services import lead_filters, phrase_understanding, search_check, search_resolve

    _refuse_bad_filters(body.filters)
    fit_ctx = await ICP.context(db)  # this organisation's ICP and the weights, or None: no score is shown without one
    if body.sort == "fit" and not fit_ctx:
        body.sort = "best"
    default_on = False
    if not body.area and not body.exclude_ids:
        body.filters, default_on = business_records.with_default_browse(body.filters)  # nothing asked for: open on software companies
    shown_filters = business_records.normalize_filters(body.filters)  # what the user typed: this is what comes back
    if default_on and shown_filters.get("legal_form") == "sole" and not (await TP.effective(db)).user_districts:
        raise HTTPException(status_code=422, detail=business_records.SOLE_NEEDS_PLACE)  # D-1: every UK register row has no index order to walk
    understood: List[Dict[str, Any]] = []
    try:
        if body.area:
            # An area is read in steps, so the decision to use nearby words was made once, when it was counted.
            if body.widen:
                wide, understood = await phrase_understanding.apply(db, body.filters, body.drop_terms)
            else:
                wide = shown_filters
            out = await business_records.search_in_area(db, wide, body.area, scan=body.scan, exclude_ids=body.exclude_ids)
        else:
            import time

            policy = await TP.effective(db)  # a brand's policy changes the list: its pages are kept per organisation and policy
            key = _key_for(shown_filters, body, default_on, policy, fit_ctx)
            # A "my saved lists" page depends on the organisation: never shared. A page in fit order is kept under its organisation and ICP.
            # So does "has a phone / an email": it counts your saved copies too (business_records.held_contact).
            shareable = not body.exclude_ids and not any(shown_filters.get(k) for k in ("saved", "notes", "has_phone", "has_email", "has_email_or_phone", "enriched"))
            hit = await _kept(key) if shareable else None
            if hit and refresh and hit[2] - (time.monotonic() - hit[0]) < _REFRESH_LEFT:
                hit = None  # the warm-up reads a kept list again before it lapses, so it never runs out between two warm-ups
            if hit:
                cached = hit[1]
                if hit[2] == _BROWSE_TTL:  # an opening page is kept through company updates: its order is kept, its rows are read fresh
                    from app.services import lead_filters as LF

                    ids = [c["id"] for c in cached["companies"]]
                    fresh = (await db.execute(select(BusinessRecord).where(BusinessRecord.id.in_(ids)))).scalars().all()
                    asked = await business_records.with_town_districts(db, business_records.normalize_filters(cached.get("query_filters") or shown_filters))
                    now = {r.id: r for r in await search_check.right_rows(db, asked, fresh)}
                    cached = {**cached, "companies": [LF.card(now[i]) for i in ids if i in now]}
                mine = await business_records.saved_ids(db, [c["id"] for c in cached["companies"]])
                shown = _fit_in_order(await _overlay_held(db, await ICP.attach_to_cards(db, await RV.mask(db, cached["companies"]), fit_ctx)), cached.get("sort_used", body.sort))
                kept_f = cached.get("filters") or {}
                return await DA.with_notice(db, {**cached, "companies": [{**c, "saved": c["id"] in mine, "why": search_guard.why_matched(c, kept_f),
                                                                           "why_sources": search_guard.why_sources(c, kept_f)} for c in shown], "icp_set": bool(fit_ctx)},
                                            shown_filters, cached.get("total"))
            def run(f):
                opening = bool(f.get("complete_first"))
                sort = body.sort if body.sort in business_records.SORTS else "best"
                if opening and sort == "fit" and fit_ctx and policy.user_districts:
                    # A person with their own areas, no filters, best fit: their areas are the narrowed set the ICP ranks.
                    return business_records.search_filtered(db, {k: v for k, v in f.items() if k != "complete_first"}, limit=body.limit,
                                                            offset=body.offset, exclude_ids=body.exclude_ids, sort="fit", stats=False, fit=fit_ctx)
                if opening:
                    return business_records.opening_page(db, f, limit=body.limit, offset=body.offset, exclude_ids=body.exclude_ids,
                                                         sort=sort, fit=fit_ctx if sort == "fit" else None)
                return business_records.search_filtered(db, f, limit=body.limit, offset=body.offset, exclude_ids=body.exclude_ids,
                                                        sort=sort, stats=False, fit=fit_ctx)

            if default_on:  # a big list read (every company within the limits) waits its turn; a typed search is narrow and goes straight on
                async with _HEAVY:
                    out, understood, relaxed_by = await search_resolve.resolve(db, body.filters, body.drop_terms, run, relax=not body.exclude_ids)
            else:
                out, understood, relaxed_by = await search_resolve.resolve(db, body.filters, body.drop_terms, run, relax=not body.exclude_ids)
            out = {**out, "relaxed": relaxed_by}
    except ValueError as err:
        raise HTTPException(status_code=422, detail=str(err))
    except Exception as err:
        if "statement timeout" in str(err).lower():
            if body.offset:  # page 1 always shows (see business_records._page); a page far into a very broad list can still be too slow
                raise HTTPException(status_code=504, detail="That page is too far into a very large list to read in time. Go back a page, or add a town or a narrower sector.")
            raise HTTPException(status_code=504, detail="That search is too broad to finish. Add a town or a narrower sector and try again.")
        raise
    applied = out["filters"]  # what was really searched (the default sector, nearby words, a corrected town): the figures beside the list use this
    out["filters"] = shown_filters
    chips = _browse_chips(lead_filters.describe(out["filters"]), default_on, out)
    broadened = bool(out.get("broadened"))
    if broadened:  # too few have the trade as their main activity: the side-activity ones are in too, and the person is told
        chips.append(lead_filters.broadened_note(out["filters"]))
    relaxed = out.get("relaxed") or []
    relaxed_note = lead_filters.closest_note(relaxed) if relaxed else ""
    if relaxed_note:
        chips.append(relaxed_note)
    few_sites = lead_filters.website_note(out["filters"], int(out.get("total") or 0))
    if few_sites:
        chips.append(few_sites)
    if body.area:
        await db.commit()  # keeps the postcode points just looked up, so the next search is instant
        chips.append("Inside the area drawn on the map")
    from app.services import town_fill, trading_names, trading_places

    cards = await trading_places.mark_shared(db, await town_fill.fill(db, [lead_filters.card(r) for r in out["rows"]]))
    cards = await trading_names.attach(db, cards)
    cards = await with_distance(db, cards, out["filters"])
    mine = await business_records.saved_ids(db, [c["id"] for c in cards])
    shown = await RV.mask(db, cards)  # the page cache below keeps the unmasked cards: it is shared, each organisation is masked on the way out
    shown = _fit_in_order(await _overlay_held(db, await ICP.attach_to_cards(db, shown, fit_ctx)), out.get("sort_used", body.sort))
    shown = await with_screening(db, shown)
    answer = {"companies": [{**c, "saved": c["id"] in mine, "why": search_guard.why_matched(c, out["filters"]), "why_sources": search_guard.why_sources(c, out["filters"]), "contact_notes": contact_notes(c)} for c in shown], "total": out["total"], "icp_set": bool(fit_ctx),
              "sort_used": out.get("sort_used", body.sort),
              "total_capped": out.get("total_capped", False), "filters": out["filters"], "chips": chips, "points": out.get("points", {}),
              "next_scan": out.get("next_scan"), "understood": understood,
              "tiers": out.get("tiers"), "saved_total": out.get("saved_total"), "total_all": out.get("total_all"), "ranked": out.get("ranked", True),
              "timing_ms": out.get("timing_ms"), "broadened": broadened or bool(relaxed),
              "broadened_note": relaxed_note or (lead_filters.broadened_note(out["filters"]) if broadened else ""), "relaxed": relaxed, "query_filters": applied,
              "slow_note": out.get("slow_note", ""), "total_pending": bool(out.get("total_pending"))}  # a broad search shown in register order: the page is there, with this warning
    shown_f = out["filters"]
    if not out["total"] and not cards:
        from app.services import contact_gap

        gap = await contact_gap.contact_gap(db, shown_f)
        if gap and gap["text"]:
            answer["contact_gap"] = gap
    if (shown_f.get("employees_min") is not None or shown_f.get("employees_max") is not None) and not shown_f.get("include_no_employees"):
        from app.services import accounts_employees, employee_lookup

        nf = await accounts_employees.no_figure(db, shown_f)
        answer.update(no_employee_figure=nf["count"], no_employee_figure_more=nf["more"], no_employee_figure_known=nf["known"],
                      employee_coverage=await accounts_employees.coverage_line(),
                      staff_lookup=await employee_lookup.queue_missing(db, shown_f) if nf["count"] or not nf["known"] else {})
    from app.services import search_towns

    guess = search_towns.suggest((body.filters or {}).get("towns") or [])
    if guess and not out.get("total"):  # offered only when the typed town found nothing: "Boston" that found companies is not "Bolton"
        answer["did_you_mean"] = guess  # {"Leds": "Leeds"}: the screen offers the right town
    # An empty answer is never remembered, nor one in register order (a later page may be read in the order asked, and the pages would not agree).
    if not body.area and not body.exclude_ids and not shown_filters.get("saved") and not shown_filters.get("notes") and not understood and cards and not out.get("slow_note") \
            and not out.get("total_pending") and not answer.get("staff_lookup"):  # nor one whose count ran out: its "10,000+" is a stand-in, not a figure to keep
        await _keep(key, {**answer, "companies": cards}, _BROWSE_TTL if default_on else _PAGE_TTL)
    return await DA.with_notice(db, answer, shown_filters, answer.get("total"))  # access_notice only when a personal area limit hid what was asked for


class CountPartIn(BaseModel):
    filters: Dict[str, Any] = {}
    part: int = 0
    broadened: bool = False
    prefix: str = ""  # a finer slice (two or three postcode characters) when a whole letter ran out of time
    no_employee_figure: bool = False  # count the companies a staff-number search left out for having no employee figure


@router.post("/search/count-part")
async def search_count_part(body: CountPartIn, db: AsyncSession = Depends(get_db)):
    """One slice of a big count: the screen asks for each slice in turn and shows the running total until it has the real one."""
    parts = len(business_records.COUNT_PARTS)
    if not 0 <= body.part < parts:
        raise HTTPException(status_code=422, detail="That slice does not exist.")
    try:
        filters = business_records.with_default_browse(body.filters)[0]
        return {"part": body.part, "parts": parts, "count": await business_records.count_part(db, filters, body.part, body.broadened, body.prefix,
                                                                                                no_employee_figure=body.no_employee_figure)}
    except ValueError as err:
        raise HTTPException(status_code=422, detail=str(err))
    except Exception as err:
        if "statement timeout" in str(err).lower():
            return {"part": body.part, "parts": parts, "count": None}  # this slice ran out of time: the screen stops adding and keeps what it has
        raise


@router.post("/search/summary")
async def search_summary(body: SearchIn, db: AsyncSession = Depends(get_db)):
    """The slower figures for a search whose page is already on screen: real total, Full/Partial/Basic counts, how many are saved."""
    try:
        filters = body.filters if body.exclude_ids else business_records.with_default_browse(body.filters)[0]  # the same opening list the page showed
        return await business_records.search_summary(db, filters, body.exclude_ids)
    except ValueError as err:
        raise HTTPException(status_code=422, detail=str(err))
    except Exception as err:
        if "statement timeout" in str(err).lower():
            return {"total": None, "total_capped": False, "tiers": None, "saved_total": None, "total_all": None}  # unknown, not zero
        raise


SELECT_ALL_CAP = MAX_PER_REQUEST  # "Select all" takes at most this many, so the bulk save that follows fits one request
_SELECT_STEP = 250  # the most one search page reads (see business_records.search_filtered)
_SLIM_FIELDS = ("id", "name", "website", "phone", "email", "industry", "region", "postcode", "address", "registration_number",
                "status", "sic_text", "web_website", "web_phone", "web_email", "confirmed_phone", "confirmed_website")


def select_all_limit(asked: Any) -> int:
    """How many rows one "Select all" may resolve: what was asked, never more than the cap, never less than one."""
    try:
        n = int(asked)
    except (TypeError, ValueError):
        n = SELECT_ALL_CAP
    return max(1, min(n, SELECT_ALL_CAP))


def slim_card(card: Dict[str, Any]) -> Dict[str, Any]:
    """The part of a (masked) company card a bulk action needs: who it is and the contacts this organisation may see."""
    return {k: card.get(k, "") or "" for k in _SLIM_FIELDS}


class SelectAllIn(SearchIn):
    limit: int = SELECT_ALL_CAP


@router.post("/search/ids")
async def search_select_all(body: SelectAllIn, db: AsyncSession = Depends(get_db)):
    """Every company the current search matches, in the order the pages show them, up to SELECT_ALL_CAP: what "Select all" ticks.
    Free: it runs the same search as the pages (same default list, same reading of the words) and calls no paid service.
    Contacts come back masked exactly as on the pages, so a contact not yet opened stays hidden."""
    from app.services import lead_filters, search_resolve

    if body.area:
        raise HTTPException(status_code=422, detail="A drawn area selects the companies already on screen.")
    _refuse_bad_filters(body.filters)
    if not body.exclude_ids:
        body.filters, _ = business_records.with_default_browse(body.filters)
    from app.services import icp as ICP

    want = select_all_limit(body.limit)
    sort = body.sort if body.sort in business_records.SORTS else "best"
    fit_ctx = await ICP.context(db) if sort == "fit" else None  # the same order the pages showed
    if sort == "fit" and not fit_ctx:
        sort = "best"  # no ICP: /search shows "best" order, so the ids must come in that order too
    rows: List[Any] = []
    seen: set = set()
    total, capped = 0, False
    offset = 0
    try:
        while len(rows) < want:
            step = min(_SELECT_STEP, want - len(rows))

            def run(f, _offset=offset, _step=step):
                if f.get("complete_first"):
                    return business_records.opening_page(db, f, limit=_step, offset=_offset, exclude_ids=body.exclude_ids,
                                                         sort=sort, fit=fit_ctx if sort == "fit" else None)
                return business_records.search_filtered(db, f, limit=_step, offset=_offset, exclude_ids=body.exclude_ids, sort=sort,
                                                        stats=False, fit=fit_ctx)

            out, _, _ = await search_resolve.resolve(db, body.filters, body.drop_terms, run, relax=not body.exclude_ids)
            if not offset:
                total, capped = int(out.get("total") or 0), bool(out.get("total_capped"))
            got = out.get("rows") or []
            for r in got:
                if r.id not in seen:
                    seen.add(r.id)
                    rows.append(r)
            offset += len(got)
            if len(got) < step:
                break
    except ValueError as err:
        raise HTTPException(status_code=422, detail=str(err))
    except Exception as err:
        if "statement timeout" in str(err).lower():
            raise HTTPException(status_code=504, detail="That search is too broad to select in one go. Add a town or a narrower sector and try again.")
        raise
    shown = await RV.mask(db, [lead_filters.card(r) for r in rows[:want]])
    return {"companies": [slim_card(c) for c in shown], "total": max(total, len(shown)), "total_capped": capped, "limit": SELECT_ALL_CAP}


_UK_PC = re.compile(r"^[A-Z]{1,2}\d[A-Z\d]?\s*\d[A-Z]{2}$")


@router.get("/geocode-postcode")
async def geocode_postcode(postcode: str = "", db: AsyncSession = Depends(get_db)):
    """The centre point of one UK postcode, for "search around this postcode" on the map. Free."""
    from app.services import geocoding

    code = re.sub(r"\s+", " ", postcode.strip().upper())
    if not _UK_PC.match(code):
        raise HTTPException(status_code=422, detail="Type a full UK postcode, like LS1 4AP.")
    points = await geocoding.geocode(db, [code])
    point = points.get(geocoding.norm_postcode(code))
    await db.commit()
    if not point:
        raise HTTPException(status_code=404, detail="That postcode wasn't found.")
    return {"postcode": code, "lat": point[0], "lng": point[1]}


_AREA_DATA: Dict[str, Any] = {"at": 0.0, "value": None}


@router.get("/area-data")
async def area_data(db: AsyncSession = Depends(get_db)):
    """Whether the national postcode file with urban/rural and deprivation is loaded, so Find Leads shows those filters only when they work."""
    import time

    from app.models.models import PostcodeLookup as PL

    ttl = 600 if _AREA_DATA["value"] and any(_AREA_DATA["value"].values()) else 60
    if _AREA_DATA["value"] is None or time.monotonic() - _AREA_DATA["at"] > ttl:
        try:
            kind = (await db.execute(select(PL.postcode).where(PL.area_kind != "").limit(1))).first() is not None
            imd = (await db.execute(select(PL.postcode).where(PL.imd_decile.isnot(None)).limit(1))).first() is not None
        except Exception:
            await db.rollback()
            kind = imd = False
        _AREA_DATA.update(at=time.monotonic(), value={"area_kind": kind, "imd": imd})
    return _AREA_DATA["value"]


@router.get("/linkedin-address")
async def linkedin_address(url: str = "", db: AsyncSession = Depends(get_db)):
    """The person or company behind a pasted LinkedIn address, from what is already held. Free."""
    from app.services import linkedin_people as LP

    return await LP.by_address(db, url[:500])


@router.get("/industries")
async def industries(db: AsyncSession = Depends(get_db)):
    """Every industry that can be picked, with how many Active companies carry it, for the picker to match as the person types.
    {"ready": false} until scripts/refresh_industry_terms.py has run: the page then uses the older SIC search."""
    from app.services import industry_index

    terms = await industry_index.load(db)
    return {"ready": bool(terms), "terms": terms, "families": industry_index.families() if terms else []}


@router.get("/exclusion-suggestions")
async def exclusion_suggestions():
    """The categories and words the Leave out and Exclusion list boxes finish for the person as they type. A fixed list."""
    from app.services import exclusion_categories

    return {"suggestions": exclusion_categories.suggestions(), "categories": list(exclusion_categories.CATEGORIES)}


class UnderstandIn(BaseModel):
    text: str
    filters: Dict[str, Any] = {}


@router.post("/understand")
async def understand_filters(body: UnderstandIn, db: AsyncSession = Depends(get_db)):
    """A sentence -> the filter panel's filters ("accountants in Leeds, leave out churches and charities"). The current filters are
    kept unless the sentence changes them. Runs no search. {"understood": false} when the sentence is not about finding companies."""
    from app.services import lead_filters

    text = (body.text or "").strip()[:500]
    if not text:
        raise HTTPException(status_code=422, detail="Type what you are looking for.")
    from app.services import search_guard
    plan = await lead_filters.interpret(db, text, body.filters or None, force=True)
    if plan["action"] != "search":
        ask = plan.get("clarify") or {}
        said = plan.get("refuse") or ask.get("question") or ""
        options = [{"label": o, "text": t} for o, t in search_guard.answers(ask, text)]
        return {"understood": False, "filters": body.filters or {}, "chips": [], **({"message": said} if said else {}), **({"options": options} if options else {})}
    try:  # the same checks /search makes, so the panel is never filled with a state that then fails to run
        business_records.check_filters(plan["filters"])
    except ValueError as err:
        return {"understood": False, "filters": body.filters or {}, "chips": [], "message": str(err)}
    return {"understood": True, "filters": plan["filters"], "chips": [c for c in lead_filters.describe(plan["filters"]) if c != "Status: Active"],
            "changes": plan.get("changes") or [], "unused": plan.get("unused") or []}


@router.get("/companies/{company_id}/logo")
async def company_logo(company_id: str, db: AsyncSession = Depends(get_db)):
    """The company's logo from its own website's icon, or 404. Kept on our server so the browser never contacts the company's site."""
    from fastapi.responses import Response

    from app.services import lead_filters, logos

    biz = (await db.execute(select(BusinessRecord).where(BusinessRecord.id == company_id))).scalars().first()
    if biz is not None:
        await DA.guard_view(db, biz)  # outside this person's areas and not saved by the organisation: refused
    if not biz:
        raise HTTPException(status_code=404, detail="Not found.")
    card = lead_filters.card(biz)
    site = card["website"] or card["web_website"]
    got = await logos.logo_for(site) if site and not await logos.is_blocked(db, site) else None
    if not got:
        return Response(status_code=204)  # no logo is an ordinary answer, not an error
    return Response(content=got[0], media_type=got[1], headers={"Cache-Control": "private, max-age=86400"})


@router.get("/accounts/{account_id}/logo")
async def account_logo(account_id: str, db: AsyncSession = Depends(get_db)):
    """A saved company's logo from its own website's icon, or no content. Our server reads it, so the browser never contacts the company's site."""
    from fastapi.responses import Response

    from app.services import logos

    row = await _account(db, account_id, enrich=True)  # a company outside this person's areas is refused
    site = (row.website or row.domain or "").strip()
    got = await logos.logo_for(site) if site and not await logos.is_blocked(db, site) else None
    if not got:
        return Response(status_code=204)  # no logo is an ordinary answer, not an error
    return Response(content=got[0], media_type=got[1], headers={"Cache-Control": "private, max-age=86400"})


@router.post("/people/search")
async def search_people(body: SearchIn, request: Request, db: AsyncSession = Depends(get_db)):
    """The People tab: people the registry lists at the companies that match the same filters. Free. Names are
    public registry facts; an email or phone is only ever found (and charged) for one named person at a time."""
    return await _unless_gone(request, _search_people(body, db))


async def _search_people(body: SearchIn, db: AsyncSession):
    from app.services import lead_filters, search_resolve

    try:
        _refuse_bad_filters(body.filters)
        filters, everything = business_records.with_default_browse(body.filters)
        first, relaxed = {"filters": filters}, []
        if not everything:
            # The people of the same companies the Companies tab shows: its nearby words, corrected town and relaxed filters included.
            first, _understood, relaxed = await search_resolve.resolve(db, filters, body.drop_terms, lambda f: business_records.any_match(db, f))
        out = await business_records.search_people(db, first["filters"], title=body.title, limit=body.limit, offset=body.offset,
                                                   sort=body.sort if body.sort in business_records.SORTS else "best")
    except ValueError as err:
        raise HTTPException(status_code=422, detail=str(err))
    except Exception as err:
        if "statement timeout" in str(err).lower():
            raise HTTPException(status_code=504, detail="That search is too broad to finish. Add a town or a narrower sector and try again.")
        raise
    mine = await business_records.saved_ids(db, [p["company"].id for p in out["people"]])
    masked = {c["id"]: c for c in await RV.mask(db, [lead_filters.card(co) for co in {p["company"].id: p["company"] for p in out["people"]}.values()])}
    from app.services import person_emails as PE

    kept = await PE.kept_many(db, list(masked))  # emails this organisation already paid for: shown, not offered for sale again
    people = [{"id": f'{p["company"].id}:{p["name"]}', "name": p["name"], "first_name": p.get("first_name", ""), "last_name": p.get("last_name", ""),
               "role": p["role"], "appointed_on": p["appointed_on"], "company": {**masked[p["company"].id], "saved": p["company"].id in mine}}
              for p in out["people"]]
    for person in people:
        PE.attach([person], kept.get(person["company"]["id"], {}))
    broadened = bool(out.get("broadened"))
    chips = lead_filters.describe(out["filters"]) + ([lead_filters.broadened_note(out["filters"])] if broadened else [])
    if relaxed:
        chips.append(lead_filters.closest_note(relaxed))
    return {"relaxed": relaxed, "people": people, "companies_total": out["companies_total"], "total_capped": out["total_capped"], "more": out["more"],
            "filters": out["filters"], "chips": chips, "fill_ids": out["fill_ids"], "broadened": broadened or bool(relaxed),
            "broadened_note": lead_filters.closest_note(relaxed) if relaxed else (lead_filters.broadened_note(out["filters"]) if broadened else ""),
            "slow_note": out.get("slow_note", "")}  # a page shown in register order: the people are there, with this warning


async def _candidates_as_total(pending) -> Dict[str, Any]:
    out = await pending
    return {**out, "total": out["candidates"]}


@router.post("/search/area-count")
async def area_count(body: SearchIn, db: AsyncSession = Depends(get_db)):
    """How many companies a drawn area could hold, so the user picks how many to see before the
    (slower) step of placing each one on the map. Free."""
    if not body.area:
        raise HTTPException(status_code=422, detail="Draw an area on the map first.")
    _refuse_bad_filters(body.filters)
    from app.services import phrase_understanding

    try:
        out, understood = await phrase_understanding.widen_if_empty(
            db, body.filters, body.drop_terms,
            lambda f: _candidates_as_total(business_records.area_candidates(db, f, body.area)))
    except ValueError as err:
        raise HTTPException(status_code=422, detail=str(err))
    except Exception as err:
        if "statement timeout" in str(err).lower():
            raise HTTPException(status_code=504, detail="That area holds too many companies to count quickly. Add a filter, such as an industry, "
                                                        "or draw a smaller area.")
        raise
    answer = {"candidates": out["candidates"], "capped": out["capped"], "widened": bool(understood), "understood": understood,
              "broadened": bool(out.get("broadened"))}
    if not out["candidates"] and business_records.normalize_filters(body.filters or {}) != business_records.normalize_filters({}):
        # Nothing matches the filters here: say how many companies the area holds on its own, so the screen can offer them instead of a dead end.
        try:
            answer["in_area"] = int((await business_records.area_candidates(db, {}, body.area))["candidates"])
        except Exception:
            answer["in_area"] = 0
    return answer


@router.get("/districts")
async def town_districts(town: str = "", include_closed: bool = False, db: AsyncSession = Depends(get_db)):
    """The postcode districts of one town with how many companies each holds -- counts only, no companies.
    Free. Feeds the picker next to the Town box on Find Leads."""
    try:
        rows = await business_records.districts_for_town(db, town, include_closed)
    except ValueError as err:
        raise HTTPException(status_code=422, detail=str(err))
    except Exception as err:
        if "statement timeout" in str(err).lower():
            raise HTTPException(status_code=504, detail="Too many companies in that town to list its areas. Type a postcode instead.")
        raise
    return {"town": town.strip(), "districts": rows, "total": sum(r["count"] for r in rows)}


class GeocodeIn(BaseModel):
    ids: List[str] = []


@router.post("/geocode")
async def geocode_companies(body: GeocodeIn, db: AsyncSession = Depends(get_db)):
    """Map points for companies already on screen: {id: [lat, lng]} from each one's postcode.
    Free (postcode centres are public and cached); a company with no usable postcode is just left out."""
    from app.services import geocoding

    ids = list(dict.fromkeys(body.ids))[:200]
    if not ids:
        return {"points": {}}
    rows = (await db.execute(select(BusinessRecord.id, BusinessRecord.postcode).where(BusinessRecord.id.in_(ids)))).all()
    coords = await geocoding.geocode(db, [pc for _, pc in rows])
    points = {}
    for rid, pc in rows:
        pt = coords.get(geocoding.norm_postcode(pc))
        if pt:
            points[rid] = [pt[0], pt[1]]
    await db.commit()
    return {"points": points}


class ContactsIn(BaseModel):
    include_web: bool = False  # a live web lookup for website/phone (1 Leads credit when something is found)
    refresh_web: bool = False
    find_site_only: bool = False  # the lookup is only to find the company's website for an email search: not charged on its own


@router.post("/companies/{company_id}/contacts")
async def company_contacts(company_id: str, body: ContactsIn, db: AsyncSession = Depends(get_db)):
    """Contacts on demand for one company from the store. Layers, each labelled by source:
    registry officers (verified, free), what the record already holds (with its trust tier), and --
    only when asked -- a web lookup, shown as web and never mixed into the registry fields.
    Emails for a named officer are found one person at a time with the existing email finder."""
    from app.services import company_contacts as CC, lead_filters

    biz = (await db.execute(select(BusinessRecord).where(BusinessRecord.id == company_id))).scalars().first()
    if biz is not None:
        await DA.guard(db, biz)  # a company outside this person's areas is refused, with a clear message
    if not biz:
        raise HTTPException(status_code=404, detail="That company isn't in the company store.")
    registry_checked = False
    if CC.people_stale(biz):
        registry_checked = await CC.refresh_from_registry(db, biz)
    web: Optional[Dict[str, Any]] = None
    if body.include_web:
        await _can_research(db)
        try:
            web = await CC.web_contacts(db, biz, refresh=body.refresh_web)
        except Exception:
            raise HTTPException(status_code=502, detail="The web lookup didn't finish. Nothing was charged; try again in a minute.")
        if not body.find_site_only and web and not (web.get("cached") or web.get("from_saved")):
            CC.note_lookup(biz, "email", bool(web.get("emails") or biz.email))
    else:
        saved = (biz.raw_data or {}).get("contacts_web") or {}  # an earlier lookup is shown again free: it is already paid for
        if saved.get("guardrail") and (saved.get("website") or saved.get("phones") or saved.get("emails")):
            web = {**{k: v for k, v in saved.items() if k not in ("audit", "ledger")}, "found": True, "cached": True}
    if web and web.get("found") and not (web.get("cached") or web.get("from_saved")) and not body.find_site_only:
        # Charged together with what was found (one commit): if the charge fails everything is rolled back and nothing paid-for is kept.
        # The key makes a double-click or a second tab free for a day, held in the database (credit entries), not in memory.
        if not await _charge_leads(db, 1, f"Contacts for {biz.name}", once=f"{biz.id}:contacts", window_days=1):
            await _charge_failed(db)
    await db.commit()
    from app.services import person_emails as PE

    officers = PE.attach(CC.active_officers(biz.officers), await PE.kept_for(db, biz.id))
    return {
        "company": await RV.mask_one(db, lead_filters.card(biz)),
        "officers": officers,
        "controllers": CC.controllers(biz.significant_control),
        "recent_leavers": CC.recent_leavers(biz.officers),
        "officers_note": "" if officers else (
            "The registry lists no current officers for this company." if (biz.officers or registry_checked)
            else "Couldn't reach the public register to read this company's people just now. Try again later."),
        "stored": await _stored(db, biz),
        "web": web,
    }


class FindIn(BaseModel):
    kind: str = "website"  # "website" or "phone": each button looks for its own thing and is charged only when it finds that
    hint: str = ""  # extra words from the person when the first search could not be sure; searched again with them


@router.post("/companies/{company_id}/find-website")
async def find_company_website(company_id: str, body: FindIn = FindIn(), db: AsyncSession = Depends(get_db)):
    """One click from a result row that has no website: look on the open web first (1 Leads credit, only when a website or
    phone is found), and if that finds no website, the deeper search (its own price, only when it finds one). Nothing is
    charged for a miss. What the web finds stays labelled as web; the deeper search fills only empty fields
    and never replaces what the registry holds. Shown to the user as "web" and "deeper search", never by vendor name."""
    from app.services import company_contacts as CC, lead_filters

    biz = (await db.execute(select(BusinessRecord).where(BusinessRecord.id == company_id))).scalars().first()
    if biz is not None:
        await DA.guard(db, biz)  # a company outside this person's areas is refused, with a clear message
    if not biz:
        raise HTTPException(status_code=404, detail="That company isn't in the company store.")
    from app.services import site_check

    if body.kind == "phone":
        return await _find_phone(db, biz, body.hint)
    if body.kind == "email":
        return await _find_email(db, biz, body.hint)
    if lead_filters.card(biz)["website"]:
        return {"found": True, "source": "stored", "charged": 0, "note": "", "company": await RV.mask_one(db, lead_filters.card(biz))}
    if not body.hint and CC.missed_recently(biz, "website"):
        return _recent_miss(biz, "website", await RV.mask_one(db, lead_filters.card(biz)))
    await _can_research(db)
    charged, note, source = 0, "", ""
    try:
        web = await CC.web_contacts(db, biz, want="website", hint=body.hint)
    except Exception:
        web = None
        note = "The web lookup didn't finish just now."
    if web and web.get("closed"):
        return {"found": False, "source": "", "charged": 0, "company": await RV.mask_one(db, lead_filters.card(biz)),
                "note": f"This company appears to have closed ({web.get('reason', 'the register says so')}). Nothing was charged."}
    if web and web.get("website") and not web.get("guardrail") and not site_check.plausible_site(biz.name, web["website"]):
        web = {**web, "website": ""}  # a lookup stored before the guardrail may hold a register or directory page
    found_web = bool(web and web.get("found") and web.get("website"))  # a phone that turns up on the way is kept, but only a website is charged here
    if found_web:
        source = "web"
        if not web.get("cached"):  # a result the earlier combined search held back is paid for now, when it is first shown
            if not await _charge_leads(db, 1, f"Website for {biz.name}", once=f"{biz.id}:website"):
                await _charge_failed(db)
            charged += 1
        else:
            await db.commit()
    if not (lead_filters.card(biz)["website"] or (web or {}).get("website")):
        try:
            await _can_deep_search(db)
            place = await search_deeper(f"{biz.name} {biz.region or ''}".strip(), name=biz.name, postcode=biz.postcode or "", domain=biz.domain or "", want="website")
        except HTTPException:
            place = None
            note = "Nothing found on the web, and there are not enough credits for the deeper search."
        except Exception as err:  # a vendor error is a miss that did not finish: no 500, and the miss is not remembered
            logger.warning("find-website: deeper search failed for %r: %s", biz.name, err)
            place = None
            note = "The deeper search didn't finish just now. Nothing was charged."
        if place and not site_check.same_business(biz.name, place.get("name") or ""):
            logger.info("find-website: deeper search returned a different business for %r: %r", biz.name, place.get("name"))
            place = None
        elif not place:
            logger.info("find-website: nothing for %r on the web (web found %s); deeper search %s", biz.name, bool(web and web.get("found")),
                        "returned nothing or is not switched on")
        from app.services import web_harness

        confirmed = _vouched(place, await web_harness.confirm_place(biz.name, biz.postcode or "", place, biz.registration_number or "") if place else {})
        if place and not confirmed:
            logger.info("find-website: the deeper search named a site for %r but it could not be confirmed on the site itself", biz.name)
        from app.services import listing_pages as _LPG

        booking = _LPG.booking_label(place.get("website") or "") if place else ""
        if booking and place.get("postcode_match") and not confirmed.get("website"):
            # a booking-platform page is the company's listing, never its website: kept labelled, and not charged as a website
            _LPG.keep(biz, {"url": place["website"], "site": booking, "kind": "booking", "confirmed": True, "how": "the deeper search lists it for this company at its postcode",
                            "why": f"The deeper search lists this {booking} page for the company at its postcode", "also_seen": {}, "at": datetime.utcnow().isoformat() + "Z"})
            await db.commit()
        if confirmed.get("website"):
            try:
                # The place ID is kept as the reference. The website (and phone) are kept because the company's own site shows them.
                await _keep_place(db, biz, place, confirmed)
                if not await _charge_deep_search(db, f"Deeper search: {biz.name}", once=f"{biz.id}:website"):  # kept and charged in one commit
                    await _charge_failed(db, deep=True)
                charged += 1
                source = "deep"
                await RV.open_one(db, biz.id, "website")  # paid for by the deeper search, so it is shown without another click
            except ValueError:
                pass
    await db.refresh(biz)
    card = lead_filters.card(biz)
    got = bool(card["website"] or card["web_website"])
    if got or not note:  # a lookup that did not finish proves nothing, so only a finished one is remembered
        CC.note_lookup(biz, "website", got)
        await db.commit()
        card = lead_filters.card(biz)
    listing = card.get("listing_page") or {}
    if not got and listing.get("url"):
        shown = "the company's page" if listing.get("confirmed") else "a page that looks like the company's (not confirmed)"
        note = f"No website of its own found. Found {shown} on {listing['site']}. Nothing was charged for it."
    elif not got and not note and not _options(biz, "website", got):
        note = "Nothing confirmed for the website yet. We searched the web, read the company's own pages and ran the deep web search. Add details and search again." + _closest(web)
    await CP.sync_safely(db, biz)  # every website, phone, email and page found is also listed, searchable, on its own
    forget_pages()  # the rows that were remembered no longer show this company's details
    return {"found": got, "source": source, "charged": charged, "note": note, "company": await RV.mask_one(db, card),
            "options": _options(biz, "website", got), "listing": listing}


async def _charge_failed(db: AsyncSession, deep: bool = False) -> None:
    """The charge for a find did not go through and what was found was rolled back with it. Out of credits gives the normal 402; anything else a 502."""
    await (_can_deep_search(db) if deep else _can_research(db))
    raise HTTPException(status_code=502, detail="We couldn't take the credit just now, so nothing was kept and nothing was charged. Try again in a minute.")


def _recent_miss(biz: BusinessRecord, kind: str, company: Dict[str, Any]) -> Dict[str, Any]:
    """The answer when this company was searched for this field in the last day and nothing turned up: no new paid search."""
    return {"found": False, "source": "", "charged": 0, "company": company, "options": _options(biz, kind, False),
            "note": f"We looked for the {kind} a short while ago and found nothing, so nothing was searched or charged. Add details to search again, or try tomorrow."}


def _closest(web: Optional[Dict[str, Any]]) -> str:
    """Why a lookup found no website, in a sentence: the closest site it saw and what held it back. Empty when the lookup did not run."""
    from app.services import guardrail as G

    if not web:
        return ""
    sites = sorted((a for a in (web.get("audit") or []) if a.get("field") == "website"), key=lambda a: -a.get("score", 0))
    if not sites:
        return " The web search came back with no site that looked like theirs, only directories or other businesses."
    a = sites[0]
    if a.get("rejected"):
        return f" The closest was {a['value']}, left out because {a['rejected']}."
    return f" The closest was {a['value']}, but its match score ({a['score']}) was under the {G.THRESHOLD} needed to be sure it is theirs."


@router.get("/companies/{company_id}/profile")
async def company_profile(company_id: str, db: AsyncSession = Depends(get_db)):
    """Everything we hold about one company, for the company page. Officers are read from the registry the first time (free, saved for next time)."""
    from app.services import company_contacts as CC, company_profile as CP

    biz = (await db.execute(select(BusinessRecord).where(BusinessRecord.id == company_id))).scalars().first()
    if biz is not None:
        await DA.guard_view(db, biz)  # outside this person's areas and not saved by the organisation: refused
    if not biz:
        raise HTTPException(status_code=404, detail="That company isn't in the company store.")
    if CP.is_registry_company(biz) and CC.people_stale(biz):  # a read that saves: free and idempotent, it only fills the registry's people the first time
        try:
            await CC.refresh_from_registry(db, biz)
            await db.commit()
        except Exception as err:  # the page still opens with what is stored
            logger.info("company page: registry people not read for %s: %s", company_id, err)
    return {"company": await CP.build(db, biz)}


@router.get("/companies/{company_id}/news")
async def company_news(company_id: str, db: AsyncSession = Depends(get_db)):
    """Phase 7e: one recent news line, only for companies that fit well (see company_news)."""
    from app.services import company_news as CN, company_profile as CP, fit_score as FS, icp as ICP

    biz = (await db.execute(select(BusinessRecord).where(BusinessRecord.id == company_id))).scalars().first()
    if biz is not None:
        await DA.guard_view(db, biz)  # outside this person's areas and not saved by the organisation: refused
    if not biz:
        raise HTTPException(status_code=404, detail="That company isn't in the company store.")
    ctx = await ICP.context(db)
    fit = FS.fit(biz, ctx[0], FS.signals(biz), FS.contacts_of(biz), ctx[1]) if ctx else None
    out = await CN.news_for(db, biz, (fit or {}).get("score"))
    await db.commit()
    return out


GOOGLE_VIEW_FALLBACK_SEARCH = True  # when a company has no stored place ID, one text search finds it (only the ID is kept); False turns that off
GOOGLE_VIEW_PER_HOUR = 120  # per organisation
_GOOGLE_VIEW_HITS: Dict[str, List[float]] = {}


def _google_view_slot(org: str) -> bool:
    """True and counted when the organisation is under its hourly limit for live Google views."""
    import time

    now = time.time()
    hits = [t for t in _GOOGLE_VIEW_HITS.get(org, []) if now - t < 3600]
    if len(hits) >= GOOGLE_VIEW_PER_HOUR:
        _GOOGLE_VIEW_HITS[org] = hits
        return False
    hits.append(now)
    _GOOGLE_VIEW_HITS[org] = hits
    return True


def _stored_place_id(biz: Optional[BusinessRecord]) -> str:
    for key in (biz.raw_data or {}) if biz else ():
        if str(key).startswith("google_places:"):
            return str(key).split(":", 1)[1]
    return ""


@router.get("/companies/{company_id}/google-view")
async def company_google_view(company_id: str, response: Response, db: AsyncSession = Depends(get_db)):
    """The live "Google" block on a company: details fetched from Google now, shown, never saved or exported.
    1 credit once per company per 24 hours, and only when Google answers. company_id is a shared company id or one of this
    organisation's saved account ids."""
    from app.core.tenancy import current_org
    from app.services import credits as K
    from app.services.enrichment_service import google_place_details

    response.headers["Cache-Control"] = "no-store"
    biz = (await db.execute(select(BusinessRecord).where(BusinessRecord.id == company_id))).scalars().first()
    acct = None
    if not biz:
        acct = (await db.execute(select(LeadAccount).where(LeadAccount.id == company_id))).scalars().first()  # row-level security hides other organisations' accounts
        if not acct:
            raise HTTPException(status_code=404, detail="That company isn't in the company store.")
        if acct.business_record_id:
            biz = (await db.execute(select(BusinessRecord).where(BusinessRecord.id == acct.business_record_id))).scalars().first()
    org = current_org()
    if biz is not None or acct is not None:
        await DA.guard_account(db, acct, biz) if acct is not None else await DA.guard(db, biz)
    await DA.require_google(db)  # 403 google_off when an admin switched Google details off for this person
    from app.services import source_access as SA

    google = await SA.access("google", org_id=org)
    if not google.allowed:
        raise HTTPException(status_code=403, detail="Google details are not available for your organisation.")
    if not _google_view_slot(org):
        raise HTTPException(status_code=429, detail="You have opened a lot of Google details this hour. Try again later.")
    ok, why = (True, "") if not google.charge else await K.can_start(db, "google_view")  # the company's own key costs it no credits
    if not ok:
        raise HTTPException(status_code=402, detail=why)

    note = "Shown live from Google. It is not stored and cannot be downloaded."
    empty = {"found": False, "details": None, "attribution": "Google", "note": note, "credits_charged": 0}
    place_id = _stored_place_id(biz)
    if not place_id and GOOGLE_VIEW_FALLBACK_SEARCH:
        name = (biz.name if biz else acct.name) or ""
        postcode = (getattr(biz, "postcode", "") if biz else "") or getattr(acct, "postcode", "") or ""
        found = await search_google_places(name, name=name, postcode=postcode)
        place_id = (found or {}).get("place_id") or ""
        if place_id and biz:
            try:  # only the ID is kept, in the same shape as a deeper search files it
                await _keep_place(db, biz, {"place_id": place_id}, {})
                await db.commit()
            except Exception as err:
                await db.rollback()
                logger.info("google view: place id not kept for %s: %s", company_id, type(err).__name__)
    if not place_id:
        return empty
    details = await google_place_details(place_id)
    if not details:
        return empty

    ref, charged = f"gview:{company_id}", 0
    try:
        from app.api.enrichment import _once_db_lock, _once_lock

        async with _once_lock(ref):
            await _once_db_lock(db, ref)
            if google.charge and not await K.charged_recently(db, ref, "google_view", days=1):
                charged = await K.charge(db, "google_view", 1, ref, "Google details view")
            await db.commit()
    except Exception as err:
        await db.rollback()
        logger.warning("google view: charge failed: %s", type(err).__name__)
        raise HTTPException(status_code=402, detail=why or "Your credits have run out. Top up to see Google details.")
    return {"found": True, "details": details, "attribution": "Google", "note": note, "credits_charged": charged}


class GoogleGroupIn(BaseModel):
    filters: Dict[str, Any] = {}


@router.post("/search/google-group")
async def search_google_group(body: GoogleGroupIn, response: Response, db: AsyncSession = Depends(get_db)):
    """D-22: what Google lists for this search that no register here does. View only: no ids, nothing saved, counted or exported.
    Charged like a Google details view, once a day for the same search, and only when there is something to show."""
    from app.api.enrichment import _once_db_lock, _once_lock
    from app.core.tenancy import current_org
    from app.services import credits as K
    from app.services import google_group as GG
    from app.services import source_access as SA

    response.headers["Cache-Control"] = "no-store"
    _refuse_bad_filters(body.filters)
    f = business_records.normalize_filters(body.filters)
    org = current_org()
    await DA.require_google(db)
    google = await SA.access("google", org_id=org)
    if not google.allowed:
        raise HTTPException(status_code=403, detail="Google details are not available for your organisation.")
    policy = await TP.effective(db)
    try:
        GG.check_rules(f, policy)
        place, words = GG.place_of(f), GG.looked_for(f)
    except GG.Refused as err:
        raise HTTPException(status_code=422, detail=str(err))
    ok, why = (True, "") if not google.charge else await K.can_start(db, "google_view")
    if not ok:
        raise HTTPException(status_code=402, detail=why)
    if not _google_view_slot(org):
        raise HTTPException(status_code=429, detail="You have opened a lot of Google details this hour. Try again later.")
    where = GG.places.label(place)
    found, outcome = await GG.ask_google(f"{words} in {where}", place)
    if found is None:
        logger.info("google group: no answer (%s)", outcome)
        raise HTTPException(status_code=503, detail="Google did not answer. You have not been charged. Try again later.")
    shown = await GG.rows(db, f, place, policy, found)
    charged = 0
    if shown and google.charge:
        ref = "ggroup:" + hashlib.sha256(f"{words.lower()}|{where}".encode()).hexdigest()[:24]
        try:
            async with _once_lock(ref):
                await _once_db_lock(db, ref)
                if not await K.charged_recently(db, ref, "google_view", days=1):
                    charged = await K.charge(db, "google_view", 1, ref, "Google list for a search")
                await db.commit()
        except Exception as err:
            await db.rollback()
            logger.warning("google group: charge failed: %s", type(err).__name__)
            raise HTTPException(status_code=402, detail="Your credits have run out. Top up to see Google's list.")
    return {"rows": shown, "looked_for": words, "place": where, "attribution": "Google", "note": GG.NOTE, "credits_charged": charged,
            "no_staff_figures": bool({"employees_min", "employees_max", "size_bands"} & set(f))}


class PersonEmailIn(BaseModel):
    name: str  # the officer's name as the register gives it: the key the found email is kept under
    first_name: str
    last_name: str


@router.post("/companies/{company_id}/person-email")
async def find_person_email(company_id: str, body: PersonEmailIn, db: AsyncSession = Depends(get_db)):
    """The Find email button next to one director. The finder searches with the company's name, plus its website when we know one.
    1 credit only when it finds one. What this organisation found is kept and shown again on load; asking again for the same person is free."""
    from app.core.tenancy import current_org
    from app.services import person_emails as PE
    from app.services.enrichment_waterfall import lookup_person_waterfall

    biz = (await db.execute(select(BusinessRecord).where(BusinessRecord.id == company_id))).scalars().first()
    if biz is not None:
        await DA.guard(db, biz)  # a company outside this person's areas is refused, with a clear message
    if not biz:
        raise HTTPException(status_code=404, detail="That company isn't in the company store.")
    kept = await PE.kept_one(db, biz.id, body.name)
    if kept and kept.email:
        return {"found": True, **PE.shown(kept), "verification_status": kept.status or "", "kept": True, "charged": 0}
    res = await lookup_person_waterfall(db=db, org_id=current_org(), first_name=body.first_name, last_name=body.last_name,
                                        company_name=biz.name, domain=PE.finder_domain(biz))
    if res.get("error") == "insufficient_credits":
        raise HTTPException(status_code=402, detail=res["detail"])
    if res.get("error") in ("bad_input", "not_configured"):
        raise HTTPException(status_code=400 if res["error"] == "bad_input" else 503, detail=res["detail"])
    if not (res.get("found") and res.get("email")):
        return {"found": False, "charged": 0}
    await PE.keep(db, biz.id, body.name, body.first_name, body.last_name, res["email"], res.get("verification_status", ""), res.get("source", ""))
    await db.commit()
    return {"found": True, "email": res["email"], "status": res.get("verification_status", ""), "verification_status": res.get("verification_status", ""),
            "kept": False, "charged": 1}


class JourneyIn(BaseModel):
    journey_id: str


@router.post("/companies/{company_id}/add-to-journey")
async def company_add_to_journey(company_id: str, body: JourneyIn, db: AsyncSession = Depends(get_db)):
    """Saves the company if it is not saved yet and puts it in a journey. The person to write to is the saved contact, else the first director on the register."""
    from app.core.tenancy import current_org
    from app.models.models import EmailCampaign
    from app.services import company_contacts as CC, journeys as J, lead_filters

    biz = (await db.execute(select(BusinessRecord).where(BusinessRecord.id == company_id))).scalars().first()
    if biz is not None:
        await DA.guard(db, biz)  # a company outside this person's areas is refused, with a clear message
    if not biz:
        raise HTTPException(status_code=404, detail="That company isn't in the company store.")
    camp = (await db.execute(select(EmailCampaign).where(EmailCampaign.id == body.journey_id))).scalars().first()
    if not camp:
        raise HTTPException(status_code=404, detail="That email campaign isn't there any more.")
    lead = (await db.execute(select(LeadAccount).where(LeadAccount.business_record_id == biz.id).limit(1))).scalars().first()
    if not lead:
        card = lead_filters.card(biz)
        await save_accounts(db, AccountsIn(accounts=[AccountIn(name=biz.name, website=card["website"] or card["web_website"], phone=card["phone"] or card["web_phone"], email=card["email"] or card["web_email"],
                                                          industry=card["industry"], region=card["region"], source="scout", business_record_id=biz.id)], list_name="Unsorted"), "")
        lead = (await db.execute(select(LeadAccount).where(LeadAccount.business_record_id == biz.id).limit(1))).scalars().first()
    if not lead:
        raise HTTPException(status_code=400, detail="This company couldn't be saved, so it can't be added.")
    first = (CC.active_officers(biz.officers) or [{}])[0]
    names = contact_names.merge_names(lead.contact_name) if (lead.contact_name or "").strip() else {k: first.get(k, "") for k in ("first_name", "last_name")}
    card = lead_filters.card(biz)
    person = {"email": lead.email or card["email"] or card["web_email"] or "", **names, "company": biz.name, "lead_id": lead.id}
    out = await J.enrol(db, camp, [person], current_org())
    await db.commit()
    if not out["added"]:
        why = next((k for k, n in out["skipped"].items() if n), "")
        words = {"invalid": "It has no email address yet, so an email campaign can't write to it. Find one first.", "duplicate": "It is already in that email campaign.",
                 "do_not_email": "It is on your do-not-email list.", "in_another_journey": "It is already in another running email campaign.", "no_contact": "It has no contact details."}
        raise HTTPException(status_code=400, detail=words.get(why, "It couldn't be added."))
    return {"added": out["added"], "journey": camp.name, "status": camp.status}


async def _email_through_google(db: AsyncSession, biz: BusinessRecord, hint: str) -> bool:
    """Last resort for a company email: Google's listing for the company (only one whose name matches), then the address that listing's own
    website publishes. Only an address on that website's own domain is kept, so it is the company's and never a third party's. Charged as a
    deep search, and only when an address is found."""
    from app.services import enrichment_service as ES, guardrail as G, site_check

    try:
        await _can_deep_search(db)
    except HTTPException:
        return False
    try:
        place = await search_deeper(f"{biz.name} {biz.region or ''}".strip(), name=biz.name, postcode=biz.postcode or "", domain=biz.domain or "", want="website")
    except Exception as err:
        logger.warning("find-email: deeper search failed for %r: %s", biz.name, err)
        return False
    site = (place or {}).get("website") or ""
    if not site or not site_check.same_business(biz.name, place.get("name") or ""):
        return False
    own = G.registered_domain(site)
    crawled = await ES.crawl_homepage_contacts(site)
    on_site = [e for e in crawled.get("emails") or [] if own and G.registered_domain("https://" + e.split("@")[-1]) == own]
    from app.services import optouts

    opted_out, _ = await optouts.blocked(db, on_site, [])
    emails = [e for e in on_site if is_role_inbox(e) and optouts.clean_email(e) not in opted_out]  # a named person's address is never shown
    raw = dict(biz.raw_data or {})
    if not emails:
        if any(not is_role_inbox(e) for e in on_site):
            raw["contacts_web"] = {**(raw.get("contacts_web") or {}), "named_email_hidden": True}
            biz.raw_data = raw
            await db.commit()
        return False
    web = dict(raw.get("contacts_web") or {})
    web.update({"emails": emails[:1], "source": "web", "guardrail": True, "verified": False, "fetched_at": datetime.utcnow().isoformat() + "Z"})
    raw["contacts_web"] = web
    biz.raw_data = raw
    if not await _charge_deep_search(db, f"Deeper search: {biz.name}", once=f"{biz.id}:email"):  # kept and charged in one commit
        await _charge_failed(db, deep=True)
    await RV.open_one(db, biz.id, "email")
    return True


async def _find_email(db: AsyncSession, biz: BusinessRecord, hint: str = "") -> Dict[str, Any]:
    """The Find email button on a company: the web lookup's email for the company itself (1 credit if it finds one, nothing for a miss)."""
    from app.services import company_contacts as CC, lead_filters

    have = lead_filters.card(biz)
    if have["email"] or have["web_email"]:
        return {"found": True, "source": "stored", "charged": 0, "note": "", "company": await RV.mask_one(db, have)}
    if not hint and CC.missed_recently(biz, "email"):
        return _recent_miss(biz, "email", await RV.mask_one(db, have))
    await _can_research(db)
    try:
        web = await CC.web_contacts(db, biz, want="email", hint=hint)
    except Exception:
        return {"found": False, "source": "", "charged": 0, "company": await RV.mask_one(db, have), "note": "The web lookup didn't finish just now. Nothing was charged."}
    if web.get("closed"):
        return {"found": False, "source": "", "charged": 0, "company": await RV.mask_one(db, have),
                "note": f"This company appears to have closed ({web.get('reason', 'the register says so')}). Nothing was charged."}
    got = bool(web.get("emails"))
    source, person = ("web" if got else ""), ""
    charged = 0
    if got and not web.get("cached"):  # a result the earlier combined search held back is paid for now, when it is first shown
        if not await _charge_leads(db, 1, f"Email for {biz.name}", once=f"{biz.id}:email"):
            await _charge_failed(db)
        charged = 1
    elif not got:
        # Stage 2: the company published no address, so ask the email finders (cheapest first, two at most) for its directors.
        hit = await _email_from_people(db, biz)
        if hit:
            from app.services import person_emails as PE

            await CC.keep_person_email(db, biz, hit[0], hit[1])
            names = CC.split_officer_name(hit[1])
            await PE.keep(db, biz.id, hit[1], names["first_name"], names["last_name"], hit[0], "verified", "")  # paid for here, so the person's own row shows it too
            got, source, person = True, "people", hit[1]
            if not await _charge_leads(db, 1, f"Email for {biz.name}", once=f"{biz.id}:email"):
                await _charge_failed(db)
            charged = 1
        else:
            if await _email_through_google(db, biz, hint):  # Stage 3: Google's listing, then the address its own site publishes
                got, source, charged = True, "deep", 1
    CC.note_lookup(biz, "email", got)
    await db.commit()
    await CP.sync_safely(db, biz)
    shown = _options(biz, "email", got)
    named = not got and (bool(web.get("named_email_hidden")) or bool(((biz.raw_data or {}).get("contacts_web") or {}).get("named_email_hidden")))
    return {"found": got, "source": source, "person": person, "charged": charged, "options": shown, "company": await RV.mask_one(db, lead_filters.card(biz)),
            "named_email_hidden": named,
            "note": "" if got or shown else NAMED_EMAIL_NOTE if named else "Nothing confirmed for the email yet. We searched the web, read the company's own pages and asked the email finders for its directors. Add details and search again."}


NAMED_EMAIL_NOTE = ("This company's website lists only a named person's email address. We don't show personal addresses found on websites, "
                    "so nothing was charged. Use Find email on the people at this company, or call them.")


EMAIL_PEOPLE = 2  # directors asked about when the company itself published no address: a miss costs two finder calls each at most


async def _email_from_people(db: AsyncSession, biz: BusinessRecord):
    """(address, person's name) for a current director whose work email a finder verified, else None. Only a verified address is taken:
    a catch-all guess is never shown as theirs. Nothing is charged here; the caller charges once when this finds one."""
    from app.core.tenancy import current_org
    from app.services import company_contacts as CC
    from app.services.enrichment_waterfall import lookup_person_waterfall

    people = [o for o in CC.active_officers(biz.officers) if o.get("first_name") and o.get("last_name")][:EMAIL_PEOPLE]
    domain = (biz.domain or "").strip() or _domain(biz.website or "")
    for o in people:
        try:
            res = await lookup_person_waterfall(db, current_org(), o["first_name"], o["last_name"], biz.name, domain, bill=False)
        except Exception as err:  # one finder failing must not end the search
            logger.info("find-email: the finders did not answer for %r: %s", biz.name, err)
            continue
        if res.get("error") in ("not_configured", "insufficient_credits"):
            return None
        if res.get("found") and res.get("verification_status") == "verified" and res.get("email"):
            return res["email"], o["name"]
    return None


def _vouched(place: Optional[Dict[str, Any]], confirmed: Dict[str, Any]) -> Dict[str, Any]:
    """What the deeper search may keep, with where each value came from under "sources". What the company's own site shows is kept as
    "website". Google's own phone and website are never kept (Google's terms): they only led us to the site that was read. Apollo's
    values at the company's postcode are kept as internal data, marked "apollo"."""
    from app.services import company_contacts as CC

    out = dict(confirmed or {})
    sources = {k: "website" for k in ("website", "phone") if out.get(k)}
    if place and place.get("via") == "apollo" and place.get("postcode_match") and place.get("name_match", True):
        if not out.get("website") and place.get("website") and not site_check.is_listing_host(place["website"]):
            out["website"] = place["website"]  # a booking platform or directory page is a listing, never the company's website
            sources["website"] = "apollo"
        if not out.get("phone") and place.get("phone") and CC.is_uk_phone(place["phone"]):
            out["phone"] = place["phone"]
            sources["phone"] = "apollo"
    if out:
        out["sources"] = sources
    return out


async def _file_place(db: AsyncSession, ident: Dict[str, Any], place: Dict[str, Any], confirmed: Dict[str, Any]) -> BusinessRecord:
    """File a deeper-search answer on the shared record. A Google place keeps only its place ID: the phone and website are Google's
    content, so they never reach a shared column. What the company's own site confirmed is filed as its own source. Apollo keeps its
    whole answer (internal data, never exported)."""
    via = place.get("via") or "google_places"
    source_id = f"{via}:{place['place_id']}"
    sources = confirmed.get("sources") or {}
    own = {k: confirmed[k] for k in ("website", "phone") if confirmed.get(k) and sources.get(k, "website") == "website"}
    kept = {k: confirmed[k] for k in ("website", "phone") if confirmed.get(k) and k not in own}
    if via == "google_places":
        shared = await business_records.upsert(db, source_id=source_id, source_type=via, confidence_tier="scraped", data={**ident, "raw": {"place_id": place["place_id"]}})
    else:
        data = {**ident, **kept}
        if place.get("raw"):
            data["raw"] = place["raw"]  # everything Apollo returned about the company is kept under its own source, not just the two details used
        shared = await business_records.upsert(db, source_id=source_id, source_type=via, confidence_tier="scraped", data=data)
    if own:
        shared = await business_records.upsert(db, source_id=f"website_confirmed:{place['place_id']}", source_type="website_confirmed", confidence_tier="scraped", data={**ident, **own})
    return shared


async def _keep_place(db: AsyncSession, biz: BusinessRecord, place: Dict[str, Any], confirmed: Dict[str, Any]) -> None:
    """Save what the company's own site confirmed from a deeper search. It goes on the company the person is looking at: the shared
    record the search is filed under is matched by name and postcode, and a register row without a registration number would
    otherwise get a second, separate record while its own row stayed empty."""
    ident = {"name": biz.name, "registration_number": biz.registration_number, "postcode": biz.postcode, "region": biz.region}
    shared = await _file_place(db, ident, place, confirmed)
    if shared.id != biz.id:
        raw = dict(biz.raw_data or {})
        for key, val in (shared.raw_data or {}).items():
            if key.split(":")[0] in (place.get("via") or "google_places", "website_confirmed") and key.endswith(place["place_id"]):
                raw[key] = val  # the same source entries, not Google's content (there is none)
        biz.raw_data = raw
        if confirmed.get("website") and not (biz.website or "").strip():
            biz.website = _clean(confirmed.get("website"), 300)
            if not biz.domain:
                biz.domain = _domain(biz.website)
        if confirmed.get("phone") and not (biz.phone or "").strip():
            biz.phone = _phone(confirmed.get("phone"))
        biz.updated_at = datetime.utcnow()


async def _find_phone(db: AsyncSession, biz: BusinessRecord, hint: str = "") -> Dict[str, Any]:
    """The Find phone button: look for this company's phone only. A number we already hold is returned free. Otherwise the web lookup
    (1 credit if it finds a UK number), then the deeper search (its own price, only if it finds one). A miss costs nothing."""
    from app.services import company_contacts as CC, lead_filters

    if lead_filters.card(biz)["phone"] or lead_filters.card(biz)["web_phone"]:
        return {"found": True, "source": "stored", "charged": 0, "note": "", "company": await RV.mask_one(db, lead_filters.card(biz))}
    if not hint and CC.missed_recently(biz, "phone"):
        return _recent_miss(biz, "phone", await RV.mask_one(db, lead_filters.card(biz)))
    # An ended company is never looked up: ask the register itself (our copy can be weeks old), and stop before anything is charged.
    num = (biz.registration_number or "").strip()
    now_status = ((await company_check.live_status([num], limit=1, seconds=6.0)).get(num, {}).get("status") if num else "") or biz.status
    if company_check.is_ended(now_status):
        return {"found": False, "source": "", "charged": 0, "company": await RV.mask_one(db, lead_filters.card(biz)),
                "note": f"This company has ended ({now_status}). Nothing was looked up and nothing was charged."}
    await _can_research(db)
    charged, note, source = 0, "", ""
    try:
        web = await CC.web_contacts(db, biz, want="phone", hint=hint)
    except Exception:
        web = None
        note = "The web lookup didn't finish just now."
    if web and web.get("closed"):
        return {"found": False, "source": "", "charged": 0, "company": await RV.mask_one(db, lead_filters.card(biz)),
                "note": f"This company appears to have closed ({web.get('reason', 'the register says so')}). Nothing was charged."}
    if web and web.get("phones"):
        source = "web"
        if not web.get("cached"):  # a result the earlier combined search held back is paid for now, when it is first shown
            if not await _charge_leads(db, 1, f"Phone for {biz.name}", once=f"{biz.id}:phone"):
                await _charge_failed(db)
            charged += 1
        else:
            await db.commit()
    else:
        try:
            await _can_deep_search(db)
            place = await search_deeper(f"{biz.name} {biz.region or ''}".strip(), name=biz.name, postcode=biz.postcode or "", domain=biz.domain or "", want="phone")
        except HTTPException:
            place = None
            note = "Nothing found on the web, and there are not enough credits for the deeper search."
        except Exception as err:
            logger.warning("find-phone: deeper search failed for %r: %s", biz.name, err)
            place = None
            note = "The deeper search didn't finish just now. Nothing was charged."
        if place and not site_check.same_business(biz.name, place.get("name") or ""):
            logger.info("find-phone: deeper search returned a different business for %r: %r", biz.name, place.get("name"))
            place = None
        elif not place:
            logger.info("find-phone: nothing for %r on the web (web found %s); deeper search returned nothing or is not switched on",
                        biz.name, bool(web and web.get("found")))
        from app.services import web_harness

        confirmed = _vouched(place, await web_harness.confirm_place(biz.name, biz.postcode or "", place, biz.registration_number or "") if place else {})
        if place and not confirmed.get("phone"):
            logger.info("find-phone: the deeper search matched %r but %s", biz.name,
                        "its listing has no phone" if not place.get("phone") else "the number is not confirmed (no postcode match, and the company's own site does not show it)")
        if confirmed.get("phone"):
            try:
                await _keep_place(db, biz, place, confirmed)
                if not await _charge_deep_search(db, f"Deeper search: {biz.name}", once=f"{biz.id}:phone"):  # kept and charged in one commit
                    await _charge_failed(db, deep=True)
                charged += 1
                source = "deep"
                await RV.open_one(db, biz.id, "phone")
            except ValueError:
                pass
    await db.refresh(biz)
    card = lead_filters.card(biz)
    got = bool(card["phone"] or card["web_phone"])
    if got or not note:
        CC.note_lookup(biz, "phone", got)
        await db.commit()
        card = lead_filters.card(biz)
    if not got and not note and not _options(biz, "phone", got):
        note = "Nothing confirmed for the phone yet. We searched the web, read the company's own pages and ran the deep web search. Add details and search again."
    await CP.sync_safely(db, biz)
    forget_pages()
    return {"found": got, "source": source, "charged": charged, "note": note, "company": await RV.mask_one(db, card),
            "options": _options(biz, "phone", got)}


def _options(biz: BusinessRecord, kind: str, got: bool) -> List[Dict[str, Any]]:
    """The candidates the last lookup could not decide between, for the person to pick from. None once something was found."""
    return [] if got else list(((biz.raw_data or {}).get("lookup_options") or {}).get(kind) or [])


def lead_filters_card(biz: BusinessRecord) -> Dict[str, Any]:
    from app.services import lead_filters

    return lead_filters.card(biz)


async def saved_card(db: AsyncSession, record_id: Optional[str]) -> Optional[Dict[str, Any]]:
    """The Find Leads row for one company with your saved copy on top, so a screen can redraw it after a pick."""
    from app.services import contact_view as CV

    biz = await db.get(BusinessRecord, record_id) if record_id else None
    if biz is None:
        return None
    accounts = (await db.execute(select(LeadAccount).where(LeadAccount.business_record_id == biz.id))).scalars().all()
    card = CV.overlay_all([await RV.mask_one(db, lead_filters_card(biz))], accounts)[0]
    return {**card, "picks": card.get("picks") or {}, "pick_options": card.get("pick_options") or {}}


async def _stored(db: AsyncSession, biz: BusinessRecord) -> Dict[str, Any]:
    """The company panel's contact details: the same rule as the Find Leads row (contact_view), so both show the same phone and email.
    `sources` says where each one came from; `saved` is true when one of them is from your saved copy of the company."""
    from app.models.models import LeadAccount
    from app.services import contact_view as CV

    card = await RV.mask_one(db, lead_filters_card(biz))
    accounts = (await db.execute(select(LeadAccount).where(LeadAccount.business_record_id == biz.id))).scalars().all()
    card = CV.overlay_all([card], accounts)[0]
    return {"website": card["website"], "phone": card["phone"], "email": card["email"], "tier": biz.confidence_tier or "scraped",
            "closed": card.get("closed") or {}, "held": card.get("held") or [], "sources": card.get("field_sources") or {},
            "saved": bool(card.get("held")), "picks": card.get("picks") or {}}


class RevealIn(BaseModel):
    kind: str


async def _log_reveal(db: AsyncSession, detail: Dict[str, Any]) -> None:
    from app.core.tenancy import current_actor

    try:
        await audit.record(db, "reveal", actor_id=current_actor(), detail=detail)
        await db.commit()
    except Exception as err:
        logger.warning(f"[audit] reveal not logged: {err}")


@router.post("/companies/{company_id}/reveal")
async def reveal_contact(company_id: str, body: RevealIn, db: AsyncSession = Depends(get_db)):
    """Open a website, phone or email our registry holds. Free, once; it stays visible to this organisation after that."""
    biz = (await db.execute(select(BusinessRecord).where(BusinessRecord.id == company_id))).scalars().first()
    if biz is not None:
        await DA.guard(db, biz)  # a company outside this person's areas is refused, with a clear message
    if not biz:
        raise HTTPException(status_code=404, detail="That company isn't in the company store.")
    card = lead_filters_card(biz)
    if body.kind not in RV.KINDS or not card.get(body.kind):
        raise HTTPException(status_code=404, detail="We don't hold that for this company.")
    await RV.open_one(db, biz.id, body.kind)
    await _log_reveal(db, {"kind": body.kind, "companies": 1})
    return {"company": await RV.mask_one(db, card)}


class RevealManyIn(BaseModel):
    ids: List[str] = []


MAX_REVEAL_MANY = 500


@router.post("/companies/reveal-many")
async def reveal_many(body: RevealManyIn, db: AsyncSession = Depends(get_db)):
    """Open everything our registry holds for these companies, in one go. Free; it never charges credits."""
    ids = list(dict.fromkeys(i for i in body.ids if i))
    if len(ids) > MAX_REVEAL_MANY:
        raise HTTPException(status_code=400, detail=f"Open up to {MAX_REVEAL_MANY} companies at a time.")
    rows = (await db.execute(select(BusinessRecord).where(BusinessRecord.id.in_(ids)))).scalars().all() if ids else []
    before = await RV.opened(db, ids)
    seen = await RV.open_many(db, rows, before)
    await _log_reveal(db, {"kind": "all", "companies": len(seen - before)})
    return {"companies": await RV.mask(db, [lead_filters_card(b) for b in rows]), "opened": len(seen - before)}


class ChooseIn(BaseModel):
    kind: str  # website | phone | email | linkedin
    value: str
    person: str = ""  # linkedin only: the person's name, empty for the company's page
    action: str = "pick"  # pick | reject | paste. reject and paste are for LinkedIn and the social pages; neither charges


@router.post("/companies/{company_id}/choose")
async def choose_contact(company_id: str, body: ChooseIn, db: AsyncSession = Depends(get_db)):
    """The person checked the suggestions and confirmed the correct one. It is kept as the answer and counted: more confirmations raise its score,
    until the next lookup uses it without asking. A website, phone, email, LinkedIn or social pick is charged here, once: showing suggestions is free, so a
    search that ends with nothing chosen costs nothing."""
    from app.services import company_contacts as CC, contact_choices as CH, linkedin_lookup as LI

    biz = (await db.execute(select(BusinessRecord).where(BusinessRecord.id == company_id))).scalars().first()
    if biz is not None:
        await DA.guard(db, biz)  # a company outside this person's areas is refused, with a clear message
    if not biz:
        raise HTTPException(status_code=404, detail="That company isn't in the company store.")
    value = (body.value or "").strip()
    charged = 0
    if body.action not in ("pick", "reject", "paste"):
        raise HTTPException(status_code=422, detail="Unknown action.")
    if body.action != "pick":
        if body.kind == "linkedin":
            clean = LI.clean_url(value)
        elif body.kind in SL.NETWORKS:
            clean = SL.clean_url(body.kind, value)
        else:
            raise HTTPException(status_code=422, detail="That can only be done for LinkedIn and social pages.")
        if not clean:
            raise HTTPException(status_code=422, detail="That isn't a link to a page. Paste the address of their page.")
        if body.kind == "linkedin":
            (LI.reject if body.action == "reject" else LI.pasted)(biz, body.person, clean)
        else:
            (SL.reject if body.action == "reject" else SL.pasted)(biz, body.kind, clean)
        await db.commit()
        await CP.sync_safely(db, biz)  # a rejected page leaves the contact points and the remembered search rows too
        forget_pages()
        return {"found": body.action == "paste", "charged": 0, "value": clean, "company": await RV.mask_one(db, lead_filters_card(biz))}
    if body.kind == "linkedin":
        if not LI.allowed(biz, body.person, value):
            raise HTTPException(status_code=422, detail="That isn't one of the options that were shown. Look again.")
        LI.chosen(biz, body.person, value)
        kind_key = LI.entry_key(body.person)
        await db.commit()
        await _charge_leads(db, 1, f"LinkedIn for {biz.name}", "lead_social")
        charged = 1
    elif body.kind in SL.NETWORKS:
        if not SL.allowed(biz, body.kind, value):
            raise HTTPException(status_code=422, detail="That isn't one of the options that were shown. Look again.")
        SL.chosen(biz, body.kind, value)
        kind_key = body.kind
        await db.commit()
        await _charge_leads(db, 1, f"{body.kind.title()} for {biz.name}", "lead_social")
        charged = 1
    elif body.kind in RV.KINDS:
        shown = ((biz.raw_data or {}).get("lookup_options") or {}).get(body.kind) or []
        if value not in [o.get("value") for o in shown]:
            raise HTTPException(status_code=422, detail="That isn't one of the options that were shown. Look again.")
        raw = dict(biz.raw_data or {})
        cw = dict(raw.get("contacts_web") or {})
        chosen = next((o for o in shown if o.get("value") == value), {})
        from_google = "google" in " ".join([str(chosen.get("label") or ""), *[str(s) for s in chosen.get("sources") or []]]).lower()  # older suggestions came from Google
        if from_google:
            # Google's terms: its listing's phone, email or website may be shown live, never kept. A suggestion stored from Google before
            # that rule is dropped here, not saved: the person is told why and nothing is charged.
            raw["lookup_options"] = {**(raw.get("lookup_options") or {}), body.kind: [o for o in shown if o.get("value") != value]}
            biz.raw_data = raw
            await db.commit()
            raise HTTPException(status_code=422, detail="That suggestion came from Google's listing, which can be shown but not saved under "
                                                        "Google's terms. Check it on the company's own website and type it in instead.")
        cw.update({"guardrail": True, "source": "web", "verified": False, "by": "pick", "fetched_at": datetime.utcnow().isoformat() + "Z"})
        cw.setdefault("website", "")
        cw.setdefault("phones", [])
        cw.setdefault("emails", [])
        if body.kind == "website":
            cw["website"] = value
        elif body.kind == "phone":
            cw["phones"] = [value]
        else:
            cw["emails"] = [value]
        raw["contacts_web"] = cw
        raw["lookup_options"] = {**(raw.get("lookup_options") or {}), body.kind: []}
        biz.raw_data = raw
        business_records.refresh_rank(biz)
        CC.note_lookup(biz, body.kind, True)
        kind_key = body.kind
        await db.commit()
        await _charge_leads(db, 1, f"{body.kind.title()} for {biz.name}")
        charged = 1
    else:
        raise HTTPException(status_code=422, detail="Pick a website, phone, email or LinkedIn page.")
    await db.commit()
    picked_by = await CH.record(db, biz.id, kind_key, value)
    await CP.sync_safely(db, biz)
    forget_pages()
    return {"found": True, "charged": charged, "picked_by": picked_by, "company": await RV.mask_one(db, lead_filters_card(biz))}


@router.get("/companies/{company_id}/contact-points")
async def company_contact_points(company_id: str, db: AsyncSession = Depends(get_db)):
    """Every website, phone, email and social page any source gave us for this company, with which source and how sure. A phone, email or
    website the register holds stays hidden until it is opened (free, once), the same as in the company row. `shared_with` lists other
    company records holding the same page, phone or email: usually the same company saved twice."""
    biz = (await db.execute(select(BusinessRecord).where(BusinessRecord.id == company_id))).scalars().first()
    if biz is not None:
        await DA.guard_view(db, biz)  # outside this person's areas and not saved by the organisation: refused
    if not biz:
        raise HTTPException(status_code=404, detail="That company isn't in the company store.")
    points = await CP.for_company(db, company_id)
    if not points:  # a company nobody has looked at since the list was introduced: fill it from what the record already holds (idempotent: adds only what is missing)
        await CP.sync_safely(db, biz)
        points = await CP.for_company(db, company_id)
    seen = await RV.opened(db, [company_id])
    out: List[Dict[str, Any]] = []
    hidden = 0
    for p in points:
        # the same rule as the company card: anything the register or a bulk file or a directory source (Apollo, Google) gave stays hidden until opened;
        # only what this organisation's own web lookup or research found is shown
        if p["kind"] in RV.KINDS and p["source"] not in ("web", "research") and (company_id, p["kind"]) not in seen:
            hidden += 1
            out.append({**p, "value": "", "hidden": True})
        else:
            out.append(p)
    visible = {(p["kind"], p["value"]) for p in out if not p.get("hidden")}
    # another record sharing a still-hidden phone or email would confirm it, so it is listed only once the value itself is visible
    shared = [{**x, "value": x["value"] if x["kind"] in CP.PAGE_KINDS else ""} for x in await CP.shared_with(db, company_id)
              if x["kind"] in CP.PAGE_KINDS or (x["kind"], x["value"]) in visible]
    return {"points": out, "hidden": hidden, "shared_with": shared}


class LinkedinIn(BaseModel):
    first_name: str = ""
    last_name: str = ""  # both empty: the company's own page
    hint: str = ""


@router.post("/companies/{company_id}/find-linkedin")
async def find_linkedin(company_id: str, body: LinkedinIn = LinkedinIn(), db: AsyncSession = Depends(get_db)):
    """Look for the company's (or one person's) public LinkedIn page through a web search limited to linkedin.com. 1 Leads credit only when a page
    is found; a page already found is shown again free. When no result is clearly right, `options` holds the best few to pick from."""
    from app.services import linkedin_lookup as LI

    biz = (await db.execute(select(BusinessRecord).where(BusinessRecord.id == company_id))).scalars().first()
    if biz is not None:
        await DA.guard(db, biz)  # a company outside this person's areas is refused, with a clear message
    if not biz:
        raise HTTPException(status_code=404, detail="That company isn't in the company store.")
    person = {"first_name": body.first_name.strip(), "last_name": body.last_name.strip()} if (body.first_name or body.last_name) else None
    if person and not (person["first_name"] and person["last_name"]):
        raise HTTPException(status_code=422, detail="Both a first and a last name are needed to look for a person.")
    await _can_research(db)
    r = await LI.find(db, biz, person, hint=body.hint)
    await db.commit()
    charged = 0
    if r["url"] and r.get("searched"):  # suggestions alone are free: a pick is charged when it is made (choose_contact)
        await _charge_leads(db, 1, f"LinkedIn for {biz.name}", "lead_social")
        charged = 1
    note = "" if r["url"] or r["options"] else ("The search didn't finish just now. Nothing was charged." if r.get("failed") else "Nothing confirmed for LinkedIn yet. Add details and search again.")
    await CP.sync_safely(db, biz)
    forget_pages()  # the rows remembered for searches carry the links
    return {"found": bool(r["url"]), "url": r["url"], "options": r["options"], "charged": charged, "note": note}


class SocialIn(BaseModel):
    network: str = "linkedin"  # linkedin | facebook | x: each icon in the Links column looks for its own page
    hint: str = ""


async def _social_through_google(db: AsyncSession, biz: BusinessRecord, body: "SocialIn", r: Dict[str, Any]):
    """Last resort when the web search found no page: Google's listing for this company (only one whose name and place match), then the
    website that listing names is read for the company's own links. Charged as a deep search, and only when it finds the page.
    Returns (the lookup result, credits charged)."""
    from app.services import linkedin_lookup as LI
    from app.services import site_check

    try:
        await _can_deep_search(db)
    except HTTPException:
        return r, 0  # not switched on, or not enough credits: the person is told nothing was confirmed
    place = await search_deeper(f"{biz.name} {biz.region or ''}".strip(), name=biz.name, postcode=biz.postcode or "", domain=biz.domain or "", want="website")
    site = (place or {}).get("website") or ""
    if not site or not site_check.same_business(biz.name, place.get("name") or ""):
        return r, 0
    links = await SL.read_own_site(biz, site=site, force=True)
    if not links.get(body.network):
        return r, 0
    again = await (LI.find(db, biz) if body.network == "linkedin" else SL.find(db, biz, body.network))
    if not again["url"]:
        return r, 0
    await db.commit()
    await _charge_deep_search(db, f"Deeper search: {biz.name}", once=f"{biz.id}:{body.network}")
    return {**again, "searched": False}, 1


@router.post("/companies/{company_id}/find-social")
async def find_social(company_id: str, body: SocialIn, db: AsyncSession = Depends(get_db)):
    """Look for one public page of the company: LinkedIn, Facebook or X. Only that network is searched. 1 Leads credit when a page or close matches
    are found; a page already found is shown again free. Close matches (`options`) are for the person to choose from."""
    from app.services import linkedin_lookup as LI

    if body.network not in ("linkedin", *SL.NETWORKS):
        raise HTTPException(status_code=422, detail="Choose LinkedIn, Facebook or X.")
    biz = (await db.execute(select(BusinessRecord).where(BusinessRecord.id == company_id))).scalars().first()
    if biz is not None:
        await DA.guard(db, biz)  # a company outside this person's areas is refused, with a clear message
    if not biz:
        raise HTTPException(status_code=404, detail="That company isn't in the company store.")
    await _can_research(db)
    if not body.hint:  # the company's own website links to its pages: read that first (free); the web search is for what it does not link to
        await SL.read_own_site(biz)
    r = await (LI.find(db, biz, hint=body.hint) if body.network == "linkedin" else SL.find(db, biz, body.network, hint=body.hint))
    charged = 0
    if not (r["url"] or r["options"] or r.get("failed")):
        r, charged = await _social_through_google(db, biz, body, r)  # the web search found nothing: Google's listing for the company, then the site it names
    await db.commit()
    if r["url"] and r.get("searched"):  # suggestions alone are free: a pick is charged when it is made (choose_contact)
        await _charge_leads(db, 1, f"{body.network.title()} for {biz.name}", "lead_social")
        charged = 1
    label = "a LinkedIn page" if body.network == "linkedin" else f"{'an' if SL.NETWORKS[body.network]['label'][0] in 'AEIOUX' else 'a'} {SL.NETWORKS[body.network]['label']}"
    note = "" if r["url"] or r["options"] else ("The search didn't finish just now. Try again later." if r.get("failed") else f"Nothing confirmed for {label} yet. Add details and search again.")
    await CP.sync_safely(db, biz)
    forget_pages()
    return {"found": bool(r["url"]), "url": r["url"], "options": r["options"], "charged": charged, "note": note, "company": await RV.mask_one(db, lead_filters_card(biz))}


@router.get("/accounts")
async def list_accounts(retention: bool = False, db: AsyncSession = Depends(get_db)):
    q = select(LeadAccount).order_by(LeadAccount.created_at.desc())
    if retention:  # only the companies the 12-month retention sweep flagged
        q = q.where(LeadAccount.retention_flagged_at.isnot(None))
    # Every saved company is listed, inside the person's areas or not; those outside are flagged, and enriching them is refused.
    rows = (await db.execute(q)).scalars().all()
    # Companies saved before the automatic register check existed: read from our own register copy now (free), so they say Verified
    # instead of "Not checked" without any click. Once done, nothing is left to do on later visits.
    stale = [r for r in rows if r.business_record_id and (not r.verification or not r.eligibility)]
    from app.services import eligibility as _EL
    from app.services import send_readiness as _SR

    # Held for a quick choice before work emails at a company domain counted as ready: say ready now.
    stale += [r for r in rows if r.eligibility == _SR.QUICK and (r.eligibility_note or {}).get("by") != "user" and r not in stale
              and "@" in (r.email or "") and not _SR.is_webmail(r.email)]
    if stale:
        try:
            await _EL.classify(db, stale)
            await db.commit()
        except Exception as err:
            await db.rollback()
            logger.warning("back-fill of the register check failed: %s", err)
            rows = (await db.execute(q)).scalars().all()
    biz_ids = [r.business_record_id for r in rows if r.business_record_id]
    # The organisation's exclusion list applies to companies already saved too: nobody sees an excluded company, an admin included.
    from app.services import org_rules as _OR

    why_out = await _OR.excluded_reasons(db, rows) if biz_ids else {}  # shown with the company, never a reason to hide it
    registry_by_id: Dict[str, BusinessRecord] = {}
    if biz_ids:
        biz_rows = (await db.execute(select(BusinessRecord).where(BusinessRecord.id.in_(biz_ids)))).scalars().all()
        registry_by_id = {b.id: b for b in biz_rows}
    seen = await RV.opened(db, registry_by_id.keys())
    seen = await RV.open_for_saved(db, registry_by_id.values(), seen)  # saved to a list: what the register holds is shown, not hidden
    from app.services import icp as ICP

    fit_ctx = await ICP.context(db)
    scored = await ICP.score_accounts(db, rows, registry_by_id, fit_ctx)
    outside = await DA.outside_account_ids(db, [a.id for a in rows])
    cards = [{**_out(a, registry_by_id.get(a.business_record_id), seen), **scored[a.id], **({"outside_area": True} if a.id in outside else {}), **({"excluded": why_out[a.id]} if a.id in why_out else {})}
             for a in rows]
    answer = {"accounts": await with_screening(db, cards), "icp_set": bool(fit_ctx)}
    if outside:  # say so when some saved companies are outside the person's areas: listed, but not to be enriched or contacted
        answer["access_notice"] = DA.OUTSIDE_SAVED_NOTICE
        answer["outside_total"] = len(outside)
    return answer


async def _outs(db: AsyncSession, rows: List[LeadAccount]) -> List[Dict[str, Any]]:
    """Several saved companies as the screens show them, each read through its register record."""
    ids = {r.business_record_id for r in rows if r.business_record_id}
    biz = {b.id: b for b in (await db.execute(select(BusinessRecord).where(BusinessRecord.id.in_(ids)))).scalars().all()} if ids else {}
    seen = await RV.opened(db, biz.keys())
    seen = await RV.open_for_saved(db, biz.values(), seen)
    return await with_screening(db, [_out(r, biz.get(r.business_record_id), seen) for r in rows])


@router.get("/accounts/{account_id}/registry")
async def account_registry(account_id: str, db: AsyncSession = Depends(get_db)):
    """Just the shared registry facts for one account -- for refreshing that section after a
    Research call without re-fetching the whole list."""
    biz = await _registry_for(db, account_id)
    return {"registry": _registry_out(biz) if biz else None}


def _place(region: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (region or "").lower()).strip()


def phone_key(value: Any) -> str:
    """A phone number as digits only, in one form, so "0113 496 0101" and "+44 113 496 0101" are the same number. "" when it is too short to mean anything."""
    d = re.sub(r"\D", "", str(value or ""))
    if d.startswith("0044"):
        d = d[4:]
    elif d.startswith("44") and len(d) >= 11:
        d = d[2:]
    d = d.lstrip("0")
    return d if len(d) >= 9 else ""


def _card(name: str, website: str, phone: str, email: str, contact: str, place: str) -> Dict[str, str]:
    return {"name": name or "", "website": website or "", "phone": phone or "", "email": email or "", "contact": contact or "", "place": place or ""}


def _duplicate_pairs(dups: List[tuple], added: List[LeadAccount], limit: int = 300) -> List[Dict[str, Any]]:
    """What was not added because it is already saved: for each, the row that was sent and the saved company it matched, so the person
    can see both. Only the first `limit` are listed (the count of all of them is `duplicates_total`)."""
    return [{"duplicate": _card(it.name, it.website, it.phone, it.email, it.contact_name, it.region), "why": how, "original_id": hit}
            for it, hit, how in dups[:limit]]


@router.post("/accounts/check")
async def check_accounts(body: AccountsIn):
    """Checks imported rows without saving anything: which are clean, which carry warnings, which would be quarantined, and why."""
    if len(body.accounts) > MAX_PER_REQUEST:
        raise HTTPException(status_code=400, detail=f"Check at most {MAX_PER_REQUEST} rows at a time.")
    rows = []
    for i, item in enumerate(body.accounts):
        v = lead_cleaner.check_row(item.model_dump())
        rows.append({"row": i, "name": _clean(item.name), "status": "quarantined" if v["hard"] else "warnings" if v["warn"] else "clean",
                     "hard": v["hard"], "warn": v["warn"], "reasons": lead_cleaner.explain(v["hard"] + v["warn"])})
    return {"clean": sum(r["status"] == "clean" for r in rows), "warnings": sum(r["status"] == "warnings" for r in rows),
            "quarantined": sum(r["status"] == "quarantined" for r in rows), "rows": rows}


async def _register_match(db: AsyncSession, name: str, regno: str, postcode: str, flags: List[Dict[str, str]]) -> Optional[BusinessRecord]:
    """The register record an imported company really is, or None. A company number decides: it is used
    only when the register's name for that number agrees with the file's name (otherwise the row is flagged
    and left unlinked). With no number, the same name at the same postcode is accepted."""
    if regno:
        biz = await business_records.find(db, registration_number=regno)
        if biz:
            if company_check.name_score(name, biz.name) >= 0.9:
                return biz
            flags.append({"code": "REGNO_NAME_MISMATCH", "text": f"Company number {regno} belongs to {biz.name}, not {name}."})
        return None
    if postcode and not normalise.is_outward_only(postcode):
        rows = (await db.execute(select(BusinessRecord).where(BusinessRecord.postcode == postcode).limit(60))).scalars().all()
        close = [b for b in rows if company_check.name_score(name, b.name) >= 0.97]
        if len(close) == 1:
            return close[0]
    return None


@router.post("/accounts")
async def add_accounts_route(body: AccountsIn, request: Request, db: AsyncSession = Depends(get_db)):
    from app.core.auth_middleware import current

    who = current(request)
    return await save_accounts(db, body, who.get("name") or who.get("username") or "")


EXCLUDED_REASON = "Your organisation's exclusion list leaves this company out, so it was not saved."


async def save_accounts(db: AsyncSession, body: AccountsIn, owner: str) -> Dict[str, Any]:
    """Save one or many accounts. A company already saved (same website, or same name when there
    is no website) is skipped, so saving a search twice or re-importing a file adds no copies. When the
    match comes from an import, what the file holds fills the saved company's blanks and its file columns,
    and a company that was only found by a search is now marked as imported, because it is in the user's file."""
    if len(body.accounts) > MAX_PER_REQUEST:
        raise HTTPException(status_code=400, detail=f"Save at most {MAX_PER_REQUEST} accounts at a time.")
    existing = (await db.execute(select(LeadAccount.id, LeadAccount.domain, LeadAccount.name, LeadAccount.region, LeadAccount.business_record_id, LeadAccount.contact_name,
                                        LeadAccount.email, LeadAccount.phone))).all()
    # Each identity maps to every saved record that has it: one company can hold several people (a call list of contacts at the
    # same firm), and a name that is already saved for someone else is a different record, not a copy.
    contact_of: Dict[str, str] = {row[0]: (row[5] or "").strip().lower() for row in existing}
    name_of: Dict[str, str] = {row[0]: (row[2] or "").strip().lower() for row in existing}
    domain_of: Dict[str, str] = {row[0]: row[1] or "" for row in existing}
    by_email: Dict[str, List[str]] = {}  # the same address is the same contact
    by_phone: Dict[str, List[str]] = {}  # a number alone is not enough (a switchboard is shared): it needs the same company name too
    by_domain: Dict[Any, List[str]] = {}
    by_biz: Dict[Any, List[str]] = {}  # the registry record is the most exact identity a company has
    by_name: Dict[Any, List[str]] = {}
    no_site: Dict[Any, List[str]] = {}  # saved without a website
    for i, d, n, r, b, _c, em, ph in existing:
        if (em or "").strip():
            by_email.setdefault(em.strip().lower(), []).append(i)
        if phone_key(ph):
            by_phone.setdefault(phone_key(ph), []).append(i)
        k = ((n or "").strip().lower(), _place(r))
        if d:
            by_domain.setdefault(d, []).append(i)
        else:
            no_site.setdefault(k, []).append(i)
        if b:
            by_biz.setdefault(b, []).append(i)
        by_name.setdefault(k, []).append(i)

    email_of: Dict[str, str] = {row[0]: (row[6] or "").strip().lower() for row in existing}

    phone_of: Dict[str, str] = {row[0]: phone_key(row[7]) for row in existing}

    def namesake(i: str, label: str, person: str, mail: str, phone: str) -> bool:
        """Two people saved by name alone are different people when their emails differ, or their phones when an email is missing."""
        if not person or label != person or name_of.get(i) != contact_of.get(i):
            return False
        if mail and email_of.get(i):
            return mail != email_of[i]
        return bool(phone and phone_of.get(i) and phone != phone_of[i])

    def find(ids: Optional[List[str]], person: str, own: str = "") -> Optional[str]:
        """The saved record for this company and this person: one with no named contact yet, or the same contact. A person who comes with their
        own email (`own`) is not folded into a company saved with a different one, or that email would be lost."""
        for i in ids or []:
            if contact_of.get(i) and contact_of[i] == person:
                return i
            if not person or (not contact_of.get(i) and not (own and email_of.get(i) and email_of[i] != own)):
                return i
        return None

    added: List[LeadAccount] = []
    matched: List[str] = []  # companies that were already saved: not copied, but still go in the list
    from_file: List[tuple] = []  # (saved company id, the imported row) to fill from the file
    from_people: List[tuple] = []  # (saved id, the person from Find Leads, their own email, the company's email)
    skipped = 0
    unnamed = 0  # rows with no name or website: nothing to save
    repeats = 0  # the same company twice in what was sent (e.g. a file listing it on two rows)
    dups: List[tuple] = []  # (the row that was not added, the saved company it matched, why): shown to the person afterwards
    fresh: set = set()
    claimed = {i.business_record_id for i in body.accounts if i.business_record_id}
    claimed_rows = (await db.execute(select(BusinessRecord).where(BusinessRecord.id.in_(claimed)))).scalars().all() if claimed else []
    known_biz = {b.id for b in claimed_rows}
    # A company taken from the register starts with what the record holds (contacts masked as on the search pages), not a blank form.
    claimed_seen = await RV.open_for_saved(db, claimed_rows, await RV.opened(db, known_biz))  # saving it opens what the register holds, free
    held_by_biz = {b.id: record_values(b, claimed_seen) for b in claimed_rows}
    from app.services import data_policy as _DP

    quarantined: List[Dict[str, Any]] = []  # imported rows that failed a hard check: not saved, listed with the reason
    warned = 0
    from app.services import org_rules as _OR

    left_out = await _OR.excluded_record_ids(db, list(claimed))  # register records this organisation's exclusion list leaves out
    excluded: List[Dict[str, Any]] = []  # rows not saved because of that list, shown with the reason
    # Company numbers already in use, so a second company with the same number is flagged, not silently saved.
    seen_regno: Dict[str, str] = {
        r[0]: r[1] for r in (await db.execute(select(LeadAccount.registration_number, LeadAccount.name).where(LeadAccount.registration_number != ""))).all() if r[0]}
    for item in body.accounts:
        if item.business_record_id in held_by_biz:
            fill_blanks(item, held_by_biz[item.business_record_id])
            if not _clean(item.name):
                item.name = next((b.name for b in claimed_rows if b.id == item.business_record_id), "") or ""
        website = _clean(item.website)
        domain = _domain(website)
        name = _clean(item.name) or domain
        if not name:
            skipped += 1
            if item.source == "import":
                quarantined.append({"name": "", "email": _clean(item.email, 200), "phone": _clean(item.phone, 60), "website": website,
                                    "codes": ["NAME_MISSING"], "reasons": lead_cleaner.explain(["NAME_MISSING"])})
            else:
                unnamed += 1
            continue
        flags: List[Dict[str, str]] = []
        if item.source == "import":
            verdict = lead_cleaner.check_row(item.model_dump())
            if verdict["hard"]:
                skipped += 1
                quarantined.append({"name": name, "email": _clean(item.email, 200), "phone": _clean(item.phone, 60), "website": website,
                                    "codes": verdict["hard"], "reasons": lead_cleaner.explain(verdict["hard"])})
                continue
            warned += bool(verdict["warn"])
            flags = [{"code": c, "text": t} for c, t in zip(verdict["warn"], lead_cleaner.explain(verdict["warn"]))]
        item.contact_name = contact_names.clean(normalise.person_name(item.contact_name))  # "MEEKING, Nigel" in a file is Nigel Meeking
        regno = normalise.company_number(item.registration_number)
        postcode = normalise.postcode(item.postcode)
        if not item.business_record_id and item.linkedin_url:
            from app.services import linkedin_people as LP

            got = await LP.by_address(db, item.linkedin_url)
            if got["business_id"] and (not _clean(item.name) or LP.names_fit(name, got["business_name"])):
                item.business_record_id = got["business_id"]
                known_biz.add(got["business_id"])
            if got["person"] and not _clean(item.contact_name, 120):
                item.contact_name, item.contact_title = got["person"]["name"], item.contact_title or got["person"]["title"]
        if not item.business_record_id and item.source == "import":
            biz = await _register_match(db, name, regno, postcode, flags)
            if biz:
                item.business_record_id = biz.id
                known_biz.add(biz.id)
                if biz.id not in left_out and await _OR.excluded_record_ids(db, [biz.id]):
                    left_out.add(biz.id)
        if item.business_record_id and item.business_record_id in left_out:
            skipped += 1
            excluded.append({"name": name, "reason": EXCLUDED_REASON})
            continue
        if regno:
            other = seen_regno.get(regno)
            if other is not None and company_check.name_key(other) != company_check.name_key(name):
                flags.append({"code": "REGNO_DUPLICATE", "text": f"Company number {regno} is also used by {other}."})
            seen_regno.setdefault(regno, name)
        key = (name.lower(), _place(item.region))
        person = _clean(item.contact_name, 120).lower()
        sent = _clean(item.email, 200).lower()
        company_own = str((held_by_biz.get(item.business_record_id) or {}).get("email") or "").strip().lower()
        own = sent if person and item.source == "scout" and sent and sent != company_own and not is_role_inbox(sent) else ""
        hit = (find(by_biz.get(item.business_record_id), person, own) if item.business_record_id else None)
        how = "Same company on the register" if hit else ""
        if not hit:
            named = [i for i in by_name.get(key, []) if not namesake(i, name.lower(), person, sent, phone_key(item.phone))] if not domain else []
            hit = find(by_domain.get(domain) if domain else named, person, own)
            how = "Same website" if hit and domain else "Same name and place" if hit else ""
        if not hit and domain:
            hit = find(no_site.get(key), person, own)  # the same firm saved earlier without a website, now arriving with one
            how = "Same company, saved earlier without a website" if hit else ""
        email = _clean(item.email, 200).lower()
        if not hit and email:
            # An address that belongs to one person is the same contact wherever it turns up. A shared inbox (info@, sales@) only counts
            # for the same company, because two different firms can both have one.
            for cand in by_email.get(email, []):
                if find([cand], person, own) and (not is_role_inbox(email) or name_of.get(cand) == name.lower() or (domain and domain_of.get(cand) == domain)):
                    hit, how = cand, "Same email address"
                    break
        if not hit and phone_key(item.phone):
            for cand in by_phone.get(phone_key(item.phone), []):
                if find([cand], person, own) and name_of.get(cand) == name.lower():
                    hit, how = cand, "Same phone number and company name"
                    break
        if hit:
            dups.append((item, hit, how))
            skipped += 1
            if hit in fresh or hit in matched:
                repeats += 1
            else:
                matched.append(hit)
                if item.source == "import" and body.on_existing != "skip":
                    from_file.append((hit, item))
                elif item.source == "scout" and person:
                    from_people.append((hit, item, own, company_own))
            continue
        row = LeadAccount(
            id=f"acc_{uuid.uuid4().hex[:16]}", name=name, domain=domain,
            website=website if "://" in website or not website else f"https://{website}",
            phone=normalise.phone_display(_clean(item.phone, 60)), email=_clean(item.email, 200).lower(),
            contact_name=normalise.person_name(_clean(item.contact_name, 120)),
            contact_title=_clean(item.contact_title, 120), industry=_clean(item.industry, 120), region=_clean(item.region, 120),
            notes=_clean(item.notes, 2000), source=source_catalog.origin_key(item.source),
            source_url=_clean(item.source_url, 500), custom=clean_custom(item.custom),
            registration_number=regno, postcode=postcode, address=_clean(item.address, 300), country=_clean(item.country, 60),
            linkedin_url=_clean(item.linkedin_url, 300), import_flags=flags or None,
            business_record_id=item.business_record_id if item.business_record_id in known_biz else None,
        )
        for _f in ("phone", "website", "email"):  # typed or imported by the person, unless it matches what a shared record holds
            if getattr(row, _f):
                _rec = next((b for b in claimed_rows if b.id == row.business_record_id), None)
                _from = _DP.record_source(_rec, _f, getattr(row, _f), default="") if _rec is not None else ""
                if _DP.is_google(_from):  # Google's own phone, website or email is shown live, never saved on a row (only its place ID is kept)
                    setattr(row, _f, "")
                    if _f == "website":
                        row.domain = ""
                    continue
                _set_source(row, _f, _from or ("import" if item.source == "import" else "user"))
        db.add(row)
        added.append(row)
        fresh.add(row.id)
        contact_of[row.id] = person
        email_of[row.id] = row.email or ""
        name_of[row.id] = name.lower()
        phone_of[row.id] = phone_key(row.phone)
        domain_of[row.id] = domain
        if row.email:
            by_email.setdefault(row.email, []).append(row.id)
        if phone_key(row.phone):
            by_phone.setdefault(phone_key(row.phone), []).append(row.id)
        if domain:
            by_domain.setdefault(domain, []).append(row.id)
        else:
            no_site.setdefault(key, []).append(row.id)
        if row.business_record_id:
            by_biz.setdefault(row.business_record_id, []).append(row.id)
        by_name.setdefault(key, []).append(row.id)
    updated: List[LeadAccount] = []
    for hit_id, item in from_file:
        row = await db.get(LeadAccount, hit_id)
        if not row:
            continue
        overwrite = body.on_existing == "update"  # the file wins over what is saved; otherwise only blanks are filled
        for field, limit in (("phone", 60), ("email", 200), ("contact_name", 120), ("contact_title", 120), ("industry", 120), ("region", 120)):
            value = _clean(getattr(item, field), limit)
            if value and (overwrite or not (getattr(row, field) or "").strip()):
                setattr(row, field, value.lower() if field == "email" else value)
                if field in ("phone", "email"):
                    _set_source(row, field, "import")
        apply_place_from_file(row, item, overwrite)
        site = _clean(item.website)
        if site and (overwrite or not (row.website or "").strip()):
            row.domain = _domain(site)
            row.website = site if "://" in site else f"https://{site}"
            _set_source(row, "website", "import")
        row.custom = ({**(row.custom or {}), **(clean_custom(item.custom) or {})} if overwrite else {**(clean_custom(item.custom) or {}), **(row.custom or {})}) or None
        if row.source == "scout":
            row.source = "import"
        row.updated_at = datetime.utcnow()
        updated.append(row)
    for hit_id, item, own, company_own in from_people:
        row = await db.get(LeadAccount, hit_id)
        if not row:
            continue
        changed = False
        if not (row.contact_name or "").strip():
            row.contact_name, row.contact_title = normalise.person_name(_clean(item.contact_name, 120)), _clean(item.contact_title, 120)
            changed = True
        had = (row.email or "").strip().lower()
        if own and had != own and (not had or had == company_own or is_role_inbox(had)):  # their own address replaces the shared inbox, never another personal one
            row.email = own
            _set_source(row, "email", "user")
            changed = True
        if changed:
            row.updated_at = datetime.utcnow()
            updated.append(row)
    if body.dry_run:
        await db.rollback()
        return {"dry_run": True, "added": len(added), "matched": len(matched), "skipped": skipped, "excluded_total": len(excluded), "quarantined": len(quarantined)}
    from app.services import eligibility as _EL

    await _EL.classify(db, added + updated)  # free: our own register copy only, so every saved company has its email group at once
    # A company number is asked of Companies House itself, not of our copy (it holds almost no dissolved companies and is weeks old): one that has
    # ended is marked so, and the existing screens then leave it out of journeys, calls and sends.
    ended_now: List[str] = []
    numbered = {a.registration_number: a for a in added if a.registration_number}
    if numbered:
        try:
            for regno, live in (await company_check.live_status(list(numbered))).items():
                if company_check.is_ended(live["status"]):
                    numbered[regno].verification = {"verdict": "problem", "reasons": [f"Company register: {live['status']} (checked live)"], "source": "live_registry",
                                                    "checked_at": datetime.utcnow().isoformat() + "Z", "pending_registry": False}
                    ended_now.append(numbered[regno].name)
        except Exception as err:
            logger.warning("live status at save failed: %s", err)
    await db.commit()
    from app.core.tenancy import current_org
    from app.services import connections as _C

    for a in added[:200]:  # workflows hear about each company saved (the first 200 of a big import)
        _C.emit(current_org(), "lead.created", {"id": a.id, "lead_id": a.id}, a.id)
    out: Dict[str, Any] = {"added": len(added), "skipped": skipped, "matched": len(matched), "unnamed": unnamed, "repeats": repeats, "quarantined": quarantined, "warned": warned,
                           "excluded": excluded[:200], "excluded_total": len(excluded), "ended": ended_now[:50], "accounts": await _outs(db, added),
                           "updated": await _outs(db, updated), "duplicates": _duplicate_pairs(dups, added), "duplicates_total": len(dups)}
    scope = await DA.current_scope(db)
    if scope.limited:  # companies saved from the file that sit outside this person's areas: kept, but hidden from them. Say how many and which areas they have.
        everyone = list(dict.fromkeys([a.id for a in added] + list(matched) + [r.id for r in updated]))
        out["outside_access"] = (await DA.visible_account_ids(db, everyone))[1]
        out["areas"] = list(scope.districts)
    # The saved company each duplicate matched, so both are shown side by side.
    want = {d["original_id"] for d in out["duplicates"]}
    if want:
        mine = {a.id: a for a in added}
        saved = {r.id: r for r in (await db.execute(select(LeadAccount).where(LeadAccount.id.in_([i for i in want if i not in mine])))).scalars().all()}
        for d in out["duplicates"]:
            r = mine.get(d["original_id"]) or saved.get(d["original_id"])
            d["original"] = _card(r.name, r.website, r.phone, r.email, r.contact_name, r.region) if r else None
    if body.list_id or body.list_name.strip():
        from app.api.lead_lists import put_in_list

        out["list"] = await put_in_list(db, body.list_id, body.list_name, [a.id for a in added] + matched, owner=owner)
        if added:
            _announce_list(out["list"], len(added))
    return out


def _announce_list(lst: Dict[str, Any], added: int) -> None:
    """Tell the workflows a list received companies (list.imported). One announcement per list per half hour, so an import that arrives in
    several batches starts a workflow once, not once per batch."""
    from datetime import datetime as _dt

    from app.core.tenancy import current_org
    from app.services import connections as C

    now = _dt.utcnow()
    bucket = f"{now:%Y%m%d%H}{now.minute // 30}"
    C.emit(current_org(), "list.imported", {"id": f"{lst['id']}:{bucket}", "list_id": lst["id"], "list_name": lst["name"], "count": added}, event_id=f"{lst['id']}:{bucket}")


class CallRowIn(BaseModel):
    key: str
    lead_id: str = ""
    name: str = ""
    website: str = ""
    phone: str = ""
    email: str = ""
    contact_name: str = ""
    region: str = ""
    industry: str = ""


class CallListLinkIn(BaseModel):
    rows: List[CallRowIn]
    list_name: str = ""


@router.post("/call-list/link")
async def link_call_list(body: CallListLinkIn, request: Request, db: AsyncSession = Depends(get_db)):
    """Saves the rows of a Voice call list as companies (one by one, so each row learns its company) and returns {key: lead_id}. A row whose company
    is already saved is matched to it and left as it was. Rows with nothing to save (no name or website) get no id. This is how a call list is
    enriched: the same saved company, the same check, the same cost box as in Leads."""
    from app.core.auth_middleware import current

    if len(body.rows) > 300:
        raise HTTPException(status_code=400, detail="Link at most 300 rows at a time.")
    who = current(request)
    owner = who.get("name") or who.get("username") or ""
    links: Dict[str, str] = {}
    for r in body.rows:
        if r.lead_id and await db.get(LeadAccount, r.lead_id):
            links[r.key] = r.lead_id
            continue
        item = AccountIn(name=r.name, website=r.website, phone=r.phone, email=r.email, contact_name=r.contact_name, region=r.region,
                         industry=r.industry, source="import")
        out = await save_accounts(db, AccountsIn(accounts=[item], list_name=body.list_name, on_existing="skip"), owner)
        if out.get("accounts"):
            links[r.key] = out["accounts"][0]["id"]
        elif out.get("duplicates"):
            links[r.key] = out["duplicates"][0]["original_id"]
    return {"links": links, "linked": len(links), "skipped": len(body.rows) - len(links)}


class CallListPullIn(BaseModel):
    ids: List[str]


@router.post("/call-list/pull")
async def pull_call_list(body: CallListPullIn, db: AsyncSession = Depends(get_db)):
    """What Leads now knows about these companies, for a call list to fill in: contact details and the check's verdict. Only the answer for the rows the person already has, never register facts to browse."""
    ids = list(dict.fromkeys(i for i in body.ids if i))[:2000]
    rows = (await db.execute(select(LeadAccount).where(LeadAccount.id.in_(ids)))).scalars().all() if ids else []
    return {"companies": {a["id"]: {"phone": a["phone"], "email": a["email"], "website": a["website"], "contact_name": a["contact_name"],
                                    "verdict": (a["verification"] or {}).get("verdict", ""), "group": (a.get("email_route") or {}).get("group", ""),
                                    "closed": bool(a.get("send_block") and a["send_block"].get("code") == "problem")}
                          for a in await _outs(db, list(rows))}}


@router.patch("/accounts/{account_id}")
async def update_account(account_id: str, body: AccountPatch, db: AsyncSession = Depends(get_db)):
    row = await _account(db, account_id)
    changes = body.model_dump(exclude_none=True)
    if "name" in changes and not _clean(changes["name"]):
        raise HTTPException(status_code=400, detail="A saved account needs a company name.")
    # An edit may not turn this company into a copy of another one that is already saved.
    new_domain = _domain(_clean(changes["website"])) if "website" in changes else None
    if new_domain and new_domain != row.domain:
        other = (await db.execute(select(LeadAccount.name).where(LeadAccount.domain == new_domain, LeadAccount.id != row.id))).scalars().first()
        if other:
            raise HTTPException(status_code=409, detail=f"That website is already saved for {other}.")
    if "name" in changes and not new_domain and not row.domain:
        rows = (await db.execute(select(LeadAccount.id, LeadAccount.name, LeadAccount.region).where(LeadAccount.id != row.id, or_(LeadAccount.domain == "", LeadAccount.domain.is_(None))))).all()
        mine = (_clean(changes["name"]).lower(), _place(changes.get("region", row.region)))
        if any((n or "").strip().lower() == mine[0] and _place(r) == mine[1] for _, n, r in rows):
            raise HTTPException(status_code=409, detail=f"{_clean(changes['name'])} in this place is already saved.")
    for field in _FIELDS:
        if field in changes:
            before = getattr(row, field, "")
            setattr(row, field, _clean(changes[field], 2000 if field == "notes" else 300))
            if field in ("phone", "website", "email") and (getattr(row, field) or "") != (before or ""):
                _set_source(row, field, "user")  # typed by the person: theirs to export
    if "website" in changes:
        row.domain = _domain(row.website)
    row.updated_at = datetime.utcnow()
    await db.commit()
    return (await _outs(db, [row]))[0]


@router.delete("/accounts/{account_id}")
async def delete_account(account_id: str, db: AsyncSession = Depends(get_db)):
    from app.services import company_check_job

    row = await _account(db, account_id)
    if account_id in await company_check_job.locked_ids():
        raise HTTPException(status_code=409, detail="This company is being checked right now. You can edit it, but delete it when the check has finished.")
    await db.delete(row)
    await db.commit()
    return {"ok": True}


@router.post("/accounts/{account_id}/register")
async def register_page_for(account_id: str, db: AsyncSession = Depends(get_db)):
    """The register record behind a saved company, found free from our own store when it was not linked yet (by its company number,
    its website, or its exact name). {business_record_id: ""} when there is none: the company then has its own page."""
    row = await _account(db, account_id, enrich=True)
    if not row.business_record_id:
        biz = None
        regno = normalise.company_number(row.registration_number)
        if regno:
            biz = await business_records.find(db, registration_number=regno)
            if biz and company_check.name_score(row.name, biz.name) < 0.9:
                biz = None  # that number belongs to another company: never linked
        if biz is None:
            biz = await _apply_shared_record(db, row)
        elif not row.business_record_id:
            row.business_record_id = biz.id
        if row.business_record_id:
            await db.commit()
    return {"business_record_id": row.business_record_id or ""}


class BulkDelete(BaseModel):
    ids: List[str]
    do_not_contact: bool = False  # erase and never contact again (an erasure request)


BULK_DELETE_CAP = 5000


@router.post("/accounts/bulk-delete")
async def bulk_delete_accounts(body: BulkDelete, db: AsyncSession = Depends(get_db)):
    """Delete many saved companies at once (up to 5,000, in chunks that each commit): they leave their lists and any journey they are in.
    A company being checked right now is left alone and reported. With do_not_contact, their email and phone go on the do-not-contact list first.
    Ids past the cap are not touched and counted in over_cap so the screen can say so."""
    from app.services import company_check_job, connections as C, journeys as J

    every = list(dict.fromkeys(i for i in body.ids if i))
    ids = every[:BULK_DELETE_CAP]
    over_cap = len(every) - len(ids)
    if not ids:
        raise HTTPException(status_code=400, detail="Choose at least one company to delete.")
    locked = await company_check_job.locked_ids()
    deleted, skipped_locked, found = 0, [], 0
    for n in range(0, len(ids), 500):
        rows = (await db.execute(select(LeadAccount).where(LeadAccount.id.in_(ids[n:n + 500])))).scalars().all()
        found += len(rows)
        for row in rows:
            if row.id in locked:
                skipped_locked.append(row.id)
                continue
            if body.do_not_contact:  # the address and the number are blocked separately: a shared switchboard must not hide a person's email
                if row.email:
                    await C.add_block(db, email=row.email, name=row.name or "", reason="Erased at the owner's request", source="manual")
                if row.phone:
                    await C.add_block(db, phone=row.phone, name=row.name or "", reason="Erased at the owner's request", source="manual")
            await J.exit_for_lead(db, row, "", "deleted")
            await db.delete(row)
            deleted += 1
        await db.commit()  # each chunk stands on its own: a later failure never loses blocks already made
    return {"deleted": deleted, "locked": skipped_locked, "not_found": len(ids) - found, "over_cap": over_cap}


def _set_source(row: LeadAccount, field: str, source: str) -> None:
    from app.services import check_fixes

    check_fixes.set_source(row, field, source)


async def _apply_shared_record(db: AsyncSession, row: LeadAccount) -> Optional[BusinessRecord]:
    """Fill empty fields from the shared, cross-organisation BusinessRecord store -- someone else
    may already have looked this company up via Companies House or an earlier search. Free: it's
    our own stored data and calls no paid API, so this never charges a credit.

    If another organisation's Research run already found a full dossier for this company
    (shared.shared_research -- team, named contacts, sources), that dossier is public fact about
    the business, not that organisation's private data, so it's copied here too: this account
    looks fully researched without this organisation ever paying for its own research run.
    Never overwrites research this organisation already paid for or entered itself."""
    if is_person_account(row):
        return None  # a person has no company record to take details from
    shared = await business_records.lookup(db, name=row.name, domain=row.domain)
    shared = await business_records.prefer_register(db, row.name, shared, postcode=row.postcode or "")  # the register's record, never a web duplicate of it
    if shared:
        row.business_record_id = shared.id
        row.industry = row.industry or _clean(shared.industry, 120)
        row.region = row.region or _clean(shared.region, 120)
        from app.services import check_fixes as _CF, data_policy as _DP

        row.phone = _phone(row.phone)
        web_only = (shared.confidence_tier or "") == "llm_fallback"  # a record made from a web search: its phone and email were never checked
        if not row.phone and _phone(shared.phone) and not web_only:
            src = _DP.record_source(shared, "phone", default="record")
            if not _DP.is_google(src):  # Google's number is never copied onto a saved company
                row.phone = _phone(shared.phone)
                _CF.set_source(row, "phone", src)
        if not row.email and _clean(shared.email, 200) and not web_only:
            src = _DP.record_source(shared, "email", default="record")
            if not _DP.is_google(src):
                row.email = _clean(shared.email, 200).lower()
                _CF.set_source(row, "email", src)
        if shared.shared_research and not row.research and page_identity.proven(shared.shared_research):
            row.research = drop_named_emails(shared.shared_research)
            row.researched_at = row.updated_at = shared.updated_at or datetime.utcnow()
            team = [t for t in shared.shared_research.get("team") or [] if isinstance(t, dict) and looks_like_person_name(t.get("name"))]
            if team and not row.contact_name:
                row.contact_name = contact_names.completed(team[0].get("name"), shared.officers) or team[0].get("name") or row.contact_name
                row.contact_title = row.contact_title or team[0].get("title") or ""
        await db.commit()
    return shared


class EndedCheckIn(BaseModel):
    ids: List[str] = []


@router.post("/accounts/ended-check")
async def ended_check_accounts(body: EndedCheckIn):
    """After an import (plan 16, step 1.4): check in the background, free, which of these saved companies have ended, and mark them so the
    sends, journeys and call lists leave them out. Says how many it will look at; the list shows the result as it lands."""
    from app.core.tenancy import current_org
    from app.services import ended_check

    return {"checking": ended_check.start(current_org(), body.ids)}


@router.post("/accounts/{account_id}/quick-check")
async def quick_check_account(account_id: str, db: AsyncSession = Depends(get_db)):
    """Fill what we can from our own shared company store only -- no live web search, no AI
    call, no credit charged. Use /research below for a live web search (which does cost a
    credit when it finds something) -- this is the free step before reaching for that."""
    row = await _account(db, account_id, enrich=True)
    shared = await _apply_shared_record(db, row)
    biz = shared or await _registry_for(db, account_id, enrich=True)
    return await _screened(db, _out(row, biz))


@router.post("/accounts/{account_id}/deep-search")
async def deep_search_account(account_id: str, db: AsyncSession = Depends(get_db)):
    """"Deep web search": one structured lookup against Google's places data (5 Leads credits
    only when it adds a missing phone or website -- shown to the user only as "Deep web search", never by vendor
    name). Checks our own shared store first, same as /research; whatever it finds is saved
    back to that store so the next lookup for this company is free."""
    row = await _account(db, account_id, enrich=True)
    if (row.verification or {}).get("verdict") == "problem" or is_person_account(row):
        return await _screened(db, _out(row, await _registry_for(db, account_id, enrich=True)))  # the company has ended, or this is a person: nothing found would be about a company
    await _apply_shared_record(db, row)
    await _can_deep_search(db)
    place = await search_deeper(f"{row.name} {row.region}".strip(), name=row.name, postcode=getattr(row, "postcode", "") or "", domain=getattr(row, "domain", "") or "")
    if not place:
        biz = await _registry_for(db, account_id, enrich=True)
        return await _screened(db, _out(row, biz))
    from app.services import web_harness

    # Google's answer is a lead: only what the company's own site confirms is kept (never its address, rating, phone or website).
    confirmed = _vouched(place, await web_harness.confirm_place(row.name, getattr(row, "postcode", "") or "", place))
    if not confirmed:
        biz = await _registry_for(db, account_id, enrich=True)
        return await _screened(db, _out(row, biz))
    from app.services import check_fixes as _CF

    srcs = confirmed.get("sources") or {}
    had = (_phone(row.phone), (row.website or "").strip())
    row.phone = _phone(row.phone)
    if not row.phone and _phone(confirmed.get("phone")):
        row.phone = _phone(confirmed.get("phone"))
        _CF.set_source(row, "phone", srcs.get("phone", "website"))
    site = _clean(confirmed.get("website"), 300)
    if not row.website and site:
        row.website = site
        _CF.set_source(row, "website", srcs.get("website", "website"))
    if not row.domain and row.website:
        row.domain = _domain(row.website)
    try:
        shared_row = await _file_place(db, {"name": row.name, "domain": row.domain}, place, confirmed)
        row.business_record_id = row.business_record_id or shared_row.id
    except ValueError:
        pass
    row.updated_at = datetime.utcnow()
    await db.commit()
    if (not had[0] and row.phone) or (not had[1] and (row.website or "").strip()):  # charged only when it adds the missing phone or website
        await _charge_deep_search(db, f"Deep web search: {row.name}")
    biz = (await db.execute(select(BusinessRecord).where(BusinessRecord.id == row.business_record_id))).scalars().first() if row.business_record_id else None
    return await _with_tps(db, row, _out(row, biz))


async def _with_tps(db: AsyncSession, row: LeadAccount, card: Dict[str, Any]) -> Dict[str, Any]:
    """The end of a company check: screen its UK numbers against the TPS and CTPS registers now (charged, see services/check_screening.py),
    then return the card with those results. `tps_check` tells the screen what happened: nothing, done, no_key, no_credits or service."""
    from app.services import check_screening as _CS

    got = await _CS.screen_account_safely(db, row)
    out = await _screened(db, card)
    out["tps_check"] = {"status": got["status"], "screened": got["screened"], "credits": got["charged"]}
    return out


@router.post("/accounts/{account_id}/research")
async def research_account(account_id: str, db: AsyncSession = Depends(get_db)):
    """Research one company on the web (1 Leads credit when anything is found). Fills only the
    fields that are still empty; what the user or an earlier run saved is never overwritten.

    Checks the shared, cross-organisation BusinessRecord store first (instant, free -- someone
    else may have already looked this company up via Companies House or an earlier search); the
    live web search below still runs regardless, since it finds things (people, phones, socials)
    no registry API covers, and whatever it finds is saved back to the shared store afterwards
    for the next organisation that asks about this same company. Only the live search below is
    ever charged -- see _charge_leads below, called only when it actually finds something."""
    row = await _account(db, account_id, enrich=True)
    await _can_research(db)
    await _apply_shared_record(db, row)
    found = await research_into(db, row)
    await db.commit()
    if found == "filled":
        await _charge_leads(db, 1, f"Researched {row.name}")
    elif found == "summary":
        await _charge_leads(db, 1, f"Company summary: {row.name}", "lead_summary")
    biz = (await db.execute(select(BusinessRecord).where(BusinessRecord.id == row.business_record_id))).scalars().first() if row.business_record_id else None
    return await _with_tps(db, row, _out(row, biz))


def research_level(research: Dict[str, Any]) -> str:
    """"filled" when the run filled a missing phone, website, email or contact (full price), else "summary" (the lower price)."""
    useful = {"phone", "website", "email", "contact_name"}
    return "filled" if any(f.get("field") in useful for f in (research or {}).get("filled") or []) else "summary"


_UK_POSTCODE = re.compile(r"\b[A-Z]{1,2}\d[A-Z\d]?\s*\d[A-Z]{2}\b", re.I)
# Sites that list many businesses: their pages and contacts are never this company's own.
from app.services import listing_pages as _LP  # noqa: E402  (the one list of directory sites, plus a few that are only ever listings)

_LISTING_SITES = tuple(dict.fromkeys((*_LP.hosts(), "booking.com", "yelp.", "opentable.", "google.com")))


def _is_uk(row: LeadAccount) -> bool:
    vals = [row.region or "", row.website or ""] + [str(v) for v in (row.custom or {}).values()]
    return any(_UK_POSTCODE.search(v) or re.search(r"\b(uk|united kingdom|england|scotland|wales)\b", v, re.I) or v.lower().rstrip("/").endswith(".uk") for v in vals)


def _wrong_business(row: LeadAccount, data: Dict[str, Any]) -> bool:
    """A UK company whose web result is a listing site or a number from another country is a different business."""
    if not _is_uk(row):
        return False
    host = _domain(str(data.get("domain") or ""))
    if host and host_listed(host, _LISTING_SITES):
        return True
    digits = re.sub(r"\D", "", str(data.get("primaryPhone") or ""))
    return bool(digits) and not digits.startswith(("0", "44"))


async def research_into(db: AsyncSession, row: LeadAccount, by: Optional[str] = None) -> str:
    """The live web search itself: fills the account's empty fields and its research dossier. Returns "filled" when it filled a
    missing detail, "summary" when it found only a summary, talking points or offices, "" when nothing (each is priced differently,
    see research_level). Does not commit or charge; the caller does.
    Raises HTTPException 502 when the search can't run. Used by Research and by the bulk Enrich run."""
    before = {f: (getattr(row, f, "") or "").strip() for f in QUALITY_FIELDS}
    if (row.verification or {}).get("verdict") == "problem":
        return ""  # the company has ended: whatever the web shows would be about a different business
    if is_person_account(row):
        return ""  # a web search for a person's name finds other people and unrelated businesses
    try:
        data = await enrich_prospect_intelligence(name=row.contact_name or row.name, company=row.name,
                                                  domain=row.domain or row.website or None, person=row.contact_name or None,
                                                  place=row.region or None, page_url=row.source_url or None, db=db,
                                                  postcode=row.postcode or "", company_number=row.registration_number or "")
    except Exception:
        raise HTTPException(status_code=502, detail=f"Couldn't research {row.name} right now. Nothing was charged; try again in a minute.")
    if _wrong_business(row, data):
        return ""  # a UK company matched to a foreign listing or a booking site: use none of it
    people = [{"name": _clean(p.get("name"), 120), "role": _clean(p.get("roleHint"), 120), "source": p.get("source") or ""}
              for p in (data.get("keyPeople") or []) if p.get("name")]
    # Each entry here is one real person with whatever was actually found right next to their name
    # on the page (title/phone/email kept together) -- not three separate flattened lists with no
    # link between them, which is what made the old phones/emails lists unusable for "whose is whose."
    team = [{"name": _clean(t.get("name"), 120), "title": _clean(t.get("title"), 120),
             "phone": _clean(t.get("phone"), 60), "email": _clean(t.get("email"), 200).lower()}
            for t in (data.get("team") or []) if looks_like_person_name(t.get("name"))][:10]
    found = bool(data.get("phones") or data.get("emails") or data.get("otherOffices") or people or team or data.get("socials")
                 or (data.get("overview") and data.get("overview") != "No detailed summary found."))
    overview = data.get("overview") or ""
    # Named mailboxes (ellis.blackham@...) vs the company's general/role inboxes (info@, sales@...)
    # -- so the dossier can label who's who instead of one flat, unattributed list of addresses.
    email_contacts = [{"email": _clean(c.get("email"), 200).lower(), "name": _clean(c.get("name"), 120)}
                       for c in (data.get("emailContacts") or []) if c.get("email")][:5]
    if row.research and row.researched_at:
        # Keep the run this is about to replace -- re-researching used to throw it away, so an
        # earlier run's findings (maybe about a person who's since left) were gone for good.
        history = list(row.research_history or [])
        history.insert(0, {"research": row.research, "researched_at": row.researched_at.isoformat() + "Z"})
        row.research_history = history[:10]
    row.research = drop_named_emails({
        "overview": "" if overview == "No detailed summary found." else _clean(overview, 2000),
        "people": people,
        "team": team,
        "phones": [p for p in (data.get("phones") or [])][:5],
        "emails": [e for e in (data.get("emails") or [])][:5],
        "email_contacts": email_contacts,
        "other_offices": (data.get("otherOffices") or [])[:8],
        "socials": data.get("socials") or {},
        "sources": [c for c in (data.get("citations") or [])][:8],
        "site": {k: v for k, v in (data.get("siteSignals") or {}).items() if v},
        "proven": True,  # every page behind it was checked to be about this company (page_identity)
    })
    kept = {*row.research["phones"], *row.research["emails"]}
    row.research = {**row.research, "found_on": {v: urls for v, urls in (data.get("foundOn") or {}).items() if v in kept}}
    email_contacts = row.research["email_contacts"]
    if not row.domain and data.get("domain") and site_check.plausible_site(row.name, data["domain"], strict=True):  # never a register or directory page
        row.domain = _domain(data["domain"])
        if not row.website:
            row.website = data["domain"] if "://" in data["domain"] else f"https://{row.domain}"
            _set_source(row, "website", "web")
    had_phone = _phone(row.phone)
    row.phone = had_phone or _phone(data.get("primaryPhone"))
    if row.phone and not had_phone:
        _set_source(row, "phone", "web")
    found_email = _clean(data.get("primaryEmail"), 200).lower()
    found_email = found_email if is_role_inbox(found_email) else ""  # a named person's address from the web is never kept
    # A company's general inbox (support@, info@) is not the email of the named person on this record.
    if not (row.contact_name and is_role_inbox(found_email)):
        if found_email and not row.email:
            _set_source(row, "email", "web")
        row.email = row.email or found_email
    if people and not row.contact_name:
        on_register = await db.get(BusinessRecord, row.business_record_id) if row.business_record_id else None
        full = contact_names.completed(people[0]["name"], on_register.officers if on_register else None)
        row.contact_name, row.contact_title = full or people[0]["name"], row.contact_title or people[0]["role"]
    elif not row.contact_name:
        # No titled exec found by name -- fall back to the first named mailbox (person, not a
        # role inbox); leave the title blank rather than guessing one.
        named = next((c for c in email_contacts if c["name"]), None)
        if named:
            row.contact_name = named["name"]
    row.researched_at = row.updated_at = datetime.utcnow()
    row.researched_by = by if by is not None else await RV.actor_name(db)
    # What this run added to fields that were empty (the values the user gave are never in this list).
    row.research = {**row.research, "filled": [{"field": f, "value": (getattr(row, f, "") or "").strip()}
                                              for f in QUALITY_FIELDS if not before[f] and (getattr(row, f, "") or "").strip()]}
    if found:
        from app.services import research_extras

        extra = await research_extras.talking_points(db, name=row.name, overview=row.research.get("overview") or "", site=row.research.get("site") or {},
                                                     industry=row.industry or "", region=row.region or "")
        if extra:
            row.research = {**row.research, "talk": extra}
    found = research_level(row.research) if found else ""
    if not found and row.business_record_id:
        linked = await db.get(BusinessRecord, row.business_record_id)
        if linked is not None and linked.shared_research and not page_identity.proven(linked.shared_research):
            linked.shared_research = None  # an older run that was never checked: this one could not confirm any of it
    if found and not row.business_record_id and row.name and row.postcode:
        # A saved company not yet linked to the register: the record we already hold for the same name at the same postcode (a CQC or
        # food-hygiene premises, say) is the one to link, not a new web-search record keyed by the website, which would have no postcode
        # and no register behind it (so an organisation's "Companies House number only" rule hides it, and the saved company with it).
        known = await business_records.find(db, name=row.name, postcode=row.postcode)
        if known:
            row.business_record_id = known.id
            known.shared_research = {k: v for k, v in row.research.items() if k != "filled"}
            await db.flush()
            return found
    if found and row.business_record_id:
        # Already tied to its company record (a register's, usually): the dossier goes on that record for the next organisation. No
        # second record of the same company is made: a copy with no postcode and this search's unchecked phone and email is what
        # showed a Newcastle upon Tyne salon's number on a Newcastle-under-Lyme one.
        linked = await db.get(BusinessRecord, row.business_record_id)
        if linked is not None:
            linked.shared_research = {k: v for k, v in row.research.items() if k != "filled"}
            await db.flush()
            return found
    if found and (row.domain or row.name):
        # Save what the live search found back into the shared store too, tagged as the least
        # trusted tier (a web-search summary, not a verified registry) -- the next organisation
        # that asks about this same company gets this instantly instead of re-searching for it.
        # Its phone and email are not shared: nothing checked them against the company (contact_view).
        try:
            overview = row.research.get("overview") if row.research else ""
            from app.services import data_policy as _DP

            held_back = _DP.restricted_fields(row)  # a value Google or Apollo gave is not re-filed as this search's own finding
            shared_row = await business_records.upsert(
                db, source_id="llm_web_search", source_type="llm_fallback", confidence_tier="llm_fallback",
                data={"name": row.name, "domain": row.domain, "website": "" if "website" in held_back else row.website, "region": row.region, "description": overview},
            )
            row.business_record_id = row.business_record_id or shared_row.id
            # The full dossier (team, named contacts, sources) is public fact about the business,
            # not this organisation's private data -- every other organisation's saved account for
            # the same company gets it too, for free, via _apply_shared_record above.
            shared_row.shared_research = {k: v for k, v in row.research.items() if k != "filled"}  # what this run filled in is this account's own
            business_records.refresh_rank(shared_row)
            await db.flush()
        except ValueError:
            pass  # nothing identifiable enough to be worth caching for anyone else
    return found


class AskIn(BaseModel):
    prompt: str


@router.post("/ask")
async def ask(body: AskIn, db: AsyncSession = Depends(get_db)):
    """The Data Find chat: ask about one company or describe businesses in open-ended terms
    (direct or indirect). Answers from the shared BusinessRecord store first, then live Data
    Sources, then a general web search if even those come up short -- and saves whatever that
    search finds back into the shared store for the next organisation that asks something
    similar. Costs 1 Leads credit, same pool as researching a saved account, only when something
    was actually found."""
    prompt = _clean(body.prompt, 1000)
    if not prompt:
        raise HTTPException(status_code=400, detail="Ask something first.")
    await _can_research(db)
    try:
        out = await business_lookup.answer(db, prompt)
    except Exception:
        raise HTTPException(status_code=502, detail="Couldn't look that up right now. Nothing was charged; try again in a minute.")
    await db.commit()
    if out.get("results"):
        await _charge_leads(db, 1, f"Asked: {prompt[:80]}")
    return out
