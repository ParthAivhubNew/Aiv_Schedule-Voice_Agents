import math
from typing import Dict, Any, List, Optional

PECR_RULES = {
    "weekday_start": "08:00",
    "weekday_end": "21:00",
    "weekend_start": "09:00",
    "weekend_end": "18:00",
}

CALL_HOUR_POLICIES = {
    "respectful": {
        "id": "respectful",
        "label": "Shorter, respectful hours",
        "weekday_start": "09:00",
        "weekday_end": "17:30",
    },
    "pecr_max": {
        "id": "pecr_max",
        "label": "Full PECR legal window",
        "weekday_start": "08:00",
        "weekday_end": "21:00",
    },
}

AVG_CALL_MINUTES = 3.0

def time_to_minutes(hhmm: str) -> int:
    try:
        parts = str(hhmm).strip().split(":")
        return int(parts[0]) * 60 + int(parts[1])
    except Exception:
        return 0

def minutes_to_time(mins: int) -> str:
    m = max(0, min(24 * 60 - 1, int(mins)))
    h = m // 60
    rem = m % 60
    return f"{h:02d}:{rem:02d}"

def is_in_lunch(hhmm: str, lunch_start: str = "12:00", lunch_end: str = "13:00") -> bool:
    m = time_to_minutes(hhmm)
    return time_to_minutes(lunch_start) <= m < time_to_minutes(lunch_end)

def lunch_overlap_minutes(
    window_start: str,
    window_end: str,
    lunch_start: str = "12:00",
    lunch_end: str = "13:00"
) -> int:
    ws = time_to_minutes(window_start)
    we = time_to_minutes(window_end)
    ls = time_to_minutes(lunch_start)
    le = time_to_minutes(lunch_end)
    overlap_start = max(ws, ls)
    overlap_end = min(we, le)
    return max(0, overlap_end - overlap_start)

def compute_queue_estimate(
    total_companies: int,
    concurrency: int = 5,
    window_start: str = "09:00",
    window_end: str = "17:30",
    lunch_start: str = "12:00",
    lunch_end: str = "13:00",
) -> Dict[str, Any]:
    if total_companies <= 0:
        return {
            "total_companies": 0,
            "total_minutes": 0,
            "daily_minutes": 0,
            "days": 0,
            "fits_today": True,
            "finish_time": window_start,
            "finish_label": "now",
        }
    
    total_call_minutes = (total_companies * AVG_CALL_MINUTES) / max(1, concurrency)
    gross_daily_minutes = max(0, time_to_minutes(window_end) - time_to_minutes(window_start))
    lunch_mins = lunch_overlap_minutes(window_start, window_end, lunch_start, lunch_end)
    net_daily_minutes = max(30, gross_daily_minutes - lunch_mins)
    
    fits_today = total_call_minutes <= net_daily_minutes
    days_needed = math.ceil(total_call_minutes / net_daily_minutes)
    
    # Calculate finish time today if it fits
    start_min = time_to_minutes(window_start)
    running_min = start_min + total_call_minutes
    if start_min < time_to_minutes(lunch_start) and running_min >= time_to_minutes(lunch_start):
        running_min += lunch_mins
    
    finish_time = minutes_to_time(int(running_min))
    finish_label = f"Today by {finish_time}" if fits_today else f"{days_needed} working days"
    
    return {
        "total_companies": total_companies,
        "concurrency": concurrency,
        "total_minutes": round(total_call_minutes),
        "daily_minutes": net_daily_minutes,
        "days": days_needed,
        "fits_today": fits_today,
        "finish_time": finish_time,
        "finish_label": finish_label,
    }


# ── Call gate: checked before every outbound dial ───────────────────────────
# UK PECR / Ofcom practice: never call people who opted out, and only at reasonable hours in
# the callee's own time zone. Two hour policies from the Company profile:
#   "respectful" (default): Mon–Fri between weekday_start and weekday_end, not over lunch
#   "legal":                every day 08:00–21:00
# Enforcement mode (env CALL_WINDOW_ENFORCEMENT or app setting "compliance".mode):
#   "block": out-of-hours calls are refused; "warn": they go ahead with a warning; "off".
# Opted-out numbers are always refused, whatever the mode.

import os as _os
from dataclasses import dataclass, field
from datetime import datetime as _dt
from typing import List as _List


@dataclass
class CallGate:
    allowed: bool
    reasons: _List[str] = field(default_factory=list)
    warnings: _List[str] = field(default_factory=list)
    callee_timezone: str = ""
    callee_local_time: str = ""
    flags: _List[str] = field(default_factory=list)  # e.g. "check_tps"
    needs: str = ""  # what would let the call through, e.g. "ai_consent"


def _in_window(local: _dt, policy: str, weekday_start: str, weekday_end: str, lunch_start: str, lunch_end: str) -> tuple:
    hhmm = local.strftime("%H:%M")
    mins = time_to_minutes(hhmm)
    if (policy or "respectful").lower() == "legal":
        if not (time_to_minutes("08:00") <= mins < time_to_minutes("21:00")):
            return False, "outside 08:00–21:00 in the callee's time"
        return True, ""
    if local.weekday() >= 5:
        return False, "weekend in the callee's time (calls are Monday to Friday)"
    if not (time_to_minutes(weekday_start or "09:00") <= mins < time_to_minutes(weekday_end or "17:30")):
        return False, f"outside {weekday_start}–{weekday_end} in the callee's time"
    if is_in_lunch(hhmm, lunch_start or "12:00", lunch_end or "13:00"):
        return False, "lunch time in the callee's time"
    return True, ""




DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def _settings_key() -> str:
    from app.core.tenancy import current_org

    return f"compliance:{current_org()}"


async def load_rules(db) -> dict:
    """This organisation's calling rules document (mode + optional custom schedule)."""
    from sqlalchemy.future import select as _select

    from app.models.models import AppSetting

    try:
        row = (await db.execute(_select(AppSetting).where(AppSetting.id == _settings_key()))).scalars().first()
        if not row:  # before rules were per organisation
            row = (await db.execute(_select(AppSetting).where(AppSetting.id == "compliance"))).scalars().first()
        return dict(row.data or {}) if row else {}
    except Exception:
        return {}


async def save_rules(db, patch: dict) -> dict:
    from sqlalchemy.future import select as _select

    from app.models.models import AppSetting

    row = (await db.execute(_select(AppSetting).where(AppSetting.id == _settings_key()))).scalars().first()
    data = {**(await load_rules(db)), **patch}
    if row:
        row.data = data
    else:
        db.add(AppSetting(id=_settings_key(), data=data))
    return data


def clean_schedule(raw) -> dict:
    """{days: {Monday: {open, start, end}, ...}, lunch: {on, start, end}} with safe values."""
    import re as _re

    def hhmm(v, dflt):
        v = str(v or "").strip()
        return v if _re.match(r"^([01]\d|2[0-3]):[0-5]\d$", v) else dflt

    raw = raw if isinstance(raw, dict) else {}
    days_in = raw.get("days") if isinstance(raw.get("days"), dict) else {}
    days = {}
    for i, name in enumerate(DAY_NAMES):
        d = days_in.get(name) if isinstance(days_in.get(name), dict) else {}
        start = hhmm(d.get("start"), "09:00")
        end = hhmm(d.get("end"), "17:30")
        if time_to_minutes(end) <= time_to_minutes(start):
            end = "17:30" if time_to_minutes(start) < time_to_minutes("17:30") else "23:59"
        # With no days given, Monday–Friday are open; once days are given, a missing day is closed.
        days[name] = {"open": bool(d.get("open", i < 5 and not days_in)), "start": start, "end": end}
    lunch_in = raw.get("lunch") if isinstance(raw.get("lunch"), dict) else {}
    lunch = {"on": bool(lunch_in.get("on", True)), "start": hhmm(lunch_in.get("start"), "12:00"), "end": hhmm(lunch_in.get("end"), "13:00")}
    return {"days": days, "lunch": lunch}


def schedule_from_profile(prof) -> dict:
    """The old single weekday window as a per-day schedule (weekends closed)."""
    start = getattr(prof, "weekday_start", None) or "09:00"
    end = getattr(prof, "weekday_end", None) or "17:30"
    return clean_schedule({
        "days": {n: {"open": i < 5, "start": start, "end": end} for i, n in enumerate(DAY_NAMES)},
        "lunch": {"on": True, "start": getattr(prof, "lunch_start", None) or "12:00", "end": getattr(prof, "lunch_end", None) or "13:00"},
    })


def in_schedule(local: _dt, schedule: dict) -> tuple:
    day = DAY_NAMES[local.weekday()]
    spec = (schedule.get("days") or {}).get(day) or {}
    if not spec.get("open"):
        return False, f"{day} is closed for calls"
    mins = time_to_minutes(local.strftime("%H:%M"))
    if not (time_to_minutes(spec["start"]) <= mins < time_to_minutes(spec["end"])):
        return False, f"outside {spec['start']}–{spec['end']} on {day} in the callee's time"
    lunch = schedule.get("lunch") or {}
    if lunch.get("on") and time_to_minutes(lunch["start"]) <= mins < time_to_minutes(lunch["end"]):
        return False, "lunch time in the callee's time"
    return True, ""


async def enforcement_mode(db) -> str:
    mode = (await load_rules(db)).get("mode") or _os.getenv("CALL_WINDOW_ENFORCEMENT", "warn")
    mode = str(mode).lower().strip()
    return mode if mode in ("block", "warn", "off") else "warn"


async def is_opted_out(db, number: str) -> bool:
    from sqlalchemy.future import select as _select

    from app.models.models import ContactRegistry
    from app.services.timezone_service import normalize_phone

    target = normalize_phone(number)
    if not target:
        return False
    from app.services.connections import block_for

    if await block_for(db, phone=number, channel="call"):  # the one do-not-contact list
        return True
    from app.services.optouts import phone_blocked

    if await phone_blocked(db, number):  # asked to be left out of the shared business data
        return True
    rows = (await db.execute(_select(ContactRegistry).where(ContactRegistry.do_not_call.is_(True)))).scalars().all()
    for r in rows:
        for p in (r.phones or []):
            if normalize_phone(p if isinstance(p, str) else (p or {}).get("number", "")) == target:
                return True
    return False


async def add_do_not_call(db, number: str, name: str = "") -> bool:
    """Put a number on this organisation's do-not-call list (e.g. the person asked on a call).
    Returns False when it was already there. Caller commits."""
    import uuid as _uuid

    from sqlalchemy.future import select as _select

    from app.models.models import ContactRegistry
    from app.services.timezone_service import normalize_phone

    target = normalize_phone(number)
    if not target:
        return False
    if await is_opted_out(db, target):
        return False
    for r in (await db.execute(_select(ContactRegistry))).scalars().all():
        if any(normalize_phone(p if isinstance(p, str) else (p or {}).get("number", "")) == target for p in (r.phones or [])):
            r.do_not_call = True
            r.last_outcome = "do_not_call"
            return True
    db.add(ContactRegistry(id=f"reg_{_uuid.uuid4().hex[:12]}", canonical_name=name or target, phones=[target],
                           do_not_call=True, last_outcome="do_not_call"))
    return True


async def check_call_allowed(db, to_number: str, now_utc: Optional[_dt] = None, *, kind: str = "ai") -> CallGate:
    """Never raises. kind is "ai" (automated or AI-voiced) or "human" (a person dials from the browser phone).
    A failure inside the hours check lets the call through with a warning, so a bug there never stops calling.
    The permission check goes the other way for AI calls: if it cannot be answered the call is refused, because
    an AI call without recorded permission is the one thing that breaks PECR."""
    import zoneinfo

    from sqlalchemy.future import select as _select

    from app.models.models import CompanyProfile
    from app.services.timezone_service import resolve_prospect_timezone

    gate = CallGate(allowed=True)
    from app.core import test_copy

    if test_copy.on() and not test_copy.number_allowed(to_number):
        gate.allowed = False
        gate.reasons.append("This is the test copy: calls go only to the numbers in TEST_COPY_ALLOW_NUMBERS.")
        return gate
    try:
        if await is_opted_out(db, to_number):
            gate.allowed = False
            gate.reasons.append("This number opted out (do not call).")
            return gate
    except Exception as err:
        gate.warnings.append(f"Opt-out list could not be checked: {err}")
    try:  # the organisation's exclusion list holds for calls as it does for searches
        from app.services import org_rules

        if await org_rules.number_excluded(db, to_number):
            gate.allowed = False
            gate.reasons.append("This company is left out by your organisation's exclusion list, so it is not called.")
            return gate
    except Exception as err:
        gate.warnings.append(f"The exclusion list could not be checked: {err}")
    from app.services import call_permission

    try:
        perm = await call_permission.decide(db, to_number, kind, now_utc)
    except Exception as err:
        if kind == "ai":
            gate.allowed = False
            gate.needs = "ai_consent"
            gate.reasons.append("Permission for this call could not be checked, so it was not placed.")
            return gate
        perm = {"allowed": True, "reasons": [], "warnings": [f"TPS could not be checked: {err}"], "flags": ["check_tps"], "needs": ""}
    gate.flags.extend(perm["flags"])
    gate.warnings.extend(perm["warnings"])
    if not perm["allowed"]:
        gate.allowed = False
        gate.needs = perm["needs"]
        gate.reasons.extend(perm["reasons"])
        return gate
    from app.services.credits import can_start, voice_minute_item

    ok, why = await can_start(db, voice_minute_item() if kind == "ai" else "voice_minute")
    if not ok:
        gate.allowed = False
        gate.reasons.append(why)
        return gate
    try:
        mode = await enforcement_mode(db)
        if mode == "off":
            return gate
        prof = (await db.execute(_select(CompanyProfile).limit(1))).scalars().first()
        tz = resolve_prospect_timezone(phone=to_number, host_tz=getattr(prof, "timezone", None))
        now_utc = now_utc or _dt.utcnow()
        local = now_utc.replace(tzinfo=zoneinfo.ZoneInfo("UTC")).astimezone(zoneinfo.ZoneInfo(tz))
        gate.callee_timezone = tz
        gate.callee_local_time = local.strftime("%a %H:%M")
        rules = await load_rules(db)
        policy = (getattr(prof, "call_hours_policy", None) or "respectful").lower()
        if policy == "custom" and rules.get("schedule"):
            ok, why = in_schedule(local, clean_schedule(rules["schedule"]))
        else:
            ok, why = _in_window(
                local, policy,
                getattr(prof, "weekday_start", "09:00"),
                getattr(prof, "weekday_end", "17:30"),
                getattr(prof, "lunch_start", "12:00"),
                getattr(prof, "lunch_end", "13:00"),
            )
        if not ok:
            msg = f"It is {gate.callee_local_time} for this number ({tz}): {why}."
            if mode == "block":
                gate.allowed = False
                gate.reasons.append(msg)
            else:
                gate.warnings.append(msg)
    except Exception as err:
        gate.warnings.append(f"Call hours could not be checked: {err}")
    return gate
