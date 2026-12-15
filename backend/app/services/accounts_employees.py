"""Average number of employees from Companies House filed accounts (iXBRL tag AverageNumberEmployeesDuringPeriod), stored on business_records.

The bulk accounts files are zips of one iXBRL page per filing, named Prod223_<n>_<company number>_<accounts date>.html. Only the current period's
figure for the whole company is read (a figure broken down by group or class is skipped), and a newer accounts date replaces an older one.
"""
from __future__ import annotations

import logging
import os
import re
import zipfile
from datetime import date, datetime
from typing import Any, Dict, Iterator, List, Optional, Tuple

from sqlalchemy import text

logger = logging.getLogger("accounts_employees")

TAG = re.compile(r"AverageNumber(?:Of)?Employees(?:DuringPeriod)?", re.I)
_FACT = re.compile(r"<ix:nonFraction\b([^>]*)>(.*?)</ix:nonFraction>", re.I | re.S)
_CTX = re.compile(r"<xbrli:context\b[^>]*\bid=\"([^\"]+)\"[^>]*>(.*?)</xbrli:context>", re.I | re.S)
_NAME_FILE = re.compile(r"_([0-9A-Z]{8})_(\d{8})\.(?:html?|xml|xhtml)$", re.I)


def _attr(attrs: str, name: str) -> str:
    m = re.search(rf"\b{name}=\"([^\"]*)\"", attrs, re.I)
    return m.group(1) if m else ""


def _day(text_value: str) -> Optional[date]:
    try:
        return datetime.strptime(text_value.strip()[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def parse_employees(page: str) -> Optional[Tuple[int, Optional[date]]]:
    """(average employees, the period's end date) for the whole company, or None when the accounts carry no such figure."""
    contexts: Dict[str, Tuple[Optional[date], bool]] = {}
    for cid, body in _CTX.findall(page):
        end = re.search(r"<xbrli:(?:endDate|instant)>([^<]+)<", body, re.I)
        contexts[cid] = (_day(end.group(1)) if end else None, bool(re.search(r"<xbrldi:explicitMember|<xbrldi:typedMember", body, re.I)))
    best: Optional[Tuple[int, Optional[date]]] = None
    for attrs, inner in _FACT.findall(page):
        if not TAG.search(_attr(attrs, "name")):
            continue
        end, split = contexts.get(_attr(attrs, "contextRef"), (None, False))
        if split:
            continue
        digits = re.sub(r"<[^>]+>|[^0-9.]", "", inner)
        if _attr(attrs, "format").endswith("zerodash") or digits in ("", "."):
            digits = "0" if _attr(attrs, "format").endswith("zerodash") else ""
        if not digits:
            continue
        try:
            count = int(round(float(digits) * (10 ** int(_attr(attrs, "scale") or 0))))
        except (ValueError, OverflowError):
            continue
        if _attr(attrs, "sign") == "-" or not 0 <= count <= 5_000_000:
            continue
        if best is None or (end or date.min) > (best[1] or date.min):
            best = (count, end)
    return best


def _pages(path: str) -> Iterator[Tuple[str, str]]:
    """(file name, page text) for each accounts page in a zip, a folder or a single file."""
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as zf:
            for name in zf.namelist():
                if _NAME_FILE.search(name):
                    yield name, zf.read(name).decode("utf-8", errors="replace")
    elif os.path.isdir(path):
        for root, _dirs, files in os.walk(path):
            for f in files:
                if _NAME_FILE.search(f):
                    with open(os.path.join(root, f), encoding="utf-8", errors="replace") as h:
                        yield f, h.read()
    else:
        with open(path, encoding="utf-8", errors="replace") as h:
            yield os.path.basename(path), h.read()


def figures_in(path: str, stats: Optional[Dict[str, int]] = None) -> Iterator[Dict[str, Any]]:
    for name, page in _pages(path):
        if stats is not None:
            stats["files"] = stats.get("files", 0) + 1
        m = _NAME_FILE.search(name)
        if not m:
            continue
        got = parse_employees(page)
        if got is None:
            continue
        on = got[1] or _day(f"{m.group(2)[:4]}-{m.group(2)[4:6]}-{m.group(2)[6:]}")
        yield {"number": m.group(1).upper(), "employees": got[0], "on": on}


_UPDATE = text("""
UPDATE business_records AS b SET employees = v.employees, employees_on = v.on_day, employees_source = 'filed'
FROM unnest(CAST(:numbers AS text[]), CAST(:counts AS int[]), CAST(:days AS date[])) AS v(number, employees, on_day)
WHERE b.registration_number = v.number
  AND (b.employees_on IS NULL OR v.on_day IS NULL OR b.employees_on <= v.on_day OR b.employees_source IS DISTINCT FROM 'filed')
""")


def _latest_each(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """One row per company, the newest accounts: a zip can hold two filings for the same company, and one UPDATE takes either."""
    best: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        have = best.get(r["number"])
        if have is None or (r["on"] or date.min) >= (have["on"] or date.min):
            best[r["number"]] = r
    return list(best.values())


async def load_accounts(path: str, batch_size: int = 5000) -> Dict[str, int]:
    """Reads a bulk accounts zip (or folder) and stores each company's figure. Returns {files, with_figure, updated}."""
    from app.database import AsyncSessionLocal

    stats: Dict[str, int] = {}
    with_figure = updated = 0
    batch: List[Dict[str, Any]] = []

    async def flush() -> int:
        rows = _latest_each(batch)
        async with AsyncSessionLocal() as s:
            res = await s.execute(_UPDATE, {"numbers": [r["number"] for r in rows], "counts": [r["employees"] for r in rows],
                                            "days": [r["on"] for r in rows]})
            await s.commit()
        return res.rowcount or 0

    import asyncio
    from itertools import islice

    rows = figures_in(path, stats)
    while True:  # reading and parsing the zip is slow, plain Python: done off the event loop so searches keep answering meanwhile
        batch = await asyncio.to_thread(lambda: list(islice(rows, batch_size)))
        if not batch:
            break
        with_figure += len(batch)
        updated += await flush()
    return {"files": stats.get("files", 0), "with_figure": with_figure, "updated": updated}


async def _download_and_load(url: str) -> Dict[str, int]:
    import tempfile

    import httpx

    tmp = tempfile.NamedTemporaryFile(suffix=".zip", delete=False)
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(connect=30, read=600, write=30, pool=30), follow_redirects=True) as client:
            async with client.stream("GET", url) as r:
                if r.status_code != 200:
                    raise RuntimeError(f"The download answered {r.status_code}.")
                async for chunk in r.aiter_bytes(1 << 20):
                    tmp.write(chunk)
        tmp.close()
        return await load_accounts(tmp.name)
    finally:
        tmp.close()
        try:
            os.unlink(tmp.name)
        except OSError:
            pass


async def load_from_url(url: str) -> Dict[str, int]:
    """Downloads one Companies House bulk accounts zip (Accounts_Bulk_Data-<date>.zip, from the Free Accounts Data Product page) and loads it."""
    from app.services import registry_feeds as RF

    await RF.patch_state("accounts", status="running", error="")
    try:
        done = await _download_and_load(url)
    except RuntimeError as err:
        await RF.patch_state("accounts", status="error", error=str(err))
        return {"files": 0, "with_figure": 0, "updated": 0}
    await _remember_loaded([url.rsplit("/", 1)[-1]])
    await RF.patch_state("accounts", status="idle", last_run_at=datetime.utcnow().isoformat() + "Z", seen=done["files"], kept=done["with_figure"], error="")
    await refresh_coverage()
    return done


# Companies House keeps each daily file for 7 days and each monthly file for 7 days (from December 2026), with no public archive:
# the figures build up only if every file is read while it is there, so the loop below reads each new one once.
PAGES = ("https://download.companieshouse.gov.uk/en_accountsdata.html", "https://download.companieshouse.gov.uk/en_monthlyaccountsdata.html")
_ZIP_LINK = re.compile(r"href=\"([^\"]*Accounts_(?:Bulk|Monthly)_Data-[^\"]+\.zip)\"", re.I)
_KEEP_NAMES = 500


def zip_links(page: str, base: str) -> List[str]:
    from urllib.parse import urljoin

    seen: List[str] = []
    for href in _ZIP_LINK.findall(page):
        url = urljoin(base, href)
        if url not in seen:
            seen.append(url)
    return sorted(seen, key=lambda u: u.rsplit("/", 1)[-1])


async def _remember_loaded(names: List[str]) -> None:
    from app.services import registry_feeds as RF

    have = list(((await RF.get_state()).get("accounts") or {}).get("files") or [])
    have += [n for n in names if n not in have]
    await RF.patch_state("accounts", files=have[-_KEEP_NAMES:])


async def load_new_files() -> Dict[str, int]:
    """Reads every accounts zip on the two Companies House pages that has not been read before. Returns {files_loaded, with_figure, updated}."""
    import httpx

    from app.services import registry_feeds as RF

    links: List[str] = []
    async with httpx.AsyncClient(timeout=60, follow_redirects=True, headers=RF.UA) as client:
        for page in PAGES:
            r = await client.get(page)
            if r.status_code == 200:
                links += [u for u in zip_links(r.text, page) if u not in links]
    done_names = set(((await RF.get_state()).get("accounts") or {}).get("files") or [])
    todo = [u for u in links if u.rsplit("/", 1)[-1] not in done_names]
    total = {"files_loaded": 0, "with_figure": 0, "updated": 0}
    if not todo:
        return total
    await RF.patch_state("accounts", status="running", error="")
    for url in todo:
        name = url.rsplit("/", 1)[-1]
        await RF.patch_state("accounts", note=f"Reading {name}")
        try:
            got = await _download_and_load(url)
        except Exception as err:
            logger.warning(f"[accounts] {name} failed: {err}")
            await RF.patch_state("accounts", error=f"{name}: {str(err)[:160]}")
            continue
        await _remember_loaded([name])
        total["files_loaded"] += 1
        total["with_figure"] += got["with_figure"]
        total["updated"] += got["updated"]
    await RF.patch_state("accounts", status="idle", note="", last_run_at=datetime.utcnow().isoformat() + "Z", seen=total["files_loaded"], kept=total["with_figure"])
    await refresh_coverage()
    return total


async def accounts_loop() -> None:
    """Twice a day: read any new daily or monthly accounts file. ACCOUNTS_AUTOLOAD=0 switches it off."""
    import asyncio

    if os.environ.get("ACCOUNTS_AUTOLOAD", "1") == "0":
        return
    await asyncio.sleep(300)
    while True:
        try:
            await load_new_files()
            state = await _state()
            if not state.get("coverage_at"):
                await refresh_coverage()
        except asyncio.CancelledError:
            raise
        except Exception as err:
            logger.warning(f"[accounts] load failed: {err}")
            from app.services import registry_feeds as RF

            await RF.patch_state("accounts", status="error", error=str(err)[:200])
        await asyncio.sleep(12 * 3600)


async def _state() -> Dict[str, Any]:
    from app.services import registry_feeds as RF

    return dict((await RF.get_state()).get("accounts") or {})


async def refresh_coverage() -> Dict[str, Any]:
    """How many active companies have an employee figure: worked out after each load (two counts over the whole register, so never per search)."""
    from app.database import AsyncSessionLocal
    from app.services import registry_feeds as RF

    async with AsyncSessionLocal() as s:
        if s.get_bind().dialect.name == "postgresql":
            await s.execute(text("SET LOCAL statement_timeout = '600s'"))
        row = (await s.execute(text("SELECT COUNT(*) FILTER (WHERE employees IS NOT NULL), COUNT(*) FROM business_records WHERE lower(status) = 'active'"))).one()
    held, active = int(row[0] or 0), int(row[1] or 0)
    out = {"coverage_held": held, "coverage_active": active, "coverage_pct": round(100 * held / active, 1) if active else 0.0,
           "coverage_at": datetime.utcnow().isoformat() + "Z"}
    await RF.patch_state("accounts", **out)
    _COVERAGE[0] = 0.0
    return out


_COVERAGE: List[Any] = [0.0, ""]


async def coverage_line() -> str:
    """"Employee figures are held for 62% of active companies", from the last worked-out coverage; empty before the first one."""
    import time

    if time.monotonic() - _COVERAGE[0] > 600:
        st = await _state()
        pct, active = st.get("coverage_pct"), st.get("coverage_active")
        _COVERAGE[1] = (f"Employee figures, from filed accounts, are held for {pct:g}% of active companies." if active else "")
        _COVERAGE[0] = time.monotonic()
    return _COVERAGE[1]


NO_FIGURE_SECONDS = 4


async def no_figure(db: Any, filters: Dict[str, Any], seconds: int = NO_FIGURE_SECONDS) -> Dict[str, Any]:
    """The companies a staff-number search left out for having no employee figure ("N companies have no employee figure: include them?").
    Counted through the same matching as the search (brand policy, contacted, towns), up to COUNT_CAP and within NO_FIGURE_SECONDS:
    an uncapped count over a whole county took longer than the search's time limit and failed the search (D-2).
    {count, more: past COUNT_CAP, known: False when even that ran out of time}."""
    from app.services import business_records as BR

    if (filters or {}).get("employees_min") is None and (filters or {}).get("employees_max") is None:
        return {"count": 0, "more": False, "known": True}
    f = BR.normalize_filters({k: v for k, v in filters.items() if k not in ("employees_min", "employees_max", "include_no_employees")})

    async def no_count(_db, _w):
        return BR.BROADEN_BELOW

    where, _n, _b = await BR.matching(db, f, [BR.BusinessRecord.employees.is_(None)], count=no_count, broaden=False)
    n, done = await BR._within(db, seconds, lambda: BR._capped_count(db, where))
    if not done:
        return {"count": 0, "more": True, "known": False}
    return {"count": min(int(n), BR.COUNT_CAP), "more": n > BR.COUNT_CAP, "known": True}


async def no_figure_count(db: Any, filters: Dict[str, Any]) -> int:
    return (await no_figure(db, filters))["count"]


FULL_COUNT_SECONDS = 20.0


async def no_figure_full(db: Any, filters: Dict[str, Any], seconds: float = FULL_COUNT_SECONDS) -> Dict[str, Any]:
    """The whole no-figure count when the quick one passed COUNT_CAP or ran out: added up slice by slice (postcode letters, a slow letter
    cut finer), like the Find Leads total. {count, exact}: not exact only when a slice could not be counted in time even when cut finer."""
    import time

    from app.services import business_records as BR

    first = await no_figure(db, filters)
    if first["known"] and not first["more"]:
        return {"count": first["count"], "exact": True}
    t0 = time.monotonic()
    queue = [(part, "") for part in range(len(BR.COUNT_PARTS))]
    total, exact = 0, True
    while queue:
        if time.monotonic() - t0 > seconds:
            return {"count": max(total, first["count"]), "exact": False}
        part, prefix = queue.pop(0)
        try:
            total += await BR.count_part(db, filters, part, prefix=prefix, no_employee_figure=True)
        except Exception as err:
            if "statement timeout" not in str(err).lower():
                raise
            letter = BR.COUNT_PARTS[part]
            if letter and len(prefix) < 2:
                queue[:0] = [(part, (prefix or letter) + c) for c in "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"]
            else:
                exact = False
    if db.get_bind().dialect.name == "postgresql":
        await BR._search_limits(db)  # each slice set its own time limit: the search's own comes back for what follows
    return {"count": total if exact else max(total, first["count"]), "exact": exact}
