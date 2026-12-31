"""Batch runs for a DataSource: work a list of search terms, one at a time, saving each result
into the shared BusinessRecord store (see models.py: DataSource/DataSourceRun).

CRUD for a source itself lives in app.api.admin_portal (same inline AsyncSessionLocal pattern as
every other staff-only screen there); this file is the run loop those Start/Pause/Resume/Stop
buttons actually drive, plus the watchdog that notices a run has stalled.

The loop is checkpointed (DataSourceRun.cursor holds the query list and how far through it the
run got) and re-reads its own row's status from the database before every single item -- so
Pause writes "paused" and the loop sees it and exits within one item, and Resume just starts a
new background task that continues from the same cursor instead of restarting the list.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import DataSource, DataSourceRun

logger = logging.getLogger("data_sources")

# asyncio only holds a WEAK reference to a task returned by create_task(); with nothing else
# referencing it, the garbage collector is free to destroy it mid-run at any point -- silently,
# no error, no log, it just stops. This set is that "something else" (the standard fix the
# asyncio docs themselves recommend), so a run reliably finishes its whole list instead of
# randomly dying a few items in.
_background_tasks: set = set()


def spawn(coro) -> asyncio.Task:
    task = asyncio.create_task(coro)
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)
    return task

STUCK_AFTER = timedelta(minutes=30)
ACTIVE_STATUSES = ("running", "paused")


async def latest_run(db: AsyncSession, source_id: str) -> Optional[DataSourceRun]:
    return (await db.execute(
        select(DataSourceRun).where(DataSourceRun.source_id == source_id).order_by(DataSourceRun.started_at.desc())
    )).scalars().first()


async def start_run(db: AsyncSession, source: DataSource, queries: List[str]) -> DataSourceRun:
    """Creates the run row and hands it to the background loop. Caller commits and is
    responsible for actually scheduling the right loop (run_bulk for a source with
    bulk_index_url configured, run_batch otherwise) as a background task via spawn() -- kept
    separate so the HTTP request returns immediately instead of waiting for the whole thing to
    finish. A bulk source needs no `queries` at all -- key + URL configured once is the whole
    setup; nothing to type at run time."""
    import uuid

    from app.services.data_source_connector import is_bulk

    bulk = is_bulk(source)
    if not bulk:
        queries = [q.strip() for q in queries if q.strip()]
        if not queries:
            raise ValueError("Give at least one search term to start a run with.")
    current = await latest_run(db, source.id)
    if current and current.status in ACTIVE_STATUSES:
        raise ValueError(f"A run is already {current.status} for this source -- stop it first.")
    cursor = {"bulk": True} if bulk else {"queries": queries, "index": 0, "total": len(queries)}
    run = DataSourceRun(id=f"dsr_{uuid.uuid4().hex[:16]}", source_id=source.id, status="running", cursor=cursor)
    db.add(run)
    source.run_state = "running"
    source.last_error = ""
    await db.flush()
    return run


async def _process_one(db: AsyncSession, source: DataSource, query: str, *, scope: str = "leadgen") -> bool:
    """True if a record was actually saved for this query."""
    from app.services import business_records

    if source.kind == "api":
        from app.services import data_source_connector as connector

        hits = await connector.search(source, query)
        if not hits:
            return False
        profile = await connector.fetch_profile(source, hits[0])
        if not profile.get("name") and not profile.get("registration_number"):
            return False
        trust = (source.config or {}).get("trust_tier", "scraped")
        await business_records.upsert(db, source_id=source.id, source_type=source.kind, confidence_tier=trust, data=profile)
        return True
    from app.services import data_source_scraper

    profile = await data_source_scraper.run_source(db, source, query, scope=scope)
    if not profile:
        return False
    trust = (source.config or {}).get("trust_tier", "scraped")
    await business_records.upsert(db, source_id=source.id, source_type="scrape", confidence_tier=trust, data=profile)
    return True


async def run_batch(run_id: str) -> None:
    """The actual background loop -- runs detached from any HTTP request, so it opens its own
    sessions throughout rather than reusing the one from whichever endpoint started/resumed it."""
    from app.core.tenancy import system_scope
    from app.database import AsyncSessionLocal

    with system_scope():
        async with AsyncSessionLocal() as db:
            run = (await db.execute(select(DataSourceRun).where(DataSourceRun.id == run_id))).scalars().first()
            if not run or run.status != "running":
                return
            source = (await db.execute(select(DataSource).where(DataSource.id == run.source_id))).scalars().first()
            if not source:
                return
        cursor: Dict[str, Any] = dict(run.cursor or {})
        queries, total = cursor.get("queries") or [], cursor.get("total") or 0
        delay = max(0, source.min_delay_ms or 0) / 1000.0

        i = cursor.get("index", 0)
        while i < len(queries):
            query = queries[i]
            logger.info(f"[data_sources] {source.name} run {run_id}: ({i + 1}/{total}) looking up \"{query}\"")
            async with AsyncSessionLocal() as db:
                live = (await db.execute(select(DataSourceRun).where(DataSourceRun.id == run_id))).scalars().first()
                if not live or live.status != "running":
                    return  # paused or stopped elsewhere -- stop cleanly, cursor already saved
                try:
                    saved = await _process_one(db, source, query)
                except Exception as err:
                    logger.warning(f"[data_sources] {source.name} run {run_id} item '{query}' failed: {err}")
                    saved = False
                i += 1
                live.cursor = {**cursor, "index": i, "current": query}
                live.records_found += 1
                if saved:
                    live.records_new += 1
                live.updated_at = datetime.utcnow()
                logger.info(f"[data_sources] {source.name} run {run_id}: \"{query}\" -> {'saved' if saved else 'nothing found'}")
                if i >= len(queries):
                    live.status = "done"
                    live.finished_at = datetime.utcnow()
                    src = (await db.execute(select(DataSource).where(DataSource.id == source.id))).scalars().first()
                    if src:
                        src.run_state = "idle"
                    logger.info(f"[data_sources] {source.name} run {run_id}: done -- {live.records_new} new of {total} looked up.")
                await db.commit()
            if delay and i < len(queries):
                await asyncio.sleep(delay)


BULK_BATCH_SIZE = 500


async def _alert_failed(name: str, run_id: str, reason: str) -> None:
    """Tells staff at once that a register's update failed (alert_staff keeps one email per cause), so it is not found only when the page
    says "Last update failed" or three days later as a late register."""
    try:
        from app.services.ai_errors import alert_staff

        await alert_staff("DS-03", f"{name}: the update failed. {reason[:300]} It is tried again by itself at the next check; "
                          "if it keeps failing, open Data sources and press Resume or start it again.", ref=run_id)
    except Exception as err:  # the alert is a convenience; the failed state is already saved
        logger.warning(f"[data_sources] could not alert staff about the failed update of {name}: {err}")


async def _alert_people_stopped(name: str, run_id: str, reason: str) -> None:
    try:
        from app.services.ai_errors import alert_staff

        await alert_staff("DS-01", f"{name}: reading directors stopped. {reason[:300]} Fix the cause, then start it again on Data sources.", ref=run_id)
    except Exception as err:  # the alert is a convenience; the failed state is already saved
        logger.warning(f"[data_sources] could not alert staff that {name} stopped: {err}")


async def run_bulk(run_id: str) -> None:
    """The background loop for a bulk-file source: streams every row the provider's own download
    publishes, in batches, with no company name ever typed by staff. Checks its own row's status
    between batches the same way run_batch does, so Pause/Stop work the same way. The saved row count
    (cursor bulk_done) lets Resume and a restart skip past the rows already saved: the file is
    downloaded and read again, but nothing before that row is written a second time."""
    from app.core.tenancy import system_scope
    from app.database import AsyncSessionLocal
    from app.services import business_records
    from app.services import data_source_connector as connector

    with system_scope():
        async with AsyncSessionLocal() as db:
            run = (await db.execute(select(DataSourceRun).where(DataSourceRun.id == run_id))).scalars().first()
            if not run or run.status != "running":
                return
            source = (await db.execute(select(DataSource).where(DataSource.id == run.source_id))).scalars().first()
            if not source:
                return
            resume_at = int((run.cursor or {}).get("bulk_done") or 0)  # rows a stopped pass already saved: the file is skipped past them, not saved again
            if not resume_at:
                run.records_found = run.records_new = run.records_updated = 0
            await db.commit()

        async def _finish(status: str, error: str = "") -> None:
            async with AsyncSessionLocal() as finish_db:
                live = (await finish_db.execute(select(DataSourceRun).where(DataSourceRun.id == run_id))).scalars().first()
                if live:
                    live.status, live.error_message = status, error[:500]
                    live.finished_at = datetime.utcnow()
                src = (await finish_db.execute(select(DataSource).where(DataSource.id == source.id))).scalars().first()
                if src:
                    src.run_state, src.last_error = ("error" if error else "idle"), error[:500]
                await finish_db.commit()

        processed = resume_at
        seen = 0
        batch: List[Dict[str, Any]] = []
        match_companies = bool((source.config or {}).get("bulk_match_companies"))  # e.g. the ICO register joins Companies House companies
        try:
            async for mapped in connector.stream_bulk_rows(source):
                seen += 1
                if seen <= resume_at:
                    continue
                batch.append(mapped)
                if len(batch) < BULK_BATCH_SIZE:
                    continue
                async with AsyncSessionLocal() as db:
                    live = (await db.execute(select(DataSourceRun).where(DataSourceRun.id == run_id))).scalars().first()
                    if not live or live.status != "running":
                        return  # paused or stopped elsewhere
                    saved = await business_records.bulk_upsert(db, source_id=source.id, rows=batch, match_companies=match_companies)
                    processed += len(batch)
                    live.records_found, live.records_new = processed, live.records_new + saved
                    live.records_updated = (live.records_updated or 0) + (len(batch) - saved)
                    live.cursor = {**(live.cursor or {}), "bulk_done": processed}
                    live.updated_at = datetime.utcnow()
                    await db.commit()
                logger.info(f"[data_sources] {source.name} bulk run {run_id}: {processed} processed so far")
                batch = []
            if batch:
                async with AsyncSessionLocal() as db:
                    live = (await db.execute(select(DataSourceRun).where(DataSourceRun.id == run_id))).scalars().first()
                    if live and live.status == "running":
                        saved = await business_records.bulk_upsert(db, source_id=source.id, rows=batch, match_companies=match_companies)
                        processed += len(batch)
                        live.records_found, live.records_new = processed, live.records_new + saved
                        live.records_updated = (live.records_updated or 0) + (len(batch) - saved)
                        await db.commit()
        except Exception as err:
            logger.error(f"[data_sources] bulk import for {source.name} failed: {err}")
            await _finish("error", str(err) or err.__class__.__name__)
            await _alert_failed(source.name, run_id, str(err) or err.__class__.__name__)
            return
        await _finish("done")
        logger.info(f"[data_sources] {source.name} bulk run {run_id}: done -- {processed} row(s) processed.")
        from app.services import trading_places

        if source.id in trading_places.REGISTERS:
            try:
                await trading_places.refresh()
            except Exception as err:
                logger.error(f"[data_sources] trading addresses not worked out after {source.name}: {err}")


# ── The people job: read each company's directors (and owners) from the registry in the background ──────────────
PEOPLE_BATCH = 25
PEOPLE_QUEUE = 500  # companies found per search of the store: the search is slow on millions of rows, so it is not made for every batch
PEOPLE_MAX_LIMIT = 6_000_000
REGISTRY_CALLS_PER_5_MIN = 600  # Companies House's own limit for one key


def people_interval(share: int) -> float:
    """Seconds between calls so the job uses only `share` percent of the registry's 600 calls per 5 minutes; the rest is left for people
    opening companies in the app."""
    share = max(10, min(int(share or 75), 100))
    return 300.0 / (REGISTRY_CALLS_PER_5_MIN * share / 100.0)


EXTRAS_CALLS = 2.4  # profile + filing history, plus charges or insolvency for the minority that have them


def people_calls(owners: bool, extras: bool = False) -> float:
    return 1 + (1 if owners else 0) + (EXTRAS_CALLS if extras else 0)


def people_days(limit: int, share: int, owners: bool, extras: bool = False) -> float:
    """About how many days a job of this size takes."""
    calls = int(limit) * people_calls(owners, extras)
    return calls / (REGISTRY_CALLS_PER_5_MIN * 12 * 24 * max(10, min(int(share or 75), 100)) / 100.0)


def _parse_shard(shard_index: Optional[int], shard_total: Optional[int]):
    """Validates an optional (shard_index, shard_total) pair so multiple machines never overlap."""
    if shard_index is None and shard_total is None:
        return None, None
    if shard_index is None or shard_total is None:
        raise ValueError("Set both shard_index and shard_total together, or leave both empty.")
    idx, total = int(shard_index), int(shard_total)
    if total < 2 or total > 64:
        raise ValueError("shard_total must be between 2 and 64.")
    if idx < 0 or idx >= total:
        raise ValueError(f"shard_index must be between 0 and {total - 1}.")
    return idx, total


async def start_people_run(db: AsyncSession, source: DataSource, *, limit: int, share: int = 75, owners: bool = False, priority: str = "",
                           extras: bool = False, shard_index: Optional[int] = None, shard_total: Optional[int] = None) -> DataSourceRun:
    """Creates the run row for the people job (the caller commits, then spawns run_people). Same one-run-at-a-time rule as any source."""
    import uuid

    cfg = source.config or {}
    if not cfg.get("officers_endpoint"):
        raise ValueError("This source has no officers_endpoint, so there are no people to read.")
    if not source.api_key:
        raise ValueError("Save this source's API key first.")
    limit = int(limit or 0)
    if limit < 1 or limit > PEOPLE_MAX_LIMIT:
        raise ValueError(f"Choose how many companies to read, from 1 to {PEOPLE_MAX_LIMIT:,}.")
    shard_index, shard_total = _parse_shard(shard_index, shard_total)
    current = await latest_run(db, source.id)
    if current and current.status in ACTIVE_STATUSES:
        raise ValueError(f"A run is already {current.status} for this source -- stop it first.")
    if extras and db.get_bind().dialect.name == "postgresql":
        from sqlalchemy import text

        ready = (await db.execute(text("SELECT to_regclass('ix_business_records_registry_todo') IS NOT NULL "
                                       "OR (SELECT COALESCE(MAX(reltuples), 0) < 200000 FROM pg_class WHERE relname = 'business_records')"))).scalar()
        if not ready:
            raise ValueError("The full-read queue index is not built yet. On the server run: CREATE INDEX CONCURRENTLY IF NOT EXISTS "
                             "ix_business_records_registry_todo ON business_records (rank_score DESC NULLS LAST, id) WHERE registry_read_at IS NULL;")
    cursor = {"people": True, "job": "people", "limit": limit, "total": limit, "share": max(10, min(int(share or 75), 100)), "owners": bool(owners),
              "extras": bool(extras), "failed": 0, "waiting": "", "priority": parse_priority(priority)}
    if shard_total is not None:
        cursor["shard_index"] = shard_index
        cursor["shard_total"] = shard_total
    run = DataSourceRun(id=f"dsr_{uuid.uuid4().hex[:16]}", source_id=source.id, status="running", cursor=cursor)
    db.add(run)
    source.run_state = "running"
    source.last_error = ""
    await db.flush()
    return run


def parse_priority(raw) -> list:
    """Postcode districts to read first, from "BN1, bn3 BN5" to ["BN1", "BN3", "BN5"]. Anything that is not a district is refused."""
    import re

    out: list = []
    for d in re.split(r"[\s,;]+", str(raw or "").upper()):
        if not d:
            continue
        if not re.fullmatch(r"[A-Z]{1,2}[0-9]{1,2}[A-Z]?", d):
            raise ValueError(f"\"{d}\" is not a postcode district. Use things like BN1, BN3, SW1A.")
        if d not in out:
            out.append(d)
    if len(out) > 60:
        raise ValueError("Choose at most 60 districts to read first.")
    return out


def _people_todo(skip: set, districts: Optional[list] = None, extras: bool = False,
                 shard_index: Optional[int] = None, shard_total: Optional[int] = None):
    """The companies still to read: active, with a real registry number, never read, best-ranked first. With `districts`, only companies in those
    postcode districts: the job reads them first, then carries on with everyone else. With `shard_index`/`shard_total`, only this machine's hash slice."""
    from sqlalchemy import text

    from app.models.models import BusinessRecord as B

    todo = B.registry_read_at.is_(None) if extras else B.people_checked_at.is_(None)  # with extras: every company not yet read in full
    q = select(B).where(todo, B.confidence_tier == "verified_registry", B.status.ilike("active%"),
                        B.registration_number.op("~")("^[A-Z0-9]{8}$"))
    if shard_index is not None and shard_total is not None and shard_total > 1:
        q = q.where(text("(hashtext(business_records.registration_number) & 2147483647) % :shard_total = :shard_index")
                    .bindparams(shard_total=int(shard_total), shard_index=int(shard_index)))
    if districts:
        from sqlalchemy import func, or_

        letters = sorted({"".join(c for c in d if c.isalpha())[:2] for d in districts})  # BN, SW: lets the postcode index narrow it before the exact check
        q = q.where(or_(*[B.postcode.like(f"{p}%") for p in letters]), func.split_part(func.upper(B.postcode), " ", 1).in_(districts))
    if skip:
        q = q.where(B.id.notin_(skip))
    return q.order_by(B.rank_score.desc().nullslast(), B.id)


OUTAGE_WAITS = (60, 120, 300)  # seconds between tries while the registry can't be reached; the last one repeats
CRASH_WAIT = 30
_live_people: set = set()  # run ids with a loop in this process


def _refused_by_database(err: Exception) -> bool:
    """The database answered and refused the data, as opposed to being away, restarting or deadlocked."""
    from sqlalchemy.exc import DBAPIError, InterfaceError, OperationalError

    return isinstance(err, DBAPIError) and not isinstance(err, (OperationalError, InterfaceError)) and not err.connection_invalidated


async def run_people(run_id: str) -> None:
    """Keeps one people run going until it is finished, paused or stopped. An unexpected error (a database restart, a deadlock) starts the loop
    again from the saved counts. After one, companies are read singly for a while so a company the database refuses is found and passed over."""
    if run_id in _live_people:
        return
    _live_people.add(run_id)
    state: Dict[str, Any] = {"skip": set(), "batch": [], "single": 0}
    try:
        while True:
            try:
                await _people_loop(run_id, state)
                return
            except Exception as err:
                logger.error(f"[data_sources] people run {run_id} hit an error and tries again in {CRASH_WAIT}s: {err}")
                if len(state["batch"]) == 1 and _refused_by_database(err):
                    state["skip"].update(state["batch"])
                state["batch"], state["single"] = [], PEOPLE_BATCH
                await asyncio.sleep(CRASH_WAIT)
    finally:
        _live_people.discard(run_id)


async def revive_people_runs() -> int:
    """Starts the loop again for a people run that says "running" but has no loop in this process. Paused, stopped, failed and stuck runs are left alone."""
    from app.core.tenancy import system_scope
    from app.database import AsyncSessionLocal

    with system_scope():
        async with AsyncSessionLocal() as db:
            runs = (await db.execute(select(DataSourceRun).where(DataSourceRun.status == "running"))).scalars().all()
            dead = [r.id for r in runs if (r.cursor or {}).get("people") and r.id not in _live_people]
        for run_id in dead:
            spawn(run_people(run_id))
    return len(dead)


async def start_full_read_when_due() -> int:
    """Once a directors run has read every waiting company, starts the full read (profile, filing history, charges, insolvency) by itself.
    A run that was stopped, or that ended at its chosen number, starts nothing. If the full read can't start, staff are told and it is tried again."""
    from app.core.tenancy import system_scope
    from app.database import AsyncSessionLocal

    started: List[str] = []
    with system_scope():
        async with AsyncSessionLocal() as db:
            sources = (await db.execute(select(DataSource).where(DataSource.kind == "api", DataSource.status == "active"))).scalars().all()
            for source in [s for s in sources if (s.config or {}).get("officers_endpoint")]:
                runs = (await db.execute(select(DataSourceRun).where(DataSourceRun.source_id == source.id)
                                         .order_by(DataSourceRun.started_at.desc()).limit(20))).scalars().all()
                last = next((r for r in runs if (r.cursor or {}).get("people")), None)
                if not last or last.status != "done" or not last.cursor.get("all_read") or last.cursor.get("extras") or runs[0].status in ACTIVE_STATUSES:
                    continue
                try:
                    run = await start_people_run(db, source, limit=PEOPLE_MAX_LIMIT, share=last.cursor.get("share") or 75,
                                                 priority=" ".join(last.cursor.get("priority") or []), extras=True,
                                                 shard_index=last.cursor.get("shard_index"), shard_total=last.cursor.get("shard_total"))
                except ValueError as err:
                    await _alert_people_stopped(source.name, last.id, f"The directors are all read, but the full details could not start: {err}")
                    continue
                started.append(run.id)
            await db.commit()
        for run_id in started:
            spawn(run_people(run_id))
    return len(started)


async def _people_loop(run_id: str, state: Dict[str, Any]) -> None:
    """The background loop for the people job. Reads one company at a time at a steady pace under the registry's limit, saves its officers
    (and owners) on the company, and marks it read even when it had none. Checks the run's status before every batch, so Pause and Stop
    work within seconds; starting again carries on from the next unread company because the mark on each company is the checkpoint."""
    from app.core.tenancy import system_scope
    from app.database import AsyncSessionLocal
    from app.services import business_records
    from app.services import company_contacts as CC
    from app.services import data_source_connector as connector
    from app.services import registry_docs
    from app.models.models import BusinessRecord

    with system_scope():
        async with AsyncSessionLocal() as db:
            run = (await db.execute(select(DataSourceRun).where(DataSourceRun.id == run_id))).scalars().first()
            if not run or run.status != "running":
                return
            source = (await db.execute(select(DataSource).where(DataSource.id == run.source_id))).scalars().first()
            if not source:
                return
        cursor: Dict[str, Any] = dict(run.cursor or {})
        limit, owners, extras = int(cursor.get("limit") or 0), bool(cursor.get("owners")), bool(cursor.get("extras"))
        shard_index, shard_total = cursor.get("shard_index"), cursor.get("shard_total")
        interval = people_interval(cursor.get("share") or 75)  # per call: the pacer spaces every call, however many a company needs
        done, with_people, none_found, failed = int(run.records_found or 0), int(run.records_new or 0), int(run.records_updated or 0), int(cursor.get("failed") or 0)
        skip: set = state["skip"]
        unreached: set = set()  # companies in the current streak of failures that never got through to the registry
        outages = 0
        queue: list = []
        priority = list(cursor.get("priority") or [])  # districts to read first (for example the BN areas)
        in_a_row = 0
        note = str(cursor.get("note") or "")  # the registry's latest reply that mattered, shown on the page

        all_read = False

        async def _finish(status: str, error: str = "") -> None:
            async with AsyncSessionLocal() as fdb:
                live = (await fdb.execute(select(DataSourceRun).where(DataSourceRun.id == run_id))).scalars().first()
                if live:
                    live.cursor = {**(live.cursor or {}), "all_read": all_read}
                    live.status, live.error_message, live.finished_at = status, error[:500], datetime.utcnow()
                src = (await fdb.execute(select(DataSource).where(DataSource.id == source.id))).scalars().first()
                if src:
                    src.run_state, src.last_error = ("error" if error else "idle"), error[:500]
                await fdb.commit()

        pacer = connector.Pacer(interval)  # one for the whole run, so batches never bunch calls at their edges
        while done < limit:
            wait, fatal, last = 0.0, "", ""
            async with AsyncSessionLocal() as db:
                live = (await db.execute(select(DataSourceRun).where(DataSourceRun.id == run_id))).scalars().first()
                if not live or live.status != "running":
                    return  # paused or stopped elsewhere
                if not queue:
                    queue = list((await db.execute(_people_todo(skip, priority or None, extras, shard_index=shard_index, shard_total=shard_total)
                                                   .with_only_columns(BusinessRecord.id)
                                                   .limit(min(PEOPLE_QUEUE, limit - done)))).scalars().all())
                if not queue and priority:
                    priority = []  # every company in the chosen districts is read: carry on with the best-ranked companies everywhere
                    note = f"{datetime.utcnow():%H:%M} UTC: the chosen districts are done, now reading the best-ranked companies everywhere"
                    continue
                if not queue:
                    all_read = True
                    break
                size = min(1 if state["single"] else PEOPLE_BATCH, limit - done)
                ids, queue = queue[:size], queue[size:]
                state["batch"] = ids
                unread = BusinessRecord.registry_read_at.is_(None) if extras else BusinessRecord.people_checked_at.is_(None)
                found = {b.id: b for b in (await db.execute(select(BusinessRecord).where(BusinessRecord.id.in_(ids), unread))).scalars().all()}
                rows = [found[i] for i in ids if i in found]  # one a user opened since the search is already read
                if not rows:
                    continue
                # Companies are read side by side; the pacer hands out call slots evenly, so a slow reply never holds up the next call.
                # Once the registry says slow down or rejects the key, the pacer is halted and calls not yet made give up.
                if pacer.halted:
                    pacer = connector.Pacer(interval)

                async def _read(biz):
                    officers = not extras or CC.people_stale(biz)  # a full read skips officers read in the last 90 days
                    for attempt in (0, 1):
                        try:
                            return biz, await connector.fetch_people(source, biz.registration_number, owners=owners, extras=extras,
                                                                     officers=officers, pacer=pacer), None
                        except connector.Halted:
                            return biz, None, None
                        except (connector.RateLimited, connector.KeyRejected) as err:
                            pacer.halt()
                            return biz, None, err
                        except connector.ConnectorError as err:
                            if attempt == 0 and not pacer.halted:
                                await asyncio.sleep(2.0)  # a dropped connection or name lookup often works a moment later
                                continue
                            return biz, None, err
                    return biz, None, None

                results = await asyncio.gather(*[_read(biz) for biz in rows])
                for biz, got, err in results:
                    if err is None and got is None:
                        continue  # not started: the run was halted first, it is read next time
                    if isinstance(err, connector.RateLimited):
                        wait = max(wait, err.wait)
                        note = f"{datetime.utcnow():%H:%M} UTC: the registry said slow down (429), waiting {int(err.wait)}s"
                        continue
                    if isinstance(err, connector.KeyRejected):
                        fatal = str(err)
                        continue
                    if err is not None:
                        failed += 1
                        in_a_row += 1
                        skip.add(biz.id)
                        if isinstance(err, connector.Unreachable):
                            unreached.add(biz.id)
                        note = f"{datetime.utcnow():%H:%M} UTC: {biz.registration_number} failed: {str(err)[:120]}"
                        logger.warning(f"[data_sources] people run {run_id}: {biz.registration_number} failed: {err}")
                        continue
                    in_a_row = outages = 0
                    unreached.clear()
                    if "officers" in got:
                        for o in got["officers"]:
                            o["v"] = CC.PEOPLE_V
                        biz.officers = got["officers"]
                        biz.people_checked_at = datetime.utcnow()
                    people = biz.officers or []
                    if owners:
                        biz.significant_control = got.get("significant_control") or []
                    await registry_docs.save(db, biz.registration_number, got.get("docs") or {}, source_id=source.id)
                    if extras:
                        biz.registry_read_at = datetime.utcnow()
                    business_records.refresh_rank(biz)
                    done += 1
                    with_people, none_found = with_people + (1 if people else 0), none_found + (0 if people else 1)
                    last = biz.name
                outage = in_a_row >= 10 and not fatal
                if outage:  # the registry or the network is down: wait and read them again, a real outage never costs a company its turn
                    wait = max(wait, OUTAGE_WAITS[min(outages, len(OUTAGE_WAITS) - 1)])
                    outages, in_a_row, failed = outages + 1, 0, failed - len(unreached)
                    skip -= unreached
                    unreached.clear()
                    note = f"{datetime.utcnow():%H:%M} UTC: the registry can't be reached, trying again in {int(wait)}s"
                if wait:
                    queue = []  # companies not reached before the wait are found again
                live.records_found, live.records_new, live.records_updated = done, with_people, none_found
                live.cursor = {**cursor, "failed": failed, "current": last or (cursor.get("current") or ""), "waiting": "the registry to answer again" if outage else "the registry's limit" if wait else "", "note": note}
                live.updated_at = datetime.utcnow()
                await db.commit()
                state["single"] = max(0, state["single"] - 1)
            if fatal:
                logger.error(f"[data_sources] people run {run_id} stopped after {done} read: {fatal}")
                await _finish("error", fatal)
                await _alert_people_stopped(source.name, run_id, fatal)
                return
            if wait:
                logger.warning(f"[data_sources] people run {run_id}: {'the registry cannot be reached' if outage else 'at the registry limit'}, waiting {wait:.0f}s")
                await asyncio.sleep(wait)
            if done and done % 1000 < PEOPLE_BATCH:
                logger.warning(f"[data_sources] people run {run_id}: {done} of {limit} read")
        await _finish("done")
        logger.info(f"[data_sources] people run {run_id}: done -- {done} read, {with_people} with people, {none_found} with none, {failed} failed.")


async def pause_run(db: AsyncSession, source: DataSource) -> Optional[DataSourceRun]:
    run = await latest_run(db, source.id)
    if run and run.status == "running":
        run.status = "paused"
        source.run_state = "paused"
    return run


async def resume_run(db: AsyncSession, source: DataSource) -> Optional[DataSourceRun]:
    run = await latest_run(db, source.id)
    if run and run.status in ("paused", "stuck"):  # stuck = the loop died; the per-company mark means it carries on where it left off
        run.status = "running"
        source.run_state = "running"
        await db.flush()
        c = run.cursor or {}
        spawn(run_people(run.id) if c.get("people") else run_bulk(run.id) if c.get("bulk") else run_batch(run.id))
    return run


async def stop_run(db: AsyncSession, source: DataSource) -> Optional[DataSourceRun]:
    run = await latest_run(db, source.id)
    if run and (run.status in ACTIVE_STATUSES or run.status == "stuck"):
        run.status = "done"
        run.finished_at = datetime.utcnow()
        source.run_state = "idle"
    return run


async def recover_after_restart() -> int:
    """A run lives in this process, so a restart or rebuild ends it while the database still says "running" (it would sit there for
    STUCK_AFTER, then be flagged stuck). A people run keeps a checkpoint on every company it reads and a bulk run on every saved batch,
    so both carry on by themselves; a batch run is paused for Resume."""
    from app.core.tenancy import system_scope
    from app.database import AsyncSessionLocal

    again = 0
    with system_scope():
        async with AsyncSessionLocal() as db:
            runs = (await db.execute(select(DataSourceRun).where(DataSourceRun.status == "running"))).scalars().all()
            for run in runs:
                cursor = run.cursor or {}
                if cursor.get("people") or cursor.get("bulk"):  # a bulk run carries on from its saved row count (bulk_done)
                    again += 1
                    spawn(run_people(run.id) if cursor.get("people") else run_bulk(run.id))
                    continue
                run.status = "paused"
                source = (await db.execute(select(DataSource).where(DataSource.id == run.source_id))).scalars().first()
                if source:
                    source.run_state = "paused"
                    source.last_error = "The server restarted while this was running. Press Resume to carry on."
            await db.commit()
    return again


BULK_STUCK_AFTER = timedelta(hours=3)  # one file alone can take a while to download with no commit in between


async def check_stuck_runs(db: AsyncSession) -> List[str]:
    """Any run still "running" with no progress for STUCK_AFTER (longer for a bulk run -- see
    BULK_STUCK_AFTER) is marked stuck, its source is auto-paused, and staff are emailed once (see
    ai_errors.alert_staff's own de-dup) -- the same "never let one bad actor silently block
    everything" discipline platform_balances.py already applies to provider balance checks."""
    cutoff = datetime.utcnow() - STUCK_AFTER
    bulk_cutoff = datetime.utcnow() - BULK_STUCK_AFTER
    runs = (await db.execute(select(DataSourceRun).where(DataSourceRun.status == "running"))).scalars().all()
    runs = [r for r in runs if r.updated_at and r.updated_at < (bulk_cutoff if (r.cursor or {}).get("bulk") else cutoff)]
    flagged: List[str] = []
    for run in runs:
        run.status = "stuck"
        source = (await db.execute(select(DataSource).where(DataSource.id == run.source_id))).scalars().first()
        if source:
            threshold = BULK_STUCK_AFTER if (run.cursor or {}).get("bulk") else STUCK_AFTER
            source.run_state = "stuck"
            source.last_error = f"Run {run.id} made no progress for over {int(threshold.total_seconds() // 60)} minutes."
            flagged.append(source.name)
            try:
                from app.services.ai_errors import alert_staff

                await alert_staff("DS-01", f"{source.name}: {source.last_error}", ref=run.id)
            except Exception as err:  # the alert is a convenience; pausing the run matters more
                logger.warning(f"[data_sources] could not alert staff about {source.name}: {err}")
    if flagged:
        await db.commit()
    return flagged


# -- scheduled refresh of the official registers --------------------------------------------------------------------------------------
# How often each register is loaded again, in days. A source not listed here is only loaded when staff start it.
REFRESH_EVERY_DAYS = {"ds_food_hygiene": 7, "ds_ico": 7, "ds_charity_commission": 30, "ds_bcorp": 7}
LATE_GRACE_DAYS = 3  # a scheduled load that is this long overdue is late: staff are told


def last_loaded(source: DataSource, runs: List[DataSourceRun]) -> Optional[datetime]:
    done = [r.finished_at for r in runs if r.status == "done" and r.finished_at]
    return max([d for d in [source.last_synced_at, *done] if d], default=None)


async def refresh_due(db: AsyncSession) -> Dict[str, List[str]]:
    """Starts the load of every scheduled register whose last full load is older than its schedule (REFRESH_EVERY_DAYS). A load a restart
    paused is carried on rather than started again. Staff get one alert naming every register that is more than LATE_GRACE_DAYS overdue
    anyway (a download that keeps failing, a source switched off). Returns {"started": [...], "late": [...]} (source names)."""
    from app.services.data_source_connector import bulk_mode, is_bulk

    now = datetime.utcnow()
    started: List[str] = []
    late: List[str] = []
    to_spawn: List[str] = []
    for source_id, days in REFRESH_EVERY_DAYS.items():
        source = (await db.execute(select(DataSource).where(DataSource.id == source_id))).scalars().first()
        if not source or not is_bulk(source) or bulk_mode(source) == "folder":  # a folder source has no link to fetch again
            continue
        runs = list((await db.execute(select(DataSourceRun).where(DataSourceRun.source_id == source_id)
                                      .order_by(DataSourceRun.started_at.desc()).limit(20))).scalars().all())
        loaded = last_loaded(source, runs)
        age = (now - loaded) if loaded else None
        if age is None or age >= timedelta(days=days + LATE_GRACE_DAYS):
            late.append(source.name)
        if source.status == "disabled" or (age is not None and age < timedelta(days=days)):
            continue
        current = runs[0] if runs else None
        if current and current.status == "running":
            continue
        if current and current.status in ("paused", "stuck") and (current.cursor or {}).get("bulk"):
            current.status, source.run_state, source.last_error = "running", "running", ""
            to_spawn.append(current.id)
        else:
            try:
                run = await start_run(db, source, [])
            except ValueError as err:
                logger.warning(f"[data_sources] scheduled load of {source.name} not started: {err}")
                continue
            to_spawn.append(run.id)
        started.append(source.name)
    await db.commit()  # the loop reads its run row in its own session, so the row has to be saved first
    for run_id in to_spawn:
        spawn(run_bulk(run_id))
    if late:
        try:
            from app.services.ai_errors import alert_staff

            await alert_staff("DS-02", "Late register update: " + ", ".join(sorted(late)) + ". Each is past its refresh schedule "
                              "(weekly for the Food Hygiene and ICO registers, monthly for the Charity Commission).", ref=",".join(sorted(late)))
        except Exception as err:
            logger.warning(f"[data_sources] could not alert staff about late registers: {err}")
    return {"started": started, "late": late}
