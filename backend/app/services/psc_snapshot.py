"""Owners for every company from the free daily Companies House PSC snapshot (JSON lines), mapped like the API's PSC items."""
from __future__ import annotations

import json
import logging
import os
import re
import zipfile
from datetime import date, datetime
from itertools import islice
from typing import Any, Dict, Iterator, List, Optional, Tuple

from sqlalchemy import text

from app.services.data_source_connector import map_fields

logger = logging.getLogger("psc_snapshot")

PAGE = "https://download.companieshouse.gov.uk/en_pscdata.html"
_PART_LINK = re.compile(r"href=\"([^\"]*psc-snapshot-(\d{4}-\d{2}-\d{2})_(\d+)of(\d+)\.zip)\"", re.I)
FIELD_MAP = {
    "name": "name", "kind": "kind", "notified_on": "notified_on", "ceased_on": "ceased_on",
    "nature_of_control": "natures_of_control", "nationality": "nationality", "country_of_residence": "country_of_residence",
    "born_year": "date_of_birth.year",
}
MAX_PER_COMPANY = 50


def is_owner(data: Dict[str, Any]) -> bool:
    kind = str(data.get("kind") or "")
    return kind.endswith("with-significant-control") and "statement" not in kind


def _lines(path: str) -> Iterator[str]:
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as zf:
            for name in zf.namelist():
                if name.endswith("/"):
                    continue
                with zf.open(name) as h:
                    for raw in h:
                        yield raw.decode("utf-8", errors="replace")
    else:
        with open(path, encoding="utf-8", errors="replace") as h:
            yield from h


def owners_in(path: str, stats: Dict[str, int]) -> Iterator[Tuple[str, Dict[str, Any]]]:
    """(company number, mapped owner) for every owner line, in file order."""
    for line in _lines(path):
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except ValueError:
            stats["bad_lines"] = stats.get("bad_lines", 0) + 1
            continue
        stats["lines"] = stats.get("lines", 0) + 1
        num, data = str(rec.get("company_number") or "").strip().upper(), rec.get("data") or {}
        if not num or not isinstance(data, dict) or not is_owner(data):
            continue
        mapped = map_fields(data, FIELD_MAP)
        if mapped:
            yield num, mapped


class Grouper:
    """Groups consecutive lines of one company. The snapshot is ordered by company number, so the last company of a batch is held back
    until the next batch (or part) shows it has ended; a number seen again out of order is counted, and its later group replaces the earlier."""

    def __init__(self) -> None:
        self.num: str = ""
        self.items: List[Dict[str, Any]] = []
        self.out_of_order = 0
        self._last = ""

    def feed(self, pairs: List[Tuple[str, Dict[str, Any]]]) -> Dict[str, List[Dict[str, Any]]]:
        done: Dict[str, List[Dict[str, Any]]] = {}
        for num, item in pairs:
            if num != self.num:
                if self.num:
                    done[self.num] = self.items
                if self._last and num < self._last:
                    self.out_of_order += 1
                self.num, self.items, self._last = num, [], max(num, self._last)
            if len(self.items) < MAX_PER_COMPANY:
                self.items.append(item)
        return done

    def flush(self) -> Dict[str, List[Dict[str, Any]]]:
        done = {self.num: self.items} if self.num else {}
        self.num, self.items = "", []
        return done


_UPDATE = text("""
UPDATE business_records AS b SET significant_control = CAST(v.items AS json), owners_snapshot_on = CAST(:day AS date)
FROM jsonb_to_recordset(CAST(:rows AS jsonb)) AS v(num text, items jsonb)
WHERE b.registration_number = v.num
  AND (b.significant_control IS NULL OR CAST(b.significant_control AS jsonb) IS DISTINCT FROM v.items)
""")


async def _write(groups: Dict[str, List[Dict[str, Any]]], day: date) -> int:
    if not groups:
        return 0
    from app.database import AsyncSessionLocal

    rows = json.dumps([{"num": n, "items": items} for n, items in groups.items()])
    async with AsyncSessionLocal() as s:
        res = await s.execute(_UPDATE, {"rows": rows, "day": day})
        await s.commit()
    return res.rowcount or 0


async def load_file(path: str, day: date, grouper: Optional[Grouper] = None, batch_size: int = 20000, last: bool = True) -> Dict[str, int]:
    """Loads one snapshot file (a part zip, the single zip, or plain JSON lines). Pass one Grouper across the parts of a snapshot and
    last=False for all but the final part, so a company split across two parts is written once, whole."""
    import asyncio

    g = grouper or Grouper()
    stats: Dict[str, int] = {}
    owners = updated = companies = 0
    pairs = owners_in(path, stats)
    while True:
        batch = await asyncio.to_thread(lambda: list(islice(pairs, batch_size)))
        if not batch:
            break
        owners += len(batch)
        groups = g.feed(batch)
        companies += len(groups)
        updated += await _write(groups, day)
    if last:
        tail = g.flush()
        companies += len(tail)
        updated += await _write(tail, day)
    return {"lines": stats.get("lines", 0), "bad_lines": stats.get("bad_lines", 0), "owners": owners, "companies": companies,
            "updated": updated, "out_of_order": g.out_of_order}


def part_links(page: str, base: str = PAGE) -> Tuple[str, List[str]]:
    """(snapshot date, part URLs in order) from the download page; the newest date if more than one is listed."""
    from urllib.parse import urljoin

    found: Dict[str, Dict[int, str]] = {}
    for href, day, n, _total in _PART_LINK.findall(page):
        found.setdefault(day, {})[int(n)] = urljoin(base, href)
    if not found:
        return "", []
    day = max(found)
    return day, [found[day][n] for n in sorted(found[day])]


async def _download(url: str, dest: str) -> None:
    import httpx

    from app.services import registry_feeds as RF

    async with httpx.AsyncClient(timeout=httpx.Timeout(connect=30, read=600, write=30, pool=30), follow_redirects=True, headers=RF.UA) as client:
        async with client.stream("GET", url) as r:
            if r.status_code != 200:
                raise RuntimeError(f"{url.rsplit('/', 1)[-1]}: the download answered {r.status_code}.")
            with open(dest, "wb") as h:
                async for chunk in r.aiter_bytes(1 << 20):
                    h.write(chunk)


async def load_latest() -> Dict[str, Any]:
    """Downloads today's snapshot part by part (one ~80 MB file on disk at a time) and loads it. Progress is kept in registry_feed_state
    under "psc", so a restart on the same snapshot date carries on from the next part."""
    import tempfile

    import httpx

    from app.services import registry_feeds as RF

    async with httpx.AsyncClient(timeout=60, follow_redirects=True, headers=RF.UA) as client:
        r = await client.get(PAGE)
    if r.status_code != 200:
        raise RuntimeError(f"The owners download page answered {r.status_code}.")
    day_text, urls = part_links(r.text)
    if not urls:
        raise RuntimeError("No owners snapshot files were found on the Companies House download page.")
    day = date.fromisoformat(day_text)
    state = dict((await RF.get_state()).get("psc") or {})
    resume = state.get("snapshot") == day_text and state.get("status") != "done"
    done_parts = int(state.get("parts_done") or 0) if resume else 0
    start = max(done_parts - 1, 0)  # re-read the last finished part: its final company was held back for the next part and never written
    if state.get("snapshot") == day_text and state.get("status") == "done":
        return {"snapshot": day_text, "skipped": "already loaded"}
    totals = {k: int(state.get(k) or 0) if resume else 0 for k in ("owners", "companies", "updated", "out_of_order")}
    await RF.patch_state("psc", status="running", snapshot=day_text, parts=len(urls), parts_done=done_parts, error="", **totals)
    grouper = Grouper()
    for i, url in enumerate(urls):
        if i < start:
            continue
        name = url.rsplit("/", 1)[-1]
        await RF.patch_state("psc", note=f"Reading {name}")
        fd, tmp = tempfile.mkstemp(suffix=".zip")
        os.close(fd)
        try:
            await _download(url, tmp)
            got = await load_file(tmp, day, grouper, last=(i == len(urls) - 1))
        finally:
            try:
                os.unlink(tmp)
            except OSError:
                pass
        for k in ("owners", "companies", "updated"):
            totals[k] += got[k]
        totals["out_of_order"] = got["out_of_order"]
        await RF.patch_state("psc", parts_done=i + 1, **totals)
    if totals["out_of_order"]:
        logger.warning(f"[psc] snapshot {day_text}: {totals['out_of_order']} company numbers came out of order")
    await RF.patch_state("psc", status="done", note="", last_run_at=datetime.utcnow().isoformat() + "Z", **totals)
    return {"snapshot": day_text, **totals}


async def run_job() -> None:
    from app.services import registry_feeds as RF

    try:
        await load_latest()
    except Exception as err:
        logger.warning(f"[psc] load failed: {err}")
        await RF.patch_state("psc", status="error", error=str(err)[:200])
