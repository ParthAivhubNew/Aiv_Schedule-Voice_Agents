"""Loads a bulk-file source straight from the command line, with the same mapping and saving the Data sources screen uses,
in bigger batches and with no screen run in between.

    docker compose exec -T backend python scripts/load_bulk_source.py ds_ico --file /app/data/imports/uploads/ds_ico/register-of-data-controllers.csv
    options: --batch 5000   --skip 120000 (rows already saved)   --no-match (do not join Companies House companies)
Without --file the source's own download link is used. Safe to run again: rows already held are refreshed, not doubled.
"""
import argparse
import asyncio
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("source_id")
    ap.add_argument("--file")
    ap.add_argument("--batch", type=int, default=5000)
    ap.add_argument("--skip", type=int, default=0)
    ap.add_argument("--no-match", action="store_true")
    args = ap.parse_args()

    from sqlalchemy import select

    from app.core.tenancy import system_scope
    from app.database import AsyncSessionLocal
    from app.models.models import DataSource
    from app.services import business_records
    from app.services import data_source_connector as connector

    with system_scope():
        async with AsyncSessionLocal() as db:
            source = (await db.execute(select(DataSource).where(DataSource.id == args.source_id))).scalars().first()
        if not source:
            sys.exit(f"No source {args.source_id}")
        cfg = source.config or {}
        match = bool(cfg.get("bulk_match_companies")) and not args.no_match
        if args.file:
            rows = connector.iter_file_rows(Path(args.file), cfg, cfg.get("bulk_field_map") or connector.DEFAULT_ALIAS_MAP)
        else:
            rows = connector.stream_bulk_rows(source)

        async def save(batch):
            async with AsyncSessionLocal() as db:
                new = await business_records.bulk_upsert(db, source_id=source.id, rows=batch, match_companies=match)
                await db.commit()
                return new

        seen = new = 0
        batch = []
        started = time.monotonic()

        async def each():
            if hasattr(rows, "__aiter__"):
                async for r in rows:
                    yield r
            else:
                for r in rows:
                    yield r

        async for row in each():
            seen += 1
            if seen <= args.skip:
                continue
            batch.append(row)
            if len(batch) >= args.batch:
                new += await save(batch)
                batch = []
                rate = (seen - args.skip) / max(1.0, time.monotonic() - started)
                print(f"{seen} rows read, {new} new, {rate:.0f} rows/s", flush=True)
        if batch:
            new += await save(batch)
        print(f"done: {seen} rows read, {new} new", flush=True)


asyncio.run(main())
