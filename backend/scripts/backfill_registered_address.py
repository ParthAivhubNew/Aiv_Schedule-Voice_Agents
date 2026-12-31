"""Adds the missing lines (above all the locality, "Langley") to registered office addresses already imported from Companies House, from the
original rows kept in raw_data. Nothing is downloaded. Safe to stop and run again: a finished row is not touched twice.

    python scripts/backfill_registered_address.py --dry-run     # show five rows, write nothing
    python scripts/backfill_registered_address.py               # all rows, in small batches
    python scripts/backfill_registered_address.py --area SL     # one postcode area first
"""
import argparse
import asyncio
import os
import sys
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from sqlalchemy import text  # noqa: E402

from app.database import engine  # noqa: E402

BATCH = 5000
_RAW = "(r.raw_data->'ds_companies_house')"


def _line(key: str) -> str:
    return f"NULLIF(btrim(COALESCE({_RAW}->>'RegAddress.{key}', {_RAW}->>' RegAddress.{key}')), '')"


def _joined(keys) -> str:
    return "left(regexp_replace(concat_ws(', ', " + ", ".join(_line(k) for k in keys) + r"), '\s+', ' ', 'g'), 300)"


OLD = _joined(("AddressLine1", "PostTown", "PostCode"))
NEW = _joined(("CareOf", "AddressLine1", "AddressLine2", "PostTown", "County", "PostCode"))
PICK = "SELECT id FROM business_records WHERE id > :last {area} ORDER BY id LIMIT :n"
# Only an address still exactly as the old import wrote it: one from another register, or corrected since, is left alone.
ROWS = f"FROM business_records r WHERE r.id = ANY(CAST(:ids AS text[])) AND r.address = {OLD} AND {NEW} <> {OLD}"


async def main(dry: bool, area: str) -> None:
    pick = text(PICK.format(area="AND postcode ~ :area" if area else ""))
    extra = {"area": f"^{area.upper()}[0-9]"} if area else {}
    last, seen, done, started = "", 0, 0, time.time()
    while True:
        async with engine.begin() as conn:
            ids = list((await conn.execute(pick, {"last": last, "n": BATCH, **extra})).scalars())
            if not ids:
                break
            if dry:
                rows = (await conn.execute(text(f"SELECT r.address, {NEW} {ROWS} LIMIT 5"), {"ids": ids})).all()
                for old, new in rows:
                    print(f"{old}\n  -> {new}")
                if rows:
                    return
            else:
                done += (await conn.execute(text(f"UPDATE business_records r SET address = {NEW} WHERE r.id IN (SELECT r.id {ROWS})"), {"ids": ids})).rowcount
        last, seen = ids[-1], seen + len(ids)
        if seen % 100_000 < BATCH:
            print(f"{seen:,} rows read, {done:,} addresses completed, {time.time() - started:.0f}s", flush=True)
    print(f"Finished: {seen:,} rows read, {done:,} addresses completed.")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--area", default="", help="postcode area letters, for example SL")
    a = ap.parse_args()
    asyncio.run(main(a.dry_run, a.area))
