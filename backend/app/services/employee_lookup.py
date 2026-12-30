"""D-22: staff figures for companies whose accounts were filed before the bulk accounts files we read (Companies House keeps those for 7 days).
A staff-number search in a named place queues the companies it left out for having no figure; each one's latest accounts are then read, slowly, in
the background. Free: it uses the saved Companies House key."""
from __future__ import annotations

import asyncio
import logging
import re
import time
from collections import deque
from typing import Any, Deque, Dict, List, Optional, Tuple

import httpx
from sqlalchemy import select, text

logger = logging.getLogger("employee_lookup")

SOURCE_ID = "ds_companies_house"
DOCUMENTS = "https://document-api.company-information.service.gov.uk/document/"
_DOC_ID = re.compile(r"/document/([A-Za-z0-9_-]+)/?$")  # the link's own host varies, so only the id is taken from it
PLACE_KEYS = ("areas", "towns", "postcode_prefixes", "local_authorities")
PER_SEARCH = 300
QUEUE_MAX = 2000
CALL_EVERY = 1.25  # seconds: 240 of the 600 calls Companies House allows a key in 5 minutes, when no directors run is using it
LEAST_SPARE = 10  # percent of those calls a directors run must leave free, or no staff figure is read beside it
CALLS_EACH = 2.2  # the filing list and one or two sets of accounts
TRIES = 3  # the newest accounts may be a scanned PDF with nothing to read, so older ones are tried
PAGE_MAX = 30_000_000
_QUEUE: Deque[str] = deque()
_WORKER: List[Optional[asyncio.Task]] = [None]

_CLAIM = text("""
INSERT INTO employee_lookups (registration_number, checked_at, outcome)
SELECT n, now() AT TIME ZONE 'utc', 'asked' FROM unnest(CAST(:numbers AS text[])) AS n
ON CONFLICT (registration_number) DO UPDATE SET checked_at = EXCLUDED.checked_at, outcome = 'asked'
WHERE employee_lookups.checked_at < now() AT TIME ZONE 'utc' - CASE employee_lookups.outcome
      WHEN 'asked' THEN interval '1 hour' WHEN 'failed' THEN interval '1 day' ELSE interval '90 days' END
RETURNING registration_number
""")


async def _source() -> Any:
    from app.core.tenancy import system_scope
    from app.database import AsyncSessionLocal
    from app.models.models import DataSource

    with system_scope():
        async with AsyncSessionLocal() as db:
            return (await db.execute(select(DataSource).where(DataSource.id == SOURCE_ID))).scalars().first()


async def _pace(source_id: str) -> Optional[float]:
    """Seconds between calls. A directors run going on the same key comes first: only half of what it leaves free is used, and None (don't read) when
    it leaves too little."""
    from app.core.tenancy import system_scope
    from app.database import AsyncSessionLocal
    from app.models.models import DataSourceRun
    from app.services.data_sources import people_interval

    with system_scope():
        async with AsyncSessionLocal() as db:
            runs = (await db.execute(select(DataSourceRun.cursor).where(DataSourceRun.source_id == source_id, DataSourceRun.status == "running"))).scalars().all()
    shares = [int(c.get("share") or 75) for c in runs if (c or {}).get("people")]
    if not shares:
        return CALL_EVERY
    spare = 100 - max(shares)
    return None if spare < LEAST_SPARE else max(CALL_EVERY, people_interval(100) * 100 / (spare / 2))


def minutes(pace: float) -> int:
    """About how long everything now waiting takes."""
    return max(1, round(len(_QUEUE) * CALLS_EACH * pace / 60))


async def queue_missing(db: Any, filters: Dict[str, Any]) -> Dict[str, int]:
    """Queues the companies this search left out for having no staff figure. {count, minutes} when some are being read because of it, else {}; never fails the search."""
    from app.services import business_records as BR

    f = filters or {}
    if (f.get("employees_min") is None and f.get("employees_max") is None) or f.get("include_no_employees") or not any(f.get(k) for k in PLACE_KEYS):
        return {}
    room = min(PER_SEARCH, QUEUE_MAX - len(_QUEUE))
    if room <= 0 or db.get_bind().dialect.name != "postgresql":
        return {}
    try:
        source = await _source()
        if source is None or not source.api_key:
            return {}
        pace = await _pace(source.id)
        if pace is None:
            return {}
        B = BR.BusinessRecord
        rest = BR.normalize_filters({k: v for k, v in f.items() if k not in ("employees_min", "employees_max")})

        async def no_count(_db, _w):
            return BR.BROADEN_BELOW

        not_asked = text("NOT EXISTS (SELECT 1 FROM employee_lookups l WHERE l.registration_number = business_records.registration_number "
                         "AND l.checked_at > now() AT TIME ZONE 'utc' - CASE l.outcome WHEN 'asked' THEN interval '1 hour' "
                         "WHEN 'failed' THEN interval '1 day' ELSE interval '90 days' END)")
        where, _n, _b = await BR.matching(db, rest, [B.employees.is_(None), B.registration_number.op("~")(BR._CH_NUMBER), not_asked], count=no_count, broaden=False)

        async def read():
            return list((await db.execute(select(B.registration_number).where(where).limit(room))).scalars())

        numbers, done = await BR._within(db, 3, read)
        n = await start(numbers, source) if done and numbers else 0
        return {"count": n, "minutes": minutes(pace)} if n else {}
    except Exception as err:
        logger.warning(f"[employee_lookup] not queued: {type(err).__name__}: {str(err)[:200]}")
        return {}


async def start(numbers: List[str], source: Any) -> int:
    """Claims these companies, so no other search or server process asks for them too, and sets the reader going."""
    from app.core.tenancy import system_scope
    from app.database import AsyncSessionLocal
    from app.services.data_sources import spawn

    with system_scope():
        async with AsyncSessionLocal() as db:
            mine = list((await db.execute(_CLAIM, {"numbers": sorted(set(numbers))})).scalars())
            await db.commit()
        _QUEUE.extend(mine)
        if mine and (_WORKER[0] is None or _WORKER[0].done()):
            _WORKER[0] = spawn(_work(source))
    return len(mine)


async def _accounts_page(client: httpx.AsyncClient, url: str) -> Optional[str]:
    """One filing as a web page; None when it was filed on paper or as a PDF only."""
    from app.services.data_source_connector import ConnectorError, KeyRejected, RateLimited, _retry_after

    async with client.stream("GET", f"{url}/content", headers={"Accept": "application/xhtml+xml"}, follow_redirects=True) as r:
        if r.status_code in (404, 406):
            return None
        if r.status_code == 429:
            raise RateLimited(_retry_after(r))
        if r.status_code == 401:
            raise KeyRejected("401 from the Companies House documents service")
        if r.status_code >= 400:
            raise ConnectorError(f"{r.status_code} from the Companies House documents service")
        page = bytearray()
        async for chunk in r.aiter_bytes():
            page += chunk
            if len(page) > PAGE_MAX:
                return None
    return page.decode("utf-8", "replace")


async def read_figure(source: Any, number: str, pacer: Any, client: httpx.AsyncClient) -> Optional[Tuple[int, Any]]:
    """(average employees, accounts date) from the newest accounts that can be read."""
    from app.services import accounts_employees as AE
    from app.services.data_source_connector import ConnectorError, KeyRejected, RateLimited, _retry_after

    await pacer.wait()
    r = await client.get(f"/company/{number}/filing-history", params={"category": "accounts", "items_per_page": 10})
    if r.status_code == 404:
        return None
    if r.status_code == 429:
        raise RateLimited(_retry_after(r))
    if r.status_code in (401, 403):
        raise KeyRejected(f"{r.status_code}: the API key was rejected")
    if r.status_code >= 400:
        raise ConnectorError(f"{r.status_code} from Companies House for {number}")
    items = r.json().get("items") or []
    filed = [(m.group(1), i) for i in items if (m := _DOC_ID.search(str((i.get("links") or {}).get("document_metadata") or "")))]
    if items and not filed:
        raise ConnectorError(f"no document link in the filing list of {number}")
    for doc, item in filed[:TRIES]:
        await pacer.wait()
        page = await _accounts_page(client, DOCUMENTS + doc)
        got = await asyncio.to_thread(AE.parse_employees, page) if page else None
        if got:
            return got[0], got[1] or AE._day(str((item.get("description_values") or {}).get("made_up_date") or ""))
    return None


async def _save(number: str, got: Optional[Tuple[int, Any]], outcome: str) -> None:
    from app.database import AsyncSessionLocal
    from app.services import accounts_employees as AE

    async with AsyncSessionLocal() as db:
        if got:
            await db.execute(AE._UPDATE, {"numbers": [number], "counts": [got[0]], "days": [got[1]]})
        await db.execute(text("INSERT INTO employee_lookups (registration_number, checked_at, outcome) VALUES (:n, now() AT TIME ZONE 'utc', :o) "
                              "ON CONFLICT (registration_number) DO UPDATE SET checked_at = EXCLUDED.checked_at, outcome = EXCLUDED.outcome"), {"o": outcome, "n": number})
        await db.commit()


async def _work(source: Any) -> None:
    from app.core.tenancy import system_scope
    from app.services import data_source_connector as connector

    pacer = connector.Pacer(CALL_EVERY)
    t0, found, read = time.monotonic(), 0, 0
    with system_scope():
        async with connector._client(source) as client:
            while _QUEUE:
                pace = await _pace(source.id)
                if pace is None:
                    logger.info("[employee_lookup] stopped: a directors run is using the key")
                    _QUEUE.clear()
                    return
                pacer.interval = pace
                number = _QUEUE.popleft()
                got, outcome = None, "failed"
                try:
                    got = await read_figure(source, number, pacer, client)
                    outcome = "found" if got else "none"
                except connector.RateLimited as err:
                    _QUEUE.appendleft(number)
                    await asyncio.sleep(err.wait)
                    continue
                except connector.KeyRejected as err:
                    logger.warning(f"[employee_lookup] stopped: {err}")
                    _QUEUE.clear()
                    return
                except Exception as err:
                    logger.warning(f"[employee_lookup] {number}: {type(err).__name__}: {str(err)[:160]}")
                try:
                    await _save(number, got, outcome)
                except Exception as err:
                    logger.warning(f"[employee_lookup] {number} not saved: {type(err).__name__}: {str(err)[:160]}")
                read, found = read + 1, found + bool(got)
    logger.info(f"[employee_lookup] {read} companies read, {found} staff figures found, {time.monotonic() - t0:.0f}s")
