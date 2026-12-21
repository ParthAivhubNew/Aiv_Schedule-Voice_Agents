"""The shared LinkedIn people store: people whose public profile a user had open in the browser extension.

The extension reads the open profile (name, headline, current title and company, location, address) and sends it here. Every organisation
then finds that person already known. Name, title and company are free to see. A work email is found once per organisation (through the
email finder, whose shared cache is person_cache) and charged only when found; after that it shows free to that organisation.

Reads come from any signed-in user, so nothing here trusts them blindly: only /in/ profile addresses are accepted, every field is cut to
size, a read never blanks a value already held, and the same organisation re-reading a profile within READ_GAP is not counted again."""
from __future__ import annotations

import logging
import re
import time
import uuid
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import unquote, urlparse

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import BusinessRecord, CompanyContactPoint, LeadAccount, LinkedInPerson, LinkedInPersonReveal

logger = logging.getLogger(__name__)

READ_GAP = timedelta(minutes=3)
MISS_RETRY = timedelta(days=30)
LICENSED_FOUND_DAYS, LICENSED_MISS_DAYS = 90, 7
ORG_READS_PER_MINUTE = 40
FIELDS = {"name": 120, "headline": 220, "title": 160, "company_name": 160, "location": 120}
_SLUG = re.compile(r"^/in/([^/?#]+)", re.I)
_ORG_READS: Dict[str, List[float]] = {}


class LinkedInError(Exception):
    pass


def profile_key(url: str) -> Tuple[str, str]:
    """(lower-cased unquoted slug, display address) of a LinkedIn profile, or ("", "") when it is not a person's profile."""
    p = urlparse(str(url or "").strip())
    host = (p.netloc or "").lower()
    if not (host == "linkedin.com" or host.endswith(".linkedin.com")):
        return "", ""
    m = _SLUG.match(p.path or "")
    if not m:
        return "", ""
    slug = unquote(m.group(1)).strip().lower()
    if not slug or len(slug) > 100 or any(c in slug for c in " <>\"'"):
        return "", ""
    return slug, f"https://www.linkedin.com/in/{m.group(1)}"


def company_page(url: str) -> str:
    from app.services import linkedin_lookup as LI

    clean = LI.clean_url(url)
    return clean if "/company/" in clean else ""


def clip(value: Any, size: int) -> str:
    return " ".join(str(value or "").split())[:size]


def split_name(name: str) -> Tuple[str, str]:
    words = [w for w in re.sub(r"\([^)]*\)", " ", name or "").replace(",", " ").split() if w.strip(".")]
    if len(words) < 2:
        return (words[0] if words else ""), ""
    return words[0], words[-1]


_HONORIFICS = {"mr", "mrs", "ms", "miss", "mx", "dr", "sir", "dame", "prof", "lord", "lady", "rev"}
_COMPANY_ENDINGS = {"ltd", "limited", "plc", "llp", "lp", "inc", "llc", "co", "uk", "the", "group", "holdings"}


def _nice(word: str) -> str:
    if not word or not (word.isupper() or word.islower()):
        return word
    return "-".join(p[:1].upper() + p[1:].lower() for p in word.split("-"))


def register_name(name: str) -> Tuple[str, str]:
    """(first, last) in normal case from a register name ("MEHTA, Hemantkumar Bhupatrai" -> Hemantkumar, Mehta) or a plain one."""
    raw = re.sub(r"\([^)]*\)", " ", name or "")
    if "," in raw:
        last, rest = raw.split(",", 1)
        firsts = [w for w in rest.split() if w.strip(".") and w.lower().strip(".") not in _HONORIFICS]
        first, last = (firsts[0] if firsts else ""), " ".join(last.split())
    else:
        words = [w for w in raw.split() if w.lower().strip(".") not in _HONORIFICS]
        first, last = split_name(" ".join(words))
    return _nice(first.strip(".")), _nice(last)


def same_full_name(a: str, b: str) -> bool:
    """The same first and last name, whichever way round each is written (register style or as on LinkedIn)."""
    fa, la = register_name(a)
    fb, lb = register_name(b)
    return bool(fa and la) and fa.lower() == fb.lower() and la.lower() == lb.lower()


def linkedin_search_url(first: str, last: str, company: str) -> str:
    """A LinkedIn people search for one person: their first and last name and the company's main words, no register clutter."""
    from urllib.parse import quote

    words = [w for w in re.findall(r"[A-Za-z0-9&'-]+", company or "") if w.lower() not in _COMPANY_ENDINGS][:3]
    words = [_nice(w) for w in words]
    return "https://www.linkedin.com/search/results/people/?keywords=" + quote(" ".join([first, last, *words]).strip())


async def find_known(db: AsyncSession, name: str, business_id: str) -> Optional[LinkedInPerson]:
    """Someone at this company whose LinkedIn profile we already hold, by first and last name."""
    first, last = register_name(name)
    if not first or not last or not business_id:
        return None
    rows = (await db.execute(select(LinkedInPerson).where(LinkedInPerson.business_id == business_id, LinkedInPerson.suppressed.is_(False),
                                                          func.lower(LinkedInPerson.last_name) == last.lower()).limit(20))).scalars().all()
    return next((p for p in rows if (p.first_name or "").lower() == first.lower()), None)


def clean_read(data: Dict[str, Any]) -> Dict[str, str]:
    """What a page read may set, cut to size. The title falls back to the headline's first part ("Director at Acme")."""
    out = {k: clip(data.get(k), n) for k, n in FIELDS.items()}
    out["company_linkedin"] = company_page(data.get("company_linkedin") or "")
    if not out["title"] and out["headline"]:
        out["title"] = clip(re.split(r"\s+(?:at|@)\s+|\s+\|\s+", out["headline"], maxsplit=1)[0], FIELDS["title"])
    if not out["company_name"] and out["headline"]:
        m = re.search(r"\s(?:at|@)\s+([^|]+)", out["headline"])
        if m:
            out["company_name"] = clip(m.group(1), FIELDS["company_name"])
    return out


def org_may_read(org_id: str, now: Optional[float] = None) -> bool:
    """A cap on how many profiles one organisation can send a minute: a person reading pages is far below it, a script is not."""
    now = now or time.time()
    recent = [t for t in _ORG_READS.get(org_id, []) if now - t < 60]
    if len(recent) >= ORG_READS_PER_MINUTE:
        _ORG_READS[org_id] = recent
        return False
    _ORG_READS[org_id] = [*recent, now]
    return True


def same_person_name(a: str, b: str) -> bool:
    words = lambda v: {w for w in re.split(r"[^\w]+", (v or "").lower()) if len(w) > 1}
    return bool(words(a) & words(b))


def merge_read(person: LinkedInPerson, read: Dict[str, str]) -> bool:
    """Fill or refresh fields from a page read. An empty read value never blanks a held one. A read whose name shares no word with the
    name held is ignored whole: it is the last profile's page still on screen, or someone sending made-up details. True when anything changed."""
    if person.name and read.get("name") and not same_person_name(person.name, read["name"]):
        return False
    changed = False
    sources = dict(person.sources or {})
    for field, value in read.items():
        if value and value != (getattr(person, field) or ""):
            setattr(person, field, value)
            sources[field] = "page"
            changed = True
    if changed:
        first, last = split_name(person.name)
        person.first_name, person.last_name = first or person.first_name, last or person.last_name
        person.sources = sources
    return changed


async def record_read(db: AsyncSession, data: Dict[str, Any], org_id: str, limited: bool = True) -> LinkedInPerson:
    slug, url = profile_key(data.get("url") or "")
    if not slug:
        raise LinkedInError("That isn't a LinkedIn profile address.")
    read = clean_read(data)
    if not read["name"]:
        raise LinkedInError("The profile's name couldn't be read. Scroll to the top of the profile and try again.")
    person = (await db.execute(select(LinkedInPerson).where(LinkedInPerson.slug == slug))).scalars().first()
    now = datetime.utcnow()
    if person is None:
        from sqlalchemy.exc import IntegrityError

        person = LinkedInPerson(slug=slug, url=url, first_seen_at=now, last_seen_at=now, seen_count=0, sources={})
        try:
            async with db.begin_nested():  # two first reads of the same profile at once: the second uses the row the first made
                db.add(person)
                await db.flush()
        except IntegrityError:
            person = (await db.execute(select(LinkedInPerson).where(LinkedInPerson.slug == slug))).scalars().first()
    if person.suppressed:
        return person
    fresh_again = person.last_read_org == org_id and person.last_seen_at and now - person.last_seen_at < READ_GAP
    if not fresh_again:
        if limited and not org_may_read(org_id):
            raise LinkedInError("Too many profiles read in a minute. Wait a moment and open the profile again.")
        company_before = (person.company_name, person.company_linkedin)
        from_button = bool(clip(data.get("company_name"), 160))
        if not from_button and person.company_name:
            read["company_name"] = ""  # a company guessed from the headline never replaces one we hold
        merge_read(person, read)
        if (person.company_name, person.company_linkedin) != company_before:
            person.business_id, person.domain = None, ""  # moved company: match it again
            if from_button and company_before[0] and person.company_name and not names_fit(company_before[0], person.company_name):
                await tell_job_change(person, company_before[0])
        person.seen_count = (person.seen_count or 0) + 1
        person.last_seen_at, person.last_read_org = now, org_id
    await resolve_company(db, person)
    await db.flush()
    return person


async def resolve_company(db: AsyncSession, person: LinkedInPerson) -> Optional[BusinessRecord]:
    """The company store record for the person's current company: by its LinkedIn page first, then by the exact plain name."""
    if person.business_id:
        return (await db.execute(select(BusinessRecord).where(BusinessRecord.id == person.business_id))).scalars().first()
    biz = None
    if person.company_linkedin:
        from app.services import contact_points as CP

        norm = CP.norm("linkedin", person.company_linkedin)
        if norm:
            row = (await db.execute(select(CompanyContactPoint.business_record_id).where(CompanyContactPoint.kind == "linkedin",
                                                                                         CompanyContactPoint.norm == norm).limit(1))).first()
            if row:
                biz = (await db.execute(select(BusinessRecord).where(BusinessRecord.id == row[0]))).scalars().first()
                if biz is not None and person.company_name and not names_fit(person.company_name, biz.name):
                    biz = None  # the page's company link can be a past employer's: the current company's name decides
    if biz is None:
        for name in current_company_names(person.company_name, person.headline):
            biz = await _by_name(db, name)
            if biz is not None:
                break
    if biz is None and person.domain:
        biz = await by_domain(db, person.domain)
    if biz is not None:
        from app.services import enrichment_service as ES

        person.business_id = biz.id
        person.domain = biz.domain or ES._host_of(biz.website or "") or ""
    return biz


_FORMERLY = re.compile(r"\s+(?:formerly|previously)(?:\s+known\s+as)?\b.*$|\s*\((?:formerly|previously)[^)]*\)|\s*\+\s*\d+\s+more$|\s+·.*$", re.I)


def current_company_names(company: str, headline: str = "") -> List[str]:
    """Names to try for the person's company: the profile's company without "formerly known as …", then the one in "… at Acme" in the headline."""
    out: List[str] = []
    for raw in (company or "", (re.search(r"\bat\s+(.+)$", headline or "", re.I) or [None, ""])[1]):
        name = clip(_FORMERLY.sub("", raw or "").strip(" ,.-"), 160)
        if len(name) >= 2 and name.lower() not in [n.lower() for n in out]:
            out.append(name)
    return out


def names_fit(shown: str, registered: str) -> bool:
    """Is the company name a profile shows the registered name, ignoring case, spacing and endings like Ltd."""
    from app.services import guardrail as G
    from app.services import search_recipe as R

    want = G.squash(R.plain_name(shown) or shown)
    return bool(want) and G.squash(R.plain_name(registered) or registered) == want


async def _by_name(db: AsyncSession, name: str) -> Optional[BusinessRecord]:
    from app.services import business_records as BR

    try:
        found = await BR.search_filtered(db, {"name_contains": name}, limit=5, stats=False, broaden=False, apply_policy=False)
    except ValueError:
        return None
    return next((b for b in found["rows"] if names_fit(name, b.name)), None)


def work_domain(email: str) -> str:
    from app.services.inbound_forms import FREE_EMAIL

    domain = (email or "").rsplit("@", 1)[-1].strip().lower() if "@" in (email or "") else ""
    return "" if not domain or domain in FREE_EMAIL else domain


async def by_domain(db: AsyncSession, domain: str) -> Optional[BusinessRecord]:
    domain = (domain or "").strip().lower().removeprefix("www.")
    if not domain:
        return None
    return (await db.execute(select(BusinessRecord).where(BusinessRecord.domain.in_([domain, "www." + domain]))
                             .order_by(BusinessRecord.rank_score.desc().nullslast()).limit(1))).scalars().first()


async def saved_for(db: AsyncSession, person: LinkedInPerson, biz: Optional[BusinessRecord], email: str) -> Optional[LeadAccount]:
    """This organisation's saved lead for the person: by their company record, then their profile address, their email, or their company's domain."""
    if biz is not None:
        row = (await db.execute(select(LeadAccount).where(LeadAccount.business_record_id == biz.id).limit(1))).scalars().first()
        if row is not None:
            return row
    tries = [LeadAccount.linkedin_url == person.url] if person.url else []
    if email:
        tries.append(LeadAccount.email == email)
    domain = (biz.domain if biz is not None else "") or person.domain or work_domain(email)
    if domain:
        tries.append(LeadAccount.domain == domain.lower().removeprefix("www."))
    for cond in tries:
        row = (await db.execute(select(LeadAccount).where(cond).limit(1))).scalars().first()
        if row is not None:
            return row
    return None


async def reveals_of(db: AsyncSession, person_id: str) -> Dict[str, LinkedInPersonReveal]:
    rows = (await db.execute(select(LinkedInPersonReveal).where(LinkedInPersonReveal.person_id == person_id))).scalars().all()
    return {r.kind: r for r in rows}


async def card(db: AsyncSession, person: LinkedInPerson) -> Dict[str, Any]:
    """The person as the panel shows them to this organisation (the session's organisation filter limits the reveals and leads read)."""
    if person.suppressed:
        return {"id": person.id, "suppressed": True}
    from app.services import org_rules

    got = await reveals_of(db, person.id)
    email = got.get("email")
    missed = got.get("missed_email")
    biz = await resolve_company(db, person)
    if biz is None and email is not None:
        biz = await by_domain(db, work_domain(email.value))  # this organisation's found email; not kept on the shared person
    excluded = biz is not None and biz.id in await org_rules.excluded_record_ids(db, [biz.id])
    if excluded:
        biz = None  # the organisation's exclusion list holds here too
    saved = None if excluded else await saved_for(db, person, biz, email.value if email else "")
    company = None
    if biz is None and saved is not None:
        company = {"id": "", "name": saved.name, "website": saved.website or "", "domain": saved.domain or "", "phone": saved.phone or "",
                   "status": "", "industry": saved.industry or "", "about": "", "size": "", "founded": "",
                   "registration_number": saved.registration_number or "", "address": saved.address or "",
                   "saved": {"id": saved.id, "stage": saved.stage or ""}}
    if biz is not None:
        from app.services import data_policy as DP

        gone = DP.restricted_fields(biz)
        company = {"id": biz.id, "name": biz.name, "website": biz.website or "", "domain": biz.domain or "",
                   "phone": "" if "phone" in gone else (biz.phone or ""), "status": biz.status or "", "industry": biz.industry or "",
                   "about": (biz.description or "")[:280], "size": biz.size_band or "", "founded": biz.incorporation_date or "",
                   "registration_number": biz.registration_number or "", "address": "" if "address" in gone else (biz.address or ""),
                   "saved": {"id": saved.id, "stage": saved.stage or ""} if saved else None}
    phone = got.get("phone")
    asked = got.get("pending_phone")
    return {
        "id": person.id, "url": person.url, "name": person.name, "first_name": person.first_name, "last_name": person.last_name,
        "headline": person.headline, "title": person.title, "company_name": person.company_name, "company_linkedin": person.company_linkedin,
        "location": person.location, "company": company, "email": email.value if email else "", "email_status": email.status if email else "",
        "email_missed": bool(missed and not email and missed.created_at and datetime.utcnow() - missed.created_at < MISS_RETRY),
        "seen_count": person.seen_count or 0, "last_seen": person.last_seen_at.isoformat() + "Z" if person.last_seen_at else "",
        "can_find_email": bool(person.first_name and person.last_name and (person.domain or person.company_name)),
        "phone": phone.value if phone else "", "phone_kind": phone.status if phone else "",
        "phone_pending": bool(asked and not phone and asked.created_at and datetime.utcnow() - asked.created_at < PHONE_WAIT),
        "phone_missed": bool(got.get("missed_phone") and not phone),
    }


PHONE_WAIT = timedelta(hours=6)  # how long a mobile request may stay unanswered before it can be asked again
PHONE_KIND = "person_phone"


async def find_phone(db: AsyncSession, person: LinkedInPerson, org_id: str, hook_base: str) -> Dict[str, Any]:
    """Asks the licensed business data for the person's direct or mobile number. The answer comes back later to a signed web hook
    (hook_base + token), so this returns pending; the credits are taken only when a number arrives."""
    from app.public_api import links

    if person.suppressed:
        raise LinkedInError("This person can't be shown.")
    got = await reveals_of(db, person.id)
    if got.get("phone"):
        return {"found": True, "phone": got["phone"].value, "kind": got["phone"].status, "charged": False}
    missed = got.get("missed_phone")
    if missed and missed.created_at and datetime.utcnow() - missed.created_at < MISS_RETRY:
        return {"found": False, "detail": "No number was found for this person. We'll be able to look again after 30 days."}
    asked = got.get("pending_phone")
    if asked and asked.created_at and datetime.utcnow() - asked.created_at < PHONE_WAIT:
        return {"found": False, "pending": True, "detail": "Asked. The number usually arrives within a few minutes: open the profile again to see it."}
    from app.services.credits import can_start

    ok, why = await can_start(db, "lead_phone")
    if not ok:
        return {"found": False, "error": "insufficient_credits", "detail": why}
    import httpx

    from app.services import apollo_pool

    hook = hook_base.rstrip("/") + "/" + links.make_token(PHONE_KIND, person.id, org_id, ttl_s=3 * 86400)
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            res = await apollo_pool.call(client, "post", "https://api.apollo.io/api/v1/people/match",
                                         json={"linkedin_url": person.url, "reveal_personal_emails": False, "reveal_phone_number": True, "webhook_url": hook},
                                         headers={"Cache-Control": "no-cache"}, purpose="linkedin_phone", looked_for=person.name, found=lambda j: bool((j or {}).get("person")))
    except Exception as err:
        logger.warning("phone request failed: %s", err)
        return {"found": False, "detail": "The number could not be asked for just now. Try again in a minute."}
    if res is None or getattr(res, "status_code", 0) != 200:
        return {"found": False, "detail": "The number could not be asked for just now. Try again in a minute."}
    if asked is not None:
        await db.delete(asked)
    db.add(LinkedInPersonReveal(org_id=org_id, person_id=person.id, kind="pending_phone"))
    await db.commit()
    return {"found": False, "pending": True, "detail": "Asked. The number usually arrives within a few minutes: open the profile again to see it."}


def _best_number(payload: Dict[str, Any]) -> tuple:
    people = payload.get("people") or ([payload.get("person")] if payload.get("person") else [])
    numbers = [n for p in people if isinstance(p, dict) for n in (p.get("phone_numbers") or []) if isinstance(n, dict)]
    ranked = sorted(numbers, key=lambda n: {"mobile": 0, "direct_dial": 1}.get(str(n.get("type_cd") or n.get("type") or ""), 2))
    for n in ranked:
        value = str(n.get("sanitized_number") or n.get("raw_number") or "").strip()
        if value:
            return value[:40], str(n.get("type_cd") or n.get("type") or "")[:20]
    return "", ""


async def take_phone(db: AsyncSession, person_id: str, org_id: str, payload: Dict[str, Any]) -> bool:
    """The licensed data's answer for one person: keeps the number for the organisation that asked and charges it once, or remembers
    that none was found (asked again after 30 days). Returns whether a number was kept."""
    from app.services.credits import charge

    got = await reveals_of(db, person_id)
    if got.get("phone"):
        return True
    if got.get("pending_phone"):
        await db.delete(got["pending_phone"])
    value, kind = _best_number(payload or {})
    if not value:
        db.add(LinkedInPersonReveal(org_id=org_id, person_id=person_id, kind="missed_phone"))
        await db.commit()
        return False
    db.add(LinkedInPersonReveal(org_id=org_id, person_id=person_id, kind="phone", value=value, status=kind))
    await charge(db, "lead_phone", 1, ref=person_id, note="Mobile number found", idem=f"lead_phone:{person_id}")
    await db.commit()
    return True


async def _licensed_domain(db: AsyncSession, person: LinkedInPerson) -> str:
    """The company's web address from the licensed business data, looked up by the profile address. Asked at most every 90 days
    (7 after a miss), and only when an email is being found (a paid action), so reading profiles never costs a lookup."""
    seen = (person.lookups or {}).get("licensed") or {}
    try:
        age = datetime.utcnow() - datetime.fromisoformat(str(seen.get("at", "")).rstrip("Z"))
    except ValueError:
        age = None
    if age is not None and age < timedelta(days=LICENSED_FOUND_DAYS if seen.get("found") else LICENSED_MISS_DAYS):
        return str(seen.get("domain") or "")
    import httpx

    from app.services import apollo_pool

    domain, org_name = "", ""
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            res = await apollo_pool.call(client, "post", "https://api.apollo.io/api/v1/people/match", json={"linkedin_url": person.url, "reveal_personal_emails": False},
                                         headers={"Cache-Control": "no-cache"}, purpose="linkedin_person", looked_for=person.name,
                                         found=lambda j: bool((((j or {}).get("person") or {}).get("organization") or {}).get("primary_domain")))
        if res is not None and getattr(res, "status_code", 0) == 200:
            org = ((res.json() or {}).get("person") or {}).get("organization") or {}
            domain, org_name = str(org.get("primary_domain") or "")[:200], clip(org.get("name"), FIELDS["company_name"])
    except Exception as err:  # a failed lookup is not remembered
        logger.warning("licensed linkedin lookup failed: %s", err)
        return ""
    lookups = dict(person.lookups or {})
    lookups["licensed"] = {"at": datetime.utcnow().isoformat() + "Z", "found": bool(domain), "domain": domain}
    person.lookups = lookups
    if domain and not person.domain:
        person.domain = domain
        person.sources = {**(person.sources or {}), "domain": "licensed"}
    if org_name and not person.company_name:
        person.company_name = org_name
        person.sources = {**(person.sources or {}), "company_name": "licensed"}
    return domain


async def find_email(db: AsyncSession, person: LinkedInPerson, org_id: str) -> Dict[str, Any]:
    """The person's work email for this organisation: free when it already found it, else the email finder (charged only when found)."""
    from app.services.enrichment_waterfall import lookup_person_waterfall

    if person.suppressed:
        raise LinkedInError("This person can't be shown.")
    got = await reveals_of(db, person.id)
    if got.get("email"):
        return {"found": True, "email": got["email"].value, "status": got["email"].status, "charged": False}
    missed = got.get("missed_email")
    if missed and missed.created_at and datetime.utcnow() - missed.created_at < MISS_RETRY:
        return {"found": False, "charged": False, "detail": "No email found for this person. We'll be able to look again after 30 days."}
    if not (person.first_name and person.last_name):
        raise LinkedInError("Both a first and a last name are needed to find an email.")
    from app.services.credits import can_start

    ok, why = await can_start(db, "lead_email")  # before any paid lookup, so an organisation with no credits costs nothing
    if not ok:
        return {"found": False, "charged": False, "error": "insufficient_credits", "detail": why}
    domain = person.domain
    if not domain:
        domain = await _licensed_domain(db, person)
        await db.commit()  # the licensed answer is kept even if the finder fails below, so it is never paid for twice
    if not (domain or person.company_name):
        raise LinkedInError("The person's company isn't known, so their email can't be looked for.")
    from app.services import enrichment_waterfall as EW
    from app.services import optouts as OO

    result = await lookup_person_waterfall(db=db, org_id=org_id, first_name=person.first_name, last_name=person.last_name,
                                           company_name=person.company_name, domain=domain, mission_id=None, prospect_id=None, bill=False)
    if result.get("error"):
        return {"found": False, "charged": False, "error": result["error"], "detail": result.get("detail", "")}
    if missed is not None:
        await db.delete(missed)
        await db.flush()
    if result.get("found") and result.get("email") and (await OO.blocked(db, [result["email"]], []))[0]:
        result = {"found": False}  # the person opted out: never shown, never charged
    if result.get("found") and result.get("email"):
        p = {"first_name": person.first_name, "last_name": person.last_name, "company": person.company_name, "domain": EW._domain_of(domain)}
        await EW._charge_company_email(db, p, f"{person.first_name} {person.last_name} @ {p['domain'] or p['company']}")
        status = str(result.get("verification_status") or result.get("status") or "")
        db.add(LinkedInPersonReveal(org_id=org_id, person_id=person.id, kind="email", value=str(result["email"])[:200], status=status[:20]))
        await db.commit()
        return {"found": True, "email": result["email"], "status": status, "charged": True}
    db.add(LinkedInPersonReveal(org_id=org_id, person_id=person.id, kind="missed_email"))
    await db.commit()
    return {"found": False, "charged": False, "detail": "No email found for this person. Nothing was charged."}


async def company_by_page(db: AsyncSession, url: str) -> Optional[BusinessRecord]:
    """The company store record whose LinkedIn company page is this one."""
    from app.services import contact_points as CP

    page = company_page(url)
    norm = CP.norm("linkedin", page) if page else ""
    if not norm:
        return None
    row = (await db.execute(select(CompanyContactPoint.business_record_id).where(CompanyContactPoint.kind == "linkedin", CompanyContactPoint.norm == norm).limit(1))).first()
    return (await db.execute(select(BusinessRecord).where(BusinessRecord.id == row[0]))).scalars().first() if row else None


async def by_address(db: AsyncSession, url: str) -> Dict[str, Any]:
    """What we hold for a pasted LinkedIn address: a person's profile gives the person (when they were read before) and their company;
    a company page gives the company. Nothing is fetched from LinkedIn and nothing is charged."""
    from app.services import org_rules

    slug, _ = profile_key(url)
    out: Dict[str, Any] = {"kind": "person" if slug else ("company" if company_page(url) else ""), "person": None, "business_id": "", "business_name": ""}
    biz = None
    if slug:
        person = (await db.execute(select(LinkedInPerson).where(LinkedInPerson.slug == slug))).scalars().first()
        if person is not None and not person.suppressed:
            biz = await resolve_company(db, person)
            out["person"] = {"id": person.id, "name": person.name, "title": person.title, "company_name": person.company_name, "location": person.location,
                             "url": person.url}
    elif out["kind"] == "company":
        biz = await company_by_page(db, url)
    if biz is not None and biz.id not in await org_rules.excluded_record_ids(db, [biz.id]):
        out["business_id"], out["business_name"] = biz.id, biz.name
    return out


async def tell_job_change(person: LinkedInPerson, old_company: str) -> int:
    """Each organisation that saved this person as a lead's contact hears they moved company: a notification and the contact.job_changed
    workflow event. Runs in its own sessions so a failure never stops the page read. Returns how many saved leads were told."""
    from app.core.tenancy import org_scope, system_scope
    from app.database import AsyncSessionLocal
    from app.models.models import Notification
    from app.services import connections as C

    told = 0
    try:
        with system_scope():
            async with AsyncSessionLocal() as s:
                rows = (await s.execute(select(LeadAccount.id, LeadAccount.org_id, LeadAccount.name, LeadAccount.linkedin_url)
                                        .where(LeadAccount.linkedin_url.ilike(f"%/in/{person.slug}%")).limit(200))).all()
        for lead_id, org_id, lead_name, url in rows:
            if profile_key(url or "")[0] != person.slug or not org_id:
                continue
            text = f"{person.name or 'Your contact'} at {lead_name} now works at {person.company_name}. Their LinkedIn profile says they moved from {old_company}."
            with org_scope(org_id):
                async with AsyncSessionLocal() as s:
                    s.add(Notification(id=f"nt_{uuid.uuid4().hex[:12]}", text=text[:500], type="alert", link={"app": "leads", "id": lead_id}))
                    await s.commit()
            C.emit(org_id, "contact.job_changed", {"id": lead_id, "lead_id": lead_id, "person": person.name, "old_company": old_company,
                                                   "new_company": person.company_name}, f"{person.slug}:{person.company_name}")
            told += 1
    except Exception as err:
        logger.warning("job change notice not sent for %s: %s", person.slug, err)
    return told


SEARCH_PAGE_MAX = 25


async def record_search(db: AsyncSession, people: List[Dict[str, Any]], org_id: str) -> List[Dict[str, Any]]:
    """The people listed on a LinkedIn search page the person has open: each is kept in the shared store (each counts as one read) and
    returned with their company when we know it. Results we can't key (no /in/ address, no name) are left out; past the per-minute cap
    the rest of the page is left for later."""
    out: List[Dict[str, Any]] = []
    for data in people[:SEARCH_PAGE_MAX]:
        if not profile_key(data.get("url") or "")[0]:
            continue
        if not org_may_read(org_id):  # each person counts against the same per-minute cap as an opened profile
            if not out:
                raise LinkedInError("Too many profiles read in a minute. Wait a moment and open the page again.")
            break
        try:
            person = await record_read(db, data, org_id, limited=False)
        except LinkedInError:
            continue
        if person.suppressed:
            continue
        seen = await card(db, person)
        company = seen.get("company") or {}
        out.append({"id": person.id, "url": person.url, "name": person.name, "headline": person.headline, "title": person.title, "location": person.location,
                    "company_name": company.get("name") or person.company_name, "company_known": bool(company.get("id")),
                    "saved": bool(company.get("saved")), "email": seen.get("email") or ""})
    return out
