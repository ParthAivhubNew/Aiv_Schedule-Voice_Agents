"""Reads the staff figure of chosen companies from their latest filed accounts, now, and prints what each one gave. Free: it uses the saved
Companies House key and leaves room for a directors run, so it can be slow beside one.

    python scripts/lookup_staff_figures.py 05087115 10630602
"""
import argparse
import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app.core.tenancy import system_scope  # noqa: E402
from app.services import data_source_connector as connector  # noqa: E402
from app.services import employee_lookup as EL  # noqa: E402


async def main(numbers) -> int:
    source = await EL._source()
    if source is None or not source.api_key:
        print("No Companies House key is saved.")
        return 1
    pace = await EL._pace(source.id)
    if pace is None:
        print("The directors run is using almost all of the Companies House limit, so nothing was read.")
        return 1
    pacer, bad = connector.Pacer(pace), 0
    with system_scope():
        async with connector._client(source) as client:
            for number in numbers:
                try:
                    got = await EL.read_figure(source, number, pacer, client)
                except connector.RateLimited as err:
                    print(f"Companies House asked us to slow down. Run this again in {int(err.wait)} seconds.")
                    return 1
                except Exception as err:
                    print(f"{number}: failed: {type(err).__name__}: {str(err)[:200]}")
                    bad += 1
                    continue
                await EL._save(number, got, "found" if got else "none")
                print(f"{number}: {got[0]} staff, accounts to {got[1]}" if got else f"{number}: no readable figure in its accounts")
    return 1 if bad else 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("numbers", nargs="+")
    raise SystemExit(asyncio.run(main([n.strip().upper().zfill(8) for n in ap.parse_args().numbers])))
