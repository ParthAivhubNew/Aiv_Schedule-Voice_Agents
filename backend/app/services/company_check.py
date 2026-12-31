"""Check companies: is each saved company real, still trading, and are its contact details working?

For every company, cheapest first:
  A. Our own records (free): the shared company store.
  B. The company register, asked directly (1 credit): only when our own records can't settle it.
  C. Website, email and phone checks (free), run alongside the others.
  D. Deep web search (2 credits): only when no register or record knows the company.
  E. Contact email finder (optional, 5 credits per company when a verified email is found or confirmed, however many emails it has).

Nothing here overwrites what the user saved: the answer goes in LeadAccount.verification, with the
evidence and the stages that actually ran. A register answer is saved back to the shared store (at the
register's own trust tier) so the next organisation checking the same company gets it free.

Clients only ever see generic names ("our records", "the company register", "deep web search").
The pure decision rules (name matching, status reading, verdicts) have no network or database in
them so they can be tested on their own.
"""
from __future__ import annotations

import asyncio
import difflib
import logging
import re
import time
from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Any, Dict, List, Optional, Tuple

import httpx

from app.services import page_identity

logger = logging.getLogger("company_check")

FRESH_DAYS = 35  # the monthly register download is this recent: its answer is good enough to skip a live call
NAME_MATCH_MIN = 0.88  # how alike two company names must be to count as the same company
LINK_MATCH_MIN = 0.97  # only a (near) exact name is allowed to link or update a stored record
REGISTRY_MIN_GAP_S = 0.55  # the register allows about 600 questions per 5 minutes
THROTTLE_PAUSE_S = 60
WORKERS = 8
STALL_AFTER = timedelta(minutes=5)

VERDICTS = ("verified", "looks_ok", "not_found", "problem", "unclear", "person", "mismatch")

_NAME_NOISE = {"ltd", "limited", "plc", "llp", "lp", "co", "company", "the", "inc", "uk", "group", "holdings"}
_ACTIVE_WORDS = ("active", "registered", "open", "operational", "trading")
_DEAD_WORDS = ("dissol", "closed", "removed", "liquidat", "administr", "receiv", "struck", "ceased", "insolven", "converted")
_PARKED = ("domain is for sale", "this domain may be for sale", "buy this domain", "domain for sale", "parked free",
           "this domain is parked", "domain parking", "sedoparking", "hugedomains", "is for sale!", "coming soon - this domain")
_WEBMAIL = {"gmail.com", "googlemail.com", "yahoo.com", "yahoo.co.uk", "hotmail.com", "hotmail.co.uk", "outlook.com", "live.com", "icloud.com", "aol.com", "btinternet.com", "msn.com"}
_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-']+@([A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)+)$")


def normalise_postcode(raw: Any) -> str:
    from app.services import normalise

    return normalise.postcode(raw)


# ── pure rules ───────────────────────────────────────────────────────────────────────────────────
def name_key(name: str) -> str:
    """A company name reduced to what identifies it: lower case, '&' as 'and', no punctuation, no
    'Ltd'/'Limited'/'The' noise."""
    s = re.sub(r"[^a-z0-9 ]+", " ", str(name or "").lower().replace("&", " and "))
    return " ".join(w for w in s.split() if w not in _NAME_NOISE)


def name_score(a: str, b: str) -> float:
    ka, kb = name_key(a), name_key(b)
    if not ka or not kb:
        return 0.0
    if ka == kb:
        return 1.0
    return difflib.SequenceMatcher(None, ka, kb).ratio()


def status_class(status: str) -> str:
    """'active', 'dead' or '' (unknown) from whatever word a source uses for a company's status."""
    s = str(status or "").strip().lower()
    if not s:
        return ""
    if any(w in s for w in _DEAD_WORDS):
        return "dead"
    if any(w in s for w in _ACTIVE_WORDS):
        return "active"
    return ""


def email_shape(email: str) -> Tuple[bool, str]:
    m = _EMAIL_RE.match((email or "").strip())
    return (True, m.group(1).lower()) if m else (False, "")


def email_matches_person(email: str, contact_name: str) -> bool:
    """Is this company address plainly one person's own -- ann@, ann.lee@, alee@, lee@ -- for the
    contact named? Generic boxes (info@, sales@) and personal webmail never count."""
    ok, domain = email_shape(email)
    parts = re.sub(r"[^a-z ]", "", str(contact_name or "").lower()).split()
    if not ok or domain in _WEBMAIL or len(parts) < 2:
        return False
    local = re.sub(r"[^a-z]", "", email.split("@")[0].lower())
    first, last = parts[0], parts[-1]
    return len(local) >= 3 and local in {first, last, first + last, last + first, first[0] + last, last + first[0]}


def phone_shape(raw: str) -> str:
    """'ok', 'invalid' or 'none' -- format only (no call is made)."""
    raw = (raw or "").strip()
    if not raw:
        return "none"
    from app.services.enrichment_service import _is_real_phone
    from app.services.timezone_service import normalize_phone

    from app.services import uk_phone

    if uk_phone.fictional(raw):
        return "invalid"
    e164 = normalize_phone(raw)
    digits = re.sub(r"\D", "", e164)
    if not _is_real_phone(raw) or not (10 <= len(digits) <= 15):
        return "invalid"
    if e164.startswith("+44") and not (10 <= len(digits) <= 12):
        return "invalid"
    return "ok"


def is_parked(html: str) -> bool:
    low = (html or "")[:60000].lower()
    return any(p in low for p in _PARKED)


def name_on_page(name: str, html: str) -> bool:
    words = [w for w in name_key(name).split() if len(w) > 2]
    if not words:
        return True
    low = re.sub(r"\s+", " ", (html or "")[:200000].lower())
    hits = sum(1 for w in words if w in low)
    return hits * 2 >= len(words)


def best_hit(hits: List[Dict[str, Any]], name: str, reg_no: str = "") -> Tuple[Optional[Dict[str, Any]], float]:
    """The search hit most like this company: an exact registration number wins, otherwise the
    closest name, preferring an active company when two names are equally close."""
    best, best_rank, best_score = None, (-1.0, -1), 0.0
    for h in hits:
        if reg_no and str(h.get("registration_number") or "").strip().upper() == reg_no.strip().upper():
            return h, 1.0
        score = name_score(name, h.get("name", ""))
        rank = (round(score, 3), 1 if status_class(h.get("status", "")) == "active" else 0)
        if rank > best_rank:
            best, best_rank, best_score = h, rank, score
    return (best, best_score) if best and best_score >= NAME_MATCH_MIN else (None, best_score)


def decide(ev: Dict[str, Any]) -> Dict[str, Any]:
    """The verdict for one company from the evidence the stages gathered.

    ev: store     -- {status, strong, fresh, ago} or None (what our own records say)
        registry  -- {status, found} (live register) | {"state": "pending"|"off"} | None (not asked)
        deep      -- {found, business_status} | {"state": "off"|"error"} | None (not run)
        website   -- {"state": live|dead|parked|none|unchecked, "name_seen": bool}
    Returns {verdict, reasons[]}. Live register beats our stored copy; the deep web search only
    decides when neither knows the company.
    """
    reasons: List[str] = []
    store, reg, deep, web = ev.get("store"), ev.get("registry"), ev.get("deep"), ev.get("website") or {}
    num = ev.get("number") or {}
    if num.get("state") == "mismatch":
        reasons.append(f"Company number {num.get('regno', '')} belongs to {num.get('name', 'another company')}, not this company")
        return {"verdict": "mismatch", "reasons": reasons}
    if num.get("state") == "unknown":
        reasons.append(f"No company on the register has number {num.get('regno', '')}")
        return {"verdict": "mismatch", "reasons": reasons}
    if num.get("state") == "match":
        # The number and the name agree: the register's own status for that number is what counts.
        reg = {"found": True, "status": num.get("status", "")}
        reasons.append(f"Company number {num.get('regno', '')} matches the name on the register")
    reg_state = (reg or {}).get("state", "")
    reg_class = status_class(reg.get("status", "")) if reg and reg.get("found") else ""
    store_class = status_class(store.get("status", "")) if store else ""

    if reg and reg.get("found"):
        label = (reg.get("status") or "").strip() or "listed"
        reasons.append(f"Company register: {label} (checked live)")
        if store and store_class and reg_class and store_class != reg_class:
            reasons.append(f"Our records said {store.get('status')}; the register is newer, so it decides")
    if store and not (reg and reg.get("found")):
        label = (store.get("status") or "").strip() or "listed"
        ago = f", updated {store['ago']}" if store.get("ago") else ""
        reasons.append(f"Our records: {label}{ago}")

    verdict = ""
    decided = reg_class or ("" if (reg and reg.get("found")) else store_class)
    if decided == "dead":
        verdict = "problem"
    elif decided == "active":
        verdict = "verified"
    elif (reg and reg.get("found")) or store:
        # On a register but its status isn't one we can read: it exists, nothing more.
        verdict = "looks_ok"
        reasons.append("Found on a register but its status isn't clear")

    if verdict and deep and deep.get("found") and str(deep.get("business_status") or "").upper() == "CLOSED_PERMANENTLY":
        # Google was asked although our records or the register know the company (the person forced it, plan 17 A2). Their answer
        # stands; Google's "closed" is only a reason to look again, never the Ended verdict.
        reasons.append("Web search lists it as permanently closed, but the register or our records decide: check before you contact them")

    if not verdict:
        if deep and deep.get("found"):
            bs = str(deep.get("business_status") or "").upper()
            if bs == "CLOSED_PERMANENTLY":
                verdict = "problem"
                reasons.append("Deep web search: permanently closed")
            else:
                verdict = "looks_ok"
                reasons.append("Deep web search: found as a working business" if bs in ("", "OPERATIONAL")
                               else "Deep web search: found, temporarily closed")
        elif reg_state == "pending":
            verdict = "unclear"
            reasons.append("Company register check pending (try again shortly)")
        elif web.get("state") == "live" and web.get("name_seen"):
            verdict = "looks_ok"
            reasons.append("Website works and shows the company name; no register or search match")
        elif deep and deep.get("state") in ("off", "error") and reg_state == "off":
            verdict = "unclear"
            reasons.append("No register or search could be reached just now")
        else:
            verdict = "not_found"
            reasons.append("No register, record or search result for this company")

    if verdict == "verified" and ev.get("identity") is False:
        verdict = "looks_ok"
        reasons.append("Matched by name only: add the company number or postcode to confirm it is the same company")

    if web.get("state") in ("dead", "parked") and verdict != "problem":
        reasons.append("Website isn't working" if web["state"] == "dead" else "Website looks parked or for sale")
    return {"verdict": verdict, "reasons": reasons}


# ── checks that use the network ─────────────────────────────────────────────────────────────────
_mx_cache: Dict[str, str] = {}


async def email_domain_state(domain: str) -> str:
    """'ok' (can receive mail), 'invalid' (no such domain / no mail server), 'unchecked'."""
    if not domain:
        return "unchecked"
    if domain in _WEBMAIL:
        return "ok"
    if domain in _mx_cache:
        return _mx_cache[domain]
    state = "unchecked"
    try:
        import dns.asyncresolver
        import dns.exception
        import dns.resolver

        resolver = dns.asyncresolver.Resolver()
        resolver.timeout, resolver.lifetime = 3.0, 5.0
        try:
            await resolver.resolve(domain, "MX")
            state = "ok"
        except dns.resolver.NoAnswer:
            try:  # no MX: mail goes to the domain's own address if it has one
                await resolver.resolve(domain, "A")
                state = "ok"
            except (dns.resolver.NoAnswer, dns.resolver.NXDOMAIN):
                state = "invalid"
        except dns.resolver.NXDOMAIN:
            state = "invalid"
        except (dns.exception.Timeout, dns.resolver.NoNameservers):
            state = "unchecked"
    except Exception as err:
        logger.debug(f"[company_check] mail check skipped for {domain}: {err}")
    if state != "unchecked":
        _mx_cache[domain] = state
    return state


_PHONE_IN_TEXT = re.compile(r"(?<![\d])(?:\+?44[\s().-]*(?:\(0\)[\s.-]*)?|0)(?:\d[\s().-]*){9,10}(?![\d])")


def last10(raw: str) -> str:
    """A number reduced to its last 10 digits, so +44 7702 167658, 07702167658 and 7702167658 compare equal."""
    return re.sub(r"\D", "", raw or "")[-10:]


def page_phones(html: str) -> List[str]:
    """UK phone numbers a page shows (tel: links first, then numbers in its text), as last-10-digit keys, at most 10."""
    found: List[str] = []
    text = (html or "")[:300000]
    for chunk in re.findall(r'href=["\']tel:([^"\']+)', text, flags=re.I) + [m.group(0) for m in _PHONE_IN_TEXT.finditer(re.sub(r"<[^>]+>", " ", text))]:
        from urllib.parse import unquote

        key = last10(unquote(chunk))
        if len(key) == 10 and key not in found:
            found.append(key)
        if len(found) >= 10:
            break
    return found


def phone_ownership(phone: str, *, site: List[str], place: str = "", record: str = "") -> Dict[str, Any]:
    """Does the number belong to this company? A number the company itself publishes (its website, its Google listing,
    a record we hold) is the best sign available; a phone network cannot name the owner of a UK line."""
    mine = last10(phone)
    if not mine:
        return {}
    for label, nums in (("website", site), ("Google listing", [last10(place)]), ("our records", [last10(record)])):
        if mine in nums:
            return {"match": label, "match_note": f"Matches the number on the company's {label}" if label != "our records" else "Matches the number in our records"}
    if site:
        return {"match": "differs", "match_note": "The company's website lists a different number"}
    return {}


async def website_state(url: str, name: str) -> Dict[str, Any]:
    """Does the site load, is it a parked page, does it show the company's name?"""
    if not (url or "").strip():
        return {"state": "none"}
    from app.services.enrichment_service import SEARCH_HEADERS

    from app.services.enrichment_service import _is_directory_host

    target = url if "://" in url else f"https://{url}"
    if _is_directory_host(target):
        return {"state": "directory"}  # a directory's page about the company, not the company's own site
    try:
        async with httpx.AsyncClient(headers=SEARCH_HEADERS, timeout=httpx.Timeout(8.0, connect=4.0), follow_redirects=True) as c:
            try:
                resp = await c.get(target)
            except httpx.HTTPError:
                if target.startswith("https://"):  # some small sites only answer on plain http
                    resp = await c.get("http://" + target[len("https://"):])
                else:
                    raise
    except Exception:
        return {"state": "dead"}
    if resp.status_code in (401, 403, 429):
        return {"state": "live", "name_seen": True, "note": "Site blocks automatic checks"}  # it answered, so it exists
    if resp.status_code >= 400:
        return {"state": "dead"}
    html = resp.text or ""
    if is_parked(html):
        return {"state": "parked"}
    return {"state": "live", "name_seen": name_on_page(name, html), "phones": page_phones(html)}


class Pace:
    """Keeps questions to one register at a polite speed, and notices when it says 'slow down'."""

    def __init__(self) -> None:
        self.lock = asyncio.Lock()
        self.last = 0.0
        self.paused_until = 0.0

    async def wait(self, gap: float) -> None:
        async with self.lock:
            now = time.monotonic()
            delay = self.last + gap - now
            if delay > 0:
                await asyncio.sleep(delay)
            self.last = time.monotonic()


async def live_registry(sources: List[Any], paces: Dict[str, Pace], name: str, reg_no: str = "") -> Dict[str, Any]:
    """Ask each register that can be searched live. Returns {found, ...match} when one knows the
    company, {"state": "pending"} if a register asked us to slow down, {"state": "off"} if none could
    be reached, or {"found": False, "asked": True} when it answered and the company isn't there."""
    from app.services import data_source_connector as connector

    answered = False
    throttled = False
    for src in sources:
        pace = paces[src.id]
        if time.monotonic() < pace.paused_until:
            throttled = True
            continue
        cfg = src.config or {}
        await pace.wait(max(REGISTRY_MIN_GAP_S, (getattr(src, "min_delay_ms", 0) or 0) / 1000.0))
        try:
            raw = await connector._raw_search(src, name, limit=5)
        except connector.ConnectorError as err:
            if str(err).startswith("429"):
                pace.paused_until = time.monotonic() + THROTTLE_PAUSE_S
                throttled = True
            else:
                logger.warning(f"[company_check] register {src.id}: {err}")
            continue
        except Exception as err:
            logger.warning(f"[company_check] register {src.id} failed: {err}")
            continue
        answered = True
        mapped = []
        for item in raw:
            row = connector.map_fields(item, cfg.get("search_field_map") or {})
            for k, v in (cfg.get("search_defaults") or {}).items():
                row.setdefault(k, v)
            if row.get("name"):
                mapped.append({**row, "_source": src.id, "_tier": cfg.get("trust_tier", "scraped")})
        hit, score = best_hit(mapped, name, reg_no)
        if hit:
            return {"found": True, "score": round(score, 3), **hit}
    if answered:
        return {"found": False, "asked": True}
    return {"state": "pending" if throttled else "off"}


ENDED_WORDS = ("dissolved", "liquidation", "administration", "receiver", "receivership", "removed", "closed", "converted", "struck off", "insolvency")


def is_ended(status: Any) -> bool:
    """True when a register status means the company has stopped (dissolved, in liquidation, removed...). 'Active' and 'Active - Proposal to Strike off' are not."""
    s = str(status or "").strip().lower()
    return bool(s) and not s.startswith(("active", "registered", "open")) and any(w in s for w in ENDED_WORDS)


async def live_status(regnos: List[str], limit: int = 40, seconds: float = 20.0) -> Dict[str, Dict[str, str]]:
    """The register's own current answer for each company number (never our stored copy, which can be weeks old and holds almost no dissolved
    companies): {number: {name, status}}. Only numbers the register answered for. Asks politely, at most `limit` numbers, within `seconds`."""
    from app.services import data_source_connector as connector

    out: Dict[str, Dict[str, str]] = {}
    sources = [s for s in await live_sources() if (s.config or {}).get("profile_endpoint")]
    numbers = list(dict.fromkeys(n for n in regnos if n))[:limit]
    if not sources or not numbers:
        return out
    paces = {s.id: Pace() for s in sources}

    async def one(regno: str) -> None:
        for src in sources:
            if time.monotonic() < paces[src.id].paused_until:
                continue
            await paces[src.id].wait(max(REGISTRY_MIN_GAP_S, (getattr(src, "min_delay_ms", 0) or 0) / 1000.0))
            res = await connector.fetch_by_number(src, regno)
            if res and res.get("found"):
                out[regno] = {"name": res.get("name", "") or "", "status": res.get("status", "") or ""}
                return

    try:
        await asyncio.wait_for(asyncio.gather(*[one(n) for n in numbers], return_exceptions=True), timeout=seconds)
    except asyncio.TimeoutError:
        logger.info("[company_check] live status stopped at the time limit with %s of %s answered", len(out), len(numbers))
    return out


async def number_check(row: Dict[str, Any], sources: List[Any], paces: Dict[str, "Pace"]) -> Optional[Dict[str, Any]]:
    """Look the company up by its number, never by name: our own records first (free), then the register itself.
    Returns {state: match|mismatch|unknown, regno, name, status} or None when there is no number or nobody could answer."""
    from sqlalchemy import select

    from app.database import AsyncSessionLocal
    from app.models.models import BusinessRecord
    from app.services import data_source_connector as connector
    from app.services import normalise

    regno = normalise.company_number(row.get("registration_number"))
    if not regno:
        return None
    found: Optional[Dict[str, Any]] = None
    try:
        async with AsyncSessionLocal() as db:
            rec = (await db.execute(select(BusinessRecord).where(BusinessRecord.registration_number.in_([regno, regno.lstrip("0")])).limit(1))).scalars().first()
            if rec:
                found = {"name": rec.name, "status": rec.status or "", "postcode": rec.postcode or "", "id": rec.id}
    except Exception as err:
        logger.warning(f"[company_check] number lookup in our records failed: {err}")
    asked = False
    if not found:
        for src in sources:
            pace = paces.get(src.id)
            if pace and time.monotonic() < pace.paused_until:
                continue
            if pace:
                await pace.wait(max(REGISTRY_MIN_GAP_S, (getattr(src, "min_delay_ms", 0) or 0) / 1000.0))
            res = await connector.fetch_by_number(src, regno)
            if res is None:
                continue
            asked = True
            if res.get("found"):
                found = {"name": res.get("name", ""), "status": res.get("status", ""), "postcode": res.get("postcode", ""), "id": ""}
                break
    if not found:
        return {"state": "unknown", "regno": regno} if asked else None
    state = "match" if name_score(row["name"], found["name"]) >= 0.9 else "mismatch"
    return {"state": state, "regno": regno, **found}


# ── the pipeline for one company ─────────────────────────────────────────────────────────────────
def _ago(when: Optional[datetime]) -> str:
    if not when:
        return ""
    days = max(0, (datetime.utcnow() - when).days)
    return "today" if days == 0 else f"{days} day{'s' if days != 1 else ''} ago"


async def store_check(db, row: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """What our own records say. Strong = linked to a stored record, same website, or one
    unambiguous registry record with exactly this name."""
    from sqlalchemy import func, select

    from app.models.models import BusinessRecord

    rec, strong = None, False
    if row.get("business_record_id"):
        rec = (await db.execute(select(BusinessRecord).where(BusinessRecord.id == row["business_record_id"]))).scalars().first()
        strong = rec is not None
    if rec is None and row.get("domain"):
        rec = (await db.execute(select(BusinessRecord).where(BusinessRecord.domain == row["domain"]).limit(1))).scalars().first()
        strong = rec is not None and name_score(row["name"], rec.name) >= NAME_MATCH_MIN
        rec = rec if strong else None
    if rec is None and name_key(row["name"]):
        # Trigram search (indexed): the closest stored names, then only a (near) exact one is kept.
        wanted = row["name"].strip()
        cands = (await db.execute(
            select(BusinessRecord).where(BusinessRecord.name.op("%")(wanted))
            .order_by(func.similarity(BusinessRecord.name, wanted).desc()).limit(10))).scalars().all()
        cands = [c for c in cands if name_score(row["name"], c.name) >= LINK_MATCH_MIN]
        # equally close names: the trading company before a dissolved one (sorted() keeps the similarity order otherwise)
        cands = sorted(cands, key=lambda c: (-round(name_score(row["name"], c.name), 3), status_class(c.status or "") != "active"))
        if cands:
            registry = [c for c in cands if c.confidence_tier == "verified_registry"]
            rec = (registry or cands)[0]
            strong = len(cands) == 1 and rec.confidence_tier == "verified_registry"
    if rec is None:
        return None
    when = rec.last_verified_at or rec.fetched_at or rec.updated_at
    fresh = bool(when and when >= datetime.utcnow() - timedelta(days=FRESH_DAYS))
    return {"id": rec.id, "name": rec.name, "status": rec.status or "", "tier": rec.confidence_tier or "",
            "strong": strong, "fresh": fresh, "ago": _ago(when), "registration_number": rec.registration_number or "", "phone": rec.phone or "",
            "website": rec.website or rec.domain or "", "on": when.date().isoformat() if when else "",
            "postcode": rec.postcode or "", "sources": record_sources(rec.sources)}


def record_sources(sources: Any) -> List[str]:
    """The registers that confirmed a stored company (their ids, e.g. ds_companies_house), for "what each source did" after a run."""
    return [str(s["source_id"]) for s in (sources if isinstance(sources, list) else []) if isinstance(s, dict) and s.get("source_id")]


def phone_trail(before: Dict[str, Any], after: Dict[str, Any]) -> Dict[str, Any]:
    """What the phone network check did for one company: asked (and whether the network answered), or why it was skipped."""
    state = (before or {}).get("state")
    if state == "ok":
        return {"state": "asked", "found": (after or {}).get("verified") is not None}
    return {"state": "skipped", "why": "no_phone" if state in (None, "", "none") else "bad_phone"}


async def save_register_answer(db, reg: Dict[str, Any], store: Optional[Dict[str, Any]]) -> Optional[str]:
    """Keep a live register answer for everyone: only when it is a (near) exact name and it adds
    something (the company is new to us, or its status changed). Returns the record id."""
    from app.services import business_records

    if not reg.get("found") or reg.get("score", 0) < LINK_MATCH_MIN:
        return None
    if store and status_class(store.get("status", "")) == status_class(reg.get("status", "")) and store.get("tier") == "verified_registry":
        return store["id"]
    try:
        data = {k: v for k, v in reg.items() if not k.startswith("_") and k not in ("found", "score") and v}
        rec = await business_records.upsert(db, source_id=reg["_source"], source_type="api", confidence_tier=reg.get("_tier", "scraped"), data=data)
        return rec.id
    except Exception as err:
        logger.debug(f"[company_check] couldn't keep register answer: {err}")
        return None


LIVE_MIN = 2  # separate signs that a company not on Companies House is operating now


def live_evidence(free: Optional[Dict[str, Any]], ev: Optional[Dict[str, Any]], web_hit: bool = False) -> Dict[str, Any]:
    """{state: "live" | "unconfirmed", signals: [...]}: a company the register does not list counts as Live when at least LIVE_MIN separate signs
    agree it is operating: its own website answers and shows its name, a map listing that is not closed, a mail server that takes its email
    (not a webmail address), or a web search that found it. One sign alone stays "unconfirmed"."""
    signals: List[str] = []
    web = (free or {}).get("website") or {}
    if web.get("state") == "live" and web.get("name_seen"):
        signals.append("its own website")
    mail = (free or {}).get("email") or {}
    if mail.get("state") == "ok" and mail.get("note") != "Personal address":
        signals.append("a working company email")
    deep = (ev or {}).get("deep") or {}
    if deep.get("found") and "CLOSED" not in str(deep.get("business_status") or "").upper():
        signals.append("a map listing")
    if web_hit:
        signals.append("web research")
    return {"state": "live" if len(signals) >= LIVE_MIN else "unconfirmed", "signals": signals}


def add_live_signal(result: Dict[str, Any], signal: str) -> None:
    """Adds one more sign to a saved check result (the web research runs after the check itself) and settles Live again."""
    live = dict(result.get("live") or {"state": "unconfirmed", "signals": []})
    if signal not in live["signals"]:
        live["signals"] = list(live["signals"]) + [signal]
    live["state"] = "live" if len(live["signals"]) >= LIVE_MIN else "unconfirmed"
    result["live"] = live


async def check_row(row: Dict[str, Any], ctx: "Context") -> Dict[str, Any]:
    """Runs every stage for one company and returns the verification to save."""
    from app.database import AsyncSessionLocal
    from app.services.person_record import is_person

    stages: List[str] = []
    spent = {"registry": 0, "deep": 0, "email": 0, "phone": 0}
    ev: Dict[str, Any] = {}
    findings: List[Dict[str, str]] = []  # what each source gave, with who gave it, shown to the person after the run
    # What each source did for this company: {step: {state: asked | skipped, found, why, by, sources}}. Added up per run, so the person
    # can see that every source they ticked was asked, what it found, or why it wasn't needed.
    trail: Dict[str, Dict[str, Any]] = {}
    say = getattr(ctx, "report", None) or (lambda *_: None)  # tells the screen what this company is waiting on right now
    force = getattr(ctx, "force", None) or set()  # steps the person chose to ask even where the run would skip them (plan 17, A2)
    if is_person(row.get("name"), row.get("contact_name"), row.get("domain"), row.get("website"), row.get("business_record_id")):
        return await _check_person(row, ctx, say)
    say(row, "Looking in our own records", "records")
    free_task = asyncio.create_task(_free_checks(row, ctx))

    # 0. the company number, when the file gave one: it decides who this company is
    num = None
    if row.get("registration_number"):
        say(row, "Checking the company number", "register")
        num = await number_check(row, getattr(ctx, "registry_sources", None) or [], getattr(ctx, "paces", None) or {})
        if num:
            ev["number"] = num
            stages.append("company_number")

    # A. our own records
    store = None
    try:
        async with AsyncSessionLocal() as db:
            store = await store_check(db, row)
    except Exception as err:
        logger.warning(f"[company_check] records lookup failed for {row['name']}: {err}")
    stages.append("our_records")
    ev["store"] = store
    trail["records"] = {"state": "asked", "found": bool(store), "sources": (store or {}).get("sources") or []}
    row_pc = normalise_postcode(row.get("postcode"))
    ev["identity"] = bool(
        (num and num["state"] == "match")
        or row.get("business_record_id")
        or (row_pc and store and normalise_postcode(store.get("postcode")) == row_pc))

    # B. the register, asked directly -- skipped when our own copy is solid and recent
    settled_by_store = bool(store and store["strong"] and store["fresh"] and status_class(store["status"]))
    link_id = None
    forced_register = settled_by_store and "register" in force
    if ctx.registry_sources and settled_by_store and not forced_register:
        trail["register"] = {"state": "skipped", "why": "records_recent", "on": store.get("on") or ""}
    if ctx.registry_sources and (not settled_by_store or forced_register):
        say(row, "Asking the company register", "register")
        reg = await live_registry(ctx.registry_sources, ctx.paces, row["name"], row.get("registration_number") or "")
        ev["registry"] = reg
        if reg.get("found") and not ev["identity"] and row_pc and normalise_postcode(reg.get("postcode")) == row_pc:
            ev["identity"] = True
        trail["register"] = {"state": "asked", "found": bool(reg.get("found"))}
        if forced_register:
            trail["register"]["forced"] = True
        if reg.get("found") or reg.get("asked"):
            stages.append("registry")
            spent["registry"] = 1
        if reg.get("found"):
            try:
                async with AsyncSessionLocal() as db:
                    link_id = await save_register_answer(db, reg, store)
                    await db.commit()
            except Exception as err:
                logger.debug(f"[company_check] save skipped: {err}")

    # D. deep web search -- only when neither our records nor the register know the company, unless the person forced it (never while
    # the register's answer is still on its way)
    reg_ev = ev.get("registry")
    known = bool(store) or bool(reg_ev and reg_ev.get("found"))
    pending = bool(reg_ev and reg_ev.get("state") == "pending")
    gap = contact_gap(row, store)
    ask_deep = (not known or "deep" in force or (known and bool(gap) and getattr(ctx, "find_contacts", False))) and not pending
    if ask_deep and ctx.deep_ready:
        say(row, "Searching the web for this company", "web")
        async with ctx.deep_sem:
            from app.services.enrichment_service import search_google_places

            place = await search_google_places(f"{row['name']} {row.get('region', '')}".strip(), name=row["name"], postcode=str(row.get("postcode") or ""))
        if place and (not place.get("name_match", True) or (str(row.get("postcode") or "").strip() and not place.get("postcode_match"))):
            place = None  # another name, or the same name elsewhere: not this company, not found, not charged  # the same name at another postcode is another business: not "found", not charged
        stages.append("deep_search")
        spent["deep"] = 1 if place else 0
        ev["deep"] = ({"found": True, "business_status": place.get("business_status", ""), "phone": place.get("phone", ""),
                       "website": place.get("website", "")} if place else {"found": False})
        if place:
            confirmed = {}
            if known and gap:
                from app.services.web_harness import confirm_place

                async with ctx.web_sem:
                    confirmed = await confirm_place(row["name"], str(row.get("postcode") or ""), place, row.get("registration_number") or "")
                ev["confirmed"] = {f: v for f, v in confirmed.items() if f in gap}
            for fld in ("phone", "website"):
                if (ev.get("confirmed") or {}).get(fld):  # the company's own site printed it: that site is the source, not Google
                    findings.append({"field": fld, "value": ev["confirmed"][fld], "source": "Company website"})
                elif place.get(fld):  # Google's terms: only the place ID is kept. The run records that Google had it, never the value.
                    findings.append({"field": fld, "value": "", "source": "Google Places API", "live": True})
    elif not known and not pending and not ctx.deep_ready:
        ev["deep"] = {"state": "off"}
    if ctx.deep_ready:
        trail["web"] = ({"state": "asked", "found": bool((ev.get("deep") or {}).get("found"))} if ask_deep
                        else {"state": "skipped", "why": "register_pending" if pending else ("contacts_known" if not gap else "already_known")})
        if ask_deep and known and "deep" in force:
            trail["web"]["forced"] = True
        elif ask_deep and known:
            trail["web"]["via"] = "missing_" + "_".join(sorted(gap))
    # No website of its own anywhere: the company's exact page on a directory or social site, shown beside the row, never put in its website field.
    listing: Dict[str, Any] = {}
    if ctx.deep_ready and not (row.get("website") or row.get("domain")) and not (ev.get("deep") or {}).get("website"):
        from app.services import listing_pages

        async with ctx.deep_sem:
            listing = await listing_pages.find_for(row["name"], str(row.get("postcode") or ""), row.get("region", ""))
        if listing:
            stages.append("listing")

    say(row, "Checking the website, email and phone number", "website,email,phone")
    free = await free_task
    phone_before = dict(free["phone"])
    if getattr(ctx, "check_phones", False) and free["phone"].get("state") == "ok":
        free["phone"], asked = await verify_phone(row, free["phone"], ctx)
        spent["phone"] = asked
        if free["phone"].get("verified") is not None:
            stages.append("phone_lookup")
    if getattr(ctx, "check_phones", False):
        trail["phone"] = phone_trail(phone_before, free["phone"])
    site_phones = free["website"].pop("phones", None) or []
    if free["phone"].get("state") == "ok":
        own = phone_ownership(row.get("phone") or "", site=site_phones, place=(ev.get("deep") or {}).get("phone", ""), record=(store or {}).get("phone", ""))
        if own:
            free["phone"] = {**free["phone"], **own}
    ev["website"] = free["website"]
    stages.extend(s for s in ("website", "email", "phone") if free.get(s) and free[s].get("state") not in (None, "none", "unchecked"))

    # E. contact email finder (optional)
    email = free["email"]
    found_email = ""
    # The finders look up a named person's own address. With no contact on the company, its longest-serving current director
    # from Companies House is looked up instead (reading the register is free; only a verified find is charged).
    contact = (row.get("contact_name") or "").strip()
    via = ""
    if ctx.find_emails and len(contact.split()) < 2:
        say(row, "Looking up a director on the company register", "finder")
        director = await _director_for(row, ctx, (store or {}).get("id") or link_id or "")
        if director:
            contact, via = director, "director"
    if ctx.find_emails and len(contact.split()) < 2:
        trail["finder"] = {"state": "skipped", "why": "no_contact"}
    if ctx.find_emails and len(contact.split()) >= 2:
        # The address we already hold for this company is used first when it is plainly the contact's
        # own and its mail server is real: nothing is paid for it.
        on_file = email.get("state") == "ok" and email_matches_person(row.get("email") or "", contact)
        if on_file and "finder" not in force:
            email = {**email, "note": "On file, matches the contact and the mail server looks right"}
            found = ""
            trail["finder"] = {"state": "skipped", "why": "email_on_file"}
        else:
            say(row, f"Looking for {contact}'s own email" if via else "Looking for this contact's own email", "finder")
            found = await _find_email(row, ctx, contact)
            trail["finder"] = {"state": "asked", "found": bool(found), "by": row.get("_finder", "") if found else "", "via": via}
            if on_file:
                trail["finder"]["forced"] = True
        found_email = found
        if found:
            findings.append({"field": "email", "value": found, "source": row.get("_finder", "Email finder")})
            stages.append("email_finder")
            spent["email"] = 1
            email = {"state": "verified" if found.lower() == (row.get("email") or "").lower() else "found", "found": found, "found_by": row.get("_finder", "Email finder"),
                     "note": "Confirmed" if found.lower() == (row.get("email") or "").lower() else f"A verified address was found: {found}"}

    confirmed_site = ev.pop("confirmed", None) or {}
    decision = decide(ev)
    live_info = live_evidence(free, ev)  # before the deep result is trimmed to found / not found
    if ev.get("deep"):
        ev["deep"] = {k: v for k, v in ev["deep"].items() if k in ("found", "state")}  # the verdict is made; Google's details are not kept
    out = {
        "verdict": decision["verdict"], "reasons": decision["reasons"], "stages": stages, "trail": trail,
        "email": email, "phone": free["phone"], "website": dict(free["website"]),
        "pending_registry": pending, "spent": spent,
        "checked_at": datetime.utcnow().isoformat() + "Z", "job_id": ctx.job_id, "checked_by": getattr(ctx, "by", ""),
    }
    if link_id:
        out["record_id"] = link_id
    out["live"] = live_info
    if findings:
        out["findings"] = findings
    if listing:
        out["listing"] = {k: listing[k] for k in ("url", "site", "kind", "confirmed", "why") if k in listing}
    fixes = build_fixes(row, ev.get("deep"), free, found_email, director=contact if via == "director" else "", confirmed=confirmed_site)
    if fixes:
        out["fixes"] = fixes
    return out


async def _check_person(row: Dict[str, Any], ctx: "Context", say) -> Dict[str, Any]:
    """A person with no company: nothing to look up in a register or on the web, so only their phone and email are checked."""
    say(row, "Checking this person's phone and email", "email,phone")
    free = await _free_checks(row, ctx)
    spent = {"registry": 0, "deep": 0, "email": 0, "phone": 0}
    stages: List[str] = []
    # A person: nothing to look up in our records, a register, on the web or with the finders. Only the phone is asked.
    trail: Dict[str, Dict[str, Any]] = {"records": {"state": "skipped", "why": "person"}}
    for step, on in (("register", getattr(ctx, "registry_sources", None)), ("web", getattr(ctx, "deep_ready", False)), ("finder", getattr(ctx, "find_emails", False))):
        if on:
            trail[step] = {"state": "skipped", "why": "person"}
    phone_before = dict(free["phone"])
    if getattr(ctx, "check_phones", False) and free["phone"].get("state") == "ok":
        say(row, "Confirming the phone number with the network", "phone")
        free["phone"], asked = await verify_phone(row, free["phone"], ctx)
        spent["phone"] = asked
        if free["phone"].get("verified") is not None:
            stages.append("phone_lookup")
    if getattr(ctx, "check_phones", False):
        trail["phone"] = phone_trail(phone_before, free["phone"])
    free["website"].pop("phones", None)
    stages.extend(s for s in ("email", "phone") if free.get(s) and free[s].get("state") not in (None, "none", "unchecked"))
    bad = free["email"].get("state") == "invalid" or free["phone"].get("state") == "invalid"
    return {"verdict": "person", "stages": stages, "trail": trail, "spent": spent, "email": free["email"], "phone": free["phone"], "website": {"state": "none"},
            "reasons": ["A person, not a company, so only the phone number and email were checked." + (" One of them doesn't look usable." if bad else "")],
            "pending_registry": False, "checked_at": datetime.utcnow().isoformat() + "Z", "job_id": ctx.job_id, "checked_by": getattr(ctx, "by", "")}


def phone_candidates(raw: str) -> List[str]:
    """The international forms worth asking the phone network about. A UK number saved without its
    leading 0 (7702 167658) would read as a foreign number, so the UK form is tried first."""
    from app.services.timezone_service import normalize_phone

    raw = (raw or "").strip()
    digits = re.sub(r"\D", "", raw)
    out: List[str] = []
    if raw and not raw.startswith(("+", "0")) and len(digits) == 10 and digits[0] in "123578":
        out.append("+44" + digits)
    plain = normalize_phone(raw)
    if plain and plain not in out:
        out.append(plain)
    return out


async def verify_phone(row: Dict[str, Any], state: Dict[str, Any], ctx: "Context") -> Tuple[Dict[str, Any], int]:
    """Ask the phone network (cached answers first, 30 days) whether the number is real and what kind
    of line it is. Returns the phone state and 1 when a paid lookup answered, else 0. A lookup that
    can't be reached leaves the format-only result as it was and is never charged."""
    from app.database import AsyncSessionLocal
    from app.services import number_check as NC

    best: Optional[Dict[str, Any]] = None
    asked = 0
    for e164 in phone_candidates(row.get("phone") or ""):
        item = NC.prepare([{"key": row["id"], "phone": e164, "names": [row["name"]]}], set())[0]
        if item["status"]:
            continue
        try:
            async with AsyncSessionLocal() as db:
                todo = NC.plan([item], await NC.cached_answers(db, [e164]))
            if todo:
                async with ctx.phone_sem:
                    answered = await NC.look_up(todo, client=ctx.phone_client)
                asked += answered
                if answered:
                    async with AsyncSessionLocal() as db:
                        await NC.remember(db, [item])
                        await db.commit()
        except Exception as err:
            logger.debug(f"[company_check] phone lookup skipped: {err}")
            continue
        best = item
        if item["status"] == "good":
            break
    if not best or best["status"] in ("", "couldnt_check", "bad_format", "duplicate"):
        return {**state, "verified": None, "note": "Couldn't reach the phone network, so only the format was checked"}, asked
    kind = {"mobile": "mobile", "landline": "landline", "voip": "internet line", "toll_free": "freephone"}.get(best["line_type"], "")
    if best["status"] == "not_working":
        return {"state": "invalid", "verified": False, "note": "The phone network doesn't know this number"}, asked
    if best["status"] == "good":
        net = best["carrier"]
        out = {"state": "ok", "verified": True, "line_type": best["line_type"], "carrier": net,
               "note": "Confirmed by the phone network" + (": " + kind if kind else "") + (" on " + net if net else "")}
        plain = re.sub(r"\D", "", row.get("phone") or "")
        if best["phone"].startswith("+44") and plain and not (row.get("phone") or "").strip().startswith(("+", "0")):
            out["suggest"] = "0" + best["phone"][3:]
            out["note"] += ", saved without its leading 0"
        return out, asked
    return {"state": "unconfirmed", "verified": False, "line_type": best["line_type"], "carrier": best["carrier"],
            "note": "The phone network has this number but not as a normal mobile or landline"}, asked


def _digits(raw: str) -> str:
    return re.sub(r"\D", "", raw or "")[-9:]


def _host(url: str) -> str:
    return re.sub(r"^https?://(www\.)?", "", (url or "").strip().lower()).split("/")[0]


def build_fixes(row: Dict[str, Any], deep: Optional[Dict[str, Any]], free: Dict[str, Any], found_email: str, director: str = "",
                confirmed: Optional[Dict[str, str]] = None) -> List[Dict[str, Any]]:
    """What the check learned that differs from what the user saved. A blank field it can fill is filled
    (kind "fill"). A value the user gave that looks wrong is never overwritten: it is offered as a fix
    (kind "fix") that stays open until accepted. Each entry keeps the original value beside the new one."""
    out: List[Dict[str, Any]] = []

    def add(field: str, old: str, new: str, why: str) -> None:
        out.append({"field": field, "from": old, "to": new, "kind": "fill" if not old else "fix", "applied": False, "why": why})

    # `deep` carries Google's phone and website for the verdict only. They are never turned into a fill or a fix: that would save Google's content.
    cur_phone = (row.get("phone") or "").strip()
    suggest = ((free.get("phone") or {}).get("suggest") or "").strip()
    if suggest and cur_phone and _digits(suggest) == _digits(cur_phone) and suggest != cur_phone:
        add("phone", cur_phone, suggest, (free["phone"].get("note") or "The phone network confirms this number with its leading 0"))
    for fld in ("website", "phone"):  # only what the company's own site printed (web_harness.confirm_place), and only into a blank field
        val = ((confirmed or {}).get(fld) or "").strip()
        if val and not (row.get(fld) or (row.get("domain") if fld == "website" else "") or "").strip():
            add(fld, "", val, "Found by a web search and confirmed on the company's own website")
    cur_email = (row.get("email") or "").strip()
    if found_email and found_email.lower() != cur_email.lower():
        add("email", cur_email, found_email.lower(), "A verified address was found for this contact")
    if found_email and director and not (row.get("contact_name") or "").strip():
        # The director whose address was found becomes the contact: filled with the email when the email is filled, otherwise
        # offered beside it, so a company never shows a director's name next to someone else's address without being asked.
        out.append({"field": "contact_name", "from": "", "to": director, "kind": "fill" if not cur_email or found_email.lower() == cur_email.lower() else "fix",
                    "applied": False, "why": "A director on the company register, whose own email was found"})
    return out


def contact_gap(row: Dict[str, Any], store: Optional[Dict[str, Any]]) -> List[str]:
    """Which of phone and website neither the company's own row nor our records hold."""
    out = []
    if not ((row.get("phone") or "").strip() or ((store or {}).get("phone") or "").strip()):
        out.append("phone")
    if not ((row.get("website") or row.get("domain") or "").strip() or ((store or {}).get("website") or "").strip()):
        out.append("website")
    return out


def director_contact(officers: Any) -> str:
    """The person to look up when a company has no contact: its longest-serving current director who is a person (not a firm),
    as "First Last". "" when there is none."""
    from app.services.company_contacts import active_officers, split_officer_name

    people = [o for o in active_officers(officers if isinstance(officers, list) else []) if "director" in str(o.get("role") or "").lower()]
    people.sort(key=lambda o: str(o.get("appointed_on") or "9999"))  # longest serving first: in a small company, usually the owner
    for o in people:
        name = split_officer_name(o.get("name") or "")
        if name["first_name"] and name["last_name"]:
            return f"{name['first_name']} {name['last_name']}"
    return ""


async def _director_for(row: Dict[str, Any], ctx: "Context", record_id: str) -> str:
    """The director to look up for a company with no contact (director_contact). The officers kept on its register record are used;
    a record that has never had its officers read gets them from the register now (free) when the register is part of the run,
    and they are kept for next time. Never raises."""
    from app.database import AsyncSessionLocal
    from app.models.models import BusinessRecord
    from app.services import company_contacts as CO
    from app.services import data_source_connector as connector

    rec_id = row.get("business_record_id") or record_id
    if not rec_id:
        return ""
    try:
        async with AsyncSessionLocal() as db:
            biz = await db.get(BusinessRecord, rec_id)
            if not biz:
                return ""
            if isinstance(biz.officers, list) and (biz.officers or biz.people_checked_at):
                return director_contact(biz.officers)
            src = next((s for s in (getattr(ctx, "registry_sources", None) or []) if (s.config or {}).get("officers_endpoint")), None)
            if not src or not biz.registration_number:
                return ""
            pace = (getattr(ctx, "paces", None) or {}).get(src.id)
            if pace:
                await pace.wait(REGISTRY_MIN_GAP_S)
            got = await connector.fetch_people(src, biz.registration_number)
            people = got.get("officers") or []
            for o in people:
                o["v"] = CO.PEOPLE_V
            biz.officers = people
            biz.people_checked_at = datetime.utcnow()
            from app.services import registry_docs

            await registry_docs.save(db, biz.registration_number, got.get("docs") or {}, source_id=src.id)
            await db.commit()
            return director_contact(people)
    except Exception as err:
        logger.warning(f"[company_check] director lookup skipped for {row.get('name')}: {err}")
        return ""


async def _free_checks(row: Dict[str, Any], ctx: "Context") -> Dict[str, Any]:
    async def web():
        async with ctx.web_sem:
            return await website_state(row.get("website") or row.get("domain") or "", row["name"])

    async def mail():
        addr = (row.get("email") or "").strip()
        if not addr:
            return {"state": "none"}
        ok, domain = email_shape(addr)
        if not ok:
            return {"state": "invalid", "note": "Not a valid email address"}
        async with ctx.dns_sem:
            st = await email_domain_state(domain)
        if st == "invalid":
            return {"state": "invalid", "note": "That email's domain can't receive mail"}
        if st == "ok":
            return {"state": "ok", "note": "Personal address" if domain in _WEBMAIL else "Format and mail server look right"}
        return {"state": "unchecked", "note": "Couldn't check the mail server"}

    w, m = await asyncio.gather(web(), mail())
    p = phone_shape(row.get("phone") or "")
    return {"website": w, "email": m, "phone": {"state": p, "note": "Not a usable number" if p == "invalid" else ""}}


async def _find_email(row: Dict[str, Any], ctx: "Context", contact: str = "") -> str:
    from app.database import AsyncSessionLocal
    from app.services.enrichment_waterfall import lookup_person_waterfall

    parts = (contact or row.get("contact_name") or "").split()
    async with ctx.email_sem:
        try:
            async with AsyncSessionLocal() as db:
                res = await lookup_person_waterfall(db, ctx.org_id, parts[0], " ".join(parts[1:]), row["name"], row.get("domain") or "", bill=False, only=getattr(ctx, "finders", None))
        except Exception as err:
            logger.warning(f"[company_check] email finder failed for {row['name']}: {err}")
            return ""
    # Only an address the provider actually verified. A "catch-all" answer is a pattern guess at a domain that accepts any address.
    if res.get("found") and res.get("verification_status") == "verified":
        row["_finder"] = finder_label(res.get("source"))  # which finder answered, known from the call itself
        return res.get("email", "")
    return ""


def nothing_new(result: Dict[str, Any]) -> bool:
    """True when the web was searched for this company and nothing was found: no web research hit, no deep-search hit, no email, no social page."""
    sp = result.get("spent") or {}
    return "web" in sp and not (sp.get("web") or sp.get("deep") or sp.get("email") or sp.get("social"))


def finder_label(source: Any) -> str:
    """The name shown beside an email a finder returned. Apollo is named (the owner asked, 2026-12-01); any other finder is just "Email finder"."""
    return "Apollo" if str(source or "").lower().startswith("apollo") else "Email finder"


class Context(SimpleNamespace):
    """What one run shares: which checks are available, who pays, and the polite-speed limits."""


# ── a run over a whole list ──────────────────────────────────────────────────────────────────────
def _account_row(a) -> Dict[str, Any]:
    return {"id": a.id, "name": a.name or "", "website": a.website or "", "domain": a.domain or "", "phone": a.phone or "",
            "email": a.email or "", "contact_name": a.contact_name or "", "region": a.region or "",
            "business_record_id": a.business_record_id or "", "researched": page_identity.researched(a),
            "registration_number": getattr(a, "registration_number", "") or "", "postcode": getattr(a, "postcode", "") or "",
            "linkedin_url": getattr(a, "linkedin_url", "") or ""}


async def live_sources() -> List[Any]:
    """The registers that can be asked directly and are ready (a key saved where one is needed)."""
    from sqlalchemy import select

    from app.core.tenancy import system_scope
    from app.database import AsyncSessionLocal
    from app.models.models import DataSource

    with system_scope():
        async with AsyncSessionLocal() as db:
            rows = (await db.execute(select(DataSource).where(DataSource.kind == "api", DataSource.status == "active"))).scalars().all()
    out = []
    for s in rows:
        cfg = s.config or {}
        if not (cfg.get("search_endpoint") and cfg.get("search_field_map")):
            continue
        if s.auth_type not in ("none", "", None) and not s.api_key and s.id != CH_SOURCE:  # a company's own key may stand in for ours
            continue
        out.append(SimpleNamespace(id=s.id, name=s.name, kind=s.kind, base_url=s.base_url, auth_type=s.auth_type, api_key=s.api_key,
                                   config=dict(cfg), min_delay_ms=s.min_delay_ms or 0))
    out = await with_own_register_key(out)
    out = [s for s in out if s.auth_type in ("none", "", None) or s.api_key]
    out.sort(key=lambda s: (0 if "registration_number" in (s.config.get("search_field_map") or {}) else 1, s.id))
    return out


CH_SOURCE = "ds_companies_house"


async def own_register_key() -> str:
    """The Companies House key this company saved itself (Data sources > directors and owners), or ""."""
    from app.services.enrichment_service import own_key

    return await own_key("companies house")


async def with_own_register_key(sources: List[Any]) -> List[Any]:
    """The key a user-facing register look-up uses, in place of the one the background people job uses: the company's own Companies House
    key when it saved one, else the platform's separate look-up key (Data sources > Edit). Our main key is never changed: the Companies House
    source comes back as a copy carrying the other key."""
    from app.services.secret_box import open_secret

    mine = await own_register_key()
    keep = ("id", "name", "kind", "base_url", "auth_type", "config", "min_delay_ms", "provides_fields")
    out = []
    for s in sources:
        if s.id != CH_SOURCE:
            out.append(s)
            continue
        cfg = dict(getattr(s, "config", None) or {})
        key = mine or open_secret(cfg.pop("lookup_api_key", ""))
        if not key:
            out.append(s)
            continue
        out.append(SimpleNamespace(**{k: (cfg if k == "config" else getattr(s, k, None)) for k in keep}, api_key=key))
    return out


def price_parts(rates: Dict[str, Dict[str, Any]], rows: int, with_contact: int, *, registry: bool, deep: bool, email: bool, web_rows: int = 0, phone_rows: int = 0, social_pages: int = 0, tps_numbers: int = 0) -> Dict[str, int]:
    """The most a run could cost, in whole credits, per paid step (a run is charged once per step,
    rounded up). Used for the cost shown before the run and for the credits held while it runs."""
    import math

    def cost(item: str, n: int) -> int:
        return int(math.ceil(n * float(rates[item]["credits"]))) if n > 0 and item in rates else 0

    out = {"registry": 0,  # the register check is free: it reads our own copy first and the public register after
           "deep": cost("google_deep_search", rows) if deep else 0,
           "email": cost("check_email", with_contact) if email else 0,
           "web": cost("lead_lookup", web_rows),
           "phone": int(math.ceil(phone_rows / 5 * float(rates["lead_phone_check"]["credits"]))) if phone_rows > 0 and "lead_phone_check" in rates else 0,
           "social": cost("lead_social", social_pages),
           # TPS/CTPS screening, when ticked: charged per 5 numbers that get an answer, like the TPS check on its own
           "tps": int(math.ceil(tps_numbers / 5 * float(rates["lead_tps_check"]["credits"]))) if tps_numbers > 0 and "lead_tps_check" in rates else 0}
    out["total"] = out["registry"] + out["deep"] + out["email"] + out["web"] + out["phone"] + out["social"] + out["tps"]
    return out
