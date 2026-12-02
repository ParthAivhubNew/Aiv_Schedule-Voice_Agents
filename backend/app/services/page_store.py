"""Find Leads' opening lists kept in Redis as well as in the server's memory, so a restart (every deploy) doesn't empty them.

Why: an opening list in Best fit order took 50-71 s to work out again right after a restart (2026-12-02), longer than the browser
waits, so the first person to open Find Leads after a deploy saw "Opening the register" spin and fail. Only the opening lists are
kept here (lead_accounts._BROWSE_TTL pages): they are the slow ones, and they are public company facts, masked per organisation on
the way out exactly as from memory.

Redis is optional: when it can't be reached (tests, a Redis restart) every call returns quickly and the list is read as before.
"""
from __future__ import annotations

import hashlib
import json
import logging
import time
from typing import Any, Dict, Optional, Tuple

logger = logging.getLogger("page_store")

PREFIX = "findleads:opening:v1:"
_client = None
_down_until = 0.0  # after a failure Redis is left alone for a minute, so a missing Redis never slows a search


def _redis():
    global _client
    if time.monotonic() < _down_until:
        return None
    if _client is None:
        try:
            import redis.asyncio as aioredis

            from app.config import settings

            if not settings.REDIS_URL:
                return None
            _client = aioredis.Redis.from_url(settings.REDIS_URL, socket_connect_timeout=0.5, socket_timeout=1.5)
        except Exception as err:  # the library or the setting is missing: memory only
            _failed(err)
            return None
    return _client


def _failed(err: Exception) -> None:
    global _down_until, _client
    _down_until = time.monotonic() + 60
    _client = None
    logger.info(f"[page_store] Redis not used for a minute: {err}")


def _rkey(key: str) -> str:
    return PREFIX + hashlib.sha1(key.encode()).hexdigest()


async def get(key: str) -> Optional[Tuple[float, Dict[str, Any]]]:
    """(age in seconds, answer) for a kept opening page, or None."""
    r = _redis()
    if r is None:
        return None
    try:
        raw = await r.get(_rkey(key))
    except Exception as err:
        _failed(err)
        return None
    if not raw:
        return None
    try:
        doc = json.loads(raw)
        return max(0.0, time.time() - float(doc["at"])), doc["answer"]
    except Exception:
        return None


async def put(key: str, answer: Dict[str, Any], ttl: float) -> None:
    r = _redis()
    if r is None:
        return
    try:
        await r.set(_rkey(key), json.dumps({"at": time.time(), "answer": answer}, default=str), ex=max(1, int(ttl)))
    except Exception as err:
        _failed(err)
