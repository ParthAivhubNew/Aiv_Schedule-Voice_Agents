"""D-20: where a company works, as opposed to where it is registered. The Care Quality Commission and Food Hygiene registers and the company's own
website say where it trades; the registered office is used only when none of them does, and is marked when it looks like somebody else's address."""
from __future__ import annotations

import logging
import re
import time
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional, Tuple

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.services import places

logger = logging.getLogger("trading_places")

NOTE = "Registered office, may not be where they trade"
SOURCES = {"ds_cqc": "the CQC register", "ds_food_hygiene": "the Food Hygiene register", "website": "the company's own website"}
REGISTERS = ("ds_cqc", "ds_food_hygiene")
# A canteen on the food register does not make a bank a Swindon business: that register speaks for food, shop, hotel, care, school and leisure trades only.
FOOD_TRADES = ("01", "03", "10", "11", "463", "47", "55", "56", "85", "86", "87", "88", "93")
SHARED_FROM = 10

FULL_POSTCODE = re.compile(r"^[A-Z]{1,2}[0-9][A-Z0-9]? [0-9][A-Z]{2}$")
_POSTCODE = re.compile(r"\b([A-Z]{1,2}[0-9][A-Z0-9]?)\s?([0-9][A-Z]{2})\b")
_CARE_OF = re.compile(r"(?:^|[\s,(])c\s?[/\\]\s?o\b|\bcare of\b", re.I)
_AGENT = re.compile(r"\b(?:accountants?|accountancy|accounting|book-?keep(?:ers?|ing)|tax\s?assist|tax advis[eo]rs?|solicitors?|company (?:formations?|secretar\w+)|"
                    r"formations? (?:ltd|limited|house|agents?)|registrars|virtual office|registered office service)\b", re.I)
_COMPANY_LINE = re.compile(r"\b(?:ltd|limited|llp|plc)\.?$", re.I)
_REGULATORS = {"SK9 5AF"}  # the ICO, quoted in every privacy notice


SHARED_WHY = f"{SHARED_FROM} or more companies are registered at this address"
_SHARED: Dict[Tuple[str, str], Tuple[float, bool]] = {}
_SHARED_TTL = 24 * 3600
_RETRY_AFTER = 600


def _key(postcode: Any, address: Any) -> Tuple[str, str]:
    return str(postcode or ""), str(address or "").strip().lower()


def held(biz: Any) -> Dict[str, Any]:
    """The trading address stored on a company, {} when there is none."""
    t = (biz.raw_data or {}).get("trading_address") if isinstance(biz.raw_data, dict) else None
    if isinstance(t, dict) and (t.get("postcode") or t.get("address")):
        return t
    return {"postcode": biz.trading_postcode} if biz.trading_postcode else {}


def service_reason(biz: Any) -> str:
    """Why a registered office looks like somebody else's address, "" when nothing says so."""
    from app.services.business_records import company_match_key

    raw = (biz.raw_data or {}).get("ds_companies_house") if isinstance(biz.raw_data, dict) else None
    raw = raw if isinstance(raw, dict) else {}
    address = str(biz.address or "")
    if _CARE_OF.search(address) or str(raw.get("RegAddress.CareOf") or raw.get(" RegAddress.CareOf") or "").strip():
        return "The address is care of somebody else"
    own = company_match_key(biz.name)
    for line in (x.strip() for x in address.split(",")):
        key = company_match_key(line)
        if not key or (own and (own in key or key in own)):
            continue
        if _AGENT.search(line):
            return "The address is an accountant's or an agent's"
        if _COMPANY_LINE.search(line):
            return "The address names another company"
    return ""


def _premises(biz: Any) -> str:
    """The register that lists this record as a place of business, for a record with no company number."""
    if (biz.registration_number or "").strip():
        return ""
    ids = {s.get("source_id") for s in (biz.sources or []) if isinstance(s, dict)}
    return next((SOURCES[r] for r in REGISTERS if r in ids), "")


def view(biz: Any) -> Dict[str, Any]:
    """The address one company is shown at, which kind it is, and where it came from."""
    t = held(biz)
    region, address, postcode = biz.region or "", biz.address or "", biz.postcode or ""
    if t:
        pc = t.get("postcode") or ""
        same = bool(pc) and pc == postcode
        return {"region": region if same else t.get("town") or "", "postcode": pc or postcode, "address": address if same and address else t.get("address") or pc,
                "address_kind": "Trading address", "address_source": SOURCES.get(t.get("source") or "", ""), "address_note": "", "address_why": "",
                "registered_address": "" if same else address}
    out = {"region": region, "postcode": postcode, "address": address, "address_source": "", "address_note": "", "address_why": "", "registered_address": ""}
    if not (biz.registration_number or "").strip():
        where = _premises(biz)
        return {**out, "address_kind": "Trading address" if where else "", "address_source": where}
    why = service_reason(biz) or (SHARED_WHY if _SHARED.get(_key(postcode, address), (0, False))[1] else "")
    return {**out, "address_kind": "Registered office", "address_note": NOTE if why else "", "address_why": why}


_SHARED_SQL = text(
    "SELECT k.i, (SELECT count(*) FROM (SELECT b.address, b.status FROM business_records b WHERE b.postcode = k.pc LIMIT 500) x "
    "WHERE lower(x.address) = k.ad AND lower(x.status) = 'active') AS n "
    "FROM unnest(CAST(:pcs AS text[]), CAST(:ads AS text[])) WITH ORDINALITY AS k(pc, ad, i)")


async def mark_shared(db: AsyncSession, cards: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Marks the registered offices that many companies share. Reads at most 500 companies per postcode, and gives up quietly rather than slow a page."""
    def key(c: Dict[str, Any]) -> Tuple[str, str]:
        return _key(c.get("postcode"), c.get("address"))

    todo = [c for c in cards if c.get("address_kind") == "Registered office" and not c.get("address_note") and all(key(c))]
    now = time.monotonic()
    ask = sorted({key(c) for c in todo if now - _SHARED.get(key(c), (-1e9, False))[0] > _SHARED_TTL})
    if ask and db.get_bind().dialect.name == "postgresql":
        try:
            async with db.begin_nested():
                before = (await db.execute(text("SHOW statement_timeout"))).scalar()
                await db.execute(text("SET LOCAL statement_timeout = '1500ms'"))
                rows = (await db.execute(_SHARED_SQL, {"pcs": [a for a, _ in ask], "ads": [b for _, b in ask]})).all()
                await db.execute(text("SELECT set_config('statement_timeout', :t, true)"), {"t": before})
            if len(_SHARED) > 50_000:
                _SHARED.clear()
            _SHARED.update({ask[int(i) - 1]: (now, int(n) >= SHARED_FROM) for i, n in rows})
        except Exception as err:
            logger.warning(f"shared addresses not checked: {err}")
            _SHARED.update({k: (now - _SHARED_TTL + _RETRY_AFTER, False) for k in ask})
    for c in todo:
        if _SHARED.get(key(c), (0, False))[1]:
            c["address_note"], c["address_why"] = NOTE, SHARED_WHY
    return cards


def _full(postcode: Any) -> str:
    pc = re.sub(r"\s+", "", str(postcode or "")).upper()
    pc = f"{pc[:-3]} {pc[-3:]}" if len(pc) > 4 else ""
    return pc if FULL_POSTCODE.match(pc) else ""


def town_in(address: Any, fallback: str = "") -> str:
    """The town an address names, read from its end; else `fallback`, the council a register gives."""
    for line in reversed([x.strip() for x in str(address or "").split(",")]):
        if line and places.is_town(line):
            return line.title()
    return fallback or ""


def _flat(row: Any) -> Dict[str, str]:
    return {str(k).strip().lower(): str(v or "").strip() for k, v in row.items()} if isinstance(row, dict) else {}


def _site(source: str, row: Any, address: str = "", postcode: str = "") -> Optional[Dict[str, str]]:
    r = _flat(row)
    pc = _full(r.get("postcode") or postcode)
    if not pc:  # a home business: the register gives part of the postcode only
        return None
    if source == "ds_cqc":
        lines, council = [r.get("address", "")], r.get("local authority", "")
    else:
        lines, council = [r.get(f"addressline{i}", "") for i in range(1, 5)], r.get("localauthorityname", "")
    where = re.sub(r"\s*,[\s,]*", ", ", ", ".join([x for x in lines if x])).strip(", ") or re.sub(r",?\s*" + re.escape(pc) + r"$", "", address or "")
    return {"postcode": pc, "address": f"{where}, {pc}".strip(", ")[:300], "town": town_in(where, council), "source": source}


def company_named(source: str, name: str, row: Any) -> str:
    """The company behind a register row. A care home is listed under its own name, with the company that runs it as the provider."""
    from app.services.business_records import has_company_ending

    if source == "ds_cqc":
        return _flat(row).get("provider name") or name
    return name if has_company_ending(name) else ""


_COMMON = frozenset("the and of at in care centre center home homes house nursing residential hospital clinic lodge court hall surgery practice dental services service "
                    "group uk ltd limited llp plc".split())


def _own_words(name: str) -> frozenset:
    return frozenset(w for w in re.findall(r"[a-z0-9]+", str(name or "").lower().replace("'", "")) if w not in _COMMON)


def _base(name: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9& ]+", " ", re.sub(r"[\s.,]*\b(limited|ltd|plc|llp)\.?\s*$", "", str(name or ""), flags=re.I).lower()).split())


def is_sister(provider: str, place: str, company: str) -> bool:
    """"Windsar Care Heathlands Ltd" is the company for "Heathlands Care Centre", which the register lists under "Windsar Care Limited": the provider's
    name followed by the place's own name and nothing else."""
    base, full = _base(provider), _base(company)
    own = _own_words(place)
    return bool(base and own) and full.startswith(base + " ") and _own_words(full[len(base):]) == own


async def _add_sisters(db: AsyncSession, own: Dict[str, List[Dict[str, Any]]], homes: List[Tuple[str, str, Dict[str, Any]]], batch: int) -> None:
    """Gives a group's place to the group company named after it, when that company shares the provider's registered postcode and is the only one."""
    for i in range(0, len(homes), batch):
        part = homes[i:i + batch]
        rows = (await db.execute(text(
            "SELECT k.i, b.identity_hash, b.name FROM unnest(CAST(:h AS text[]), CAST(:n AS text[])) WITH ORDINALITY AS k(h, base, i) "
            "JOIN business_records p ON p.identity_hash = k.h JOIN business_records b ON b.postcode = p.postcode AND b.id <> p.id "
            "WHERE p.postcode <> '' AND starts_with(lower(b.name), k.base || ' ') AND b.registration_number ~ '^[A-Z0-9]{8}$' AND lower(b.status) = 'active'"),
            {"h": [h for h, _, _ in part], "n": [_base(n) for _, n, _ in part]})).all()
        found: Dict[int, List[str]] = {}
        for k, ih, name in rows:
            _, provider, site = part[int(k) - 1]
            if is_sister(provider, site.get("place") or "", name):
                found.setdefault(int(k) - 1, []).append(ih)
        for k, hits in found.items():
            if len(set(hits)) == 1:
                own.setdefault(hits[0], []).append(part[k][2])


def choose(registered: str, sites: Iterable[Dict[str, Any]], sic_codes: str = "") -> Optional[Dict[str, Any]]:
    """The one place a company trades from. Several places and none of them the registered office: no single answer, so none is given."""
    first = re.search(r"\d+", sic_codes or "")
    food = bool(first) and first.group(0).startswith(FOOD_TRADES)
    by_pc: Dict[str, Dict[str, Any]] = {}
    for s in sorted(sites, key=lambda s: REGISTERS.index(s["source"])):
        if s["source"] != "ds_food_hygiene" or food:
            by_pc.setdefault(s["postcode"], s)
    if len(by_pc) == 1:
        return next(iter(by_pc.values()))
    return by_pc.get(registered or "")


async def remember_sites(db: AsyncSession, source: str, joined: Dict[str, List[Dict[str, Any]]]) -> None:
    """Keeps every place a register lists for a company it was joined to: the company's row holds one register row only, so a second branch would be lost."""
    import json

    for ih, rows in joined.items():
        sites = {s["postcode"]: s for s in (_site(source, r.get("raw", r), str(r.get("address") or ""), str(r.get("postcode") or "")) for r in rows) if s}
        if sites:
            await db.execute(text(
                "UPDATE business_records SET raw_data = CAST(jsonb_set(COALESCE(CAST(raw_data AS jsonb), '{}'::jsonb), '{sites}', "
                "COALESCE(CAST(raw_data AS jsonb) -> 'sites', '{}'::jsonb) || CAST(:s AS jsonb)) AS JSON) "
                "WHERE identity_hash = :h AND NOT COALESCE(CAST(raw_data AS jsonb) -> 'sites', '{}'::jsonb) @> CAST(:s AS jsonb)"),
                {"s": json.dumps(sites), "h": ih})


async def refresh(*, apply: bool = True, batch: int = 2000, log=logger.info) -> Dict[str, int]:
    """Works out every company's trading address from the two registers. Decided once all rows are read, so a company with several places is never given one
    of them by chance. An address from licensed data or the company's website is kept unless a register gives a place."""
    import json

    from app.database import AsyncSessionLocal, engine
    from app.services import business_records as BR

    async with AsyncSessionLocal() as db:
        if not await BR.name_sort_ready(db):
            log("Not run: build ix_business_records_name_order first, or every name lookup reads the whole table.")
            return {"skipped": 1}
    own: Dict[str, List[Dict[str, Any]]] = {}
    named: List[Tuple[str, str, str, Dict[str, Any]]] = []
    count = {"rows": 0, "companies": 0, "several": 0, "set": 0, "cleared": 0}
    like = " OR ".join(f"CAST(sources AS text) LIKE '%\"{r}\"%'" for r in REGISTERS)
    async with engine.connect() as conn:
        await conn.execute(text("SET LOCAL statement_timeout = 0"))
        rows = await conn.stream(text(
            "SELECT identity_hash, name, registration_number, address, postcode, raw_data->'ds_cqc' AS ds_cqc, raw_data->'ds_food_hygiene' AS ds_food_hygiene, "
            f"raw_data->'sites' AS sites FROM business_records WHERE {like}"))
        async for r in rows.mappings():
            count["rows"] += 1
            is_company = bool(re.match(BR.CH_NUMBER_RX, (r["registration_number"] or "").strip()))
            for source in REGISTERS:
                row = r[source]
                row = json.loads(row) if isinstance(row, str) else row
                site = _site(source, row, r["address"] or "", "" if is_company else r["postcode"] or "") if row else None
                # A company joined to a register before every branch was kept shows one of them only, so that row counts just when it is the registered office.
                if site and is_company and site["postcode"] == r["postcode"]:
                    own.setdefault(r["identity_hash"], []).append(site)
                elif site and not is_company:
                    company = company_named(source, r["name"] or "", row)
                    site["place"] = r["name"] or ""
                    if company:
                        named.append((site["postcode"], BR.company_match_key(company), company, site))
            if is_company and r["sites"]:
                kept = json.loads(r["sites"]) if isinstance(r["sites"], str) else r["sites"]
                own.setdefault(r["identity_hash"], []).extend(kept.values())
    log(f"{count['rows']:,} register rows read, {len(named):,} to match to a company")
    homes: List[Tuple[str, str, Dict[str, Any]]] = []
    async with AsyncSessionLocal() as db:
        for i in range(0, len(named), batch):
            part = named[i:i + batch]
            joins = await BR._register_company_hashes(db, [(pc, k, n) for pc, k, n, _ in part])
            for pc, k, company, site in part:
                ih = joins.get((pc, k)) or joins.get(("", k))
                if ih:
                    own.setdefault(ih, []).append(site)
                    if site["source"] == "ds_cqc":
                        homes.append((ih, company, site))
            await db.rollback()
        await db.execute(text("SET LOCAL statement_timeout = 0"))
        await _add_sisters(db, own, homes, batch)
        await db.rollback()
    count["companies"] = len(own)
    stamp = datetime.utcnow().isoformat() + "Z"
    settled: set = set()
    hashes = sorted(own)
    async with AsyncSessionLocal() as db:
        for i in range(0, len(hashes), batch):
            rows = (await db.execute(text(
                "SELECT id, identity_hash, name, region, postcode, sic_codes, trading_postcode, raw_data->'trading_address' AS held FROM business_records "
                "WHERE identity_hash = ANY(CAST(:h AS text[]))"), {"h": hashes[i:i + batch]})).mappings().all()
            for r in rows:
                pick = choose(r["postcode"] or "", own[r["identity_hash"]], r["sic_codes"] or "")
                now_held = json.loads(r["held"]) if isinstance(r["held"], str) else (r["held"] or {})
                licensed = (now_held or r["trading_postcode"]) and now_held.get("source") not in SOURCES
                if not pick:
                    count["several"] += 1
                    continue
                pick = {k: pick.get(k) or "" for k in ("postcode", "address", "town", "source")}
                settled.add(r["id"])
                if licensed:
                    continue
                if pick["postcode"] == (r["postcode"] or "") and r["region"]:
                    pick = {**pick, "town": r["region"]}
                if all(now_held.get(k) == pick[k] for k in ("postcode", "address", "town", "source")) and r["trading_postcode"] == pick["postcode"]:
                    continue
                count["set"] += 1
                if count["set"] <= 15:
                    log(f"  {r['name']}: {r['region']} {r['postcode']} -> {pick['town']} {pick['postcode']} ({SOURCES[pick['source']]})")
                if apply:
                    await db.execute(text(
                        "UPDATE business_records SET trading_postcode = :pc, raw_data = CAST(COALESCE(CAST(raw_data AS jsonb), '{}'::jsonb) || "
                        "jsonb_build_object('trading_address', CAST(:t AS jsonb)) AS JSON) WHERE id = :id"),
                        {"pc": pick["postcode"], "t": json.dumps({**pick, "at": stamp}), "id": r["id"]})
            await (db.commit() if apply else db.rollback())
        rows = (await db.execute(text(
            "SELECT id FROM business_records WHERE trading_postcode IS NOT NULL AND raw_data->'trading_address'->>'source' = ANY(CAST(:s AS text[]))"),
            {"s": list(REGISTERS)})).scalars().all()
        gone = [i for i in rows if i not in settled]
        count["cleared"] = len(gone)
        if apply and gone:
            await db.execute(text("UPDATE business_records SET trading_postcode = NULL, raw_data = CAST(CAST(raw_data AS jsonb) - 'trading_address' AS JSON) "
                                  "WHERE id = ANY(CAST(:g AS text[]))"), {"g": gone})
            await db.commit()
    log(f"Trading addresses: {count}")
    return count


def from_pages(biz: Any, pages: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """The one address a company's own site gives. A postcode called the registered office is not where it trades, and two postcodes are no answer."""
    found: Dict[str, str] = {}
    for p in pages or []:
        body = re.sub(r"\s+", " ", str(p.get("text") or ""))
        for m in _POSTCODE.finditer(body):
            pc = _full(m.group(0))
            before = body[max(0, m.start() - 140):m.start()]
            if not pc or pc in _REGULATORS or re.search(r"\bregistered (?:office|address|in|at|company)\b", before, re.I):
                continue
            street = re.search(r"(\d+[A-Za-z]?(?:-\d+)? [^.:;|•]{4,110})$", before)
            if pc not in found or (street and not found[pc]):
                found[pc] = street.group(1).strip(" ,") if street else ""
    if len(found) > 1 and service_reason(biz):
        found.pop(biz.postcode or "", None)
    if len(found) != 1:
        return None
    pc, where = next(iter(found.items()))
    town = (biz.region or "") if pc == biz.postcode else town_in(where)
    return {"postcode": pc, "address": f"{where}, {pc}".strip(", "), "town": town, "source": "website", "at": datetime.utcnow().isoformat() + "Z"}


def _names_company(biz: Any, pages: List[Dict[str, Any]]) -> bool:
    """The pages quote the company's number or its registered postcode: a site that only looks right must not move a company for everyone."""
    squeezed = re.sub(r"\s+", "", " ".join(str(p.get("text") or "") for p in pages or [])).upper()
    number = (biz.registration_number or "").strip().upper()
    plain = number.lstrip("0")
    if len(plain) >= 6 and re.search(r"(?<![0-9])0*" + re.escape(plain) + r"(?![0-9])", squeezed):
        return True
    pc = re.sub(r"\s+", "", biz.postcode or "").upper()
    return bool(number) and len(pc) > 4 and pc in squeezed


def keep_from_site(biz: Any, pages: List[Dict[str, Any]]) -> None:
    """Stores the address the company's own site gives, unless a register or licensed data already gave one."""
    t = held(biz)
    if (t and t.get("source") != "website") or not _names_company(biz, pages):
        return
    got = from_pages(biz, pages)
    if got:
        biz.trading_postcode = got["postcode"]
        biz.raw_data = {**(biz.raw_data or {}), "trading_address": got}
