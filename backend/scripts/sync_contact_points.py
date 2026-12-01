"""Fill company_contact_points for the companies already stored: reads each company record (its columns, raw_data and shared_research) and lists every
website, phone, email and social page it holds. Safe to run again at any time, and to stop: it only adds what is missing.

    python scripts/sync_contact_points.py --dry-run --limit 5000     # count what would be added for the first 5000 companies, write nothing
    python scripts/sync_contact_points.py                            # every company
    python scripts/sync_contact_points.py --source ds_cqc            # only the companies one source describes (after join_register_rows.py)
"""
import argparse
import asyncio
import os
import sys
import time
import uuid
from datetime import datetime

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
import json  # noqa: E402

from sqlalchemy import select, text  # noqa: E402
from sqlalchemy.dialects.postgresql import insert  # noqa: E402

from app.database import AsyncSessionLocal  # noqa: E402
from app.models.models import BusinessRecord, CompanyContactPoint  # noqa: E402
from app.services import contact_points as CP  # noqa: E402

BATCH = 500


async def main(dry: bool, limit: int, source: str = "") -> None:
    done = added = with_points = 0
    last = ""
    started = time.monotonic()
    ids = None
    if source:  # one pass over the table for the ids, then batches by id: a filter on every batch would scan the table each time
        async with AsyncSessionLocal() as db:
            ids = sorted((await db.execute(text("SELECT id FROM business_records WHERE sources::jsonb @> CAST(:one AS jsonb)"),
                                           {"one": json.dumps([{"source_id": source}])})).scalars().all())
        print(f"{len(ids):,} companies {source} describes", flush=True)
    while True:
        async with AsyncSessionLocal() as db:
            if ids is not None:
                part, ids = ids[:BATCH], ids[BATCH:]
                rows = (await db.execute(select(BusinessRecord).where(BusinessRecord.id.in_(part)))).scalars().all() if part else []
            else:
                rows = (await db.execute(select(BusinessRecord).where(BusinessRecord.id > last).order_by(BusinessRecord.id).limit(BATCH))).scalars().all()
            if not rows:
                break
            last = rows[-1].id
            now = datetime.utcnow()
            batch = []
            for biz in rows:
                pts = CP.points_of(biz)
                with_points += 1 if pts else 0
                for p in pts:
                    batch.append({"id": f"cp_{uuid.uuid4().hex[:16]}", "business_record_id": biz.id, "kind": p["kind"], "value": p["value"], "norm": p["norm"],
                                  "owner": p["owner"], "source": p["source"], "confidence": p["confidence"], "found_at": now, "last_seen_at": now})
            if batch and not dry:
                res = await db.execute(insert(CompanyContactPoint).values(batch).on_conflict_do_nothing(constraint="uq_contact_point"))
                await db.commit()
                added += res.rowcount or 0
            elif batch:
                added += len(batch)
            done += len(rows)
        print(f"{done:,} companies read, {with_points:,} with a contact, {added:,} {'would be ' if dry else ''}added, {time.monotonic() - started:.0f}s", flush=True)
        if limit and done >= limit:
            break


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--source", default="", help="only companies this source describes, e.g. ds_cqc")
    a = ap.parse_args()
    asyncio.run(main(a.dry_run, a.limit, a.source))
