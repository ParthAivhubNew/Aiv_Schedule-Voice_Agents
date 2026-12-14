"""The contact-status engine: one stored answer per organisation and business to "what may we do, and where is it".

contact_rules.decide is still the only rule. This module stores its answer (contact_status: can_visit / can_post / can_call / can_email as
yes / ask / no, a reason code each, the lead status, the last activity, when the phone's TPS result was taken) so that My territory, Lists,
Team activity, campaigns, exports and the assistant read the same row instead of each working it out again.

A row is worked out again only when something it depends on changes:
  touch(db, ids)      a business's own change (permission, do-not-contact, activity, new phone or email): the row is redone at once, in the
                      caller's transaction, so the action shows straight away; a long list is queued instead.
  mark(...)           queue businesses (contact_status_dirty); drain() works the queue off in batches (the app's worker loop, main.py).
  mark_phone/email    a shared change (a TPS result, a platform opt-out, a suppression) finds every organisation's rows that hold that number or
                      address and queues them.
  sweep_tps()         a "yes" call needs a TPS result under RESCREEN_DAYS old; when one ages out nothing happens, so a daily sweep queues those rows.
  fill_snapshot()     a territory snapshot that was just built stores its businesses' rows in bulk.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta
from typing import Any, Dict, Iterable, List, Optional, Sequence

from sqlalchemy import delete, func, literal, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.models.models import BusinessActivity, BusinessRecord, ContactStatus, ContactStatusDirty, ContactStatusSharedDirty
from app.services import contact_rules as CR

logger = logging.getLogger("contact_status")

VERSION = 1  # raise when the stored shape or the way it is worked out changes; older rows are queued by `stale_version`
INLINE_MAX = 50  # a change to this many businesses or fewer is redone at once; more is queued
BATCH = 500
DRAIN_EVERY_S = 5.0
SWEEP_EVERY_S = 6 * 3600.0
_COLS = ("district", "corporate", "can_visit", "can_post", "can_call", "can_email", "visit_reason", "post_reason", "call_reason", "email_reason",
         "dnc", "status", "contacted", "was_interested", "has_visit", "has_call", "has_letter", "has_permission", "has_note", "last_activity_at", "tps_checked_at", "phone_norm", "email_norm",
         "calc_at", "calc_version")


def _naive(value: Any) -> Optional[datetime]:
    """A datetime or an ISO string ("...Z" allowed) as a naive UTC datetime; None for anything else."""
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value.replace(tzinfo=None) if value.tzinfo else value
    try:
        return datetime.fromisoformat(str(value).rstrip("Z"))
    except ValueError:
        return None


def row_from(org: str, f: Dict[str, Any], o: Dict[str, Any], channels: Dict[str, Dict[str, Any]], now: Optional[datetime] = None) -> Dict[str, Any]:
    """The contact_status row for one business from its facts `f`, its organisation state `o` (territory overlays) and the decided `channels`."""
    from app.services.optouts import clean_email
    from app.services.timezone_service import normalize_phone

    kinds = o.get("kinds") or set()
    last = o.get("last") or {}
    status = (o.get("status") or {}).get("code") or "new"
    given = o.get("given_email") or ""
    email = clean_email(given or f.get("email") or "") if (given or f.get("email")) else ""
    return {"org_id": org, "business_id": f["id"], "district": f.get("district") or "", "corporate": bool(f.get("corporate")),
            "can_visit": channels["visit"]["state"], "can_post": channels["post"]["state"], "can_call": channels["call"]["state"],
            "can_email": channels["email"]["state"], "visit_reason": CR.reason_code(channels["visit"]["reason"]),
            "post_reason": CR.reason_code(channels["post"]["reason"]), "call_reason": CR.reason_code(channels["call"]["reason"]),
            "email_reason": CR.reason_code(channels["email"]["reason"]), "dnc": CR.is_dnc(channels), "status": status,
            "contacted": bool(kinds), "was_interested": bool(o.get("interested")), "has_visit": "visit" in kinds, "has_call": "call" in kinds, "has_letter": "letter" in kinds,
            "has_permission": bool(((o.get("permissions") or {}).get("email") or {}).get("granted")), "has_note": bool(o.get("noted")),
            "last_activity_at": _naive(last.get("at")), "tps_checked_at": _naive((o.get("tps") or {}).get("checked_at")),
            "phone_norm": normalize_phone(f["phone"]) if f.get("phone") else "", "email_norm": email,
            "calc_at": now or datetime.utcnow(), "calc_version": VERSION}


def channels_of(row: Any) -> Dict[str, Dict[str, Any]]:
    """decide()'s shape rebuilt from a stored row (a ContactStatus or any row with the same attributes)."""
    states = {"visit": row.can_visit, "post": row.can_post, "call": row.can_call, "email": row.can_email}
    codes = {"visit": row.visit_reason, "post": row.post_reason, "call": row.call_reason, "email": row.email_reason}
    return CR.channels_from_codes(states, codes, bool(row.corporate))


def tiles_of(row: Any) -> List[str]:
    """The tiles a stored row counts in: the same rule as contact_rules.tile_of, read from the row."""
    return CR.tile_of({"call": {"state": row.can_call}, "email": {"state": row.can_email}, "visit": {"state": row.can_visit},
                       "post": {"state": row.can_post}})


async def upsert(db, rows: Sequence[Dict[str, Any]]) -> None:
    """Write rows (row_from output) into contact_status, replacing any that exist. The caller commits."""
    for i in range(0, len(rows), BATCH):
        part = list(rows[i:i + BATCH])
        ins = pg_insert(ContactStatus)
        await db.execute(ins.on_conflict_do_update(index_elements=["org_id", "business_id"], set_={c: ins.excluded[c] for c in _COLS}), part)


# -- working a row out ---------------------------------------------------------------------------------------------------
async def recalc(db, org: str, business_ids: Sequence[str]) -> int:
    """Work these businesses out again from the shared records and this organisation's state, and store the rows. Must run inside
    org_scope(org) (the state is row-level secured). A business that is no longer on the register loses its row. The caller commits."""
    from app.services import territory as T

    ids = [i for i in dict.fromkeys(business_ids) if i]
    if not ids:
        return 0
    done, now = 0, datetime.utcnow()
    google_ok = await T.google_offered(db, org)
    for i in range(0, len(ids), BATCH):
        part = ids[i:i + BATCH]
        found = (await db.execute(select(BusinessRecord).where(BusinessRecord.id.in_(part)))).scalars().all()
        facts = [T.facts_of(b) for b in found]
        for f in facts:
            f["google_phone"] = bool(f["google_phone"]) and google_ok
        state = await T.overlays(db, facts) if facts else {}
        rows = [row_from(org, f, state[f["id"]], T.decide_one(f, state[f["id"]]), now) for f in facts]
        await upsert(db, rows)
        gone = set(part) - {f["id"] for f in facts}
        if gone:
            await db.execute(delete(ContactStatus).where(ContactStatus.org_id == org, ContactStatus.business_id.in_(gone)))
        done += len(rows)
    return done


async def fill_snapshot(db, org: str, snap_id: str) -> int:
    """Store the rows of a territory snapshot's businesses (the snapshot's facts plus this organisation's state, in one pass). Inside org_scope."""
    from app.services import territory as T

    now, done, rows = datetime.utcnow(), 0, []
    for f, o in await T.snapshot_rows(db, org, snap_id):
        rows.append(row_from(org, f, o, T.decide_one(f, o), now))
        if len(rows) >= 2000:
            await upsert(db, rows)
            done += len(rows)
            rows = []
            await asyncio.sleep(0)
    if rows:
        await upsert(db, rows)
        done += len(rows)
    await db.commit()
    return done


_FILLING: set = set()
_TASKS: set = set()


def fill_in_background(org: str, snap_id: str) -> None:
    """Store a snapshot's rows without holding a request: one fill per snapshot per process, and one across processes (an advisory lock)."""
    if snap_id in _FILLING:
        return
    _FILLING.add(snap_id)

    async def run() -> None:
        from sqlalchemy import text

        from app.core.tenancy import org_scope
        from app.database import AsyncSessionLocal

        try:
            with org_scope(org):
                async with AsyncSessionLocal() as db:
                    got = (await db.execute(text("SELECT pg_try_advisory_xact_lock(hashtext(:k))"), {"k": f"cs_fill:{snap_id}"})).scalar()
                    if got:  # another process is already filling it otherwise
                        await fill_snapshot(db, org, snap_id)  # commits, which also releases the lock
        except Exception as err:
            logger.warning(f"[contact_status] fill of {snap_id} failed: {type(err).__name__}: {err}")
        finally:
            _FILLING.discard(snap_id)

    task = asyncio.create_task(run())
    _TASKS.add(task)
    task.add_done_callback(_TASKS.discard)


# -- the queue -----------------------------------------------------------------------------------------------------------
async def mark(db, org: str, business_ids: Iterable[str], why: str = "") -> int:
    """Queue these businesses for recalculation. The caller commits."""
    ids = [i for i in dict.fromkeys(business_ids) if i]
    for i in range(0, len(ids), BATCH):
        ins = pg_insert(ContactStatusDirty)
        await db.execute(ins.on_conflict_do_nothing(index_elements=["org_id", "business_id"]),
                         [{"org_id": org, "business_id": b, "why": why[:60], "at": datetime.utcnow()} for b in ids[i:i + BATCH]])
    return len(ids)


async def touch(db, business_ids: Iterable[str], why: str = "") -> int:
    """Something changed about these businesses in the current organisation: a few are redone now (so the action shows at once), many are queued."""
    from app.core.tenancy import current_org

    org = current_org()
    ids = [i for i in dict.fromkeys(business_ids) if i]
    if not ids:
        return 0
    if len(ids) <= INLINE_MAX:
        return await recalc(db, org, ids)
    return await mark(db, org, ids, why)


async def mark_shared(db, *, phone_norm: Sequence[str] = (), phone_key: Sequence[str] = (), email_norm: Sequence[str] = (),
                      business_ids: Sequence[str] = ()) -> int:
    """A change not tied to one organisation (a TPS result, a platform opt-out, a company record): queue the key. The table has no row-level
    security, so any session can do it; drain() turns each key into every organisation's queue entries. The caller commits."""
    keys = [("phone", k) for k in phone_norm] + [("phone_key", k) for k in phone_key] + [("email", k) for k in email_norm] +            [("business", k) for k in business_ids]
    keys = [k for k in dict.fromkeys(keys) if k[1]]
    for i in range(0, len(keys), BATCH):
        await db.execute(pg_insert(ContactStatusSharedDirty).on_conflict_do_nothing(index_elements=["kind", "key"]),
                         [{"kind": k, "key": v, "at": datetime.utcnow()} for k, v in keys[i:i + BATCH]])
    return len(keys)


async def resolve_shared(limit: int = 5000) -> int:
    """Turn queued shared keys into per-organisation queue entries: every organisation's rows that hold that number, address or business."""
    from app.core.tenancy import system_scope
    from app.database import AsyncSessionLocal

    n = 0
    with system_scope():
        async with AsyncSessionLocal() as db:
            taken = datetime.utcnow()
            keys = (await db.execute(select(ContactStatusSharedDirty.kind, ContactStatusSharedDirty.key)
                                     .order_by(ContactStatusSharedDirty.at).limit(limit))).all()
            by_kind: Dict[str, List[str]] = {}
            for kind, key in keys:
                by_kind.setdefault(kind, []).append(key)
            C = ContactStatus
            for kind, col in (("phone", C.phone_norm), ("email", C.email_norm), ("business", C.business_id)):
                for i in range(0, len(by_kind.get(kind, [])), BATCH):
                    part = by_kind[kind][i:i + BATCH]
                    n += (await db.execute(text_insert(C.org_id, C.business_id, col.in_(part)))).rowcount or 0
            for key in by_kind.get("phone_key", []):
                n += (await db.execute(text_insert(C.org_id, C.business_id, C.phone_norm.like(f"%{key}")))).rowcount or 0
            if keys:
                for kind, kk in by_kind.items():
                    await db.execute(delete(ContactStatusSharedDirty).where(ContactStatusSharedDirty.kind == kind, ContactStatusSharedDirty.key.in_(kk),
                                                                            ContactStatusSharedDirty.at <= taken))
            await db.commit()
    return n


def text_insert(org_col, biz_col, cond):
    """INSERT INTO contact_status_dirty ... SELECT org_id, business_id FROM contact_status WHERE cond (already queued ones are left)."""
    return pg_insert(ContactStatusDirty).from_select(["org_id", "business_id", "why", "at"], select(org_col, biz_col, literal("shared"), func.now()).where(cond)
                                                     ).on_conflict_do_nothing(index_elements=["org_id", "business_id"])


async def sweep_tps(db) -> int:
    """Queue the "yes" calls whose TPS result has aged past the re-screen window (nothing else tells us they have gone stale)."""
    from app.core.tenancy import system_scope
    from app.services import call_permission as CP

    cutoff = datetime.utcnow() - timedelta(days=CP.RESCREEN_DAYS)
    n = 0
    with system_scope():
        rows = (await db.execute(select(ContactStatus.org_id, ContactStatus.business_id).where(
            ContactStatus.can_call == "yes", ContactStatus.tps_checked_at < cutoff))).all()
        by_org: Dict[str, List[str]] = {}
        for org, biz in rows:
            by_org.setdefault(org, []).append(biz)
        for org, ids in by_org.items():
            n += await mark(db, org, ids, "tps_aged")
        A = BusinessActivity
        with_note = select(A.id).where(A.org_id == ContactStatus.org_id, A.business_id == ContactStatus.business_id, A.deleted_at.is_(None),
                                       func.coalesce(func.trim(A.note), "") != "").exists()
        unnoted = (await db.execute(select(ContactStatus.org_id, ContactStatus.business_id).where(ContactStatus.has_note.is_(False), with_note)
                                    .limit(20000))).all()  # rows stored before a visit's or call's note counted for "Has notes"
        by_org = {}
        for org, biz in unnoted:
            by_org.setdefault(org, []).append(biz)
        for org, ids in by_org.items():
            n += await mark(db, org, ids, "noted")
        stale = (await db.execute(select(ContactStatus.org_id, ContactStatus.business_id).where(ContactStatus.calc_version < VERSION).limit(20000))).all()
        by_org = {}
        for org, biz in stale:
            by_org.setdefault(org, []).append(biz)
        for org, ids in by_org.items():
            n += await mark(db, org, ids, "version")
        await db.commit()
    return n


async def drain(limit: int = 2000) -> int:
    """Work off the queue: the oldest `limit` entries, a business once however often it was queued. Returns how many rows were redone."""
    from app.core.tenancy import org_scope, system_scope
    from app.database import AsyncSessionLocal

    await resolve_shared()
    with system_scope():
        async with AsyncSessionLocal() as db:
            rows = (await db.execute(select(ContactStatusDirty.org_id, ContactStatusDirty.business_id, ContactStatusDirty.at)
                                     .order_by(ContactStatusDirty.at).limit(limit))).all()
    by_org: Dict[str, List[str]] = {}
    for org, biz, _at in rows:
        by_org.setdefault(org, []).append(biz)
    done = 0
    for org, ids in by_org.items():
        taken = datetime.utcnow()
        with org_scope(org):
            async with AsyncSessionLocal() as db:
                done += await recalc(db, org, ids)
                # Only the entries read above are cleared; one queued again while this ran (newer than `taken`) stays.
                await db.execute(delete(ContactStatusDirty).where(ContactStatusDirty.org_id == org, ContactStatusDirty.business_id.in_(ids),
                                                                  ContactStatusDirty.at <= taken))
                await db.commit()
    return done


async def worker_loop() -> None:
    """Started with the app (main.py): works the queue off every few seconds and sweeps aged TPS results every few hours."""
    from app.database import AsyncSessionLocal

    await asyncio.sleep(20)
    last_sweep = 0.0
    loop = asyncio.get_event_loop()
    while True:
        try:
            if loop.time() - last_sweep > SWEEP_EVERY_S:
                async with AsyncSessionLocal() as db:
                    await sweep_tps(db)
                last_sweep = loop.time()
            while await drain():
                await asyncio.sleep(0)
        except asyncio.CancelledError:
            raise
        except Exception as err:
            logger.warning(f"[contact_status] worker failed: {type(err).__name__}: {err}")
        await asyncio.sleep(DRAIN_EVERY_S)


def count_columns() -> list:
    """The tile counts as filtered counts over contact_status rows: one pass gives every tile. The same rules as contact_rules.tile_of and
    territory.activity_tiles, read from the stored row."""
    C = ContactStatus
    call, email = C.can_call == "yes", C.can_email == "yes"
    phone = call | (C.call_reason == "check_tps")  # the "call" tile lists every number we hold, rechecks due included; call_ready is the strict count
    return [func.count().label("all"), func.count().filter(phone).label("call"), func.count().filter(call).label("call_ready"), func.count().filter(email).label("email"),
            func.count().filter((~call) & (~email) & ((C.can_visit == "yes") | (C.can_post == "yes"))).label("visit"),
            func.count().filter(C.contacted).label("contacted"), func.count().filter(~C.contacted).label("not_contacted"),
            func.count().filter(C.has_visit).label("visited"), func.count().filter(C.has_call).label("called"),
            func.count().filter(C.has_letter).label("wrote"), func.count().filter(C.has_permission).label("permission"),
            func.count().filter(C.was_interested).label("interested"), func.count().filter(C.has_note).label("noted"),
            func.count().filter(C.dnc).label("dnc"),
            func.count().filter(C.call_reason == "check_tps").label("tps_due"),
            func.count().filter((C.call_reason == "check_tps") & C.tps_checked_at.isnot(None)).label("tps_aged")]


def tile_condition(tile: str):
    """The SQL condition of a tile over contact_status (None for "all"); a tile the table does not hold (follow_up, flagged) gives False."""
    C = ContactStatus
    call, email = C.can_call == "yes", C.can_email == "yes"
    return {"all": None, "call": call | (C.call_reason == "check_tps"), "call_ready": call, "email": email, "visit": (~call) & (~email) & ((C.can_visit == "yes") | (C.can_post == "yes")),
            "contacted": C.contacted, "not_contacted": ~C.contacted, "visited": C.has_visit, "called": C.has_call, "wrote": C.has_letter,
            "permission": C.has_permission, "interested": C.was_interested, "noted": C.has_note, "dnc": C.dnc, "tps_due": C.call_reason == "check_tps"}.get(tile, False)


async def counts(db, org: str, where_extra: Optional[list] = None) -> Dict[str, int]:
    """Tile counts for an organisation's rows, in one query. `where_extra` narrows the rows."""
    row = (await db.execute(select(*count_columns()).where(ContactStatus.org_id == org, *(where_extra or [])))).one()
    return {k: int(v or 0) for k, v in row._mapping.items()}


FILL_MAX = 500  # a read fills at most this many missing rows; the rest show as unknown until the worker or a change reaches them


def view_of(row: Any) -> Dict[str, Any]:
    """What a screen shows for a stored row: each channel's state and reason in words, and the lead status."""
    ch = channels_of(row)
    return {"call": {"state": ch["call"]["state"], "reason": ch["call"]["reason"]}, "email": {"state": ch["email"]["state"], "reason": ch["email"]["reason"]},
            "visit": ch["visit"]["state"], "post": ch["post"]["state"], "status": row.status or "new", "dnc": bool(row.dnc),
            "tps_checked_at": row.tps_checked_at.isoformat() + "Z" if row.tps_checked_at else None}


async def for_businesses(db, business_ids: Iterable[str], fill: bool = True) -> Dict[str, Dict[str, Any]]:
    """{business id: view_of(row)} for the current organisation. A business with no row yet is worked out now (up to FILL_MAX of them per call)
    when `fill` is true. This is how Lists, the assistant and other screens show the same answer My territory shows; they do not gate on it."""
    from app.core.tenancy import current_org

    ids = [i for i in dict.fromkeys(business_ids) if i]
    out: Dict[str, Dict[str, Any]] = {}
    for i in range(0, len(ids), BATCH):
        for row in (await db.execute(select(ContactStatus).where(ContactStatus.business_id.in_(ids[i:i + BATCH])))).scalars().all():
            out[row.business_id] = view_of(row)
    missing = [i for i in ids if i not in out]
    if fill and missing:
        org = current_org()
        await recalc(db, org, missing[:FILL_MAX])
        await db.commit()
        for row in (await db.execute(select(ContactStatus).where(ContactStatus.business_id.in_(missing[:FILL_MAX])))).scalars().all():
            out[row.business_id] = view_of(row)
    return out


# -- the hooks: every change that can alter a row queues it, wherever in the app it is written ----------------------------------------------
# One session listener instead of a call in every writer: a permission, a do-not-contact, a logged activity, a suppression, a TPS result, an
# opt-out or an edited company record queues its rows in the same transaction as the change itself (so a rolled-back change queues nothing).
_COMPANY_FIELDS = ("phone", "email", "raw_data", "postcode", "address", "company_category", "registration_number")


def _gather(session) -> None:
    from sqlalchemy import inspect
    from sqlalchemy.orm import attributes

    from app.services.timezone_service import normalize_phone

    from app.models.models import (BusinessActivity, ContactPermission, DoNotContact, EmailSuppression, PhoneScreening, PlatformOptOut)

    info = session.info.setdefault("cs", {"biz": set(), "phone_norm": set(), "email": set(), "domain": set(), "s_phone": set(), "s_phone_key": set(),
                                          "s_email": set(), "s_biz": set()})
    for obj in list(session.new) + list(session.dirty) + list(session.deleted):
        if isinstance(obj, (ContactPermission, BusinessActivity)):
            info["biz"].add(obj.business_id)
        elif isinstance(obj, DoNotContact):
            if obj.business_id:
                info["biz"].add(obj.business_id)
            if obj.phone:
                info["phone_norm"].add(normalize_phone(str(obj.phone)))
            if obj.email:
                info["email"].add(str(obj.email).lower())
            elif obj.domain:
                info["domain"].add(str(obj.domain).lower())
        elif isinstance(obj, EmailSuppression):
            (info["email"] if obj.org_id else info["s_email"]).add(str(obj.email or "").lower())
            if not obj.email and obj.domain:
                info["domain"].add(str(obj.domain).lower())
        elif isinstance(obj, PlatformOptOut):
            if obj.email:
                info["s_email"].add(str(obj.email).lower())
            if obj.phone_key:
                info["s_phone_key"].add(str(obj.phone_key))
        elif isinstance(obj, PhoneScreening):
            info["s_phone"].add(obj.number)
        elif isinstance(obj, BusinessRecord) and obj in session.dirty and not obj in session.new:
            state = inspect(obj)
            if any(attributes.get_history(obj, f, passive=attributes.PASSIVE_NO_INITIALIZE).has_changes() for f in _COMPANY_FIELDS if f in state.attrs):
                info["s_biz"].add(obj.id)


def _queue(session) -> None:
    session.flush()  # before_commit runs ahead of the commit's own flush, so what is pending is flushed (and gathered) first
    info = session.info.pop("cs", None)
    if not info:
        return
    from app.models.models import ContactStatus as C

    now = datetime.utcnow()
    conds = []
    if info["biz"]:
        conds.append(C.business_id.in_(list(info["biz"])))
    if info["phone_norm"]:
        conds.append(C.phone_norm.in_(list(info["phone_norm"])))
    if info["email"]:
        conds.append(C.email_norm.in_(list(info["email"])))
    for dom in info["domain"]:
        conds.append(C.email_norm.like(f"%@{dom}"))
    from sqlalchemy import or_

    if conds:  # this organisation's rows (row-level security keeps the select to them)
        session.execute(pg_insert(ContactStatusDirty).from_select(["org_id", "business_id", "why", "at"], select(C.org_id, C.business_id, literal("change"), literal(now))
                                                                  .where(or_(*conds))).on_conflict_do_nothing(index_elements=["org_id", "business_id"]))
    shared = [("phone", k) for k in info["s_phone"]] + [("phone_key", k) for k in info["s_phone_key"]] + [("email", k) for k in info["s_email"] if k] + \
             [("business", k) for k in info["s_biz"]]
    if shared:
        session.execute(pg_insert(ContactStatusSharedDirty).on_conflict_do_nothing(index_elements=["kind", "key"]),
                        [{"kind": k, "key": v, "at": now} for k, v in shared])


def install_hooks() -> None:
    from sqlalchemy import event
    from sqlalchemy.orm import Session

    if getattr(install_hooks, "done", False):
        return
    install_hooks.done = True
    event.listen(Session, "after_flush", lambda session, ctx: _gather(session))
    event.listen(Session, "before_commit", _queue)
    event.listen(Session, "after_rollback", lambda session: session.info.pop("cs", None))


install_hooks()
