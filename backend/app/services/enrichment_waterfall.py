"""Find a person's work email: shared cache first, then each email-finder provider in turn.

Order: cache (free) -> Icypeas -> LeadMagic -> Hunter -> Findymail -> BetterContact (cheapest first; at most MAX_PROVIDERS_ASKED are asked). Only the
providers whose key staff saved in the owner portal (Platform keys -> Email Finder) are tried.
A provider is trusted only when it says the address is verified/deliverable; guesses are never
returned or stored. The company pays 1 email found (lead_email) only when an email is found.

Each provider adapter follows that provider's public API documentation; check them once with
the trial keys (a failing provider is skipped and logged, never charged).
Evaluates UK PECR entity status: corporate (Ltd/PLC/LLP/Public) vs individual vs unknown.
"""
from __future__ import annotations

import asyncio
import logging
import re
import time
import uuid
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

import httpx
from sqlalchemy import func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.models.models import PersonCache, EnrichmentAttempt
from app.services.credits import charge, can_start

logger = logging.getLogger("enrichment_waterfall")

# UK Corporate entity suffix detection
CORPORATE_SUFFIXES = [
    r"\bltd\b", r"\blimited\b", r"\bplc\b", r"\bllp\b", r"\binc\b", r"\bcorp\b",
    r"\bcorporation\b", r"\bgmbh\b", r"\bsas\b", r"\bsarl\b", r"\bco\b", r"\bcompany\b"
]
CORPORATE_REGEX = re.compile("|".join(CORPORATE_SUFFIXES), re.IGNORECASE)

# Circuit breaker state: provider -> failure_count
# Every finder call goes through the provider wrapper (providers/gateway.py): plan, cost cap, circuit breaker (it replaces the
# waterfall's own) and one log row with the cost. Apollo's adapter already goes through it inside apollo_pool.call, so it isn't
# wrapped twice here.
WRAPPED_INSIDE = {"apollo"}


def classify_pecr_entity(company_name: str, email: str = "") -> str:
    """Classifies an entity for UK PECR B2B cold outreach compliance.
    
    Returns:
    - 'corporate': Ltd, PLC, LLP, Inc, Corp, or institutional domain -> Safe for B2B cold email
    - 'individual': Sole trader, personal webmail (@gmail, @yahoo, @hotmail) -> Consent required
    - 'unknown': Ambiguous -> Blocked from cold email by default
    """
    if not company_name and not email:
        return "unknown"

    # Check for consumer webmail domains
    from app.services.send_readiness import is_webmail

    if is_webmail(email):
        return "individual"

    # Check for corporate suffix in company name
    if company_name and CORPORATE_REGEX.search(company_name):
        return "corporate"

    # Default to corporate if it has a distinct custom company domain, otherwise unknown
    if email and "@" in email:
        domain = email.split("@")[1].lower()
        if "." in domain and not any(domain.startswith(p) for p in ["gmail", "yahoo", "hotmail", "outlook"]):
            return "corporate"

    return "unknown"


# The e-mail finders are provider files (app/providers/email/*.py, app/providers/company/apollo.py), found by the registry: their
# manifests give the default order (cheapest first; Apollo's large people database before the last two), the labels and the search.
# A new finder is one new file there; nothing here changes.
from app.providers import registry as _registry  # noqa: E402
from app.providers.base import ProviderError, check_response  # noqa: E402,F401  (ProviderError: other modules import it from here)

PROVIDERS = [p.manifest.id for p in _registry.email_finders()]
MAX_PROVIDERS_ASKED = 4  # a person nobody found costs at most four provider calls, never the whole chain. Two was too few: a person the first two did not know was never looked up by the rest, and that "nobody found" was then remembered
LABELS = {p.manifest.id: p.manifest.name for p in _registry.email_finders()}
# What one successful search costs us on each provider lives in the provider_prices table now
# (Platform Keys -> Model Pricing), not here -- see app.services.ai_pricing.price_per_call.

# Other pay-as-you-go data providers billed per call rather than per verified result (open-web
# search and phone validation) — not part of the email-finder waterfall above, but priced the
# same way (provider_prices) so the admin portal's vendor-spend estimate has one place to read
# real per-call costs from.
OTHER_VENDOR_LABELS = {"deepseek_search": "DeepSeek (web search)", "deepseek_fetch": "DeepSeek (page fetch)", "tavily": "Tavily (web search)", "telnyx_lookup": "Telnyx (number lookup)"}
HTTP_TIMEOUT = httpx.Timeout(20.0, connect=8.0)


async def finder_keys() -> Dict[str, str]:
    """{provider: key} for the Email Finder providers staff saved, in waterfall order."""
    from app.core.platform import platform_org_id
    from app.core.tenancy import org_scope
    from app.database import AsyncSessionLocal
    from app.models.models import Connection
    from app.services.secret_box import config_get_secret, open_config

    found: Dict[str, str] = {}
    try:
        with org_scope(platform_org_id()):
            async with AsyncSessionLocal() as s:
                rows = (await s.execute(select(Connection).where(Connection.group_name == "Email Finder"))).scalars().all()
        for c in rows:
            match = _registry.match_key_name(c.name or "", "Email Finder") or _registry.match_key_name(c.name or "")
            prov = match.manifest.id if match is not None and match.manifest.id in PROVIDERS else ""
            if prov and prov not in found:
                key = config_get_secret(open_config(c.config if isinstance(c.config, dict) else {}), "api_key", "auth_token")
                if key:
                    found[prov] = key.strip()
    except Exception as err:
        logger.warning(f"Email Finder keys not read: {err}")
    for p in _registry.email_finders():  # a finder set up in the portal keeps its key with its settings
        if p.manifest.id not in found and _registry.is_settings_made(p.manifest.id):
            key = await p.saved_key()
            if key:
                found[p.manifest.id] = key
    if "apollo" not in found:  # the key staff saved for Apollo's company data (Business Discovery), or a backup key, also opens its people search
        try:
            from app.services import apollo_pool

            pool = await apollo_pool.keys()
            if pool:
                found["apollo"] = pool[0][2]
        except Exception as err:
            logger.debug(f"Apollo key not read for email finding: {err}")
    return {p: found[p] for p in await finder_order() if p in found}


ORDER_KEY = "email_finder_order"


async def finder_order() -> List[str]:
    """The order providers are tried in: the one staff chose in the owner portal, else the default.
    A provider missing from a saved order is tried after the listed ones."""
    from app.database import AsyncSessionLocal
    from app.models.models import AppSetting

    try:
        async with AsyncSessionLocal() as s:
            row = await s.get(AppSetting, ORDER_KEY)
        saved = [x for x in ((row.data or {}).get("order") or []) if x in PROVIDERS] if row else []
    except Exception as err:
        logger.warning(f"Email Finder order not read: {err}")
        saved = []
    order = saved + [p for p in PROVIDERS if p not in saved]
    from app.services import apollo_first as AF

    if "email_lookup" in AF.first_for():  # switched on (APOLLO_FIRST_FOR): Apollo is asked first, whatever order was saved
        return ["apollo"] + [p for p in order if p != "apollo"]
    return order


def _check(res: httpx.Response, provider: str) -> Any:
    """Kept for older callers: the shared answer check (app/providers/base.check_response) with the provider's label."""
    return check_response(res, LABELS.get(provider, provider))


# Each adapter: (client, key, person) -> (email, status), status "verified", "catch_all" or "" (none): the provider's own find_email.
ADAPTERS = {p.manifest.id: p.find_email for p in _registry.email_finders()}


def refresh_finders() -> None:
    """Brings PROVIDERS, LABELS and ADAPTERS up to date after staff add, change or remove a settings-made finder
    (providers/generic_http.py). Changed in place: other modules hold these very objects."""
    finders = _registry.email_finders()
    PROVIDERS[:] = [p.manifest.id for p in finders]
    LABELS.clear()
    LABELS.update({p.manifest.id: p.manifest.name for p in finders})
    ADAPTERS.clear()
    ADAPTERS.update({p.manifest.id: p.find_email for p in finders})


async def _ask_finder(provider: str, client: httpx.AsyncClient, key: str, p: Dict[str, str]):
    """One finder, as the provider wrapper wants it: (email, status) as the answer, "found" when it gave back an address."""
    from app.providers.gateway import Answer

    email_addr, st = await ADAPTERS[provider](client, key, p)
    return Answer((email_addr, st), outcome="found" if email_addr else "none", status=200)


async def _find_with(provider: str, client: httpx.AsyncClient, key: str, p: Dict[str, str], db: AsyncSession) -> Optional[Tuple[str, str, float]]:
    """(email, status, cost in USD) from one finder, or None when it couldn't answer (failed, paused, refused by the plan or the cap)."""
    from app.providers.gateway import call_provider

    if provider in WRAPPED_INSIDE:
        try:
            email_addr, st = await ADAPTERS[provider](client, key, p)
        except Exception as err:
            logger.warning(f"[Email Finder] {provider} failed: {err}")
            return None
        from app.services.ai_pricing import lookup_cost

        return email_addr, st, await lookup_cost(db, provider, bool(email_addr))
    res = await call_provider(provider, "find_email", lambda c, k: _ask_finder(provider, c, k, p), key=key, client=client,
                              feature="email_finder", looked_for=p["domain"] or p["company"])  # the company, never the person's name
    if res.outcome not in ("found", "none"):
        if res.outcome == "error":
            logger.warning(f"[Email Finder] {provider} failed")
        return None
    email_addr, st = res.data or ("", "")
    return email_addr, st, res.cost_usd


def _person_out(email_addr: str, p: Dict[str, str], entity: str, status: str, source: str) -> Dict[str, Any]:
    return {"found": True, "email": email_addr, "first_name": p["first_name"], "last_name": p["last_name"],
            "company_name": p["company"], "domain": p["domain"] or email_addr.split("@")[-1],
            "entity_type": entity, "verification_status": status, "source": source, "cost_credits": 1}


MISS_DAYS = 30  # a "nobody found this person" answer is trusted for this long
RECHECK_DAYS = 90  # a verified address older than this is asked about again before it is used


def _same_person(q, p: Dict[str, str]):
    q = q.where(PersonCache.first_name.ilike(p["first_name"]), PersonCache.last_name.ilike(p["last_name"]))
    return q.where(PersonCache.domain == p["domain"]) if p["domain"] else q.where(PersonCache.company_name.ilike(p["company"]))



async def _charge_company_email(db, p: Dict[str, str], query: str) -> None:
    """One "Email found" per company, however many of its people are looked up: a company that already paid it in the last 90 days pays nothing more."""
    from app.services.credits import charged_recently

    ref = f"lead:emailco:{(p['domain'] or p['company']).lower()}"
    if await charged_recently(db, ref, "lead_email"):
        return
    await charge(db, "lead_email", 1, ref, f"Email found: {query}")


async def _hard_bounced(db: AsyncSession, email_addr: str) -> bool:
    from app.models.models import EmailSuppression

    row = (await db.execute(select(EmailSuppression.id).where(
        func.lower(EmailSuppression.email) == email_addr.lower(), EmailSuppression.reason == "hard_bounce").limit(1))).first()
    return bool(row)


def _domain_of(raw: str) -> str:
    d = (raw or "").strip().lower()
    d = re.sub(r"^https?://", "", d).split("/")[0]
    return d[4:] if d.startswith("www.") else d


async def _auto_enroll_prospect(
    db: AsyncSession,
    org_id: str,
    email_addr: str,
    p: Dict[str, str],
    mission_id: Optional[str],
    prospect_id: Optional[str],
) -> None:
    """If mission has auto_enroll_campaign_id configured, enroll the found lead automatically."""
    if not (mission_id and email_addr):
        return
    try:
        from app.models.models import Mission, EmailEnrollment
        mission = (await db.execute(
            select(Mission).where(Mission.id == mission_id, Mission.org_id == org_id)
        )).scalars().first()
        if not (mission and mission.auto_enroll_campaign_id):
            return
        existing = (await db.execute(select(EmailEnrollment.id).where(
            EmailEnrollment.campaign_id == mission.auto_enroll_campaign_id,
            EmailEnrollment.email == email_addr.lower()
        ))).first()
        if not existing:
            db.add(EmailEnrollment(
                id=f"en_{uuid.uuid4().hex[:12]}",
                campaign_id=mission.auto_enroll_campaign_id,
                prospect_id=prospect_id or None,
                email=email_addr.lower(),
                first_name=p.get("first_name", "")[:80],
                last_name=p.get("last_name", "")[:80],
                company=p.get("company", "")[:160],
                current_step=1,
                status="active",
                next_action_at=datetime.utcnow(),
            ))
    except Exception as err:
        logger.warning(f"[auto_enroll] Auto-enrollment failed: {err}")


async def _own_key_found(provider: str) -> bool:
    """True when the finder that found the address ran on a key this organisation saved itself (today only Apollo has one)."""
    if str(provider or "").lower() != "apollo":
        return False
    from app.services import enrichment_service as E

    return bool(await E.own_key("apollo"))


async def lookup_person_waterfall(
    db: AsyncSession,
    org_id: str,
    first_name: str,
    last_name: str,
    company_name: str,
    domain: str = "",
    pdl_person_id: Optional[str] = None,
    mission_id: Optional[str] = None,
    prospect_id: Optional[str] = None,
    bill: bool = True,
    only: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Finds a verified work email; charges one "Email found" only when one is found. `only`: ask just these finders (the ones the person ticked). bill=False leaves the
    charging to the caller (a company check adds up a whole run and charges it once)."""
    p = {"first_name": (first_name or "").strip(), "last_name": (last_name or "").strip(),
         "company": (company_name or "").strip(), "domain": _domain_of(domain)}
    if not (p["first_name"] and p["last_name"] and (p["domain"] or p["company"])):
        return {"found": False, "error": "bad_input", "detail": "Give a first name, last name and the company's website or name."}
    query = f"{p['first_name']} {p['last_name']} @ {p['domain'] or p['company']}"

    if bill:
        ok, why = await can_start(db, "lead_email")
        if not ok:
            return {"found": False, "error": "insufficient_credits", "detail": why}

    # 1. Shared cache: a verified address found earlier, for anyone. One older than RECHECK_DAYS is
    # asked again below (and one that has since bounced is dropped), so a stale address is never served.
    now = datetime.utcnow()
    q = select(PersonCache).where(PersonCache.verification_status.in_(("verified", "catch_all")))
    if pdl_person_id:
        q = q.where(PersonCache.pdl_person_id == pdl_person_id)
    else:
        q = _same_person(q, p)
    cached = (await db.execute(q.order_by(PersonCache.updated_at.desc()))).scalars().first()
    stale: Optional[PersonCache] = None
    if cached and cached.email:
        if await _hard_bounced(db, cached.email):
            cached.verification_status = "expired"
            cached = None
        elif now - (cached.verified_at or cached.created_at or now) > timedelta(days=RECHECK_DAYS):
            stale, cached = cached, None
    if cached and cached.email:
        db.add(EnrichmentAttempt(id=str(uuid.uuid4()), org_id=org_id, query=query, provider="cache",
                                 found_email=cached.email, cost_usd=0.0, latency_ms=0, hit=True))
        if bill:
            await _charge_company_email(db, p, query)
        await _auto_enroll_prospect(db, org_id, cached.email, p, mission_id, prospect_id)
        await db.commit()
        return _person_out(cached.email, p, cached.entity_type, cached.verification_status, "cache")

    # 2. Providers, in order, until one finds a verified address.
    keys = await finder_keys()
    if not keys:
        return {"found": False, "error": "not_configured",
                "detail": "Email finding isn't set up yet. The Outreach team adds it in the owner portal."}
    from app.services.plan_rules import provider_allowed

    keys = {prov: k for prov, k in keys.items() if await provider_allowed(prov)}  # only the finders the company's plan includes
    if only is not None:
        keys = {prov: k for prov, k in keys.items() if prov in only}  # and only the ones ticked for this run
    if not keys:
        return {"found": False, "error": "not_in_plan", "detail": "E-mail finding isn't included in your plan."}

    # A recent "nobody found" for this same person is answered without asking (or paying) anyone again.
    miss = (await db.execute(_same_person(select(PersonCache).where(PersonCache.verification_status == "not_found"), p)
                             .order_by(PersonCache.verified_at.desc()))).scalars().first()
    needed = min(MAX_PROVIDERS_ASKED, len(keys))
    asked_before = int(miss.source.split(":")[1]) if miss and (miss.source or "").startswith("asked:") and miss.source.split(":")[1].isdigit() else 0
    # A "nobody found" is only trusted when enough providers were asked then; an older one (from when only two were asked) is asked again.
    if miss and miss.verified_at and now - miss.verified_at < timedelta(days=MISS_DAYS) and not stale and asked_before >= needed:
        db.add(EnrichmentAttempt(id=str(uuid.uuid4()), org_id=org_id, query=query, provider="miss_cache",
                                 found_email="", cost_usd=0.0, latency_ms=0, hit=False))
        await db.commit()
        return {"found": False, "query": query, "detail": "No verified email found for this person."}

    found_email, status, winner, catch_all, answered, asked = "", "", "", None, 0, 0
    async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as client:
        from app.providers.gateway import is_paused
        from app.services.provider_budgets import paused as over_budget

        for provider, key in keys.items():
            if is_paused(provider) or await over_budget(provider):
                continue  # failing just now, or stopped at its monthly budget: the next finder is asked instead
            if asked >= MAX_PROVIDERS_ASKED:
                break
            asked += 1
            started = time.time()
            got = await _find_with(provider, client, key, p, db)
            if got is None:
                continue
            email_addr, st, cost = got  # a miss costs too when the vendor bills every search
            answered += 1
            db.add(EnrichmentAttempt(id=str(uuid.uuid4()), org_id=org_id, query=query, provider=provider,
                                     found_email=email_addr or "", cost_usd=cost,
                                     latency_ms=int((time.time() - started) * 1000), hit=st == "verified"))
            if st == "verified":
                found_email, status, winner = email_addr, st, provider
                break
            if st == "catch_all" and not catch_all:
                catch_all = (email_addr, provider)  # kept in case nobody verifies it
    if not found_email and catch_all:
        found_email, winner = catch_all
        status = "catch_all"
    if not found_email:
        if answered:  # somebody really looked: remember it. If every provider failed, nothing is remembered.
            if stale:
                stale.verification_status = "expired"
            if miss:
                miss.verified_at, miss.updated_at, miss.source = now, now, f"asked:{asked}"
            else:
                db.add(PersonCache(id=str(uuid.uuid4()), email="", first_name=p["first_name"], last_name=p["last_name"],
                                   company_name=p["company"], domain=p["domain"], verification_status="not_found",
                                   verified_at=now, source=f"asked:{asked}"))
        await db.commit()
        return {"found": False, "query": query, "detail": "No verified email found for this person."}

    entity = classify_pecr_entity(p["company"], found_email)
    if stale:  # the old address is asked about again and refreshed in place
        stale.email, stale.verification_status, stale.verified_at, stale.source = found_email.lower(), status, now, winner
        stale.entity_type = entity
    else:
        db.add(PersonCache(id=str(uuid.uuid4()), pdl_person_id=pdl_person_id or None, email=found_email.lower(),
                           first_name=p["first_name"], last_name=p["last_name"], company_name=p["company"],
                           domain=p["domain"] or found_email.split("@")[-1].lower(), entity_type=entity,
                           entity_verified=False, verification_status=status, verified_at=now, source=winner))
    if bill and not await _own_key_found(winner):  # an address found with the company's own key costs it no credits
        await _charge_company_email(db, p, query)
    await _auto_enroll_prospect(db, org_id, found_email, p, mission_id, prospect_id)
    await db.commit()
    return _person_out(found_email.lower(), p, entity, status, winner)
