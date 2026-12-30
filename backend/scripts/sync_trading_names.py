"""Fills company_trading_names from the ICO rows already loaded. Nothing is downloaded. Safe to stop and run again.

    python scripts/sync_trading_names.py --dry-run     # count the first 50,000 records, write nothing
    python scripts/sync_trading_names.py
"""
import argparse
import asyncio
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sqlalchemy import text  # noqa: E402

from app.database import AsyncSessionLocal  # noqa: E402
from app.services import trading_names as TN  # noqa: E402

BATCH = 5000


async def main(dry: bool) -> None:
    last, seen, names, started = "", 0, 0, time.time()
    while True:
        async with AsyncSessionLocal() as db:
            ids = list((await db.execute(text("SELECT id FROM business_records WHERE id > :last ORDER BY id LIMIT :n"), {"last": last, "n": BATCH})).scalars())
            if not ids:
                break
            for source, field in TN.FIELDS.items():
                rows = (await db.execute(text("SELECT id, name, raw_data->:s->>:f FROM business_records WHERE id = ANY(CAST(:ids AS text[])) "
                                              "AND COALESCE(raw_data->:s->>:f, '') <> ''"), {"ids": ids, "s": source, "f": field})).all()
                found = {i: TN.split(value, name) for i, name, value in rows}
                names += sum(len(v) for v in found.values())
                if not dry:
                    await TN.replace(db, source, found)
            await db.commit()
        last, seen = ids[-1], seen + len(ids)
        if seen % 100_000 < BATCH:
            print(f"{seen:,} records read, {names:,} trading names, {time.time() - started:.0f}s", flush=True)
        if dry and seen >= 50_000:
            break
    print(f"Finished: {seen:,} records read, {names:,} trading names{' found, nothing written' if dry else ''}.")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    asyncio.run(main(ap.parse_args().dry_run))
