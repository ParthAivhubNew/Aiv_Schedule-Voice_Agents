"""Joins register rows that were loaded as companies of their own to the Companies House company they describe.

A register that lists companies without a company number (the CQC directory) made a second record beside the Companies House one:
Birmingham Business Associate Limited at B19 3QL held bbacare.com and its phone, apart from company 06945652. Imports now join such rows
(bulk_match_companies); this joins the ones loaded before. The same rule as the import (business_records._register_company_hashes): the one
company with the row's name at its postcode, or with its name anywhere when the name ends like a company's. A name two companies share is left.

The Companies House row only gains what it lacks (website, domain, phone, email, description) and lists the register as a source, with the
register's full row under its id. It never loses its name, status or address. The register's own row stays: it may be on a list or a lead.

    python scripts/join_register_rows.py                    # dry run for ds_cqc: counts and a sample
    python scripts/join_register_rows.py --apply            # joins them
    python scripts/join_register_rows.py --source ds_ico --apply
"""
import argparse
import asyncio
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import text  # noqa: E402

from app.database import AsyncSessionLocal  # noqa: E402
from app.services import business_records as BR  # noqa: E402

FILL = ("website", "domain", "phone", "email", "description")
BATCH = 2000


async def main(source: str, apply: bool) -> None:
    async with AsyncSessionLocal() as db:
        rows = (await db.execute(text(
            "SELECT id, identity_hash, name, postcode FROM business_records WHERE registration_number = '' "
            "AND sources::jsonb @> CAST(:one AS jsonb) AND jsonb_array_length(sources::jsonb) = 1"),
            {"one": json.dumps([{"source_id": source}])})).all()
        print(f"{len(rows)} rows only {source} describes")
        pairs = []
        for i in range(0, len(rows), BATCH):
            chunk = rows[i:i + BATCH]
            joins = await BR._register_company_hashes(db, [(pc or "", BR.company_match_key(n), n or "") for _, _, n, pc in chunk])
            for rid, ih, name, pc in chunk:
                key = BR.company_match_key(name)
                target = joins.get((pc or "", key)) or joins.get(("", key))
                if target and target != ih:
                    pairs.append((rid, target, name))
            print(f"  checked {min(i + BATCH, len(rows))}, {len(pairs)} to join", flush=True)
        for rid, target, name in pairs[:10]:
            print(f"  {name}  ->  {target[:12]}")
        if not apply:
            print("dry run: nothing changed (add --apply)")
            return
        fill = ", ".join(f"{f} = CASE WHEN COALESCE(ch.{f}, '') = '' THEN r.{f} ELSE ch.{f} END" for f in FILL)
        done = 0
        for rid, target, _ in pairs:
            res = await db.execute(text(
                f"UPDATE business_records ch SET {fill}, "
                "sources = CAST(COALESCE(ch.sources::jsonb, '[]'::jsonb) || r.sources::jsonb AS JSON), "
                "raw_data = CAST(COALESCE(ch.raw_data::jsonb, '{}'::jsonb) || jsonb_build_object(CAST(:src AS text), r.raw_data::jsonb -> CAST(:src AS text)) AS JSON), "
                "rank_score = GREATEST(ch.rank_score, r.rank_score), updated_at = now() "
                "FROM business_records r WHERE r.id = :rid AND ch.identity_hash = :target "
                "AND NOT ch.sources::jsonb @> CAST(:one AS jsonb)"),
                {"rid": rid, "target": target, "src": source, "one": json.dumps([{"source_id": source}])})
            done += res.rowcount or 0
            if done and done % 500 == 0:
                await db.commit()
                print(f"  joined {done}", flush=True)
        await db.commit()
        print(f"joined {done} rows to their Companies House company. Rebuild the contact list: python scripts/sync_contact_points.py")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default="ds_cqc")
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    asyncio.run(main(a.source, a.apply))
