import asyncio
import base64
import json
import logging
import os
import re
import urllib.parse
from datetime import datetime
from typing import Dict, List, Any, Optional, Tuple
import httpx
from bs4 import BeautifulSoup

from app.config import settings
from app.providers.gateway import Answer, call_provider
from app.services.process_logger import log_process_event

logger = logging.getLogger("enrichment_service")

SEARCH_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
    "Accept-Language": "en-GB,en;q=0.9",
}

# Never treat these as a prospect website / domain
_JUNK_WEB_HOSTS = (
    "bing.com", "google.", "duckduckgo.", "yahoo.com", "yandex.", "baidu.com",
    "linkedin.com", "facebook.com", "twitter.com", "x.com", "instagram.com",
    "youtube.com", "youtu.be", "reddit.com", "wikipedia.", "wikimedia.", "wikidata.", "wiktionary.",
    "pinterest.com", "tiktok.com", "microsoft.com", "office.com", "live.com",
    "schema.org", "w3.org", "cloudflare.com", "sentry.io",
)

_FREE_MAIL = {
    "gmail.com", "googlemail.com", "yahoo.com", "yahoo.co.uk", "hotmail.com",
    "outlook.com", "live.com", "icloud.com", "me.com", "aol.com", "mail.com",
    "protonmail.com", "proton.me", "gmx.com", "gmx.co.uk", "yandex.com",
}


def _host_of(url: str) -> str:
    try:
        raw = (url or "").strip()
        if not raw:
            return ""
        p = urllib.parse.urlparse(raw if "://" in raw else "https://" + raw)
        host = (p.netloc or "").lower()
        if host.startswith("www."):
            host = host[4:]
        return host
    except Exception:
        return ""


def _visible_text(el) -> str:
    """An element's text as it reads on the page. get_text(strip=True) joins the pieces around
    <b> highlights with nothing between them ("Oakwood<b>Dental</b>Practice" -> "OakwoodDentalPractice")."""
    if el is None:
        return ""
    joined = re.sub(r"\s+", " ", el.get_text(" ", strip=True))
    return re.sub(r"\s+([,.;:!?)])", r"\1", joined).strip()


def host_listed(host: str, entries) -> bool:
    """Is this host one of these sites? An entry matches whole host labels, never the inside of one: "x.com" is x.com and its subdomains, not
    insightaccountax.com; "bing.com" is not smithplumbing.com; "craft.co" is not woodcraft.co.uk. An entry ending in a dot ("yelp.") is that
    name under any ending (yelp.com, yelp.co.uk), and one without a dot ("cylex") any host label starting with it (cylex-uk.co.uk)."""
    h = "." + str(host or "").lower().strip(".").removeprefix("www.")
    for e in entries:
        e = str(e).lower()
        if "/" in e:
            continue  # a path (bing.com/maps) can't be told from a host alone
        if e.endswith(".") or "." not in e:
            if "." + e in h:
                return True
        elif h.endswith("." + e):
            return True
    return False


def _is_junk_web_host(host_or_url: str) -> bool:
    h = (host_or_url or "").lower()
    if "://" in h or "/" in h:
        h = _host_of(h)
    if not h:
        return True
    return host_listed(h, _JUNK_WEB_HOSTS)


# Words in a search that say nothing about which business or place is meant.
_GENERIC_SEARCH_WORDS = {
    "the", "and", "for", "with", "from", "near", "uk", "ltd", "limited", "inc", "llc", "plc",
    "company", "companies", "business", "businesses", "firm", "firms", "contact", "contacts",
    "phone", "email", "emails", "number", "numbers", "address", "official", "website", "site",
    "linkedin", "find", "get", "list", "please", "top", "best", "local", "area", "com", "org", "net",
}


def _search_keys(query: str) -> List[str]:
    """The searched words that a result about it would mention (first 5 letters, so
    "accountants" also matches "accounting"). For site:example.co.uk, the site's name."""
    keys: List[str] = []
    for tok in re.findall(r"site:\S+|[^\W_]+", (query or "").lower()):
        if tok.startswith("site:"):
            tok = _host_of(tok[5:]).split(".")[0]
        if len(tok) >= 3 and not tok.isdigit() and tok not in _GENERIC_SEARCH_WORDS and tok[:5] not in keys:
            keys.append(tok[:5])
    return keys


def _on_topic(results: List[Dict[str, str]], query: str) -> List[Dict[str, str]]:
    """Only the results that mention something that was searched for. Bing answers searches it
    takes for a robot with unrelated pages (Wikipedia, shops, tutorials) that mention none of it."""
    keys = _search_keys(query)
    if not keys:
        return results
    return [r for r in results
            if any(k in f"{r.get('title') or ''} {r.get('snippet') or ''} {r.get('url') or ''}".lower() for k in keys)]


def _unwrap_result_url(url: str) -> str:
    """Resolve Bing/Google/DDG wrapper links to the real destination URL."""
    href = (url or "").strip()
    if not href:
        return ""
    try:
        if "uddg=" in href:
            href = urllib.parse.unquote(href.split("uddg=")[-1].split("&")[0])
        parsed = urllib.parse.urlparse(href if "://" in href else "https://" + href)
        host = (parsed.netloc or "").lower()
        qs = urllib.parse.parse_qs(parsed.query or "")
        if "bing.com" in host:
            for key in ("u", "r", "url"):
                vals = qs.get(key) or []
                if not vals:
                    continue
                raw = urllib.parse.unquote(str(vals[0]))
                candidates = [raw]
                if raw.startswith("a1") and len(raw) > 4:
                    candidates.append(raw[2:])
                for cand in candidates:
                    if cand.startswith("http"):
                        return cand
                    try:
                        pad = "=" * ((4 - len(cand) % 4) % 4)
                        dec = base64.urlsafe_b64decode(cand + pad).decode("utf-8", errors="ignore").strip()
                        if dec.startswith("http"):
                            return dec
                        if dec and not dec.startswith("http"):
                            pad2 = "=" * ((4 - len(dec) % 4) % 4)
                            dec2 = base64.urlsafe_b64decode(dec + pad2).decode("utf-8", errors="ignore").strip()
                            if dec2.startswith("http"):
                                return dec2
                    except Exception:
                        continue
            return href
        if "google." in host and ("/url" in (parsed.path or "") or "/search" in (parsed.path or "")):
            for key in ("q", "url", "u"):
                vals = qs.get(key) or []
                if vals and str(vals[0]).startswith("http"):
                    return str(vals[0])
    except Exception:
        pass
    return href


async def _resolve_redirect_once(url: str) -> str:
    """Follow a single redirect for Bing ck links that did not unwrap from query params."""
    href = _unwrap_result_url(url)
    host = _host_of(href)
    if not href or "bing.com" not in host:
        return href
    try:
        async with httpx.AsyncClient(headers=SEARCH_HEADERS, timeout=6.0, follow_redirects=False) as client:
            resp = await client.head(href)
            loc = resp.headers.get("location") or ""
            if not loc and resp.status_code in (200, 405):
                resp = await client.get(href)
                loc = resp.headers.get("location") or ""
            if loc:
                if loc.startswith("/"):
                    loc = f"https://{host}{loc}"
                unwrapped = _unwrap_result_url(loc)
                if unwrapped and not _is_junk_web_host(unwrapped):
                    return unwrapped
                if unwrapped.startswith("http") and "bing.com" not in _host_of(unwrapped):
                    return unwrapped
    except Exception:
        pass
    return ""


async def _bump_vendor_call(provider: str) -> None:
    """Count one real billed call to a pay-as-you-go data vendor (Tavily, Telnyx lookup), so the
    admin portal's vendor-spend estimate (Revenue -> Data provider spend) knows roughly how much
    to keep funded in that vendor's account. Best-effort, never blocks the caller."""
    try:
        from datetime import datetime as _dt

        from app.services.credits import _get_doc, _put_doc
        from app.database import AsyncSessionLocal

        key = f"vendor_calls:{_dt.utcnow().strftime('%Y-%m')}"
        async with AsyncSessionLocal() as db:
            doc = await _get_doc(db, key)
            doc[provider] = int(doc.get(provider, 0)) + 1
            await _put_doc(db, key, doc)
            await db.commit()
    except Exception as err:
        logger.debug(f"[vendor_calls] could not count {provider}: {err}")


async def own_key(word: str) -> str:
    """The key this organisation saved itself for a provider ("tavily", "apollo", "deepseek", "openai"), or "".
    The platform's own organisation has no separate "own" key, so it returns "" and the platform lookups run."""
    from sqlalchemy.future import select

    from app.core.platform import platform_org_id
    from app.core.tenancy import current_org
    from app.database import AsyncSessionLocal
    from app.models.models import Connection
    from app.services.secret_box import config_get_secret, open_config

    org = current_org()
    if not org or org == platform_org_id():
        return ""
    try:
        async with AsyncSessionLocal() as s:
            # Only keys saved on the Connectors screen (api/own_keys.py, group "Own Keys"): an older company connection row is never
            # used in place of the platform's key.
            rows = (await s.execute(select(Connection).where(Connection.group_name == "Own Keys"))).scalars().all()
        for c in rows:
            if (c.org_id or org) != org:
                continue
            cfg = open_config(c.config if isinstance(c.config, dict) else {})
            if word in f"{c.name or ''} {cfg.get('provider') or ''}".lower():
                key = config_get_secret(cfg, "api_key", "apiKey", "auth_token")
                if key:
                    return key.strip()
    except Exception as err:
        logger.debug(f"[own_key] {word} not read: {err}")
    return ""


async def tavily_key() -> str:
    """The Tavily key staff saved under Platform Keys -> Leads -> Business Discovery, falling
    back to the TAVILY_API_KEY environment variable (how it was set before that field existed)."""
    own = await own_key("tavily")
    if own:
        return own
    from sqlalchemy.future import select

    from app.core.platform import platform_org_id
    from app.core.tenancy import org_scope
    from app.database import AsyncSessionLocal
    from app.models.models import Connection
    from app.services.secret_box import config_get_secret, open_config

    try:
        with org_scope(platform_org_id()):
            async with AsyncSessionLocal() as s:
                rows = (await s.execute(
                    select(Connection).where(Connection.group_name == "Business Discovery")
                )).scalars().all()
        for c in rows:
            if "tavily" in (c.name or "").lower():
                key = config_get_secret(open_config(c.config if isinstance(c.config, dict) else {}), "api_key", "auth_token")
                if key:
                    return key.strip()
    except Exception as err:
        logger.debug(f"[tavily] saved key not read: {err}")
    return getattr(settings, "TAVILY_API_KEY", None) or os.getenv("TAVILY_API_KEY", "")


async def deepseek_search_enabled() -> bool:
    """The "Use DeepSeek for web search" box staff tick under Platform Keys -> Leads. Off until ticked."""
    try:
        from app.database import AsyncSessionLocal
        from app.services.credits import _get_doc

        async with AsyncSessionLocal() as db:
            return bool((await _get_doc(db, "web_search_settings")).get("deepseek"))
    except Exception as err:
        logger.debug(f"[deepseek_search] setting not read: {err}")
        return False


async def deepseek_key() -> str:
    """The DeepSeek key already saved under Platform Keys (any group, e.g. the Leads writing key),
    falling back to the DEEPSEEK_API_KEY environment variable. Search uses the same key and balance."""
    own = await own_key("deepseek")
    if own:
        return own
    from sqlalchemy.future import select

    from app.core.platform import platform_org_id
    from app.core.tenancy import org_scope
    from app.database import AsyncSessionLocal
    from app.models.models import Connection
    from app.services.secret_box import config_get_secret, open_config

    try:
        with org_scope(platform_org_id()):
            async with AsyncSessionLocal() as s:
                rows = (await s.execute(select(Connection))).scalars().all()
        for c in rows:
            cfg = open_config(c.config if isinstance(c.config, dict) else {})
            if "deepseek" in f"{c.name or ''} {cfg.get('provider') or ''}".lower():
                key = config_get_secret(cfg, "api_key", "apiKey", "auth_token")
                if key:
                    return key.strip()
    except Exception as err:
        logger.debug(f"[deepseek_search] saved key not read: {err}")
    return getattr(settings, "DEEPSEEK_API_KEY", None) or os.getenv("DEEPSEEK_API_KEY", "")


# DeepSeek allows 5 requests a second to Search and, separately, 5 to Fetch (429 above that). We stay under it and retry a 429 or a
# server error after a short wait, so a bulk run slows down instead of failing.
_DEEPSEEK_SPACING = 0.25
_DEEPSEEK_BACKOFF = (0.6, 1.5)
_DEEPSEEK_GATE: Dict[str, Any] = {}
_DEEPSEEK_WHY = {
    401: "DeepSeek rejected the saved key (401): check the DeepSeek key under Platform Keys",
    402: "the DeepSeek balance is empty (402): top it up, then web search works again",
    403: "DeepSeek's security policy blocked this address (403)",
}


async def _deepseek_post(kind: str, path: str, body: Dict[str, Any], key: str, timeout: float) -> Optional[Dict[str, Any]]:
    """One DeepSeek call: spaced under the rate limit, retried on 429 / 5xx / a timeout, and any other failure said plainly in the
    log. Returns the JSON of a 200, or None."""
    loop = asyncio.get_running_loop()
    held = _DEEPSEEK_GATE.get(kind)
    if not held or held[0] is not loop:
        held = (loop, asyncio.Lock(), [0.0])
        _DEEPSEEK_GATE[kind] = held
    for attempt in range(len(_DEEPSEEK_BACKOFF) + 1):
        async with held[1]:
            wait = held[2][0] + _DEEPSEEK_SPACING - loop.time()
            if wait > 0:
                await asyncio.sleep(wait)
            held[2][0] = loop.time()
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                resp = await client.post("https://api.deepseek.com" + path, json=body,
                                         headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
        except Exception as err:
            resp, failure = None, err
        else:
            failure = None
        status = resp.status_code if resp is not None else 0
        if status == 200:
            return resp.json()
        retry = status == 429 or status >= 500 or resp is None
        if retry and attempt < len(_DEEPSEEK_BACKOFF):
            await asyncio.sleep(_DEEPSEEK_BACKOFF[attempt])
            continue
        why = _DEEPSEEK_WHY.get(status) or (f"HTTP {status} {resp.text[:160]}" if resp is not None else str(failure))
        (logger.info if (kind == "fetch" and status == 404) else logger.warning)("DeepSeek %s %s: %s", kind, path, why)
        return None
    return None


async def search_deepseek(query: str, max_results: int = 5, *, need_content: bool = False) -> List[Dict[str, str]]:
    """DeepSeek's own search endpoint, billed only for a 200 with results, on the DeepSeek balance behind the key already saved.
    Empty when the box is not ticked, no key is saved, or nothing came back."""
    if not await deepseek_search_enabled() or not await _source_allowed("search_engines"):
        return []
    key = await deepseek_key()
    q = (query or "").strip()[:128]
    if not key:
        logger.warning("DeepSeek web search is ticked under Platform Keys but no DeepSeek key is saved: it is being skipped")
    if not key or not q:
        return []
    body: Dict[str, Any] = {"query": q, "count": max(1, min(int(max_results), 50))}
    if need_content:
        body["need_content"] = True
    data = await _deepseek_post("search", "/v1/tools/search", body, key, 20.0)
    items = (data or {}).get("results") or []
    if items:
        await _bump_vendor_call("deepseek_search")
    results: List[Dict[str, str]] = []
    for item in items[:max_results]:
        url = item.get("url") or ""
        if url and not _is_junk_web_host(url):
            results.append({"title": item.get("title") or "", "snippet": item.get("snippet") or item.get("summary") or "",
                            "summary": item.get("summary") or "", "content": item.get("content") or "", "url": url,
                            "rerank_score": float(item.get("rerank_score") or 0.0), "authority": item.get("authority")})  # DeepSeek's own relevance, 0-3
    return results


async def fetch_deepseek(url: str) -> Optional[Dict[str, str]]:
    """DeepSeek's page fetch: the page at `url` as clean Markdown ({title, content}), or None. Billed only when it returns usable
    content, on the same key and ticked box as the search. The address must be http(s), under 8,192 characters, with no login in it."""
    if not url or len(url) > 8192 or not url.lower().startswith(("http://", "https://")) or "@" in urllib.parse.urlparse(url).netloc:
        return None
    if not await deepseek_search_enabled():
        return None
    key = await deepseek_key()
    if not key:
        return None
    data = await _deepseek_post("fetch", "/v1/tools/fetch", {"url": url}, key, 12.0)
    if not data or not str(data.get("content") or "").strip():
        return None
    await _bump_vendor_call("deepseek_fetch")
    return {"title": str(data.get("title") or ""), "content": str(data.get("content") or "")}


async def _source_allowed(source: str) -> bool:
    """False when this source may not be used: the organisation's rules switch it off and it has no key of its own (services/source_access.py)."""
    from app.services import source_access

    return await source_access.allowed(source)


async def google_places_key() -> str:
    """The Google Places key staff saved under Platform Keys -> Leads -> Business Discovery
    (same screen, same group as Tavily -- add a key there named "Google Places"), falling back
    to the GOOGLE_PLACES_API_KEY environment variable. An organisation that saved its own Google Places key uses that one."""
    from sqlalchemy.future import select

    own = await own_key("google places")
    if own:
        return own

    from app.core.platform import platform_org_id
    from app.core.tenancy import org_scope
    from app.database import AsyncSessionLocal
    from app.models.models import Connection
    from app.services.secret_box import config_get_secret, open_config

    try:
        with org_scope(platform_org_id()):
            async with AsyncSessionLocal() as s:
                rows = (await s.execute(
                    select(Connection).where(Connection.group_name == "Business Discovery")
                )).scalars().all()
        for c in rows:
            if "google" in (c.name or "").lower():
                key = config_get_secret(open_config(c.config if isinstance(c.config, dict) else {}), "api_key", "auth_token")
                if key:
                    return key.strip()
    except Exception as err:
        logger.debug(f"[google_places] saved key not read: {err}")
    return getattr(settings, "GOOGLE_PLACES_API_KEY", None) or os.getenv("GOOGLE_PLACES_API_KEY", "")


def _best_place(places: List[Dict[str, Any]], name: str, postcode: str) -> Dict[str, Any]:
    """Of the businesses Google returned, the one that is our company: its name matches ours, and where we know the postcode,
    its address is in the same postcode (or at least the same postcode area). With no name to check against, the first one."""
    from app.services import site_check

    def title(p: Dict[str, Any]) -> str:
        return (p.get("displayName") or {}).get("text") or ""

    def squash(v: str) -> str:
        return re.sub(r"[^a-z0-9]", "", str(v or "").lower())

    pc, district = squash(postcode), squash(str(postcode or "").split(" ")[0])
    named = [p for p in places if site_check.same_business(name, title(p))] if name else list(places)
    if not named:
        # Another name. Only a business at the company's own full postcode is kept (it may trade under another name), and it is flagged so
        # nothing is vouched for it on the postcode alone. Google's first result somewhere else is the wrong company: nothing.
        same_address = [p for p in places if pc and pc in squash(p.get("formattedAddress"))]
        return {**same_address[0], "_name_match": False} if same_address else {}
    if pc:
        for p in named:
            if pc in squash(p.get("formattedAddress")):
                return p
        for p in named:
            if district and district in squash(p.get("formattedAddress")):
                return p
    return named[0]


def _google_failure(status: int) -> str:
    """A Google refusal that means the provider is in trouble (a bad key, no quota, Google down) counts towards the circuit breaker;
    a request Google couldn't use (400 for an odd query, 404 for an old place id) is just nothing found."""
    return "error" if status in (401, 403, 429) or status >= 500 else "none"


async def search_google_places(query: str, *, name: str = "", postcode: str = "") -> Optional[Dict[str, Any]]:
    """The platform's "Deep web search": one Google Places lookup (Text Search then Place
    Details) for the best-matching business. Never shown to the user as "Google" -- callers
    label this action "Deep web search" so no API/vendor name reaches the output. None when no
    key is configured or nothing matches; never raises."""
    if not await _source_allowed("google"):
        return None  # the organisation's brand policy restricts this source: the same as nothing found
    if not query.strip():
        return None
    # The postcode we hold pins the search to the right street; the name is what the answer is checked against.
    if postcode and postcode.replace(" ", "").lower() not in query.replace(" ", "").lower():
        query = f"{query} {postcode}".strip()
    # Places API (New): one request returns the match and its phone, website and status.
    fields = ("places.id,places.displayName,places.formattedAddress,places.internationalPhoneNumber,"
              "places.websiteUri,places.rating,places.businessStatus")

    async def ask(client: httpx.AsyncClient, key: str) -> Answer:
        resp = await client.post("https://places.googleapis.com/v1/places:searchText",
                                 headers={"X-Goog-Api-Key": key, "X-Goog-FieldMask": fields},
                                 json={"textQuery": query, "regionCode": "GB", "pageSize": 5})
        if resp.status_code != 200:
            logger.warning(f"[google_places] lookup refused ({resp.status_code}): {resp.text[:200]}")
            return Answer(outcome=_google_failure(resp.status_code), status=resp.status_code)
        places = resp.json().get("places") or []
        return Answer(places, outcome="found" if places else "none", status=200)

    # The wrapper checks the plan, the cost cap and the circuit breaker, reads the key and logs the call (providers/gateway.py).
    # Google's terms don't allow keeping its answers, so nothing is cached.
    res = await call_provider("google_places", "text_search", ask, feature="deep_search", looked_for=query, timeout=10.0)
    found = res.data or []
    if not found:
        return None
    place = _best_place(found, name, postcode)
    found_name = (place.get("displayName") or {}).get("text") or ""
    if not found_name:
        return None
    return {
        "name": found_name, "address": place.get("formattedAddress") or "",
        "phone": place.get("internationalPhoneNumber") or "", "website": place.get("websiteUri") or "",
        "rating": place.get("rating"), "place_id": place.get("id") or "",
        "name_match": place.get("_name_match", True),  # False: a different name at the company's own postcode
        "business_status": place.get("businessStatus") or "",  # OPERATIONAL, CLOSED_TEMPORARILY, CLOSED_PERMANENTLY
        # True when Google's address is in the postcode we hold for the company: name and postcode both agree, so it is the same business.
        "postcode_match": bool(postcode) and re.sub(r"[^a-z0-9]", "", postcode.lower()) in re.sub(r"[^a-z0-9]", "", str(place.get("formattedAddress") or "").lower()),
    }


async def google_place_details(place_id: str) -> Optional[Dict[str, Any]]:
    """Live Google details for one place ID, for the "Google" block on a company. Google's content is shown at the moment it is
    fetched and never stored: no cache here, no caller may save the result. None when there is no key or no answer; never raises."""
    pid = str(place_id or "").strip()
    if not pid or not re.fullmatch(r"[A-Za-z0-9_\-]{5,300}", pid):
        return None  # the ID goes into the URL path: nothing but what Google issues
    fields = ("displayName,formattedAddress,internationalPhoneNumber,websiteUri,rating,userRatingCount,"
              "businessStatus,regularOpeningHours.weekdayDescriptions,googleMapsUri")

    async def ask(client: httpx.AsyncClient, key: str) -> Answer:
        resp = await client.get(f"https://places.googleapis.com/v1/places/{pid}",
                                headers={"X-Goog-Api-Key": key, "X-Goog-FieldMask": fields})
        if resp.status_code != 200:
            logger.warning(f"[google_places] details refused ({resp.status_code})")
            return Answer(outcome=_google_failure(resp.status_code), status=resp.status_code)
        body = resp.json() or {}
        return Answer(body, outcome="found" if body else "none", status=200)

    # Plan, cost cap, circuit breaker, key and the call's log row: providers/gateway.py. Never cached (Google's terms).
    res = await call_provider("google_places", "place_details", ask, feature="google_view", looked_for=pid,
                              timeout=httpx.Timeout(8.0, connect=4.0))
    p = res.data or {}
    name = (p.get("displayName") or {}).get("text") or ""
    if not name:
        return None
    return {
        "name": name, "address": p.get("formattedAddress") or "", "phone": p.get("internationalPhoneNumber") or "",
        "website": p.get("websiteUri") or "", "rating": p.get("rating"), "rating_count": p.get("userRatingCount"),
        "business_status": p.get("businessStatus") or "",
        "hours": list((p.get("regularOpeningHours") or {}).get("weekdayDescriptions") or []),
        "maps_url": p.get("googleMapsUri") or "",
    }


async def apollo_key() -> str:
    """The Apollo key staff saved under Platform Keys -> Leads -> Business Discovery (a key named "Apollo.io"),
    falling back to the APOLLO_API_KEY environment variable."""
    own = await own_key("apollo")
    if own:
        return own
    from sqlalchemy.future import select

    from app.core.platform import platform_org_id
    from app.core.tenancy import org_scope
    from app.database import AsyncSessionLocal
    from app.models.models import Connection
    from app.services.secret_box import config_get_secret, open_config

    try:
        with org_scope(platform_org_id()):
            async with AsyncSessionLocal() as s:
                rows = (await s.execute(select(Connection).where(Connection.group_name == "Business Discovery"))).scalars().all()
        for c in rows:
            if "apollo" in (c.name or "").lower():
                key = config_get_secret(open_config(c.config if isinstance(c.config, dict) else {}), "api_key", "auth_token")
                if key:
                    return key.strip()
    except Exception as err:
        logger.debug(f"[apollo] saved key not read: {err}")
    return os.getenv("APOLLO_API_KEY", "")


def _is_uk(org: Dict[str, Any]) -> bool:
    """Our companies are UK companies: an Apollo record in another country is a different business with the same name."""
    return str(org.get("country") or "").strip().lower() in ("", "united kingdom", "uk", "gb", "great britain")


def _squash_pc(value: Any) -> str:
    return re.sub(r"[^a-z0-9]", "", str(value or "").lower())


async def search_apollo(name: str, *, postcode: str = "", domain: str = "") -> Optional[Dict[str, Any]]:
    """One company lookup on Apollo's company data: exactly one request, by website domain when we hold one, otherwise by name (only
    with a postcode: the same name in another town is another business). The answer, or the fact that Apollo had nothing, is kept
    (apollo_pool.lookup_get/put), so a company is never asked about twice. Returns the same shape as search_google_places, or None. Never raises."""
    from app.services import apollo_pool, site_check

    if not (name or domain) or not await apollo_pool.keys():
        return None
    if not domain and not (name and postcode):
        return None  # a name with no postcode is never guessed
    kept_as = apollo_pool.lookup_key(name, postcode, domain)
    kept = await apollo_pool.lookup_get(kept_as)
    if kept is not None:
        return kept or None
    org: Dict[str, Any] = {}
    answered = False
    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            if domain:
                r = await apollo_pool.call(client, "get", "https://api.apollo.io/api/v1/organizations/enrich", params={"domain": domain},
                                           purpose="company_by_website", looked_for=domain, found=lambda j: bool((j or {}).get("organization")))
            else:
                r = await apollo_pool.call(client, "post", "https://api.apollo.io/api/v1/organizations/search", json={"q_organization_name": name, "per_page": 10},
                                           purpose="company_by_name", looked_for=f"{name} ({postcode})",
                                           found=lambda j: bool((j or {}).get("organizations") or (j or {}).get("accounts")))
            if r is None or r.status_code != 200:
                logger.warning(f"[apollo] lookup refused ({getattr(r, 'status_code', 'no key')}): {str(getattr(r, 'text', ''))[:160]}")
                return None
            answered = True
            body = r.json()
            if domain:
                org = body.get("organization") or {}
            else:
                pc = _squash_pc(postcode)
                org = next((o for o in (body.get("organizations") or body.get("accounts") or []) if _is_uk(o) and _squash_pc(o.get("postal_code")) == pc
                            and site_check.same_business(name, o.get("name") or "")), None) or {}
    except Exception as err:
        logger.debug(f"[apollo] search failed for '{name}': {err}")
        return None
    result = await _apollo_company(org, name, postcode)
    if answered:
        await apollo_pool.lookup_put(kept_as, result or {})
    return result


async def _apollo_company(org: Dict[str, Any], name: str, postcode: str) -> Optional[Dict[str, Any]]:
    from app.services import site_check

    if not org or not (org.get("name") or "").strip():
        return None
    if (name and not site_check.same_business(name, org.get("name") or "")) or not _is_uk(org):
        return None
    phone = str(org.get("phone") or org.get("sanitized_phone") or ((org.get("primary_phone") or {}).get("number")) or "")
    # The whole useful answer, kept under Apollo's own source on the company record (not only the phone and website that are shown).
    keep = ("id", "name", "website_url", "primary_domain", "linkedin_url", "facebook_url", "twitter_url", "phone", "sanitized_phone", "industry",
            "estimated_num_employees", "founded_year", "short_description", "raw_address", "street_address", "city", "state", "postal_code", "country", "keywords")
    payload = {k: org.get(k) for k in keep if org.get(k) not in (None, "", [])}
    if org.get("technology_names"):
        payload["technology_names"] = list(org["technology_names"])[:80]
    payload["fetched_at"] = datetime.utcnow().isoformat() + "Z"
    return {
        "name": org.get("name") or "", "address": org.get("raw_address") or "", "phone": phone,
        "website": org.get("website_url") or "", "rating": None, "place_id": f"apollo_{org.get('id') or ''}", "via": "apollo",
        "business_status": "",
        "postcode_match": bool(postcode) and _squash_pc(postcode) == _squash_pc(org.get("postal_code")),
        "raw": payload,
    }


async def search_deeper(query: str, *, name: str = "", postcode: str = "", domain: str = "", want: str = "") -> Optional[Dict[str, Any]]:
    """The deeper search: Google's listing first; when that does not have what is wanted ("phone" or "website"; either when not said),
    Apollo's company data. With Apollo-first switched on (APOLLO_FIRST_FOR) the order is reversed. Shown to the user only as "Deep web search"."""
    needed = (want,) if want in ("phone", "website") else ("phone", "website")
    has = lambda p: bool(p) and any(p.get(k) for k in needed)  # noqa: E731
    from app.services import apollo_first as AF

    if not AF.company_first():  # the usual order: Google's listing first, Apollo only for what it lacks
        place = await search_google_places(query, name=name, postcode=postcode)  # only a business with our company's name, never Google's first guess
        if has(place) and (place.get("postcode_match") or not postcode):
            return place
        if place and not domain and place.get("website"):
            domain = _host_of(place["website"]) or ""  # Google knows the company's site: Apollo can be asked about that exact site
        found = await search_apollo(name or query, postcode=postcode, domain=domain)
        if has(found) and (found.get("postcode_match") or not has(place)):
            return found  # Google's answer is at another postcode: a same-postcode Apollo answer is better
        return place or found
    found = await search_apollo(name or query, postcode=postcode, domain=domain)
    if has(found) and (found.get("postcode_match") or not postcode):
        return found
    place = await search_google_places(query, name=name, postcode=postcode)
    if has(place) and (place.get("postcode_match") or not postcode) and not has(found):
        return place
    if has(found) and (found.get("postcode_match") or not has(place)):
        return found  # Google's answer is at another postcode: a same-postcode Apollo answer is better
    return place or found


_TAVILY_WHY = {
    400: "Tavily refused the request as malformed (400)",
    401: "Tavily rejected the saved key (401): check the Tavily key under Platform Keys",
    432: "the Tavily plan limit is used up (432): upgrade or wait for the monthly reset",
    433: "the Tavily pay-as-you-go limit is used up (433): raise the limit",
}


async def search_tavily(query: str, max_results: int = 5, *, include_domains: Optional[List[str]] = None, exclude_domains: Optional[List[str]] = None,
                        depth: str = "basic", meter: Optional[Dict[str, Any]] = None, days: Optional[int] = None) -> List[Dict[str, Any]]:
    """Tavily: AI-agent search API, platform-wide key (billed to orgs via the lead_lookup credit). basic is 1 Tavily credit and
    advanced 2. Narrowing to a company's own site is include_domains (never query text); directories are exclude_domains. Each result
    carries Tavily's relevance `score`. A 429 is retried once after the wait Tavily asks for. `meter`, when given, counts the
    search and the credits it used."""
    from app.services import tavily_pool

    if not await _source_allowed("search_engines") or not await tavily_pool.keys():
        return []
    body: Dict[str, Any] = {"query": (query or "").strip()[:400], "max_results": max(1, min(int(max_results), 20)), "search_depth": depth,
                            "country": "united kingdom", "include_usage": True}
    if include_domains:
        body["include_domains"] = include_domains[:20]
    if exclude_domains:
        body["exclude_domains"] = exclude_domains[:150]
    if days:  # recent news only: Tavily's news topic with a look-back window
        body["topic"], body["days"] = "news", int(days)
    results: List[Dict[str, Any]] = []
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await tavily_pool.search(client, body, purpose="news" if days else ("search_advanced" if depth == "advanced" else "search"))
            if resp is None:
                return []
            if resp.status_code == 200:
                data = resp.json()  # the wrapper counted the call for the vendor-spend estimate (providers/gateway.py)
                if meter is not None:
                    credits = ((data.get("usage") or {}).get("credits")) or (2 if depth == "advanced" else 1)
                    meter["searches"] = meter.get("searches", 0) + 1
                    meter["tavily_credits"] = meter.get("tavily_credits", 0) + float(credits)
                for item in data.get("results", [])[:max_results]:
                    url = item.get("url") or ""
                    if url and (include_domains or not _is_junk_web_host(url)):  # a site the caller asked for by name (a social network) is never "junk"
                        results.append({"title": item.get("title") or "", "snippet": item.get("content") or "", "url": url,
                                        "score": float(item.get("score") or 0.0), "engine": "tavily"})
            else:
                logger.warning("Tavily search '%s': %s", (query or "")[:80], _TAVILY_WHY.get(resp.status_code) or f"HTTP {resp.status_code} {resp.text[:160]}")
    except Exception as err:
        logger.warning(f"Tavily search error for '{query}': {err}")
    return results


async def search_web(query: str, *, max_results: int = 5, include_domains: Optional[List[str]] = None, exclude_domains: Optional[List[str]] = None,
                     must_mention: Optional[List[str]] = None, depth: str = "basic", meter: Optional[Dict[str, Any]] = None,
                     engine: str = "auto") -> List[Dict[str, Any]]:
    """The company-lookup search: Tavily first, then DeepSeek (when ticked), using the settings from search_recipe. `must_mention` are
    the company's name words: a result that mentions none of them (in its title, text or address) is dropped. DeepSeek has no domain
    filter setting, so a domain limit becomes `site:` in its query and the exclusions are applied to what comes back."""
    if not query or not query.strip():
        return []
    skip = [d.lower() for d in (exclude_domains or [])]

    def keep(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        out = []
        for r in rows:
            host = _host_of(r.get("url") or "")
            if any(host == d or host.endswith("." + d) for d in skip):
                continue
            if must_mention:
                blob = re.sub(r"[^a-z0-9]", "", f"{r.get('title') or ''} {r.get('snippet') or ''} {r.get('summary') or ''} {r.get('url') or ''}".lower())
                if not any(k in blob for k in must_mention):
                    continue
            out.append(r)
        return out

    # Tavily first, then DeepSeek. engine="deepseek" is the second opinion when Tavily's results did not pass the checks.
    # Tavily's own exclude_domains list steers its ranking away from the company (live test: "Official website of Gails" returned
    # airport and hotel pages with the list, gails.com without it), so directories are dropped here, from a slightly longer result list.
    if engine != "deepseek":
        rows = keep(await search_tavily(query, max_results=max_results + (5 if skip else 0), include_domains=include_domains, depth=depth, meter=meter))[:max_results]
        if rows:
            logger.info("web search %r answered by Tavily (%d results)", query[:80], len(rows))
            return rows
    if engine == "tavily":
        return []
    ds_query = query + (f" site:{include_domains[0]}" if include_domains else "")
    rows = keep(await search_deepseek(ds_query, max_results=max_results, need_content=False))
    if rows:
        if meter is not None:
            meter["searches"] = meter.get("searches", 0) + 1
            meter["deepseek_searches"] = meter.get("deepseek_searches", 0) + 1
        logger.info("web search %r answered by DeepSeek (%d results)", query[:80], len(rows))
        return [{**r, "engine": "deepseek"} for r in rows]
    logger.warning("web search %r found nothing. If this keeps happening, check Platform Keys > Leads: the DeepSeek search box and key, "
                   "or a Tavily key. Without one of them there is no web search.", query[:80])
    return []


async def search_open_web(query: str, max_results: int = 5) -> List[Dict[str, str]]:
    """Web search through the platform's search APIs only, in this order:
    1. Tavily (when a key is saved under Platform Keys)
    2. DeepSeek search (when ticked under Platform Keys, same key as DeepSeek's writing models)
    The free scraped engines (DuckDuckGo, Bing) are not used: they were blocked or off-topic, which made lookups fail quietly.
    Each engine's off-topic results are dropped; an engine left with none hands over to the next."""
    if not query or not query.strip():
        return []
    results = _on_topic(await search_tavily(query, max_results=max_results), query)
    if results:
        logger.info("web search %r answered by Tavily (%d results)", query[:80], len(results))
        return results
    results = _on_topic(await search_deepseek(query, max_results=max_results), query)
    if results:
        logger.info("web search %r answered by DeepSeek (%d results)", query[:80], len(results))
        return results
    logger.warning("web search %r found nothing. If this keeps happening, check Platform Keys > Leads: the DeepSeek search box and "
                   "key, or a Tavily key. Without one of them there is no web search.", query[:80])
    return []


search_duckduckgo = search_open_web


def _harvest_contacts_from_text(blob: str) -> Tuple[List[str], List[str]]:
    """Pull emails + phones from search snippets / titles."""
    emails: List[str] = []
    phones: List[str] = []
    text = blob or ""
    for em in re.findall(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+", text):
        clean_em = em.strip(".,;:\"'()<>").lower()
        if _is_public_email(clean_em) and clean_em not in emails:
            emails.append(clean_em)
    for pm in re.findall(r"(?:\+?\d{1,3}[-.\s]?)?\(?\d{2,4}\)?[-.\s]?\d{3,4}[-.\s]?\d{3,4}", text):
        clean_pm = pm.strip(".,;:\"'<>")
        if _is_real_phone(clean_pm) and clean_pm not in phones:
            phones.append(clean_pm)
    return emails, phones


def _homepage_from_url(url: str) -> str:
    try:
        cleaned = _unwrap_result_url(url or "")
        if not cleaned:
            return ""
        p = urllib.parse.urlparse(cleaned if "://" in cleaned else "https://" + cleaned)
        host = (p.netloc or "").lower()
        if host.startswith("www."):
            host = host[4:]
        if not host or _is_junk_web_host(host):
            return ""
        return f"https://{host}"
    except Exception:
        return ""


def _usable_website(url: str) -> str:
    """Return a clean https homepage or empty — never search-engine wrappers."""
    home = _homepage_from_url(url or "")
    if home:
        return home
    raw = _unwrap_result_url(url or "").strip()
    if not raw or _is_junk_web_host(raw):
        return ""
    if not raw.startswith("http"):
        raw = "https://" + raw.lstrip("/")
    return _homepage_from_url(raw)

EMAIL_JUNK = (
    "noreply", "no-reply", "donotreply", "do-not-reply", "sentry.io", "wixpress", "example.com",
    "wordpress", "cloudflare", "schema.org", "png", "jpg", "svg", "css", "js",
    "wix.com", "squarespace", "cookiebot", "godaddy", "domain@", "abuse@", "postmaster@",
    "webmaster@", "privacy@", "legal@", "support@github", "mailer-daemon",
)

SOCIAL_HOSTS = {
    "linkedin": ("linkedin.com", "lnkd.in"),
    "twitter": ("twitter.com", "x.com"),
    "facebook": ("facebook.com", "fb.com", "fb.me"),
    "instagram": ("instagram.com",),
    "youtube": ("youtube.com", "youtu.be"),
    "reddit": ("reddit.com/r/", "reddit.com/user/", "reddit.com/u/"),
    "tiktok": ("tiktok.com/@",),
    "github": ("github.com/",),
    "crunchbase": ("crunchbase.com/organization",),
}

SOCIAL_JUNK = (
    "/sharer", "/share.php", "/share?", "/intent/", "/dialog/", "/plugins/",
    "/privacy", "/policy", "/login", "/signup", "/register", "/help", "/legal",
    "/watch", "/embed/", "/reel/", "/reels/", "/stories/", "/hashtag/",
    "/search", "/home", "/feed", "/i/web", "/i/flow", "/addthis",
    "/tr?", "/checkpoint", "/recover", "/oauth", "/jobs/", "/pulse/",
    "/posts/", "/sharing", "/company/login",
    "github.com/login", "github.com/features", "github.com/about", "github.com/pricing",
    "youtube.com/watch", "youtu.be/",
)

SOCIAL_FIND_RE = re.compile(
    r"https?://(?:(?:www|[a-z]{2})\.)?(?:"
    r"linkedin\.com/(?:company|in|school)/[A-Za-z0-9_\-%]+"
    r"|lnkd\.in/[A-Za-z0-9_\-]+"
    r"|(?:twitter|x)\.com/@?[A-Za-z0-9_]{1,30}"
    r"|facebook\.com/[A-Za-z0-9.\-]+"
    r"|fb\.com/[A-Za-z0-9.\-]+"
    r"|instagram\.com/[A-Za-z0-9_.]+"
    r"|youtube\.com/(?:@|channel/|c/|user/)[A-Za-z0-9_\-]+"
    r"|tiktok\.com/@[A-Za-z0-9._]+"
    r"|reddit\.com/r/[A-Za-z0-9_]+"
    r"|crunchbase\.com/organization/[A-Za-z0-9_\-]+"
    r")",
    re.I,
)


def _clean_href(href: str) -> str:
    href = (href or "").strip().strip("'\"")
    if href.startswith("//"):
        return "https:" + href
    return href


_ROLE_WORDS = {
    "ceo", "cfo", "coo", "cto", "cmo", "cio", "founder", "co-founder", "cofounder",
    "director", "managing", "president", "vp", "svp", "evp", "head", "officer",
    "manager", "lead", "owner", "partner", "chairman", "chair", "executive",
}
_ROLE_PHRASES = {
    "managing director", "chief executive", "chief executive officer",
    "decision maker", "decision-maker", "operations lead", "vp of operations",
    "general manager", "managing partner",
}
_NON_NAME_WORDS = {
    "new", "york", "los", "angeles", "san", "francisco", "hong", "kong",
    "united", "states", "kingdom", "north", "south", "east", "west",
    "inc", "ltd", "corp", "llc", "group", "company", "plc", "gmbh",
    "limited", "international", "america", "europe", "asia", "city",
}


def clean_tel(raw: str) -> str:
    """A phone as written in a link or page: "%2002033717939" is a space plus the number, so decode it first."""
    from urllib.parse import unquote

    return unquote(str(raw or "")).split(";")[0].strip()


def _is_real_phone(raw: str) -> bool:
    if not raw or "%" in raw:
        return False
    if "555-0" in raw or "inferred" in raw.lower() or "reg" in raw.lower() or "company" in raw.lower():
        return False
    digits = re.sub(r"\D", "", raw)
    if len(digits) < 9 or len(digits) > 15:
        return False
    if digits.startswith("202") or digits.startswith("000"):
        return False
    # UK 8-digit or 9-digit starting with 0 without standard UK prefix (likely Companies House number e.g. 09446231)
    if len(digits) == 8:
        return False
    if len(digits) == 9 and digits.startswith("0") and not raw.startswith("+"):
        return False
    # Dates / year-year / year+headcount (8–9 digits). Do not treat 10+ digit
    # NANP numbers whose area code is 201–209 as years (e.g. 2015551234).
    if re.fullmatch(r"(?:19|20)\d{2}(?:19|20)\d{2}", digits):
        return False
    if (
        len(digits) <= 9
        and re.match(r"^(?:19|20)\d{2}", digits)
        and "+" not in raw
        and not re.search(r"[()+\-]", raw)
    ):
        return False
    if "." in raw:
        dot_parts = raw.split(".")
        # Allow standard US phone 3.3.4 (e.g. 800.555.1212) but reject European financial numbers like 1.035.413.496
        if len(dot_parts) > 3 or (len(dot_parts) == 3 and not (len(dot_parts[0]) == 3 and len(dot_parts[1]) == 3 and len(dot_parts[2]) == 4)):
            return False
    if len(set(digits)) == 1:
        return False
    if digits in {"1234567890", "0123456789", "9876543210"}:
        return False
    return _dialable(raw, digits)


def _nanp(ten: str) -> bool:
    """A US/Canada number: area code and exchange both start 2 to 9."""
    return len(ten) == 10 and ten[0] in "23456789" and ten[3] in "23456789"


def _dialable(raw: str, digits: str) -> bool:
    """Whether a phone-shaped string is a number someone can dial. UK first: 0 or +44 numbers must have a real UK
    length and range; +1 must be a real US/Canada number; another +country code keeps 8 to 15 digits. With no prefix,
    10 digits are a US/Canada number or a UK number missing its 0, and 9 digits only a UK number missing its 0.
    Unbalanced brackets ("844) 744-3512") mean the number was cut from the text and is not kept."""
    from app.services.company_contacts import is_uk_phone

    s = raw.strip()
    depth = 0
    for ch in s:
        depth += 1 if ch == "(" else -1 if ch == ")" else 0
        if depth < 0 or depth > 1:
            return False
    if depth:
        return False
    if s.startswith("+") or digits.startswith("00"):
        d = digits[2:] if digits.startswith("00") else digits
        if d.startswith("44"):
            return is_uk_phone("+" + d)
        if d.startswith("1"):
            return _nanp(d[1:])
        return 8 <= len(d) <= 15
    if digits.startswith("0"):
        return is_uk_phone(digits)
    if digits.startswith("44") and len(digits) in (12, 13):
        return is_uk_phone("+" + digits)
    if digits.startswith("1") and len(digits) == 11:
        return _nanp(digits[1:])
    if len(digits) == 10:
        return _nanp(digits) or is_uk_phone("0" + digits)
    if len(digits) == 9:
        return is_uk_phone("0" + digits)
    return False


def _normalized_phone_digits(raw: str) -> str:
    """The national significant number, so the same line scraped as "+441384221642",
    "01384 221 642" and "1384 221 642" (three formats from three pages) all collapse to one
    discovered_phones entry instead of showing up as three different numbers."""
    digits = re.sub(r"\D", "", raw or "")
    if digits.startswith("44") and len(digits) > 10:
        digits = "0" + digits[2:]
    elif not digits.startswith("0") and 9 <= len(digits) <= 10:
        digits = "0" + digits
    return digits


# firstname.lastname@ / firstname_lastname@ -- a named person's own mailbox, not a shared/role
# inbox. Lets the dossier show "Ellis Blackham" instead of a bare, unattributed email address.
_NAME_LOCAL_PART = re.compile(r"^[a-z]{2,}[._-][a-z]{2,}$")
_ROLE_MAILBOX_LOCAL_PARTS = {
    "info", "sales", "hello", "contact", "enquiries", "enquiry", "support", "admin",
    "office", "accounts", "hr", "careers", "marketing", "press", "media", "team", "mail",
}


def name_from_email(email: str) -> str:
    """Best-effort person name from a named mailbox's local part, or "" for a role/shared inbox
    (info@, sales@, etc.) that should be shown as the company's general contact, not a person."""
    local = (email or "").split("@")[0].lower()
    if local in _ROLE_MAILBOX_LOCAL_PARTS or not _NAME_LOCAL_PART.match(local):
        return ""
    return " ".join(p.capitalize() for p in re.split(r"[._-]+", local))


async def _telnyx_confirmed_phone(raw: str) -> str:
    """Confirm a phone-shaped string found in a search snippet is a real, assigned number via
    Telnyx Number Lookup — the one master Telnyx key already used platform-wide, no account or
    setup needed for this org (Number Lookup is a stateless lookup, not tied to a billing group).
    Best-effort: a configuration gap or a transient Telnyx error never blocks discovery, only a
    number Telnyx actively confirms is invalid gets blanked out."""
    if not raw:
        return ""
    try:
        from app.services.numbers import normalize
        from app.services.telnyx_client import TelnyxClient, TelnyxError, platform_key

        e164 = normalize(raw)
        if not e164 or not platform_key():
            return raw  # can't normalize, or Telnyx isn't connected on this platform yet
        telnyx = TelnyxClient(platform_key())

        async def ask(client, key):
            try:
                data = await client.lookup_number(e164)
                return Answer(data, outcome="found" if (data.get("carrier") or data.get("caller_name")) else "none", status=200)
            except TelnyxError as err:
                if err.status in (404, 422):
                    return Answer(outcome="none", status=err.status, error="unknown_number")
                return Answer(outcome="error", status=err.status or None)

        from app.providers.gateway import masked_number

        # Plan, cost cap, circuit breaker and one log row: providers/gateway.py.
        res = await call_provider("telnyx_lookup", "number_lookup", ask, key=telnyx.api_key, client=telnyx, feature="phone_confirm",
                                  looked_for=masked_number(e164))
        if res.outcome == "found":
            return e164
        return "" if res.outcome == "none" else raw  # a number the network denies is blanked; anything else keeps what was found
    except Exception:
        return raw


_EXEC_TITLES = re.compile(r"\b(?:CEO|Founder|Managing Director|COO|CTO|CMO)\b")


def _is_person_name(raw: str) -> bool:
    """Accept a real person name. Reject job titles and role hints."""
    name = (raw or "").strip()
    if not name:
        return False
    compact = re.sub(r"[^a-z]+", " ", name.lower()).strip()
    if compact in _ROLE_WORDS or compact in _ROLE_PHRASES:
        return False
    parts = [p for p in re.split(r"\s+", name) if p]
    if len(parts) < 2 or len(parts) > 5:
        return False
    if any(p.lower().rstrip(".") in _ROLE_WORDS for p in parts):
        return False
    if any(p.lower().rstrip(".") in _NON_NAME_WORDS for p in parts):
        return False
    if _junk_name(name):
        return False
    particles = {"de", "da", "van", "von", "der", "la", "le", "di", "du"}
    for p in parts:
        if p.lower() in particles:
            continue
        if not re.match(r"^[A-Z][a-zA-Z'-]+$", p):
            return False
    return True


# Template text and page labels a page-reading model has returned as people ("First Last", "Ie Support", "Speaking Invitations").
_PLACEHOLDER_NAMES = {
    "first last", "firstname lastname", "first name last name", "first name", "last name", "full name", "your name",
    "name surname", "first surname", "john doe", "jane doe", "joe bloggs", "jane bloggs", "test user", "lorem ipsum",
    "team member", "staff member", "contact name", "person name",
}
_LABEL_WORDS = {
    "support", "team", "teams", "invitation", "invitations", "speaking", "speaker", "speakers", "contact", "contacts", "careers",
    "career", "jobs", "sales", "info", "information", "admin", "administrator", "enquiries", "enquiry", "help", "helpdesk", "service",
    "services", "customer", "customers", "office", "reception", "accounts", "marketing", "media", "press", "news", "blog", "events",
    "privacy", "policy", "cookies", "terms", "login", "logout", "subscribe", "newsletter", "menu", "about", "faq", "faqs", "legal",
    "department", "general", "booking", "bookings", "request", "quote", "opportunities", "partnerships", "testimonials", "reviews",
    "staff", "people", "board", "directors", "management", "leadership", "our", "your", "us", "the", "and", "of", "for", "with",
    "name", "surname", "firstname", "lastname", "email", "phone", "telephone", "tel", "mobile", "address", "website", "click", "here",
    "ceo", "cfo", "coo", "cto", "cmo", "cio", "founder", "co-founder", "cofounder", "director", "manager", "president", "officer",
    "executive", "chairman", "chief", "vp", "ltd", "limited", "plc", "llp", "llc", "inc", "group", "company", "holdings",
}
_NAME_PARTICLES = {"de", "da", "del", "della", "van", "von", "der", "den", "la", "le", "di", "du", "bin", "al", "el", "ter", "ten", "dos"}
_NAME_WORD = re.compile(r"^[^\W\d_]+(?:['’\-][^\W\d_]+)*\.?$")
_INITIALS = re.compile(r"^(?:[^\W\d_]\.)+$|^[^\W\d_]$")


def _junk_name(raw: str) -> bool:
    """A placeholder, or text with a page-label or job word in it."""
    words = re.sub(r"\s+", " ", (raw or "").strip()).lower()
    if words in _PLACEHOLDER_NAMES:
        return True
    return any(w.strip(".,") in _LABEL_WORDS for w in words.split(" "))


def looks_like_person_name(raw: str) -> bool:
    """A real person's name as a page prints it: 2 to 4 words of letters (accents, hyphens, apostrophes and initials kept),
    each capitalised, not all capitals, with no digits or other punctuation and no page-label or job words."""
    name = re.sub(r"\s+", " ", str(raw or "").strip())
    if not name or len(name) > 60 or _junk_name(name):
        return False
    parts = name.split(" ")
    if not 2 <= len(parts) <= 4:
        return False
    letters = re.sub(r"[^\w]|\d|_", "", name)
    if len(letters) > 3 and letters.isupper():
        return False
    for p in parts:
        if p.lower() in _NAME_PARTICLES:
            continue
        if not (_NAME_WORD.match(p) or _INITIALS.match(p)) or not p[0].isupper():
            return False
    last = parts[-1]
    return not _INITIALS.match(last) and len(last.rstrip(".")) >= 2



def _is_public_email(raw: str) -> bool:
    em = (raw or "").strip().lower()
    if "@" not in em or em.endswith((".png", ".jpg", ".svg", ".css", ".js", ".webp")):
        return False
    if any(j in em for j in EMAIL_JUNK):
        return False
    local, _, domain = em.partition("@")
    if not local or not domain or "." not in domain:
        return False
    if len(local) < 2 or len(domain) < 4:
        return False
    return True


def _email_fits_context(email: str, person: str = "", company: str = "", site_host: str = "") -> bool:
    """Reject random free-mail addresses that do not match the person/company."""
    em = (email or "").strip().lower()
    if not _is_public_email(em):
        return False
    local, _, domain = em.partition("@")
    host = (site_host or "").lower().split(":")[0]
    if host and host in domain:
        return True
    # Corporate / non-free mail from crawled pages — keep
    if domain not in _FREE_MAIL:
        return True
    # Free mail only if local part looks like the person name
    parts = re.findall(r"[a-z]+", (person or "").lower())
    local_c = re.sub(r"[^a-z0-9]", "", local)
    if len(parts) >= 2:
        first, last = parts[0], parts[-1]
        if len(first) >= 2 and len(last) >= 2:
            if first in local_c and last in local_c:
                return True
            if local_c in {f"{first}{last}", f"{first[0]}{last}", f"{first}{last[0]}", f"{last}{first}"}:
                return True
            if f"{first}.{last}" in local or f"{first}_{last}" in local:
                return True
    # Company token in local part (rare for free mail) — still weak, skip
    return False


def _pick_best_email(emails: List[str], person: str = "", company: str = "", site_host: str = "") -> str:
    ranked = [e for e in emails if _email_fits_context(e, person, company, site_host)]
    if not ranked:
        return ""
    host = (site_host or "").lower().split(":")[0]
    if host:
        domain_hit = [e for e in ranked if host in e.split("@")[-1]]
        if domain_hit:
            return domain_hit[0]
    non_free = [e for e in ranked if e.split("@")[-1] not in _FREE_MAIL]
    return (non_free or ranked)[0]


def _html_for_parse(html: str, cap: int = 280000) -> str:
    if not html:
        return ""
    if len(html) <= cap:
        return html
    head = html[: int(cap * 0.62)]
    tail = html[-int(cap * 0.38) :]
    return head + "\n<!--trim-->\n" + tail


def _normalize_social_url(url: str) -> str:
    href = _clean_href(url)
    if not href or href.startswith(("javascript:", "mailto:", "tel:", "#")):
        return ""
    low = href.lower()
    if not href.startswith("http"):
        if any(h in low for h in (
            "linkedin.com", "lnkd.in", "twitter.com", "x.com", "facebook.com",
            "fb.com", "instagram.com", "youtube.com", "tiktok.com", "reddit.com",
            "github.com", "crunchbase.com",
        )):
            href = "https://" + href.lstrip("/")
        else:
            return ""
    parsed = urllib.parse.urlparse(href)
    host = (parsed.netloc or "").lower()
    if host.startswith("www."):
        host = host[4:]
    path = (parsed.path or "").rstrip("/")
    scheme = "https"
    return urllib.parse.urlunparse((scheme, host, path, "", "", ""))


def _social_key_from_url(url: str) -> Optional[str]:
    low = (url or "").lower()
    if not low:
        return None
    if any(j in low for j in SOCIAL_JUNK):
        return None
    parsed = urllib.parse.urlparse(low if "://" in low else "https://" + low)
    host = (parsed.netloc or "").lower()
    path = parsed.path or ""
    if host.startswith("www."):
        host = host[4:]
    if host.endswith(".linkedin.com") or host == "linkedin.com" or host == "lnkd.in":
        if "/company/" in path or "/in/" in path or "/school/" in path or host == "lnkd.in":
            return "linkedin"
        return None
    if host in ("twitter.com", "x.com", "mobile.twitter.com"):
        handle = path.strip("/").split("/")[0].lstrip("@")
        if handle and handle not in ("intent", "share", "i", "home", "search", "explore", "settings", "privacy"):
            return "twitter"
        return None
    if host in ("facebook.com", "fb.com", "m.facebook.com", "fb.me"):
        slug = path.strip("/").split("/")[0]
        if slug and slug not in ("sharer", "share", "dialog", "plugins", "tr", "watch", "photo", "permalink.php", "groups"):
            return "facebook"
        return None
    if host in ("instagram.com", "www.instagram.com"):
        slug = path.strip("/").split("/")[0]
        if slug and slug not in ("p", "reel", "reels", "stories", "share", "accounts", "explore", "instagram"):
            return "instagram"
        return None
    if host in ("youtube.com", "m.youtube.com", "youtu.be"):
        if host == "youtu.be":
            return None
        if any(path.startswith(p) for p in ("/@", "/channel/", "/c/", "/user/")):
            return "youtube"
        return None
    for key, needles in SOCIAL_HOSTS.items():
        if any(n in low for n in needles):
            if key in ("linkedin", "twitter", "facebook", "instagram", "youtube"):
                continue
            return key
    return None


def _social_quality(key: str, url: str) -> int:
    low = (url or "").lower()
    if not url or any(j in low for j in SOCIAL_JUNK):
        return 0
    if key == "linkedin":
        if "/company/" in low:
            return 12
        if "/school/" in low:
            return 8
        if "lnkd.in/" in low:
            return 6
        if "/in/" in low:
            return 3
        return 1
    if key == "youtube":
        if "/@" in low or "/channel/" in low:
            return 8
        return 4
    if key == "twitter":
        return 7
    if key == "facebook":
        return 6
    if key == "instagram":
        return 6
    return 5


def _remember_social(socials: dict, url: str) -> None:
    cleaned = _normalize_social_url(url)
    if not cleaned:
        return
    key = _social_key_from_url(cleaned)
    if not key:
        return
    score = _social_quality(key, cleaned)
    if score <= 0:
        return
    prev = socials.get(key) or ""
    if not prev or score > _social_quality(key, prev):
        socials[key] = cleaned


def _harvest_jsonld(soup: BeautifulSoup, socials: dict, phones: Optional[set] = None, emails: Optional[set] = None) -> None:
    for script in soup.find_all("script"):
        stype = " ".join(script.get("type") or "").lower()
        if "ld+json" not in stype:
            continue
        raw = (script.string or script.get_text() or "").strip()
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except Exception:
            continue
        nodes: List[Any] = data if isinstance(data, list) else [data]
        expanded: List[Any] = []
        for node in nodes:
            if isinstance(node, dict) and isinstance(node.get("@graph"), list):
                expanded.extend(node["@graph"])
            else:
                expanded.append(node)
        for node in expanded:
            if not isinstance(node, dict):
                continue
            same = node.get("sameAs") or []
            if isinstance(same, str):
                same = [same]
            for item in same:
                if isinstance(item, str):
                    _remember_social(socials, item)

            # Official telephone from Schema.org
            if phones is not None:
                tel = node.get("telephone") or node.get("phone")
                if tel:
                    tels = tel if isinstance(tel, list) else [tel]
                    for t in tels:
                        if _is_real_phone(str(t)):
                            phones.add(str(t).strip())

            # Official email from Schema.org
            if emails is not None:
                em = node.get("email")
                if em:
                    ems = em if isinstance(em, list) else [em]
                    for e in ems:
                        if _is_public_email(str(e)):
                            emails.add(str(e).lower().strip())


def _harvest_regex_urls(html: str, socials: dict) -> None:
    if not html:
        return
    sample = html if len(html) <= 500000 else html[:280000] + html[-160000:]
    for match in SOCIAL_FIND_RE.finditer(sample):
        _remember_social(socials, match.group(0).rstrip(").,;\"'<>\\"))


def _harvest_soup(soup: BeautifulSoup, phones: set, emails: set, socials: dict) -> List[str]:
    extra_pages = []
    text = soup.get_text(separator=" ")
    for pm in re.findall(r'(?:\+?\d{1,3}[-.\s]?)?\(?\d{2,4}\)?[-.\s]?\d{3,4}[-.\s]?\d{3,4}', text):
        if _is_real_phone(pm):
            phones.add(pm.strip())
    for em in re.findall(r'[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+', text):
        if _is_public_email(em):
            emails.add(em.lower())
    _harvest_jsonld(soup, socials, phones, emails)
    for tag in soup.find_all(["a", "link"]):
        href = _clean_href(tag.get("href") or tag.get("data-href") or tag.get("data-url") or "")
        low = href.lower()
        if low.startswith("tel:"):
            cand = clean_tel(href.split(":", 1)[-1])
            if _is_real_phone(cand):
                phones.add(cand)
            continue
        if low.startswith("mailto:"):
            cand = href.split(":", 1)[-1].split("?")[0]
            if _is_public_email(cand):
                emails.add(cand.lower())
            continue
        rel = " ".join(tag.get("rel") or []).lower()
        if href:
            _remember_social(socials, href)
        if href and (
            any(p in low for p in ("/contact", "/about", "/impressum", "/support", "/connect"))
            or "me" in rel.split()
        ):
            extra_pages.append(href)
        label = " ".join(
            filter(None, [tag.get("aria-label"), tag.get("title"), tag.get("class") and " ".join(tag.get("class"))])
        ).lower()
        if href and any(w in label for w in ("linkedin", "facebook", "instagram", "twitter", "youtube", "tiktok")):
            _remember_social(socials, href)
    return extra_pages


def _pick_follow_pages(extra: List[str], origin: str, netloc: str) -> List[str]:
    ranked: List[Tuple[int, str]] = []
    for href in extra:
        abs_url = urllib.parse.urljoin(origin + "/", href)
        parsed = urllib.parse.urlparse(abs_url)
        if parsed.netloc != netloc:
            continue
        low = abs_url.lower()
        if any(skip in low for skip in ("linkedin.com", "facebook.com", "instagram.com", "twitter.com", "x.com")):
            continue
        score = 0
        if any(w in low for w in ("/team", "/our-team", "/meet-the-team", "/staff", "/people")):
            score = 5  # named individuals + their own contact details live here, when it exists
        elif "/contact" in low:
            score = 4
        elif "/about-us" in low or "/aboutus" in low:
            score = 3
        elif "/about" in low:
            score = 2
        elif "/support" in low or "/impressum" in low:
            score = 1
        if score:
            ranked.append((score, abs_url.split("#")[0]))
    ranked.sort(key=lambda x: x[0], reverse=True)
    seen = set()
    out = []
    for _, url in ranked:
        if url in seen:
            continue
        seen.add(url)
        out.append(url)
        if len(out) >= 2:  # a team-ish page AND a contact-ish page, when both exist
            break
    return out


async def _ingest_html(html: str, phones: set, emails: set, socials: dict) -> List[str]:
    clipped = _html_for_parse(html)
    _harvest_regex_urls(html, socials)
    soup = BeautifulSoup(clipped, "html.parser")
    extra = _harvest_soup(soup, phones, emails, socials)
    title = soup.title.get_text(strip=True) if soup.title else ""
    meta_desc = soup.find("meta", attrs={"name": "description"}) or soup.find("meta", attrs={"property": "og:description"})
    description = ""
    if meta_desc and meta_desc.get("content"):
        description = meta_desc["content"].strip()
    return extra, title, description


_TEAM_SCHEMA = {
    "type": "object",
    "properties": {
        "team": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "title": {"type": "string", "description": "Their job title/role, if shown."},
                    "phone": {"type": "string", "description": "Their own direct number, only if shown right next to their name -- never a generic switchboard number."},
                    "email": {"type": "string", "description": "Their own email, only if shown right next to their name -- never a generic info@/sales@ inbox."},
                },
                "required": ["name"],
            },
        }
    },
    "required": ["team"],
}
_TEAM_SYSTEM = (
    "Find every named person on this page along with whatever is shown right next to their name -- "
    "job title, their own phone, their own email. Only attach a phone/email to a person when it's "
    "clearly theirs specifically (beside their name/title in the same block); never pair up a phone "
    "or email found elsewhere on the page just because a name also appears somewhere on it, and never "
    "use a shared company inbox (info@, sales@, enquiries@) or a general switchboard number as a "
    "person's own. A name is a real person's first and last name as printed on the page: never template text "
    "(\"First Last\", \"Your Name\"), a heading, a button or a department (\"Support\", \"Speaking Invitations\"), and never "
    "make one up. If nothing is genuinely tied to a specific named person, return an empty list."
)


async def _extract_team(page_text: str, *, db=None, scope: str = "leadgen") -> List[Dict[str, str]]:
    """The actual fix for "whose phone/email is whose": an LLM read of one page's real layout,
    told explicitly to only keep a contact detail that's genuinely next to a person's name -- not
    the flat, unlinked phone/email sets _harvest_soup collects from the whole page for the
    company's own general contact info (which still has its own separate, valid use)."""
    if not page_text or not page_text.strip():
        return []
    from app.services import llm_gateway

    try:
        result = await llm_gateway.extract_structured(
            system_prompt=_TEAM_SYSTEM, user_text=page_text[:6000], schema=_TEAM_SCHEMA,
            tool_name="extract_team", db=db, scope=scope, max_tokens=800,
        )
    except Exception as err:
        logger.debug(f"[enrichment] team extraction failed: {err}")
        return []
    out: List[Dict[str, str]] = []
    for t in (result or {}).get("team") or []:
        name = re.sub(r"\s+", " ", str(t.get("name") or "")).strip() if isinstance(t, dict) else ""
        if not looks_like_person_name(name):
            continue
        phone = str(t.get("phone") or "").strip()
        out.append({"name": name[:120], "title": str(t.get("title") or "")[:120],
                    "phone": phone[:60] if _is_real_phone(phone) else "", "email": str(t.get("email") or "")[:200].lower()})
    return out[:10]


def _site_signals(pages: Any) -> Dict[str, Any]:
    if not pages:
        return {}
    from app.services import site_signals

    return site_signals.extract(pages)


async def crawl_homepage_contacts(domain_url: str, *, db=None, scope: str = "leadgen") -> Dict[str, Any]:
    clean_url = domain_url.strip()
    if not clean_url.startswith("http"):
        clean_url = "https://" + clean_url

    phones = set()
    emails = set()
    socials = {}
    title = ""
    description = ""
    team: List[Dict[str, str]] = []
    seen_names = set()
    pages: List[Dict[str, str]] = []  # the site's own words, for site_signals (software, MTD, hiring)

    def _keep_page(url: str, html: str) -> None:
        if len(pages) >= 6:
            return
        try:
            from app.services.crawler_service import extract_clean_text_from_html

            pages.append({"url": url, "text": extract_clean_text_from_html(html)[1][:20000]})
        except Exception:
            pass

    def _merge_team(found: List[Dict[str, str]]) -> None:
        for t in found:
            key = t["name"].strip().lower()
            if key and key not in seen_names:
                seen_names.add(key)
                team.append(t)

    try:
        limits = httpx.Limits(max_keepalive_connections=5, max_connections=8)
        timeout = httpx.Timeout(10.0, connect=4.0)
        async with httpx.AsyncClient(headers=SEARCH_HEADERS, timeout=timeout, follow_redirects=True, limits=limits) as client:
            resp = await client.get(clean_url)
            if resp.status_code == 200:
                extra, title, description = await _ingest_html(resp.text, phones, emails, socials)
                _keep_page(str(resp.url), resp.text)
                parsed = urllib.parse.urlparse(str(resp.url))
                origin = f"{parsed.scheme}://{parsed.netloc}"
                follow = _pick_follow_pages(extra, origin, parsed.netloc) if extra else []
                guesses = [urllib.parse.urljoin(origin + "/", g) for g in
                           ("contact", "contact-us", "about", "about-us", "team", "our-team", "meet-the-team")]
                seen = set()
                for abs_url in follow + guesses:
                    if abs_url in seen or len(seen) >= 5:
                        continue
                    seen.add(abs_url)
                    try:
                        extra_resp = await client.get(abs_url)
                        if extra_resp.status_code == 200:
                            await _ingest_html(extra_resp.text, phones, emails, socials)
                            _keep_page(abs_url, extra_resp.text)
                            if len(team) < 10:
                                from app.services.crawler_service import extract_clean_text_from_html

                                _, page_text = extract_clean_text_from_html(extra_resp.text)
                                _merge_team(await _extract_team(page_text, db=db, scope=scope))
                    except Exception:
                        pass
    except Exception as e:
        logger.warning(f"Could not crawl domain {clean_url}: {e}")

    return {
        "title": title,
        "description": description,
        "phones": list(phones)[:8],
        "emails": list(emails)[:8],
        "socials": socials,
        "team": team,
        "pages": pages,
    }

# UK dialling codes of towns and cities. A firm's number in one town starts with that town's code,
# so its other offices' numbers can be told apart ("0121" Birmingham, "01752" Plymouth).
_UK_AREA_CODES = {
    "london": "020", "birmingham": "0121", "solihull": "0121", "sutton coldfield": "0121", "leeds": "0113",
    "sheffield": "0114", "nottingham": "0115", "leicester": "0116", "bristol": "0117", "reading": "0118",
    "edinburgh": "0131", "glasgow": "0141", "liverpool": "0151", "manchester": "0161", "salford": "0161",
    "stockport": "0161", "newcastle": "0191", "sunderland": "0191", "gateshead": "0191", "cardiff": "029",
    "belfast": "028", "southampton": "023", "portsmouth": "023", "coventry": "024", "plymouth": "01752",
    "worcester": "01905", "exeter": "01392", "cambridge": "01223", "oxford": "01865", "york": "01904",
    "bradford": "01274", "hull": "01482", "preston": "01772", "stoke": "01782", "derby": "01332",
    "norwich": "01603", "brighton": "01273", "bournemouth": "01202", "poole": "01202", "aberdeen": "01224",
    "dundee": "01382", "swansea": "01792", "newport": "01633", "wolverhampton": "01902", "walsall": "01922",
    "dudley": "01384", "milton keynes": "01908", "northampton": "01604", "peterborough": "01733",
    "cheltenham": "01242", "gloucester": "01452", "bath": "01225", "chester": "01244", "warrington": "01925",
    "bolton": "01204", "blackburn": "01254", "blackpool": "01253", "lancaster": "01524", "carlisle": "01228",
    "middlesbrough": "01642", "darlington": "01325", "halifax": "01422", "huddersfield": "01484",
    "wakefield": "01924", "doncaster": "01302", "rotherham": "01709", "barnsley": "01226", "lincoln": "01522",
    "ipswich": "01473", "colchester": "01206", "chelmsford": "01245", "southend": "01702", "st albans": "01727",
    "luton": "01582", "bedford": "01234", "swindon": "01793", "salisbury": "01722", "guildford": "01483",
    "canterbury": "01227", "maidstone": "01622", "truro": "01872", "taunton": "01823", "shrewsbury": "01743",
    "telford": "01952", "hereford": "01432", "inverness": "01463", "perth": "01738", "stirling": "01786",
}
_TOWN_OF_CODE: Dict[str, str] = {}
for _town, _code in _UK_AREA_CODES.items():
    _TOWN_OF_CODE.setdefault(_code, _town)  # the first town listed names the code


def _uk_number(phone: str) -> str:
    """A UK number as dialled at home: "+44 (0)121 456 7890" -> "01214567890"."""
    digits = re.sub(r"\D", "", phone or "")
    if digits.startswith("00"):
        digits = digits[2:]
    return "0" + digits[2:].lstrip("0") if digits.startswith("44") else digits


def _dialling_code(phone: str) -> str:
    number = _uk_number(phone)
    return max((c for c in _TOWN_OF_CODE if number.startswith(c)), key=len, default="")


def _code_for_place(place: str) -> str:
    low = (place or "").lower()
    towns = [t for t in _UK_AREA_CODES if re.search(rf"\b{re.escape(t)}\b", low)]
    return _UK_AREA_CODES[max(towns, key=len)] if towns else ""


def _town_in_email(email: str) -> str:
    """The town an office address is for: "exeter@firm.co.uk" -> "exeter"."""
    words = set(re.split(r"[._+-]", (email or "").split("@")[0].lower()))
    return next((t for t in _UK_AREA_CODES if t.replace(" ", "") in words), "")


_GENERAL_MAILBOXES = {"info", "hello", "enquiries", "enquiry", "contact", "office", "admin", "mail", "reception", "sales", "help"}
_JOB_MAILBOXES = {"jobs", "careers", "career", "recruitment", "vacancies", "hr", "cv"}


def _mailbox_rank(email: str) -> int:
    """General addresses (info@) first, people's next, recruitment (jobs@) last."""
    local = (email or "").split("@")[0].lower()
    return 0 if local in _GENERAL_MAILBOXES else 2 if local in _JOB_MAILBOXES else 1


def _split_by_office(phones: List[str], emails: List[str], place: str,
                     page_phones: List[str], page_emails: List[str]) -> Tuple[List[str], List[str], List[Dict[str, str]]]:
    """The office's own numbers and addresses first (the office page's, then the town's, then
    national numbers and general addresses), and another town's apart, as other offices. The
    office is the searched town, else the town of the office page's number. A jobs@ address
    never comes first."""
    code = _code_for_place(place) or next((c for c in map(_dialling_code, page_phones) if c), "")
    if not code:
        return phones, sorted(emails, key=_mailbox_rank), []
    main_phones, main_emails, others = [], [], []
    for p in phones:
        c = _dialling_code(p)
        if c and c != code and p not in page_phones:
            others.append({"town": _TOWN_OF_CODE[c].title(), "phone": p})
        else:
            main_phones.append(p)
    for e in emails:
        town = _town_in_email(e)
        if town and _UK_AREA_CODES[town] != code and e not in page_emails:
            others.append({"town": town.title(), "email": e})
        else:
            main_emails.append(e)
    main_phones.sort(key=lambda p: (p not in page_phones, _dialling_code(p) != code))
    main_emails.sort(key=lambda e: (e not in page_emails, not _town_in_email(e), _mailbox_rank(e)))
    return main_phones, main_emails, others


async def _page_contacts(url: str) -> Dict[str, Any]:
    """The phones, addresses and description on one page (the office page a company was found on)."""
    phones: set = set()
    emails: set = set()
    description = ""
    try:
        async with httpx.AsyncClient(headers=SEARCH_HEADERS, timeout=httpx.Timeout(10.0, connect=4.0), follow_redirects=True) as client:
            resp = await client.get(url)
            if resp.status_code == 200:
                _, _, description = await _ingest_html(resp.text, phones, emails, {})
    except Exception as e:
        logger.warning(f"Could not read page {url}: {e}")
    return {"phones": [p for p in phones if _is_real_phone(p)], "emails": [e for e in emails if _is_public_email(e)],
            "description": description}


async def enrich_prospect_intelligence(
    name: str,
    company: Optional[str] = None,
    domain: Optional[str] = None,
    existing_notes: Optional[str] = None,
    deep: bool = True,
    place: Optional[str] = None,
    person: Optional[str] = None,
    page_url: Optional[str] = None,
    db=None,
    scope: str = "leadgen",
    want_socials: bool = True,
    postcode: str = "",
    company_number: str = "",
) -> Dict[str, Any]:
    """page_url: the page the company was found on. When it is one office's page on the company's
    own site, that office's details come first and other offices' are kept apart.
    want_socials=False: no LinkedIn / social-page searches (only contacts were asked for, so none is paid for).
    A search result or website is used only when it is shown to be about this company (page_identity); the rest is dropped whole."""
    from app.services import contact_names
    from app.services import page_identity as PI
    from app.services.guardrail import company_number_in, registered_domain
    from app.services.search_recipe import area_of

    target_company = company or name
    snippets: List[Dict[str, str]] = []
    scraped_info: Dict[str, Any] = {}
    loc = " ".join([p for p in [place or "", person or ""] if p]).strip()

    host = ""
    if domain:
        host = _host_of(domain if domain.startswith("http") else "https://" + domain)
        if _is_junk_web_host(host):
            host = ""
        else:
            home = _usable_website(domain)
            if home:
                scraped_info = await crawl_homepage_contacts(home, db=db, scope=scope)
    office: Dict[str, Any] = {}
    if host and page_url and _host_of(page_url) == host and urllib.parse.urlparse(page_url).path.strip("/"):
        office = await _page_contacts(page_url)

    search_terms = []
    if host:
        search_terms.append(f"site:{host} contact email phone")
        if want_socials:
            search_terms.append(f"site:{host} linkedin")
    place_bit = (place or "").strip()
    person_bit = (person or "").strip()
    if target_company and not str(target_company).isdigit():
        q = f'"{target_company}"'
        if place_bit:
            q += f" {place_bit}"
        search_terms.append(q + " email OR contact OR phone")
        search_terms.append(f'"{target_company}" official website')
        # The register and the company's own site often spell the name differently ("Teddy Bears Pre-School", "Teddybears Pre-School"):
        # one search with no quotes, and one with the name run together, so an exact-phrase miss is not the end of the search.
        search_terms.append(f"{target_company} {place_bit}".strip())
        run_together = re.sub(r"[\s\-]+", "", str(target_company))
        if run_together.lower() != str(target_company).lower() and len(run_together) >= 6:
            search_terms.append(f"{run_together} {place_bit}".strip())
        if deep and want_socials:
            search_terms.append(f'"{target_company}" site:linkedin.com/company')
        if person_bit:
            search_terms.append(f'"{person_bit}" "{target_company}"')
            if want_socials:
                search_terms.append(f'"{person_bit}" "{target_company}" site:linkedin.com/in')
    elif person_bit:
        # Person-only rows (Contact Name, no company) — still try public web.
        search_terms.append(f'"{person_bit}" email OR phone OR contact {place_bit}'.strip())
        search_terms.append(f'"{person_bit}" website OR company {place_bit}'.strip())
        if want_socials:
            search_terms.append(f'"{person_bit}" site:linkedin.com/in')
    if existing_notes and not person_bit:
        search_terms.append(f"{existing_notes} {target_company} {'LinkedIn ' if want_socials else ''}email")

    # Dedupe queries while preserving order
    seen_q = set()
    uniq_terms = []
    for q in search_terms:
        key = q.strip().lower()
        if key and key not in seen_q:
            seen_q.add(key)
            uniq_terms.append(q.strip())

    if uniq_terms:
        _search_sem = asyncio.Semaphore(2)
        async def _run_search(query_str: str) -> List[Dict[str, str]]:
            async with _search_sem:
                return await search_open_web(query_str, max_results=4)

        search_results = await asyncio.gather(*[_run_search(q) for q in uniq_terms[:5]])
        for res in search_results:
            snippets.extend(res)

    area = area_of(place or "", postcode)

    def own_domain(url: str) -> bool:
        return bool(host) and registered_domain(url) == registered_domain(host)

    snippets = [s for s in snippets if own_domain(s.get("url") or "") or PI.is_about(str(target_company or ""), s, postcode=postcode, place=area)]

    # No website on file: the results that name the company lead to its own site, which is believed only when its pages prove it.
    # A directory page often states the site ("Website: acme.co.uk"); one that also shows the company's number vouches for it.
    proven_site = ""
    if not host:
        named: Dict[str, bool] = {}
        for s in snippets:
            text = f"{s.get('title') or ''} {s.get('snippet') or ''}"
            for site in PI.sites_named(text):
                named[site] = named.get(site, False) or company_number_in(company_number, text)
        homes = [_homepage_from_url(u) for u in (*named, *(s.get("url") or "" for s in snippets))]
        homes = list(dict.fromkeys(h for h in homes if h and not _is_directory_host(h)))
        homes.sort(key=lambda h: not PI.domain_fits(h, str(target_company or "")))
        for home in homes[:3]:
            got = await crawl_homepage_contacts(home, db=db, scope=scope)
            words = " ".join([got.get("title") or "", got.get("description") or "", *(p.get("text") or "" for p in got.get("pages") or [])])
            vouched = named.get(registered_domain(home), False)
            if PI.is_own_site(str(target_company or ""), home, words, postcode=postcode, place=area, number=company_number, vouched=vouched):
                scraped_info, proven_site = got, home
                break

    seen_on: Dict[str, List[str]] = {}  # phone digits or email -> the pages it was read on, so the person can check it

    def note_source(value: str, url: str) -> None:
        key = value.lower() if "@" in value else _normalized_phone_digits(value)
        if key and url and url not in seen_on.setdefault(key, []):
            seen_on[key].append(url)

    for found_at, page in ((page_url or "", office), (_usable_website(domain) if host else proven_site, scraped_info)):
        for value in [*(page.get("phones") or []), *(page.get("emails") or [])]:
            note_source(value, found_at)

    snippet_emails: List[str] = []
    snippet_phones: List[str] = []
    for s in snippets:
        blob = f"{s.get('title') or ''} {s.get('snippet') or ''} {s.get('url') or ''}"
        ems, phs = _harvest_contacts_from_text(blob)
        page_at = s.get("url") or ""
        ems = [e for e in ems if PI.usable_email(e, page_at, own=own_domain(page_at) or (bool(proven_site) and registered_domain(page_at) == registered_domain(proven_site)))]
        for value in [*ems, *phs]:
            note_source(value, page_at)
        for e in ems:
            if e not in snippet_emails:
                snippet_emails.append(e)
        for p in phs:
            if p not in snippet_phones:
                snippet_phones.append(p)

    socials = dict(scraped_info.get("socials") or {})
    reddit_mentions = []
    for s in snippets:
        url = s.get("url") or ""
        _remember_social(socials, url)
        title = s.get("title") or ""
        # Titles often embed LinkedIn company/person paths as plain text
        for m in SOCIAL_FIND_RE.finditer(f"{title} {s.get('snippet') or ''} {url}"):
            _remember_social(socials, m.group(0))
        if "reddit.com" in url.lower():
            reddit_mentions.append({"title": title, "url": url, "snippet": (s.get("snippet") or "")[:180]})

    discovered_phones: List[str] = []
    seen_phone_digits: Dict[str, int] = {}  # normalized digits -> index in discovered_phones
    for p in (office.get("phones") or []) + (scraped_info.get("phones") or []) + snippet_phones:
        if not _is_real_phone(p):
            continue
        key = _normalized_phone_digits(p)
        if not key:
            continue
        if key not in seen_phone_digits:
            seen_phone_digits[key] = len(discovered_phones)
            discovered_phones.append(p)
        elif p.strip().startswith("+") and not discovered_phones[seen_phone_digits[key]].strip().startswith("+"):
            # Same line found again in a fuller (international) format -- prefer that one.
            discovered_phones[seen_phone_digits[key]] = p
    host = ""
    if domain:
        host = _host_of(domain if domain.startswith("http") else "https://" + domain)
        if _is_junk_web_host(host):
            host = ""
    raw_emails = [e for e in (office.get("emails") or []) + (scraped_info.get("emails") or []) if _is_public_email(e) and PI.usable_email(e, own=True)]
    raw_emails = list(dict.fromkeys(raw_emails))
    for e in snippet_emails:
        if _is_public_email(e) and e not in raw_emails:
            raw_emails.append(e)
    discovered_emails = [
        e for e in raw_emails
        if _email_fits_context(e, person=person_bit or "", company=str(target_company or ""), site_host=host)
    ]
    # If nothing fits context, keep only non-free corporate emails (never random gmail)
    if not discovered_emails:
        discovered_emails = [e for e in raw_emails if e.split("@")[-1] not in _FREE_MAIL]
    if host:
        ranked = [e for e in discovered_emails if host.split(":")[0] in e] + [e for e in discovered_emails if host.split(":")[0] not in e]
        discovered_emails = ranked
    from app.services.company_contacts import is_uk_phone

    discovered_phones.sort(key=lambda p: 0 if is_uk_phone(p) else 1)  # a UK company's own number leads; a foreign one is only "also found"
    discovered_phones, discovered_emails, other_offices = _split_by_office(
        discovered_phones, discovered_emails, place_bit, office.get("phones") or [], office.get("emails") or [])
    company_pitch = scraped_info.get("description", "") or office.get("description", "")

    # Prefer a real company homepage — never LinkedIn/social/search as "domain"
    resolved_domain = ""
    if domain:
        resolved_domain = _usable_website(domain)
    resolved_domain = resolved_domain or proven_site

    clean_citations = []
    for s in snippets:
        u = _usable_website(s.get("url") or "") or _unwrap_result_url(s.get("url") or "")
        if u and not _is_junk_web_host(u) and u not in clean_citations:
            clean_citations.append(u)
        elif (s.get("url") or "") and "linkedin.com" in (s.get("url") or "").lower():
            li = _unwrap_result_url(s.get("url") or "")
            if li and li not in clean_citations:
                clean_citations.append(li)

    people = []
    for s in snippets:
        snippet_text = s.get("snippet", "")
        found_person = contact_names.named_with_role(snippet_text, _EXEC_TITLES, str(target_company or ""), _LABEL_WORDS | _ROLE_WORDS | _NON_NAME_WORDS)
        if found_person and looks_like_person_name(found_person[0]):
            people.append({
                "name": found_person[0],
                "roleHint": found_person[1],
                "snippet": snippet_text[:140],
                "source": s.get("url"),
            })
            if len(people) >= 3:
                break

    hook = ""
    if company_pitch:
        hook = f"I noticed {target_company}'s focus on {company_pitch[:80]}... Calling to see if automating inbound scheduling would accelerate your current pipeline."
    elif snippets:
        hook = f"Reaching out to {target_company} regarding operational workflow automation. Wanted to discuss a 15-minute exchange on scaling voice response times."
    else:
        hook = f"Hi, reaching out to {target_company} directly regarding voice AI scheduling workflows."

    primary_email = _pick_best_email(
        discovered_emails,
        person=person_bit or "",
        company=str(target_company or ""),
        site_host=_host_of(resolved_domain) or host,
    )

    confidence = 85 if (discovered_phones or discovered_emails) else 70 if socials else 60 if snippets else 35

    # Split emails into named people (ellis.blackham@...) vs the company's general/role inboxes
    # (info@, sales@...) so the dossier can label who's who instead of one unattributed list.
    email_contacts = [{"email": e, "name": name_from_email(e)} for e in discovered_emails]

    summary_result = {
        "company": target_company,
        "domain": resolved_domain or "",
        "phones": discovered_phones,
        "foundOn": {v: seen_on[k][:3] for v in [*discovered_phones, *discovered_emails]
                    if (k := v.lower() if "@" in v else _normalized_phone_digits(v)) in seen_on},
        "primaryPhone": discovered_phones[0] if discovered_phones else "",
        "emails": discovered_emails,
        "emailContacts": email_contacts,
        "primaryEmail": primary_email,
        "otherOffices": other_offices,
        "overview": company_pitch or next((s["snippet"] for s in snippets if place_bit and place_bit.lower() in (s.get("snippet") or "").lower()),
                                          snippets[0]["snippet"] if snippets else "No detailed summary found."),
        "openingHook": hook,
        "keyPeople": people[:3],
        "team": scraped_info.get("team") or [],
        "siteSignals": _site_signals(scraped_info.get("pages")),
        "socials": socials,
        "redditMentions": reddit_mentions[:3],
        "confidenceScore": confidence,
        "citations": clean_citations[:8],
    }

    if deep:
        try:
            await log_process_event(
                subsystem="crawler_rag",
                process_name="prospect_web_enrichment",
                message=f"Enriched dossier for '{target_company}': Found {len(discovered_phones)} phones, {len(discovered_emails)} emails, confidence={confidence}%.",
                level="SUCCESS" if confidence > 50 else "INFO",
                details={"company": target_company, "confidence": confidence},
            )
        except Exception:
            pass

    return summary_result

# Business directories and data brokers: a result there is about a company (or a list of them)
# but the address is not that company's own website.
_DIRECTORY_HOSTS = (
    "contactout.com", "bizseek.", "yell.com", "yelp.", "cylex", "thomsonlocal.", "freeindex.", "192.com",
    "scoot.co.uk", "hotfrog.", "bark.com", "checkatrade.", "trustpilot.", "tripadvisor.", "endole.",
    "companycheck.", "opencorporates.", "company-information.service.gov.uk", "dnb.com", "zoominfo.",
    "rocketreach.", "apollo.io", "crunchbase.", "glassdoor.", "indeed.", "healthgps.", "nearbydentist.",
    "nhs.uk", "whatclinic.", "doctify.", "iwantgreatcare.", "firmania.", "brownbook.", "misterwhat.",
    "yably.", "cybo.", "find-open.", "infobel.", "kompass.", "europages.", "manta.com", "bbb.org",
    "yellowpages.", "lusha.", "signalhire.", "datanyze.", "craft.co", "companieslist.", "cbinsights.",
    "prospeo.", "leadiq.", "seamless.ai", "kaspr.", "hunter.io", "snov.io", "adapt.io", "uplead.", "getprospect.",
    "trustatrader.", "mybuilder.", "ratedpeople.", "rightio.", "hamuch.", "watersafe.", "myjobquote.", "which.co.uk",
    "houzz.", "threebestrated.", "expertise.com", "cpadirectory.", "vouchedfor.", "accountantsup.", "unbiased.co.uk", "icaew.",
    "globaldatabase.", "ukcompanydata.", "companieslist.", "rightmove.", "zoopla.", "onthemarket.", "primelocation.",
    "zonebourse.", "marketscreener.", "northdata.", "creditsafe.", "duedil.", "kompany.", "bizdb.", "ukcompanycheck.", "companiesintheuk.",
    "companyhouse.", "opengovuk.", "vatsense.", "checkcompany.", "wikidata.", "mapquest.", "foursquare.", "bing.com/maps",
    "tavily.com", "zavia.ai", "preqin.com",
)

# Page names that are not a company's name ("Contact Us | Meliora Dental").
_GENERIC_PAGE_TITLES = {
    "contact us", "contact", "home", "home page", "homepage", "about us", "about", "welcome", "our team", "team",
    "book online", "book an appointment", "services", "our services", "find us", "location", "locations", "index",
    "companies house", "gov.uk",
}
# What directories and brokers add after a company's name.
_NAME_NOISE = re.compile(r"\s*(overview,? address (&|and) contact|email format.*|company profile.*|"
                         r"contact (details|information|info|number).*|reviews?( and ratings)?|official (site|website))$", re.I)


def _site_name(url: str) -> str:
    """The name part of a website's address: "bishopfleming" for www.bishopfleming.co.uk/contact."""
    labels = _host_of(url).split(".")
    while labels and (len(labels[-1]) <= 2 or labels[-1] in ("com", "org", "net", "gov", "edu", "nhs", "ltd", "plc", "info", "biz")):
        labels.pop()
    return labels[-1] if labels else ""


def _only_searched_words(text: str, query: str) -> bool:
    """"Birmingham" or "Accountants" when that is what was searched: the search, not a name."""
    keys = set(_search_keys(query))
    words = [w[:5] for w in re.findall(r"[^\W_]+", text.lower()) if len(w) >= 3 and w not in _GENERIC_SEARCH_WORDS]
    return bool(keys) and bool(words) and all(w in keys for w in words)


def _squash(text: str, amp: str = "") -> str:
    """Letters and digits only: "Smith & Co" -> "smithco" (or "smithandco" with amp="and")."""
    return re.sub(r"[^a-z0-9]", "", (text or "").lower().replace("&", amp))


def _has_site_name(text: str, site: str) -> bool:
    return site in _squash(text) or site in _squash(text, "and")


def _words_spelling(text: str, squashed: str) -> str:
    """The words in text that spell a website's name ("Leeds Dental Clinic" for "leedsdentalclinic")."""
    words = re.findall(r"[^\s|,;:()]+", text or "")
    for amp in ("", "and"):
        for i in range(len(words)):
            spelt = ""
            for j in range(i, min(i + 6, len(words))):
                spelt += _squash(words[j], amp)
                if spelt == squashed:
                    return " ".join(words[i:j + 1]).strip(" .-")
                if not squashed.startswith(spelt):
                    break
    return ""


def _company_name_from_title(title: str, url: str, query: str = "", snippet: str = "") -> str:
    """The company's name from a search result ("Accountants in Birmingham - Menzies LLP" ->
    "Menzies LLP"). On a company's own site: the title part with the site's name in it, else the
    words in the title or snippet that spell the site's name, else the site's name; "" when the
    page lists businesses instead. On a directory: the first title part that is not a page name,
    the search itself, or the directory's add-on."""
    parts = [_NAME_NOISE.sub("", re.sub(r"^welcome to\s+", "", p.strip(), flags=re.I)).strip(" ,.-")
             for p in re.split(r"\s+[-|:—–]\s+|:\s+", title or "")]
    listing = any(_is_listing_title(p, query) for p in parts)
    names = [p for p in parts if len(p) >= 2 and p.lower() not in _GENERIC_PAGE_TITLES
             and not _is_listing_title(p, query) and not _only_searched_words(p, query)]
    site = _squash(_site_name(url))
    if _is_directory_host(url) or len(site) < 3:
        # On a directory, neither its own name ("HaMuch.com") nor a part with every searched word
        # in it ("Affordable Manchester Plumbers") is a business.
        keys = _search_keys(query)
        names = [n for n in names if not (len(site) >= 3 and _has_site_name(n, site))
                 and (len(keys) < 2 or not all(k in n.lower() for k in keys))]
        return names[0] if names and not listing else ""
    for name in names:
        if _has_site_name(name, site):
            # "Watkins Solicitors in Bristol, Bath and Somerset" -> "Watkins Solicitors"
            return (len(name.split()) > 5 and _words_spelling(name, site)) or name
    spelt = _words_spelling(f"{title} {snippet}", site)
    if spelt and not _only_searched_words(spelt, query):
        return spelt
    return "" if listing else _site_name(url).replace("-", " ").title()


def _is_directory_host(url: str) -> bool:
    host = _host_of(url)
    return bool(host) and host_listed(host, _DIRECTORY_HOSTS)


# Anywhere in a title, these mean a page about many businesses (or a data broker's page about
# one person: "Jane Smith Email & Phone Number").
_LISTS_MANY = re.compile(
    r"\b(email|phone)( address)? (&|and) (phone|email)( number| address)?\b"
    r"|\bnear (me|you)\b|\bin your area\b|^(the )?(best|top)\b|\btop \d+\b|\b\d+\s+(best|top)\b|^search results\b|^find\b|\b\d{2,}\+\s"
    r"|\b\d{2,}\+?\s+(\w+\s+)?(practices|companies|businesses|firms|clinics|results|listings|agencies|shops|providers)\b")


def _is_listing_title(name: str, query: str) -> bool:
    """A results page that lists many businesses ("Dentists in Leeds", "Top 10 accountants",
    "153 practices near you") rather than one business."""
    low, q = name.lower().strip(), (query or "").lower().strip()
    if q and low == q:
        return True
    if _LISTS_MANY.search(low):
        return True
    keys = _search_keys(q)
    if any(m.group(1)[:5] in keys for m in re.finditer(r"\b\d{2,}\+?\s+(?:\w+\s+)?(\w+s)\b", low)):
        return True  # "121 Solicitors serving Bristol"
    # "<plural trade> in <place>" where the trade or the place is what was searched, e.g.
    # "Dentists in Leeds" for "dental practices in Leeds". (A business really called "Smiles in
    # Leeds" would be dropped too; such names are rare next to directory pages.)
    m = re.match(r"^([a-z&' -]{3,40}?s) (in|near|around) ([a-z][a-z' -]+)$", low)
    words = set(q.split())
    return bool(m and (any(w in words for w in m.group(1).split() if len(w) > 3)
                       or any(w in words for w in m.group(3).split() if len(w) > 2)))


# Encyclopedias and dictionaries: about a place or a word, never one business.
_REFERENCE_PAGE = re.compile(r"wiki(pedia|media|data|tionary|wand)|britannica|\bdictionary\b", re.I)

# Trade bodies and membership pages: about an industry, not one company to sell to.
_TRADE_BODY = re.compile(
    r"\b(association|federation|institute of|chamber of commerce|trade (body|association)|membership|"
    r"professional (body|standards)|society of|council|directory|guild|ombudsman|regulator)\b", re.I)


MAX_DISCOVER = 50  # the most companies one web search will return

# Pages that talk about companies but are not one: social networks, video and news sites, forums.
_NOT_A_COMPANY_SITE = (
    "facebook.", "linkedin.", "twitter.", "x.com", "instagram.", "youtube.", "tiktok.", "pinterest.", "reddit.", "quora.", "medium.com",
    "bbc.co.uk", "bbc.com", "theguardian.", "telegraph.co.uk", "thetimes.", "independent.co.uk", "dailymail.", "mirror.co.uk", "forbes.",
    "bloomberg.", "reuters.", "ft.com", "cnbc.", "businessinsider.", "yahoo.", "msn.com", "gov.uk", "wordpress.com", "blogspot.",
)

# Household names and the largest firms. A person who asks for "20 accountants in RG2" wants the local practices, so these are left out
# unless they ask for big companies too. A short, plain list: the register's size band is the real test where a company is in it.
_BIG_COMPANIES = {
    "amazon", "google", "microsoft", "apple", "meta", "tesco", "sainsburys", "asda", "morrisons", "aldi", "lidl", "waitrose", "boots", "argos",
    "barclays", "hsbc", "lloydsbank", "natwest", "santander", "halifax", "nationwide", "aviva", "legalandgeneral", "prudential",
    "deloitte", "pwc", "kpmg", "ey", "bdo", "grantthornton", "mazars", "rsm", "bakertilly", "pkf", "crowe", "moorestephens", "accenture",
    "capita", "serco", "bt", "vodafone", "sky", "virginmedia", "o2", "ee", "three", "britishgas", "edfenergy", "octopus", "shell", "bp",
    "mcdonalds", "starbucks", "costa", "greggs", "nandos", "subway", "kfc", "burgerking", "dominos", "pizzahut", "wetherspoon", "marksandspencer",
    "johnlewis", "currys", "dunelm", "ikea", "bandq", "screwfix", "toolstation", "halfords", "specsavers", "vision-express", "visionexpress",
    "dhl", "ups", "fedex", "royalmail", "dpd", "evri", "nhs", "ibm", "oracle", "sap", "salesforce", "adobe", "linkedin", "uber", "airbnb",
}


def _on_site_list(url: str, entries) -> bool:
    """The address is on one of these sites: "facebook." is any facebook domain, "x.com" is x.com itself and its subdomains, never wix.com."""
    host = _host_of(url)
    if not host:
        return False
    labels = host.split(".")
    for d in entries:
        if d.endswith("."):
            if d[:-1] in labels:
                return True
        elif host == d or host.endswith("." + d):
            return True
    return False


def is_big_company(name: str, url: str = "") -> bool:
    """A household name or one of the very large firms (see _BIG_COMPANIES): its own site, or its name."""
    return _squash(_site_name(url)) in _BIG_COMPANIES or _squash(name) in _BIG_COMPANIES


def _wider_queries(query: str) -> List[str]:
    """Other wording for the same search, tried when the first answers with too few: the person's words, never a different trade."""
    q = (query or "").strip()
    return [f"{q} ltd", f"{q} limited company contact", f"{q} local firm website"]


def _is_noise_result(name: str, title: str, url: str, snippet: str) -> bool:
    """Results that are not one company: encyclopedias, trade-body pages, and a "name" that was
    only guessed from the web address (like "Craneww") with nothing in the page text backing it."""
    if _REFERENCE_PAGE.search(f"{title} {url}") or _TRADE_BODY.search(f"{name} {title}"):
        return True
    if _on_site_list(url, _NOT_A_COMPANY_SITE):
        return True
    site = _squash(_site_name(url))
    if len(site) >= 3 and _squash(name) == site and not _has_site_name(f"{title} {snippet}", site):
        return True
    return False


async def discover_new_target_accounts(
    query_or_domain: str,
    target_role: Optional[str] = None,
    db: Optional[Any] = None,
    count: Optional[int] = None,
    include_big: bool = False,
) -> List[Dict[str, Any]]:
    """Companies from the open web for a search. `count` is how many the person asked for: it is returned at most that many and, when
    the first search is short, a few more searches with other wording are tried. Never padded: fewer is fine, and the caller says so.
    Without `count` it is the short preview it always was (one search, up to 8). Big household-name companies are left out unless
    `include_big`."""
    want = min(max(int(count), 1), MAX_DISCOVER) if count else 0
    cap = want or 8
    # The searcher's own words (and a role only if they gave one): padding them with words
    # like "contact phone email CEO" pulled in data-broker pages and left engines with nothing.
    search_query = f"{query_or_domain} {target_role}".strip() if target_role else query_or_domain

    discovered_accounts: List[Dict[str, Any]] = []
    seen = set()

    # Anyone's earlier search for this same thing may already be in our shared store -- free,
    # no API call, and marked "tier": "stored" so the caller never charges a credit for it.
    if db is not None:
        try:
            from app.services import business_records

            keywords = [w for w in re.split(r"\s+", query_or_domain.strip()) if len(w) > 2]
            for row in await business_records.search(db, keywords=keywords, limit=cap):
                site = _usable_website(row.website or row.domain or "")
                key = site or row.name.lower()
                if key in seen or not (row.phone or site):
                    continue
                seen.add(key)
                discovered_accounts.append({
                    "id": f"stored_{row.id}", "name": row.name, "sector": row.industry or "",
                    "region": row.region or "", "phone": row.phone or "", "site": site,
                    "contactPerson": "", "snippet": row.description or "", "openingHook": "",
                    "fit": 90, "sourceUrl": "", "tier": "stored",
                })
        except Exception as err:
            logger.debug(f"[discover] shared-store check skipped: {err}")

    # Web results only. Registry companies come from the filter search (business_records.search_filtered),
    # never mixed into this list, so a row's origin is always clear.
    queries = [search_query] + (_wider_queries(search_query) if want else [])
    results: List[Dict[str, Any]] = []
    for qn, q in enumerate(queries):
        if qn and len(discovered_accounts) >= cap:
            break
        got = await search_open_web(q, max_results=min(max(cap * 2, 8), 20) if want else 8)
        results = [r for r in got if r.get("url") not in {x.get("url") for x in results}] if qn else got
        await _take_web_results(results, qn, query_or_domain, discovered_accounts, seen, db, include_big, cap)
    return discovered_accounts[:cap]


async def _take_web_results(results, round_no, query_or_domain, discovered_accounts, seen, db, include_big, cap):
    for idx, item in enumerate(results, start=round_no * 100):
        if len(discovered_accounts) >= cap:
            return
        title = item.get("title", "")
        snippet = item.get("snippet", "")
        url = item.get("url", "")
        
        comp_name = _company_name_from_title(title, url, query_or_domain, snippet)
        if not comp_name or len(comp_name) < 2 or "duckduckgo" in comp_name.lower():
            continue  # no name, or a page listing businesses: not offered (and not charged)
        if _LISTS_MANY.search(title.lower()):
            continue
        if _is_noise_result(comp_name, title, url, snippet):
            continue
        if not include_big and is_big_company(comp_name, url):
            continue

        phone_match = re.search(r'(?:\+?\d{1,3}[-.\s]?)?\(?\d{2,4}\)?[-.\s]?\d{3,4}[-.\s]?\d{3,4}', snippet)
        phone_candidate = phone_match.group(0).strip() if (phone_match and _is_real_phone(phone_match.group(0))) else ""
        phone = await _telnyx_confirmed_phone(phone_candidate) if phone_candidate else ""

        usable_site = "" if _is_directory_host(url) else _usable_website(url)
        if (usable_site or comp_name.lower()) in seen:
            continue
        seen.add(usable_site or comp_name.lower())

        # Realistic fit score based on authentic verified data availability
        fit_score = 40
        if usable_site:
            fit_score += 30
        if phone:
            fit_score += 20
        if len(snippet) > 80:
            fit_score += 10

        discovered_accounts.append({
            "id": f"disc_{idx}_{idx}",
            "name": comp_name,
            # A web result does not say a company's sector or region: left empty, not guessed.
            "sector": "",
            "region": "",
            "phone": phone,
            "site": usable_site,
            "contactPerson": "",  # Empty until verified contact is found
            "snippet": snippet,
            "openingHook": "",
            "fit": min(fit_score, 100),
            "sourceUrl": url,
            "tier": "web",
        })
        if db is not None and (usable_site or phone):
            # Save it for next time -- the next person (this org or another) who searches for
            # something similar gets this one free, straight from our own store.
            try:
                from app.services import business_records

                await business_records.upsert(
                    db, source_id=f"web_search:{usable_site or url}"[:120], source_type="llm_fallback",
                    confidence_tier="llm_fallback",
                    data={"name": comp_name, "website": usable_site, "phone": phone, "description": snippet},
                )
            except Exception as err:
                logger.debug(f"[discover] couldn't save {comp_name} for next time: {err}")


def _row_missing_fields(row: Dict[str, Any]) -> List[str]:
    missing = []
    phone = str(row.get("phone") or "").strip()
    email = str(row.get("email") or "").strip()
    contact = str(row.get("contact") or row.get("contactPerson") or "").strip()
    company = str(row.get("name") or row.get("company") or "").strip()
    website = str(row.get("source") or row.get("site") or row.get("website") or row.get("domain") or "").strip()
    linkedin = str(row.get("linkedin") or "").strip()
    if website and _is_junk_web_host(website):
        website = ""
    if email and not _email_fits_context(
        email,
        person=contact,
        company=company,
        site_host=_host_of(website),
    ):
        # Treat random free-mail / junk emails as still missing so we can replace
        if email.split("@")[-1].lower() in _FREE_MAIL:
            email = ""
    if not phone or not _is_real_phone(phone):
        missing.append("phone")
    if not email:
        missing.append("email")
    if not contact:
        missing.append("person")
    if not company:
        missing.append("company")
    if not website:
        missing.append("website")
    if not linkedin:
        missing.append("linkedin")
    return missing


async def fill_contact_gaps(
    rows: List[Dict[str, Any]],
    max_rows: int = 50,
) -> List[Dict[str, Any]]:
    """
    Enrich incomplete contact rows from public web pages and search.
    Never invents placeholder phones. Does not log into Gmail or LinkedIn.
    """
    targets = []
    for row in rows:
        contact = str(row.get("contact") or "").strip()
        name = str(row.get("company") or row.get("name") or contact).strip()
        if name.isdigit():
            name = str(row.get("company") or contact).strip()
        if not name or name.isdigit():
            continue
        missing = _row_missing_fields(row)
        if not missing:
            continue
        targets.append((row, name, missing))

    sem = asyncio.Semaphore(4)

    async def enrich_one(row, name, missing):
        domain = str(row.get("source") or row.get("site") or row.get("domain") or row.get("website") or "").strip()
        if domain and (" " in domain or domain.lower() == "public web search") and not domain.startswith("http"):
            domain = ""
        if domain and _is_junk_web_host(domain):
            domain = ""
        person = str(row.get("contact") or row.get("contactPerson") or "").strip()
        company_field = str(row.get("company") or row.get("name") or "").strip()
        phone = str(row.get("phone") or "").strip()
        town = " ".join(str(x).strip() for x in [row.get("town"), row.get("postcode")] if x).strip()
        query_company = company_field
        query_name = query_company or person or name
        try:
            async with sem:
                data = await asyncio.wait_for(
                    enrich_prospect_intelligence(
                        name=query_name,
                        company=query_company,
                        domain=domain or None,
                        existing_notes=(f"{person} {phone} {row.get('sector') or ''}").strip() or None,
                        deep=True,
                        place=town or None,
                        person=person or None,
                    ),
                    timeout=35,
                )
        except Exception as err:
            logger.warning(f"Gap fill failed for '{name}': {err}")
            return {
                "rowId": row.get("id"),
                "company": name,
                "status": "unenrichable",
                "gaps": missing,
                "note": f"Lookup failed for {name}.",
            }

        try:
            phone = (data.get("primaryPhone") or "").strip()
            if not _is_real_phone(phone):
                phone = ""
            site_host = _host_of(str(data.get("domain") or domain or ""))
            email = _pick_best_email(
                [data.get("primaryEmail") or ""] + list(data.get("emails") or []),
                person=person,
                company=query_company or name,
                site_host=site_host,
            )
            people = data.get("keyPeople") or []
            found_person = ""
            for candidate in people:
                cand_name = str(candidate.get("name") or "").strip()
                # Never fall back to roleHint (CEO, Founder, …) as the contact.
                if _is_person_name(cand_name):
                    found_person = cand_name
                    break
            # Keep file Contact Name when present
            person_out = person if _is_person_name(person) else found_person
            if not phone:
                for candidate in data.get("phones") or []:
                    if _is_real_phone(str(candidate)):
                        phone = str(candidate).strip()
                        break

            socials = data.get("socials") or {}
            reddit = data.get("redditMentions") or []
            linkedin = socials.get("linkedin") or ""
            if "/company/" in linkedin:
                slug = linkedin.split("/company/")[-1].split("/")[0].split("?")[0]
                if slug:
                    linkedin = f"https://www.linkedin.com/company/{slug}"
            elif "/in/" in linkedin:
                slug = linkedin.split("/in/")[-1].split("/")[0].split("?")[0]
                if slug:
                    linkedin = f"https://www.linkedin.com/in/{slug}"
            website = _usable_website(str(data.get("domain") or ""))
            if not website:
                website = _usable_website(domain)
            if not website:
                for url in (data.get("citations") or []):
                    website = _usable_website(str(url or ""))
                    if website:
                        break
            # Prefer company LinkedIn over person profile when we have a company name
            if linkedin and "/in/" in linkedin and query_company:
                for url in (data.get("citations") or []):
                    low = str(url or "").lower()
                    if "linkedin.com/company/" in low:
                        linkedin = url if str(url).startswith("http") else f"https://{url}"
                        break
            found_company = str(data.get("company") or "").strip()
            if found_company and _is_person_name(found_company):
                found_company = ""
            # Infer company label from website host when file had only a person name
            if not found_company and website:
                host_guess = _host_of(website).split(".")[0]
                if host_guess and len(host_guess) > 2 and host_guess.lower() not in ("www", "mail", "app"):
                    found_company = host_guess.replace("-", " ").title()
            safe_source = website or linkedin or ""
            proposal = {
                "rowId": row.get("id"),
                "company": found_company or name,
                "status": "proposed",
                "gaps": missing,
                "confidence": data.get("confidenceScore") or 0,
                "source": safe_source,
                "website": website,
                "openingHook": data.get("openingHook") or "",
                "overview": data.get("overview") or "",
                "linkedin": linkedin,
                "twitter": socials.get("twitter") or "",
                "facebook": socials.get("facebook") or "",
                "instagram": socials.get("instagram") or "",
                "youtube": socials.get("youtube") or "",
                "reddit": (reddit[0].get("url") if reddit else "") or socials.get("reddit") or "",
                "socials": socials,
            }
            found = []
            if "phone" in missing and phone:
                proposal["phone"] = phone
                found.append("phone")
            if "email" in missing and email:
                proposal["email"] = email
                found.append("email")
            if "person" in missing and person_out:
                proposal["contact"] = person_out
                found.append("person")
            if "company" in missing and found_company:
                proposal["company"] = found_company
                found.append("company")
            if "website" in missing and website:
                found.append("website")
            if "linkedin" in missing and linkedin:
                found.append("linkedin")
            if socials:
                found.append("socials")

            if found:
                proposal["gapsFilled"] = found
                return proposal
            return {
                "rowId": row.get("id"),
                "company": name,
                "status": "unenrichable",
                "gaps": missing,
                "note": f"No public phone/email/person/socials found for {name}.",
                "confidence": data.get("confidenceScore") or 0,
                "source": safe_source,
            }
        except Exception as err:
            logger.warning(f"Gap fill parse failed for '{name}': {err}")
            return {
                "rowId": row.get("id"),
                "company": name,
                "status": "unenrichable",
                "gaps": missing,
                "note": f"Lookup failed for {name}.",
            }

    tasks = [enrich_one(row, name, missing) for row, name, missing in targets[:max_rows]]
    raw = await asyncio.gather(*tasks, return_exceptions=True) if tasks else []
    fills = []
    for item, target in zip(raw, targets[:max_rows]):
        row, name, missing = target
        if isinstance(item, Exception):
            fills.append({
                "rowId": row.get("id"),
                "company": name,
                "status": "unenrichable",
                "gaps": missing,
                "note": f"Lookup failed for {name}.",
            })
        else:
            fills.append(item)
    return fills
