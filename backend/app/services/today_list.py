"""The "Today" list: who each advisor should contact first, ten businesses each morning.

Score of a business = fit × freshness × contactability × not contacted recently:
  fit            the territory fit order (0 to 1; the score the list is already sorted by)
  freshness      why now: a director appointed in the last 90 days, a company under a year old, accounts due soon or overdue (1 when none)
  contactability a call or an email is allowed now (a call and an email scores highest); a business that can only be visited or written to is not picked
  recency        not contacted by anyone in the last 30 days (1), a contact 30 or more days ago counts less than never, one in the last 14 is not picked
An open follow-up the advisor has due today comes first, whatever its score.

Each morning (UK time) the lists are made once per organisation: advisors pick in turns, the top business each, so two advisors never get the
same business, and the one who picks first changes with the day. A business listed in the last few days is not listed again unless it has a
follow-up due. The day's rows are kept (territory_today), so the list is the same all day and "how many were contacted" can be reported.
"""
from __future__ import annotations

import asyncio
import heapq
import logging
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Sequence, Tuple
from zoneinfo import ZoneInfo

from sqlalchemy import func, select, text

from app.models.models import BusinessActivity, TerritoryToday
from app.services import contact_rules as CR
from app.services import fit_score as FS
from app.services import territory as T

logger = logging.getLogger("today_list")

UK = ZoneInfo("Europe/London")
SIZE = 10
POOL = 80  # the best candidates kept per advisor to choose from
START_HOUR = 6  # the lists are made from 06:00 UK time
NOT_AGAIN_DAYS = 5  # a business listed in the last days is not listed again (unless a follow-up is due)
RECENT_BLOCK_DAYS = 14  # contacted this recently by anyone: not picked
RECENT_SOFT_DAYS = 30  # contacted before that: picked, but below a business never contacted
CONTACT_KINDS = ("call", "visit", "letter")
NEW_COMPANY_BOOST = 1.3
NEW_DIRECTOR_BOOST = 1.5
ACCOUNTS_BOOST = 1.2
EXCLUDED_STATUS = {"joined", "do_not_contact", "ended"}


def uk_today(now: Optional[datetime] = None) -> date:
    return (now or datetime.now(timezone.utc)).astimezone(UK).date()


def day_start_utc(day: date) -> datetime:
    """Midnight UK time at the start of `day`, as the naive UTC the activity table keeps."""
    return datetime(day.year, day.month, day.day, tzinfo=UK).astimezone(timezone.utc).replace(tzinfo=None)


def freshness(f: Dict[str, Any], today: date) -> Tuple[float, List[str]]:
    """(multiplier, tags) from what the facts say: a new director, a new company. Accounts due are added later, for the chosen few only."""
    mult, tags = 1.0, []
    rank = T.reason_rank(f, today)
    if rank == 0:
        mult *= NEW_DIRECTOR_BOOST
        tags.append("New director")
    elif rank == 1:
        mult *= NEW_COMPANY_BOOST
        tags.append("New company")
    return mult, tags


def contactability(ch: Dict[str, Dict[str, Any]]) -> float:
    call, email = ch["call"]["state"] == CR.YES, ch["email"]["state"] == CR.YES
    return 1.15 if call and email else 1.0 if call else 0.9 if email else 0.0


def recency(o: Dict[str, Any], today: date) -> float:
    """1 when nobody has contacted it, 0 when someone did in the last 14 days, in between for an older contact."""
    last = (o.get("last") or {}).get("at") or ""
    if not last:
        return 1.0
    try:
        days = (today - date.fromisoformat(last[:10])).days
    except ValueError:
        return 1.0
    if days < RECENT_BLOCK_DAYS:
        return 0.0
    if days < RECENT_SOFT_DAYS:
        return 0.6
    return 0.9


def score(f: Dict[str, Any], o: Dict[str, Any], owner: str, today: date) -> Optional[Dict[str, Any]]:
    """{score, parts, tags, follow_up} for one business, or None when it should not be on a Today list."""
    ch = T.decide_one(f, o)
    if CR.is_dnc(ch) or (o.get("status") or {}).get("code") in EXCLUDED_STATUS:
        return None
    reach = contactability(ch)
    if reach <= 0:
        return None
    due = (o.get("follow_ups") or {}).get(owner)
    due_now = bool(due and due <= today)
    rec = recency(o, today)
    if rec <= 0 and not due_now:
        return None
    if not due_now and T.recent_other(o, owner):
        return None  # another advisor has been in touch this month
    fit = max(0.05, min(float(f.get("fit_raw") or 0) / 100.0, 1.0))
    fresh, tags = freshness(f, today)
    total = fit * fresh * reach * (rec or 1.0)
    if due_now:
        total += 10.0
        tags.insert(0, "Follow-up due")
    return {"score": round(total, 4), "parts": {"fit": round(fit, 3), "freshness": round(fresh, 2), "contactability": reach, "recency": rec},
            "tags": tags, "follow_up": due_now}


async def _accounts_tags(db, ids: Sequence[str], today: date) -> Dict[str, Tuple[float, List[str]]]:
    """Accounts due within 60 days, or overdue, for the few chosen businesses (the register dates are not in the snapshot)."""
    from app.models.models import BusinessRecord

    if not ids:
        return {}
    out: Dict[str, Tuple[float, List[str]]] = {}
    for biz in (await db.execute(select(BusinessRecord).where(BusinessRecord.id.in_(list(ids))))).scalars().all():
        sigs = {s["key"]: s["label"] for s in FS.signals(biz, today)}
        tags = [sigs[k] for k in ("accounts_due", "filed_late") if k in sigs]
        if tags:
            out[biz.id] = (ACCOUNTS_BOOST, tags)
    return out


async def candidates(db, org: str, advisor: Dict[str, Any], today: date) -> Optional[List[Dict[str, Any]]]:
    """The advisor's best POOL businesses, best first; None while their territory's first snapshot is still being built."""
    s = await T.snapshot_for(db, org, advisor["districts"])
    snap = s["snapshot"]
    if snap is None:
        return None
    scored: List[Tuple[float, str, Dict[str, Any], Dict[str, Any]]] = []
    for n, (f, o) in enumerate(await T.snapshot_rows(db, org, snap.id)):
        r = score(f, o, advisor["id"], today)
        if r:
            scored.append((r["score"], f["id"], f, r))
        if n % 2000 == 1999:
            await asyncio.sleep(0)
    best = heapq.nlargest(POOL, scored, key=lambda x: (x[0], x[1]))
    extra = await _accounts_tags(db, [b[1] for b in best], today)
    out = []
    for total, bid, f, r in best:
        if bid in extra:
            mult, tags = extra[bid]
            total = round(total * mult, 4)
            r = {**r, "score": total, "tags": r["tags"] + tags, "parts": {**r["parts"], "freshness": round(r["parts"]["freshness"] * mult, 2)}}
        out.append({"business_id": bid, "name": f["name"], **r})
    return sorted(out, key=lambda c: (-c["score"], c["business_id"]))


def spread(pools: Dict[str, List[Dict[str, Any]]], order: Sequence[str], taken: set, size: int = SIZE) -> Dict[str, List[Dict[str, Any]]]:
    """Advisors pick in turns, each their best business not yet taken, until each has `size` or has none left. Pure."""
    picks: Dict[str, List[Dict[str, Any]]] = {a: [] for a in order}
    taken = set(taken)
    for rnd in range(size):
        for a in order:
            if len(picks[a]) > rnd:
                continue
            for c in pools.get(a) or []:
                if c["business_id"] not in taken:
                    taken.add(c["business_id"])
                    picks[a].append(c)
                    break
    return picks


def rotate(ids: Sequence[str], day: date) -> List[str]:
    """Who picks first changes with the day, so no advisor is always first."""
    ids = sorted(ids)
    k = day.toordinal() % len(ids) if ids else 0
    return ids[k:] + ids[:k]


async def build_day(db, org: str, day: Optional[date] = None) -> Dict[str, Any]:
    """Make today's lists for every advisor of the organisation who has none yet. Returns {made, waiting}: advisors given a list, and those whose
    territory is still being built (they are tried again by the next pass)."""
    day = day or uk_today()
    await db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"today:{org}:{day.isoformat()}"})
    have = set((await db.execute(select(TerritoryToday.advisor_id).where(TerritoryToday.day == day).distinct())).scalars().all())
    advisors = [a for a in await T.people(db, org) if a["id"] not in have]
    if not advisors:
        await db.commit()  # releases the lock
        return {"made": 0, "waiting": 0}
    recent = set((await db.execute(select(TerritoryToday.business_id).where(
        TerritoryToday.day >= day - timedelta(days=NOT_AGAIN_DAYS), TerritoryToday.day < day))).scalars().all())
    taken = set((await db.execute(select(TerritoryToday.business_id).where(TerritoryToday.day == day))).scalars().all())
    pools: Dict[str, List[Dict[str, Any]]] = {}
    waiting = 0
    for a in advisors:
        got = await candidates(db, org, a, day)
        if got is None:
            waiting += 1
            continue
        pools[a["id"]] = [c for c in got if c["business_id"] not in recent or c["follow_up"]]
    picks = spread(pools, rotate(list(pools), day), taken, size=SIZE)
    made = 0
    for adv, rows in picks.items():
        for rank, c in enumerate(rows, 1):
            db.add(TerritoryToday(day=day, advisor_id=adv, business_id=c["business_id"], rank=rank, score=c["score"], name=c["name"][:300],
                                  tags=c["tags"], parts=c["parts"]))
        made += 1
    await db.commit()
    return {"made": made, "waiting": waiting}


async def ensure_today(db, org: str) -> Dict[str, Any]:
    return await build_day(db, org, uk_today())


def _contacted_by(acts: Sequence[BusinessActivity]) -> Dict[Tuple[str, str], BusinessActivity]:
    out: Dict[Tuple[str, str], BusinessActivity] = {}
    for a in sorted(acts, key=T.when_of):
        out.setdefault((a.by_id or "", a.business_id), a)
    return out


async def _acts_since(db, start: datetime, business_ids: Sequence[str]) -> List[BusinessActivity]:
    if not business_ids:
        return []
    return list((await db.execute(select(BusinessActivity).where(
        BusinessActivity.business_id.in_(list(business_ids)), BusinessActivity.deleted_at.is_(None), BusinessActivity.kind.in_(CONTACT_KINDS),
        func.coalesce(BusinessActivity.occurred_at, BusinessActivity.at) >= start))).scalars().all())


async def today_for(db, org: str, advisor_id: str, day: Optional[date] = None) -> Dict[str, Any]:
    """The advisor's list for the day, each row with what was done about it today. Makes the day's lists first if nobody has yet."""
    day = day or uk_today()
    await build_day(db, org, day)
    rows = list((await db.execute(select(TerritoryToday).where(TerritoryToday.day == day, TerritoryToday.advisor_id == advisor_id)
                                  .order_by(TerritoryToday.rank))).scalars().all())
    ids = [r.business_id for r in rows]
    acts = _contacted_by([a for a in await _acts_since(db, day_start_utc(day), ids) if (a.by_id or "") == advisor_id])
    out = []
    for r in rows:
        a = acts.get((advisor_id, r.business_id))
        out.append({"id": r.business_id, "name": r.name or "", "rank": r.rank, "score": r.score, "tags": list(r.tags or []), "parts": r.parts or {},
                    "contacted": a is not None, "contacted_kind": a.kind if a else "", "contacted_at": T._iso(T.when_of(a)) if a else ""})
    return {"day": day.isoformat(), "total": len(out), "contacted": sum(1 for r in out if r["contacted"]), "rows": out}


async def today_view(db, org: str, terr: Dict[str, Any], viewer: str = "") -> Dict[str, Any]:
    """The Today tab: the day's list, each business as a My territory row (type, area, status, what may be done) plus why it is on the list and
    whether it was contacted today. A business that has since left the territory (a do-not-contact, a rule change) is shown without its row."""
    out = await today_for(db, org, terr["operator_id"])
    snap = (await T.snapshot_for(db, org, terr["districts"]))["snapshot"]
    fresh = {f["id"]: (f, o) for f, o in await T.snapshot_rows(db, org, snap.id, ids=[r["id"] for r in out["rows"]])} if snap and out["rows"] else {}
    rows = []
    for r in out["rows"]:
        if r["id"] in fresh:
            f, o = fresh[r["id"]]
            view = T.row_view(f, T.decide_one(f, o), o, owner=terr["operator_id"], viewer=viewer)
        else:
            view = {"id": r["id"], "name": r["name"], "channels": {}, "status": T.NEW_STATUS}
        rows.append({**view, **{k: r[k] for k in ("rank", "score", "tags", "parts", "contacted", "contacted_kind", "contacted_at")}})
    return {**out, "rows": rows, "size": SIZE}


async def report(db, org: str, start: date, end: date, advisor_ids: Optional[Sequence[str]] = None) -> Dict[str, Any]:
    """How many of the listed businesses were contacted (by the advisor they were listed for, on or after the day they were listed), per
    advisor and in total, for the days start to end."""
    q = select(TerritoryToday).where(TerritoryToday.day >= start, TerritoryToday.day <= end)
    if advisor_ids is not None:
        q = q.where(TerritoryToday.advisor_id.in_(list(advisor_ids)))
    rows = list((await db.execute(q)).scalars().all())
    acts = await _acts_since(db, day_start_utc(start), sorted({r.business_id for r in rows}))
    by_key: Dict[Tuple[str, str], List[BusinessActivity]] = {}
    for a in acts:
        by_key.setdefault((a.by_id or "", a.business_id), []).append(a)
    names = {p["id"]: p["name"] for p in await T.people(db, org)}
    per: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        done = any(T.when_of(a) >= day_start_utc(r.day) for a in by_key.get((r.advisor_id, r.business_id), []))
        p = per.setdefault(r.advisor_id, {"id": r.advisor_id, "name": names.get(r.advisor_id, ""), "listed": 0, "contacted": 0, "days": {}})
        d = p["days"].setdefault(r.day.isoformat(), {"listed": 0, "contacted": 0})
        p["listed"] += 1
        d["listed"] += 1
        if done:
            p["contacted"] += 1
            d["contacted"] += 1
    advisors = sorted(per.values(), key=lambda p: p["name"].lower())
    for p in advisors:
        p["rate"] = round(p["contacted"] / p["listed"], 3) if p["listed"] else 0
    listed, contacted = sum(p["listed"] for p in advisors), sum(p["contacted"] for p in advisors)
    return {"from": start.isoformat(), "to": end.isoformat(), "listed": listed, "contacted": contacted,
            "rate": round(contacted / listed, 3) if listed else 0, "advisors": advisors}


async def today_loop() -> None:
    """Started with the app: every 20 minutes, from 06:00 UK time, each organisation's lists for the day are made if they are not there yet."""
    from app.core.tenancy import org_scope, system_scope
    from app.database import AsyncSessionLocal
    from app.models.models import Operator, OperatorDataScope

    await asyncio.sleep(150)
    while True:
        try:
            if datetime.now(UK).hour >= START_HOUR:
                with system_scope():
                    async with AsyncSessionLocal() as db:
                        orgs = sorted({o for o in (await db.execute(select(OperatorDataScope.org_id).join(Operator, Operator.id == OperatorDataScope.operator_id)
                                                                    .where(Operator.is_active.isnot(False)))).scalars().all() if o})
                for org in orgs:
                    try:
                        with org_scope(org):
                            async with AsyncSessionLocal() as db:
                                got = await ensure_today(db, org)
                        if got["made"]:
                            logger.info(f"[today] {org}: made {got['made']} lists")
                    except asyncio.CancelledError:
                        raise
                    except Exception as err:
                        logger.warning(f"[today] {org}: {type(err).__name__}: {err}")
        except asyncio.CancelledError:
            raise
        except Exception as err:
            logger.warning(f"[today] pass failed: {type(err).__name__}: {err}")
        await asyncio.sleep(1200)
