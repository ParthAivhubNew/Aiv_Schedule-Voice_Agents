"""Average number of employees from Companies House filed accounts (iXBRL tag AverageNumberEmployeesDuringPeriod), stored on business_records.

The bulk accounts files are zips of one iXBRL page per filing, named Prod223_<n>_<company number>_<accounts date>.html. Only the current period's
figure for the whole company is read (a figure broken down by group or class is skipped), and a newer accounts date replaces an older one.
"""
from __future__ import annotations

import os
import re
import zipfile
from datetime import date, datetime
from typing import Any, Dict, Iterator, List, Optional, Tuple

from sqlalchemy import text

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
UPDATE business_records SET employees = :employees, employees_on = :on, employees_source = 'filed'
WHERE registration_number = :number AND (employees_on IS NULL OR employees_on <= :on OR employees_source IS DISTINCT FROM 'filed')
""")


async def load_accounts(path: str, batch_size: int = 2000) -> Dict[str, int]:
    """Reads a bulk accounts zip (or folder) and stores each company's figure. Returns {files, with_figure, updated}."""
    from app.database import AsyncSessionLocal

    stats: Dict[str, int] = {}
    with_figure = updated = 0
    batch: List[Dict[str, Any]] = []

    async def flush() -> int:
        async with AsyncSessionLocal() as s:
            res = 0
            for row in batch:
                res += (await s.execute(_UPDATE, row)).rowcount or 0
            await s.commit()
        return res

    for row in figures_in(path, stats):
        with_figure += 1
        batch.append(row)
        if len(batch) >= batch_size:
            updated += await flush()
            batch = []
    if batch:
        updated += await flush()
    return {"files": stats.get("files", 0), "with_figure": with_figure, "updated": updated}


async def load_from_url(url: str) -> Dict[str, int]:
    """Downloads one Companies House bulk accounts zip (Accounts_Bulk_Data-<date>.zip, from the Free Accounts Data Product page) and loads it."""
    import tempfile

    import httpx

    from app.services import registry_feeds as RF

    await RF.patch_state("accounts", status="running", error="")
    tmp = tempfile.NamedTemporaryFile(suffix=".zip", delete=False)
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(connect=30, read=600, write=30, pool=30), follow_redirects=True) as client:
            async with client.stream("GET", url) as r:
                if r.status_code != 200:
                    await RF.patch_state("accounts", status="error", error=f"The download answered {r.status_code}.")
                    return {"files": 0, "with_figure": 0, "updated": 0}
                async for chunk in r.aiter_bytes(1 << 20):
                    tmp.write(chunk)
        tmp.close()
        done = await load_accounts(tmp.name)
        await RF.patch_state("accounts", status="idle", last_run_at=datetime.utcnow().isoformat() + "Z", seen=done["files"], kept=done["with_figure"], error="")
        return done
    finally:
        tmp.close()
        try:
            os.unlink(tmp.name)
        except OSError:
            pass


async def no_figure_count(db: Any, filters: Dict[str, Any]) -> int:
    """How many companies a search WOULD have listed but for having no employee figure (shown as "N companies have no employee figure: include them?")."""
    from app.services import business_records as BR

    f = {k: v for k, v in (filters or {}).items() if k not in ("employees_min", "employees_max", "include_no_employees")}
    if filters.get("employees_min") is None and filters.get("employees_max") is None:
        return 0
    conds = BR._filter_conditions(BR.normalize_filters(f))
    from sqlalchemy import func, select

    q = select(func.count()).select_from(BR.BusinessRecord).where(*conds, BR.BusinessRecord.employees.is_(None))
    return int((await db.execute(q)).scalar() or 0)
