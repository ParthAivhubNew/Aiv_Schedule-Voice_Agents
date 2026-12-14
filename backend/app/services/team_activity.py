"""The Regional manager's view of their advisors (plan 17, workstream D).

D2, view only on the server: a regional manager may look at an advisor's territory but never log, contact or change anything there. The path
rule in core/permissions.py already refuses every write under /territory to the Regional manager role (Leads "view"). `write_guard` is the
second check, for the territory write routes: someone who is not an administrator writes only in their own territory, whatever their role
says, so a custom role with Leads "full" can't write for an advisor either. Administrators keep writing (decision D1).
"""
from __future__ import annotations

import zoneinfo
from datetime import date, datetime, time, timedelta
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import and_, distinct, func, select, true

from app.core.permissions import is_regional_manager

VIEW_ONLY = "View only. You can see this advisor's activity and list, but can't log, contact or change anything for them."


class ViewOnly(Exception):
    status = 403
    detail = VIEW_ONLY


def write_guard(ctx: Dict[str, Any], terr: Dict[str, Any]) -> None:
    """Raise ViewOnly unless the caller is writing in their own territory. Nobody else writes in an advisor's territory, administrators and
    regional managers included: they look, and every look is recorded. `terr` is territory.resolve()'s answer: own is True for the caller's own."""
    if terr.get("own"):
        return
    raise ViewOnly()


# -- D3: Team activity ------------------------------------------------------------------------------------------------------------------
# Counts per advisor for a period, from what each advisor logged themselves (business_activities, contact_permissions). A regional manager
# gets the advisors whose manager_id is them; an administrator gets everyone with a territory (postcode districts). Deleted activities are
# left out. The team totals are the sum of the rows.
#
# The outcome, follow-up, flag and deleted columns arrive with workstream C (C1). Until then the model has no such attributes and those
# figures are 0; once C is merged they are read with no change here.

LONDON = zoneinfo.ZoneInfo("Europe/London")
UTC = zoneinfo.ZoneInfo("UTC")

PERIODS = ("this_week", "last_week", "this_month", "custom")
PERIOD_WORDS = {"this_week": "this week", "last_week": "last week", "this_month": "this month", "custom": "for these dates"}
CONTACT_KINDS = ("visit", "call", "letter", "email")  # a note is not a contact; "email" is on older rows
MAX_DAYS = 366
QUIET_DAYS = 7  # no activity for this long: "May need support" (never said of someone set up in the last QUIET_DAYS days)
MANY_OVERDUE = 5  # more follow-ups overdue than this: "May need support"

# The words on the page (D6: FSB approves them before go-live, so they are kept here, in one place).
BANNER = ("View only. You can see each advisor's activity and list, but can't log, contact or change anything for them. "
          "Every view is recorded.")
BADGES = {
    "champion": {"label": "★ Champion {period}", "help": "Top of the team for businesses contacted, or for email permissions captured."},
    "support": {"label": "May need support", "help": f"Low activity for {QUIET_DAYS} days after starting, or more than {MANY_OVERDUE} follow-ups overdue."},
    "new": {"label": "No activity yet", "help": "Nothing logged in this period yet."},
    "on_track": {"label": "On track", "help": "Logging activity, with follow-ups under control."},
}
NOT_ALLOWED = "Team activity is for administrators and regional managers."
NO_OWN_TERRITORY = "My activity shows what you logged in your territory. You don't have a territory yet: ask your administrator to set one up."
NO_ADVISORS = ("No advisors are assigned to you yet. Ask your administrator to make you their regional manager in "
               "Administration → Data access.")
NO_TERRITORIES = "Nobody has a territory yet. Add postcode districts for your advisors in Administration → Data access."
BAD_DATES = "Choose a start and end date, with the start first, no more than a year apart."
BAD_PERIOD = "Choose this week, last week, this month or your own dates."

COUNTS = ("contacted", "visits", "calls", "letters", "email_permissions", "interested", "joined", "follow_ups_overdue", "flagged_calls")
CSV_HEADER = ["Advisor", "Territory", "Last signed in", "Businesses contacted", "Visits", "Calls", "Letters", "Email permissions", "Interested",
              "Joined", "Follow-ups overdue", "Calls to check", "Badge"]


class TeamProblem(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status, self.detail = status, detail


def _utc(d: date) -> datetime:
    """Midnight in the UK on that day, as the naive UTC time the database keeps."""
    return datetime.combine(d, time(), tzinfo=LONDON).astimezone(UTC).replace(tzinfo=None)


def today(now: Optional[datetime] = None) -> date:
    return (now.replace(tzinfo=UTC) if now else datetime.now(UTC)).astimezone(LONDON).date()


def period_bounds(period: str = "this_week", start: str = "", end: str = "", now: Optional[datetime] = None) -> Dict[str, Any]:
    """{key, words, from, to (both days, inclusive), start, end (naive UTC, end exclusive)}. Weeks start on Monday, in UK time."""
    key = (period or "this_week").strip().lower()
    if key not in PERIODS:
        raise TeamProblem(400, BAD_PERIOD)
    t = today(now)
    if key == "this_week":
        first = t - timedelta(days=t.weekday())
        last = first + timedelta(days=6)
    elif key == "last_week":
        first = t - timedelta(days=t.weekday() + 7)
        last = first + timedelta(days=6)
    elif key == "this_month":
        first = t.replace(day=1)
        last = (first.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    else:
        try:
            first, last = date.fromisoformat(str(start or "")[:10]), date.fromisoformat(str(end or "")[:10])
        except ValueError:
            raise TeamProblem(400, BAD_DATES)
        if last < first or (last - first).days >= MAX_DAYS:
            raise TeamProblem(400, BAD_DATES)
    return {"key": key, "words": PERIOD_WORDS[key], "from": first.isoformat(), "to": last.isoformat(), "start": _utc(first),
            "end": _utc(last + timedelta(days=1))}


# -- who is on the page ---------------------------------------------------------------------------------------------------------------
async def _holds_manager_role(db, operator_id: str) -> bool:
    from app.models.models import OperatorRole, Role

    names = (await db.execute(select(Role.name).join(OperatorRole, OperatorRole.role_id == Role.id)
                              .where(OperatorRole.operator_id == operator_id, Role.is_active.isnot(False)))).scalars().all()
    return any(is_regional_manager(n) for n in names)


async def audience(db, ctx: Dict[str, Any], allow_self: bool = False) -> Tuple[str, List[Dict[str, Any]]]:
    """("admin" | "manager" | "self", the advisors on the page). An administrator gets everyone with a territory; someone holding the Regional
    manager role gets the advisors they manage; with allow_self, an advisor with a territory gets only themselves (My activity). Anyone else is
    refused."""
    from app.models.models import Operator, OperatorDataScope

    me, org = str(ctx.get("operator_id") or ""), str(ctx.get("org_id") or "")
    if ctx.get("type") == "api_key" or not me:
        raise TeamProblem(403, NOT_ALLOWED)
    q = (select(Operator.id, Operator.name, Operator.username, Operator.last_login_at, OperatorDataScope.districts, Operator.created_at)
         .join(OperatorDataScope, OperatorDataScope.operator_id == Operator.id)
         .where(Operator.org_id == org, OperatorDataScope.org_id == org, Operator.is_active.isnot(False)))
    if ctx.get("is_admin"):
        scope = "admin"
    elif await _holds_manager_role(db, me):
        scope = "manager"
        q = q.where(OperatorDataScope.manager_id == me, Operator.id != me)
    elif allow_self:
        scope = "self"
        q = q.where(Operator.id == me)
    else:
        raise TeamProblem(403, NOT_ALLOWED)
    people = []
    for op_id, name, username, last_login, districts, created in (await db.execute(q)).all():
        ds = sorted({str(d).upper() for d in (districts or []) if str(d).strip()})
        if scope in ("admin", "self") and not ds:
            continue
        people.append({"id": op_id, "name": name or username or "", "districts": ds, "last_login_at": last_login, "created_at": created})
    if scope == "self" and not people:
        raise TeamProblem(403, NO_OWN_TERRITORY)
    return scope, sorted(people, key=lambda p: p["name"].lower())


# -- the counts -----------------------------------------------------------------------------------------------------------------------
def _col(name: str):
    from app.models.models import BusinessActivity

    return getattr(BusinessActivity, name, None)


def _when():
    """When an activity happened: occurred_at (C1) where it is set, else when it was saved."""
    from app.models.models import BusinessActivity as A

    occurred = _col("occurred_at")
    return func.coalesce(occurred, A.at) if occurred is not None else A.at


def _alive():
    deleted = _col("deleted_at")
    return deleted.is_(None) if deleted is not None else true()


async def counts(db, org: str, ids: List[str], start: datetime, end: datetime, now: Optional[datetime] = None) -> Dict[str, Dict[str, Any]]:
    """operator id -> the period's counts, plus last_activity (any time) for each advisor."""
    from app.models.models import BusinessActivity as A
    from app.models.models import ContactPermission as CP

    out: Dict[str, Dict[str, Any]] = {i: {**{k: 0 for k in COUNTS}, "last_activity": None} for i in ids}
    if not ids:
        return out
    when, alive = _when(), _alive()
    outcome, flag = _col("outcome"), _col("flag")
    cols = [A.by_id,
            func.count(distinct(A.business_id)).filter(A.kind.in_(CONTACT_KINDS)),
            func.count(A.id).filter(A.kind == "visit"),
            func.count(A.id).filter(A.kind == "call"),
            func.count(A.id).filter(A.kind == "letter")]
    names = ["contacted", "visits", "calls", "letters"]
    if outcome is not None:
        cols += [func.count(distinct(A.business_id)).filter(outcome == "interested"), func.count(distinct(A.business_id)).filter(outcome == "joined")]
        names += ["interested", "joined"]
    if flag is not None:
        cols.append(func.count(A.id).filter(and_(A.kind == "call", func.coalesce(flag, "") != "")))
        names.append("flagged_calls")
    rows = (await db.execute(select(*cols).where(A.org_id == org, A.by_id.in_(ids), alive, when >= start, when < end).group_by(A.by_id))).all()
    for r in rows:
        out[r[0]].update({n: int(v or 0) for n, v in zip(names, r[1:])})

    perms = (await db.execute(select(CP.by_id, func.count(distinct(CP.business_id)))
                              .where(CP.org_id == org, CP.by_id.in_(ids), CP.channel == "email", CP.granted.is_(True), CP.at >= start, CP.at < end)
                              .group_by(CP.by_id))).all()
    for by_id, n in perms:
        out[by_id]["email_permissions"] = int(n or 0)

    due, done = _col("follow_up_due"), _col("follow_up_done_at")
    if due is not None and done is not None:
        late = (await db.execute(select(A.by_id, func.count(distinct(A.business_id)))
                                 .where(A.org_id == org, A.by_id.in_(ids), alive, due.isnot(None), due < today(now), done.is_(None))
                                 .group_by(A.by_id))).all()
        for by_id, n in late:
            out[by_id]["follow_ups_overdue"] = int(n or 0)

    for model, alive_cond in ((A, alive), (CP, true())):
        newest = (await db.execute(select(model.by_id, func.max(model.at)).where(model.org_id == org, model.by_id.in_(ids), alive_cond)
                                   .group_by(model.by_id))).all()
        for by_id, at in newest:
            if at and (out[by_id]["last_activity"] is None or at > out[by_id]["last_activity"]):
                out[by_id]["last_activity"] = at
    return out


def badges(rows: List[Dict[str, Any]], now: Optional[datetime] = None) -> None:
    """Sets each row's badges, from activity they logged only: champion (top for businesses contacted, or for email permissions; ties share it),
    support (more than MANY_OVERDUE follow-ups overdue, or stale for QUIET_DAYS after having started), new ("No activity yet" when nothing
    has been logged yet / quiet in the period), or on_track otherwise."""
    now = now or datetime.utcnow()
    top_contacted = max((r["contacted"] for r in rows), default=0)
    top_permissions = max((r["email_permissions"] for r in rows), default=0)
    for r in rows:
        b = []
        if (top_contacted and r["contacted"] == top_contacted) or (top_permissions and r["email_permissions"] == top_permissions):
            b.append("champion")
        started = r["last_activity"] is not None
        logged_in_period = any(r.get(k, 0) > 0 for k in ("contacted", "visits", "calls", "letters", "email_permissions", "interested", "joined"))
        stale = started and r["last_activity"] < now - timedelta(days=QUIET_DAYS)
        if r["follow_ups_overdue"] > MANY_OVERDUE or (stale and logged_in_period):
            b.append("support")
        elif (not started or (stale and not logged_in_period)) and not b:
            b.append("new")
        r["badges"] = b or ["on_track"]


def _iso(dt: Optional[datetime]) -> Optional[str]:
    return dt.isoformat() + "Z" if dt else None


async def report(db, ctx: Dict[str, Any], period: str = "this_week", start: str = "", end: str = "", now: Optional[datetime] = None) -> Dict[str, Any]:
    """The Team activity page: the period, team totals (the sum of the rows) and one row per advisor."""
    p = period_bounds(period, start, end, now)
    scope, people = await audience(db, ctx, allow_self=True)
    org = str(ctx.get("org_id") or "")
    got = await counts(db, org, [x["id"] for x in people], p["start"], p["end"], now)
    rows = []
    for person in people:
        c = got[person["id"]]
        # "Last signed in" is the person's last sign-in and nothing else; what they logged is counted in the columns, and drives the badges.
        rows.append({"id": person["id"], "name": person["name"], "districts": person["districts"], "last_signed_in": person["last_login_at"],
                     "last_activity": c["last_activity"], "created_at": person.get("created_at"), **{k: c[k] for k in COUNTS}})
    if scope == "self":  # one row: a badge against nobody else means nothing
        for r in rows:
            r["badges"] = []
    else:
        badges(rows, now)
    totals = {k: sum(r[k] for r in rows) for k in COUNTS}
    for r in rows:
        r["last_signed_in"], r["last_activity"] = _iso(r["last_signed_in"]), _iso(r["last_activity"])
        r.pop("created_at", None)
    message = "" if rows else (NO_ADVISORS if scope == "manager" else NO_TERRITORIES)
    labels = {} if scope == "self" else {k: {"label": v["label"].format(period=p["words"]), "help": v["help"]} for k, v in BADGES.items()}
    return {"scope": scope, "banner": BANNER if scope == "manager" else "", "period": {k: p[k] for k in ("key", "words", "from", "to")},
            "advisors": len(rows), "totals": totals, "rows": rows, "badges": labels, "message": message}


def report_csv(out: Dict[str, Any]) -> bytes:
    """Counts per advisor for the period, then the team total. Only what the advisors logged: no contact details, nothing from Google."""
    from app.services.export_engine import to_csv

    def badge(r):
        return "; ".join(out["badges"][b]["label"] for b in r["badges"])

    lines: List[List[Any]] = [CSV_HEADER]
    for r in out["rows"]:
        lines.append([r["name"], " ".join(r["districts"]), (r["last_signed_in"] or "")[:16].replace("T", " "), r["contacted"], r["visits"],
                      r["calls"], r["letters"], r["email_permissions"], r["interested"], r["joined"], r["follow_ups_overdue"],
                      r["flagged_calls"], badge(r)])
    t = out["totals"]
    lines.append(["Team total", f"{out['advisors']} advisors", "", t["contacted"], t["visits"], t["calls"], t["letters"],
                  t["email_permissions"], t["interested"], t["joined"], t["follow_ups_overdue"], t["flagged_calls"], ""])
    return to_csv(lines)


ITEMS_MAX = 500
PER_BUSINESS = {"contacted", "interested", "joined", "follow_ups_overdue", "email_permissions"}  # these cards count businesses, not entries


async def items(db, ctx: Dict[str, Any], card: str, period: str = "this_week", start: str = "", end: str = "", advisor: str = "",
                now: Optional[datetime] = None) -> Dict[str, Any]:
    """The entries behind one card of the page, newest first, for the same people the page shows (an advisor: their own only)."""
    from app.models.models import BusinessActivity as A
    from app.models.models import BusinessRecord
    from app.models.models import ContactPermission as CP
    from app.services import territory as T

    if card not in COUNTS:
        raise TeamProblem(400, "Pick one of the cards.")
    p = period_bounds(period, start, end, now)
    scope, people = await audience(db, ctx, allow_self=True)
    names = {x["id"]: x["name"] for x in people}
    ids = [i for i in names if not advisor or i == advisor]
    org = str(ctx.get("org_id") or "")
    out: List[Dict[str, Any]] = []
    if ids:
        when, alive = _when(), _alive()
        if card == "email_permissions":
            rows = (await db.execute(select(CP).where(CP.org_id == org, CP.by_id.in_(ids), CP.channel == "email", CP.granted.is_(True),
                                                      CP.at >= p["start"], CP.at < p["end"]).order_by(CP.at.desc()).limit(ITEMS_MAX * 2))).scalars().all()
            out = [{"at": _iso(r.at), "by_id": r.by_id, "business_id": r.business_id, "kind": "permission", "outcome": "Said yes to email",
                    "note": getattr(r, "wording", "") or "", "follow_up_due": None} for r in rows]
        else:
            cond = {"contacted": A.kind.in_(CONTACT_KINDS), "visits": A.kind == "visit", "calls": A.kind == "call", "letters": A.kind == "letter",
                    "interested": A.outcome == "interested", "joined": A.outcome == "joined",
                    "flagged_calls": and_(A.kind == "call", func.coalesce(A.flag, "") != "")}.get(card)
            if card == "follow_ups_overdue":
                where = [A.follow_up_due.isnot(None), A.follow_up_due < today(now), A.follow_up_done_at.is_(None)]
            else:
                where = [cond, when >= p["start"], when < p["end"]]
            rows = (await db.execute(select(A).where(A.org_id == org, A.by_id.in_(ids), alive, *where).order_by(when.desc())
                                     .limit(ITEMS_MAX * 2))).scalars().all()
            out = [{"at": _iso(T.when_of(r)), "by_id": r.by_id, "business_id": r.business_id, "kind": r.kind,
                    "outcome": T.OUTCOMES[r.outcome][0] if (r.outcome or "") in T.OUTCOMES else "", "note": r.note or "",
                    "follow_up_due": r.follow_up_due.isoformat() if r.follow_up_due else None} for r in rows]
        if card in PER_BUSINESS:
            seen, kept = set(), []
            for r in out:
                if (r["by_id"], r["business_id"]) not in seen:
                    seen.add((r["by_id"], r["business_id"]))
                    kept.append(r)
            out = kept
        out = out[:ITEMS_MAX]
        biz = sorted({r["business_id"] for r in out})
        known = dict((await db.execute(select(BusinessRecord.id, BusinessRecord.name).where(BusinessRecord.id.in_(biz)))).all()) if biz else {}
        for r in out:
            r["business"] = known.get(r["business_id"]) or "Business no longer listed"
            r["advisor"] = names.get(r["by_id"], "")
    return {"card": card, "scope": scope, "period": {k: p[k] for k in ("key", "words", "from", "to")}, "items": out, "capped": len(out) >= ITEMS_MAX}
