"""Works out where each company trades from the CQC and Food Hygiene registers already loaded (D-20). Nothing is downloaded. Safe to run again.

    python scripts/fill_trading_addresses.py            # counts only, writes nothing
    python scripts/fill_trading_addresses.py --apply
"""
import argparse
import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app.services import trading_places  # noqa: E402

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    asyncio.run(trading_places.refresh(apply=a.apply, log=lambda m: print(m, flush=True)))
    if not a.apply:
        print("Nothing was changed. Add --apply to save.")
