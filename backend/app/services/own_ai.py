"""An organisation's own AI model: any OpenAI-style endpoint (one that answers POST <address>/chat/completions).

The company gives an address, a context size (how many tokens one request can hold), and optionally a model name and an API key. A model on its
own network or a custom one may have no key and no model name. Because this server calls the address the company typed, the address is checked
first: https only, no login in the URL, and it must resolve to public addresses only, so it can never be pointed at this server's own network
(localhost, private ranges, cloud metadata). Redirects are not followed, for the same reason."""
import asyncio
import ipaddress
import socket
import time
from typing import Any, Dict, Optional
from urllib.parse import urlparse

import httpx

NAME = "Own AI model"
GROUP = "Own Keys"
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


async def probe(address: str, api_key: str = "", model: str = "") -> Dict[str, Any]:
    """One tiny real request, so a wrong address, model or key shows now and not in the middle of a campaign. {ok, detail}."""
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    body: Dict[str, Any] = {"messages": [{"role": "user", "content": "Reply with the word OK."}], "max_tokens": 8}
    if model:
        body["model"] = model
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(25.0, connect=8.0), follow_redirects=False) as client:
            res = await client.post(chat_url(address), headers=headers, json=body)
    except httpx.TimeoutException:
        return {"ok": False, "detail": "It took too long to answer. Check the address and that the model is running."}
    except Exception as err:
        return {"ok": False, "detail": f"It could not be reached ({type(err).__name__}). Check the address."}
    if res.status_code in (301, 302, 303, 307, 308):
        return {"ok": False, "detail": "The address redirects somewhere else. Use the final address."}
    if res.status_code in (401, 403):
        return {"ok": False, "detail": f"The key was rejected ({res.status_code})." if api_key else f"It asked for a key ({res.status_code}). Add the API key."}
    if res.status_code == 404:
        return {"ok": False, "detail": "Nothing answered at that address. It usually ends in /v1 (we add /chat/completions). Check the model name too."}
    if res.status_code >= 400:
        return {"ok": False, "detail": f"It answered {res.status_code}. Check the model name and the key."}
    try:
        ok = bool((res.json() or {}).get("choices"))
    except Exception:
        ok = False
    return {"ok": ok, "detail": "It answered." if ok else "It answered, but not in the OpenAI style (no choices). Only OpenAI-style endpoints work."}


def forget(org: str = "") -> None:
    if org:
        _cache.pop(org, None)
    else:
        _cache.clear()


async def load() -> Optional[Dict[str, Any]]:
    """The calling organisation's saved model: {base_url, api_key, model, context_tokens}, or None. Read often, so kept for a short time.
    The platform's own organisation has none."""
    from sqlalchemy.future import select

    from app.core.platform import platform_org_id
    from app.core.tenancy import current_org
    from app.database import AsyncSessionLocal
    from app.models.models import Connection
    from app.services.secret_box import config_get_secret, open_config

    org = current_org()
    if not org or org == platform_org_id():
        return None
    hit = _cache.get(org)
    if hit and time.monotonic() - hit[0] < CACHE_SECONDS:
        return hit[1]
    cfg_out: Optional[Dict[str, Any]] = None
    try:
        async with AsyncSessionLocal() as s:
            rows = (await s.execute(select(Connection).where(Connection.group_name == GROUP))).scalars().all()
        for c in rows:
            if (c.org_id or org) != org or (c.name or "").lower() != NAME.lower():
                continue
            cfg = open_config(c.config if isinstance(c.config, dict) else {})
            base = base_of(cfg.get("base_url") or "")
            if base and not await address_problem(base):  # checked again here, so a changed DNS answer can't reach the inside either
                cfg_out = {"base_url": base, "api_key": config_get_secret(cfg, "api_key"), "model": (cfg.get("model") or "").strip(),
                           "context_tokens": int(cfg.get("context_tokens") or 0)}
            break
    except Exception:
        cfg_out = None
    _cache[org] = (time.monotonic(), cfg_out)
    return cfg_out


def cap(max_tokens: int, creds: Dict[str, Any]) -> int:
    """A request's answer may use at most half of the context the company said its model holds, so the question still fits."""
    ctx = int(creds.get("context_tokens") or 0)
    return max(64, min(int(max_tokens), ctx // 2)) if ctx else max_tokens
