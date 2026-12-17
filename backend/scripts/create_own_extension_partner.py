"""Make (or reuse) the live partner record our own Chrome extension signs in through, and print its client id for build_own_extension.py.

    DATABASE_URL=postgresql+asyncpg://... python scripts/create_own_extension_partner.py --org org_default

Safe to run twice: the organisation's existing partner record is reused and only switched live with the standard scopes. A sandbox record would
give the extension simulated answers, so the record must be live."""
import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


async def main(org_id: str, name: str) -> None:
    from sqlalchemy import select

    from app.core.tenancy import system_scope
    from app.database import AsyncSessionLocal
    from app.models.models import Partner
    from app.services import partners as PT

    with system_scope():
        async with AsyncSessionLocal() as db:
            p = (await db.execute(select(Partner).where(Partner.owner_org_id == org_id))).scalars().first()
            if p is None:
                p = await PT.start_partner(db, org_id, name, "script")
            p.status = "live"
            p.scopes = list(PT.DEFAULT_SCOPES)
            await db.commit()
            print(f"Partner {p.id} is live. Client id: {p.client_id}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--org", required=True, help="the organisation that owns the record (the platform's own)")
    ap.add_argument("--name", default="Outreach extension")
    args = ap.parse_args()
    asyncio.run(main(args.org, args.name))
