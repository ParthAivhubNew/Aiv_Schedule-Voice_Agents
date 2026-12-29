"""Picks: when a company check finds several phones or emails and cannot tell which is right, it keeps the
options for the person to choose from instead of guessing.

A pick lives in the company's check result (`verification.fixes`, kind "pick") beside the other fixes. Nothing
is saved on the company until the person chooses; skipping leaves it open. Nothing here overwrites a value the
person already saved.
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional, Tuple

from app.services import page_identity
from app.services.check_fixes import set_field

FIELDS: Dict[str, str] = {"phone": "phones", "email": "emails"}  # company field -> key in the research result
MAX_OPTIONS = 5
SOURCE = "Web search"

# Mailboxes that are not a person. The frontend keeps the same words in plugins/leadgen/inboxes.js (a test checks they match).
# General inboxes reach someone who can buy or pass the message on; role inboxes reach a department that will not.
GENERAL_INBOXES = frozenset({
    "sales", "info", "hello", "contact", "contactus", "enquiries", "enquiry", "office", "mail", "team", "general",
    "bookings", "orders", "reception", "marketing", "newbusiness", "hi",
})
ROLE_INBOXES = frozenset({
    "support", "help", "helpdesk", "service", "customerservice", "customerservices", "customercare", "care",
    "ir", "investor", "investors", "investorrelations", "press", "media", "pr", "news", "newsroom",
    "accounts", "accountspayable", "billing", "invoices", "invoice", "finance", "payments",
    "admin", "administrator", "noreply", "donotreply", "postmaster", "webmaster", "hostmaster", "abuse",
    "security", "privacy", "dpo", "gdpr", "dataprotection", "legal", "compliance",
    "hr", "jobs", "careers", "recruitment", "complaints", "returns", "feedback", "notifications", "alerts",
})


def inbox_kind(email: str) -> str:
    """"person", "general" or "role" for an email address, by its part before the @."""
    local = (email or "").strip().lower().split("@")[0]
    whole = re.sub(r"[^a-z]", "", local)  # no-reply, customer.service -> noreply, customerservice
    first = re.split(r"[._+-]", local)[0]  # support.uk, info-leeds -> support, info
    for word in (whole, first):
        if word in ROLE_INBOXES:
            return "role"
        if word in GENERAL_INBOXES:
            return "general"
    return "person"


_TIER = {"person": 0, "general": 1, "role": 2}


def rank(field: str, values: List[str]) -> List[str]:
    """Best first. Emails: a named person, then sales@/info@-style inboxes, then support@, ir@ and the like.
    Phones: a UK number (+44 or 0) before any foreign one, as every company here is UK-registered; a foreign number is only ever "also found".
    The sort is stable, so ties keep the search's order too."""
    if field != "email":
        from app.services.company_contacts import is_uk_phone

        return sorted(values, key=lambda v: 0 if is_uk_phone(v) else 1)
    return sorted(values, key=lambda v: _TIER[inbox_kind(v)])


def _key(field: str, value: str) -> str:
    return re.sub(r"\D", "", value) if field == "phone" else value.strip().lower()


def candidates(research: Optional[Dict[str, Any]], field: str) -> List[str]:
    """The distinct values the web search found for a field, best first."""
    out: List[str] = []
    seen: set = set()
    for raw in (research or {}).get(FIELDS[field]) or []:
        v = str(raw.get("value") if isinstance(raw, dict) else raw or "").strip()
        k = _key(field, v)
        if v and k and k not in seen:
            seen.add(k)
            out.append(v)
    return rank(field, out)[:MAX_OPTIONS]


def add_picks(acc: Any, before: Dict[str, str], result: Dict[str, Any]) -> int:
    """After a web search: for each field that was blank and now has two or more candidates, undo the guess the search
    filled in, and add a pick to the check result. Returns how many picks were added."""
    added = 0
    for field in FIELDS:
        cands = candidates(getattr(acc, "research", None), field)
        if (before.get(field) or "").strip() or len(cands) < 2:
            continue
        setattr(acc, field, "")
        if field in (getattr(acc, "field_sources", None) or {}):  # the guess is gone, so is the note of where it came from
            acc.field_sources = {k: v for k, v in acc.field_sources.items() if k != field}
        research = dict(acc.research or {})
        research["filled"] = [f for f in research.get("filled") or [] if f.get("field") != field]
        acc.research = research
        fixes = [f for f in result.setdefault("fixes", []) if not (f.get("kind") == "pick" and f.get("field") == field)]
        fixes.append({"kind": "pick", "field": field, "options": [{"value": c, "source": SOURCE, "sources": ((getattr(acc, "research", None) or {}).get("found_on") or {}).get(c, [])} for c in cands], "applied": False})
        result["fixes"] = fixes
        added += 1
    return added


def open_picks(acc: Any) -> List[Dict[str, Any]]:
    """The questions still waiting, each with the options worth offering (best first, a doubtful one last with its reason).
    Options from research that was never checked against the company lose every email that isn't at the company's own domain."""
    from app.services.page_identity import proven, usable_email

    research = getattr(acc, "research", None)
    checked = not research or proven(research)
    out = []
    for f in (getattr(acc, "verification", None) or {}).get("fixes") or []:
        if f.get("kind") != "pick" or f.get("applied"):
            continue
        field, rows = f.get("field", ""), []
        for o in ranked_options(f):
            why = mismatch(acc, field, o["value"])
            if field == "email" and (not usable_email(o["value"]) or (why and not checked)):
                continue
            if field == "phone" and not checked:
                why = "Found before we checked whose page it was on"
            rows.append({**o, "reasons": [why] if why else []})
        if rows:
            out.append({**f, "options": sorted(rows, key=lambda r: bool(r["reasons"]))})
    return out


class PickError(ValueError):
    """Something the person can fix, in plain words."""


def _update(acc: Any, field: str, change: Dict[str, Any]) -> Dict[str, Any]:
    ver = dict(acc.verification or {})
    fixes = [dict(f) for f in ver.get("fixes") or []]
    for f in fixes:
        if f.get("kind") == "pick" and f.get("field") == field and not f.get("applied"):
            f.update(change)
            ver["fixes"] = fixes
            acc.verification = ver  # a new dict, so the change is saved
            return f
    raise PickError("That one was already chosen.")


def choose(acc: Any, field: str, value: str) -> str:
    """Save the chosen value on the company. It must be one of the options that were shown."""
    pick = next((f for f in open_picks(acc) if f.get("field") == field), None)
    if pick is None:
        done = next((f for f in ((acc.verification or {}).get("fixes") or []) if f.get("kind") == "pick" and f.get("field") == field and f.get("applied")), None)
        raise PickError(f"That was already chosen: {done.get('chosen')}." if done and done.get("chosen") else "There is nothing to choose here any more.")
    shown = [o["value"] for o in pick.get("options") or []]
    value = (value or "").strip()
    if value not in shown:
        raise PickError("That isn't one of the options that were shown.")
    set_field(acc, field, value, pick.get("source") or "user")
    _update(acc, field, {"applied": True, "chosen": value, "chosen_at": datetime.utcnow().isoformat() + "Z"})
    return value


def skip(acc: Any, field: str) -> None:
    """Leave it for later. It stays open and nothing is saved."""
    _update(acc, field, {"skipped_at": datetime.utcnow().isoformat() + "Z"})


def none_of_these(acc: Any, field: str) -> None:
    """The person looked and none is theirs: the question is closed and nothing is saved."""
    _update(acc, field, {"applied": True, "chosen": "", "none_right": True, "chosen_at": datetime.utcnow().isoformat() + "Z"})


def mismatch(acc: Any, field: str, value: str) -> str:
    """Why an email option deserves a second look: its domain is neither the company's website nor like its name."""
    from app.services.enrichment_service import _FREE_MAIL
    from app.services.guardrail import registered_domain

    domain = registered_domain(value.rpartition("@")[2]) if field == "email" else ""
    if not domain or domain in _FREE_MAIL or page_identity.domain_fits(domain, getattr(acc, "name", "") or ""):
        return ""
    site = getattr(acc, "website", "") or getattr(acc, "domain", "") or ""
    return "" if site and registered_domain(site) == domain else "Its domain doesn't match the company's name"


def options_for(acc: Any) -> Dict[str, List[Dict[str, Any]]]:
    """{field: [{value, sources, reasons, account_id}]} for every open pick, best first: what each screen shows to choose from."""
    return {p["field"]: [{"value": o["value"], "sources": o.get("sources") or [], "reasons": o["reasons"], "account_id": getattr(acc, "id", "")} for o in p["options"]]
            for p in open_picks(acc) if p.get("field") in FIELDS}


def shown_check(acc: Any) -> Optional[Dict[str, Any]]:
    """The company's check as screens get it: an open question carries only the options worth offering."""
    ver = getattr(acc, "verification", None)
    if not ver or not ver.get("fixes"):
        return ver or None
    waiting = {p.get("field"): p for p in open_picks(acc)}
    fixes = [waiting.get(f.get("field")) if f.get("kind") == "pick" and not f.get("applied") else f for f in ver["fixes"]]
    return {**ver, "fixes": [f for f in fixes if f]}


def ranked_options(pick: Dict[str, Any]) -> List[Dict[str, Any]]:
    # Picks saved before ranking existed hold the search's order, so they are ranked again when read.
    opts = [o for o in pick.get("options") or [] if o.get("value")]
    order = rank(pick.get("field", ""), [o["value"] for o in opts])
    return sorted(opts, key=lambda o: order.index(o["value"]))


def choose_best(acc: Any) -> List[Tuple[str, str]]:
    """Accept the best guess for every open pick on this company, never a doubtful one. Returns (field, value) for each one saved."""
    done = []
    for p in open_picks(acc):
        opts = p["options"]
        if not opts[0]["reasons"]:
            done.append((p["field"], choose(acc, p["field"], opts[0]["value"])))
    return done


def as_cards(rows: Iterable[Any]) -> List[Dict[str, Any]]:
    out = []
    for acc in rows:
        for p in open_picks(acc):
            out.append({"account_id": acc.id, "name": acc.name, "region": acc.region or "", "field": p["field"],
                        "options": p["options"], "skipped": bool(p.get("skipped_at")),
                        "job_id": (acc.verification or {}).get("job_id") or ""})
    return out
