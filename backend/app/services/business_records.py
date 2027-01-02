"""The shared, cross-organisation store of public facts about outside companies.

BusinessRecord has no org_id on purpose (see app.models.models.BusinessRecord and
app.core.tenancy.TENANT_TABLES, which deliberately excludes it): this is public data about
businesses out in the world, never anything belonging to one of our own users, so every
organisation reads and contributes to the same rows. Every part of the app that needs facts
about a company goes through find()/upsert() here -- never reads/writes BusinessRecord directly
-- so a lookup done for one organisation benefits every other one afterwards, and nothing outside
BusinessRecord's own schema can ever be written into it (upsert() only accepts fields it knows
about, dropping everything else, which is what keeps an organisation's own private context from
ever landing in a row other organisations can read).
"""
from __future__ import annotations

import asyncio
import contextvars
import hashlib
import logging
import re
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
import math
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import ARRAY, JSON, String, and_, any_, case, cast, false, func, literal, literal_column, or_, select, text
from sqlalchemy.dialects.postgresql import JSONB, insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import BusinessRecord, DataSource
from app.services import tenant_policy as TP

logger = logging.getLogger("business_records")

# Trust order: a higher-trust source may overwrite a lower-trust source's value for the same
# field; a lower-trust source never overwrites a higher-trust one, and this governs the record's
# overall confidence_tier too, not just one field.
_TRUST = {"verified_registry": 2, "scraped": 1, "llm_fallback": 0}
_FIELDS = ("name", "registration_number", "domain", "website", "phone", "email", "address",
           "industry", "region", "employee_estimate", "description", "status", "company_category",
           "incorporation_date")
_LIST_FIELDS = ("officers", "significant_control")  # JSON lists, fetched per-company only -- see fetch_profile
_DERIVED = ("sic_text", "sic_codes", "postcode", "incorporated_on", "size_band", "accounts_due_on", "last_accounts_on", "confstmt_due_on", "last_confstmt_on")
# Column -> where the register publishes it: the bulk file's header, then the live API's nested path.
REGISTER_DATES = {
    "accounts_due_on": ("Accounts.NextDueDate", ("accounts", "next_due")),
    "last_accounts_on": ("Accounts.LastMadeUpDate", ("accounts", "last_accounts", "made_up_to")),
    "confstmt_due_on": ("ConfStmtNextDueDate", ("confirmation_statement", "next_due")),
    "last_confstmt_on": ("ConfStmtLastMadeUpDate", ("confirmation_statement", "last_made_up_to")),
}

# What a company's filed-accounts category tells us about its size. This is the accounts regime it
# files under, NOT headcount: "micro" means it meets the micro-entity thresholds (turnover under
# ~GBP 1M / under 10 staff), and so on. Anything not listed here stays unclassified (NULL) rather
# than being guessed. The backfill job (scripts/backfill_business_records.py) builds its SQL CASE
# from this same dict, so imports and the backfill can never disagree.
SIZE_BANDS = {
    "MICRO ENTITY": "micro",
    "SMALL": "small", "TOTAL EXEMPTION SMALL": "small", "TOTAL EXEMPTION FULL": "small", "UNAUDITED ABRIDGED": "small",
    "FULL": "medium_large", "GROUP": "medium_large",
    "DORMANT": "dormant",
}
# How Find Leads orders companies: the most filled-in profiles first, and within each group the biggest and
# best-known first. One stored number (BusinessRecord.rank_score) so a search can sort millions of rows.
#   rank_score = tier * 10000 + prominence * 10 + filled
# `filled` counts the six things that make a profile useful (website, phone, email, description, people on the
# registry, a researched dossier); tier is Full (4+), Partial (2-3) or Basic (0-1). Prominence only uses what we
# hold: a large-accounts filer, a PLC, how many more sources than the first confirm it, a known website, and (optional, added by the
# backfill job) how high the company's own site ranks in a public popularity list.
TIER_STEP = 10000
TIER_NAMES = {2: "full", 1: "partial", 0: "basic"}


def filled_parts(row: Any) -> Dict[str, bool]:
    """The six things the Full / Partial / Basic tier counts, for a stored company. The company panel lists them under "How complete"."""
    raw = row.raw_data or {}
    return {"website": bool(row.website or row.domain), "phone": bool(row.phone), "email": bool(row.email), "description": bool(row.description),
            "directors": bool(row.officers), "research": bool((row.shared_research or {}).get("proven") or raw.get("contacts_web"))}


def filled_count(*, website="", phone="", email="", description="", has_officers=False, has_dossier=False) -> int:
    return sum(1 for v in (website, phone, email, description, has_officers, has_dossier) if v)


def prominence_points(*, size_band="", company_category="", source_count=0, has_site=False) -> int:
    points = 40 if size_band == "medium_large" else 0
    category = str(company_category or "").lower()
    if "public limited" in category or re.search(r"\bplc\b", category):
        points += 20
    return points + 5 * min(max(int(source_count or 0) - 1, 0), 3) + (5 if has_site else 0)


def rank_score_of(*, filled: int, prominence: int) -> int:
    tier = 2 if filled >= 4 else 1 if filled >= 2 else 0
    return tier * TIER_STEP + min(max(int(prominence), 0), 99) * 10 + min(max(int(filled), 0), 9)


def profile_of(rank: Optional[int]) -> str:
    """full / partial / basic, from a stored rank_score."""
    return TIER_NAMES[min(2, max(0, int(rank or 0) // TIER_STEP))]


def _prominence_part(rank: Optional[int]) -> int:
    return (int(rank or 0) % TIER_STEP) // 10


def row_rank(row: Any, previous: Optional[int] = None) -> int:
    """The rank of a stored company, never lowering a prominence bonus the backfill job added earlier."""
    filled = sum(filled_parts(row).values())
    prominence = prominence_points(size_band=row.size_band or "", company_category=row.company_category or "",
                                   source_count=len(row.sources or []), has_site=bool(row.website or row.domain))
    return rank_score_of(filled=filled, prominence=max(prominence, _prominence_part(previous)))


def refresh_rank(row: Any) -> int:
    """Call after anything that adds a website, phone, email, officers or a dossier to a record."""
    row.rank_score = row_rank(row, row.rank_score)
    return row.rank_score


_SIC_CODE_RE = re.compile(r"(?<!\d)(\d{4,5})(?!\d)\s*-")
_DATE_FORMATS = ("%d/%m/%Y", "%Y-%m-%d")


def parse_date(value: Any):
    text_value = str(value or "").strip()[:10]
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text_value, fmt).date()
        except ValueError:
            continue
    return None


def derive_search_fields(data: Dict[str, Any]) -> Dict[str, Any]:
    """The filterable columns, worked out from what the source actually published -- only what's
    present, nothing inferred beyond the explicit mappings above."""
    out: Dict[str, Any] = {}
    sic_text = re.sub(r"\s+", " ", str(data.get("sic_text") or data.get("industry") or "")).strip()[:1000]
    if sic_text:
        out["sic_text"] = sic_text
        codes = list(dict.fromkeys(_SIC_CODE_RE.findall(sic_text)))
        if codes:
            out["sic_codes"] = "|" + "|".join(codes) + "|"
    postcode = re.sub(r"\s+", " ", str(data.get("postcode") or "")).strip().upper()[:12]
    if postcode:
        out["postcode"] = postcode
    born = parse_date(data.get("incorporation_date"))
    if born:
        out["incorporated_on"] = born
    band = SIZE_BANDS.get(str(data.get("accounts_category") or "").strip().upper())
    if band:
        out["size_band"] = band
    raw = data.get("raw") if isinstance(data.get("raw"), dict) else data
    flat = {str(k).strip(): v for k, v in raw.items()}  # some bulk-file headers carry a stray leading space
    for col, (header, path) in REGISTER_DATES.items():
        nested: Any = raw
        for step in path:
            nested = nested.get(step) if isinstance(nested, dict) else None
        when = parse_date(flat.get(header) or (nested if isinstance(nested, str) else ""))
        if when:
            out[col] = when
    return out


def _clean(value: Any, limit: int = 500) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]


def _norm(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(value or "").lower())


def identity_hash(*, registration_number: str = "", domain: str = "", name: str = "", postcode: str = "") -> str:
    """A registration number is the real identity when we have one; a domain is the next most
    reliable (same convention LeadAccount already uses to spot duplicates); a normalized name is
    the last resort -- and then the postcode is part of it, because a name alone is not a place
    (two hundred shops share a chain's name; a care home and a food-hygiene entry for the SAME
    premises share name AND postcode, and that is how two sources merge into one row). Any two
    sources that resolve to the same key must merge into one row, or the same company would show
    up twice."""
    key = _norm(registration_number) or _norm(domain) or (_norm(name) + ("|" + _norm(postcode) if _norm(postcode) else ""))
    if not key:
        raise ValueError("Need at least a registration number, domain or name to identify a business.")
    return hashlib.sha256(key.encode()).hexdigest()


CH_NUMBER_RX = r"^[A-Z0-9]{8}$"


def is_register_record(rec: Any) -> bool:
    """True for a record that carries a Companies House number, i.e. one the register itself gave us (not a web-search find)."""
    return bool(rec is not None and re.match(CH_NUMBER_RX, str(getattr(rec, "registration_number", "") or "").strip()))


async def prefer_register(db: AsyncSession, name: str, current: Optional["BusinessRecord"] = None, postcode: str = "") -> Optional["BusinessRecord"]:
    """The register record for a company when we hold exactly one Active company of that name (any capitals), else `current` unchanged.
    A name alone finds web-search duplicates ("AIVHUB LTd" typed by hand made one) before it finds the real Companies House record, and a
    duplicate has no status or number, so the organisation's exclusion rules would leave the company out. Two real companies of the same name
    are never guessed between: the postcode decides, or nothing changes."""
    if is_register_record(current):
        return current
    key = " ".join(str(name or "").lower().split())
    if not key:
        return current
    rows = (await db.execute(
        select(BusinessRecord).where(func.lower(BusinessRecord.name) == key, BusinessRecord.registration_number.op("~")(CH_NUMBER_RX),
                                     func.btrim(BusinessRecord.status) == "Active").limit(5))).scalars().all()
    if len(rows) > 1 and postcode:
        pc = re.sub(r"\s+", "", postcode).lower()
        rows = [r for r in rows if re.sub(r"\s+", "", r.postcode or "").lower() == pc]
    return rows[0] if len(rows) == 1 else current


async def find(db: AsyncSession, *, registration_number: str = "", domain: str = "", name: str = "", postcode: str = "") -> Optional[BusinessRecord]:
    """Cheap, no-network lookup against what the platform already has."""
    try:
        ih = identity_hash(registration_number=registration_number, domain=domain, name=name, postcode=postcode)
    except ValueError:
        return None
    return (await db.execute(select(BusinessRecord).where(BusinessRecord.identity_hash == ih))).scalars().first()


def own_site(url: Any) -> str:
    """The web address when it can be a company's own site; empty for a rating site, register or social page (never stored as the company's website)."""
    u = str(url or "").strip()
    return "" if u and any(d in u.lower() for d in DIRECTORY_SITES) else u


def tidy_field(field: str, value: str) -> str:
    """The stored form of a value: a register type code becomes its label, a lower-case status gets a capital."""
    from app.services import normalise

    if field == "company_category":
        return normalise.category_label(value)
    if field == "status" and value and value[0].islower() and " " not in value:
        return value[:1].upper() + value[1:]
    return value


def is_rawer(field: str, value: str, existing: str) -> bool:
    """True when `value` is a bare code and `existing` already says the same thing in words."""
    from app.services import normalise

    if field in ("industry", "sic_text"):
        return normalise.sic_is_bare(value) and not normalise.sic_is_bare(existing)
    if field == "company_category":
        return normalise.is_raw_category(value) and not normalise.is_raw_category(existing)
    return False


async def upsert(db: AsyncSession, *, source_id: str, source_type: str, confidence_tier: str, data: Dict[str, Any]) -> BusinessRecord:
    """Merge `data` into the shared record for the company it identifies, adding this source's
    citation. Only columns BusinessRecord actually has are ever read out of `data` -- anything
    else the caller passes (a user's own message text, an org's private notes, etc.) is simply
    never looked at, by construction, not by a check that could be skipped."""
    data = {**data, "website": own_site(data.get("website"))}
    name = _clean(data.get("name"))
    registration_number = _clean(data.get("registration_number"), 60)
    domain = _clean(data.get("domain"), 200).lower()
    if not (name or registration_number or domain):
        raise ValueError("A business record needs at least a name, domain or registration number.")
    ih = identity_hash(registration_number=registration_number, domain=domain, name=name, postcode=derive_search_fields(data).get("postcode", ""))
    from app.services.optouts import strip_blocked

    data = dict(data)
    await strip_blocked(db, [data])  # a person who opted out is never put back by a later lookup
    row = (await db.execute(select(BusinessRecord).where(BusinessRecord.identity_hash == ih))).scalars().first()
    incoming_rank = _TRUST.get(confidence_tier, 0)
    if row is None:
        row = BusinessRecord(id=f"biz_{uuid.uuid4().hex[:16]}", identity_hash=ih, name=name or domain or registration_number,
                              confidence_tier=confidence_tier, sources=[], raw_data={})
        db.add(row)
        current_rank = -1
    else:
        current_rank = _TRUST.get(row.confidence_tier or "llm_fallback", 0)
    for field in _FIELDS:
        value = tidy_field(field, _clean(data.get(field), 2000 if field == "description" else 300))
        if not value:
            continue
        existing = getattr(row, field, "") or ""
        if existing and is_rawer(field, value, existing):
            continue  # a lookup never swaps a clean value for a code ("Private Limited Company" for "ltd")
        if not existing or incoming_rank >= current_rank:
            setattr(row, field, value)
    for field, value in derive_search_fields(data).items():
        existing = getattr(row, field, None)
        if existing and is_rawer(field, value, existing):
            continue
        if not existing or incoming_rank >= current_rank:
            setattr(row, field, value)
    for field in _LIST_FIELDS:
        value = data.get(field)
        if not value:
            continue
        if not getattr(row, field, None) or incoming_rank >= current_rank:
            setattr(row, field, value)
    if incoming_rank > current_rank:
        row.confidence_tier = confidence_tier
    raw = dict(row.raw_data or {})
    docs = data.get("registry_docs")
    had = raw.get(source_id)
    if not (docs and isinstance(had, dict) and any(str(k).strip() == "CompanyNumber" for k in had)):  # the API reply goes to registry_docs; the register row stays
        raw[source_id] = {k: v for k, v in data.items() if k != "registry_docs"} if "raw" not in data else data["raw"]
    row.raw_data = raw
    sources = [s for s in (row.sources or []) if s.get("source_id") != source_id]
    sources.append({"source_id": source_id, "source_type": source_type, "confirmed_at": datetime.utcnow().isoformat()})
    row.sources = sources
    row.fetched_at = row.updated_at = datetime.utcnow()
    refresh_rank(row)
    if confidence_tier == "verified_registry":
        row.last_verified_at = datetime.utcnow()
    try:
        from app.services.embedding_service import generate_embedding_async

        text = " ".join(filter(None, [row.name, row.industry, row.region, row.description]))
        row.embedding = await generate_embedding_async(text, db=db) if text.strip() else row.embedding
    except Exception as err:  # semantic search is a convenience; a record must still save without it
        logger.debug(f"[business_records] embedding skipped for {row.id}: {err}")
    await db.flush()
    if docs and row.registration_number and confidence_tier == "verified_registry":
        from app.services import registry_docs

        await registry_docs.save(db, row.registration_number, docs, source_id=source_id)
    try:  # every website, phone, email and page the record now holds is also in the contact list
        from app.services import contact_points

        async with db.begin_nested():
            await contact_points.sync(db, row)
    except Exception as err:
        logger.debug(f"[business_records] contact list not updated for {row.id}: {err}")
    return row


_SUFFIX = re.compile(r"(limited|ltd|plc|llp|cic|uk)+$")


def company_match_key(name: Any) -> str:
    """A company name for matching across registers: letters and digits only, "the" in front and the legal ending dropped, so the ICO's
    "Acme Limited" meets Companies House's "ACME LTD"."""
    key = _norm(name)
    key = key[3:] if key.startswith("the") and len(key) > 6 else key
    return _SUFFIX.sub("", key) or key


_LEGAL_ENDING = re.compile(r"[\s.,]*\b(limited|ltd|plc|llp)\.?\s*$", re.I)


def has_company_ending(name: Any) -> bool:
    """True when a name ends like a company's: Ltd, Limited, PLC or LLP."""
    return bool(_LEGAL_ENDING.search(str(name or "")))


async def _register_company_hashes(db: AsyncSession, rows: List[Tuple[str, str, str]]) -> Dict[Tuple[str, str], str]:
    """(postcode, match key, name) per row -> the identity of the one Companies House company each row is, keyed (postcode, key), or ("", key)
    for a name-only match. A row joins the one company with its name at its postcode. A row whose name ends like a company's (Acme Ltd) may
    also join on its name alone, because the register's names are unique: the ICO lists where a company trades, Companies House where its
    office is registered. A name or a pair two companies share is left out: a guess there would merge two businesses."""
    out: Dict[Tuple[str, str], str] = {}
    ch = BusinessRecord.registration_number.op("~")(_CH_NUMBER)
    postcodes = sorted({pc for pc, _, _ in rows if pc})
    if postcodes:
        found = await db.execute(select(BusinessRecord.identity_hash, BusinessRecord.name, BusinessRecord.postcode)
                                 .where(BusinessRecord.postcode.in_(postcodes), ch))
        hits: Dict[Tuple[str, str], List[str]] = {}
        for ih, name, pc in found.all():
            hits.setdefault((pc, company_match_key(name)), []).append(ih)
        wanted = {(pc, key) for pc, key, _ in rows}
        out.update({k: v[0] for k, v in hits.items() if len(v) == 1 and k in wanted})
    named = {key: name for pc, key, name in rows if key and has_company_ending(name) and (pc, key) not in out}
    if named:
        variants = set()
        for name in named.values():
            base = re.sub(r"\s+", " ", _LEGAL_ENDING.sub("", str(name))).strip().lower()
            variants.update(f"{base} {end}" for end in ("ltd", "limited", "plc", "llp"))
        found = await db.execute(select(BusinessRecord.identity_hash, BusinessRecord.name).where(func.lower(BusinessRecord.name).in_(sorted(variants)), ch))
        by_key: Dict[str, List[str]] = {}
        for ih, name in found.all():
            by_key.setdefault(company_match_key(name), []).append(ih)
        out.update({("", key): v[0] for key, v in by_key.items() if len(v) == 1 and key in named})
    return out


UNCHANGED_RECHECK_DAYS = 7  # under company_check.FRESH_DAYS, so a skipped row never goes stale


async def bulk_upsert(db: AsyncSession, *, source_id: str, rows: List[Dict[str, Any]], match_companies: bool = False) -> int:
    """Returns how many rows were genuinely NEW (inserted); rows that matched an existing company
    and just refreshed it are not counted, so a re-run of the same file reports ~0 new.

    The fast path for a bulk, single-source import (a government registry's own monthly
    download, not a per-term search) -- hundreds of rows in one statement instead of one
    upsert() call per row, which would be far too slow at real scale. Every row here is trusted
    at verified_registry tier (only ever called for authoritative registry files, never scraped/
    LLM data), so there's no trust-tier comparison to make, only "don't blank out a field another
    source already found." Skips the per-record embedding upsert() computes -- doing that for
    millions of rows one at a time isn't viable; semantic search still works for any of these
    records once something else (a live lookup, a chat answer) re-confirms them normally.

    match_companies: a register that lists companies under its own number (the ICO's ZA123456) joins the Companies House company with the same
    name at the same postcode, or with the same name anywhere when the name ends like a company's (Ltd), instead of becoming a second record
    of it. Only an unshared match joins (_register_company_hashes)."""
    rows = [({**r, "website": own_site(r.get("website"))} if r.get("website") else r) for r in rows]
    if not rows:
        return 0
    from app.services import trading_names
    from app.services.optouts import strip_blocked

    await strip_blocked(db, rows)  # a person who opted out is never put back by a later import
    now = datetime.utcnow()
    sites: Dict[str, List[Dict[str, Any]]] = {}
    listed_names: Dict[str, List[str]] = {}
    values_by_hash: Dict[str, Dict[str, Any]] = {}  # one row per company per statement (Postgres rejects the same key twice)
    joins: Dict[Tuple[str, str], str] = {}
    if match_companies:
        joins = await _register_company_hashes(db, [(derive_search_fields(d).get("postcode") or "", company_match_key(d.get("name")), str(d.get("name") or ""))
                                                    for d in rows])
    for data in rows:
        name = _clean(data.get("name"))
        registration_number = _clean(data.get("registration_number"), 60)
        domain = _clean(data.get("domain"), 200).lower()
        if not (name or registration_number or domain):
            continue
        derived = derive_search_fields(data)
        try:
            ih = identity_hash(registration_number=registration_number, domain=domain, name=name, postcode=derived.get("postcode", ""))
        except ValueError:
            continue
        key = company_match_key(name)
        joined = (joins.get((derived.get("postcode") or "", key)) or joins.get(("", key))) if joins else None
        if joined:
            sites.setdefault(joined, []).append(data)
            ih = joined  # the shared row keeps its Companies House number: a second source only fills what is empty
        if source_id in trading_names.FIELDS and "trading_names" in data:
            known = listed_names.setdefault(ih, [])
            known += [n for n in trading_names.split(data.get("trading_names"), name) if n not in known]
        row: Dict[str, Any] = {
            "id": f"biz_{uuid.uuid4().hex[:16]}", "identity_hash": ih, "confidence_tier": "verified_registry",
            "sources": [{"source_id": source_id, "source_type": "bulk_csv", "confirmed_at": now.isoformat()}],
            # The FULL original row (every column the source published), not just what we mapped
            # to a dedicated field -- nothing the source publishes is thrown away, even for a
            # field that has no column of its own yet.
            "raw_data": {source_id: data.get("raw", data)}, "fetched_at": now, "last_verified_at": now,
            "created_at": now, "updated_at": now,
        }
        for field in _FIELDS:
            row[field] = _clean(data.get(field), 2000 if field == "description" else 300)
        for field in _DERIVED:
            row[field] = derived.get(field)
        rank = rank_score_of(
            filled=filled_count(website=row.get("website") or row.get("domain"), phone=row.get("phone"), email=row.get("email"), description=row.get("description")),
            prominence=prominence_points(size_band=derived.get("size_band") or "", company_category=row.get("company_category"),
                                         source_count=1, has_site=bool(row.get("website") or row.get("domain"))))
        row["rank_score"] = rank or None
        values_by_hash[ih] = row
    values = list(values_by_hash.values())
    if not values:
        return 0
    table = BusinessRecord.__table__
    stmt = pg_insert(table).values(values)
    sid = literal(source_id, String)
    sources_jsonb = cast(table.c.sources, JSONB)
    seen_by_this_source = func.coalesce(func.jsonb_path_exists(
        sources_jsonb, literal_column("'$[*] ? (@.source_id == $sid)'::jsonpath"), func.jsonb_build_object("sid", sid)), False)
    # A row only this source has ever described is refreshed freely (a monthly re-import must be
    # able to change a company's status). Once ANOTHER source has also described it, this source
    # only fills what is still empty -- so a charity register can add a charity's phone and website
    # to its Companies House row without ever overwriting the registry's name, status or address.
    only_this_source = func.coalesce(~func.jsonb_path_exists(
        sources_jsonb, literal_column("'$[*] ? (@.source_id != $sid)'::jsonpath"), func.jsonb_build_object("sid", sid)), True)
    update_cols = {f: case((only_this_source, func.coalesce(func.nullif(stmt.excluded[f], ""), table.c[f])),
                           else_=func.coalesce(func.nullif(table.c[f], ""), stmt.excluded[f])) for f in _FIELDS}
    update_cols.update({f: case((only_this_source, func.coalesce(stmt.excluded[f], table.c[f])),
                                else_=func.coalesce(table.c[f], stmt.excluded[f])) for f in _DERIVED})
    # Only the register publishes filing dates, and they move every year: its newest file always wins, even on a shared row.
    update_cols.update({f: func.coalesce(stmt.excluded[f], table.c[f]) for f in REGISTER_DATES})
    update_cols.update({
        "rank_score": func.greatest(table.c.rank_score, stmt.excluded.rank_score),  # ignores NULL; never lowers what a lookup earned
        "confidence_tier": "verified_registry",
        # Every source that has described the company is listed once, and its full original row is
        # kept under its own source id -- adding a second source never loses the first.
        "sources": case((seen_by_this_source, table.c.sources),
                        else_=cast(func.coalesce(sources_jsonb, literal_column("'[]'::jsonb")).op("||")(cast(stmt.excluded.sources, JSONB)), JSON)),
        "raw_data": case((func.coalesce(func.jsonb_exists(cast(table.c.raw_data, JSONB), sid), False), table.c.raw_data),
                         else_=cast(func.coalesce(cast(table.c.raw_data, JSONB), literal_column("'{}'::jsonb")).op("||")(cast(stmt.excluded.raw_data, JSONB)), JSON)),
        "fetched_at": stmt.excluded.fetched_at, "last_verified_at": stmt.excluded.last_verified_at,
        "updated_at": stmt.excluded.updated_at,
    })
    # A re-import of a row this source already gave, with nothing different and checked lately, is left alone: rewriting it touched
    # every index of the register for no change.
    content = [*_FIELDS, *_DERIVED, *REGISTER_DATES, "rank_score"]
    changed = or_(~seen_by_this_source, table.c.last_verified_at.is_(None),
                  table.c.last_verified_at < literal(now - timedelta(days=UNCHANGED_RECHECK_DAYS)),
                  *[update_cols[f].is_distinct_from(table.c[f]) for f in content])
    # xmax = 0 is how Postgres marks a row this very statement inserted (vs. one it updated).
    stmt = stmt.on_conflict_do_update(index_elements=["identity_hash"], set_=update_cols, where=changed).returning(literal_column("(xmax = 0)"))
    new = sum(1 for (inserted,) in (await db.execute(stmt)).all() if inserted)
    from app.services import trading_places

    if sites and source_id in trading_places.REGISTERS:
        await trading_places.remember_sites(db, source_id, sites)
    await trading_names.add_batch(db, source_id, listed_names)
    try:  # the contacts of this batch go in the contact list too, so a load never leaves companies out of it
        from app.services import contact_points

        async with db.begin_nested():
            await contact_points.bulk_add(db, values)
    except Exception as err:  # the list can always be rebuilt (scripts/sync_contact_points.py): it must never stop an import
        logger.warning(f"[business_records] contact list not updated for a batch: {err}")
    return new


async def lookup_scrape(db: AsyncSession, *, query: str, scope: str = "leadgen") -> Optional[BusinessRecord]:
    """Same idea as lookup()'s api-type fan-out, but for scrape-type sources (no structured API,
    just a URL pattern + LLM extraction -- see data_source_scraper.py)."""
    sources = (await db.execute(
        select(DataSource).where(DataSource.kind == "scrape", DataSource.status == "active")
    )).scalars().all()
    if not sources:
        return None
    from app.services import data_source_scraper

    for source in sources:
        try:
            profile = await data_source_scraper.run_source(db, source, query, scope=scope)
        except Exception as err:
            logger.warning(f"[business_records] scrape source {source.name} failed: {err}")
            continue
        if not profile:
            continue
        trust = (source.config or {}).get("trust_tier", "scraped")
        return await upsert(db, source_id=source.id, source_type="scrape", confidence_tier=trust, data=profile)
    return None


async def search(db: AsyncSession, *, keywords: Optional[List[str]] = None, region: str = "", limit: int = 20) -> List[BusinessRecord]:
    """Plain keyword/region filter over what's already in the shared store -- the Phase 1
    stand-in for "indirect business" matching (semantic_search below does the real thing once a
    record has an embedding); always run both and merge, since not every record has one yet."""
    stmt = select(BusinessRecord)
    if region:
        stmt = stmt.where(BusinessRecord.region.ilike(f"%{region}%"))
    if keywords:
        stmt = stmt.where(or_(*[
            or_(BusinessRecord.industry.ilike(f"%{k}%"), BusinessRecord.description.ilike(f"%{k}%"),
                BusinessRecord.name.ilike(f"%{k}%"))
            for k in keywords if k
        ]))
    rows = (await db.execute(stmt.order_by(BusinessRecord.updated_at.desc()).limit(limit))).scalars().all()
    return list(rows)


async def semantic_search(db: AsyncSession, query_text: str, *, limit: int = 10, min_score: float = 0.35) -> List[Tuple[BusinessRecord, float]]:
    """Finds businesses whose stored facts are *about* `query_text` even when no field matches
    it literally -- "anything related to logistics, even indirectly" style asks. Same pgvector-
    with-Python-fallback pattern as app.services.rag_service.search_knowledge."""
    if not query_text.strip():
        return []
    from app.services.embedding_service import generate_embedding_async

    query_embedding = await generate_embedding_async(query_text.strip(), db=db)
    try:
        stmt = (
            select(BusinessRecord, (1 - BusinessRecord.embedding.cosine_distance(query_embedding)).label("score"))
            .where(BusinessRecord.embedding.isnot(None))
            .order_by(BusinessRecord.embedding.cosine_distance(query_embedding))
            .limit(limit)
        )
        rows = (await db.execute(stmt)).all()
        return [(row, float(score)) for row, score in rows if score is not None and float(score) >= min_score]
    except Exception as err:
        logger.debug(f"[business_records] pgvector search fallback to in-memory: {err}")
    import math

    def cosine(a: List[float], b: List[float]) -> float:
        if not a or not b or len(a) != len(b):
            return 0.0
        dot = sum(x * y for x, y in zip(a, b))
        na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(y * y for y in b))
        return dot / (na * nb) if na and nb else 0.0

    all_rows = (await db.execute(select(BusinessRecord).where(BusinessRecord.embedding.isnot(None)))).scalars().all()
    scored = [(r, cosine(query_embedding, r.embedding)) for r in all_rows]
    scored = [(r, s) for r, s in scored if s >= min_score]
    scored.sort(key=lambda x: x[1], reverse=True)
    return scored[:limit]


async def lookup(db: AsyncSession, *, name: str = "", domain: str = "", registration_number: str = "", scope: str = "leadgen") -> Optional[BusinessRecord]:
    """The one entry point for "what do we know about this company": checks the shared store
    first (instant, free); then every active api-type DataSource; then every active scrape-type
    DataSource. Stops at the first hit and saves it for everyone else who asks next. The caller
    (business_lookup.py / lead_accounts.py) still falls back to the general-LLM web search when
    even this returns nothing."""
    cached = await find(db, registration_number=registration_number, domain=domain, name=name)
    if cached:
        return cached
    query = registration_number or domain or name
    if not query:
        return None
    sources = (await db.execute(
        select(DataSource).where(DataSource.kind == "api", DataSource.status == "active")
    )).scalars().all()
    from app.services import data_source_connector as connector
    from app.services.company_check import with_own_register_key

    sources = await with_own_register_key(list(sources))
    for source in sources:
        if not (source.provides_fields or source.config):
            continue
        try:
            hits = await connector.search(source, query)
        except Exception as err:  # a misbehaving source must never break the lookup for the rest
            logger.warning(f"[business_records] {source.name} search failed: {err}")
            continue
        if not hits:
            continue
        try:
            profile = await connector.fetch_profile(source, hits[0])
        except Exception as err:
            logger.warning(f"[business_records] {source.name} profile fetch failed: {err}")
            continue
        if not profile.get("name") and not profile.get("registration_number"):
            continue
        # A source's own config says how much to trust it (a government registry API vs. some
        # other structured API aren't the same reliability) -- never assumed from `kind` alone.
        trust = (source.config or {}).get("trust_tier", "scraped")
        return await upsert(db, source_id=source.id, source_type=source.kind, confidence_tier=trust, data=profile)
    return await lookup_scrape(db, query=query, scope=scope)


FILTER_KEYS = ("keyword", "sector", "sic_codes", "towns", "areas", "postcode_prefixes", "local_authorities", "status", "company_category", "size_bands",
               "min_age_years", "max_age_years", "employees_min", "employees_max", "include_no_employees", "include_holding", "include_contacted", "contacted_days", "name_contains", "has_website", "has_email", "has_phone", "has_email_or_phone",
               "not_keyword", "not_towns", "not_company_category", "saved", "notes", "include_non_business", "include_secondary_activity",
               "company_types", "exclude_charities", "legal_form", "record_sources", "exclude_items", "industry_types",
               # Phase 4: radius, register signals; Phase 7d: website signals
               "near", "signals", "site",
               # plan 16, step 1.2: how far back "New company" and "New director" look
               "new_company_days", "new_director_days",
               # which source gave the phone, email or website, and whether the number has a TPS/CTPS result
               "tps_checked", "tps_status", "has_google_data", "data_from",
               # companies your organisation has enriched (Enrich contact / research), or not yet
               "enriched",
               # from the ONS Postcode Directory: urban/rural and the deprivation decile of the company's postcode
               "area_kind", "imd_deciles")
COUNT_CAP = 10_000
# Memory each search query may use for its row bitmap, for its own transaction only. At the server's 4MB a wide search (13 trades
# across BN) overflowed it: the bitmap went lossy, every row of 55,000 blocks was read and checked again, and the count took 13-16s
# instead of 2s, so with the FSB rules on it ran past the time limit ("That search is too broad to finish").
SEARCH_WORK_MEM = "64MB"


# How long one search statement may run. 25s for anything a person types; the opening list (nothing asked for) is a fixed, known query
# that is read once and kept (see lead_accounts.search_companies), so it may take longer the first time a person's areas are read from disk.
SEARCH_TIMEOUTS = ("8s", "25s", "60s", "120s")
SEARCH_TIMEOUT: "contextvars.ContextVar[str]" = contextvars.ContextVar("search_timeout", default="25s")


async def _search_limits(db: AsyncSession) -> None:
    """A runaway filter must never tie up the database (25s), and a wide one must not go lossy for lack of memory."""
    limit = SEARCH_TIMEOUT.get()
    await db.execute(text(f"SET LOCAL statement_timeout = '{limit if limit in SEARCH_TIMEOUTS else '25s'}'"))
    await db.execute(text(f"SET LOCAL work_mem = '{SEARCH_WORK_MEM}'"))
    await _custom_plans(db)
    await _check_trading_index(db)


# [when checked, whether a postcode search may also read trading_postcode]. None until checked (SQLite, tests): the column is read.
_TRADING_IX: List[Any] = [0.0, None]


async def _check_trading_index(db: AsyncSession) -> None:
    """D-1: without ix_business_records_trading_postcode the trading_postcode arm of a postcode search makes Postgres read the whole
    table (15 s on 0.8M rows, a time-out on live). Until that index is built on a big store, a postcode search reads the registered
    postcode only, which its own index serves."""
    import time

    if time.monotonic() - _TRADING_IX[0] < 60:
        return
    try:
        ok = (await db.execute(text(
            "SELECT COALESCE((SELECT MAX(reltuples) FROM pg_class WHERE relname = 'business_records'), 0) < 200000 OR EXISTS ("
            "SELECT 1 FROM pg_class c JOIN pg_index i ON i.indexrelid = c.oid "
            "WHERE c.relname = 'ix_business_records_trading_postcode' AND i.indisvalid AND i.indisready)"))).scalar()
    except Exception as err:
        logger.warning(f"[business_records] trading postcode index check failed: {err}")
        return
    if not ok and _TRADING_IX[1] is not False:
        logger.warning("[business_records] ix_business_records_trading_postcode is missing: postcode searches skip trading_postcode until it is built")
    _TRADING_IX[0], _TRADING_IX[1] = time.monotonic(), bool(ok)


async def _custom_plans(db: AsyncSession) -> None:
    """Plan each search with its real values. A reused generic plan sees `postcode LIKE $1` with no known prefix and a partial index's
    condition as unprovable, so after a few runs every postcode search read the whole table."""
    await db.execute(text("SET LOCAL plan_cache_mode = force_custom_plan"))


# A typed search never fails for being broad: the count and the ordered page each get their own share of the time. A count that runs
# out means "more than COUNT_CAP" (the summary works out the real figure later); a page that can't be put in the order asked for in time
# is read in register order instead, with a note, so the first page always shows and the person can still page through.
COUNT_SECONDS = 8
PAGE_SECONDS = 15
_SLOW_ORDERS: Dict[str, float] = {}  # search + order -> when it last ran out of time: its later pages go straight to register order
_SLOW_TTL = 600.0


async def _within(db: AsyncSession, seconds: int, work) -> Tuple[Any, bool]:
    """(result, True), or (None, False) when a statement of `work` ran past its own `seconds`. The search's usual limits come back after."""
    if db.get_bind().dialect.name != "postgresql":
        return await work(), True
    try:
        async with db.begin_nested():
            await db.execute(text(f"SET LOCAL statement_timeout = '{int(seconds)}s'"))
            out = await work()
    except Exception as err:
        if "statement timeout" not in str(err).lower():
            raise
        await _search_limits(db)
        return None, False
    await _search_limits(db)  # a released savepoint keeps its SET LOCAL: put the search's own limit back
    return out, True


# Named, not SEARCH_TIMEOUTS[0]: when "8s" was added in front of the tuple, [0] stopped meaning the typed search's 25 s, so no typed
# search split its time any more and a broad one ran its count to the limit and failed ("That search is too broad to finish").
_TYPED_TIMEOUTS = ("25s",)  # the assistant's 8 s probe sets its own shorter limits around the whole search


def _guarded() -> bool:
    """Only a typed search (the usual 25 s) splits its time. The opening list has its own longer limit and background reading."""
    return SEARCH_TIMEOUT.get() in _TYPED_TIMEOUTS


class _Uncounted(int):
    """A count that ran out of time: it stands at "more than COUNT_CAP" for the decisions that need a number, and the page says the
    real total is still to come (total_pending), so the screen takes the summary's figure when it arrives, however small."""


_COUNTS: Dict[str, Tuple[float, int]] = {}  # one count's query -> (when, count): the next page of the same search doesn't count again
_COUNTS_TTL = 300.0


def _count_key(where) -> str:
    import json

    from app.core import tenancy

    compiled = where.compile()
    return f"{tenancy.current_org()}|{compiled}|{json.dumps(compiled.params, sort_keys=True, default=str)}"  # the organisation: "my saved"


_FLIGHTS: Dict[str, asyncio.Lock] = {}
_JUST_COUNTED = 10.0  # a page-1 count made this recently by someone else running the same search is used, not made again


def _flight(key: str) -> asyncio.Lock:
    """One lock per identical query, so many people opening the same search run it once and the rest wait for its answer."""
    if len(_FLIGHTS) > 1000:
        for k in [k for k, v in _FLIGHTS.items() if not v.locked()]:
            _FLIGHTS.pop(k, None)
    return _FLIGHTS.setdefault(key, asyncio.Lock())


async def _remember_count(db: AsyncSession, where, fresh_for: float = _JUST_COUNTED) -> int:
    """Count now (page 1) and keep it for the later pages of the same search."""
    import time

    key = _count_key(where)
    async with _flight("count|" + key):
        hit = _COUNTS.get(key)
        if hit and time.monotonic() - hit[0] < fresh_for:  # an _Uncounted one too: counting again would run out the same way
            return hit[1]
        n = await _count_now(db, where)
        if len(_COUNTS) > 500:
            _COUNTS.clear()
        _COUNTS[key] = (time.monotonic(), n)
        return n


async def _search_count(db: AsyncSession, where) -> int:
    """A later page: the count page 1 made, or a fresh one when it has lapsed (or page 1 was answered from the page cache)."""
    import time

    hit = _COUNTS.get(_count_key(where))
    if hit and time.monotonic() - hit[0] < _COUNTS_TTL:
        return hit[1]
    return await _remember_count(db, where, fresh_for=_COUNTS_TTL)


async def _count_now(db: AsyncSession, where) -> int:
    """The capped total for a typed search. Counting 10,000 matches of a broad filter took 16 s on live, before the page was even read,
    and a count that ran out failed the whole search: now it has COUNT_SECONDS and then stands at "more than COUNT_CAP"."""
    if not _guarded():
        return await _capped_count(db, where)
    n, done = await _within(db, COUNT_SECONDS, lambda: _capped_count(db, where))
    return n if done else _Uncounted(COUNT_CAP + 1)


async def _rows(db: AsyncSession, where, order: list, limit: int, offset: int, ids: bool = False) -> List[Any]:
    """A page of companies in this order, or only their ids (`ids`)."""
    if limit <= 0:
        return []
    what = BusinessRecord.id if ids else BusinessRecord
    return list((await db.execute(select(what).where(where).order_by(*order).limit(limit).offset(max(0, offset)))).scalars().all())


async def _by_ids(db: AsyncSession, ids: List[str]) -> List[Any]:
    """These companies, in this order (one that has gone since is left out)."""
    if not ids:
        return []
    got = {r.id: r for r in (await db.execute(select(BusinessRecord).where(BusinessRecord.id.in_(ids)))).scalars().all()}
    return [got[i] for i in ids if i in got]


def _newest_walks_index(f: Dict[str, Any], broadened: bool) -> bool:
    """Whether "newest first" is the plain date order (no main-trade-first part), the one that walks the date index."""
    return not broadened and not _primary_trade_first(f)


async def _newest_rows(db: AsyncSession, where, order: list, limit: int, offset: int, ids: bool = False) -> List[Any]:
    """Newest first, with the companies that have no incorporation date after all the dated ones. A plain DESC walk of the date index
    meets the ~700,000 undated companies first, checking every one against the filters before it reaches a dated company: a broad
    filter ran past a minute that way. The dated part is walked from the newest; the undated tail follows in register order."""
    B = BusinessRecord
    dated = and_(where, B.incorporated_on.isnot(None))
    rows = await _rows(db, dated, order, limit, offset, ids)
    if len(rows) >= limit:
        return rows
    seen = offset + len(rows) if rows else await _count_upto(db, dated, offset)  # how many dated companies come before the tail
    return rows + await _rows(db, and_(where, B.incorporated_on.is_(None)), [B.id], limit - len(rows), offset - seen, ids)


# Paging on: the order is worked out once for ORDER_BLOCK companies and kept, so pages 2 to 20 don't each score and sort the whole
# list again. For a person's own areas in Best fit order that was every one of ~72,000 companies per page (20-45 s each when cold).
# 500 holds a whole number of pages at every page size (25, 50, 100, 250). Page 1 stays a plain 25-row read, the quickest first answer.
ORDER_BLOCK = 500
BLOCK_SECONDS = 10
_ORDERED: Dict[str, Tuple[float, Optional[List[str]]]] = {}  # search + order + block start -> (when, ids in order; None: too slow to read)
_ORDERED_TTL = 300.0


SORT_WORDS = {"best": "best match", "newest": "newest first", "name": "A to Z", "fit": "best fit", "employees": "most employees", "age": "oldest first", "distance": "nearest first"}


def slow_order_note(sort: str) -> str:
    return (f"So many companies match that they couldn't be put in {SORT_WORDS.get(sort, 'that')} order in time, so they're listed "
            "in register order. Add a town or a narrower sector to sort them")


async def _page(db: AsyncSession, where, f: Dict[str, Any], used: str, broadened: bool, fit, limit: int, offset: int,
                slow_key: str) -> Tuple[List[Any], bool]:
    """(rows, in_register_order). The page in the order asked for; when that order can't be worked out in PAGE_SECONDS, the same
    companies in register (id) order, which needs no sort, so a broad search still shows its first page and can be paged through."""
    import time

    order = _order(used, f, broadened, fit)
    newest = used == "newest" and _newest_walks_index(f, broadened)

    async def ordered():
        if newest:
            return await _newest_rows(db, where, order, limit, offset)
        return await _rows(db, where, order, limit, offset)

    if not _guarded():
        return await ordered(), False
    hit = _SLOW_ORDERS.get(slow_key)
    if not (hit and time.monotonic() - hit < _SLOW_TTL):
        start = offset - offset % ORDER_BLOCK
        if offset and offset + limit <= start + ORDER_BLOCK:
            key = f"{slow_key}|{start}"
            kept = _ORDERED.get(key)
            if not (kept and time.monotonic() - kept[0] < _ORDERED_TTL):

                async def block():
                    if newest:
                        return await _newest_rows(db, where, order, ORDER_BLOCK, start, ids=True)
                    return await _rows(db, where, order, ORDER_BLOCK, start, ids=True)

                ids, done = await _within(db, BLOCK_SECONDS, block)
                if len(_ORDERED) > 200:
                    _ORDERED.clear()
                kept = _ORDERED[key] = (time.monotonic(), list(ids) if done else None)  # None: this search reads its pages one by one
            if kept[1] is not None:
                return await _by_ids(db, kept[1][offset - start:offset - start + limit]), False
        rows, done = await _within(db, PAGE_SECONDS, ordered)
        if done:
            return rows, False
        if len(_SLOW_ORDERS) > 500:
            _SLOW_ORDERS.clear()
        _SLOW_ORDERS[slow_key] = time.monotonic()  # page 2 must be in the same order as page 1
    return await _rows(db, where, [BusinessRecord.id], limit, offset), True
# A trade search returns companies whose MAIN activity is the trade. When fewer than this many do, the search also takes
# companies that list the trade only as a side activity (a later SIC code), and says so ("broadened").
BROADEN_BELOW = 5
DIRECTORY_SITES = ("food.gov.uk", "facebook.com", "yell.com", "tripadvisor.", "linkedin.com", "instagram.com", "twitter.com", "companieshouse.gov.uk",
                   "company-information.service.gov.uk", "google.com/maps", "192.com", "yelp.")
_POSTCODE_LIKE = re.compile(r"^[A-Z]{1,2}\d[A-Z\d]?( ?\d[A-Z]{2})?$")
_NEEDS_ONE_OF = ("keyword", "sector", "sic_codes", "towns", "areas", "postcode_prefixes", "local_authorities", "name_contains", "near", "signals", "site")
SIGNAL_KEYS = ("new_director", "accounts_due", "filed_late", "new_company")
# The windows offered for "New company" and "New director" (plan 16, step 1.2). Without one, fit_score's defaults stay (365 and 90 days).
SIGNAL_WINDOWS = {"new_company": ("new_company_days", (30, 90, 365)), "new_director": ("new_director_days", (30, 90))}
SITE_KEYS = ("mtd", "hiring", "software", "bcorp")
_DISTRICT = re.compile(r"[A-Z]{1,2}\d[A-Z\d]?")
MAX_DISTRICTS = 120


def _like(term: str, *, prefix_only: bool = False, exact: bool = False) -> str:
    safe = str(term).strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return safe if exact else (f"{safe}%" if prefix_only else f"%{safe}%")


_NUMBER = re.compile(r"[A-Za-z]{0,2}\d{5,8}")


def _number_forms(term: str) -> List[str]:
    """A typed company number as the forms it can be stored in: Companies House pads to 8 characters (1234567 is 01234567; SC123456 stays)."""
    t = str(term).strip().replace(" ", "")
    if not _NUMBER.fullmatch(t):
        return []
    return [t.zfill(8)] if t.isdigit() else [t.upper()]


_SHORT_WORD = re.compile(r"[A-Za-z]{2,5}")


def _whole_word(term: str, col: Any) -> Any:
    """A short word must be a word on its own: "tax" is not "Stax" or "Taxi". A longer plain word must start a word ("dental"
    is "Dental care" and "Dentalcare", not "Accidental Films"). Anything else (spaces, digits, hyphens) keeps the contains match."""
    t = str(term).strip()
    if _SHORT_WORD.fullmatch(t):
        return col.op("~*")(r"\m" + t + r"\M")
    if re.fullmatch(r"[A-Za-z]{6,}", t):
        return col.op("~*")(r"\m" + t)
    return col.ilike(_like(term), escape="\\")


def _by_name_or_number(term: str, *cols: Any, words: bool = False) -> Any:
    """The term in any of these columns, or, when it is a company number, the register's number exactly (uses the index).
    With `words`, a short term must match whole words in every column ("tax" is not "Taxi operation")."""
    hits = [(_whole_word(term, c) if words else c.ilike(_like(term), escape="\\")) for c in cols]
    forms = _number_forms(term)
    if forms:
        hits.append(BusinessRecord.registration_number.in_(forms))
    return or_(*hits)


def _trades_as(terms: List[str], words: bool = True) -> Any:
    """D-22: a register lists a trading name with one of these words in it. The ids are read once as an array, so the primary key serves them."""
    from app.models.models import CompanyTradingName as T

    test = or_(*[_whole_word(t, T.name) if words else T.name.ilike(_like(t), escape="\\") for t in terms])
    ids = select(func.coalesce(func.array_agg(T.business_record_id), cast(literal_column("'{}'"), ARRAY(String)))).where(test).scalar_subquery()
    return BusinessRecord.id == any_(cast(ids, ARRAY(String)))


def _as_list(value: Any) -> List[str]:
    if not value:
        return []
    items = value if isinstance(value, (list, tuple)) else [value]
    return [str(v).strip() for v in items if str(v).strip()]


def normalize_filters(filters: Dict[str, Any]) -> Dict[str, Any]:
    """Keeps only the filter keys we know, in a predictable shape, so a model-written filter dict
    can never inject anything else into the query."""
    out: Dict[str, Any] = {}
    from app.services.fit_score import COMPANY_TYPES

    for key in ("keyword", "sector", "sic_codes", "towns", "areas", "postcode_prefixes", "local_authorities", "size_bands", "not_keyword", "not_towns", "not_company_category",
                "company_types"):
        values = _as_list((filters or {}).get(key))
        if key == "sic_codes":
            from app.services import sic2003

            values = [re.sub(r"\D", "", v) for v in values if re.sub(r"\D", "", v)]
            values = list(dict.fromkeys(n for v in values for n in (sic2003.modern(v) or [v])))  # a typed SIC 2003 code is searched as its 2007 code
        if key == "size_bands":
            values = [v for v in values if v in {"micro", "small", "medium_large", "dormant"}]
        if key == "company_types":
            values = [v for v in dict.fromkeys(values) if v in COMPANY_TYPES]
        if key in ("keyword", "sector", "not_keyword"):
            values = [v for v in values if len(re.sub(r"[^0-9A-Za-z]", "", v)) >= 2]
        if values:
            out[key] = values
    kind = str((filters or {}).get("area_kind") or "").strip().lower()
    if kind in ("urban", "rural"):
        out["area_kind"] = kind
    deciles = sorted({int(v) for v in _as_list((filters or {}).get("imd_deciles")) if str(v).strip().isdigit() and 1 <= int(v) <= 10})
    if deciles and len(deciles) < 10:
        out["imd_deciles"] = deciles
    for key in ("status", "company_category", "name_contains"):
        value = str((filters or {}).get(key) or "").strip()
        if value:
            out[key] = value
    form = str((filters or {}).get("legal_form") or "").strip().lower()
    if form in ("company", "sole"):
        out["legal_form"] = form
    items = [v[:80] for v in dict.fromkeys(_as_list((filters or {}).get("exclude_items"))) if len(re.sub(r"[^0-9A-Za-z]", "", v)) >= 2][:300]
    if items:
        out["exclude_items"] = items
    kinds = [v[:120] for v in dict.fromkeys(_as_list((filters or {}).get("industry_types"))) if "|" not in v and len(re.sub(r"[^0-9A-Za-z]", "", v)) >= 2][:20]
    if kinds:
        out["industry_types"] = kinds
    wide = []
    for w in ((filters or {}).get("widened_from") or [])[:5]:  # what a search was widened by, kept so the chip can undo it; it never reaches the query
        if isinstance(w, dict) and str(w.get("term") or "").strip():
            wide.append({"term": str(w["term"])[:80], "sic_codes": [re.sub(r"\D", "", str(c)) for c in (w.get("sic_codes") or [])[:10] if re.sub(r"\D", "", str(c))]})
    if wide:
        out["widened_from"] = wide
    # A kind of the trade no register records ("Indian vegetarian" restaurants). Kept so the person is told and Google can be asked for it;
    # like widened_from, it never reaches the query.
    special = re.sub(r"\s+", " ", re.sub(r"[^0-9A-Za-z&' -]", " ", str((filters or {}).get("speciality") or ""))).strip()[:60]
    if len(special) >= 3:
        out["speciality"] = special
    picked = [v for v in dict.fromkeys(_as_list((filters or {}).get("record_sources"))) if v in RECORD_SOURCES]
    if picked:
        out["record_sources"] = picked
    for key in ("min_age_years", "max_age_years"):
        try:
            value = float((filters or {}).get(key))
        except (TypeError, ValueError):
            continue
        if 0 <= value <= MAX_AGE_YEARS:  # also rejects nan and inf, which would crash the date sum
            out[key] = value
    for key in ("employees_min", "employees_max"):
        try:
            value = int(float((filters or {}).get(key)))
        except (TypeError, ValueError, OverflowError):
            continue
        if 0 <= value <= 10_000_000:
            out[key] = value
    try:
        days = int(float((filters or {}).get("contacted_days")))
        if 1 <= days <= 3650 and days != CONTACTED_DAYS:
            out["contacted_days"] = days
    except (TypeError, ValueError, OverflowError):
        pass
    if (filters or {}).get("include_no_employees") and ("employees_min" in out or "employees_max" in out):
        out["include_no_employees"] = True
    if str((filters or {}).get("tps_status") or "").strip().lower() in TPS_STATUSES:  # On TPS / Not on TPS: a result is needed to say either
        out["tps_status"] = str(filters["tps_status"]).strip().lower()
    picked = [v for v in dict.fromkeys(x.lower() for x in _as_list((filters or {}).get("data_from"))) if v in DATA_FROM]
    if picked:
        out["data_from"] = picked
    for key in ("has_website", "has_email", "has_phone", "has_email_or_phone", "tps_checked", "has_google_data", "include_non_business", "include_holding", "include_contacted", "include_secondary_activity", "name_whole_word", "complete_commercial", "not_complete_commercial", "complete_first",
                "exclude_charities"):
        if (filters or {}).get(key):
            out[key] = True
    # Phase 4: "within N miles of a postcode" arrives as the districts inside the radius (see icp._districts_within)
    near = (filters or {}).get("near")
    if isinstance(near, dict):
        districts = list(dict.fromkeys(d for d in (str(x).strip().upper() for x in (near.get("districts") or [])) if _DISTRICT.fullmatch(d)))[:MAX_DISTRICTS]
        try:
            miles = min(50.0, max(0.5, float(near.get("miles"))))
        except (TypeError, ValueError):
            miles = 0.0
        if districts and miles:
            label = " ".join(str(near.get("postcode") or "").split())[:40]
            out["near"] = {"postcode": label.upper() if _POSTCODE_LIKE.match(label.upper()) else label, "miles": miles, "districts": districts}
    for key, allowed in (("signals", SIGNAL_KEYS), ("site", SITE_KEYS)):
        picked = [v for v in dict.fromkeys(_as_list((filters or {}).get(key))) if v in allowed]
        if picked:
            out[key] = picked
    # A window is kept only beside its own signal, and only as one of the windows offered, so a stray value never splits a cache key.
    for signal, (key, allowed) in SIGNAL_WINDOWS.items():
        try:
            days = int((filters or {}).get(key) or 0)
        except (TypeError, ValueError):
            days = 0
        if days in allowed and signal in out.get("signals", []):
            out[key] = days
    if str((filters or {}).get("saved") or "") in ("only", "exclude"):  # your own lists: only companies already in one, or none of them
        out["saved"] = str(filters["saved"])
    if str((filters or {}).get("enriched") or "") in ("only", "not"):  # companies your organisation has enriched, or not yet
        out["enriched"] = str(filters["enriched"])
    if str((filters or {}).get("notes") or "") == "only":  # only companies someone in the organisation has written a note on
        out["notes"] = "only"
    # Exactly "Active" unless the caller deliberately asks for something else or "any".
    out["status"] = out.get("status") or "Active"
    return out


_NB_INDUSTRY = r"(school|college|university|nursery|pre-school|preschool|childcare|caring premises|care home|hospital|community|church|place of worship|chapel|mosque|temple|charity|food ?bank)"
_NB_NAME = r"\m(school|academy|church|nursery|college|community centre|food ?bank|primary|chapel|mosque)\M"
MAX_AGE_YEARS = 200.0
# Whole words (and their plurals): "healthcare" or "Templeton" must not count as asking for care homes or temples.
_NB_WORDS = re.compile(r"\b(?:school|college|university|nursery|childcare|care|hospital|community|church|charity|food ?bank|academy|chapel|mosque|temple|place of worship)(?:s|es)?\b", re.I)


# Left out unless asked for (AI-8): head offices, holding companies, residents' management companies and dormant companies, by main activity.
DEFAULT_LEFT_OUT_SIC = ("70100", "64209", "64205", "98000", "99999")
_HOLDING_WORDS = re.compile(r"\b(?:head ?offices?|holding|holdings|dormant|residents?|management compan(?:y|ies)|rtm|resident management)\b", re.I)


def wants_holding(f: Dict[str, Any]) -> bool:
    """Head offices, holding, dormant and residents' management companies are left out unless the person asks: the switch, a SIC code of theirs, a word, or the Dormant size."""
    if f.get("include_holding") or "dormant" in (f.get("size_bands") or []):
        return True
    if any(str(c)[:5] in DEFAULT_LEFT_OUT_SIC for c in f.get("sic_codes") or []):
        return True
    typed = " ".join(list(f.get("keyword") or []) + list(f.get("sector") or []) + [str(f.get("name_contains") or "")])
    return bool(_HOLDING_WORDS.search(typed))


def _wants_non_business(f: Dict[str, Any]) -> bool:
    """Schools, churches and community places are left out unless the person asks for them, or searches for one of those words."""
    if f.get("include_non_business"):
        return True
    typed = " ".join(list(f.get("keyword") or []) + list(f.get("sector") or []) + [str(f.get("name_contains") or "")])
    return bool(_NB_WORDS.search(typed))


def _postcode_match(prefix: str, col: Any = None) -> Any:
    """LS1 means the LS1 district (LS1 4AB), never LS10 to LS19; EC1 still takes EC1A to EC1Y, which are letters, not other districts.
    A prefix with a space, or ending in a letter (LS, LS1 4), is read as typed."""
    p = prefix.strip().upper()
    col = BusinessRecord.postcode if col is None else col
    like = col.like(_like(p, prefix_only=True), escape="\\")  # left bare so a postcode index can still serve it
    if " " not in p and p[-1:].isdigit():
        if p in _LETTER_SUBDISTRICTS:
            return and_(like, ~col.op("~")("^" + re.escape(p) + "[0-9]"))
        # Stored postcodes have their space (BN1 4AB), or are the bare district: "BN1 " reads only BN1 from the index, where "BN1"
        # would read BN10 to BN19 too and throw them away row by row (five times the rows for BN1 to BN3).
        return or_(col.like(_like(p, exact=True) + " %", escape="\\"), col == p)  # _like trims the space
    return like


# Districts split into lettered ones (EC1A, W1F, SW1A): the only places where a district's postcodes don't all start "district ".
_LETTER_SUBDISTRICTS = frozenset({"EC1", "EC2", "EC3", "EC4", "WC1", "WC2", "W1", "SW1", "N1", "E1", "NW1", "SE1"})


def check_filters(filters: Dict[str, Any]) -> None:
    """Refuses a search that could only hang or mislead, with words the person can act on. Raises ValueError."""
    raw = filters or {}
    for key in ("keyword", "name_contains", "sector"):
        given = _as_list(raw.get(key))
        if given and not [t for t in given if len(re.sub(r"[^0-9A-Za-z]", "", t)) >= 2]:
            raise ValueError("Type at least two letters or digits to search.")
    lo_e, hi_e = raw.get("employees_min"), raw.get("employees_max")
    try:
        if lo_e not in (None, "") and hi_e not in (None, "") and float(lo_e) > float(hi_e):
            raise ValueError("The fewest employees can't be more than the most.")
    except TypeError:
        pass
    lo, hi = raw.get("min_age_years"), raw.get("max_age_years")
    for v in (lo, hi):
        try:
            if v not in (None, "") and float(v) < 0:
                raise ValueError("A company's age can't be negative.")
        except (TypeError, ValueError) as err:
            if "negative" in str(err):
                raise
    try:
        if lo not in (None, "") and hi not in (None, "") and float(lo) > float(hi):
            raise ValueError("The youngest age is above the oldest. Swap them.")
    except (TypeError, ValueError) as err:
        if "youngest" in str(err):
            raise


def can_broaden(f: Dict[str, Any]) -> bool:
    """A trade was asked for and side activities were not already included, so a thin result may take them in."""
    return bool((f.get("keyword") or f.get("sector") or f.get("sic_codes")) and not f.get("include_secondary_activity"))


def _main_part(col: Any) -> Any:
    """The main activity of a trade text: sic_text and industry list activities as "69201 - Accounting | 45112 - Sale of used cars",
    main one first."""
    return func.split_part(func.coalesce(col, ""), " | ", 1)


def _trade_text(term: str, col: Any, any_activity: bool) -> Any:
    """The trade word in the main activity, or in any listed activity. The whole-column match stays first so the
    trigram index still finds the rows; the main-part test only rechecks them."""
    hit = _whole_word(term, col)
    return hit if any_activity else and_(hit, _whole_word(term, _main_part(col)))


def _sic_code(code: str, any_activity: bool) -> Any:
    """sic_codes is "|45112|69201|", main code first: the main code is the one right after the opening bar."""
    return _sic_codes([code], any_activity)


def _sic_codes(codes: List[str], any_activity: bool) -> Any:
    """Any of these codes, each test once: a code another one already starts (74120 after 7412) is covered by it."""
    from app.services import sic2003

    wanted = set()
    for code in codes:
        wanted.update([str(code), *sic2003.OLD_FOR_NEW.get(str(code), [])])  # a company still filed under the old SIC 2003 code is found by the 2007 one
    kept = [c for c in sorted(wanted) if c and not any(o != c and c.startswith(o) for o in wanted if o)]
    clauses = [BusinessRecord.sic_codes.like(f"%|{_like(c, exact=True)}%" if any_activity else f"|{_like(c, exact=True)}%", escape="\\")
               for c in kept]
    if not clauses:
        return literal(False)
    return or_(*clauses) if len(clauses) > 1 else clauses[0]


def _trade_conditions(f: Dict[str, Any], any_activity: bool) -> list:
    """The keyword, sector and SIC code boxes. By default each matches a company's MAIN activity (first SIC code, or the
    first entry of its trade text) or its name; `any_activity` also takes companies that list the trade as a side activity."""
    from app.services import search_synonyms

    B = BusinessRecord
    conds = []
    if f.get("keyword"):  # the panel's single box: a word may be part of the name or of the main trade
        clauses = []
        for typed in f["keyword"]:
            words, sics = search_synonyms.expand(typed)  # accountancy = accounting = accountants = the accounting SIC codes
            for w in words:
                clauses.append(_by_name_or_number(w, B.name, words=True))
                clauses += [_trade_text(w, B.sic_text, any_activity), _trade_text(w, B.industry, any_activity)]
            clauses += [_trades_as(words)] if words else []
            clauses += [_sic_codes(sics, any_activity)] if sics else []
        conds.append(or_(*clauses))
    if f.get("sector"):
        clauses = []
        for typed in f["sector"]:
            words, sics = search_synonyms.expand(typed)  # the same trade words and SIC codes as the keyword box
            for w in words:
                clauses += [_whole_word(w, B.name), _trade_text(w, B.sic_text, any_activity), _trade_text(w, B.industry, any_activity)]
            clauses += [_trades_as(words)] if words else []
            clauses += [_sic_codes(sics, any_activity)] if sics else []
        conds.append(or_(*clauses))
    # The Industry picker fills both lists, and its chips mean "any of these": a SIC pick and a register-type pick are ORed, never ANDed
    # (a company has one or the other: Companies House gives SIC codes, the care and food registers give a type).
    picks = [_sic_codes(f["sic_codes"], any_activity)] if f.get("sic_codes") else []
    placed = any(f.get(k) for k in ("areas", "towns", "postcode_prefixes", "local_authorities"))  # the whole UK would test every register row's name
    trade = search_synonyms.words_for(f.get("sic_codes") or []) if placed else []
    if trade:  # D-22: a sole trader on a register has no SIC code, so its name, trading name or register type says the trade
        picks.append(and_(func.coalesce(B.sic_codes, "") == "", or_(*[_whole_word(w, c) for w in trade for c in (B.name, B.industry)], _trades_as(trade))))
    # A register's own type, exactly: the column holds one, or several joined by "|" (the care register).
    # Any capitalisation, and spaces around the "|" ("A | B"), since the picker merges spellings into one chip.
    # On the column itself, not coalesce(industry, ''): the trigram index on industry then finds the rows. Wrapped, the test read every
    # record whenever no place narrowed the search. An empty industry matches neither way, so the answer is the same.
    picks += [B.industry.op("~*")(r"(^|\|)\s*" + re.escape(v) + r"\s*(\||$)") for v in f.get("industry_types") or []]
    if picks:
        conds.append(or_(*picks))
    return conds


def held_contact(kind: str):
    """A phone (or email) the company has for you: the record's own, or the one on your saved copy of the company (contact_view).
    "Has phone", "Has email" and the assistant's "N with a phone" then count what the Find Leads rows show: the assistant said
    "0 with a phone" beside a row showing one (tester, 13 Dec). The saved copies are read as a list of record ids (an IN, not a
    correlated EXISTS: 0.8 s rather than 5 s for a bare "Has phone" on live), and they make the answer the organisation's own, so a
    search with these filters is never served from the shared page cache. A paid web lookup's value (raw_data.contacts_web) is left
    out: it is opened per organisation, and reading it costs a scan of every record's JSON (5 companies on live, 13 Dec)."""
    from app.models.models import LeadAccount

    B = BusinessRecord
    own = func.coalesce(B.phone if kind == "phone" else B.email, "") != ""
    saved_col = LeadAccount.phone if kind == "phone" else LeadAccount.email
    return or_(own, _record_id_in(LeadAccount.business_record_id.isnot(None), func.coalesce(saved_col, "") != ""))


def _record_id_in(*where):
    """The company is one of your saved copies' records matching `where`: the ids are gathered once into an array and looked up by the
    primary key. A plain IN (subquery) on lead_accounts, under its row-level security, was run row by row over the whole register and
    timed out (the Enriched filter, 13 Dec); without the security it was 0.5 s."""
    from sqlalchemy import any_
    from sqlalchemy.dialects.postgresql import ARRAY

    from app.models.models import LeadAccount

    ids = select(func.coalesce(func.array_agg(LeadAccount.business_record_id), cast(literal_column("'{}'"), ARRAY(String)))).where(*where).scalar_subquery()
    return BusinessRecord.id == any_(cast(ids, ARRAY(String)))  # the cast makes it one array value, not "= ANY (subquery)" row by row


def enriched_condition(only: bool = True):
    """A company your organisation has enriched: your saved copy was researched or went through Enrich contact (the same dates the row's
    "Enriched" mark shows, contact_view). Read as a list of record ids, like held_contact; the organisation's own, so never shared."""
    from app.models.models import LeadAccount

    done = or_(LeadAccount.researched_at.isnot(None),
               func.coalesce(func.json_extract_path_text(LeadAccount.verification, literal_column("'checked_at'")), "") != "")
    mine = _record_id_in(LeadAccount.business_record_id.isnot(None), done)
    return mine if only else ~mine


def _where_it_trades(test: Any) -> Any:
    """D-20: `test(postcode column)` on the trading postcode when we hold one, else on the registered office. Without the trading index that arm would
    read the whole table, so the registered office alone is used and nobody drops out of the search."""
    B = BusinessRecord
    if _TRADING_IX[1] is False:
        return test(B.postcode)
    return or_(and_(test(B.postcode), B.trading_postcode.is_(None)), test(B.trading_postcode))


def _in_postcodes(listed: Any, few: bool) -> Any:
    """Companies at any postcode of a query. `few` (one council) is read as an array, so both postcode indexes serve it; a list of half the country
    is joined instead, because an array that long is searched row by row."""
    B = BusinessRecord
    if _TRADING_IX[1] is False:
        return B.postcode.in_(listed)
    if few:
        return _where_it_trades(lambda col: col == any_(func.array(listed.scalar_subquery(), type_=ARRAY(String))))
    return func.coalesce(B.trading_postcode, B.postcode).in_(listed)


def _town_is(town: str) -> Any:
    """The company's town is `town`: the trading town when we hold a trading address, else the registered one."""
    B = BusinessRecord
    here = func.coalesce(B.region, "").ilike(_like(town, exact=True), escape="\\")
    if _TRADING_IX[1] is False:
        return here
    trading = func.coalesce(func.json_extract_path_text(B.raw_data, "trading_address", "town"), "")
    return case((B.trading_postcode.is_(None), here), else_=trading.ilike(_like(town, exact=True), escape="\\"))


def _area_match(area: str, postcodes: Any) -> Any:
    """D-19: companies in one area of a town ("Langley, Slough"): the postcode is in it, or the address names it as its locality. A name in an
    address counts only in the area's own postcode districts, so another Langley never matches."""
    from app.services import places

    B = BusinessRecord
    p = places.find(area)
    if p is None:
        return false()
    if postcodes:
        listed = cast(list(postcodes), ARRAY(String))
        by_postcode = _where_it_trades(lambda col: col == any_(listed))
    else:  # the ONS postcode file is not loaded: the area's postcode sectors, which is less exact
        by_postcode = _where_it_trades(lambda col: or_(false(), *[_postcode_match(s, col) for s in p.sectors]))
    if p.kind == "borough" and not postcodes:
        return and_(B.region.ilike(_like(p.name, exact=True), escape="\\"), _town_is(p.name))
    districts = sorted(({p.district} | {c.split(" ")[0] for c in (postcodes or p.sectors)}) - {""})
    name = _like(p.name, exact=True)
    in_address = or_(B.address.ilike(f"%, {name},%", escape="\\"), B.address.ilike(f"{name},%", escape="\\"), B.region.ilike(name, escape="\\"))
    registered = [] if _TRADING_IX[1] is False else [B.trading_postcode.is_(None)]
    return or_(by_postcode, and_(or_(false(), *[_postcode_match(d) for d in districts]), in_address, *registered))


def _filter_conditions(f: Dict[str, Any], any_activity: bool = False) -> list:
    B = BusinessRecord
    any_activity = any_activity or bool(f.get("include_secondary_activity"))
    conds = []
    if f["status"].lower() != "any":
        conds.append(func.lower(B.status) == f["status"].lower())
    conds += _trade_conditions(f, any_activity)
    if f.get("towns") or f.get("areas"):
        by_town = or_(false(), *[and_(B.region.ilike(_like(t, exact=True), escape="\\"), _town_is(t)) for t in f.get("towns") or []])
        if f.get("_town_districts"):  # register rows carry a council name or no town: matched by the town's postcode districts (D-1)
            by_town = or_(by_town, and_(~func.coalesce(B.registration_number, "").op("~")(_CH_NUMBER),
                                        or_(*[_postcode_match(d) for d in f["_town_districts"]])))
            if _TRADING_IX[1] is not False:
                by_town = or_(by_town, *[_postcode_match(d, B.trading_postcode) for d in f["_town_districts"]])
        conds.append(or_(by_town, *[_area_match(a, (f.get("_area_postcodes") or {}).get(a) or ()) for a in f.get("areas") or []]))
    if f.get("postcode_prefixes"):
        from app.services import search_guard as SG

        county = SG.COUNTY_CODES.get(SG.county_of_prefixes(f["postcode_prefixes"]), "")

        def in_prefixes(col: Any) -> Any:
            hit = or_(*[_postcode_match(p, col) for p in f["postcode_prefixes"]])
            if county:  # a whole county: its postcode areas, plus every postcode the ONS file puts in it (villages in a neighbouring area)
                from app.models.models import PostcodeLookup as PL

                hit = or_(hit, col == any_(func.array(select(PL.postcode).where(PL.county == county).scalar_subquery(), type_=ARRAY(String))))
            return hit

        conds.append(_where_it_trades(in_prefixes))
    if f.get("local_authorities"):
        from app.models.models import PostcodeLookup as PL

        conds.append(_in_postcodes(select(PL.postcode).where(func.lower(PL.local_authority).in_([x.lower() for x in f["local_authorities"]])), few=True))
    if f.get("area_kind") or f.get("imd_deciles"):
        from app.models.models import PostcodeLookup as PL

        area = [PL.area_kind == f["area_kind"]] if f.get("area_kind") else []
        if f.get("imd_deciles"):
            area.append(PL.imd_decile.in_(f["imd_deciles"]))
        conds.append(_in_postcodes(select(PL.postcode).where(*area), few=False))
    if f.get("company_category"):
        conds.append(B.company_category.ilike(_like(f["company_category"]), escape="\\"))
    if f.get("size_bands"):
        conds.append(B.size_band.in_(f["size_bands"]))
    if f.get("company_types"):
        conds.append(or_(*[_type_match(t) for t in f["company_types"]]))
    if f.get("exclude_charities"):
        conds.append(~_charity())
    if f.get("legal_form"):
        conds.append(_legal_form(f["legal_form"]))
    if f.get("record_sources"):
        conds.append(_record_source(f["record_sources"]))
    if f.get("tps_checked") or f.get("tps_status"):
        conds.append(_tps_screened(f.get("tps_status") or ""))
    if f.get("has_google_data") or f.get("data_from"):
        conds.append(_data_from(["google"] if f.get("has_google_data") else [], f.get("data_from") or []))
    if f.get("exclude_items"):
        conds += _exclusion_items(f["exclude_items"])
    today = datetime.utcnow().date()

    def years_ago(years: float):
        whole = int(years)
        try:
            base = today.replace(year=today.year - whole)
        except ValueError:  # 29 Feb in a non-leap year
            base = today.replace(year=today.year - whole, day=28)
        return base - timedelta(days=round((years - whole) * 365.25))  # 2.5 years is two years and half a year, not two

    if f.get("min_age_years") is not None:  # at least this old
        conds.append(B.incorporated_on <= years_ago(f["min_age_years"]))
    if f.get("max_age_years") is not None:  # no older than this
        conds.append(B.incorporated_on >= years_ago(f["max_age_years"]))
    if f.get("employees_min") is not None or f.get("employees_max") is not None:  # a company with no filed figure is left out, unless the person chose to include those
        spans = [c for c in (B.employees >= f["employees_min"] if f.get("employees_min") is not None else None,
                             B.employees <= f["employees_max"] if f.get("employees_max") is not None else None) if c is not None]
        conds.append(or_(and_(*spans), B.employees.is_(None)) if f.get("include_no_employees") else and_(*spans))
    if f.get("name_contains"):
        whole = bool(f.get("name_whole_word"))
        conds.append(or_(_by_name_or_number(f["name_contains"], B.name, words=whole), _trades_as([f["name_contains"]], words=whole)))
    for key, kind in (("has_email", "email"), ("has_phone", "phone")):
        if f.get(key):
            conds.append(held_contact(kind))
    if f.get("has_email_or_phone"):  # at least one way to reach them: an email, a phone number, or both
        conds.append(or_(held_contact("email"), held_contact("phone")))
    if f.get("has_website"):  # the same rule the rank and the card use: the stored website, else the company's domain
        site = func.coalesce(func.nullif(B.website, ""), B.domain, "")
        conds.append(site != "")
        # a rating site, register or social page saved as the "website" is not the company's own
        conds.append(~or_(*[site.ilike(f"%{h}%") for h in DIRECTORY_SITES]))
    # "Is none of": the same columns and the same main-activity rule as the include filters, negated.
    if f.get("not_keyword"):
        conds += _leave_out_words(f["not_keyword"])
    if f.get("not_towns"):
        conds.append(~or_(*[_town_is(t) for t in f["not_towns"]]))
    if f.get("not_company_category"):
        conds.append(~or_(*[func.coalesce(B.company_category, "").ilike(_like(t), escape="\\") for t in f["not_company_category"]]))
    if f.get("complete_commercial"):  # the first half of the opening list (see complete_ids)
        conds.append(func.coalesce(_complete_commercial(), False))
    if f.get("not_complete_commercial"):  # the second half of the opening list when a brand policy stops the cached first half being used
        conds.append(~func.coalesce(_complete_commercial(), False))
    if not wants_holding(f):
        conds.append(~func.coalesce(_sic_codes(list(DEFAULT_LEFT_OUT_SIC), False), False))
        conds.append(func.coalesce(B.size_band, "") != "dormant")
        conds.append(func.lower(func.coalesce(B.status, "")) != "dormant")
    if not _wants_non_business(f):  # a school, nursery, church or community place without a company number is not a business lead
        conds.append(~and_(func.coalesce(B.registration_number, "") == "",
                           or_(func.coalesce(B.industry, "").op("~*")(_NB_INDUSTRY), B.name.op("~*")(_NB_NAME))))
    if f.get("near"):
        conds.append(_where_it_trades(lambda col: or_(*[_postcode_match(d, col) for d in f["near"]["districts"]])))
    if f.get("signals"):
        conds.append(or_(*[_signal_condition(k, today, f) for k in f["signals"]]))
    if f.get("site"):  # SITE_READ first: it matches ix_business_records_site_signals, which holds only the companies whose site we read
        conds.append(SITE_READ)
        conds.append(or_(*[_site_condition(k) for k in f["site"]]))
    if f.get("enriched") in ("only", "not"):
        conds.append(enriched_condition(f["enriched"] == "only"))
    if f.get("saved"):
        from app.models.models import LeadAccount

        mine = select(LeadAccount.id).where(LeadAccount.business_record_id == B.id).exists()
        conds.append(mine if f["saved"] == "only" else ~mine)
    if f.get("notes") == "only":  # a note on the company's store record, or on a saved company linked to it
        from app.models.models import LeadAccount, LeadNote

        direct = select(LeadNote.id).where(LeadNote.business_record_id == B.id).exists()
        via_saved = select(LeadNote.id).join(LeadAccount, LeadAccount.id == LeadNote.lead_account_id).where(LeadAccount.business_record_id == B.id).exists()
        conds.append(or_(direct, via_saved))
    return conds


def _signal_condition(key: str, today: Any, f: Optional[Dict[str, Any]] = None) -> Any:
    """One "reason to get in touch now", on the same windows fit_score.signals uses unless the search chose its own
    (new_company_days, new_director_days). Closed companies never match."""
    from app.services import fit_score as FS

    f = f or {}

    B = BusinessRecord
    if key == "accounts_due":
        return B.accounts_due_on.between(today, today + timedelta(days=FS.DUE_SOON_DAYS))
    if key == "filed_late":
        # the same rule as fit_score.accounts_overdue_on: accounts only, a month past the date, never a dormant, large or group filer or a PLC
        return and_(func.lower(func.coalesce(B.status, "")) == "active", B.accounts_due_on < today - timedelta(days=FS.OVERDUE_GRACE_DAYS),
                    or_(B.size_band.is_(None), B.size_band.notin_(FS.NO_RISK_BANDS)),
                    ~func.lower(func.coalesce(B.company_category, "")).like("public limited%"))
    if key == "new_company":
        return B.incorporated_on > today - timedelta(days=f.get("new_company_days") or FS.NEW_COMPANY_DAYS)
    # new_director: officers is a JSON list filled per company, so only companies whose directors were already read can match.
    # br_newest_director (core/migrations.py) is the newest appointment of a current officer, and it is indexed: written exactly as the
    # index is (with "officers IS NOT NULL"), so this is an index lookup, not a read of every company. Dates are ISO strings, so a string
    # comparison is exact and needs no cast.
    since = (today - timedelta(days=f.get("new_director_days") or FS.NEW_DIRECTOR_DAYS)).isoformat()
    return and_(B.officers.isnot(None), func.br_newest_director(B.officers) >= since)


# Written exactly as the partial index's condition (constants, not bound values), so the planner can prove the index applies.
SITE_READ = func.json_extract_path_text(BusinessRecord.raw_data, literal_column("'site_signals'")).isnot(None)


def _site_condition(key: str) -> Any:
    """What the company's own website said when we last read it (see site_signals)."""
    col = func.json_extract_path_text(BusinessRecord.raw_data, "site_signals", "software" if key == "software" else key)
    if key == "software":
        return and_(col.isnot(None), col != "[]", col != "")
    return col == "true"


def _type_match(key: str) -> Any:
    """The same company-type rule as fit_score.type_of, on the category column."""
    from app.services.fit_score import COMPANY_TYPES

    _, want, never = COMPANY_TYPES[key]
    cat = func.coalesce(BusinessRecord.company_category, "")
    return and_(or_(*[cat.ilike(f"%{w}%") for w in want]), *[~cat.ilike(f"%{n}%") for n in never])


def _charity() -> Any:
    """The same rule as fit_score.is_charity: the register type says charity, a charity-register number, or the charity register is a source."""
    B = BusinessRecord
    # coalesce on every column: a row with no sources must come out "not a charity", never NULL (which a leave-out would drop)
    return or_(func.coalesce(B.company_category, "").ilike("%charit%"), func.coalesce(B.registration_number, "").like("CC-%"),
               func.coalesce(cast(B.sources, String), "").like('%"ds_charity_commission"%'))


# Sole traders are not on the Companies House register, so they cannot be found by company type. What we hold for them are records with no company
# number: the Food Hygiene register (every food business of every legal form), the care register, the ICO register of fee payers (sole traders and
# partnerships that handle personal data), NHS practices, and imported or looked-up businesses. "Sole" therefore
# means "no company number": a sole trader, a partnership, or a business we could not match to a company. Charity-register numbers (CC-...) are not sole traders.
RECORD_SOURCES = {"ch": "ds_companies_house", "charity": "ds_charity_commission", "oscr": "ds_oscr", "food": "ds_food_hygiene", "care": "ds_cqc", "ico": "ds_ico",
                  "nhs": "ds_nhs_ods", "gpg": "ds_gender_pay_gap", "bcorp": "ds_bcorp", "other": ""}
_NAMED_SOURCES = tuple(k for k in RECORD_SOURCES if k != "other")
_CH_NUMBER = "^[A-Z0-9]{8}$"


SOLE_NEEDS_PLACE = ("Sole traders are listed by where they trade. Add a town or a postcode (for example Brighton, or BN1) and search again.")


def _legal_form(form: str) -> Any:
    reg = func.coalesce(BusinessRecord.registration_number, "")
    if form == "company":
        return reg.op("~")(_CH_NUMBER)
    return and_(~reg.op("~")(_CH_NUMBER), ~reg.like("CC-%"))


async def bcorp_listed(db: AsyncSession) -> bool:
    """Whether B Lab's list has been loaded: a ds_bcorp run that saved rows. Reads the small runs table, never business_records."""
    from app.models.models import DataSourceRun

    got = await db.execute(select(DataSourceRun.id).where(DataSourceRun.source_id == RECORD_SOURCES["bcorp"], DataSourceRun.records_found > 0).limit(1))
    return got.first() is not None


def _record_source(picked: List[str]) -> Any:
    """Records that came from any of the picked registers; "other" is a record from none of the named ones (imported, or looked up on the web)."""
    src = func.coalesce(cast(BusinessRecord.sources, String), "")
    parts = [src.like(f'%"{RECORD_SOURCES[k]}"%') for k in picked if k in _NAMED_SOURCES]
    if "other" in picked:
        parts.append(and_(*[~src.like(f'%"{RECORD_SOURCES[k]}"%') for k in _NAMED_SOURCES]))
    return or_(*parts)


TPS_STATUSES = ("clear", "listed")
# Where a phone, email or website on a company came from, as the contact list (company_contact_points) records it. "website" (read from the company's
# own site) is not here: the list files a value its own site confirmed under "web", so the two cannot be told apart. "data" is the bulk datasets
# (a licensed file, a web scrape): before plan 10, Phase 1 the list filed those as "register".
DATA_FROM = {"register": ("register",), "web": ("web", "research"), "data": ("licensed", "scrape"), "google": ("google_places",),
             "enrichment": ("apollo",)}


def _tps_screened(status: str = "") -> Any:
    """The company has a phone that holds a TPS/CTPS result (any result but "unknown"); with a status, a phone with that result: listed is
    on TPS or CTPS. Read through the contact list, whose `norm` is indexed (a UK number as digits without 0 or 44; the screening row's number
    is "+44" plus those), so the lookup starts from the screened numbers, a small table, not from every company."""
    from app.models.models import CompanyContactPoint as P, PhoneScreening as S

    hit = or_(S.tps_status.in_(("clear", "listed")), S.ctps.is_(True))
    if status == "listed":
        hit = or_(S.tps_status == "listed", S.ctps.is_(True))
    elif status == "clear":
        hit = and_(S.tps_status == "clear", func.coalesce(S.ctps, False).is_(False))
    return select(P.id).where(P.business_record_id == BusinessRecord.id, P.kind == "phone", S.number.like("+44%"),
                              P.norm == func.substr(S.number, 4), hit).exists()


def _data_from(also: List[str], picked: List[str]) -> Any:
    """At least one phone, email or website on the company was given by one of these sources (ORed), and by Google too when `also` says so.
    Google values are never in a shared column (see data_policy), so this reads the contact list, which keeps the source of each value."""
    from app.models.models import CompanyContactPoint as P

    def one(label: str) -> Any:
        names = DATA_FROM[label]
        src = P.source.in_(names)
        return select(P.id).where(P.business_record_id == BusinessRecord.id, P.kind.in_(("phone", "email", "website")), src).exists()

    parts = [one(k) for k in dict.fromkeys(picked)]
    conds = [or_(*parts)] if parts else []
    conds += [one(k) for k in also]
    return and_(*conds)


_SIC_ITEM = re.compile(r"\d{2,5}")
_COMPANY_NO_ITEM = re.compile(r"[A-Za-z]{0,2}\d{6,8}")
_DISTRICT_ITEM = re.compile(r"[A-Z]{1,2}\d[A-Z\d]?(?: \d[A-Z]{0,2})?")


def classify_exclusions(items: List[str]) -> Dict[str, List[str]]:
    """Sorts what a person typed into the exclusion box: SIC codes (2 to 5 digits; a shorter one leaves out every code that starts with it),
    company numbers (a suppression list), postcode districts (BN45, SW1A, BN1 4), and anything else is a word looked for in the name and trade."""
    out: Dict[str, List[str]] = {"sic": [], "numbers": [], "postcodes": [], "words": []}
    for raw in items:
        t = re.sub(r"\s+", " ", str(raw).strip())
        if _SIC_ITEM.fullmatch(t):
            out["sic"].append(t)
        elif _COMPANY_NO_ITEM.fullmatch(t.replace(" ", "")):
            out["numbers"] += _number_forms(t)
        elif _DISTRICT_ITEM.fullmatch(t.upper()):
            out["postcodes"].append(t.upper())
        elif len(re.sub(r"[^0-9A-Za-z]", "", t)) >= 2:
            out["words"].append(t)
    return out


def _exclusion_items(items: List[str], keep_rx: Optional[str] = None) -> list:
    """The conditions that leave out what the person typed in the exclusion box (see classify_exclusions). `keep_rx` is a regex of name phrases
    that stay in even when a word matches (the organisation's own keep rules, see org_rules); a search typed by hand has none."""
    B = BusinessRecord
    kinds = classify_exclusions(items)
    conds = []
    if kinds["sic"]:  # any of a company's SIC codes, not only the first
        conds.append(~func.coalesce(B.sic_codes, "").op("~")(r"\|(" + "|".join(re.escape(c) for c in kinds["sic"]) + r")[0-9]*\|"))
    if kinds["numbers"]:
        conds.append(func.coalesce(B.registration_number, "").notin_(kinds["numbers"]))
    for p in kinds["postcodes"]:
        conds.append(~func.coalesce(_postcode_match(p), False))  # no postcode is "not in this district": NULL would drop the row
    conds += _leave_out_words(kinds["words"], keep_rx)
    return conds


def _leave_out_words(items: List[str], keep_rx: Optional[str] = None) -> list:
    """Leaves out companies that have any of these words, or a category they stand for ("Places of Worship" is church, chapel, mosque and the
    religious SIC code), in the name or in ANY listed activity (what the company is). Not in its description: that says who it serves ("IT for
    schools"), not what it is. Whole words, a plural accepted (see exclusion_categories)."""
    from app.services import exclusion_categories as XC

    B = BusinessRecord
    words: List[str] = []
    sics: List[str] = []
    for item in items:
        w, s = XC.expand(item)
        words += w
        sics += s
    rxs = [r for r in dict.fromkeys(XC.word_regex(w) for w in words) if r]
    conds = [~_charity()] if XC.wants_charities_out(items) else []
    if rxs:
        rx = "(" + "|".join(rxs) + ")"
        in_name = and_(B.name.op("~*")(rx), ~B.name.op("~*")(keep_rx)) if keep_rx else B.name.op("~*")(rx)
        conds.append(~or_(in_name, func.coalesce(B.sic_text, "").op("~*")(rx), func.coalesce(B.industry, "").op("~*")(rx)))
    if sics:
        conds.append(~func.coalesce(B.sic_codes, "").op("~")(r"\|(" + "|".join(dict.fromkeys(sics)) + r")\|"))
    return conds


SORTS = ("best", "newest", "name", "fit", "employees", "age", "distance")


def fit_order(icp: Dict[str, Any], weights: Dict[str, int], today=None) -> Any:
    """The fit score as one SQL number, so "Best fit" can order a whole search before a page is read. It mirrors
    fit_score.fit on the stored columns; the reasons and the exact score shown come from fit_score.fit on each row of the
    page. Two parts only the full row can answer are counted from what the column holds: any director on file, and an
    email a register itself published (the charity register) (an email checked for this organisation is in the shown score, not in the order)."""
    from app.services import fit_score as FS

    B = BusinessRecord
    today = today or datetime.utcnow().date()
    w = weights or FS.DEFAULT_WEIGHTS
    pts: List[Any] = []
    want_sic, want_types = icp.get("sic_codes") or [], icp.get("company_types") or []
    if want_sic or want_types:
        share = w["type_sic"] / (2 if want_sic and want_types else 1)
        if want_sic:
            pts.append(case((or_(*[B.sic_codes.like(f"%|{c}%") for c in want_sic]), share), else_=0))
        if want_types:
            pts.append(case((or_(*[_type_match(t) for t in want_types]), share), else_=0))
    if icp.get("size_bands"):
        pts.append(case((B.size_band.in_(icp["size_bands"]), w["size"]), else_=0))
    prefixes = FS.area_prefixes(icp)
    if prefixes:
        pts.append(case((or_(*[_postcode_match(p) for p in prefixes]), w["area"]), else_=0))
    has_director = and_(B.officers.isnot(None), cast(B.officers, String).ilike('%director%'))
    pts.append(case((has_director, w["director"]), else_=0))
    pts.append(case((and_(B.confidence_tier == "verified_registry", func.coalesce(B.email, "") != "", cast(B.sources, String).like('%"ds_charity_commission"%')), w["email"]), else_=0))
    soon = today + timedelta(days=FS.DUE_SOON_DAYS)
    # The same "why now" tags fit_score.signals finds, so two companies that differ only by a new director or late accounts are not tied.
    new_director = literal_column(
        "EXISTS (SELECT 1 FROM json_array_elements(CASE WHEN json_typeof(business_records.officers) = 'array' "
        "THEN business_records.officers ELSE '[]'::json END) o WHERE o->>'resigned_on' IS NULL AND coalesce(o->>'name', '') <> '' "
        "AND lower(coalesce(o->>'role', '')) LIKE '%director%' AND lower(coalesce(o->>'role', '')) NOT LIKE 'corporate%' "
        f"AND o->>'appointed_on' >= '{(today - timedelta(days=FS.NEW_DIRECTOR_DAYS)).isoformat()}' AND o->>'appointed_on' <= '{today.isoformat()}')")
    overdue = and_(B.accounts_due_on < today - timedelta(days=FS.OVERDUE_GRACE_DAYS),
                   func.lower(func.coalesce(B.size_band, "")).notin_(FS.NO_RISK_BANDS),
                   ~func.lower(func.coalesce(B.company_category, "")).like("%public limited%"))
    n_signals = (case((B.accounts_due_on.between(today, soon), 1), else_=0) + case((B.confstmt_due_on.between(today, soon), 1), else_=0)
                 + case((new_director, 1), else_=0) + case((overdue, 1), else_=0)
                 + case((B.incorporated_on > today - timedelta(days=FS.NEW_COMPANY_DAYS), 1), else_=0))
    pts.append(case((n_signals >= 2, w["signals"]), (n_signals == 1, w["signals"] * 0.7), else_=0))
    total = pts[0]
    for p in pts[1:]:
        total = total + p
    return total


def _primary_trade_first(f: Dict[str, Any]) -> list:
    """A company whose first (main) SIC code is the trade searched for comes before one that only lists it as a side activity."""
    from app.services import search_synonyms

    codes: List[str] = [re.sub(r"\D", "", c) for c in (f.get("sic_codes") or [])]
    for t in list(f.get("keyword") or []) + list(f.get("sector") or []):
        codes += search_synonyms.expand(t)[1]
    codes = [c for c in dict.fromkeys(codes) if c]
    if not codes:
        return []
    return [case((or_(*[BusinessRecord.sic_codes.like(f"|{c}%") for c in codes]), 0), else_=1)]


def _order(sort: str, f: Optional[Dict[str, Any]] = None, broadened: bool = False, fit: Optional[Tuple[Dict[str, Any], Dict[str, int]]] = None) -> list:
    """Best match: filled-in, well-known companies first (see rank_score_of); the others re-order the same results.
    A broadened search lists the companies whose main activity is the trade before the side-activity ones.
    Best fit (needs the organisation's ICP in `fit`): highest fit first, the best match order breaking ties."""
    B = BusinessRecord
    if sort == "fit" and fit:
        return [fit_order(*fit).desc(), B.rank_score.desc().nullslast(), B.incorporated_on.desc().nullslast(), B.id]
    if sort == "name":
        return [func.lower(B.name), B.id]
    if sort == "employees":
        return [B.employees.desc().nullslast(), B.rank_score.desc().nullslast(), B.id]
    if sort == "age":
        return [B.incorporated_on.asc().nullslast(), B.id]
    if sort == "distance" and (f or {}).get("_centre"):
        from app.models.models import PostcodeGeo

        lat0, lng0 = f["_centre"]
        gap = (select((PostcodeGeo.lat - lat0) * (PostcodeGeo.lat - lat0) + (PostcodeGeo.lng - lng0) * (PostcodeGeo.lng - lng0) * math.cos(math.radians(lat0)) ** 2)
               .where(PostcodeGeo.postcode == func.upper(func.coalesce(B.trading_postcode, B.postcode))).scalar_subquery())
        return [gap.asc().nullslast(), B.id]
    first = _primary_trade_first(f or {})
    if broadened:
        first = [case((and_(*_trade_conditions(f or {}, False)), 0), else_=1)] + first
    if sort == "newest":
        if first:  # a trade search is sorted, not walked: the undated companies go last
            return first + [B.incorporated_on.desc().nullslast(), B.id]
        # Plain DESC is the order the date index can walk (NULLS LAST is not). Empty dates would come first, and there are ~700,000 of
        # them, so search_filtered reads the dated companies and the undated ones apart (see _newest_rows).
        return [B.incorporated_on.desc(), B.id]  # also while the rank index is missing
    if first:
        # Fullest profiles first even inside a trade search: the tier (Full / Partial / Basic) leads, so each tier is one block
        # under one divider, and the main-activity companies come first within it.
        tier = func.floor(func.coalesce(B.rank_score, 0) / TIER_STEP).desc()
        if broadened or (f or {}).get("include_secondary_activity"):
            # Side activities are in the list (asked for, or taken in because the trade was thin): every company whose main activity is
            # the trade comes before any that only lists it on the side, however full its profile, so "accountants" never opens with a
            # car dealer. Each part keeps its tier blocks (the list shows a divider again where a tier repeats).
            return first + [tier, B.rank_score.desc().nullslast(), B.incorporated_on.desc().nullslast(), B.id]
        return [tier] + first + [B.rank_score.desc().nullslast(), B.incorporated_on.desc().nullslast(), B.id]
    return first + [B.rank_score.desc().nullslast(), B.incorporated_on.desc().nullslast(), B.id]


async def _count_upto(db: AsyncSession, where, n: int = BROADEN_BELOW) -> int:
    """How many match, stopping at n: enough to know whether a trade search is thin."""
    capped = select(BusinessRecord.id).where(where).limit(n).subquery()
    return int((await db.execute(select(func.count()).select_from(capped))).scalar() or 0)


CONTACTED_DAYS = 90


async def near_centre(db: AsyncSession, f: Dict[str, Any]) -> Optional[Tuple[float, float]]:
    """The centre point of the postcode a "near" search is drawn around, or None when the search has no such place."""
    from app.services import geocoding

    pc = geocoding.norm_postcode(((f or {}).get("near") or {}).get("postcode"))
    if not pc:
        return None
    return (await geocoding.geocode(db, [pc])).get(pc)


async def geocode_matches(db: AsyncSession, where, cap: int = 3000) -> None:
    """Makes sure the postcodes of the matched companies have a point, so a nearest-first order has something to order by."""
    from app.services import geocoding

    at = func.coalesce(BusinessRecord.trading_postcode, BusinessRecord.postcode)
    rows = (await db.execute(select(at).where(where, at.isnot(None)).distinct().limit(cap))).scalars().all()
    await geocoding.geocode(db, rows)
    await db.commit()



async def contacted_conditions(db: AsyncSession, f: Dict[str, Any]) -> list:
    """N-3: companies this organisation contacted in the last N days (90 unless adjusted), or has in a campaign, are left out of a search unless the person asks
    for them (include_contacted). Companies that asked not to be contacted are always left out. Reads the organisation's own contact status and enrolments."""
    from datetime import datetime, timedelta

    from app.core import tenancy
    from app.models.models import ContactStatus, EmailEnrollment, LeadAccount

    org = tenancy.current_org()
    B = BusinessRecord
    cutoff = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=int(f.get("contacted_days") or CONTACTED_DAYS))
    asked_not = select(ContactStatus.business_id).where(ContactStatus.org_id == org, ContactStatus.dnc.is_(True))
    conds = [B.id.notin_(asked_not)]
    if not f.get("include_contacted"):
        recent = select(ContactStatus.business_id).where(ContactStatus.org_id == org, ContactStatus.contacted.is_(True), ContactStatus.last_activity_at >= cutoff)
        in_campaign = (select(LeadAccount.business_record_id).join(EmailEnrollment, EmailEnrollment.lead_id == LeadAccount.id)
                       .where(EmailEnrollment.org_id == org, LeadAccount.business_record_id.isnot(None),
                              or_(EmailEnrollment.status.in_(("active", "paused")), EmailEnrollment.created_at >= cutoff)))
        conds += [B.id.notin_(recent), B.id.notin_(in_campaign)]
    return conds


async def matching(db: AsyncSession, f: Dict[str, Any], extra: Optional[list] = None, *, count=None, broaden: bool = True,
                   apply_policy: bool = True):
    """(where, count, broadened): the one place that decides which companies a set of filters means, so every list, count
    and summary agrees. A trade matches by main activity; when fewer than BROADEN_BELOW do, side activities are taken in too.
    `count(db, where)` is the count the caller needs anyway (the capped total), so the usual case costs no extra query.
    The current organisation's brand policy (services/tenant_policy.py) is ANDed in here, whatever the filters say; an organisation
    without a brand adds nothing. See search_filtered for apply_policy."""
    count = count or _count_upto
    extra = list(extra or [])
    if apply_policy:
        extra += (await TP.effective(db)).conditions()
        extra += await contacted_conditions(db, f)
    f = await with_town_districts(db, f)
    strict = and_(*_filter_conditions(f), *extra)
    n = await count(db, strict)
    if not broaden or n >= BROADEN_BELOW or not can_broaden(f):
        return strict, n, False
    wide = and_(*_filter_conditions(f, any_activity=True), *extra)
    m = await count(db, wide)
    return (wide, m, True) if m > n else (strict, n, False)


# The source and TPS filters are as selective as a trade or a town, and the opening list (complete_ids) is made without any filter, so they must count here.
NARROWING = ("keyword", "sector", "sic_codes", "towns", "areas", "postcode_prefixes", "name_contains", "near", "signals",
             "tps_checked", "tps_status", "has_google_data", "data_from")
# Main SIC divisions that are not trading: education, health, social work, membership and religious bodies, public bodies, dormant and non-trading.
NON_COMMERCIAL_SIC = r"^(84|85|86|87|88|91|94|97|98|99|74990)"
NON_COMMERCIAL_CATEGORY = r"(charit|community interest|industrial|unincorporated|royal charter)"


def has_narrowing(f: Dict[str, Any]) -> bool:
    """Whether the filters name a trade, place or company. Without one the search is the opening list of the whole register."""
    if f.get("record_sources") == ["bcorp"]:
        return True  # B Lab's list alone is a short list, not the whole register
    return any(f.get(k) for k in NARROWING) or f.get("saved") == "only" or f.get("notes") == "only" or f.get("enriched") == "only"  # a chosen list: already small


def with_default_browse(filters: Dict[str, Any]) -> Tuple[Dict[str, Any], bool]:
    """(filters, applied). The opening list with nothing asked for is the whole register, and it starts with the trading
    companies that have the fullest records (see opening_page); any filter the person sets wins."""
    if has_narrowing(normalize_filters(filters)):
        return filters, False
    return {**(filters or {}), "complete_first": True}, True


def icp_allows(icp: Optional[Dict[str, Any]]) -> frozenset:
    """Kinds of organisation the opening list normally leaves out that this customer's ideal-customer profile asks for:
    "large" (medium or large companies), "plc", "guarantee" (companies limited by guarantee, which is what charities and many public bodies are)."""
    i = icp or {}
    out = set()
    if "medium_large" in (i.get("size_bands") or []):
        out.add("large")
    types = i.get("company_types") or []
    if "plc" in types:
        out.add("plc")
    if "guarantee" in types or "cic" in types:
        out.add("guarantee")
    return frozenset(out)


def _complete_commercial(allow: frozenset = frozenset()) -> Any:
    """A small or medium trading company with a full record: top tier, a trade code that is not education, health, social work, membership,
    religious, public, dormant or non-trading, a company type that is not a charity, and its own website. Large companies, PLCs and
    companies limited by guarantee (charities, sanctuaries, housing and research bodies) are left out unless `allow` names them
    (the customer's company profile asks for them, see icp_allows)."""
    B = BusinessRecord
    main_sic = func.split_part(func.btrim(func.coalesce(B.sic_codes, ""), "|"), "|", 1)
    site = func.coalesce(func.nullif(B.website, ""), B.domain, "")
    cat = func.coalesce(B.company_category, "")
    conds = [B.rank_score >= 2 * TIER_STEP, main_sic != "", ~main_sic.op("~")(NON_COMMERCIAL_SIC),
             ~cat.op("~*")(NON_COMMERCIAL_CATEGORY), site != "", ~or_(*[site.ilike(f"%{h}%") for h in DIRECTORY_SITES])]
    if "large" not in allow:
        conds.append(func.coalesce(B.size_band, "") != "medium_large")
    if "plc" not in allow:
        conds.append(~cat.ilike("%public limited%"))
    if "guarantee" not in allow:
        conds.append(and_(~cat.ilike("%guarantee%"), ~_charity()))
    return and_(*conds)


COMPLETE_CAP = 5000  # how many complete companies lead the opening list; their ids are kept so the page never has to search for them again
_COMPLETE: List[Any] = [0.0, []]  # [when read, ids best first]
_COMPLETE_TTL = 1200.0


async def complete_ids(db: AsyncSession) -> List[str]:
    """The ids of the best complete trading companies (see _complete_commercial), best first, read once in a while with its own short
    time limit. [] when it can't be read in time: the opening list then runs as the plain whole register instead of failing."""
    import time

    if time.monotonic() - _COMPLETE[0] < _COMPLETE_TTL:
        return list(_COMPLETE[1])
    async with _flight("complete"):
        if time.monotonic() - _COMPLETE[0] < _COMPLETE_TTL:
            return list(_COMPLETE[1])
        return await _read_complete(db)


async def _read_complete(db: AsyncSession) -> List[str]:
    import time

    ids: List[str] = []
    ttl_back = 0.0
    try:
        async with db.begin_nested():
            if db.get_bind().dialect.name == "postgresql":
                await db.execute(text("SET LOCAL statement_timeout = '20s'"))
                await _custom_plans(db)
            where = and_(*_filter_conditions(normalize_filters({"complete_commercial": True})))
            ids = [r[0] for r in (await db.execute(select(BusinessRecord.id).where(where)
                                                    .order_by(BusinessRecord.rank_score.desc().nullslast()).limit(COMPLETE_CAP))).all()]
    except Exception as err:
        logger.warning(f"[business_records] complete companies could not be read: {err}")
        ttl_back = _COMPLETE_TTL - 60  # try again in a minute, not in twenty
    _COMPLETE[0], _COMPLETE[1] = time.monotonic() - ttl_back, ids
    return list(ids)


_COMPLETE_FIT: Dict[str, List[Any]] = {}  # per ideal-customer profile: [when read, ids best fit first]


async def complete_ids_fit(db: AsyncSession, fit: Tuple[Dict[str, Any], Dict[str, int]]) -> List[str]:
    """The opening list's complete companies in this customer's best-fit order (their company profile's ideal customer), with the kinds
    of organisation the profile asks for let back in (icp_allows). [] when it can't be read in time: the usual order then stands."""
    import json
    import time

    icp, weights = fit
    from app.core.tenancy import current_org

    key = json.dumps([icp, weights, current_org()], sort_keys=True, default=str)  # per organisation: its checked emails are part of the exact score
    hit = _COMPLETE_FIT.get(key)
    if hit and time.monotonic() - hit[0] < _COMPLETE_TTL:
        return list(hit[1])
    async with _flight("fit|" + key):
        hit = _COMPLETE_FIT.get(key)
        if hit and time.monotonic() - hit[0] < _COMPLETE_TTL:
            return list(hit[1])
        return await _read_complete_fit(db, key, icp, weights)


async def _read_complete_fit(db: AsyncSession, key: str, icp: Dict[str, Any], weights: Dict[str, int]) -> List[str]:
    import time

    ids: List[str] = []
    ttl_back = 0.0
    try:
        async with db.begin_nested():
            if db.get_bind().dialect.name == "postgresql":
                await db.execute(text("SET LOCAL statement_timeout = '20s'"))
                await _custom_plans(db)
            where = and_(func.coalesce(_complete_commercial(icp_allows(icp)), False))
            ids = [r[0] for r in (await db.execute(select(BusinessRecord.id).where(where).order_by(
                fit_order(icp, weights).desc(), BusinessRecord.rank_score.desc().nullslast(), BusinessRecord.id).limit(COMPLETE_CAP))).all()]
    except Exception as err:
        logger.warning(f"[business_records] best-fit opening list could not be read: {err}")
        ttl_back = _COMPLETE_TTL - 60
    if ids:
        try:
            ids = await _exact_fit_order(db, ids, icp, weights)
        except Exception as err:  # the SQL order stands
            logger.warning(f"[business_records] exact fit order not applied: {err}")
    if len(_COMPLETE_FIT) > 50:
        _COMPLETE_FIT.clear()
    _COMPLETE_FIT[key] = [time.monotonic() - ttl_back, ids]
    return list(ids)


EXACT_FIT_TOP = 2000  # the leading companies of the opening list are put in the order of the score printed on them


async def _exact_fit_order(db: AsyncSession, ids: List[str], icp: Dict[str, Any], weights: Dict[str, int]) -> List[str]:
    """`ids` (SQL fit order) with the first EXACT_FIT_TOP re-ordered by the exact fit score each row shows. The SQL copy of the score cannot see a
    checked email or a website signal, so companies tied or swapped there opened out of order. The same score keeps the SQL order among equals."""
    from app.services import fit_score as FS
    from app.services import icp as ICP

    head, tail = ids[:EXACT_FIT_TOP], ids[EXACT_FIT_TOP:]
    today = datetime.utcnow().date()
    scored: Dict[str, float] = {}
    for i in range(0, len(head), 500):
        chunk = head[i:i + 500]
        rows = (await db.execute(select(BusinessRecord).where(BusinessRecord.id.in_(chunk)))).scalars().all()
        checked = await ICP._verified_emails(db, chunk)
        for b in rows:
            got = FS.fit(b, icp, FS.signals(b, today), FS.contacts_of(b, verified_email=b.id in checked), weights)
            scored[b.id] = float((got or {}).get("score") or 0)
    place = {b: n for n, b in enumerate(head)}
    return sorted(head, key=lambda b: (-scored.get(b, 0.0), place[b])) + tail


async def _zero_count(db: AsyncSession, where) -> int:
    return BROADEN_BELOW  # matching() needs a count; here it only has to say "do not broaden"


async def _policy_pass(db: AsyncSession, ids: List[str]) -> List[str]:
    """`ids` (best first) with every company the organisation's exclusion rules, areas and suppression leave out taken away, order kept."""
    if not ids:
        return []
    where, _n, _b = await matching(db, normalize_filters({}), [BusinessRecord.id.in_(ids)], count=_zero_count, broaden=False)
    allowed = {r[0] for r in (await db.execute(select(BusinessRecord.id).where(where))).all()}
    return [i for i in ids if i in allowed]


async def opening_page(db: AsyncSession, filters: Dict[str, Any], *, limit: int = 25, offset: int = 0, sort: str = "best",
                       exclude_ids: Optional[List[str]] = None, fit: Optional[Tuple[Dict[str, Any], Dict[str, int]]] = None) -> Dict[str, Any]:
    """The whole register as one list: first the trading companies with full records, then every other company, best first.
    A page that runs past the end of the first group carries on into the second, so no company is shown twice or left out."""
    from app.services import search_check

    base = {k: v for k, v in (filters or {}).items() if k != "complete_first"}
    offset = max(0, int(offset or 0))
    skip = set(exclude_ids or [])
    policy = await TP.effective(db)  # the shared list of complete companies is made without any policy, so a policy never reads it
    if sort == "fit" and fit and policy.is_empty:  # the company profile's ideal customer ranks the complete companies
        listed = await complete_ids_fit(db, fit)
    elif sort == "fit" and fit:  # the same best-fit list, cut down to what this organisation's own rules let it see
        listed = await _policy_pass(db, await complete_ids_fit(db, fit))
    else:
        listed = await complete_ids(db) if sort == "best" and policy.is_empty else []
    ids = [i for i in listed if i not in skip]
    by_fit = sort == "fit"  # the page then says so, and the screen puts it in the order of the printed score
    if sort == "fit":
        sort = "best"  # the rest of the register after the complete companies has no ideal-customer order (scoring all of it is not a search)
    if not ids and not policy.is_empty and sort == "best":
        # A brand policy (its own exclusions, areas or suppression) cannot use the shared list of complete companies, but the opening list
        # must still lead with small and medium trading companies, never with water companies, football clubs and charities.
        # So the complete companies are searched under the policy first, then everything else.
        first = await search_filtered(db, {**base, "complete_commercial": True}, limit=limit, offset=offset, sort="best", stats=False,
                                      exclude_ids=exclude_ids, broaden=False)
        rows = list(first["rows"])
        rest = None
        if len(rows) < limit:
            rest = await search_filtered(db, {**base, "not_complete_commercial": True}, limit=limit - len(rows),
                                         offset=max(0, offset - first["total"]), sort="best", stats=False, exclude_ids=exclude_ids, broaden=False)
            rows += rest["rows"][:limit - len(rows)]
        else:
            rest = await search_filtered(db, {**base, "not_complete_commercial": True}, limit=1, offset=0, sort="best", stats=False,
                                         exclude_ids=exclude_ids, broaden=False)
        total = first["total"] + rest["total"]
        return {**first, "rows": rows, "total": min(total, COUNT_CAP), "total_capped": total > COUNT_CAP or first["total_capped"] or rest["total_capped"],
                "filters": normalize_filters(filters)}
    if not ids:  # another sort, or the complete companies are not ready: the whole register in the order asked
        out = await search_filtered(db, base, limit=limit, offset=offset, sort=sort, stats=False, exclude_ids=exclude_ids, broaden=False)
        return {**out, "filters": normalize_filters(filters)}
    page = ids[offset:offset + limit]
    rows: List[Any] = []
    if page:
        got = {r.id: r for r in (await db.execute(select(BusinessRecord).where(BusinessRecord.id.in_(page)))).scalars().all()}
        rows = await search_check.right_rows(db, await with_town_districts(db, normalize_filters(base)), [got[i] for i in page if i in got])
    need = limit - len(page)
    rest = await search_filtered(db, base, limit=max(need, 1), offset=max(0, offset - len(ids)), sort=sort, stats=False,
                                 exclude_ids=list(skip | set(ids)), broaden=False)
    if need > 0:
        rows += rest["rows"][:need]
    total = len(ids) + rest["total"]
    return {**rest, "rows": rows, "total": min(total, COUNT_CAP), "total_capped": total > COUNT_CAP or rest["total_capped"],
            "filters": normalize_filters(filters), **({"sort_used": "fit"} if by_fit else {})}


# Filters given up one step at a time, least important first, when nothing matches all of them. The trade (keyword, sector,
# SIC code) and the status are never given up, so every row shown is still a real company of the kind asked for.
RELAX_STEPS = (
    ("must-have email, phone and website", ("has_email", "has_phone", "has_email_or_phone", "has_website")),
    ("leave-out filters", ("not_keyword", "not_towns", "not_company_category")),
    ("company age", ("min_age_years", "max_age_years")),
    ("staff numbers", ("employees_min", "employees_max", "include_no_employees")),
    ("company size and type", ("size_bands", "company_category")),
    ("postcode", ("postcode_prefixes",)),
    ("the full company name", ("name_contains",)),
    ("town", ("towns", "areas")),
)
_NAME_NOISE = {"the", "and", "ltd", "limited", "plc", "llp", "uk", "co", "company", "group", "services", "holdings"}


def _first_name_word(name: str) -> str:
    words = [w for w in re.findall(r"[0-9A-Za-z]+", name) if w.lower() not in _NAME_NOISE and len(w) >= 2]
    return words[0] if words else ""


def _is_set(value: Any) -> bool:
    """A filter that was given. A max age of 0 counts; an empty list, empty text, None and False do not."""
    return not (value is None or value is False or value == "" or value == [])


async def closest_match(filters: Dict[str, Any], run, *, seconds: float = 20.0, keep_place: bool = False) -> Tuple[Optional[Dict[str, Any]], List[str]]:
    """When a search finds nothing, correct a misspelt town, then give up the least important filters one step at a time, and
    return the first search that finds companies with the names of what was changed so the person is told. (None, []) when even
    the bare trade finds nothing: an empty answer is then the true one. `run(filters)` is the search itself. Nothing is invented:
    every row is a stored company. Stops after `seconds`, so a slow register never makes the screen wait for every step.
    `keep_place` (a person with their own area limit): the postcode and town are never given up, so a search for a place outside their areas
    answers "nothing here" instead of quietly showing companies from their own areas under the wrong place."""
    import time

    from app.services import search_towns

    started = time.monotonic()
    f = normalize_filters(filters)
    dropped: List[str] = []

    async def attempt() -> Optional[Dict[str, Any]]:
        if not has_narrowing(f) or time.monotonic() - started > seconds:
            return None
        out = await run(f)
        return out if out.get("total") else None

    fix = search_towns.suggest(f.get("towns") or [])
    if fix:
        f = {**f, "towns": [fix.get(t, t) for t in f["towns"]]}
        dropped.append("the town spelling (" + ", ".join(f"{a} read as {b}" for a, b in fix.items()) + ")")
        out = await attempt()
        if out:
            return out, dropped
    for label, keys in RELAX_STEPS:
        if not any(_is_set(f.get(k)) for k in keys):
            continue
        if keep_place and label in ("postcode", "town"):
            continue
        if label == "the full company name":
            typed = str(f.get("name_contains") or "").strip()
            first = _first_name_word(typed)
            if not first or first.lower() == typed.lower():
                continue  # one word already: nothing shorter to try, and the name stays a requirement
            f = {**f, "name_contains": first, "name_whole_word": True}  # a whole word: "Acme" is not "Placme"
            label = "the words after the first in the company name"
        else:
            f = {k: v for k, v in f.items() if k not in keys}
        dropped.append(label)
        if not has_narrowing(f):
            return None, []  # nothing left to search on: never open the whole register as an "answer"
        out = await attempt()
        if out:
            return out, dropped
    return None, []


_NAME_ORDER: List[Any] = [0.0, True]  # [when checked, ready]


async def name_sort_ready(db: AsyncSession) -> bool:
    """Whether A to Z can walk an index over the whole register. Without ix_business_records_name_order, sorting millions of names
    for the opening list would hit the time limit, so that one case is shown newest-first and says so. Build it ahead without
    blocking the app: CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_business_records_name_order ON business_records (lower(name), id);"""
    import time

    if time.monotonic() - _NAME_ORDER[0] < 60:
        return bool(_NAME_ORDER[1])
    ready = True
    if db.get_bind().dialect.name == "postgresql":
        small = (await db.execute(text("SELECT COALESCE(MAX(reltuples), 0) < 200000 FROM pg_class WHERE relname = 'business_records'"))).scalar()
        indexed = (await db.execute(text(
            "SELECT EXISTS (SELECT 1 FROM pg_class c JOIN pg_index i ON i.indexrelid = c.oid "
            "WHERE c.relname = 'ix_business_records_name_order' AND i.indisvalid AND i.indisready)"))).scalar()
        ready = bool(small or indexed)
    _NAME_ORDER[0], _NAME_ORDER[1] = time.monotonic(), ready
    return ready


_RANKING: List[Any] = [0.0, True]  # [when checked, ready]


async def ranking_ready(db: AsyncSession) -> bool:
    """Whether "best match" can be used: the rank index exists (scripts/rank_business_records.py builds it), or the
    store is small enough not to need one. Without it, sorting millions of rows by rank would hit the time limit,
    so the search falls back to newest-first and skips the Full/Partial/Basic counts until the job has run."""
    import time

    if time.monotonic() - _RANKING[0] < 60:
        return bool(_RANKING[1])
    ready = True
    if db.get_bind().dialect.name == "postgresql":
        small = (await db.execute(text("SELECT COALESCE(MAX(reltuples), 0) < 200000 FROM pg_class WHERE relname = 'business_records'"))).scalar()
        indexed = (await db.execute(text(
            "SELECT EXISTS (SELECT 1 FROM pg_class c JOIN pg_index i ON i.indexrelid = c.oid "
            "WHERE c.relname = 'ix_business_records_rank_order' AND i.indisvalid AND i.indisready)"))).scalar()
        ready = bool(small or indexed)
    _RANKING[0], _RANKING[1] = time.monotonic(), ready
    return ready


async def _guarded_count(db: AsyncSession, where, seconds: int = 6) -> Optional[int]:
    """A capped count with its own short limit; None when it does not finish, so one slow figure never sinks the page."""
    try:
        async with db.begin_nested():
            if db.get_bind().dialect.name == "postgresql":
                await db.execute(text(f"SET LOCAL statement_timeout = '{int(seconds)}s'"))
            return await _capped_count(db, where)
    except Exception as err:
        if "statement timeout" in str(err).lower():
            return None
        raise


async def _capped_count(db: AsyncSession, where) -> int:
    capped = select(BusinessRecord.id).where(where).limit(COUNT_CAP + 1).subquery()
    return int((await db.execute(select(func.count()).select_from(capped))).scalar() or 0)


async def result_stats(db: AsyncSession, where, total: int) -> Dict[str, Any]:
    """What sits behind the first page: how many results are Full, Partial or Basic profiles, and how many are
    already in this organisation's lists. Counted up to COUNT_CAP each, like the total."""
    B = BusinessRecord
    full = await _guarded_count(db, and_(where, B.rank_score >= 2 * TIER_STEP))
    partial = await _guarded_count(db, and_(where, B.rank_score >= TIER_STEP, B.rank_score < 2 * TIER_STEP))
    from app.models.models import LeadAccount

    mine = select(LeadAccount.business_record_id).where(LeadAccount.business_record_id.isnot(None))
    saved = await _guarded_count(db, and_(where, B.id.in_(mine)))
    out: Dict[str, Any] = {"saved_total": None if saved is None else min(saved, total)}
    if full is None or partial is None:
        out["tiers"] = None
    else:
        full, partial = min(full, COUNT_CAP), min(partial, COUNT_CAP)
        # Past the cap the three counts are each "at least": Basic can't be worked out by subtraction, so it is left out (None).
        capped = total >= COUNT_CAP
        out["tiers"] = {"full": full, "partial": partial, "basic": None if capped else max(total - full - partial, 0), "capped": capped}
    return out


_TOTALS: Dict[str, Any] = {}  # filters -> (when, count); the shared store changes slowly, so a big count is made once in a while
_TOTALS_TTL = 600.0


async def exact_total(db: AsyncSession, where, f: Dict[str, Any], exclude_ids: Optional[List[str]] = None, *, apply_policy: bool = True) -> Optional[int]:
    """The real number of matches when there are more than COUNT_CAP (so the screen can say 5.7 million, not 10,000+).
    Counted with its own short time limit and remembered for a few minutes; None when it takes too long, and the
    screen then shows the capped number as before."""
    import json
    import time

    if exclude_ids or f.get("saved") or f.get("notes"):
        return None  # a count that depends on this organisation's own lists is never shared through the cache
    key = json.dumps(f, sort_keys=True, default=str)
    if apply_policy:  # a count under a policy belongs to that organisation and policy only (same value as "" for an organisation without one)
        key += "|" + (await TP.effective(db)).cache_key()
    hit = _TOTALS.get(key)
    if hit and time.monotonic() - hit[0] < _TOTALS_TTL:
        return hit[1]
    try:
        async with db.begin_nested():
            if db.get_bind().dialect.name == "postgresql":
                await db.execute(text("SET LOCAL statement_timeout = '8s'"))
            n = int((await db.execute(select(func.count()).select_from(BusinessRecord).where(where))).scalar() or 0)
    except Exception as err:
        if "statement timeout" in str(err).lower():
            return None
        raise
    if len(_TOTALS) > 300:
        _TOTALS.clear()
    _TOTALS[key] = (time.monotonic(), n)
    return n


COUNT_PARTS = [chr(c) for c in range(ord("A"), ord("Z") + 1)] + [""]  # postcodes by first letter, then companies with no usable postcode


async def count_part(db: AsyncSession, filters: Dict[str, Any], part: int, broadened: bool = False, prefix: str = "",
                     no_employee_figure: bool = False) -> int:
    """How many companies match in one slice of the register (postcodes starting with one letter), so a big count can be added up slice by slice
    and shown growing while it runs. Slices are disjoint and together cover every company; each has its own time limit."""
    check_filters(filters)
    f = normalize_filters(filters)
    letter = COUNT_PARTS[part]
    B = BusinessRecord
    fine = str(prefix or "").upper()
    if fine and not re.fullmatch(r"[A-Z][A-Z0-9]{0,2}", fine):
        raise ValueError("That slice does not exist.")
    chunk = B.postcode.like(f"{fine}%") if fine else B.postcode.like(f"{letter}%") if letter else or_(B.postcode.is_(None), ~B.postcode.op("~")("^[A-Za-z]"))
    extra = []
    if no_employee_figure:  # D-2: the companies a staff-number search left out, counted in full the same way
        f = {k: v for k, v in f.items() if k not in ("employees_min", "employees_max", "include_no_employees")}
        extra = [B.employees.is_(None), *(await contacted_conditions(db, f))]
    f = await with_town_districts(db, f)
    where = and_(*_filter_conditions(f, any_activity=broadened), *(await TP.effective(db)).conditions(), chunk, *extra)
    async with db.begin_nested():
        if db.get_bind().dialect.name == "postgresql":
            await db.execute(text("SET LOCAL statement_timeout = '25s'"))
        return int((await db.execute(select(func.count()).select_from(B).where(where))).scalar() or 0)


async def saved_ids(db: AsyncSession, ids: List[str]) -> set:
    """Which of these companies this organisation already has in a list (row-level security limits it to their own)."""
    from app.models.models import LeadAccount

    if not ids:
        return set()
    rows = (await db.execute(select(LeadAccount.business_record_id).where(LeadAccount.business_record_id.in_(ids)))).all()
    return {r[0] for r in rows}


async def search_filtered(db: AsyncSession, filters: Dict[str, Any], *, limit: int = 25, offset: int = 0,
                          exclude_ids: Optional[List[str]] = None, sort: str = "best", stats: bool = True,
                          broaden: bool = True, fit: Optional[Tuple[Dict[str, Any], Dict[str, int]]] = None,
                          apply_policy: bool = True) -> Dict[str, Any]:
    """The Apollo-style structured search over the shared store: every filter is an exact,
    explainable condition on a real column (nothing fuzzy or semantic), so the same filters always
    return the same companies and each result can be traced to the field that matched. Needs at
    least one narrowing filter (sector, SIC code, town, postcode or name) -- "every active company
    in the UK" is not a search. Returns the page, the (capped) total, and the normalised filters
    actually applied, so the caller can show them back to the user. `broadened` is True when too few companies have
    the trade as their main activity and the side-activity ones were taken in too (see matching).

    The current organisation's brand policy (exclusions, member suppression, geography) is always applied and no filter can switch it off.
    `apply_policy=False` is ONLY for a specific-company lookup: the caller names one company, by its registration number or by a
    name the person typed, to read that one company's record (public_api company lookup, the assistant's number lookup, FSB import
    matching, the monthly change report). A search by trade, town, postcode or any list of companies is never a specific lookup, and
    must keep the default True, or the policy is bypassed."""
    from app.services import search_check

    check_filters(filters)
    f = normalize_filters(filters)
    extra = [BusinessRecord.id.notin_(list(exclude_ids))] if exclude_ids else []
    limit = max(1, min(int(limit or 25), 250))
    if db.get_bind().dialect.name == "postgresql":  # a runaway filter must never tie up the database
        await _search_limits(db)
    import time

    t0 = time.monotonic()
    ranked = await ranking_ready(db)
    if sort == "distance":
        centre = await near_centre(db, f)
        if centre:
            f = {**f, "_centre": centre}
        else:
            sort = "best"
    asked = sort
    if sort == "fit" and not (fit and (has_narrowing(f) or (apply_policy and (await TP.effective(db)).user_districts))):
        sort = "best"  # no ICP, or the whole register: scoring every company is not a search, so the best match order stands in.
        # A person's own areas narrow the register enough to score (the ICP ranks what they can see).
    used = sort if ranked or sort != "best" else "newest"  # fit scores the narrowed set itself; it needs no rank index
    if used == "name" and not has_narrowing(f) and not await name_sort_ready(db):
        used = "newest"  # A to Z over the whole register needs its index: shown newest-first rather than timing out
    t1 = time.monotonic()
    offset = max(0, int(offset or 0))

    async def count(db_, w):  # a later page of the same search reuses page 1's count; page 1 always counts afresh
        return await (_search_count(db_, w) if offset else _remember_count(db_, w))

    placed = await with_town_districts(db, f)
    where, total, broadened = await matching(db, placed, extra, count=count, broaden=broaden, apply_policy=apply_policy)
    t2 = time.monotonic()
    if used == "distance":
        await geocode_matches(db, where)
    import json

    slow_key = json.dumps([f, used, broadened, sorted(exclude_ids or []), bool(fit)], sort_keys=True, default=str)
    if apply_policy:
        slow_key += "|" + (await TP.effective(db)).cache_key()
    rows, register_order = await _page(db, where, f, used, broadened, fit, limit, max(0, int(offset or 0)), slow_key)
    if isinstance(total, _Uncounted) and not offset and len(rows) < limit:
        total = len(rows)  # the first page held every match: that is the exact count, not "more than 10,000"
    found = len(rows)
    rows = await search_check.right_rows(db, placed, rows)
    if len(rows) < found and not isinstance(total, _Uncounted) and total <= COUNT_CAP:
        total = max(0, total - (found - len(rows)))
    t3 = time.monotonic()
    timing = {"ready": int((t1 - t0) * 1000), "count": int((t2 - t1) * 1000), "page": int((t3 - t2) * 1000)}
    if t3 - t0 > 3:
        logger.warning(f"[business_records] slow search {timing} ranked={ranked} sort={sort} filters={f}")
    out = {"rows": list(rows), "total": min(total, COUNT_CAP), "total_capped": total > COUNT_CAP, "filters": f, "ranked": ranked,
           "timing_ms": timing, "broadened": broadened, "sort_used": "register" if register_order else used, "sort_asked": asked,
           "slow_note": slow_order_note(asked) if register_order else "", "total_pending": isinstance(total, _Uncounted)}
    if stats and ranked:
        out.update(await result_stats(db, where, out["total"]))
    elif stats:
        out.update({"tiers": None, "saved_total": None})
    return out


_SUMMARIES: Dict[str, Any] = {}  # one search's figures -> (when, figures, how long they're good for)
_SUMMARY_TTL = 300.0
_SUMMARY_MISS_TTL = 120.0  # figures where a count ran out of time are tried again sooner


async def search_summary(db: AsyncSession, filters: Dict[str, Any], exclude_ids: Optional[List[str]] = None, *, apply_policy: bool = True) -> Dict[str, Any]:
    """The figures that sit beside a page of results but are slower to count: the real total (past 10,000), how many are Full,
    Partial and Basic, and how many are already in this organisation's lists. Asked for after the page is on screen, with the
    filters the search actually ran (see /search "query_filters"), so the figures describe the list that is shown.
    Remembered for a few minutes per organisation, person's areas and rules, filters, hidden companies and number of saved
    companies (so a save counts again): counting a wide list took 10-15 s on live, and the screen asked again on every page."""
    import json
    import time

    from app.core import tenancy
    from app.models.models import LeadAccount

    check_filters(filters)
    f = normalize_filters(filters)
    if db.get_bind().dialect.name == "postgresql":
        await _search_limits(db)
    saved_n = int((await db.execute(select(func.count()).select_from(LeadAccount))).scalar() or 0)
    key = json.dumps([tenancy.current_org(), (await TP.effective(db)).cache_key() if apply_policy else "", f, sorted(exclude_ids or []), saved_n],
                     sort_keys=True, default=str)
    hit = _SUMMARIES.get(key)
    if hit and time.monotonic() - hit[0] < hit[2]:
        return dict(hit[1])
    out = await _count_summary(db, f, exclude_ids, apply_policy=apply_policy)
    missed = out["tiers"] is None or out["saved_total"] is None or (out["total_capped"] and out["total_all"] is None)
    if len(_SUMMARIES) > 300:
        _SUMMARIES.clear()
    _SUMMARIES[key] = (time.monotonic(), dict(out), _SUMMARY_MISS_TTL if missed else _SUMMARY_TTL)
    return out


async def _count_summary(db: AsyncSession, f: Dict[str, Any], exclude_ids: Optional[List[str]], *, apply_policy: bool) -> Dict[str, Any]:
    extra = [BusinessRecord.id.notin_(list(exclude_ids))] if exclude_ids else []
    where, total, broadened = await matching(db, f, extra, count=_capped_count, apply_policy=apply_policy)
    out: Dict[str, Any] = {"total": min(total, COUNT_CAP), "total_capped": total > COUNT_CAP, "tiers": None, "saved_total": None, "total_all": None,
                           "broadened": broadened}
    if await ranking_ready(db):
        out.update(await result_stats(db, where, out["total"]))
    if out["total_capped"]:
        out["total_all"] = await exact_total(db, where, {**f, "_broadened": broadened}, exclude_ids, apply_policy=apply_policy)
    return out


# A number Companies House can list people for. Charities with no company number are kept as CC-..., and it holds no officers for CIOs (CE...).
ASKABLE_NUMBER = "^([A-BD-Z0-9][A-Z0-9]|C[A-DF-Z0-9])[A-Z0-9]{6}$"


PEOPLE_HEAD, PEOPLE_HEAD_WHOLE = 2000, 200  # companies read in one go: for a search, and for the whole register (walked best first)
PEOPLE_HEAD_MAX = 50_000
PEOPLE_TITLE_MAX = 5000  # how many companies a broad job-title search looks through
PEOPLE_TITLE_EXACT = 500  # up to this many companies with people, a job-title search checks them all, so its total is exact
REGISTER_SECONDS = 12
_PEOPLE_HEADS: Dict[str, Tuple[float, List[Any], bool, bool]] = {}  # search -> (when, [(id, has people, unread)], all of them, in register order)


def _has_people(db: AsyncSession) -> Any:
    """Whether the stored officers list holds anyone, told from its size: reading the list itself for every match is what made the People tab slow."""
    col = BusinessRecord.officers
    if db.get_bind().dialect.name == "postgresql":
        return func.coalesce(func.pg_column_size(col), 0) > 8  # [] and null are at most 5 bytes
    return func.coalesce(cast(col, String), "[]").notin_(("[]", "null"))


@asynccontextmanager
async def _index_walk(db: AsyncSession, on: bool):
    """Read in the order's own index: with nothing asked, Postgres misjudges how few rows it needs and reads and sorts the whole register."""
    settings = ("enable_seqscan", "enable_bitmapscan", "enable_sort")
    on = on and db.get_bind().dialect.name == "postgresql"
    for name in settings if on else ():
        await db.execute(text(f"SET LOCAL {name} = off"))
    yield
    for name in settings if on else ():  # a failed read is rolled back to its savepoint, which puts them back
        await db.execute(text(f"SET LOCAL {name} = on"))


async def _people_head_rows(db: AsyncSession, where, order: list, n: int, newest: bool = False, walk: bool = False) -> List[Any]:
    B = BusinessRecord
    unread = and_(B.officers.is_(None), B.people_checked_at.is_(None), func.coalesce(B.registration_number, "").regexp_match(ASKABLE_NUMBER))

    async def read(cond, by: list, most: int) -> List[Any]:
        async with _index_walk(db, walk):
            return [tuple(r) for r in (await db.execute(select(B.id, _has_people(db), unread).where(cond).order_by(*by).limit(most))).all()]

    if not newest:
        return await read(where, order, n)
    rows = await read(and_(where, B.incorporated_on.isnot(None)), order, n)  # the undated companies go last (see _newest_rows)
    return rows if len(rows) >= n else rows + await read(and_(where, B.incorporated_on.is_(None)), [B.id], n - len(rows))


async def _people_head(db: AsyncSession, where, order: list, n: int, key: str, fresh: bool, newest: bool = False,
                       walk: bool = False) -> Tuple[List[Any], bool, bool]:
    """The first n matching companies in order, each with whether it has people and whether it is still to be read: (rows, that is all of them,
    in register order). One read answers the page, the totals and which companies to read next. Later pages reuse page 1's."""
    import time

    asked = time.monotonic()
    async with _flight("people|" + key):
        hit = _PEOPLE_HEADS.get(key)
        # Page 1 reads again (people may have been added since), unless the same search was answered while this one waited its turn.
        if hit and (hit[2] or len(hit[1]) >= n) and (hit[0] >= asked if fresh else asked - hit[0] < _ORDERED_TTL):
            return hit[1], hit[2], hit[3]
        slow = _SLOW_ORDERS.get(key)
        by_id = bool(slow and time.monotonic() - slow < _SLOW_TTL)
        rows, done = (None, False) if by_id else await _within(db, PAGE_SECONDS, lambda: _people_head_rows(db, where, order, n, newest, walk))
        if not done:
            if len(_SLOW_ORDERS) > 500:
                _SLOW_ORDERS.clear()
            if not by_id:
                _SLOW_ORDERS[key] = time.monotonic()
            by_id, n = True, min(n, max(PEOPLE_HEAD_WHOLE, len(hit[1]) * 5 if hit and hit[3] else 0))
            rows, done = await _within(db, REGISTER_SECONDS, lambda: _people_head_rows(db, where, [BusinessRecord.id], n))
            if not done:
                raise TimeoutError("statement timeout: the People search could not be read in time")
        if len(_PEOPLE_HEADS) > 100:
            _PEOPLE_HEADS.clear()
        _PEOPLE_HEADS[key] = (time.monotonic(), rows, len(rows) < n, by_id)
        return rows, len(rows) < n, by_id


def _officers_matching(officers: Any, word: str) -> List[Dict[str, Any]]:
    from app.services import company_contacts as CC

    whole = re.compile(r"\b" + re.escape(word) + r"\b") if word else None  # a whole word: "cto" is not "Director"
    return [o for o in CC.active_officers(officers) if not whole or whole.search((o["role"] or "").lower()) or word in o["name"].lower()]


async def _with_title(db: AsyncSession, ids: List[str], word: str, enough: int) -> Tuple[List[str], bool]:
    """(the companies with a person in this role, in order, every one was checked). Stops once `enough` are found on a long list."""
    B = BusinessRecord
    found: List[str] = []
    for i in range(0, len(ids), 250):
        if i >= PEOPLE_TITLE_EXACT and len(found) >= enough:
            return found, False
        part = ids[i:i + 250]
        rows = (await db.execute(select(B.id, B.officers).where(B.id.in_(part), cast(B.officers, String).ilike(_like(word), escape="\\")))).all()
        keep = {r[0] for r in rows if _officers_matching(r[1], word)}
        found += [x for x in part if x in keep]
    return found, True


async def any_match(db: AsyncSession, filters: Dict[str, Any]) -> Dict[str, Any]:
    """Whether these filters match any company, in the shape search_resolve asks for, without counting or ordering them."""
    check_filters(filters)
    f = normalize_filters(filters)
    if db.get_bind().dialect.name == "postgresql":
        await _search_limits(db)
    _, n, broadened = await matching(db, f)
    return {"rows": [], "total": n, "total_capped": False, "filters": f, "broadened": broadened}


async def search_people(db: AsyncSession, filters: Dict[str, Any], *, title: str = "", limit: int = 25, offset: int = 0,
                        sort: str = "best", apply_policy: bool = True) -> Dict[str, Any]:
    """The People tab: the people the registry lists for the companies that match the same filters. Only companies
    whose officers have been read are in it (they are read on demand, see company_contacts), so `fill_ids` names
    the best-ranked matching companies still to read, for the "find people" step. Names are public registry
    facts; emails and phones are never here, they are found (and charged) per person. The brand policy applies to the companies behind
    the people exactly as in search_filtered (same apply_policy rule). On a broad search `companies_total` is how many were found so
    far and `total_capped` is True: counting them all took longer than finding them."""
    import json

    from app.core import tenancy
    from app.services import search_check

    check_filters(filters)
    f = normalize_filters(filters)
    limit, offset = max(1, min(int(limit or 25), 100)), max(0, int(offset or 0))
    if db.get_bind().dialect.name == "postgresql":
        await _search_limits(db)
    placed = await with_town_districts(db, f)


    async def plenty(_db, _where) -> int:
        return BROADEN_BELOW

    # The same companies as the Companies tab. How many there are only matters when side activities could be taken in.
    base, _, broadened = await matching(db, placed, count=None if can_broaden(f) else plenty, apply_policy=apply_policy)
    word = str(title or "").strip().lower()[:60]
    used = sort if sort != "best" or await ranking_ready(db) else "newest"
    if used == "name" and not has_narrowing(f) and not await name_sort_ready(db):
        used = "newest"
    order = _order(used, f, broadened)
    policy = await TP.effective(db) if apply_policy else None
    policy_key = policy.cache_key() if policy else "none"
    # Not for an organisation kept to some areas: its companies may be far down the register's order.
    walk = used in ("best", "newest") and not has_narrowing(f) and not (policy and policy.geo_conditions() + policy.user_conditions())
    key = json.dumps([tenancy.current_org(), policy_key, f, used, broadened], sort_keys=True, default=str)
    n, need = PEOPLE_HEAD if has_narrowing(f) else PEOPLE_HEAD_WHOLE, offset + limit
    fresh = not offset
    while True:
        head, whole, register_order = await _people_head(db, base, order, n, key, fresh, used == "newest" and _newest_walks_index(f, broadened), walk)
        have = [r[0] for r in head if r[1]]
        ids, checked = await _with_title(db, have, word, need) if word else (have, True)
        if whole or len(ids) >= need or len(head) >= (PEOPLE_TITLE_MAX if word else PEOPLE_HEAD_MAX):
            break
        n, fresh = max(n, len(head)) * 5, True
    rows = await search_check.right_rows(db, placed, await _by_ids(db, ids[offset:need]))
    people = [{**o, "company": biz} for biz in rows for o in _officers_matching(biz.officers, word)]
    exact, total = whole and checked, len(ids)
    if exact and not offset and total <= limit:
        total = len({p["company"].id for p in people})  # all on this page: leave out the ones whose people have all left
    note = slow_order_note(sort) if register_order else ""
    if word and not exact and len(ids) < need:
        note = f"Only the first {len(head):,} companies were checked for this job title. Add a town or a narrower sector to check them all"
    return {"people": people, "companies_total": min(total, COUNT_CAP), "companies_matching": min(len(head), COUNT_CAP),
            "total_capped": not exact or total > COUNT_CAP, "more": len(ids) > need or (not exact and len(ids) == need), "filters": f, "fill_ids": [r[0] for r in head if r[2]][:25],
            "broadened": broadened, "slow_note": note, "total_pending": False}


_DISTRICTS: Dict[str, Any] = {}  # town -> (when, rows); the shared store changes slowly, so a town is counted once in a while
_DISTRICTS_TTL = 600.0
_OUTCODE = "^[A-Za-z]{1,2}[0-9][0-9A-Za-z]?"


def _natural(code: str):
    """LS2 before LS10: letters, then the number, then any trailing letter."""
    m = re.match(r"^([A-Z]+)(\d+)([A-Z]?)$", code)
    return (m.group(1), int(m.group(2)), m.group(3)) if m else (code, 0, "")


async def districts_for_town(db: AsyncSession, town: str, include_closed: bool = False) -> List[Dict[str, Any]]:
    """The postcode districts (LS1, LS6...) of the companies in one town and how many each has, for the
    picker next to the Town box. Counts only -- never the companies. Same town match as the search."""
    import time

    name = re.sub(r"\s+", " ", str(town or "")).strip()[:60]
    if len(name) < 2:
        raise ValueError("Type a town first.")
    key = f"{name.lower()}|{int(bool(include_closed))}"
    hit = _DISTRICTS.get(key)
    if hit and time.monotonic() - hit[0] < _DISTRICTS_TTL:
        return hit[1]
    B = BusinessRecord
    code = func.upper(func.substring(B.postcode, _OUTCODE))
    where = [B.region.ilike(_like(name, exact=True), escape="\\"), code.isnot(None)]
    if not include_closed:
        where.append(func.lower(B.status) == "active")
    if db.get_bind().dialect.name == "postgresql":
        await db.execute(text("SET LOCAL statement_timeout = '6s'"))
    rows = (await db.execute(select(code, func.count()).where(*where).group_by(code))).all()
    out = [{"district": d, "count": int(n)} for d, n in sorted(rows, key=lambda r: _natural(r[0])) if d]
    if len(_DISTRICTS) > 500:
        _DISTRICTS.clear()
    _DISTRICTS[key] = (time.monotonic(), out)
    return out


_TOWN_DISTRICTS: Dict[str, Any] = {}  # town -> (when, districts whose main post town it is)
_TOWN_MIN = 5  # a district where only a few companies give this town is a stray address, not part of the town


async def town_districts(db: AsyncSession, town: str) -> List[str]:
    """The postcode districts whose main post town is `town`, read from Companies House addresses: BRIGHTON -> BN1, BN2, BN41, BN42
    (BN3 is Hove). Register rows (food hygiene, CQC, ICO) store a council name or no town at all, so a town search reaches them through
    these districts. Remembered for a while per town; [] when it can't be read in time, and the town then matches by name only."""
    import time

    name = re.sub(r"\s+", " ", str(town or "")).strip().lower()[:60]
    if len(name) < 2:
        return []
    hit = _TOWN_DISTRICTS.get(name)
    if hit and time.monotonic() - hit[0] < _DISTRICTS_TTL:
        return hit[1]
    B = BusinessRecord
    code = func.upper(func.substring(B.postcode, _OUTCODE)).label("d")
    company = func.coalesce(B.registration_number, "").op("~")(_CH_NUMBER)

    async def read() -> List[str]:
        mine = (await db.execute(select(code, func.count()).where(B.region.ilike(_like(name, exact=True), escape="\\"), company)
                                 .group_by(code))).all()
        ours = {d: int(n) for d, n in mine if d and int(n) >= _TOWN_MIN}
        if not ours:
            return []
        # Each district's most common town among its companies: the district belongs to this town only if it is that one.
        rows = (await db.execute(select(code, func.upper(func.btrim(B.region)), func.count())
                                 .where(or_(*[_postcode_match(d) for d in ours]), company, func.coalesce(B.region, "") != "")
                                 .group_by(code, func.upper(func.btrim(B.region))))).all()
        top: Dict[str, Tuple[str, int]] = {}
        for d, region, n in rows:
            if d in ours and int(n) > top.get(d, ("", 0))[1]:
                top[d] = (region, int(n))
        return sorted((d for d in ours if top.get(d, ("", 0))[0].lower() == name), key=_natural)

    try:
        out, done = await _within(db, 6, read) if db.get_bind().dialect.name == "postgresql" else (await read(), True)
    except Exception as err:
        logger.warning(f"[business_records] districts of {name} not read: {err}")
        return []
    if not done:
        return []
    if len(_TOWN_DISTRICTS) > 500:
        _TOWN_DISTRICTS.clear()
    _TOWN_DISTRICTS[name] = (time.monotonic(), out)
    return out


async def with_town_districts(db: AsyncSession, f: Dict[str, Any]) -> Dict[str, Any]:
    """The filters with `_town_districts` added for a town search (see town_districts) and `_area_postcodes` for an area inside a town."""
    if f.get("areas") and "_area_postcodes" not in f:
        from app.services import places

        f = {**f, "_area_postcodes": {a: await places.postcodes(db, a) for a in f["areas"]}}
    if not f.get("towns") or "_town_districts" in f:
        return f
    found: List[str] = []
    for t in f["towns"]:
        found += [d for d in await town_districts(db, t) if d not in found]
    return {**f, "_town_districts": found}


AREA_CHUNK = 1500  # companies read per step from the postcode districts an area touches, before the shape is applied
AREA_COUNT_CAP = 100_000


async def _area_conditions(db: AsyncSession, filters: Dict[str, Any], poly, exclude_ids: Optional[List[str]] = None):
    """(filters, where, broadened): the filter conditions plus 'in one of the districts this shape touches'; where is None
    when it touches none. The main-activity rule and its broadening are decided on the area, as for a list (see matching)."""
    from app.services import geocoding

    check_filters(filters)
    f = normalize_filters(filters)
    outcodes = await geocoding.outcodes_for_area(poly)
    if not outcodes:
        return f, None, False
    await _check_trading_index(db)
    extra = [_where_it_trades(lambda col: or_(*[col.like(f"{oc} %") for oc in outcodes]))]
    if exclude_ids:
        extra.append(BusinessRecord.id.notin_(list(exclude_ids)))
    if db.get_bind().dialect.name == "postgresql":
        await _search_limits(db)
    where, _, broadened = await matching(db, f, extra)
    return f, where, broadened


# A drawn area is read in steps of AREA_CHUNK, and each step used to sort every company in the area again to find its own slice
# (ORDER BY ... OFFSET scan): one step over London read 110,000 rows on a store of 0.8M, so on millions each step ran to the time
# limit, and a scan of ten steps did that ten times. The order is now worked out once for the first AREA_ORDER_CAP companies and kept;
# every later step is a read of 1,500 rows by id.
AREA_ORDER_CAP = 30_000
AREA_ORDER_SECONDS = 15
_AREA_ORDERS: Dict[str, Tuple[float, List[str], bool]] = {}  # area + filters + organisation -> (when, ids in order, in the order asked for)
_AREA_ORDER_TTL = 600.0


async def _area_order(db: AsyncSession, where, f: Dict[str, Any], broadened: bool) -> List[str]:
    """The ids of the area's companies, best first, worked out once and kept for the steps that follow. When even that one sort can't
    finish in AREA_ORDER_SECONDS (a very dense area on a very big store), the companies are taken in register order instead, which
    needs no sort: the map still fills, which is what an area search is for."""
    import time

    ranked = await ranking_ready(db)
    key = f"{_count_key(where)}|{ranked}"
    async with _flight("area|" + key):  # the count and the first step, or two people drawing the same area, sort it once
        kept = _AREA_ORDERS.get(key)
        if kept and time.monotonic() - kept[0] < _AREA_ORDER_TTL:
            return kept[1]
        B = BusinessRecord
        # Sorted, not walked along an index, so the undated companies can go last (a plain DESC would open the list with them).
        order = _order("best", f, broadened) if ranked else _primary_trade_first(f) + [B.incorporated_on.desc().nullslast(), B.id]
        ids, done = await _within(db, AREA_ORDER_SECONDS, lambda: _rows(db, where, order, AREA_ORDER_CAP + 1, 0, ids=True))
        if not done:
            logger.warning(f"[business_records] area too dense to sort in {AREA_ORDER_SECONDS}s: read in register order, filters={f}")
            ids, _ = await _within(db, AREA_ORDER_SECONDS, lambda: _rows(db, where, [B.id], AREA_ORDER_CAP + 1, 0, ids=True))
            ids = ids or []
        if len(_AREA_ORDERS) > 40:
            _AREA_ORDERS.clear()
        _AREA_ORDERS[key] = (time.monotonic(), list(ids), bool(done))
        return _AREA_ORDERS[key][1]


async def _area_step(db: AsyncSession, where, f: Dict[str, Any], broadened: bool, scan: int, chunk: int) -> Tuple[List[Any], bool]:
    """(rows, more): the companies at `scan` .. `scan + chunk` of the area's kept order. Past AREA_ORDER_CAP (a scan that deep is rare)
    the rest are read in register order, a page at a time, leaving out the ones already given."""
    ids = await _area_order(db, where, f, broadened)
    if scan < min(len(ids), AREA_ORDER_CAP):
        end = min(scan + chunk, AREA_ORDER_CAP)
        return await _by_ids(db, ids[scan:end]), len(ids) > end
    if len(ids) <= AREA_ORDER_CAP:
        return [], False
    B = BusinessRecord
    rows = await _rows(db, and_(where, B.id.notin_(ids[:AREA_ORDER_CAP])), [B.id], chunk + 1, scan - AREA_ORDER_CAP)
    return rows[:chunk], len(rows) > chunk


async def area_candidates(db: AsyncSession, filters: Dict[str, Any], area: Any) -> Dict[str, Any]:
    """How many companies sit in the postcode districts a drawn area touches (an upper bound: the
    shape itself is applied as they are read). Cheap, so the user can choose how many to see."""
    from app.services import geocoding

    poly = geocoding.clean_polygon(area)
    f, where, broadened = await _area_conditions(db, filters, poly)
    if where is None:
        return {"candidates": 0, "capped": False, "filters": f, "broadened": False}
    capped = select(BusinessRecord.id).where(where).limit(AREA_COUNT_CAP + 1).subquery()
    n = int((await db.execute(select(func.count()).select_from(capped))).scalar() or 0)
    return {"candidates": min(n, AREA_COUNT_CAP), "capped": n > AREA_COUNT_CAP, "filters": f, "broadened": broadened}


async def search_in_area(db: AsyncSession, filters: Dict[str, Any], area: Any, *, scan: int = 0, chunk: int = AREA_CHUNK,
                         exclude_ids: Optional[List[str]] = None) -> Dict[str, Any]:
    """The same filters as search_filtered, but only companies whose postcode centre lies inside the
    drawn area (a list of [lat, lng] corners). The area narrows the search by itself, so no
    sector/town is required. Reads one step of `chunk` companies from the postcode districts the
    shape touches (newest first, starting at `scan`), geocodes their postcodes (cached, see
    geocoding.py) and keeps the ones inside the shape. `next_scan` is where the next step starts,
    or None when every company has been read -- the caller keeps asking until it has as many as the
    user wanted."""
    from app.services import geocoding, search_check

    poly = geocoding.clean_polygon(area)
    f, where, broadened = await _area_conditions(db, filters, poly, exclude_ids)
    if where is None:
        return {"rows": [], "points": {}, "total": 0, "next_scan": None, "filters": f, "broadened": False}
    scan = max(0, int(scan or 0))
    chunk = max(1, min(int(chunk or AREA_CHUNK), AREA_CHUNK))
    rows, more = await _area_step(db, where, f, broadened, scan, chunk)
    at = {r.id: (r.postcode if _TRADING_IX[1] is False else r.trading_postcode or r.postcode) for r in rows}
    coords = await geocoding.geocode(db, list(at.values()))
    inside, points = [], {}
    for r in rows:
        pt = coords.get(geocoding.norm_postcode(at[r.id]))
        if pt and geocoding.point_in_polygon(pt[0], pt[1], poly):
            inside.append(r)
            points[r.id] = [pt[0], pt[1]]
    inside = await search_check.right_rows(db, await with_town_districts(db, f), inside)
    points = {r.id: points[r.id] for r in inside}
    return {"rows": inside, "points": points, "total": len(inside), "next_scan": scan + chunk if more else None, "filters": f,
            "broadened": broadened}


def _admin_search_filter(q: str):
    term = q.strip()
    if not term:
        return None
    like = f"%{term}%"
    return or_(
        BusinessRecord.name.ilike(like), BusinessRecord.domain.ilike(like),
        BusinessRecord.registration_number.ilike(like), BusinessRecord.industry.ilike(like),
        BusinessRecord.region.ilike(like), BusinessRecord.email.ilike(like), BusinessRecord.phone.ilike(like),
    )


async def admin_search(db: AsyncSession, q: str = "", *, limit: int = 100, offset: int = 0) -> List[BusinessRecord]:
    """For the staff Data Sources screen's "what's actually in the store" table -- plain
    substring match across every field someone might search by (GIN trigram-indexed, see
    migrations.py, so this stays fast well past millions of rows), so staff can check whether a
    company a user asked about is in there without needing to know which exact field it's in."""
    stmt = select(BusinessRecord)
    cond = _admin_search_filter(q)
    if cond is not None:
        stmt = stmt.where(cond)
    rows = (await db.execute(stmt.order_by(BusinessRecord.updated_at.desc()).limit(limit).offset(max(0, offset)))).scalars().all()
    return list(rows)


async def admin_count(db: AsyncSession, q: str = "") -> int:
    """How many rows admin_search(q) matches in total, for "showing X-Y of Z" pagination --
    counted separately since the page itself is always capped at `limit`."""
    stmt = select(func.count()).select_from(BusinessRecord)
    cond = _admin_search_filter(q)
    if cond is not None:
        stmt = stmt.where(cond)
    return int((await db.execute(stmt)).scalar() or 0)


def as_dict(row: BusinessRecord) -> Dict[str, Any]:
    return {
        "id": row.id, "name": row.name, "registration_number": row.registration_number or "",
        "domain": row.domain or "", "website": row.website or "", "phone": row.phone or "",
        "email": row.email or "", "address": row.address or "", "industry": row.industry or "",
        "region": row.region or "", "employee_estimate": row.employee_estimate or "",
        "description": row.description or "", "confidence_tier": row.confidence_tier or "scraped",
        "status": row.status or "", "company_category": row.company_category or "",
        "incorporation_date": row.incorporation_date or "", "sic_text": row.sic_text or "",
        "postcode": row.postcode or "", "size_band": row.size_band or "", "rank_score": row.rank_score or 0, "officers": row.officers or [],
        "significant_control": row.significant_control or [],
        "sources": row.sources or [], "needs_review": bool(row.needs_review),
        "fetched_at": row.fetched_at.isoformat() + "Z" if row.fetched_at else None,
    }
