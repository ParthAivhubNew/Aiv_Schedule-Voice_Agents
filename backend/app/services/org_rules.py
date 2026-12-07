"""An organisation's own exclusion rules: what its admins keep in Administration > Exclusions, turned into search conditions.

A rule is (kind, value, mode):
  sic              a SIC code; a short one leaves out every code that starts with it (47 = all of 47xxx)
  company_type     the register's company type, exact (lower case)
  name_word        a word or phrase in the company name; `*` at the end of a word means any letters (charit* = charity, charitable)
  category         a directory-style category (Places of Worship): the name words and SIC codes it stands for (exclusion_categories.py)
  postcode         a postcode district (BN9, SW1A, BN1 4)
  company_number   one company (Companies House form)
  charity_register leaves out every charity: on the Charity Commission register, a charity company type, or a charity number (no value)
  status_only      keeps only companies whose status is exactly "Active" (no value)
  ch_number_only   keeps only Companies House companies, i.e. an 8-character company number (no value)
  size_band        the size the register records for a company: "medium_large" (what is called large or medium), "small", "micro", "dormant" or
                   "unknown". One rule leaves out one size; a company with no recorded size is never left out by it.
  register_listed  (keep only) lets a business with no company number past ch_number_only when an official register that lists
                   non-company businesses has it: sole traders and partnerships paying the ICO fee, food businesses, care providers,
                   NHS practices (no value; LISTING_REGISTERS). On its own, without ch_number_only, it changes nothing.
mode `exclude` leaves out; mode `keep` (name_word and register_listed only) rescues names that hold the phrase from the organisation's own
name_word rules, or registered sole traders from the Companies House rule.

Disabled rules are never read. services/tenant_policy.py loads the enabled rules of an organisation and ANDs `conditions` into every search.
"""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Dict, Iterable, List, Optional, Tuple

from sqlalchemy import and_, cast, func, or_, String

from app.models.models import BusinessRecord

KINDS = ("sic", "company_type", "name_word", "category", "postcode", "company_number", "charity_register", "status_only", "ch_number_only",
         "register_listed", "size_band")
SIZE_BANDS = ("medium_large", "small", "micro", "dormant", "unknown")
SIZE_WORDS = {"large": "medium_large", "large companies": "medium_large", "big": "medium_large", "medium and large": "medium_large",
              "medium and large companies": "medium_large", "medium_large": "medium_large", "medium/large": "medium_large"}
SIZE_NAMES = {"medium_large": "medium and large companies", "small": "small companies", "micro": "micro companies", "dormant": "dormant companies",
              "unknown": "companies of unknown size"}
SWITCHES = ("charity_register", "status_only", "ch_number_only", "register_listed")
KEEP_KINDS = ("name_word", "register_listed")
# The registers (DataSource ids) that list businesses which are not companies. Charity registers are not here: the charity rule decides those.
LISTING_REGISTERS = ("ds_ico", "ds_food_hygiene", "ds_cqc", "ds_nhs_ods")
COMPANY_ENDING = r"\m(ltd|limited|plc|llp)\.?\s*$"  # Postgres word: \m starts a word there
COMPANY_ENDING_PY = r"\b(ltd|limited|plc|llp)\.?\s*$"  # the same words for Python, which has no \m
MAX_RULES = 500
MAX_VALUE = 80
STATUS = "Active"
CH_NUMBER = "^[A-Z0-9]{8}$"

KIND_LABELS = {
    "sic": "Industry (SIC code)", "company_type": "Company type", "name_word": "Word in the name", "category": "Category",
    "postcode": "Postcode district", "company_number": "One company", "charity_register": "Register check",
    "status_only": "Register check", "ch_number_only": "Register check", "register_listed": "Register check", "size_band": "Company size",
}
# The register writes one company type many ways ("PRI/LTD BY GUAR/NSC (Private, limited by guarantee...)", "Registered charity"): a rule for the
# plain type also leaves out these spellings.
TYPE_LIKE = {"public limited company": ("public limited%", "plc%"),
             "private limited company by guarantee": ("%guarantee%", "%by guar%", "%/lbg/%"),
             "charitable incorporated organisation": ("%charitable incorporated%", "registered charity"),
             "community interest company": ("%community interest%",)}

# What the register calls a company type, lower case (the rule matches the whole type exactly).
KNOWN_TYPES = ("charitable incorporated organisation", "scottish charitable incorporated organisation", "registered society", "royal charter company",
               "other company type", "private limited company", "public limited company", "limited liability partnership", "private unlimited company",
               "limited partnership", "scottish partnership", "community interest company", "industrial and provident society",
               "private limited company by guarantee", "private limited company by shares")

_SWITCH_PHRASES = {
    "charity register": "charity_register", "charities register": "charity_register", "on the charity register": "charity_register",
    "charity commission register": "charity_register", "charities on the register": "charity_register",
    "active companies only": "status_only", "active only": "status_only", "active companies": "status_only", "status active": "status_only",
    "companies house only": "ch_number_only", "companies house companies only": "ch_number_only", "registered companies only": "ch_number_only",
    "companies house companies": "ch_number_only",
}
# Typed with or without "keep:" (it is only ever a keep rule).
_KEEP_SWITCH_PHRASES = {
    "sole traders": "register_listed", "sole traders on a register": "register_listed", "sole traders on an official register": "register_listed",
    "registered sole traders": "register_listed", "businesses on an official register": "register_listed",
}
_SIC = re.compile(r"\d{2,5}")
_COMPANY_NO = re.compile(r"[A-Za-z]{0,2}\d{6,8}")
_POSTCODE = re.compile(r"[A-Z]{1,2}\d[A-Z\d]?(?: \d[A-Z]{0,2})?")
_WORD = re.compile(r"[A-Za-z0-9][A-Za-z0-9 &'.\-*]*")
_KEEP = re.compile(r"^keep\s*:\s*(.+)$", re.I)


def _squash(text_: Any) -> str:
    return re.sub(r"\s+", " ", str(text_ or "")).strip()


def _alnum(text_: str) -> int:
    return len(re.sub(r"[^0-9A-Za-z]", "", text_))


def clean_value(kind: str, value: Any, mode: str = "exclude") -> str:
    """The stored form of a rule's value; raises ValueError with a sentence the admin can read."""
    if kind not in KINDS:
        raise ValueError("That kind of rule is not known.")
    if mode not in ("exclude", "keep"):
        raise ValueError("A rule either leaves out or keeps.")
    if mode == "keep" and kind not in KEEP_KINDS:
        raise ValueError("Only a word in the name or sole traders on a register can be a keep rule.")
    if kind == "register_listed" and mode != "keep":
        raise ValueError("Sole traders on a register can only be kept.")
    v = _squash(value)
    if kind in SWITCHES:
        return ""
    if not v:
        raise ValueError("Type a value for the rule.")
    if len(v) > MAX_VALUE:
        raise ValueError(f"Keep it under {MAX_VALUE} characters: {v[:30]}...")
    if kind == "sic":
        if not _SIC.fullmatch(v):
            raise ValueError(f"A SIC code is 2 to 5 digits: {v}")
        return v
    if kind == "company_type":
        return v.lower()
    if kind == "size_band":
        band = SIZE_WORDS.get(v.lower(), v.lower().replace(" ", "_"))
        if band not in SIZE_BANDS:
            raise ValueError(f"A company size is one of: large, small, micro, dormant, unknown. Not: {v}")
        return band
    if kind == "postcode":
        v = v.upper()
        if not _POSTCODE.fullmatch(v):
            raise ValueError(f"Use a postcode district such as BN9 or SW1A: {v}")
        return v
    if kind == "company_number":
        from app.services import tenant_policy as TP

        n = TP.normalize_company_number(v)
        if not n:
            raise ValueError(f"A company number has 8 characters, such as 01234567 or SC123456: {v}")
        return n
    if kind == "category":
        from app.services import exclusion_categories as XC

        if XC.key(v) not in XC.CATEGORIES:
            raise ValueError(f"That is not a known category: {v}")
        return v
    if not _WORD.fullmatch(v) or _alnum(v) < 2:  # name_word
        raise ValueError(f"Use letters and numbers, at least two: {v}")
    return v.lower()


def parse_items(items: Iterable[Any]) -> Tuple[List[Dict[str, str]], List[Dict[str, str]]]:
    """What an admin typed or pasted -> ([{kind, value, mode}], [{item, reason}]). Each item is sorted by what it looks like:
    "charity register", "active companies only" and "companies house only" are the switches; a register company type, a known category,
    a number of 2 to 5 digits (SIC), a company number, a postcode district, else a word in the name. "keep: driving school" is a keep rule."""
    from app.services import exclusion_categories as XC

    rules: List[Dict[str, str]] = []
    rejected: List[Dict[str, str]] = []
    seen = set()
    for raw in items:
        t = _squash(raw)
        if not t:
            continue
        mode, body = "exclude", t
        m = _KEEP.match(t)
        if m:
            mode, body = "keep", _squash(m.group(1))
        low = body.lower()
        kind = None
        if low in _KEEP_SWITCH_PHRASES:
            mode, kind = "keep", _KEEP_SWITCH_PHRASES[low]
        elif mode == "keep":
            kind = "name_word"
        elif low in _SWITCH_PHRASES:
            kind = _SWITCH_PHRASES[low]
        elif low in SIZE_WORDS or low.replace(" ", "_") in SIZE_BANDS:
            kind = "size_band"
        elif low in KNOWN_TYPES:
            kind = "company_type"
        elif XC.key(body) in XC.CATEGORIES:
            kind = "category"
        elif _SIC.fullmatch(body):
            kind = "sic"
        elif _COMPANY_NO.fullmatch(body.replace(" ", "")):
            kind = "company_number"
        elif _POSTCODE.fullmatch(body.upper()):
            kind = "postcode"
        else:
            kind = "name_word"
        try:
            value = clean_value(kind, body, mode)
        except ValueError as err:
            rejected.append({"item": t[:MAX_VALUE], "reason": str(err)})
            continue
        key = (kind, value, mode)
        if key not in seen:
            seen.add(key)
            rules.append({"kind": kind, "value": value, "mode": mode})
    return rules, rejected


def meaning(kind: str, value: str, mode: str = "exclude") -> str:
    """One plain sentence for a rule row."""
    if kind == "sic":
        return f"Leaves out companies with a SIC code starting {value}" if len(value) < 5 else f"Leaves out companies with SIC code {value}"
    if kind == "company_type":
        return f"Leaves out the company type: {value}"
    if kind == "size_band":
        return f"Leaves out {SIZE_NAMES.get(value, value)}"
    if kind == "name_word" and mode == "keep":
        return f'Keeps names with "{value}", even when a word above matches'
    if kind == "name_word":
        return f'Leaves out names with "{value[:-1]}" and any ending' if value.endswith("*") else f'Leaves out names with the word "{value}"'
    if kind == "category":
        return f'Leaves out the category "{value}"'
    if kind == "postcode":
        return f"Leaves out the postcode district {value}"
    if kind == "company_number":
        return f"Leaves out company {value}"
    if kind == "charity_register":
        return "Leaves out charities: on the Charity Commission register, a charity company type or a charity number"
    if kind == "status_only":
        return "Keeps only companies whose status is Active"
    if kind == "ch_number_only":
        return "Keeps only Companies House companies (an 8-character company number)"
    if kind == "register_listed":
        return ("Keeps sole traders and other businesses with no company number when an official register lists them (ICO fee payers, "
                "food hygiene ratings, CQC, NHS), even with Companies House companies only on. A name ending Ltd, Limited, PLC or LLP is a "
                "company, so it still needs Companies House")
    return ""


HEALTH_VERSION = 2  # change it when the health reading below changes, so cached pages and counts are made again

# A business the register lists with a service type but no SIC code (CQC, NHS rows) is health when one of its service types starts like this.
# Matched at the start of each `|`-separated type, never inside a company name, so "Manufacture of medical and dental instruments" stays in.
# Only what the 86xxx codes in the organisation's list describe: hospitals, GP and dental practices, medical nursing homes and other human health
# activity. Nothing the list does not already name (pharmacies, opticians and 87xxx care homes are not in it, so they are not touched).
HEALTH_TYPES = ("doctors?/gps?", "gp practi", "general practi", "dentists?", "dental (practice|care|surgery|clinic)", "clinics?\\y", "hospitals?\\y",
                "mobile doctors?", "medical (centre|center|practice|clinic|nursing)", "surgery\\y", "physiotherap", "chiropract", "osteopath", "podiatr",
                "ambulance", "diagnostic (centre|center|imaging|service)", "nursing homes?", "hospice", "urgent care", "walk-in (centre|center)")
PHARMACY = r"(^|\|)\s*pharmac"  # the NHS register also lists pharmacies: 86xxx does not cover them, so they are not left out


def health_on(rules: List[Dict[str, Any]]) -> bool:
    """True when the organisation excludes health: any enabled SIC rule for a 86xxx code (or the whole 86 division). Health is then left out
    for rows that carry no SIC code as well (NHS and CQC register rows), which a SIC rule alone can never judge."""
    return any(r["mode"] == "exclude" and r["kind"] == "sic" and str(r["value"]).startswith("86") for r in rules or [])


def health_condition():
    """SQL that is true for a row that is NOT health. Care homes and homecare agencies are not health: they stay."""
    from sqlalchemy import and_ as _and, or_ as _or

    B = BusinessRecord
    industry = func.coalesce(B.industry, "")
    nhs = _and(func.coalesce(cast(B.sources, String), "").like('%"ds_nhs_ods"%'), ~industry.op("~*")(PHARMACY))
    kinds = industry.op("~*")(r"(^|\|)\s*(" + "|".join(HEALTH_TYPES) + ")")
    return ~func.coalesce(_or(nhs, kinds), False)


def signature(rules: List[Dict[str, Any]]) -> str:
    """A short digest of the enabled rules, so a cache key changes when any rule does, on every server."""
    basis = sorted((r["kind"], r["value"], r["mode"]) for r in rules)
    if health_on(rules):
        basis.append(("health", str(HEALTH_VERSION), "exclude"))
    return hashlib.sha1(json.dumps(basis).encode()).hexdigest()[:12]


def _fragment(word: str) -> str:
    """A Postgres regex piece for one name word: escaped, spaces literal, a trailing * meaning any letters."""
    return re.escape(_squash(word).lower()).replace(r"\*", "[a-z]*")


def conditions(rules: List[Dict[str, Any]]) -> list:
    """The SQL that leaves out what the enabled rules say. [] for no rules. Every value is escaped; many rules become a few regexes."""
    from app.services import business_records as BR

    B = BusinessRecord
    if not rules:
        return []
    ex = [r for r in rules if r["mode"] == "exclude"]
    keeps = [r["value"] for r in rules if r["mode"] == "keep" and r["kind"] == "name_word"]
    listed = any(r["kind"] == "register_listed" and r["mode"] == "keep" for r in rules)
    of = lambda *kinds: [r["value"] for r in ex if r["kind"] in kinds]  # noqa: E731
    conds: list = []
    live = func.coalesce(B.live_state, "") == "live"  # several separate signs it is operating now: counts as Active and as registered
    if any(r["kind"] == "status_only" for r in ex):
        conds.append(or_(func.btrim(B.status) == STATUS, live))
    if any(r["kind"] == "ch_number_only" for r in ex):
        ch = func.coalesce(B.registration_number, "").op("~")(CH_NUMBER)
        if listed:  # not a name that ends like a company's: a company we cannot find on Companies House is not a sole trader
            src = func.coalesce(cast(B.sources, String), "")
            ch = or_(ch, and_(~func.coalesce(B.name, "").op("~*")(COMPANY_ENDING), or_(*[src.like(f'%"{sid}"%') for sid in LISTING_REGISTERS])))
        conds.append(or_(ch, live))
    types = of("company_type")
    if types:
        cat = func.lower(func.btrim(func.coalesce(B.company_category, "")))
        likes = [pat for t in types for pat in TYPE_LIKE.get(t, ())]
        conds.append(~or_(cat.in_(types), *[cat.like(pat) for pat in likes]))
    bands = of("size_band")
    if bands:  # a company with no recorded size is not judged by a size rule
        conds.append(func.coalesce(B.size_band, "").notin_(bands))
    if any(r["kind"] == "charity_register" for r in ex):
        conds.append(~BR._charity())  # the register type says charity, a charity number (CC-...), or the Charity Commission register lists it
    keep_rx = "(" + "|".join(_fragment(w) for w in keeps) + ")" if keeps else None
    words = of("name_word")
    if words:
        rx = r"\m(" + "|".join(_fragment(w) for w in words) + r")\M"
        conds.append(or_(~B.name.op("~*")(rx), B.name.op("~*")(keep_rx)) if keep_rx else ~B.name.op("~*")(rx))
    typed = of("sic", "postcode", "company_number", "category")
    if typed:
        conds += BR._exclusion_items(typed, keep_rx=keep_rx)
    if health_on(rules):
        conds.append(health_condition())
    return conds


def record_reasons(rec: Any, rules: List[Dict[str, Any]]) -> List[Tuple[str, str]]:
    """Why these rules leave this register record out, as [(rule kind, plain words)]. Empty when none does. The search itself is decided in SQL
    (`conditions`); this only explains it, so a person can read why a saved company is marked Excluded."""
    out: List[Tuple[str, str]] = []
    if not rules or rec is None:
        return out
    ex = [r for r in rules if r.get("mode") == "exclude"]
    live = (getattr(rec, "live_state", "") or "") == "live"
    status = (getattr(rec, "status", "") or "").strip()
    number = (getattr(rec, "registration_number", "") or "").strip()
    name = getattr(rec, "name", "") or ""
    raw = getattr(rec, "sources", "") or ""
    sources = raw if isinstance(raw, str) else json.dumps(raw)  # the SQL side reads the JSON text, so this reads the same text
    if any(r["kind"] == "status_only" for r in ex) and status != STATUS and not live:
        out.append(("status_only", "its register record has no Active status" if not status else f"its register status is {status}, not Active"))
    if any(r["kind"] == "ch_number_only" for r in ex) and not live and not re.match(CH_NUMBER, number):
        listed = any(r["kind"] == "register_listed" and r["mode"] == "keep" for r in rules)
        kept = listed and not re.search(COMPANY_ENDING_PY, name, re.I) and any(f'"{sid}"' in sources for sid in LISTING_REGISTERS)
        if not kept:
            out.append(("ch_number_only", "it has no Companies House number"))
    types = {str(r["value"]).lower() for r in ex if r["kind"] == "company_type"}
    category = (getattr(rec, "company_category", "") or "").strip().lower()
    if category and (category in types or any(re.fullmatch(p.replace("%", ".*"), category) for t in types for p in TYPE_LIKE.get(t, ()))):
        out.append(("company_type", f"its company type is {category}"))
    band = (getattr(rec, "size_band", "") or "").strip()
    if band and any(r["kind"] == "size_band" and r["value"] == band for r in ex):
        out.append(("size_band", f"it is one of the {SIZE_NAMES.get(band, band)}"))
    if any(r["kind"] == "charity_register" for r in ex) and ('"ds_charity_commission"' in sources or "charit" in category or number.upper().startswith("CC-")):
        out.append(("charity_register", "it is on the charity register"))
    keeps = [str(r["value"]) for r in rules if r.get("mode") == "keep" and r["kind"] == "name_word"]
    kept_name = bool(keeps) and re.search(r"\b(" + "|".join(_fragment(w) for w in keeps) + r")\b", name.lower()) is not None
    if not kept_name:
        for r in ex:
            if r["kind"] == "name_word" and re.search(r"\b(" + _fragment(str(r["value"])) + r")\b", name.lower()):
                out.append(("name_word", f'"{str(r["value"]).rstrip("*")}" is in its name'))
                break
    sic = getattr(rec, "sic_codes", "") or ""
    for r in ex:
        if r["kind"] == "sic" and re.search(r"\|" + re.escape(str(r["value"])) + r"[0-9]*\|", sic):
            out.append(("sic", f"it is in an industry you leave out ({r['value']})"))
            break
    return out


EXCLUDED_PREFIX = "Left out by your exclusion rules: "


async def excluded_reasons(db, accounts: List[Any]) -> Dict[str, str]:
    """For saved companies whose register record the rules leave out: {saved company id: the reason in words}. Nothing is hidden because of it;
    the screens show the company with this as its Excluded tag, and sending to it is still held."""
    from sqlalchemy import select

    from app.services import tenant_policy as TP

    rows = [a for a in accounts or [] if getattr(a, "business_record_id", None)]
    if not rows or not await _rules_on(db):
        return {}
    ids = list(dict.fromkeys(a.business_record_id for a in rows))
    left = await excluded_record_ids(db, ids)
    if not left:
        return {}
    rules = (await TP.org_effective(db)).org_rules
    recs = {b.id: b for b in (await db.execute(select(BusinessRecord).where(BusinessRecord.id.in_(list(left))))).scalars().all()}
    out: Dict[str, str] = {}
    for a in rows:
        if a.business_record_id in left:
            why = [text for _, text in record_reasons(recs.get(a.business_record_id), rules)]
            out[a.id] = EXCLUDED_PREFIX + (", ".join(why) if why else "its register record does not meet them")
    return out


async def count_where(db, where, seconds: int = 8) -> Optional[int]:
    """How many companies match, or None when it takes longer than `seconds`. Not remembered anywhere (a preview of unsaved rules)."""
    from sqlalchemy import select, text

    try:
        async with db.begin_nested():
            if db.get_bind().dialect.name == "postgresql":
                await db.execute(text(f"SET LOCAL statement_timeout = '{int(seconds)}s'"))
            return int((await db.execute(select(func.count()).select_from(BusinessRecord).where(where))).scalar() or 0)
    except Exception as err:
        if "statement timeout" in str(err).lower():
            return None
        raise


async def excluded_record_ids(db, record_ids: List[str]) -> set:
    """Which of these company records the organisation's enabled rules leave out. Used where a saved company is already in hand (an export, a
    journey step), so a rule applies there as it does in a search. A record a rule cannot judge (a missing name or status the rule needs) counts as
    left out, exactly as in a search. Empty when the organisation has no rules."""
    from sqlalchemy import and_, select

    from app.services import tenant_policy as TP

    ids = [i for i in dict.fromkeys(record_ids or []) if i]
    if not ids:
        return set()
    rules = (await TP.org_effective(db)).org_rules
    conds = conditions(rules) if rules else []
    if not conds:
        return set()
    out: set = set()
    for i in range(0, len(ids), 5000):
        chunk = ids[i:i + 5000]
        rows = await db.execute(select(BusinessRecord.id).where(BusinessRecord.id.in_(chunk), ~func.coalesce(and_(*conds), False)))
        out.update(r[0] for r in rows.all())
    return out


# -- the same list, asked from the places that only know a phone number, an email address or a saved company ---------------------------------
async def _rules_on(db) -> bool:
    from app.services import tenant_policy as TP

    return bool((await TP.org_effective(db)).org_rules)


async def accounts_excluded(db, account_ids: List[str]) -> set:
    """Which of these saved companies sit on a register record the organisation's exclusion list leaves out (ids of the saved companies)."""
    from sqlalchemy import select

    from app.models.models import LeadAccount

    ids = [i for i in dict.fromkeys(account_ids or []) if i]
    if not ids or not await _rules_on(db):
        return set()
    rec_of = {a: r for a, r in (await db.execute(select(LeadAccount.id, LeadAccount.business_record_id).where(LeadAccount.id.in_(ids[:2000]), LeadAccount.business_record_id.isnot(None)))).all()}
    left = await excluded_record_ids(db, list(set(rec_of.values()))) if rec_of else set()
    return {a for a, r in rec_of.items() if r in left}


async def number_excluded(db, number: str) -> bool:
    """True when a saved company with this phone number is one the exclusion list leaves out (the one gate every call goes through)."""
    import re as _re

    from sqlalchemy import select

    from app.models.models import LeadAccount

    digits = _re.sub(r"\D", "", str(number or ""))
    if len(digits) < 7 or not await _rules_on(db):
        return False
    tail = digits[-10:]
    last10 = func.right(func.regexp_replace(func.coalesce(LeadAccount.phone, ""), r"\D", "", "g"), 10)
    ids = list((await db.execute(select(LeadAccount.id).where(last10 == tail, LeadAccount.business_record_id.isnot(None)).limit(20))).scalars().all())
    return bool(ids and await accounts_excluded(db, ids))


async def emails_excluded(db, addresses: List[str]) -> List[str]:
    """The addresses (lower case) that belong to a saved company the exclusion list leaves out."""
    from sqlalchemy import select

    from app.models.models import LeadAccount

    mails = [a for a in dict.fromkeys((str(x or "").strip().lower() for x in addresses or [])) if a]
    if not mails or not await _rules_on(db):
        return []
    rows = (await db.execute(select(LeadAccount.id, func.lower(LeadAccount.email)).where(func.lower(LeadAccount.email).in_(mails), LeadAccount.business_record_id.isnot(None)))).all()
    gone = await accounts_excluded(db, [r[0] for r in rows])
    return sorted({r[1] for r in rows if r[0] in gone})
