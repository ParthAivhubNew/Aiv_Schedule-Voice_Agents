"""Export remaining Companies House work from Postgres into N disjoint shards.

Read-only on Postgres. Shows how many active companies still need officers,
full registry docs (profile, filing history, charges, insolvency), or both,
then splits the remaining company numbers into N balanced, zero-overlap CSV
shards plus a manifest.json with SHA256 checksums.

Usage (inside the backend container or with DATABASE_URL set):
    # Just check how much is remaining (no files written):
    python backend/scripts/export_ch_shards.py --count-only

    # Export remaining companies into 3 balanced shards:
    python backend/scripts/export_ch_shards.py --parts 3 --mode both --out-dir ./ch_shards

    # Export only companies still missing officers (directors):
    python backend/scripts/export_ch_shards.py --parts 3 --mode officers --out-dir ./ch_shards

    # Prioritise specific postcode districts first (e.g. BN1 BN3):
    python backend/scripts/export_ch_shards.py --parts 3 --mode both --priority "BN1 BN3" --out-dir ./ch_shards
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import hashlib
import json
import os
import re
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, List, Set

# Allow running from repo root or backend/
_BACKEND = Path(__file__).resolve().parents[1]
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

from sqlalchemy import func, or_, select, text  # noqa: E402

from app.database import AsyncSessionLocal  # noqa: E402
from app.models.models import BusinessRecord as B  # noqa: E402

CALLS_PER_COMPANY = {
    "officers": 1.0,
    "extras": 3.4,  # profile + filing history + avg charges/insolvency
    "both": 4.4,    # officers + profile + filing history + avg charges/insolvency
    "both_with_psc": 5.4,
}
CH_CALLS_PER_5_MIN = 600


def parse_priority(raw: str) -> List[str]:
    out: List[str] = []
    for d in re.split(r"[\s,;]+", str(raw or "").upper()):
        if not d:
            continue
        if not re.fullmatch(r"[A-Z]{1,2}[0-9]{1,2}[A-Z]?", d):
            raise ValueError(f"{d!r} is not a valid postcode district (use e.g. BN1, SW1A).")
        if d not in out:
            out.append(d)
    return out


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_excluded_numbers(manifest_paths: Iterable[str]) -> Set[str]:
    excluded: Set[str] = set()
    for mp in manifest_paths:
        mpath = Path(mp)
        data = json.loads(mpath.read_text(encoding="utf-8"))
        base = mpath.parent
        for shard in data.get("shards") or []:
            csv_path = base / shard["file"]
            if not csv_path.exists():
                continue
            with open(csv_path, encoding="utf-8", newline="") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    num = (row.get("company_number") or "").strip().upper()
                    if num:
                        excluded.add(num)
    return excluded


def _base_active_filter():
    return (
        B.confidence_tier == "verified_registry",
        B.status.ilike("active%"),
        B.registration_number.op("~")("^[A-Z0-9]{8}$"),
    )


async def fetch_counts() -> dict:
    sql = text("""
        SELECT
            count(*) AS total_active,
            count(*) FILTER (WHERE people_checked_at IS NOT NULL) AS officers_done,
            count(*) FILTER (WHERE people_checked_at IS NULL) AS officers_remaining,
            count(*) FILTER (WHERE registry_read_at IS NOT NULL) AS extras_done,
            count(*) FILTER (WHERE registry_read_at IS NULL) AS extras_remaining,
            count(*) FILTER (WHERE people_checked_at IS NULL OR registry_read_at IS NULL) AS either_remaining,
            count(*) FILTER (WHERE people_checked_at IS NOT NULL AND registry_read_at IS NOT NULL) AS both_done,
            count(*) FILTER (WHERE significant_control IS NOT NULL) AS owners_saved
        FROM business_records
        WHERE confidence_tier = 'verified_registry'
          AND status ILIKE 'active%'
          AND registration_number ~ '^[A-Z0-9]{8}$'
    """)
    async with AsyncSessionLocal() as db:
        row = (await db.execute(sql)).mappings().first()
        return dict(row) if row else {}


def _eta_days(companies: int, mode: str, share: int, owners: bool) -> float:
    calls_each = CALLS_PER_COMPANY["both_with_psc"] if (mode == "both" and owners) else CALLS_PER_COMPANY[mode]
    calls_per_day = CH_CALLS_PER_5_MIN * 12 * 24 * (max(10, min(share, 100)) / 100.0)
    return round((companies * calls_each) / calls_per_day, 2)


def _todo_clause(mode: str):
    if mode == "officers":
        return B.people_checked_at.is_(None)
    if mode == "extras":
        return B.registry_read_at.is_(None)
    return or_(B.people_checked_at.is_(None), B.registry_read_at.is_(None))


async def export_shards(
    out_dir: Path,
    parts: int,
    mode: str,
    owners: bool,
    priority_districts: List[str],
    share: int,
    limit: int,
    exclude: Set[str],
    batch_size: int = 5000,
) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    batch_id = f"ch_batch_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"

    shard_paths = [out_dir / f"shard_{i + 1}.csv" for i in range(parts)]
    shard_counts = [0] * parts
    files = [open(p, "w", encoding="utf-8", newline="") for p in shard_paths]
    writers = [csv.writer(f) for f in files]
    for w in writers:
        w.writerow(["company_number", "mode", "owners"])

    seen: Set[str] = set(exclude)
    total_written = 0
    idx = 0

    try:
        async with AsyncSessionLocal() as db:
            # Two passes when priority districts are supplied: priority first, then rest.
            passes = [priority_districts, []] if priority_districts else [[]]
            for districts in passes:
                if limit and total_written >= limit:
                    break
                offset = 0
                while True:
                    if limit and total_written >= limit:
                        break
                    q = (
                        select(
                            B.registration_number,
                            text("(hashtext(business_records.registration_number) & 2147483647) % :parts AS shard_part")
                            .bindparams(parts=parts),
                        )
                        .where(*_base_active_filter(), _todo_clause(mode))
                    )
                    if districts:
                        letters = sorted({"".join(c for c in d if c.isalpha())[:2] for d in districts})
                        q = q.where(
                            or_(*[B.postcode.like(f"{p}%") for p in letters]),
                            func.split_part(func.upper(B.postcode), " ", 1).in_(districts),
                        )
                    # Server-side stream avoids O(N^2) OFFSET scans on millions of rows.
                    q = q.order_by(B.rank_score.desc().nullslast(), B.id).execution_options(yield_per=batch_size)
                    result = await db.stream(q)
                    async for raw_num, shard_part in result:
                        num = str(raw_num or "").strip().upper()
                        if not num or num in seen:
                            continue
                        seen.add(num)
                        target = int(shard_part)
                        writers[target].writerow([num, mode, "1" if owners else "0"])
                        shard_counts[target] += 1
                        total_written += 1
                        idx += 1
                        if limit and total_written >= limit:
                            break
                    break
    finally:
        for f in files:
            f.close()

    shards_meta = []
    for i, path in enumerate(shard_paths):
        cnt = shard_counts[i]
        shards_meta.append({
            "part": i + 1,
            "file": path.name,
            "companies": cnt,
            "sha256": sha256_file(path),
            "est_days_at_share": _eta_days(cnt, mode, share, owners),
        })

    manifest = {
        "batch_id": batch_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "mode": mode,
        "owners": owners,
        "parts": parts,
        "share_pct": share,
        "priority_districts": priority_districts,
        "excluded_count": len(exclude),
        "total_exported": total_written,
        "shards": shards_meta,
    }
    manifest_path = out_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


async def _run(args) -> int:
    counts = await fetch_counts()
    print("=== Companies House Remaining Status ===")
    for key in (
        "total_active",
        "officers_done",
        "officers_remaining",
        "extras_done",
        "extras_remaining",
        "both_done",
        "either_remaining",
        "owners_saved",
    ):
        print(f"  {key:<20}: {int(counts.get(key) or 0):,}")

    rem_key = "officers_remaining" if args.mode == "officers" else "extras_remaining" if args.mode == "extras" else "either_remaining"
    remaining = int(counts.get(rem_key) or 0)
    print(f"\nEstimated time for {remaining:,} remaining ({args.mode}, {args.parts} PCs @ {args.share}% key share):")
    per_pc = (remaining + args.parts - 1) // args.parts if args.parts else remaining
    print(f"  ~{per_pc:,} companies/PC  ->  ~{_eta_days(per_pc, args.mode, args.share, args.owners)} days per PC")

    if args.count_only:
        return 0

    priority = parse_priority(args.priority)
    exclude = load_excluded_numbers(args.exclude_manifest)
    if exclude:
        print(f"\nExcluding {len(exclude):,} companies already present in earlier manifest(s).")

    out_dir = Path(args.out_dir)
    manifest = await export_shards(
        out_dir=out_dir,
        parts=args.parts,
        mode=args.mode,
        owners=args.owners,
        priority_districts=priority,
        share=args.share,
        limit=args.limit,
        exclude=exclude,
    )
    print(f"\nExported {manifest['total_exported']:,} companies into {out_dir.resolve()}")
    for s in manifest["shards"]:
        print(f"  Part {s['part']}: {s['file']} ({s['companies']:,} companies, sha256={s['sha256'][:12]}..., ~{s['est_days_at_share']}d)")
    print(f"  Manifest: {out_dir.resolve() / 'manifest.json'}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Check remaining Companies House records and export disjoint shards.")
    parser.add_argument("--count-only", action="store_true", help="Only print remaining counts; write no files.")
    parser.add_argument("--parts", type=int, default=3, help="Number of disjoint shards to create (default: 3).")
    parser.add_argument("--mode", choices=("officers", "extras", "both"), default="both",
                        help="officers = directors only; extras = profile/filing/charges/insolvency; both = all.")
    parser.add_argument("--owners", action="store_true", help="Also fetch PSC (owners) via API (skip if using free daily PSC snapshot).")
    parser.add_argument("--priority", default="", help="Optional postcode districts to put first, e.g. 'BN1 BN3'.")
    parser.add_argument("--share", type=int, default=75, help="Target %% of CH 600/5min limit per key for ETA (default: 75).")
    parser.add_argument("--limit", type=int, default=0, help="Optional cap on total companies exported (0 = all remaining).")
    parser.add_argument("--exclude-manifest", action="append", default=[],
                        help="Path to an earlier manifest.json whose companies must be excluded (prevents overlap).")
    parser.add_argument("--out-dir", default="./ch_shards", help="Output folder for shard CSVs and manifest.json.")
    args = parser.parse_args()

    if args.parts < 1 or args.parts > 100:
        print("ERROR: --parts must be between 1 and 100.", file=sys.stderr)
        return 2

    return asyncio.run(_run(args))


if __name__ == "__main__":
    raise SystemExit(main())
