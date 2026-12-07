"""Limits on the AI assistants: generous backstops against spam and misuse, never something a normal user meets.

Two kinds:
- a burst limit per person and per company each minute, always on (a script or a stuck page stops here);
- a daily ceiling per person and per company on messages and on AI tokens. These only write a flag and a log line until
  AI_LIMITS_ENFORCE is switched on, so the numbers can be set from real use first. A company's plan can raise or lower them
  (plan_rules limits "assistant_day" for the company and "assistant_day_user" per person).

Counts live in Redis so every server process shares them; with no Redis each process counts on its own (as before).
"""
from __future__ import annotations

import logging
import os
import time
import uuid
from datetime import date
from typing import Optional

from fastapi import HTTPException

from app.services import assistant_engine as AE

logger = logging.getLogger("assistant_limits")

PER_MINUTE_USER = 30
DAY_MESSAGES_USER = 1000
DAY_MESSAGES_ORG = 10000
DAY_TOKENS_USER = 5_000_000
DAY_TOKENS_ORG = 50_000_000

DAY_LIMIT_MESSAGE = "You've reached today's limit for the assistant. It resets at midnight (UK time)."

_client = None
_down_until = 0.0


def enforce_daily() -> bool:
    return os.getenv("AI_LIMITS_ENFORCE", "").strip().lower() in ("1", "true", "yes", "on")


def _redis():
    """The shared Redis client, or None (no Redis, or it failed in the last minute: then each process counts on its own)."""
    global _client
    if time.monotonic() < _down_until:
        return None
    if _client is None:
        try:
            import redis.asyncio as aioredis

            from app.config import settings

            if not settings.REDIS_URL:
                return None
            _client = aioredis.Redis.from_url(settings.REDIS_URL, socket_connect_timeout=0.5, socket_timeout=1.0)
        except Exception as err:
            _failed(err)
            return None
    return _client


def _failed(err: Exception) -> None:
    global _down_until, _client
    _down_until = time.monotonic() + 60
    _client = None
    logger.info(f"[assistant_limits] Redis not used for a minute: {err}")


async def _incr(key: str, by: int, ttl: int) -> Optional[int]:
    r = _redis()
    if r is None:
        return None
    try:
        pipe = r.pipeline()
        pipe.incrby(key, by)
        pipe.expire(key, ttl)
        n, _ = await pipe.execute()
        return int(n)
    except Exception as err:
        _failed(err)
        return None


async def _get(key: str) -> int:
    r = _redis()
    if r is None:
        return 0
    try:
        return int(await r.get(key) or 0)
    except Exception as err:
        _failed(err)
        return 0


def _who():
    from app.core.tenancy import current_actor, current_org

    return current_org(), current_actor()


def _day() -> str:
    return date.today().isoformat()


async def _over_minute(key: str, limit: int) -> bool:
    minute = int(time.time() // 60)
    n = await _incr(f"ai:min:{key}:{minute}", 1, 120)
    if n is None:  # no Redis: this process's own count
        return AE.too_fast(key, limit)
    return n > limit


async def _plan_limit(name: str) -> Optional[int]:
    try:
        from app.services import plan_rules

        return await plan_rules.limit(name)
    except Exception:
        return None


async def check(plugin: str, message: str = "") -> None:
    """Before an assistant message: 429 when it is over a limit. The burst limit always applies; the daily ceilings only when enforced."""
    org, who = _who()
    if await _over_minute(f"{plugin}:{org}", AE.PER_MINUTE) or (who and await _over_minute(f"{plugin}:{org}:{who}", PER_MINUTE_USER)):
        raise HTTPException(status_code=429, detail=AE.SLOW_DOWN)
    over = await _over_day(org, who)
    if over:
        logger.warning("assistant over its daily %s (org %s, person %s)%s", over, org, who or "-", "" if enforce_daily() else " [log only]")
        flag_later(plugin, "limit", f"{over}: {message}")
        if enforce_daily():
            raise HTTPException(status_code=429, detail=DAY_LIMIT_MESSAGE)


async def _over_day(org: str, who: str) -> str:
    day = _day()
    org_msgs = (await _plan_limit("assistant_day")) or DAY_MESSAGES_ORG
    user_msgs = (await _plan_limit("assistant_day_user")) or DAY_MESSAGES_USER
    if await _get(f"ai:day:msg:{org}:{day}") >= org_msgs:
        return "company message limit"
    if who and await _get(f"ai:day:msg:{org}:{who}:{day}") >= user_msgs:
        return "personal message limit"
    if await _get(f"ai:day:tok:{org}:{day}") >= DAY_TOKENS_ORG:
        return "company token limit"
    if who and await _get(f"ai:day:tok:{org}:{who}:{day}") >= DAY_TOKENS_USER:
        return "personal token limit"
    return ""


async def count_message() -> None:
    """One more assistant message today for this company and person."""
    org, who = _who()
    day = _day()
    await _incr(f"ai:day:msg:{org}:{day}", 1, 2 * 86400)
    if who:
        await _incr(f"ai:day:msg:{org}:{who}:{day}", 1, 2 * 86400)


async def add_tokens(tokens: int) -> None:
    """Every AI call's tokens count towards today's ceilings for its company and person (called by llm_gateway)."""
    if tokens <= 0:
        return
    org, who = _who()
    day = _day()
    await _incr(f"ai:day:tok:{org}:{day}", tokens, 2 * 86400)
    if who:
        await _incr(f"ai:day:tok:{org}:{who}:{day}", tokens, 2 * 86400)


def flag_later(plugin: str, kind: str, message: str) -> None:
    """Record a held-back message for staff, in the background: it never slows or breaks the reply."""
    import asyncio

    org, who = _who()

    async def write() -> None:
        try:
            from app.core.tenancy import org_scope
            from app.database import AsyncSessionLocal
            from app.models.models import AssistantFlag

            with org_scope(org):
                async with AsyncSessionLocal() as s:
                    s.add(AssistantFlag(id=f"af_{uuid.uuid4().hex[:12]}", operator_id=who or "", plugin=plugin, kind=kind,
                                        excerpt=" ".join(str(message or "").split())[:200]))
                    await s.commit()
        except Exception as err:
            logger.debug(f"[assistant_limits] flag not saved: {err}")

    if not _flags_on:
        return
    try:
        task = asyncio.get_running_loop().create_task(write())
        _pending.add(task)
        task.add_done_callback(_pending.discard)
    except RuntimeError:
        pass


_pending: set = set()
_flags_on = True  # tests switch this off (tests/conftest.py), like the background usage records
