"""Which page is the company's: one decision from the results of BOTH search engines.

Each engine scores how well a result answers the search words (Tavily `score`, DeepSeek `rerank_score` from 0 to 3). That is relevance, not identity,
so it is never enough alone: a page is accepted automatically only when an engine rates it high AND its address and title fit the company's name
(`name_score`, 0-100, from the finder's own scorer) AND no other organisation's page is also strong. Several pages of one organisation (the page
and its "-ltd" twin) count as one. Anything else is a question for the person, with the reasons shown. Checked on a sample in
tests/test_page_match.py; the limits are in the module comment of the finder (linkedin_lookup)."""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import unquote

from app.services import guardrail as G

TAVILY_HIGH = 0.6  # Tavily `score` at or above this: the engine itself rates the page as a close answer
DEEPSEEK_HIGH = 1.0  # DeepSeek `rerank_score` (0-3): above 1.5 is DeepSeek's own "high quality"; 1.0 keeps the page in play
NAME_FLOOR = 70  # the name must also fit: engine relevance alone picks lookalikes
_TAIL = re.compile(r"(ltd|limited|plc|uk|official|company|co)$")


def canon(url: str) -> str:
    return unquote(str(url or "")).rstrip("/").lower()


def org_key(url: str) -> str:
    """The page's organisation: its last address part with the legal ending removed (acme-ltd and acme are one)."""
    slug = G.squash(canon(url).rsplit("/", 1)[-1])
    while True:
        cut = _TAIL.sub("", slug)
        if cut == slug or len(cut) < 4:
            return slug
        slug = cut


def engine_high(row: Dict[str, Any]) -> bool:
    eng = row.get("engine")
    if eng == "deepseek":
        return float(row.get("rerank_score") or 0) >= DEEPSEEK_HIGH
    return float(row.get("score") or 0) >= TAVILY_HIGH


def merge(per_engine: Dict[str, List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    """Candidates from every engine as one list. `per_engine` is {engine: [linkedin_lookup candidates]} (each has value, score and _row)."""
    by: Dict[str, Dict[str, Any]] = {}
    for engine, cands in per_engine.items():
        for c in cands:
            row = {**(c.get("_row") or {}), "engine": engine}
            m = by.setdefault(canon(c["value"]), {"value": c["value"], "name_score": 0, "engines": set(), "high": set(), "rows": []})
            m["name_score"] = max(m["name_score"], int(c.get("score") or 0))
            m["engines"].add(engine)
            if engine_high(row):
                m["high"].add(engine)
            m["rows"].append(row)
    for m in by.values():
        m["strong"] = bool(m["high"]) and m["name_score"] >= NAME_FLOOR
        m["org"] = org_key(m["value"])
    return sorted(by.values(), key=lambda m: (-int(m["strong"]), -len(m["high"]), -m["name_score"]))


def reasons_of(m: Dict[str, Any], name: str) -> List[str]:
    out: List[str] = []
    if len(m["engines"] - {"apollo"}) > 1:
        out.append("Both searches found it")
    if "apollo" in m["engines"]:
        out.append("A business data record lists it")
    if m["high"]:
        out.append("The search rates it a close answer")
    if G.squash(name) and m["org"] and (m["org"] == G.squash(name) or m["org"] == G.squash(re.sub(r"\b(ltd|limited|plc)\b", "", name, flags=re.I))):
        out.append("Its address is the company's name")
    elif m["name_score"] >= NAME_FLOOR:
        out.append("The name matches")
    return out


def decide(per_engine: Dict[str, List[Dict[str, Any]]], name: str = "") -> Tuple[Optional[str], List[Dict[str, Any]]]:
    """(the page to use or None, the choices to show). The page is used only when exactly one organisation has a strong page."""
    merged = merge(per_engine)
    strong_orgs = {m["org"] for m in merged if m["strong"]}
    winner = None
    if len(strong_orgs) == 1:
        winner = next(m["value"] for m in merged if m["strong"])  # merge() puts the most-agreed page first
    options = [{"value": m["value"], "name_score": m["name_score"], "strong": m["strong"], "engines": sorted(m["engines"]), "reasons": reasons_of(m, name),
                "title": str(m["rows"][0].get("title") or "")[:140], "note": str(m["rows"][0].get("snippet") or m["rows"][0].get("summary") or "")[:160]}
               for m in merged[:3] if m["name_score"] >= 20]
    return winner, options
