"""Safely merge returned Companies House worker shards (.sqlite or .jsonl.gz) into Postgres.

Idempotent and non-overwriting:
- registry_docs rows are only inserted or updated if the incoming fetched_at is NEWER
  than what the server already holds.
- business_records.officers / people_checked_at / significant_control / registry_read_at
  are only updated when the server's value is NULL or older than the incoming fetched_at.
- Uses the exact same DataSource config, map_people(), PEOPLE_V, and refresh_rank()
  as the live application.

Usage:
    # Preview counts without writing anything:
    python backend/scripts/import_ch_shards.py --dry-run worker_shard_1.sqlite worker_shard_2.sqlite

    # Apply the merge to Postgres:
    python backend/scripts/import_ch_shards.py --apply shard_1_export.jsonl.gz shard_2_export.jsonl.gz
"""
from __future__ import annotations

import argparse
import asyncio
import gzip
import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

_BACKEND = Path(__file__).resolve().parents[1]
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

from sqlalchemy import select  # noqa: E402
from sqlalchemy.dialects.postgresql import insert as pg_insert  # noqa: E402

from app.core.tenancy import system_scope  # noqa: E402
from app.database import AsyncSessionLocal  # noqa: E402
from app.models.models import BusinessRecord, DataSource, RegistryDoc  # noqa: E402
from app.services import business_records  # noqa: E402
from app.services import company_contacts as CC  # noqa: E402
from app.services import data_source_connector as connector  # noqa: E402


def _parse_naive_utc(raw: Optional[str]) -> datetime:
    if not raw:
        return datetime.utcnow()
    text = str(raw).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def iter_sqlite_records(path: Path) -> Iterator[Dict[str, Any]]:
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    try:
        cur = conn.execute(
            "SELECT company_number, mode, owners, fetched_at FROM companies WHERE status = 'done' ORDER BY company_number"
        )
        for comp in cur:
            num = comp["company_number"]
            doc_rows = conn.execute(
                "SELECT kind, http_status, payload_json, fetched_at FROM docs WHERE company_number = ?",
                (num,),
            ).fetchall()
            docs: Dict[str, Dict[str, Any]] = {}
            for d in doc_rows:
                docs[d["kind"]] = {
                    "status": int(d["http_status"]),
                    "json": json.loads(d["payload_json"]) if d["payload_json"] is not None else None,
                    "fetched_at": d["fetched_at"],
                }
            yield {
                "company_number": num,
                "mode": comp["mode"],
                "owners": bool(comp["owners"]),
                "fetched_at": comp["fetched_at"],
                "docs": docs,
            }
    finally:
        conn.close()


def iter_jsonl_records(path: Path) -> Iterator[Dict[str, Any]]:
    opener = gzip.open if path.name.lower().endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            yield json.loads(line)


def iter_shard_records(path: Path) -> Iterator[Dict[str, Any]]:
    lower = path.name.lower()
    if lower.endswith((".sqlite", ".db", ".sqlite3")):
        yield from iter_sqlite_records(path)
    elif lower.endswith((".jsonl", ".jsonl.gz", ".ndjson", ".ndjson.gz")):
        yield from iter_jsonl_records(path)
    else:
        raise ValueError(f"Unsupported shard file format: {path.name} (expected .sqlite or .jsonl.gz)")


async def merge_batch(db, source, batch: List[Dict[str, Any]], apply: bool, stats: Dict[str, int]) -> None:
    if not batch:
        return
    numbers = list({str(r["company_number"]).strip().upper() for r in batch if r.get("company_number")})
    biz_rows = (
        await db.execute(select(BusinessRecord).where(BusinessRecord.registration_number.in_(numbers)))
    ).scalars().all()
    by_num = {b.registration_number: b for b in biz_rows}

    doc_values: List[Dict[str, Any]] = []
    for rec in batch:
        num = str(rec.get("company_number") or "").strip().upper()
        if not num:
            continue
        fetched_at = _parse_naive_utc(rec.get("fetched_at"))
        docs = rec.get("docs") or {}
        if not isinstance(docs, dict):
            continue

        stats["records_seen"] += 1
        for kind, d in docs.items():
            if not isinstance(d, dict):
                continue
            doc_values.append({
                "company_number": num,
                "kind": str(kind),
                "payload": d.get("json"),
                "http_status": int(d.get("status") or 200),
                "source_id": source.id if source else "ds_companies_house",
                "fetched_at": _parse_naive_utc(d.get("fetched_at") or rec.get("fetched_at")),
            })

        biz = by_num.get(num)
        if not biz:
            stats["missing_company"] += 1
            continue

        changed = False
        mapped = connector.map_people(source, docs) if source else {}

        if "officers" in docs and (biz.people_checked_at is None or biz.people_checked_at < fetched_at):
            officers = mapped.get("officers") or []
            for o in officers:
                o["v"] = CC.PEOPLE_V
            if apply:
                biz.officers = officers
                biz.people_checked_at = fetched_at
            stats["officers_updated"] += 1
            changed = True
        elif "officers" in docs:
            stats["officers_skipped_older"] += 1

        if "psc" in docs and (biz.significant_control is None or changed):
            if apply:
                biz.significant_control = mapped.get("significant_control") or []
            stats["owners_updated"] += 1
            changed = True

        if "profile" in docs and (biz.registry_read_at is None or biz.registry_read_at < fetched_at):
            if apply:
                biz.registry_read_at = fetched_at
            stats["extras_updated"] += 1
            changed = True
        elif "profile" in docs:
            stats["extras_skipped_older"] += 1

        if changed and apply:
            business_records.refresh_rank(biz)

    if apply and doc_values:
        # Only update if the incoming document is strictly newer than the server's copy.
        is_pg = db.get_bind().dialect.name == "postgresql"
        if is_pg:
            stmt = pg_insert(RegistryDoc).values(doc_values)
            stmt = stmt.on_conflict_do_update(
                index_elements=["company_number", "kind"],
                set_={
                    "payload": stmt.excluded.payload,
                    "http_status": stmt.excluded.http_status,
                    "source_id": stmt.excluded.source_id,
                    "fetched_at": stmt.excluded.fetched_at,
                },
                where=RegistryDoc.fetched_at < stmt.excluded.fetched_at,
            )
            res = await db.execute(stmt)
            stats["docs_written"] += int(res.rowcount or 0)
        else:
            for dv in doc_values:
                existing = (
                    await db.execute(
                        select(RegistryDoc).where(
                            RegistryDoc.company_number == dv["company_number"],
                            RegistryDoc.kind == dv["kind"],
                        )
                    )
                ).scalars().first()
                if not existing:
                    db.add(RegistryDoc(**dv))
                    stats["docs_written"] += 1
                elif existing.fetched_at < dv["fetched_at"]:
                    existing.payload = dv["payload"]
                    existing.http_status = dv["http_status"]
                    existing.source_id = dv["source_id"]
                    existing.fetched_at = dv["fetched_at"]
                    stats["docs_written"] += 1
        await db.commit()
    else:
        stats["docs_would_write"] += len(doc_values)


async def run_import(paths: List[Path], apply: bool, batch_size: int) -> Dict[str, int]:
    stats = {
        "records_seen": 0,
        "missing_company": 0,
        "officers_updated": 0,
        "officers_skipped_older": 0,
        "owners_updated": 0,
        "extras_updated": 0,
        "extras_skipped_older": 0,
        "docs_written": 0,
        "docs_would_write": 0,
    }
    with system_scope():
        async with AsyncSessionLocal() as db:
            source = (await db.execute(select(DataSource).where(DataSource.id == "ds_companies_house"))).scalars().first()
            if not source:
                raise RuntimeError("DataSource 'ds_companies_house' not found in database.")

            for p in paths:
                print(f"Processing {p.name} ({'APPLY' if apply else 'DRY-RUN'})...")
                batch: List[Dict[str, Any]] = []
                for rec in iter_shard_records(p):
                    batch.append(rec)
                    if len(batch) >= batch_size:
                        await merge_batch(db, source, batch, apply=apply, stats=stats)
                        batch.clear()
                if batch:
                    await merge_batch(db, source, batch, apply=apply, stats=stats)
    return stats


def main() -> int:
    parser = argparse.ArgumentParser(description="Safely merge returned CH worker shards into Postgres.")
    parser.add_argument("files", nargs="+", help="One or more .sqlite or .jsonl.gz shard output files.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Preview changes without modifying Postgres (default).")
    mode.add_argument("--apply", action="store_true", help="Write merged data into Postgres.")
    parser.add_argument("--batch-size", type=int, default=200, help="Records per DB transaction (default: 200).")
    args = parser.parse_args()

    paths = [Path(f) for f in args.files]
    for p in paths:
        if not p.exists():
            print(f"ERROR: file not found: {p}", file=sys.stderr)
            return 2

    apply = bool(args.apply)
    stats = asyncio.run(run_import(paths, apply=apply, batch_size=max(1, args.batch_size)))
    print(f"\n=== Import Summary ({'APPLIED' if apply else 'DRY-RUN — nothing written'}) ===")
    for k, v in stats.items():
        print(f"  {k:<24}: {v:,}")
    if not apply:
        print("\nRe-run with --apply when ready to write these changes to Postgres.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
