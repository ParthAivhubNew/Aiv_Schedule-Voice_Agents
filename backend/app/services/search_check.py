"""D-23: the two checks between a search and the screen.

- `right_rows`: every row is held against the staff limit, place and status that were asked for. One that fails is taken out and logged as a bug.
- `unused`: the parts of the sentence no filter was made from, so the reply can say "I could not use: Langley"."""
from __future__ import annotations

import logging
import re
import time
from typing import Any, Dict, Iterable, List, Optional, Tuple

from sqlalchemy import select

from app.services import number_limits, search_synonyms
from app.services import places as P

logger = logging.getLogger("search_check")

ACTION = "search_check.rows_removed"
_LOGGED: Dict[str, float] = {}
_LOG_AGAIN = 3600


def _text(value: Any) -> str:
    return str(value or "").strip()


def _in_prefix(postcode: str, prefix: str) -> bool:
    """The same meaning as business_records._postcode_match: SL1 is never SL10."""
    from app.services.business_records import _LETTER_SUBDISTRICTS

    pc, p = postcode.upper(), _text(prefix).upper()
    if not p or not pc.startswith(p):
        return False
    if " " in p or not p[-1].isdigit():
        return True
    after = pc[len(p):len(p) + 1]
    return not after.isdigit() if p in _LETTER_SUBDISTRICTS else after in ("", " ")


class _Row:
    def __init__(self, row: Any):
        from app.services import business_records as BR
        from app.services import trading_places

        use_trading = BR._TRADING_IX[1] is not False
        self.trading = _text(row.trading_postcode) if use_trading else ""
        self.registered = _text(row.postcode)
        self.postcode = self.trading or self.registered
        self.region = P.key(row.region)
        self.town = P.key(trading_places.held(row).get("town")) if self.trading else self.region
        self.address = {P.key(x) for x in _text(row.address).split(",")}
        self.is_company = bool(re.match(BR.CH_NUMBER_RX, row.registration_number or ""))


def _in_town(r: _Row, town: str, districts: Iterable[str]) -> bool:
    if P.key(town) == r.town == r.region:
        return True
    return any((not r.is_company and _in_prefix(r.registered, d)) or (r.trading and _in_prefix(r.trading, d)) for d in districts)


def _in_area(r: _Row, area: str, postcodes: frozenset) -> bool:
    p = P.find(area)
    if p is None:
        return False
    if r.postcode in postcodes if postcodes else any(_in_prefix(r.postcode, s) for s in p.sectors):
        return True
    name = P.key(p.name)
    if p.kind == "borough" and not postcodes:
        return r.region == r.town == name
    districts = {p.district} | {c.split(" ")[0] for c in (postcodes or p.sectors)}
    return not r.trading and (name in r.address or name == r.region) and any(_in_prefix(r.registered, d) for d in districts if d)


async def _looked_up(db: Any, rows: List[_Row]) -> Dict[str, Tuple[str, str]]:
    from app.models.models import PostcodeLookup as PL

    codes = sorted({r.postcode for r in rows if r.postcode})
    return {pc: (_text(la).lower(), _text(county)) for pc, la, county in
            (await db.execute(select(PL.postcode, PL.local_authority, PL.county).where(PL.postcode.in_(codes)))).all()} if codes else {}


async def _wrong_place(db: Any, f: Dict[str, Any], rows: List[_Row]) -> List[bool]:
    from app.services import search_guard as SG

    towns, areas = f.get("towns") or [], f.get("areas") or []
    prefixes, councils = f.get("postcode_prefixes") or [], {_text(x).lower() for x in f.get("local_authorities") or []}
    near = (f.get("near") or {}).get("districts") or []
    in_areas = {a: frozenset((f.get("_area_postcodes") or {}).get(a) or ()) for a in areas}
    county = SG.COUNTY_CODES.get(SG.county_of_prefixes(prefixes), "") if prefixes else ""
    outside = [bool(prefixes) and not any(_in_prefix(r.postcode, p) for p in prefixes) for r in rows]
    ask = [r for r, out in zip(rows, outside) if councils or (county and out)]
    known = await _looked_up(db, ask) if ask else {}
    wrong = []
    for r, out in zip(rows, outside):
        council, its_county = known.get(r.postcode, ("", ""))
        wrong.append(bool(
            ((towns or areas) and not (any(_in_town(r, t, f.get("_town_districts") or []) for t in towns) or any(_in_area(r, a, pcs) for a, pcs in in_areas.items())))
            or (out and not (county and its_county == county))
            or (councils and council not in councils)
            or (near and not any(_in_prefix(r.postcode, d) for d in near))
            or any(P.key(t) == r.town for t in f.get("not_towns") or [])))
    return wrong


def _wrong_staff(row: Any, f: Dict[str, Any]) -> bool:
    lo, hi = f.get("employees_min"), f.get("employees_max")
    if lo is None and hi is None:
        return False
    if row.employees is None:
        return not f.get("include_no_employees")
    return (lo is not None and row.employees < lo) or (hi is not None and row.employees > hi)


async def right_rows(db: Any, f: Dict[str, Any], rows: Iterable[Any]) -> List[Any]:
    """The rows that meet the staff limit, place and status in `f` (normalised filters, with business_records.with_town_districts applied)."""
    rows = list(rows)
    if not rows:
        return rows
    status = _text(f.get("status") or "Active").lower()
    wrong_place = await _wrong_place(db, f, [_Row(r) for r in rows]) if any(
        f.get(k) for k in ("towns", "areas", "postcode_prefixes", "local_authorities", "near", "not_towns")) else [False] * len(rows)
    kept, bad = [], []
    for row, misplaced in zip(rows, wrong_place):
        why = [w for w, hit in (("staff", _wrong_staff(row, f)), ("place", misplaced), ("status", status != "any" and _text(row.status).lower() != status)) if hit]
        if why:
            bad.append({"id": row.id, "number": row.registration_number or "", "broke": why, "staff": row.employees, "postcode": row.trading_postcode or row.postcode or "",
                        "status": row.status or ""})
        else:
            kept.append(row)
    if bad:
        await _log(f, bad)
    return kept


async def _log(f: Dict[str, Any], bad: List[Dict[str, Any]]) -> None:
    from app.database import AsyncSessionLocal
    from app.services import audit

    asked = {k: v for k, v in f.items() if not k.startswith("_") and v not in (None, "", [], {})}
    logger.error(f"[search_check] BUG: {len(bad)} rows broke the search {asked} and were taken out: {bad[:10]}")
    key = repr(sorted(asked.items(), key=lambda x: x[0])) + repr(sorted(b["id"] for b in bad))
    now = time.monotonic()
    if now - _LOGGED.get(key, -1e9) < _LOG_AGAIN:
        return
    if len(_LOGGED) > 500:
        _LOGGED.clear()
    _LOGGED[key] = now
    try:
        async with AsyncSessionLocal() as own:  # its own session: a commit on the search's would end its time limits
            await audit.record(own, ACTION, target=f"{len(bad)} rows", detail={"filters": asked, "rows": bad[:20]})
            await own.commit()
    except Exception as err:
        logger.warning(f"[search_check] not written to the audit log: {err}")


_EVERYWHERE = frozenset({"uk", "united kingdom", "great britain", "britain", "gb"})
_WITHIN = re.compile(r"\b(?:within|inside)\s+(?:an?\s+)?\d+(?:\.\d+)?[\s-]*(?:miles?|km|kilomet(?:re|er)s?)\b(?:\s+(?:radius\s+)?(?:of|from|around)\s+(?:the\s+)?)?", re.I)
_NEAR = re.compile(r"\bnear(?:\s+to)?\s+(?:the\s+)?(?=[a-z])", re.I)
_OUTSIDE = re.compile(r"\b(?:not|except|excluding|exclude|apart\s+from|other\s+than|leave\s+out|leaving\s+out|outside)\s+(?:for\s+)?(?:in\s+|from\s+|based\s+in\s+)?(?=[a-z])", re.I)
_ASKS = r"(?:with|has|have|having)\b(?!\s+(?:no|not)\b)[^.;,]{0,40}?\b"
_LACKS = r"\b(?:no|without|missing|don'?t\s+have|do\s+not\s+have|doesn'?t\s+have)\s+(?:an?\s+|any\s+)?"
_CONTACTS = (
    ("phone number", r"(?:phones?|telephone|mobile|landline)\b", ("has_phone", "has_email_or_phone", "tps_status", "tps_checked")),
    ("email", r"e-?mails?\b", ("has_email", "has_email_or_phone")),
    ("website", r"web\s?sites?\b", ("has_website", "site")),
)
_TRADE_KEYS = ("sector", "keyword", "sic_codes", "industry_types", "company_types", "name_contains", "record_sources", "site")
_SIZE = re.compile(r"\b(?:small(?:er)?|micro|medium(?:[\s-]sized?)?|large(?:r)?|big(?:ger)?)\b(?=(?:[\s,]+(?:and|or|to|medium|small|micro|sized?)){0,3}[\s,]+(?:\w+\s+)?"
                   r"(?:business(?:es)?|compan(?:y|ies)|firms?|employers?|enterprises?)\b)|\bsmes?\b", re.I)
# Each: the words, and the filters any one of which means they were used.
_STATED = (
    (re.compile(r"\b(?:(?:older|younger|newer|more|less)\s+than|over|under|at\s+least)\s+\d+\s+years?(?:\s+old)?\b|\b\d+\+?\s+years?\s+old\b|"
                r"\b(?:founded|formed|started|incorporated|established|registered)\s+(?:in|since|after|before)\s+(?:the\s+)?(?:last\s+\d+\s+years?|(?:19|20)\d\d)\b", re.I),
     ("min_age_years", "max_age_years", "new_company_days", "signals")),
    (re.compile(r"\bstart-?ups?\b", re.I), ("max_age_years", "new_company_days", "signals")),
    (re.compile(r"\b(?:sole\s+traders?|self[\s-]employed)\b", re.I), ("legal_form",)),
    (re.compile(r"\b(?:llps?|plcs?)\b", re.I), ("company_category", "company_types", "not_company_category")),
    (re.compile(r"\bcharit(?:y|ies)\b", re.I), ("company_types", "company_category", "record_sources", "exclude_charities", "not_keyword", "not_company_category", "exclude_items",
                                                "sector", "keyword", "include_non_business")),
    (re.compile(r"\b(?:family|women|woman|female|minority|black|veteran|employee)[\s-](?:run|owned|led)\b|\bindependent(?:ly[\s-]owned)?\b|\baward[\s-]winning\b|"
                r"\b(?:fast[\s-])?growing\b|\bprofitable\b|\beco[\s-]friendly\b|\b(?:[45]|four|five)[\s-]star\b", re.I), ("name_contains",)),
)
_CLOSED = re.compile(r"\b(?:dissolved|closed(?:\s+down)?|struck\s+off|in\s+liquidation|liquidated|in\s+administration)\b", re.I)
_FILLER = frozenset("a an the and or but in on at to of for from by with without that who which are is be have has having do does me my our us we i you please find show get give list search look "
                    "looking need want like some any all only also just more most then their them they it its this these those can could would should there here about than "
                    "business businesses company companies firm firms organisation organisations trader traders shop shops people staff employee employees number numbers "
                    "based located area areas town city near around within contact contacts details lead leads "
                    "how what where when which why many much send tell call sort order rank save add export compare count check then next first new now ones each both same other others rest".split())


def _match_name(message: str, at: int) -> str:
    from app.services import place_reader as PR

    return message[at:PR._match_at(message, at)]


def _expanded(message: str, f: Dict[str, Any], typed: set) -> bool:
    """A place filter the person did not type: the AI's reading of a wider place ("the North West" as its towns)."""
    from app.services.search_guard import COUNTIES

    county = {a for c in COUNTIES if c in typed for a in COUNTIES[c]}
    low = re.sub(r"\s+", "", message.lower())
    return (any(P.key(t) not in typed for k in ("towns", "local_authorities") for t in f.get(k) or [])
            or any(p.upper() not in county and re.sub(r"\s+", "", p.lower()) not in low for p in f.get("postcode_prefixes") or []))


def _places(message: str, f: Dict[str, Any]) -> Tuple[List[str], set]:
    """(places the search left out, words of the places it used)."""
    from app.services import place_reader as PR
    from app.services.search_guard import COUNTIES

    near = f.get("near") or {}
    parts = [x for a in f.get("areas") or [] for x in a.split(",")]
    sent = [_text(x) for x in [*(f.get("towns") or []), *(f.get("local_authorities") or []), *parts, near.get("postcode")] if _text(x)]
    have = {P.key(x) for x in sent} | {P.key(x) for x in f.get("not_towns") or []}
    codes = {re.sub(r"\s+", "", p.upper()) for p in [*(f.get("postcode_prefixes") or []), *(near.get("districts") or [])]}
    trade = {w for k in ("sector", "keyword", "name_contains") for t in ([f[k]] if isinstance(f.get(k), str) else f.get(k) or []) for w in P.key(t).split()}
    trade |= {w for g in search_synonyms.groups_in(message) for t in search_synonyms.GROUPS[g][0] for w in P.key(t).split()}
    every = PR._find(message, sent)
    expanded = _expanded(message, f, {P.key(n.text) for n in every})

    def held(n: Any) -> bool:
        k = P.key(n.text)
        if k in have or k in _EVERYWHERE:
            return True
        if PR._DISTRICT.fullmatch(n.text):
            code = re.sub(r"\s+", "", n.text.upper())
            return any(c.startswith(code) for c in codes)
        return bool(k in COUNTIES and set(COUNTIES[k]) <= codes) or (P.is_wider(n.text) and expanded)

    def meant(n: Any) -> bool:
        words = set(P.key(n.text).split())
        if words & trade or not words - _FILLER:
            return False
        if n.trusted or n.text[:1].isupper():
            return True
        return any(p.kind in ("city", "town", "borough", "area") for p in P.choices(n.text))

    used = [n for n in every if held(n)]
    used += [n for n in every if n not in used and any(PR._where(m, every) is n for m in used)]
    left = [n.text for n in every if n not in used and meant(n)]
    for m in _WITHIN.finditer(message):
        if not near:
            left.append((m.group(0) + _match_name(message, m.end())).strip())
    for m in _NEAR.finditer(message):
        name = _match_name(message, m.end())
        if name and not near and P.key(name) not in have and re.sub(r"\s+", "", name.upper()) not in codes:
            left.append(m.group(0) + name)
    gone = {P.key(x) for k in ("not_towns", "not_keyword", "exclude_items") for x in f.get(k) or []}
    for m in _OUTSIDE.finditer(message):
        name = _match_name(message, m.end())
        if name and P.key(name) not in gone and not set(P.key(name).split()) & trade and (name[:1].isupper() or P.is_town(name)):
            left.append(m.group(0) + name)
    seen = [(n.start, n.end) for n in every]
    for m in re.finditer(r"(?<=[\s,(])[A-Z][a-z]", message):  # "dentists Leeds": a town named without "in"
        name = _match_name(message, m.start())
        k = P.key(name)
        if (name and P.is_town(name) and k not in have and k not in gone and not set(k.split()) & trade and not any(a <= m.start() < b for a, b in seen)
                and not any(k in P.key(x) for x in left)):
            left.append(name)
    return left, {w for n in used for w in P.key(n.text).split()}


def _staff(message: str, f: Dict[str, Any]) -> List[str]:
    picked = number_limits.answered(message)
    read = number_limits.staff(message)
    if picked is None and read.kind != "limit":
        return []
    lo, hi = picked or (read.lo, read.hi)
    if (lo is None or f.get("employees_min") == lo) and (hi is None or f.get("employees_max") == hi):
        return []
    return [f"{number_limits.words(lo, hi)} employees"]


def _trades(message: str, f: Dict[str, Any]) -> List[str]:
    from app.services.search_guard import _CUE

    codes = {str(c) for c in f.get("sic_codes") or []}
    typed = " ".join(str(w).lower() for k in _TRADE_KEYS if k != "sic_codes" for w in ([f[k]] if isinstance(f.get(k), str) else f.get(k) or []))
    low, left = message.lower(), []
    for g in search_synonyms.groups_in(message):
        words, sics = search_synonyms.GROUPS[g]
        said = [w for w in sorted(words, key=len, reverse=True) if re.search(rf"\b{re.escape(w)}\b", low)]
        if not said or any(re.search(rf"\b{_CUE}\s+(?:\w+\s+){{0,2}}{re.escape(w)}\b", low) for w in said):
            continue
        if not codes & set(sics) and not any(w in typed for w in words) and not any(f.get(k) for k in ("site", "record_sources", "industry_types", "company_types", "name_contains")):
            left.append(said[0])
    return left


def _named_conditions(message: str, f: Dict[str, Any]) -> List[str]:
    from app.services.search_guard import _DROP_CONTACT

    left: List[str] = []
    trade = {w for k in ("sector", "keyword") for t in f.get(k) or [] for w in P.key(t).split()}
    for label, words, keys in _CONTACTS:
        if _DROP_CONTACT.search(message.lower()):
            break
        if re.search(_LACKS + words, message, re.I):
            left.append("no " + label)
        elif re.search(r"\b" + _ASKS + words, message, re.I) and not any(f.get(k) for k in keys):
            left.append("with " + ("an " if label[0] == "e" else "a ") + label)
    size = _SIZE.search(message)
    if size and not f.get("size_bands") and f.get("employees_min") is None and f.get("employees_max") is None:
        left.append(size.group(0))
    for rx, keys in _STATED:
        m = rx.search(message)
        if m and not set(P.key(m.group(0)).split()) <= trade and not any(f.get(k) not in (None, "", [], False) for k in keys):
            left.append(m.group(0))
    closed = _CLOSED.search(message)
    if closed and _text(f.get("status") or "Active").lower() == "active" and not re.search(r"\b(?:not|no|exclud\w+|without|leave\s+out|ignore)\b[^.;]{0,30}$", message[:closed.start()], re.I):
        left.append(closed.group(0))
    return left


def _from_ai(message: str, f: Dict[str, Any], said: Iterable[Any], place_words: set) -> List[str]:
    """What the AI says it could not use, kept only when the person typed exactly that and no filter covers it."""
    from app.services import lead_filters

    codes = f.get("sic_codes") or []
    shown = " ".join([*lead_filters.describe(f), *search_synonyms.words_for(codes), *(w for g in search_synonyms.groups_in(message) for w in search_synonyms.GROUPS[g][0])])
    covered = {w[:5] for w in P.key(shown).split()} | {w[:5] for w in place_words}
    left = []
    for phrase in said or []:
        phrase = " ".join(_text(phrase).split())
        words = [w for w in P.key(phrase).split() if w not in _FILLER]
        if not words or len(phrase) > 60 or not re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", " ".join(message.split()), re.I):
            continue
        if all(w[:5] in covered for w in words) or (number_limits.staff(phrase).kind != "none" and (f.get("employees_min") is not None or f.get("employees_max") is not None)):
            continue
        left.append(phrase)
    return left


def unused(message: str, filters: Optional[Dict[str, Any]], said: Iterable[Any] = ()) -> List[str]:
    """The conditions in the sentence that no filter was made from, in the person's own words."""
    text, f = _text(message), filters or {}
    if not text:
        return []
    places, place_words = _places(text, f)
    left = places + _staff(text, f) + _trades(text, f) + _named_conditions(text, f)
    left += _from_ai(text, f, said, place_words)
    out: List[str] = []
    for x in left:
        if not any(P.key(x) in P.key(o) or P.key(o) in P.key(x) for o in out):
            out.append(" ".join(x.split()))
    return out[:6]


def unused_line(left: Iterable[str]) -> str:
    left = list(left or [])
    return f"I could not use: {', '.join(left)}." if left else ""
