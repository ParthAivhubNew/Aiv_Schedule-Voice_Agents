"""Company logo job from the command line: the same controls as Admin > Logos.

  python scripts/logo_job.py status
  python scripts/logo_job.py start [--rate 3] [--night-only]
  python scripts/logo_job.py pause | stop
  python scripts/logo_job.py seed        # list every registry website now (no fetching), from where it last stopped
  python scripts/logo_job.py run         # run the job here in the foreground until Ctrl+C (the app's own job does the same when running)

Start, pause and stop only set the state: the running app picks it up within 30 seconds. Nothing repeats: a website already done is skipped
until its refresh date, and a stop or crash resumes where it left off."""
import argparse
import asyncio
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from app.core.tenancy import system_scope  # noqa: E402
from app.database import AsyncSessionLocal  # noqa: E402
from app.services import logo_job as LJ  # noqa: E402


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["status", "start", "pause", "stop", "seed", "run"])
    ap.add_argument("--rate", type=int, help="websites a second (1 to 20)")
    ap.add_argument("--night-only", action="store_true", help="only work between 00:00 and 06:59 server time")
    args = ap.parse_args()
    with system_scope():
        async with AsyncSessionLocal() as db:
            if args.cmd in ("start", "pause", "stop"):
                changes = {"state": {"start": "running", "pause": "paused", "stop": "stopped"}[args.cmd]}
                if args.cmd == "start":
                    changes["night_only"] = args.night_only
                if args.rate:
                    changes["rate"] = args.rate
                await LJ.set_control(db, **changes)
                await db.commit()
            elif args.cmd == "seed":
                ctl = await LJ.control(db)
                while not ctl.get("seed_done"):
                    step = await LJ.seed_chunk(db, ctl.get("seeded_after") or "")
                    ctl = await LJ.set_control(db, seeded_after=step["last"], seed_done=step["done"])
                    await db.commit()
                    print(f"seeded up to {step['last']}: {step['added']} new of {step['scanned']} companies")
            elif args.cmd == "run":
                await LJ.set_control(db, state="running")
                await db.commit()
    if args.cmd == "run":
        await LJ.logo_loop()
    async with AsyncSessionLocal() as db:
        with system_scope():
            print(json.dumps(await LJ.stats(db), indent=2, default=str))


if __name__ == "__main__":
    asyncio.run(main())
