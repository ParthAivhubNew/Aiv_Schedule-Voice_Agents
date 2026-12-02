"""One answer to "may this source be used, and with whose key?".

A source (Google Places, Apollo, web search) can be switched off by the organisation's rules. A key the organisation saved itself is its
own licence and its own account, so it works whatever those rules say, and costs no credits. The platform's key still obeys the rules and
is charged as before. Every screen and every look-up asks this one question, so none offers something that will then be refused.

    a = await access("google")
    a.allowed        # may it be used at all
    a.key_source     # "own" | "platform" | "none"
    a.charge         # True when our credits are charged for a look-up (the platform's key)
    a.words          # what a client reads: "Your own key", "Provided by Outreach" or why it is off
"""
from __future__ import annotations

from dataclasses import dataclass

# rule name (tenant_policy source) -> the word the organisation's own key is saved under (own_keys.KEY_PROVIDERS names, lower case)
OWN_WORD = {"google": "google places", "apollo": "apollo", "search_engines": "tavily"}

OWN = "Your own key"
PLATFORM = "Provided by Outreach"
OFF = "Switched off in your company's rules."
NO_KEY = "No key yet."


@dataclass(frozen=True)
class Access:
    allowed: bool
    key_source: str  # own | platform | none
    charge: bool
    words: str
    restricted: bool = False


async def access(source: str, *, db=None, org_id=None, platform_has_key: bool = True) -> Access:
    """`source` is a tenant_policy source: "google", "apollo" or "search_engines". `platform_has_key` is False when the caller knows
    there is no platform key to fall back on (the status screen does)."""
    from app.services import enrichment_service as E
    from app.services import tenant_policy as TP

    try:
        restricted = not await TP.source_allowed(org_id, source, db)
    except Exception:
        restricted = True  # the rules could not be read: a source is never used on a guess
    word = OWN_WORD.get(source, "")
    mine = bool(word and await E.own_key(word))
    if mine:
        return Access(True, "own", False, OWN, restricted)
    if restricted:
        return Access(False, "none", False, OFF, True)
    if not platform_has_key:
        return Access(False, "none", False, NO_KEY, False)
    return Access(True, "platform", True, PLATFORM, False)


async def allowed(source: str, **kw) -> bool:
    return (await access(source, **kw)).allowed
