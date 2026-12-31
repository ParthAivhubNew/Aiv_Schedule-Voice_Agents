"""A company's phone, email and website as every screen shows them: the Find Leads grid, the company panel and the dialler read
this one rule, so a value can't show in one place and be missing in another.

The rule, in order:
1. What your saved copy of the company holds (typed by you, from your file, or saved by Enrich), with where it came from.
2. Otherwise the company record's own value (a register, a dataset, a checked web lookup), as the card already carries it.

What a web search *found* but did not save (`research.phones`, `research.emails`) is never shown as the company's phone or email,
never called and never emailed: it was not saved because Enrich could not tell which answer was right (an open pick), or the person
removed it. When there is an open pick, `picks` says how many answers are waiting to be chosen from.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional

FIELDS = ("phone", "email", "website")

# What the company panel needs from a saved company's check, so "where these details come from and what was checked" reads the
# same on a search row as on the saved company. The rest of the check (findings, fixes) stays on the saved company.
_CHECK_KEYS = ("checked_at", "stages", "verdict", "reasons", "source", "pending_registry", "website", "email", "phone", "listing")


def saved_values(acc: Any) -> Dict[str, str]:
    """The phone, email and website on the saved company itself. Nothing from its research dossier."""
    if acc is None:
        return {}
    out = {}
    for field in FIELDS:
        value = str(getattr(acc, field, "") or "").strip()
        if value:
            out[field] = value
    return out


def open_picks(acc: Any) -> Dict[str, int]:
    """{field: how many answers wait to be chosen from} for each phone or email Enrich could not decide on."""
    if acc is None:
        return {}
    from app.services import check_picks

    return {field: len(rows) for field, rows in check_picks.options_for(acc).items()}


def check_summary(acc: Any) -> Optional[Dict[str, Any]]:
    v = getattr(acc, "verification", None) if acc is not None else None
    if not isinstance(v, dict) or not v:
        return None
    return {k: v[k] for k in _CHECK_KEYS if k in v}


def overlay(card: Dict[str, Any], acc: Any) -> Dict[str, Any]:
    """The card with your saved copy's phone, email and website on top (rule 1), each one's source in `field_sources`, the fields
    taken from your saved copy in `held`, open picks in `picks`, and the saved company's check in `verification`."""
    if acc is None:
        return card
    have = saved_values(acc)
    held = [k for k in FIELDS if have.get(k)]
    sources = dict(card.get("field_sources") or {})
    saved_sources = getattr(acc, "field_sources", None) or {}
    for k in held:
        src = str(saved_sources.get(k) or "")
        if src:
            sources[k] = src
        else:
            sources.pop(k, None)  # the record's source would be wrong for a value that came from your saved copy
    out = {**card, **{k: have[k] for k in held}, "held": held, "field_sources": sources,
           "closed": {k: v for k, v in (card.get("closed") or {}).items() if k not in held}}
    picks = {k: n for k, n in open_picks(acc).items() if k not in held}
    if picks:
        from app.services import check_picks

        out["picks"] = picks
        out["pick_options"] = {k: v for k, v in check_picks.options_for(acc).items() if k in picks}
    check = check_summary(acc)
    if check and not card.get("verification"):
        out["verification"] = check
    if getattr(acc, "researched_at", None) and not card.get("researched_at"):
        out["researched_at"] = acc.researched_at.isoformat() + "Z"
    return out


def overlay_all(cards: Iterable[Dict[str, Any]], accounts: Iterable[Any]) -> List[Dict[str, Any]]:
    """overlay() for a page of cards. Several saved copies of one company: the one that holds the most wins, then the newest."""
    best: Dict[str, Any] = {}
    for a in accounts:
        rid = getattr(a, "business_record_id", None)
        if not rid:
            continue
        cur = best.get(rid)
        if cur is None or _rank(a) > _rank(cur):
            best[rid] = a
    return [overlay(c, best.get(c.get("id"))) if c.get("id") else c for c in cards]


def best_copy(accounts: Iterable[Any]) -> Any:
    """The saved copy every screen reads when one company was saved more than once."""
    return max(accounts, key=_rank, default=None)


def _rank(acc: Any):
    stamp = getattr(acc, "updated_at", None)
    return (len(saved_values(acc)), stamp.isoformat() if stamp else "")
