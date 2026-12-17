"""Set up the Outreach tenant on the support desk once: their server creates it, mails the admin a login link and a
temporary password, and every active user with an address is synced silently (no mail to them).

    python scripts/support_setup.py ADMIN_ADDRESS "First Last"

Needs SUPPORT_API_KEY (and SUPPORT_TENANT if not "outreach") set as on the server. Safe to run again: users are matched.
"""
import argparse
import asyncio
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from app.database import AsyncSessionLocal  # noqa: E402
from app.services import support_desk  # noqa: E402


async def main(args) -> None:
    first, _, last = (args.name or "").strip().partition(" ")
    async with AsyncSessionLocal() as db:
        n = await support_desk.provision(db, args.admin, first, last)
    print(f"Done: tenant '{support_desk._tenant()}' set up, admin {args.admin} will get a login mail, {n} users synced.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("admin", help="the Outreach support admin's address")
    parser.add_argument("name", nargs="?", default="", help="the admin's first and last name")
    asyncio.run(main(parser.parse_args()))
