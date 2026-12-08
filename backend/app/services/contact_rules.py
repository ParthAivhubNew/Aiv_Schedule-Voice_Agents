"""Who an advisor may contact, and how: one rule for the four channels (visit, post, call, email) of one business.

Pure: no database and no network. services/territory.py gathers the facts (the business's type, the phone and email we may use, the TPS/CTPS
result, the do-not-contact entries, the permissions people recorded) and this module decides. The My territory page, its tile counts and every
action on a business read this one answer, so a screen never decides a rule on its own.

The rules (My territory build note, 1 Dec 2026), checked in this order: do not contact -> missing number or email -> TPS/CTPS -> business type ->
permission.

  Visit, Post   allowed unless the business asked not to be contacted.
  Call          a limited company or LLP: allowed unless the number is on CTPS.
                a sole trader or partnership: allowed unless the number is on TPS (or CTPS); a call permission they gave overrides that.
                A number with no TPS/CTPS result from the last 14 days is not shown to call: "Check TPS/CTPS first".
                A number only Google gave is never stored or shown from our copy: it is read live from Google when the advisor opens the business.
  Email         a limited company or LLP: allowed (campaign emails carry an unsubscribe link).
                a sole trader or partnership: only with a recorded email permission; otherwise "ask first".
                Someone who withdrew permission or unsubscribed is never emailed, whatever the type.
An unknown business type follows the sole-trader rules (the stricter ones). Email permission is never call permission: they are separate records.
"""
from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Optional

from app.services.send_readiness import pecr_corporate

YES, ASK, NO, GOOGLE = "yes", "ask", "no", "google"
CHANNELS = ("visit", "post", "call", "email")

# Reasons, word for word as the build note gives them where it gives one.
DNC = "Asked not to be contacted"
NO_PHONE = "No phone number yet"
NO_EMAIL = "No email address yet"
NO_ADDRESS = "No address yet"
ON_CTPS = "Number is on CTPS"
ON_TPS = "Number is on TPS"
CHECK_TPS = "Check TPS/CTPS first"
GOOGLE_NUMBER = "Google lists a number: open the business to see it live"
UNSUBSCRIBED = "Unsubscribed from email"
WITHDREW_EMAIL = "Withdrew email permission"
CALL_PERMISSION = "They gave permission to call"
EMAIL_PERMISSION = "They gave permission to email"
SOFT_OPT_IN = "Soft opt-in: an existing or past customer, or they asked about a similar service"
CORPORATE_EMAIL = "A company: emails carry an unsubscribe link"
CORPORATE_CALL = "A company, and the number is not on CTPS"
PERSON_CALL = "Not on TPS"
OK_VISIT = "No objection recorded"

ASK_FIRST = {"sole_trader": "Sole trader: ask permission first", "partnership": "Partnership: ask permission first",
             "unknown": "Type not known: ask permission first"}

# A stable code for every reason, so the stored contact_status row says why without keeping the sentence. decide() keeps returning the words.
REASON_CODES = {DNC: "dnc", NO_PHONE: "no_phone", NO_EMAIL: "no_email", NO_ADDRESS: "no_address", ON_CTPS: "on_ctps", ON_TPS: "on_tps",
                CHECK_TPS: "check_tps", GOOGLE_NUMBER: "google_number", UNSUBSCRIBED: "unsubscribed", WITHDREW_EMAIL: "withdrew_email",
                CALL_PERMISSION: "call_permission", EMAIL_PERMISSION: "email_permission", SOFT_OPT_IN: "soft_opt_in",
                CORPORATE_EMAIL: "corporate_email", CORPORATE_CALL: "corporate_call", PERSON_CALL: "person_call", OK_VISIT: "ok_visit"}
REASON_CODES.update({text: f"ask_first_{kind}" for kind, text in ASK_FIRST.items()})
REASON_WORDS = {code: text for text, code in REASON_CODES.items()}


def reason_code(reason: str) -> str:
    return REASON_CODES.get(reason, "")


def reason_words(code: str) -> str:
    return REASON_WORDS.get(code, "")


def channels_from_codes(states: Dict[str, str], codes: Dict[str, str], corporate: bool) -> Dict[str, Dict[str, Any]]:
    """The decide() shape rebuilt from a stored row: {channel: {state, reason, [action]}}. The action follows from the state and the code."""
    out: Dict[str, Dict[str, Any]] = {}
    for ch in CHANNELS:
        state, code = states.get(ch) or NO, codes.get(ch) or ""
        one: Dict[str, Any] = _one(state, reason_words(code))
        if code == "check_tps":
            one["action"] = "check_tps"
        elif state == GOOGLE:
            one["action"] = "google"
        elif ch == "email" and (state == ASK or (code == "no_email" and not corporate)):
            one["action"] = "record_permission"
        out[ch] = one
    return out


KIND_LABELS = {"company": "Limited company", "llp": "LLP", "partnership": "Partnership", "sole_trader": "Sole trader", "unknown": "Type not known"}

_COMPANY_WORDS = ("limited company", "limited by guarantee", "ltd by guar", "lbg", "public limited", "unlimited company", "community interest",
                  "royal charter", "charitable incorporated", "registered society", "industrial and provident", "economic interest",
                  "overseas", "other company type")  # a registered charity with no company number may be trustees: sole-trader rules


def business_type(category: Any, registration_number: Any = "") -> Dict[str, Any]:
    """{kind, label, corporate} from the register's company type and number. corporate decides the rules (a PECR corporate subscriber);
    kind and label are what the page shows. An ICO registration with no company type is a sole trader; anything else without a type is
    unknown and gets the sole-trader rules."""
    cat = str(category or "").strip()
    low = cat.lower()
    number = str(registration_number or "").strip().upper()
    if "limited liability partnership" in low:
        return {"kind": "llp", "label": KIND_LABELS["llp"], "corporate": True}
    if "partnership" in low:
        corporate = pecr_corporate(cat, number)  # a Scottish partnership is a legal person; an English one is not
        return {"kind": "company" if corporate else "partnership", "label": KIND_LABELS["partnership"], "corporate": corporate}
    if cat:
        corporate = pecr_corporate(cat, number) or any(w in low for w in _COMPANY_WORDS)
        if corporate:
            return {"kind": "company", "label": KIND_LABELS["company"], "corporate": True}
        return {"kind": "unknown", "label": KIND_LABELS["unknown"], "corporate": False}
    if number.startswith("ICO-") or number.startswith("ICO"):
        return {"kind": "sole_trader", "label": KIND_LABELS["sole_trader"], "corporate": False}
    return {"kind": "unknown", "label": KIND_LABELS["unknown"], "corporate": False}


def latest_permissions(rows: Iterable[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """{channel: the newest record} from permission rows ({channel, granted, at, ...}). A withdrawal is a newer row with granted False, so the
    newest row is the answer; older rows stay as the history."""
    out: Dict[str, Dict[str, Any]] = {}
    for r in rows or []:
        ch = str(r.get("channel") or "")
        if ch not in ("email", "call"):
            continue
        cur = out.get(ch)
        if cur is None or str(r.get("at") or "") >= str(cur.get("at") or ""):
            out[ch] = r
    return out


def _one(state: str, reason: str, **extra: Any) -> Dict[str, Any]:
    return {"state": state, "reason": reason, **extra}


def decide(facts: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """{visit, post, call, email: {state, reason, [action]}} for one business. state is yes / ask / no, or google for a call whose only number is
    Google's (it is fetched live, then decided with call_with_number). facts:

      kind, corporate      from business_type
      address              bool: an address or postcode to visit or write to
      dnc                  the channels a do-not-contact entry covers for this business (set; "all" covers every channel)
      phone                the number we may use (never a Google value), "" if none
      google_phone         True when only Google lists a number
      tps                  {"status": clear|listed|unknown, "ctps": bool, "fresh": bool} for `phone`
      email                the address we may use (never a Google or Apollo value), "" if none
      email_blocked        True when the address unsubscribed or is on a suppression list
      permissions          latest_permissions(...) output
    """
    dnc = set(facts.get("dnc") or ())
    blocked = lambda ch: "all" in dnc or ch in dnc  # noqa: E731
    out: Dict[str, Dict[str, Any]] = {}
    for ch in ("visit", "post"):
        if blocked(ch):
            out[ch] = _one(NO, DNC)
        elif not facts.get("address"):
            out[ch] = _one(NO, NO_ADDRESS)
        else:
            out[ch] = _one(YES, OK_VISIT)
    out["call"] = _call(facts, blocked("call"))
    out["email"] = _email(facts, blocked("email"))
    return out


def _call(facts: Dict[str, Any], dnc: bool) -> Dict[str, Any]:
    if dnc:
        return _one(NO, DNC)
    if not facts.get("phone"):
        if facts.get("google_phone"):
            return _one(GOOGLE, GOOGLE_NUMBER, action="google")
        return _one(NO, NO_PHONE)
    return call_with_number(facts, facts.get("tps") or {})


def call_with_number(facts: Dict[str, Any], tps: Dict[str, Any]) -> Dict[str, Any]:
    """The call answer for a number we hold or one just read live from Google: the TPS/CTPS step, then the type, then permission."""
    perms = facts.get("permissions") or {}
    call_ok = bool((perms.get("call") or {}).get("granted"))
    if not tps.get("fresh"):
        return _one(NO, CHECK_TPS, action="check_tps")
    on_tps = str(tps.get("status") or "") == "listed"
    on_ctps = bool(tps.get("ctps"))
    if facts.get("corporate"):
        if on_ctps:
            return _one(NO, ON_CTPS)
        return _one(YES, CORPORATE_CALL)
    if on_tps or on_ctps:
        if call_ok:
            return _one(YES, CALL_PERMISSION)
        return _one(NO, ON_TPS if on_tps else ON_CTPS)
    return _one(YES, CALL_PERMISSION if call_ok else PERSON_CALL)


def _email(facts: Dict[str, Any], dnc: bool) -> Dict[str, Any]:
    if dnc:
        return _one(NO, DNC)
    if not facts.get("email"):
        if facts.get("corporate"):
            return _one(NO, NO_EMAIL)
        return _one(NO, NO_EMAIL, action="record_permission")  # a sole trader may give their address with their permission (plan 17, C5)
    last = (facts.get("permissions") or {}).get("email")
    if last is not None and not last.get("granted"):
        return _one(NO, WITHDREW_EMAIL)  # before the suppression list: a withdrawal also puts the address there, and this says why
    if facts.get("email_blocked"):
        return _one(NO, UNSUBSCRIBED)
    if facts.get("corporate"):
        return _one(YES, CORPORATE_EMAIL)
    if last is not None and last.get("granted"):
        return _one(YES, SOFT_OPT_IN if last.get("method") == "soft_opt_in" else EMAIL_PERMISSION)
    return _one(ASK, ASK_FIRST.get(str(facts.get("kind") or ""), ASK_FIRST["unknown"]), action="record_permission")


# -- what the list shows ------------------------------------------------------------------------------------------------
TILES = ("all", "call", "email", "visit")


def tile_of(channels: Dict[str, Dict[str, Any]]) -> List[str]:
    """The tiles a business counts in. "Visit or post first": neither a call nor an email is allowed now, but a visit or a letter is."""
    out = ["all"]
    call_ok = channels["call"]["state"] == YES
    email_ok = channels["email"]["state"] == YES
    if call_ok:
        out.append("call")
    if email_ok:
        out.append("email")
    if not call_ok and not email_ok and (channels["visit"]["state"] == YES or channels["post"]["state"] == YES):
        out.append("visit")
    return out


def blocked_line(channels: Dict[str, Dict[str, Any]]) -> str:
    """One line for the row: the reason behind each of call and email that is not plainly allowed, so both show ("Call: No phone number yet
    · Email: No email address yet"). Visit and post only when call and email are both fine."""
    if all(channels[c]["reason"] == DNC for c in CHANNELS):
        return DNC
    for group in (("call", "email"), ("visit", "post")):
        lines = [f"{ch.capitalize()}: {channels[ch]['reason']}" for ch in group if channels[ch]["state"] != YES]
        if lines:
            return " · ".join(lines)
    return ""


def is_dnc(channels: Dict[str, Dict[str, Any]]) -> bool:
    return all(channels[c]["state"] == NO and channels[c]["reason"] == DNC for c in CHANNELS)


_WORDS = re.compile(r"\s+")


def clean_wording(text: Any, limit: int = 1000) -> str:
    """The words the person agreed to, kept as typed (spaces tidied, length capped)."""
    return _WORDS.sub(" ", str(text or "")).strip()[:limit]


DEFAULT_WORDING = {
    "email": "I'm happy for {org} to email me about membership, events and offers.",
    "call": "I'm happy for {org} to phone me about membership.",
}
WORDING_VERSION = "territory-v1"
METHODS = ("visit", "call", "form", "soft_opt_in")
# The soft opt-in (PECR reg. 22(3)): a sole trader or partnership may be emailed without separate consent when they are an existing or lapsed
# customer, or enquired about a similar service, as long as every message offers an opt-out. Email only; recorded with its basis and date.
SOFT_BASES = {"existing_customer": "Existing customer", "lapsed_customer": "Past (lapsed) customer", "similar_enquiry": "Asked about a similar service"}


def default_wording(channel: str, org_name: str = "") -> str:
    return DEFAULT_WORDING.get(channel, "").format(org=org_name or "us")


def permission_view(row: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not row:
        return None
    return {k: row.get(k) for k in ("id", "channel", "granted", "method", "wording", "wording_version", "person_name", "by_name", "at", "email", "basis",
                                     "basis_on")}
