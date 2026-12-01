"""Read the current status, directors and controlling company of the FSB group from Companies House and keep them on our records.

Uses the app's own registry reader (company_contacts.refresh_from_registry) and the Companies House source already set up
in Data sources, so the stored shape is the same one every other company gets. Only these exact company numbers are read.

Dry run is the default: it shows what each record holds now and writes nothing. Add --apply to read and save.

Run on the server:
  docker cp backend/scripts/load_fsb_group.py aivhub_backend:/tmp/load_fsb_group.py
  docker exec -i -e PYTHONPATH=/app -w /app aivhub_backend python /tmp/load_fsb_group.py
  docker exec -i -e PYTHONPATH=/app -w /app aivhub_backend python /tmp/load_fsb_group.py --apply
"""
import argparse
import asyncio
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from sqlalchemy import select  # noqa: E402

from app.core.tenancy import DEFAULT_ORG, set_org  # noqa: E402
from app.database import AsyncSessionLocal  # noqa: E402
from app.models.models import BusinessRecord  # noqa: E402
from app.services import company_contacts as CC  # noqa: E402

# the main membership body first, then the companies it owns or controls
NUMBERS = ["01263540", "07422827", "02875304", "07700982", "01222258", "07836252", "07887684", "05769281", "08431388"]


def _line(b: BusinessRecord) -> str:
    people = len(b.officers or [])
    controllers = len(CC.controllers(b.significant_control))
    read = b.people_checked_at.strftime("%Y-%m-%d") if b.people_checked_at else "never"
    return f"{b.registration_number}  {b.name[:48]:<48}  {b.status or '-':<8}  people {people:>2}  controllers {controllers}  people read: {read}"


async def main(apply: bool) -> int:
    set_org(DEFAULT_ORG)
    missing = []
    failed = []
    async with AsyncSessionLocal() as db:
        for number in NUMBERS:
            b = (await db.execute(select(BusinessRecord).where(BusinessRecord.registration_number == number))).scalars().first()
            if not b:
                missing.append(number)
                print(f"{number}  not in our register")
                continue
            print("now    " + _line(b))
            if not apply:
                continue
            ok = await CC.refresh_from_registry(db, b)
            await db.commit()
            await db.refresh(b)
            print("after  " + _line(b) if ok else f"after  {number}  the registry was not reached or has no answer")
            if not ok:
                failed.append(number)
    if not apply:
        print("\nDry run: nothing was written. Add --apply to read and save.")
    if missing or failed:
        print(f"\nNot loaded: {', '.join(missing + failed)}")
    return 1 if (missing or failed) else 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true", help="read from Companies House and save (default is a dry run)")
    sys.exit(asyncio.run(main(ap.parse_args().apply)))
