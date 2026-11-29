"""Warm the database cache for an organisation's area before a demo. Read-only: it runs the Find Leads searches and writes nothing.

Why: live searches read the whole area's rows from disk when they aren't in memory (about 1.2 GB for BN), so the first search after a
quiet spell takes 15-25 seconds and the next ones about 2. Run this 10-15 minutes before showing the area.

Usage (on the server; the live backend bind-mounts /opt/flow/backend, the branch copy works the same way):
    docker cp /opt/flow-new/backend/scripts/warm_search.py aivhub_backend:/tmp/warm_search.py
    docker exec -w /app -e PYTHONPATH=/app aivhub_backend python /tmp/warm_search.py org_fsb_demo BN BN1,BN2,BN3
Arguments: the organisation id, then one or more postcode areas (comma-separate districts searched together).
"""
import asyncio
import sys
import time

from sqlalchemy import text

from app.core.tenancy import org_scope
from app.database import AsyncSessionLocal
from app.services import business_records as BR


def searches(areas):
    for area in areas:
        prefixes = [p.strip().upper() for p in area.split(",") if p.strip()]
        yield f"{area}", {"postcode_prefixes": prefixes, "status": "Active"}
        yield f"{area} sole traders", {"postcode_prefixes": prefixes, "status": "Active", "legal_form": "sole"}
        yield f"{area} sole traders on the ICO register", {"postcode_prefixes": prefixes, "status": "Active", "legal_form": "sole",
                                                            "record_sources": ["ico"]}


async def main(org, areas):
    with org_scope(org):
        for label, filters in searches(areas):
            async with AsyncSessionLocal() as db:
                async with db.begin():
                    await db.execute(text("SET TRANSACTION READ ONLY"))
                    started = time.monotonic()
                    out = await BR.search_filtered(db, filters, limit=25)
                    print(f"{label:45} {out['total']:>7,}{'+' if out['total_capped'] else ' '} results  {time.monotonic() - started:5.1f} s", flush=True)


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    asyncio.run(main(sys.argv[1], sys.argv[2:]))
