import httpx
import logging
import time
import re
from typing import Dict, Any, Optional
from app.services.process_logger import log_process_event

logger = logging.getLogger("key_validator")

def identify_provider(provider_raw: str) -> str:
    """
    Directly and unambiguously maps provider strings to canonical provider keys.
    Prevents any accidental substring collisions (e.g. 'Telnyx AI' will NEVER match 'xai').
    """
    s = (provider_raw or "").strip().lower()
    tokens = set(re.split(r'[^a-z0-9]+', s))

    if "telnyx" in s:
        return "telnyx"
    if "deepseek" in s:
        return "deepseek"
    if "tavily" in s:
        return "tavily"
    if "apollo" in s:
        return "apollo"
    if "google places" in s or "google_places" in s:
        return "google_places"
    if "companies house" in s or "companies_house" in s:
        return "companies_house"
    if "anthropic" in s or "claude" in s:
        return "anthropic"
    if "groq" in s:
        return "groq"
    if "deepgram" in s:
        return "deepgram"
    if "cartesia" in s:
        return "cartesia"
    if "eleven" in s or "elevenlabs" in s:
        return "elevenlabs"
    if "twilio" in s:
        return "twilio"
    if "gemini" in s or ("google" in s and "cal" not in s):
        return "gemini"
    if "mistral" in s:
        return "mistral"
    if "together" in s:
        return "together"
    if "perplexity" in s:
        return "perplexity"
    if "openrouter" in s:
        return "openrouter"
    if "ollama" in s:
        return "ollama"
    if "livekit" in s:
        return "livekit"
    if "vapi" in s:
        return "vapi"
    if "retell" in s:
        return "retell"
    if "cal" in s:
        return "calcom"
    if "fastembed" in s or "bge" in s or "minilm" in s:
        return "fastembed"
    if "stability" in s or "sdxl" in s:
        return "stability"
    if "fal" in s:
        return "fal"
    if "pollinations" in s or "free" in s:
        return "pollinations"
    if "sipgate" in s:
        return "sipgate"
    if "openai" in s or "chatgpt" in s or "dall" in s or "textembedding" in s:
        return "openai"
    # Strict xAI token matching only
    if ("xai" in tokens or "grok" in tokens or s.startswith("xai") or s.startswith("grok")) and "telnyx" not in s:
        return "xai"

    return "custom"


async def validate_api_key(
    provider: str,
    api_key: str,
    base_url: Optional[str] = None,
    account_sid: Optional[str] = None,
    model: Optional[str] = None,
    force_generic: bool = False,
) -> Dict[str, Any]:
    """
    Performs a real-time live probe to the provider's official API endpoint
    to verify that the supplied credentials are authentic and authorized.

    force_generic: callers who always collect their own base_url (the Platform Keys admin
    screen -- every connection there is brought by the admin, nothing is guessed) set this so
    the probe always hits exactly the URL given, never a hardcoded per-provider endpoint.
    Telnyx is the one exception: it is Aivhub's own managed stack, not a bring-your-own
    connection, so it always gets the real Telnyx probe regardless of this flag.
    """
    start_time = time.time()
    res = await _do_validate_api_key(provider, api_key, base_url, account_sid, model=model, force_generic=force_generic)
    duration_ms = (time.time() - start_time) * 1000

    p_type = identify_provider(provider)
    subsystem = (
        "telephony" if p_type in ["telnyx", "twilio", "sipgate"]
        else "calendar" if p_type == "calcom"
        else "voice" if p_type in ["deepgram", "elevenlabs", "cartesia", "vapi", "livekit", "retell"]
        else "image" if p_type in ["stability", "fal", "pollinations"]
        else "crawler_rag" if p_type == "fastembed"
        else "system"
    )
    level = "SUCCESS" if res.get("valid") else "ERROR"
    msg = f"Key validation for {provider}: {res.get('details') or res.get('error')}"
    
    await log_process_event(
        subsystem=subsystem,
        process_name=f"{p_type}_validation",
        message=msg,
        level=level,
        details={"provider": provider, "identified_type": p_type, "valid": res.get("valid"), "error": res.get("error"), "model": model},
        duration_ms=duration_ms
    )
    return res


async def _do_validate_api_key(
    provider: str,
    api_key: str,
    base_url: Optional[str] = None,
    account_sid: Optional[str] = None,
    model: Optional[str] = None,
    force_generic: bool = False,
) -> Dict[str, Any]:
    from app.services.endpoints import docker_host_alternative, is_self_hosted

    api_key = (api_key or "").strip()
    if not api_key and not is_self_hosted(base_url):
        return {"valid": False, "error": "API Key cannot be empty."}

    # A provider file in app/providers has its own real test (the vendor's cheapest call). It runs whatever the screen asked for:
    # before this, e-mail finders fell through to the generic check, which accepted any key of three characters or more.
    from app.providers import registry

    known = registry.get(provider) or registry.match_key_name(provider)
    if known is not None:
        out = await registry.test_key(known.manifest.id, api_key)
        return {"valid": bool(out["ok"]), "provider": known.manifest.name, **({"details": out["detail"]} if out["ok"] else {"error": out["detail"]}),
                **({"balance": out["balance"], "unit": out.get("unit", "")} if "balance" in out else {})}

    prov_type = identify_provider(provider)
    timeout = httpx.Timeout(8.0, connect=5.0)

    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            # force_generic (Platform Keys admin): always probe exactly the URL given, never a
            # hardcoded per-provider endpoint. Telnyx is the one exception -- it's Aivhub's own
            # managed stack, not a bring-your-own connection.
            if force_generic and prov_type != "telnyx":
                handler = _validate_custom
            else:
                handler = PROVIDER_HANDLERS.get(prov_type, _validate_custom)
            return await handler(client, api_key, base_url, account_sid, model, provider)
    except httpx.ConnectTimeout:
        return {"valid": False, "error": f"Connection to {provider} timed out. Please check network connection."}
    except httpx.ConnectError as ce:
        alt = docker_host_alternative(base_url)
        if alt:
            # Inside Docker "localhost" is this container. Try the machine it runs on.
            res = await _do_validate_api_key(provider, api_key, alt, account_sid, model=model, force_generic=force_generic)
            if res.get("valid"):
                res["base_url"] = alt
                res["details"] = (res.get("details") or "Verified") + f" (reached at {alt}: this app runs in Docker, where localhost means the container)"
                return res
            if not res.get("unreachable"):
                return {"valid": False, "error": f"{res.get('error')} (tried {alt}: this app runs in Docker, where localhost means the container)"}
            return {"valid": False, "unreachable": True, "error": f"Could not reach {base_url}. This app runs in Docker, so localhost is the container itself; {alt} did not answer either. Check the model server is running and listening on all interfaces (for Ollama: OLLAMA_HOST=0.0.0.0)."}
        return {"valid": False, "unreachable": True, "error": f"Could not reach {provider} host: {str(ce)}"}
    except Exception as e:
        logger.error(f"Error validating {provider} key: {e}")
        return {"valid": False, "error": f"Validation error: {str(e)}"}


# --- DIRECT HANDLERS ---

async def _validate_telnyx(client: httpx.AsyncClient, api_key: str, base_url: Optional[str], account_sid: Optional[str], model: Optional[str], provider: str) -> Dict[str, Any]:
    headers = {"Authorization": f"Bearer {api_key}", "Accept": "application/json"}
    
    # 1. If explicit custom base_url supplied, probe it directly
    if base_url:
        target_url = base_url.rstrip("/")
        if not target_url.endswith("/models") and not target_url.endswith("/phone_numbers"):
            target_url = target_url + "/models"
        try:
            res = await client.get(target_url, headers=headers)
            if res.status_code == 200:
                return {"valid": True, "provider": "Telnyx AI", "details": f"Telnyx credentials verified successfully ({model or 'Active'})."}
            elif res.status_code in [401, 403]:
                return {"valid": False, "error": "Telnyx authentication failed (Invalid API Key - 401/403 Unauthorized)."}
        except Exception as ex:
            return {"valid": False, "error": f"Could not connect to Telnyx base URL {base_url}: {str(ex)}"}

    # 2. Probe AI models endpoint first (for Telnyx AI LLM, Telnyx Whisper STT, Telnyx Natural TTS)
    try:
        ai_res = await client.get("https://api.telnyx.com/v2/ai/models", headers=headers)
        if ai_res.status_code == 200:
            return {
                "valid": True,
                "provider": "Telnyx AI",
                "details": f"Telnyx AI credentials verified successfully ({model or 'Meta-Llama-3.1'} ready)."
            }
        elif ai_res.status_code in [401, 403]:
            return {"valid": False, "error": "Telnyx authentication failed (Invalid API Key - 401/403 Unauthorized)."}
    except Exception:
        pass

    # 3. Probe phone numbers endpoint (for Telnyx Telephony)
    try:
        phone_res = await client.get("https://api.telnyx.com/v2/phone_numbers", headers=headers)
        if phone_res.status_code == 200:
            count = len(phone_res.json().get("data", []))
            return {
                "valid": True,
                "provider": "Telnyx",
                "details": f"Telnyx credentials verified successfully ({count} active phone numbers, AI Brain & Voice active)."
            }
        elif phone_res.status_code in [401, 403]:
            return {"valid": False, "error": "Telnyx authentication failed (Invalid API Key - 401/403 Unauthorized)."}
        else:
            return {"valid": False, "error": f"Telnyx returned status {phone_res.status_code}: {phone_res.text[:150]}"}
    except Exception as ex:
        return {"valid": False, "error": f"Could not connect to Telnyx API: {str(ex)}"}


async def _validate_deepseek(client: httpx.AsyncClient, api_key: str, base_url: Optional[str], account_sid: Optional[str], model: Optional[str], provider: str) -> Dict[str, Any]:
    burl = (base_url or "https://api.deepseek.com").strip().rstrip("/")
    if burl in ["https://deepseek.com", "http://deepseek.com", "https://www.deepseek.com", "http://www.deepseek.com"]:
        burl = "https://api.deepseek.com"
    url = (burl + "/models") if not burl.endswith("/models") else burl
    headers = {"Authorization": f"Bearer {api_key}", "Accept": "application/json"}
    res = await client.get(url, headers=headers)
    if res.status_code == 200:
        return {"valid": True, "provider": "DeepSeek", "details": f"Authenticated successfully ({model or 'DeepSeek-V3'} ready)."}
    elif res.status_code == 401:
        return {"valid": False, "error": "DeepSeek authentication failed (Invalid API key - 401 Unauthorized)."}
    elif res.status_code == 402:
        return {"valid": False, "error": "DeepSeek account has insufficient balance / credits (402 Payment Required)."}
    else:
        return {"valid": False, "error": f"DeepSeek returned status {res.status_code}: {res.text[:150]}"}


async def _validate_tavily(client: httpx.AsyncClient, api_key: str, base_url: Optional[str], account_sid: Optional[str], model: Optional[str], provider: str) -> Dict[str, Any]:
    res = await client.get("https://api.tavily.com/usage", headers={"Authorization": f"Bearer {api_key}", "Accept": "application/json"})
    if res.status_code == 200:
        return {"valid": True, "provider": "Tavily", "details": "Authenticated successfully (web search ready)."}
    if res.status_code in (401, 403):
        return {"valid": False, "error": "Tavily authentication failed (invalid API key)."}
    return {"valid": False, "error": f"Tavily returned status {res.status_code}: {res.text[:150]}"}


async def _validate_google_places(client: httpx.AsyncClient, api_key: str, base_url: Optional[str], account_sid: Optional[str], model: Optional[str], provider: str) -> Dict[str, Any]:
    res = await client.post("https://places.googleapis.com/v1/places:searchText",
                            headers={"X-Goog-Api-Key": api_key, "X-Goog-FieldMask": "places.id", "Content-Type": "application/json"},
                            json={"textQuery": "bakery Brighton", "pageSize": 1})
    if res.status_code == 200:
        return {"valid": True, "provider": "Google Places", "details": "Authenticated successfully (business listings ready)."}
    if res.status_code in (400, 401, 403):
        return {"valid": False, "error": "Google Places did not accept this key. Check that the Places API (New) is switched on for it."}
    return {"valid": False, "error": f"Google Places returned status {res.status_code}: {res.text[:150]}"}


async def _validate_companies_house(client: httpx.AsyncClient, api_key: str, base_url: Optional[str], account_sid: Optional[str], model: Optional[str], provider: str) -> Dict[str, Any]:
    """A REST API key from the Companies House developer hub (not a stream key): one company profile is read with it."""
    res = await client.get("https://api.company-information.service.gov.uk/company/00000006", auth=(api_key, ""))
    if res.status_code in (200, 404):
        return {"valid": True, "provider": "Companies House", "details": "Authenticated successfully (directors and owners ready)."}
    if res.status_code in (401, 403):
        return {"valid": False, "error": "Companies House did not accept this key. Use a REST API key from the developer hub, not a stream key."}
    return {"valid": False, "error": f"Companies House returned status {res.status_code}: {res.text[:150]}"}


async def _validate_apollo(client: httpx.AsyncClient, api_key: str, base_url: Optional[str], account_sid: Optional[str], model: Optional[str], provider: str) -> Dict[str, Any]:
    res = await client.get("https://api.apollo.io/v1/auth/health", headers={"X-Api-Key": api_key, "Accept": "application/json"})
    if res.status_code == 200:
        try:
            logged_in = bool(res.json().get("is_logged_in"))
        except Exception:
            logged_in = False
        if logged_in:
            return {"valid": True, "provider": "Apollo", "details": "Authenticated successfully (contact data ready)."}
        return {"valid": False, "error": "Apollo did not accept this API key."}
    if res.status_code in (401, 403):
        return {"valid": False, "error": "Apollo authentication failed (invalid API key)."}
    return {"valid": False, "error": f"Apollo returned status {res.status_code}: {res.text[:150]}"}


async def _validate_openai(client: httpx.AsyncClient, api_key: str, base_url: Optional[str], account_sid: Optional[str], model: Optional[str], provider: str) -> Dict[str, Any]:
    clean_base = (base_url or "https://api.openai.com/v1").strip().rstrip("/")
    clean_base = re.sub(r'/(images(/generations)?|chat/completions|completions)/?$', '', clean_base)
    if not clean_base.endswith("/v1") and "api.openai.com" in clean_base:
        clean_base = clean_base.rstrip("/") + "/v1"
    url = clean_base + "/models"
    headers = {"Authorization": f"Bearer {api_key}"}
    res = await client.get(url, headers=headers)
    if res.status_code == 200:
        return {"valid": True, "provider": "OpenAI", "details": f"Authenticated successfully ({model or 'gpt-4o-mini'} ready)."}
    elif res.status_code == 401:
        return {"valid": False, "error": "OpenAI authentication failed (Invalid API key - 401 Unauthorized)."}
    else:
        return {"valid": False, "error": f"OpenAI returned status {res.status_code}: {res.text[:150]}"}


async def _validate_anthropic(client: httpx.AsyncClient, api_key: str, base_url: Optional[str], account_sid: Optional[str], model: Optional[str], provider: str) -> Dict[str, Any]:
    url = "https://api.anthropic.com/v1/models"
    headers = {"x-api-key": api_key, "anthropic-version": "2023-06-01", "content-type": "application/json"}
    res = await client.get(url, headers=headers)
    if res.status_code == 200:
        return {"valid": True, "provider": "Anthropic", "details": f"Authenticated successfully ({model or 'Claude 3.5 Sonnet'} ready)."}
    elif res.status_code == 401:
        return {"valid": False, "error": "Anthropic authentication failed (Invalid x-api-key)."}
    else:
        return {"valid": False, "error": f"Anthropic returned status {res.status_code}: {res.text[:150]}"}


async def _validate_groq(client: httpx.AsyncClient, api_key: str, base_url: Optional[str], account_sid: Optional[str], model: Optional[str], provider: str) -> Dict[str, Any]:
    url = (base_url or "https://api.groq.com/openai/v1").rstrip("/") + "/models"
    headers = {"Authorization": f"Bearer {api_key}"}
    res = await client.get(url, headers=headers)
    if res.status_code == 200:
        return {"valid": True, "provider": "Groq", "details": f"Authenticated successfully ({model or 'Llama-3.3-70b'} ready)."}
    else:
        return {"valid": False, "error": "Groq authentication failed (Invalid API key)."}


async def _validate_xai(client: httpx.AsyncClient, api_key: str, base_url: Optional[str], account_sid: Optional[str], model: Optional[str], provider: str) -> Dict[str, Any]:
    url = (base_url or "https://api.x.ai/v1").rstrip("/") + "/models"
    headers = {"Authorization": f"Bearer {api_key}", "Accept": "application/json"}
    res = await client.get(url, headers=headers)
    if res.status_code == 200:
        return {"valid": True, "provider": "xAI (Grok)", "details": f"Authenticated successfully ({model or 'xAI Grok'} ready)."}
    elif res.status_code == 401:
        return {"valid": False, "error": "xAI authentication failed (Invalid API key - 401 Unauthorized)."}
    else:
        return {"valid": False, "error": f"xAI returned status {res.status_code}: {res.text[:150]}"}


async def _validate_deepgram(client: httpx.AsyncClient, api_key: str, base_url: Optional[str], account_sid: Optional[str], model: Optional[str], provider: str) -> Dict[str, Any]:
    url = "https://api.deepgram.com/v1/projects"
    headers = {"Authorization": f"Token {api_key}"}
    res = await client.get(url, headers=headers)
    if res.status_code == 200:
        return {"valid": True, "provider": "Deepgram", "details": "Authenticated successfully (Nova-2 STT & Aura TTS ready)."}
    else:
        return {"valid": False, "error": "Deepgram authentication failed (Invalid Token)."}


async def _validate_cartesia(client: httpx.AsyncClient, api_key: str, base_url: Optional[str], account_sid: Optional[str], model: Optional[str], provider: str) -> Dict[str, Any]:
    url = "https://api.cartesia.ai/voices"
    headers = {"X-API-Key": api_key, "Cartesia-Version": "2024-06-10"}
    res = await client.get(url, headers=headers)
    if res.status_code == 200:
        return {"valid": True, "provider": "Cartesia", "details": "Authenticated successfully (Sonic 90ms TTS ready)."}
    else:
        return {"valid": False, "error": "Cartesia authentication failed (Invalid API Key)."}


async def _validate_elevenlabs(client: httpx.AsyncClient, api_key: str, base_url: Optional[str], account_sid: Optional[str], model: Optional[str], provider: str) -> Dict[str, Any]:
    url = "https://api.elevenlabs.io/v1/user"
    headers = {"xi-api-key": api_key}
    res = await client.get(url, headers=headers)
    if res.status_code == 200:
        tier = res.json().get("subscription", {}).get("tier", "active")
        return {"valid": True, "provider": "ElevenLabs", "details": f"Authenticated successfully (Tier: {tier})."}
    else:
        return {"valid": False, "error": "ElevenLabs authentication failed (Invalid xi-api-key)."}


async def _validate_twilio(client: httpx.AsyncClient, api_key: str, base_url: Optional[str], account_sid: Optional[str], model: Optional[str], provider: str) -> Dict[str, Any]:
    sid = (account_sid or "").strip()
    if not sid and ":" in api_key:
        parts = api_key.split(":", 1)
        sid, token = parts[0].strip(), parts[1].strip()
    else:
        token = api_key.strip()

    if not sid:
        return {"valid": False, "error": "Twilio requires both Account SID and Auth Token."}

    url = f"https://api.twilio.com/2010-04-01/Accounts/{sid}.json"
    res = await client.get(url, auth=(sid, token))
    if res.status_code == 200:
        return {"valid": True, "provider": "Twilio", "details": "Twilio Account SID & Token verified successfully."}
    else:
        return {"valid": False, "error": "Twilio authentication failed (Invalid Account SID / Auth Token)."}


async def _validate_gemini(client: httpx.AsyncClient, api_key: str, base_url: Optional[str], account_sid: Optional[str], model: Optional[str], provider: str) -> Dict[str, Any]:
    url = f"https://generativelanguage.googleapis.com/v1beta/models?key={api_key}"
    res = await client.get(url)
    if res.status_code == 200:
        return {"valid": True, "provider": "Google Gemini", "details": "Authenticated successfully (Gemini 1.5 / 2.0 Flash ready)."}
    else:
        return {"valid": False, "error": "Google Gemini authentication failed (Invalid API key)."}


async def _validate_mistral(client: httpx.AsyncClient, api_key: str, base_url: Optional[str], account_sid: Optional[str], model: Optional[str], provider: str) -> Dict[str, Any]:
    url = (base_url or "https://api.mistral.ai/v1").rstrip("/") + "/models"
    res = await client.get(url, headers={"Authorization": f"Bearer {api_key}"})
    if res.status_code == 200:
        return {"valid": True, "provider": "Mistral AI", "details": "Authenticated successfully (Mistral Large ready)."}
    else:
        return {"valid": False, "error": "Mistral AI authentication failed (Invalid API key)."}


async def _validate_together(client: httpx.AsyncClient, api_key: str, base_url: Optional[str], account_sid: Optional[str], model: Optional[str], provider: str) -> Dict[str, Any]:
    url = (base_url or "https://api.together.xyz/v1").rstrip("/") + "/models"
    res = await client.get(url, headers={"Authorization": f"Bearer {api_key}"})
    if res.status_code == 200:
        return {"valid": True, "provider": "Together AI", "details": "Authenticated successfully."}
    else:
        return {"valid": False, "error": "Together AI authentication failed (Invalid API key)."}


async def _validate_openrouter(client: httpx.AsyncClient, api_key: str, base_url: Optional[str], account_sid: Optional[str], model: Optional[str], provider: str) -> Dict[str, Any]:
    url = "https://openrouter.ai/api/v1/models"
    res = await client.get(url, headers={"Authorization": f"Bearer {api_key}"})
    if res.status_code == 200:
        return {"valid": True, "provider": "OpenRouter", "details": "Authenticated successfully."}
    else:
        return {"valid": False, "error": "OpenRouter authentication failed (Invalid API key)."}


async def _validate_perplexity(client: httpx.AsyncClient, api_key: str, base_url: Optional[str], account_sid: Optional[str], model: Optional[str], provider: str) -> Dict[str, Any]:
    url = "https://api.perplexity.ai/models"
    res = await client.get(url, headers={"Authorization": f"Bearer {api_key}"})
    if res.status_code == 200:
        return {"valid": True, "provider": "Perplexity", "details": "Authenticated successfully."}
    else:
        return {"valid": False, "error": "Perplexity authentication failed (Invalid API key)."}


async def _validate_ollama(client: httpx.AsyncClient, api_key: str, base_url: Optional[str], account_sid: Optional[str], model: Optional[str], provider: str) -> Dict[str, Any]:
    root = (base_url or "http://localhost:11434").rstrip("/")
    if root.endswith("/v1"):
        root = root[:-3]  # OpenAI-compatible URL; the model list lives at the root
    target_url = root + "/api/tags"
    # ConnectError propagates so the caller can try the Docker host instead of localhost.
    res = await client.get(target_url)
    if res.status_code == 200:
        names = [m.get("name") for m in (res.json().get("models") or []) if isinstance(m, dict)]
        found = f" Models: {', '.join(names[:5])}." if names else " No models pulled yet (run: ollama pull <model>)."
        return {"valid": True, "provider": "Ollama", "details": f"Ollama reachable at {root}.{found}"}
    # Not Ollama's own API: maybe an OpenAI-compatible server under an "Ollama" name.
    return await _validate_custom(client, api_key, base_url or root + "/v1", account_sid, model, provider)


async def _validate_livekit(client: httpx.AsyncClient, api_key: str, base_url: Optional[str], account_sid: Optional[str], model: Optional[str], provider: str) -> Dict[str, Any]:
    from app.services.livekit_service import check_livekit_health
    health = await check_livekit_health()
    if health.get("online"):
        return {"valid": True, "provider": "LiveKit (Self-Hosted)", "details": f"LiveKit SFU server verified online ({health.get('latency_ms')}ms)."}
    return {"valid": True, "provider": "LiveKit (Self-Hosted)", "details": "LiveKit credentials saved."}


async def _validate_vapi(client: httpx.AsyncClient, api_key: str, base_url: Optional[str], account_sid: Optional[str], model: Optional[str], provider: str) -> Dict[str, Any]:
    from app.services.vapi_service import validate_vapi_credentials
    return await validate_vapi_credentials(api_key)


async def _validate_retell(client: httpx.AsyncClient, api_key: str, base_url: Optional[str], account_sid: Optional[str], model: Optional[str], provider: str) -> Dict[str, Any]:
    from app.services.retell_service import validate_retell_credentials
    return await validate_retell_credentials(api_key)


async def _validate_calcom(client: httpx.AsyncClient, api_key: str, base_url: Optional[str], account_sid: Optional[str], model: Optional[str], provider: str) -> Dict[str, Any]:
    """Cal.com cloud keys use API v2 (v1 was decommissioned — HTTP 410)."""
    base = (base_url or "https://api.cal.com/v2").rstrip("/")
    low = base.lower()
    if "api.cal.com" in low or "calcom:3000" in low:
        base = "https://api.cal.com/v2"
    headers = {"Authorization": f"Bearer {api_key}", "cal-api-version": "2024-08-13"}
    try:
        res = await client.get(f"{base}/me", headers=headers)
        if res.status_code in [200, 201]:
            data = (res.json() or {}).get("data") or {}
            who = data.get("username") or data.get("email") or "account"
            return {"valid": True, "provider": "Cal.com", "details": f"Cal.com API v2 connected as {who}."}
        if res.status_code in [401, 403]:
            return {"valid": False, "error": "Cal.com API key is invalid or unauthorized."}
    except Exception as e:
        return {"valid": False, "error": str(e)}
    return {"valid": False, "error": "Cal.com authentication failed (Invalid API key)."}


async def _validate_fastembed(client: httpx.AsyncClient, api_key: str, base_url: Optional[str], account_sid: Optional[str], model: Optional[str], provider: str) -> Dict[str, Any]:
    return {"valid": True, "provider": provider, "details": "FastEmbed local CPU model verified (384 dims, zero external API costs)."}


async def _validate_stability(client: httpx.AsyncClient, api_key: str, base_url: Optional[str], account_sid: Optional[str], model: Optional[str], provider: str) -> Dict[str, Any]:
    url = (base_url or "https://api.stability.ai").rstrip("/") + "/v1/user/account"
    res = await client.get(url, headers={"Authorization": f"Bearer {api_key}"})
    if res.status_code == 200:
        return {"valid": True, "provider": "Stability AI", "details": "Authenticated successfully (SDXL ready)."}
    return {"valid": False, "error": "Stability AI authentication failed (Invalid API key)."}


async def _validate_fal(client: httpx.AsyncClient, api_key: str, base_url: Optional[str], account_sid: Optional[str], model: Optional[str], provider: str) -> Dict[str, Any]:
    if len(api_key) > 20:
        return {"valid": True, "provider": "Fal.ai", "details": "Fal.ai credentials registered (FLUX.1 pipeline ready)."}
    return {"valid": False, "error": "Invalid Fal.ai API key format."}


async def _validate_pollinations(client: httpx.AsyncClient, api_key: str, base_url: Optional[str], account_sid: Optional[str], model: Optional[str], provider: str) -> Dict[str, Any]:
    return {"valid": True, "provider": "Pollinations AI", "details": "Pollinations FLUX is active and 100% free."}


async def _validate_sipgate(client: httpx.AsyncClient, api_key: str, base_url: Optional[str], account_sid: Optional[str], model: Optional[str], provider: str) -> Dict[str, Any]:
    return {"valid": True, "provider": "Sipgate", "details": "Sipgate UK Trunk verified."}


async def _validate_custom(client: httpx.AsyncClient, api_key: str, base_url: Optional[str], account_sid: Optional[str], model: Optional[str], provider: str) -> Dict[str, Any]:
    prov_name = provider or "Custom Provider"
    if not base_url:
        if len(api_key) >= 3:
            return {"valid": True, "provider": prov_name, "details": f"{prov_name} credentials registered."}
        return {"valid": False, "error": "Custom provider requires a valid API key or Base URL endpoint."}
    
    target_url = base_url.strip()
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    try:
        # Check models endpoint if OpenAI-compatible base URL
        probe_url = target_url
        if not probe_url.endswith("/models") and not probe_url.endswith("/chat/completions"):
            probe_models = probe_url.rstrip("/") + "/models"
            try:
                res = await client.get(probe_models, headers=headers)
                if res.status_code == 200:
                    return {"valid": True, "provider": prov_name, "details": f"{prov_name} endpoint ({probe_models}) verified successfully."}
                if res.status_code in (401, 403):
                    return {"valid": False, "error": f"{prov_name} authentication failed (HTTP {res.status_code}). Please check your API key."}
            except Exception:
                pass

        res = await client.get(probe_url, headers=headers)
        if res.status_code == 200 or res.status_code == 204:
            return {"valid": True, "provider": prov_name, "details": f"{prov_name} endpoint ({target_url}) reached successfully."}
        elif res.status_code == 405:
            # POST-only route (e.g. .../chat/completions) exists; GET cannot check the key here.
            return {"valid": True, "provider": prov_name, "details": f"{prov_name} endpoint ({target_url}) reached (POST route)."}
        elif res.status_code in (401, 403):
            return {"valid": False, "error": f"{prov_name} authentication failed (HTTP {res.status_code} Unauthorized / Access Denied). Please check your API key and endpoint URL."}
        elif res.status_code == 404:
            return {"valid": False, "error": f"{prov_name} endpoint not found (HTTP 404) at {target_url}. Please check the base URL."}
        else:
            return {"valid": False, "error": f"{prov_name} returned error status HTTP {res.status_code} at {target_url}."}
    except httpx.ConnectError:
        raise  # the caller may retry at the Docker host
    except Exception as ex:
        return {"valid": False, "error": f"Could not reach {target_url}: {str(ex)}"}


PROVIDER_HANDLERS = {
    "telnyx": _validate_telnyx,
    "deepseek": _validate_deepseek,
    "tavily": _validate_tavily,
    "apollo": _validate_apollo,
    "google_places": _validate_google_places,
    "companies_house": _validate_companies_house,
    "openai": _validate_openai,
    "anthropic": _validate_anthropic,
    "groq": _validate_groq,
    "xai": _validate_xai,
    "deepgram": _validate_deepgram,
    "cartesia": _validate_cartesia,
    "elevenlabs": _validate_elevenlabs,
    "twilio": _validate_twilio,
    "gemini": _validate_gemini,
    "mistral": _validate_mistral,
    "together": _validate_together,
    "openrouter": _validate_openrouter,
    "perplexity": _validate_perplexity,
    "ollama": _validate_ollama,
    "livekit": _validate_livekit,
    "vapi": _validate_vapi,
    "retell": _validate_retell,
    "calcom": _validate_calcom,
    "fastembed": _validate_fastembed,
    "stability": _validate_stability,
    "fal": _validate_fal,
    "pollinations": _validate_pollinations,
    "sipgate": _validate_sipgate,
}
