"""A request limit for the whole API, per signed-in person and per visitor address, kept in Redis so every server process shares it.

Generous: it is there to stop scripts and floods, not people. Until API_LIMITS_ENFORCE is switched on it only logs who would have been
stopped, so the numbers can be checked against real traffic first. Paths that start paid or slow work have a tighter group of their own.
Webhooks from providers (Telnyx, Stripe, social networks) and health checks are never limited here: they have their own signatures.
"""
from __future__ import annotations

import json
import logging
import os
import re
import time

logger = logging.getLogger("api_limits")

PER_MINUTE = {"default": (600, 1200), "expensive": (60, 240)}  # (per person, per address)
_EXPENSIVE = re.compile(r"^/api/(leads/assistant|assistant/|enrichment/(copilot-chat|open-chat|enrich|discover|fill-gaps)|"
                        r"leads/(web-search|check|enrich)|number-check|scheduler/(chat-plan|generate))")
_SKIP = re.compile(r"^/api/(health|webhooks?|.*webhook|sip-webhook|telnyx/|stripe/|social/oauth|public/)|^/(health|docs|openapi)")
TOO_MANY = "Too many requests. Wait a minute and try again."


def enforced() -> bool:
    return os.getenv("API_LIMITS_ENFORCE", "").strip().lower() in ("1", "true", "yes", "on")


def group(path: str) -> str:
    return "expensive" if _EXPENSIVE.search(path) else "default"


_local: dict = {}  # per process, when Redis is not reachable


async def _over(key: str, limit: int) -> bool:
    from app.services import assistant_limits

    minute = int(time.time() // 60)
    rkey = f"api:min:{key}:{minute}"
    n = await assistant_limits._incr(rkey, 1, 120)
    if n is None:
        if len(_local) > 5000:
            _local.clear()
        n = _local[rkey] = _local.get(rkey, 0) + 1
    return n > limit


class ApiLimitMiddleware:
    """Placed inside AuthMiddleware, so the signed-in person is known (tenancy.current_actor) and the visitor address is the real one
    (ProxyHeadersMiddleware, outermost)."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path = scope.get("path") or ""
        if not path.startswith("/api/") or _SKIP.search(path) or scope.get("method") == "OPTIONS":
            return await self.app(scope, receive, send)
        try:
            from app.core.tenancy import current_actor

            g = group(path)
            per_person, per_address = PER_MINUTE[g]
            who = current_actor()
            addr = (scope.get("client") or ("", 0))[0] or "unknown"
            over = (who and await _over(f"{g}:op:{who}", per_person)) or await _over(f"{g}:ip:{addr}", per_address)
        except Exception as err:  # the limit must never take the API down
            logger.debug(f"[api_limits] not checked: {err}")
            over = False
        if over:
            logger.warning("API limit reached (%s, person %s, address %s, %s)%s", g, who or "-", addr, path, "" if enforced() else " [log only]")
            if enforced():
                body = json.dumps({"detail": TOO_MANY}).encode()
                await send({"type": "http.response.start", "status": 429,
                            "headers": [(b"content-type", b"application/json"), (b"retry-after", b"60")]})
                await send({"type": "http.response.body", "body": body})
                return
        return await self.app(scope, receive, send)
