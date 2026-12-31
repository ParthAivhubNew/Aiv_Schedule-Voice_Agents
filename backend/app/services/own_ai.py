"""An organisation's own AI models: a model at a known provider (its key and the model's name), or any OpenAI-style endpoint (one that
answers POST <address>/chat/completions). There are two kinds. Company models are added by an administrator and everyone in the organisation
can use them; one of them, or the built-in model, is the organisation's default. Personal models are added by any person with their own key and
only that person sees or uses them. A person may pick a model for their own requests (the X-AI-Model header, see choice_scope): the built-in
one, a company model, or one of their own, never another person's and never another organisation's.

The company gives an address, a context size (how many tokens one request can hold), and optionally a model name and an API key. A model on its
own network or a custom one may have no key and no model name. Because this server calls the address the company typed, the address is checked
first: https only, no login in the URL, and it must resolve to public addresses only, so it can never be pointed at this server's own network
(localhost, private ranges, cloud metadata). Redirects are not followed, for the same reason."""
import asyncio
import contextvars
import ipaddress
import socket
import time
from contextlib import contextmanager
from typing import Any, Dict, Iterator, List, Optional
from urllib.parse import urlparse

import httpx

NAME = "Own AI model"
GROUP = "Own Keys"  # the one model saved before several could be added lives here, under NAME
MODELS_GROUP = "Own AI Models"
BUILT_IN = "flow"  # the id of the model the platform provides
MAX_MODELS = 20  # company models
MAX_PERSONAL = 10  # one person's own models
CUSTOM = "custom"
# What a model can be added for. Every one but "custom" is called at the provider's own address, so only a key and a model name are asked for.
PROVIDERS: Dict[str, str] = {
    "openai": "OpenAI (ChatGPT)", "anthropic": "Anthropic (Claude)", "gemini": "Google Gemini", "deepseek": "DeepSeek", "groq": "Groq",
    "xai": "xAI (Grok)", "openrouter": "OpenRouter", CUSTOM: "Another provider (OpenAI-style address)",
}
CONTEXT_MIN = 1024
CONTEXT_MAX = 2_000_000
CACHE_SECONDS = 30
_BLOCKED_NAMES = ("localhost", "host.docker.internal", "metadata.google.internal")
_BLOCKED_SUFFIXES = (".local", ".internal", ".localhost", ".lan", ".home", ".corp")
_cache: Dict[str, Any] = {}


def base_of(address: str) -> str:
    """The address without a trailing slash or a trailing /chat/completions, so people may paste either."""
    a = (address or "").strip().rstrip("/")
    if a.lower().endswith("/chat/completions"):
        a = a[: -len("/chat/completions")].rstrip("/")
    return a


def chat_url(address: str) -> str:
    return base_of(address) + "/chat/completions"


def _public(ip: str) -> bool:
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
        addr = addr.ipv4_mapped
    return not (addr.is_private or addr.is_loopback or addr.is_link_local or addr.is_reserved or addr.is_multicast or addr.is_unspecified)


async def address_problem(address: str) -> str:
    """"" when the address may be called, else the reason in plain words."""
    raw = (address or "").strip()
    if not raw.lower().startswith("https://"):
        return "The address must start with https://"
    try:
        u = urlparse(raw)
        host = (u.hostname or "").lower()
        u.port  # raises on a bad port
    except ValueError:
        return "That address is not valid."
    if not host:
        return "That address is not valid."
    if u.username or u.password:
        return "Leave the login out of the address. Put the key in the API key box."
    if host in _BLOCKED_NAMES or host.endswith(_BLOCKED_SUFFIXES):
        return "That address is on a private network. Use a public https address."
    try:
        ipaddress.ip_address(host)
        found = [host]
    except ValueError:
        try:
            infos = await asyncio.get_running_loop().getaddrinfo(host, u.port or 443, type=socket.SOCK_STREAM)
        except OSError:
            return "That address could not be found. Check it for typing mistakes."
        found = list({i[4][0] for i in infos})
    if not found or not all(_public(ip) for ip in found):
        return "That address is on a private network. Use a public https address."
    return ""


def context_problem(value: Any) -> str:
    try:
        n = int(value)
    except (TypeError, ValueError):
        return "Enter how many tokens one request can hold, as a number."
    if n < CONTEXT_MIN or n > CONTEXT_MAX:
        return f"Tokens per request must be between {CONTEXT_MIN:,} and {CONTEXT_MAX:,}."
    return ""


def _why(res: httpx.Response) -> str:
    """The provider's own words for a refusal, when it gave any."""
    try:
        err = (res.json() or {}).get("error")
        said = err.get("message") if isinstance(err, dict) else err
        return f" It said: {str(said)[:200]}" if said else ""
    except Exception:
        return ""


async def _ask(url: str, headers: Dict[str, str], body: Dict[str, Any], has_key: bool, answer_key: str, own_address: bool) -> Dict[str, Any]:
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(25.0, connect=8.0), follow_redirects=False) as client:
            res = await client.post(url, headers={"Content-Type": "application/json", **headers}, json=body)
    except httpx.TimeoutException:
        return {"ok": False, "detail": "It took too long to answer. Check the address and that the model is running." if own_address else "The provider took too long to answer. Try again."}
    except Exception as err:
        return {"ok": False, "detail": f"It could not be reached ({type(err).__name__})." + (" Check the address." if own_address else " Try again.")}
    if res.status_code in (301, 302, 303, 307, 308):
        return {"ok": False, "detail": "The address redirects somewhere else. Use the final address."}
    if res.status_code in (401, 403):
        return {"ok": False, "detail": f"The key was rejected ({res.status_code})." if has_key else f"It asked for a key ({res.status_code}). Add the API key."}
    if res.status_code == 404:
        return {"ok": False, "detail": "Nothing answered at that address. It usually ends in /v1 (we add /chat/completions). Check the model name too." if own_address
                else "The provider does not know that model name. Type it exactly as the provider names it." + _why(res)}
    if res.status_code >= 400:
        return {"ok": False, "detail": f"It answered {res.status_code}. Check the model name and the key." + _why(res)}
    try:
        ok = bool((res.json() or {}).get(answer_key))
    except Exception:
        ok = False
    return {"ok": ok, "detail": "It answered." if ok else "It answered, but not in the OpenAI style (no choices). Only OpenAI-style endpoints work."}


_TEST_MESSAGE = [{"role": "user", "content": "Reply with the word OK."}]


async def probe(address: str, api_key: str = "", model: str = "") -> Dict[str, Any]:
    """One tiny real request, so a wrong address, model or key shows now and not in the middle of a campaign. {ok, detail}."""
    body: Dict[str, Any] = {"messages": _TEST_MESSAGE, "max_tokens": 8}
    if model:
        body["model"] = model
    return await _ask(chat_url(address), {"Authorization": f"Bearer {api_key}"} if api_key else {}, body, bool(api_key), "choices", True)


async def probe_provider(provider: str, api_key: str, model: str) -> Dict[str, Any]:
    """The same tiny request, sent to a known provider's own address with the company's key and model name. {ok, detail}."""
    if provider == "anthropic":
        return await _ask("https://api.anthropic.com/v1/messages", {"x-api-key": api_key, "anthropic-version": "2023-06-01"},
                          {"model": model, "max_tokens": 8, "messages": _TEST_MESSAGE}, True, "content", False)
    from app.services.llm_gateway import _resolve_endpoint_and_model

    url, _ = _resolve_endpoint_and_model(provider, model, None)
    auth = {"Authorization": f"Bearer {api_key}"}
    res = await _ask(url, auth, {"model": model, "messages": _TEST_MESSAGE, "max_tokens": 16}, True, "choices", False)
    if not res["ok"] and "max_completion_tokens" in res["detail"]:  # a model that takes the newer name for the same limit (the gateway does the same)
        res = await _ask(url, auth, {"model": model, "messages": _TEST_MESSAGE, "max_completion_tokens": 64}, True, "choices", False)
    return res


# ── Which model answers this request ────────────────────────────────────────
_choice: contextvars.ContextVar[str] = contextvars.ContextVar("ai_model_choice", default="")
_chooser: contextvars.ContextVar[str] = contextvars.ContextVar("ai_model_chooser", default="")


def chosen() -> str:
    """The model the person picked for this request: a model id, BUILT_IN, or "" for the organisation's default."""
    return _choice.get() or ""


def chooser() -> str:
    """The person whose personal models may answer: whoever is signed in, or (in a background job) the person who asked for the work."""
    from app.core.tenancy import current_actor

    return _chooser.get() or current_actor()


def choose(model_id: Any, by: str = "") -> contextvars.Token:
    """by: only for work that runs later with nobody signed in (a queued job), so the person's own model can still answer it."""
    _chooser.set(str(by or ""))
    return _choice.set(str(model_id or "").strip()[:64])


def visible(rows: List[Dict[str, Any]], who: str) -> List[Dict[str, Any]]:
    """The models one person can use: every company model, and their own personal ones."""
    return [m for m in rows if not m["owner"] or (who and m["owner"] == who)]


@contextmanager
def choice_scope(model_id: Any) -> Iterator[None]:
    token = choose(model_id)
    try:
        yield
    finally:
        _choice.reset(token)


def forget(org: str = "") -> None:
    if org:
        _cache.pop(org, None)
    else:
        _cache.clear()


async def models() -> List[Dict[str, Any]]:
    """Every model in the calling organisation, company and personal, keys included, so for this server's own use only:
    [{id, label, provider, base_url, api_key, model, context_tokens, owner, is_default, usable}]. owner is "" for a company model, else the
    person it belongs to (see visible). Only a company model can be the default. Read often, so kept for a short time.
    The platform's own organisation has none. A model at an address that may not be called (see address_problem) is listed but not usable."""
    from sqlalchemy.future import select

    from app.core.platform import platform_org_id
    from app.core.tenancy import current_org
    from app.database import AsyncSessionLocal
    from app.models.models import Connection
    from app.services.secret_box import config_get_secret, open_config

    org = current_org()
    if not org or org == platform_org_id():
        return []
    hit = _cache.get(org)
    if hit and time.monotonic() - hit[0] < CACHE_SECONDS:
        return hit[1]
    out: List[Dict[str, Any]] = []
    try:
        async with AsyncSessionLocal() as s:
            rows = (await s.execute(select(Connection).where(Connection.group_name.in_([GROUP, MODELS_GROUP])))).scalars().all()
        for c in rows:
            first = c.group_name == GROUP  # the one saved before several could be added: it stays the default until another is chosen
            if (c.org_id or org) != org or (first and (c.name or "").lower() != NAME.lower()):
                continue
            cfg = open_config(c.config if isinstance(c.config, dict) else {})
            provider = CUSTOM if first else str(cfg.get("kind") or CUSTOM)
            if provider not in PROVIDERS:
                continue
            base = base_of(cfg.get("base_url") or "") if provider == CUSTOM else ""
            # checked again here, so a changed DNS answer can't reach the inside either
            usable = bool(base) and not await address_problem(base) if provider == CUSTOM else bool(config_get_secret(cfg, "api_key"))
            out.append({"id": c.id, "label": (cfg.get("label") or "").strip() or (cfg.get("model") or "").strip() or "Your own model",
                        "provider": provider, "base_url": base, "api_key": config_get_secret(cfg, "api_key"), "model": (cfg.get("model") or "").strip(),
                        "context_tokens": int(cfg.get("context_tokens") or 0), "owner": str(cfg.get("owner") or ""),
                        "is_default": bool(cfg.get("is_default", first)) and not cfg.get("owner"), "usable": usable})
        out.sort(key=lambda m: m["label"].lower())
        seen = False
        for m in out:  # one default at most
            m["is_default"] = m["is_default"] and not seen
            seen = seen or m["is_default"]
    except Exception:
        out = []
    _cache[org] = (time.monotonic(), out)
    return out


async def load() -> Optional[Dict[str, Any]]:
    """The organisation's own model that answers this request: {provider, base_url, api_key, model, context_tokens}, or None for the built-in
    one. The person's pick for this request comes first (a company model or one of their own); with no pick, or one that no longer exists
    or is not theirs, the organisation's default is used."""
    rows = [m for m in visible(await models(), chooser()) if m["usable"]]
    pick = chosen()
    if pick == BUILT_IN:
        return None
    return next((m for m in rows if m["id"] == pick), None) or next((m for m in rows if m["is_default"]), None)


def cap(max_tokens: int, creds: Dict[str, Any]) -> int:
    """A request's answer may use at most half of the context the company said its model holds, so the question still fits."""
    ctx = int(creds.get("context_tokens") or 0)
    return max(64, min(int(max_tokens), ctx // 2)) if ctx else max_tokens
