"""Smart, low-CPU, standalone Companies House API downloader (zero pip dependencies).

Designed to run across 4 places simultaneously (server, my PC, member1, member2)
with zero overlap, safe pause/resume/cancel, optional autostart, and resilience
to PC sleep, restarts, internet drops, and API rate limits.

Requirements: Python 3.9+ only. No pip install required.
"""
from __future__ import annotations

import argparse
import base64
import csv
import getpass
import gzip
import hashlib
import json
import os
import signal
import sqlite3
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

BASE_URL = "https://api.company-information.service.gov.uk"
CH_CALLS_PER_5_MIN = 600
ENDPOINTS = {
    "profile": "/company/{id}",
    "officers": "/company/{id}/officers?items_per_page=100",
    "psc": "/company/{id}/persons-with-significant-control?items_per_page=100",
    "filing_history": "/company/{id}/filing-history?items_per_page=100",
    "charges": "/company/{id}/charges?items_per_page=100",
    "insolvency": "/company/{id}/insolvency",
}
OUTAGE_WAITS = (15, 30, 60, 120, 300)
MAX_RETRY_ATTEMPTS = 5
USER_AGENT = "AIVHub-CH-Worker/2.0"


# ── Low CPU / background priority ──────────────────────────────────────────────
def lower_process_priority() -> None:
    """Keep this process polite so teammates never notice CPU/UI slowdown."""
    try:
        if os.name == "nt":
            import ctypes

            BELOW_NORMAL_PRIORITY_CLASS = 0x00004000
            handle = ctypes.windll.kernel32.GetCurrentProcess()
            ctypes.windll.kernel32.SetPriorityClass(handle, BELOW_NORMAL_PRIORITY_CLASS)
        elif hasattr(os, "nice"):
            os.nice(10)
    except Exception:
        pass


# ── Errors ─────────────────────────────────────────────────────────────────────
class WorkerError(Exception):
    pass


class RateLimited(WorkerError):
    def __init__(self, wait: float):
        super().__init__(f"Rate limited (429), waiting {int(wait)}s")
        self.wait = wait


class KeyRejected(WorkerError):
    pass


class NetworkOutage(WorkerError):
    pass


class Halted(WorkerError):
    pass


# ── Thread-safe rate pacer (0% CPU while waiting) ──────────────────────────────
class Pacer:
    """Spaces every API call evenly across the 5-min window."""

    def __init__(self, interval: float):
        self.interval = max(0.05, float(interval))
        self._lock = threading.Lock()
        self._next = 0.0
        self._halt_event = threading.Event()

    def halt(self) -> None:
        self._halt_event.set()

    def reset_halt(self) -> None:
        self._halt_event.clear()

    @property
    def halted(self) -> bool:
        return self._halt_event.is_set()

    def wait(self, stop_event: threading.Event) -> None:
        if self._halt_event.is_set() or stop_event.is_set():
            raise Halted("halted")
        with self._lock:
            now = time.monotonic()
            slot = max(now, self._next)
            self._next = slot + self.interval
        delay = slot - time.monotonic()
        if delay > 0:
            if self._halt_event.wait(delay) or stop_event.is_set():
                raise Halted("halted")
        if self._halt_event.is_set() or stop_event.is_set():
            raise Halted("halted")


# ── Crash-safe SQLite store (WAL + FULL sync) ──────────────────────────────────
SCHEMA_SQL = """
PRAGMA journal_mode = WAL;
PRAGMA synchronous = FULL;

CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS companies (
    company_number TEXT PRIMARY KEY,
    mode TEXT NOT NULL DEFAULT 'both',
    owners INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'pending',  -- pending | done | failed
    attempts INTEGER NOT NULL DEFAULT 0,
    last_error TEXT NOT NULL DEFAULT '',
    fetched_at TEXT,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_companies_status ON companies(status);

CREATE TABLE IF NOT EXISTS docs (
    company_number TEXT NOT NULL,
    kind TEXT NOT NULL,
    http_status INTEGER NOT NULL,
    payload_json TEXT,
    fetched_at TEXT NOT NULL,
    PRIMARY KEY (company_number, kind)
);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def open_db(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=30, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_SQL)
    conn.commit()
    return conn


def set_meta(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (key, value))
    conn.commit()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_manifest(shard_path: Path, manifest_path: Path) -> Optional[dict]:
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    actual = sha256_file(shard_path)
    for shard in data.get("shards") or []:
        if shard.get("file") == shard_path.name:
            if shard.get("sha256") and shard["sha256"] != actual:
                raise SystemExit(
                    f"ERROR: SHA256 mismatch for {shard_path.name}!\n"
                    f"  Expected: {shard['sha256']}\n"
                    f"  Actual  : {actual}\n"
                    "Do not run a modified or mismatched shard file."
                )
            return {
                "batch_id": data.get("batch_id", ""),
                "part": str(shard.get("part") or ""),
                "sha256": actual,
            }
    print(f"WARNING: {shard_path.name} not listed in {manifest_path.name}; continuing anyway.")
    return {"batch_id": data.get("batch_id", ""), "part": "", "sha256": actual}


def load_shard_into_db(
    conn: sqlite3.Connection,
    shard_path: Path,
    manifest_info: Optional[dict] = None,
    worker_name: str = "",
) -> int:
    ts = now_iso()
    rows: List[Tuple[str, str, int, str]] = []
    with open(shard_path, "r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames or "company_number" not in reader.fieldnames:
            f.seek(0)
            for line in f:
                num = line.strip().split(",")[0].strip().upper()
                if num and num != "COMPANY_NUMBER":
                    rows.append((num, "both", 0, ts))
        else:
            for row in reader:
                num = (row.get("company_number") or "").strip().upper()
                if not num:
                    continue
                mode = (row.get("mode") or "both").strip().lower()
                if mode not in ("officers", "extras", "both"):
                    mode = "both"
                owners = 1 if str(row.get("owners") or "0").strip() in ("1", "true", "True", "yes") else 0
                rows.append((num, mode, owners, ts))

    conn.executemany(
        """
        INSERT OR IGNORE INTO companies (company_number, mode, owners, status, attempts, last_error, updated_at)
        VALUES (?, ?, ?, 'pending', 0, '', ?)
        """,
        rows,
    )
    meta = {
        "shard_file": shard_path.name,
        "shard_sha256": (manifest_info or {}).get("sha256") or sha256_file(shard_path),
        "batch_id": (manifest_info or {}).get("batch_id", ""),
        "part": (manifest_info or {}).get("part", ""),
        "loaded_at": ts,
    }
    if worker_name:
        meta["worker_name"] = worker_name
    conn.executemany("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", list(meta.items()))
    conn.commit()
    return len(rows)


def get_counts(conn: sqlite3.Connection) -> Dict[str, int]:
    rows = conn.execute("SELECT status, count(*) AS c FROM companies GROUP BY status").fetchall()
    counts = {"pending": 0, "done": 0, "failed": 0}
    for r in rows:
        counts[r["status"]] = int(r["c"])
    counts["total"] = sum(counts.values())
    return counts


def export_jsonl_gz(conn: sqlite3.Connection, out_path: Path) -> int:
    """Export all completed companies and their raw API docs as a compact .jsonl.gz."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    meta = dict(conn.execute("SELECT key, value FROM meta").fetchall())
    worker_name = meta.get("worker_name", "")
    written = 0
    with gzip.open(out_path, "wt", encoding="utf-8") as gz:
        cur = conn.execute(
            "SELECT company_number, mode, owners, fetched_at FROM companies WHERE status = 'done' ORDER BY company_number"
        )
        for comp in cur:
            num = comp["company_number"]
            doc_rows = conn.execute(
                "SELECT kind, http_status, payload_json, fetched_at FROM docs WHERE company_number = ?",
                (num,),
            ).fetchall()
            docs: Dict[str, Any] = {}
            for d in doc_rows:
                docs[d["kind"]] = {
                    "status": int(d["http_status"]),
                    "json": json.loads(d["payload_json"]) if d["payload_json"] is not None else None,
                    "fetched_at": d["fetched_at"],
                }
            record = {
                "company_number": num,
                "mode": comp["mode"],
                "owners": bool(comp["owners"]),
                "fetched_at": comp["fetched_at"],
                "worker": worker_name,
                "docs": docs,
            }
            gz.write(json.dumps(record, separators=(",", ":")) + "\n")
            written += 1
    return written


# ── HTTP client (stdlib urllib) ────────────────────────────────────────────────
def _retry_after(headers: Any) -> float:
    try:
        ra = headers.get("Retry-After")
        if ra:
            return min(max(float(ra), 5.0), 310.0)
        reset = headers.get("X-Ratelimit-Reset")
        if reset:
            return min(max(float(reset) - time.time(), 5.0), 310.0)
    except (ValueError, TypeError):
        pass
    return 60.0


def fetch_endpoint(
    auth_header: str,
    base_url: str,
    kind: str,
    company_number: str,
    pacer: Pacer,
    stop_event: threading.Event,
    timeout: int = 25,
) -> Dict[str, Any]:
    pacer.wait(stop_event)
    url = base_url.rstrip("/") + ENDPOINTS[kind].format(id=company_number)
    req = urllib.request.Request(
        url,
        headers={
            "Authorization": auth_header,
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            status = int(resp.status)
    except urllib.error.HTTPError as err:
        code = int(err.code)
        if code == 404:
            return {"status": 404, "json": None}
        if code == 429:
            raise RateLimited(_retry_after(err.headers)) from err
        if code in (401, 403):
            raise KeyRejected(f"HTTP {code}: Companies House rejected the API key. Check it is valid and active.") from err
        if code >= 500:
            raise NetworkOutage(f"HTTP {code} from Companies House for {company_number}") from err
        raise WorkerError(f"HTTP {code} for {company_number} ({kind})") from err
    except (urllib.error.URLError, TimeoutError, OSError) as err:
        raise NetworkOutage(f"Network error for {company_number} ({kind}): {err}") from err

    try:
        payload = json.loads(raw.decode("utf-8"))
    except ValueError as err:
        raise WorkerError(f"Invalid JSON for {company_number} ({kind})") from err
    return {"status": status, "json": payload}


def extra_kinds(profile: Optional[Dict[str, Any]]) -> List[str]:
    p = profile or {}
    out = ["filing_history"]
    if p.get("has_charges"):
        out.append("charges")
    if p.get("has_insolvency_history"):
        out.append("insolvency")
    return out


def fetch_company(
    auth_header: str,
    base_url: str,
    company_number: str,
    mode: str,
    owners: bool,
    pacer: Pacer,
    stop_event: threading.Event,
) -> Dict[str, Dict[str, Any]]:
    kinds: List[str] = []
    if mode in ("officers", "both"):
        kinds.append("officers")
    if owners:
        kinds.append("psc")
    if mode in ("extras", "both"):
        kinds.append("profile")

    docs: Dict[str, Dict[str, Any]] = {}
    for kind in kinds:
        docs[kind] = fetch_endpoint(auth_header, base_url, kind, company_number, pacer, stop_event)

    if mode in ("extras", "both"):
        profile_json = (docs.get("profile") or {}).get("json")
        for kind in extra_kinds(profile_json):
            docs[kind] = fetch_endpoint(auth_header, base_url, kind, company_number, pacer, stop_event)

    return docs


def _fmt_duration(seconds: float) -> str:
    if seconds <= 0 or seconds > 1e8:
        return "?"
    s = int(seconds)
    d, s = divmod(s, 86400)
    h, s = divmod(s, 3600)
    m, s = divmod(s, 60)
    if d:
        return f"{d}d {h}h"
    if h:
        return f"{h}h {m}m"
    if m:
        return f"{m}m {s}s"
    return f"{s}s"


def _control_flags(work_dir: Path) -> Tuple[Path, Path]:
    return work_dir / "PAUSE", work_dir / "CANCEL"


def run_worker(
    conn: sqlite3.Connection,
    db_path: Path,
    api_key: str,
    share: int,
    workers: int,
    base_url: str,
    batch_size: int,
) -> int:
    lower_process_priority()
    stop_event = threading.Event()
    pause_file, cancel_file = _control_flags(db_path.parent)

    def _on_signal(signum, _frame):
        if not stop_event.is_set():
            print("\nStopping cleanly after current request finishes (all progress is saved)...")
            stop_event.set()
        else:
            print("\nForced exit.")
            raise SystemExit(130)

    signal.signal(signal.SIGINT, _on_signal)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _on_signal)

    token = base64.b64encode(f"{api_key}:".encode("utf-8")).decode("ascii")
    auth_header = f"Basic {token}"
    interval = 300.0 / (CH_CALLS_PER_5_MIN * max(10, min(share, 100)) / 100.0)
    pacer = Pacer(interval)

    outage_streak = 0
    in_a_row_outage = 0
    session_done = 0
    session_start = time.monotonic()

    counts = get_counts(conn)
    set_meta(conn, "state", "running")
    set_meta(conn, "last_started_at", now_iso())

    print(
        f"Worker started (low CPU priority) | DB: {db_path.name}\n"
        f"  done={counts['done']:,} | pending={counts['pending']:,} | failed={counts['failed']:,} | total={counts['total']:,}\n"
        f"  rate={share}% ({interval:.2f}s/call) | threads={workers}\n"
        f"  Controls: PAUSE.bat (or Ctrl+C) to pause | CANCEL.bat to stop cleanly | RESUME.bat to continue\n"
    )

    while not stop_event.is_set():
        if cancel_file.exists():
            set_meta(conn, "state", "cancelled")
            set_meta(conn, "cancelled_at", now_iso())
            counts = get_counts(conn)
            print(
                f"\nCANCELLED cleanly. Your saved data is safe: "
                f"done={counts['done']:,} pending={counts['pending']:,} failed={counts['failed']:,}\n"
                "You can still export done companies with EXPORT_FOR_SERVER.bat or restart later."
            )
            return 0

        if pause_file.exists():
            set_meta(conn, "state", "paused")
            set_meta(conn, "paused_at", now_iso())
            print("\nPAUSED cleanly. Progress is saved. Run RESUME.bat (or remove PAUSE file) to continue.")
            return 0

        batch = conn.execute(
            """
            SELECT company_number, mode, owners, attempts
            FROM companies
            WHERE status = 'pending'
            ORDER BY company_number
            LIMIT ?
            """,
            (batch_size,),
        ).fetchall()
        if not batch:
            set_meta(conn, "state", "completed")
            set_meta(conn, "completed_at", now_iso())
            counts = get_counts(conn)
            print(f"\nALL DONE! done={counts['done']:,} failed={counts['failed']:,} total={counts['total']:,}")
            return 0

        if pacer.halted:
            pacer.reset_halt()

        wait_seconds = 0.0
        outage_hit = False
        fatal_error = ""

        def _task(row: sqlite3.Row):
            num = row["company_number"]
            try:
                docs = fetch_company(auth_header, base_url, num, row["mode"], bool(row["owners"]), pacer, stop_event)
                return row, docs, None
            except Halted:
                return row, None, None
            except (RateLimited, KeyRejected) as err:
                pacer.halt()
                return row, None, err
            except NetworkOutage as err:
                return row, None, err
            except WorkerError as err:
                return row, None, err

        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(_task, r) for r in batch]
            for fut in as_completed(futures):
                row, docs, err = fut.result()
                num = row["company_number"]
                ts = now_iso()

                if err is None and docs is None:
                    continue

                if isinstance(err, KeyRejected):
                    fatal_error = str(err)
                    continue

                if isinstance(err, RateLimited):
                    wait_seconds = max(wait_seconds, err.wait)
                    continue

                if isinstance(err, NetworkOutage):
                    in_a_row_outage += 1
                    conn.execute(
                        "UPDATE companies SET last_error = ?, updated_at = ? WHERE company_number = ?",
                        (str(err)[:300], ts, num),
                    )
                    if in_a_row_outage >= 5:
                        outage_hit = True
                        pacer.halt()
                    continue

                if isinstance(err, WorkerError):
                    attempts = int(row["attempts"]) + 1
                    new_status = "failed" if attempts >= MAX_RETRY_ATTEMPTS else "pending"
                    conn.execute(
                        "UPDATE companies SET status = ?, attempts = ?, last_error = ?, updated_at = ? WHERE company_number = ?",
                        (new_status, attempts, str(err)[:300], ts, num),
                    )
                    continue

                in_a_row_outage = 0
                outage_streak = 0
                doc_rows = [
                    (num, kind, int(d["status"]), json.dumps(d["json"]) if d["json"] is not None else None, ts)
                    for kind, d in docs.items()
                ]
                with conn:
                    conn.executemany(
                        """
                        INSERT OR REPLACE INTO docs (company_number, kind, http_status, payload_json, fetched_at)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        doc_rows,
                    )
                    conn.execute(
                        """
                        UPDATE companies
                        SET status = 'done', attempts = attempts + 1, last_error = '', fetched_at = ?, updated_at = ?
                        WHERE company_number = ?
                        """,
                        (ts, ts, num),
                    )
                session_done += 1

        conn.commit()

        if fatal_error:
            set_meta(conn, "state", "key_rejected")
            set_meta(conn, "last_error", fatal_error[:300])
            print(f"\nERROR (stopped safely, progress saved): {fatal_error}", file=sys.stderr)
            return 1

        if outage_hit:
            wait = OUTAGE_WAITS[min(outage_streak, len(OUTAGE_WAITS) - 1)]
            outage_streak += 1
            in_a_row_outage = 0
            print(f"[{now_iso()}] Network/API unreachable — waiting {wait}s before retrying...")
            if stop_event.wait(wait):
                break
            continue

        if wait_seconds > 0:
            print(f"[{now_iso()}] Companies House asked to slow down (429) — waiting {int(wait_seconds)}s...")
            if stop_event.wait(wait_seconds):
                break
            continue

        counts = get_counts(conn)
        elapsed = max(1.0, time.monotonic() - session_start)
        rate_per_min = (session_done / elapsed) * 60.0
        eta = (counts["pending"] / (session_done / elapsed)) if session_done > 0 else 0
        pct = (counts["done"] / counts["total"] * 100.0) if counts["total"] else 0.0
        print(
            f"[{now_iso()}] {counts['done']:,}/{counts['total']:,} ({pct:.2f}%) | "
            f"pending={counts['pending']:,} failed={counts['failed']:,} | "
            f"{rate_per_min:.1f} co/min | ETA {_fmt_duration(eta)}",
            flush=True,
        )

    set_meta(conn, "state", "paused")
    set_meta(conn, "paused_at", now_iso())
    counts = get_counts(conn)
    print(f"\nStopped cleanly. done={counts['done']:,} pending={counts['pending']:,} failed={counts['failed']:,}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Smart, low-CPU, resumable Companies House API worker.")
    parser.add_argument("--shard", help="Assigned shard CSV file (e.g. shard_2.csv).")
    parser.add_argument("--manifest", help="Optional manifest.json to verify shard SHA256 checksum.")
    parser.add_argument("--db", help="Local SQLite database path (default: worker_<shard_stem>.sqlite).")
    parser.add_argument("--worker-name", default="", help="Optional label (e.g. my_pc, member1, member2).")
    parser.add_argument("--api-key", help="Companies House API key (prefer CH_API_KEY env var or hidden prompt).")
    parser.add_argument("--share", type=int, default=75, help="%% of CH 600 calls/5min limit (default: 75).")
    parser.add_argument("--workers", type=int, default=2, help="Concurrent HTTP threads (default: 2 for low PC load).")
    parser.add_argument("--batch-size", type=int, default=10, help="Companies per checkpoint batch (default: 10).")
    parser.add_argument("--base-url", default=BASE_URL, help="API base URL (override only for testing).")
    parser.add_argument("--status", action="store_true", help="Show progress and exit.")
    parser.add_argument("--retry-failed", action="store_true", help="Reset failed rows back to pending.")
    parser.add_argument("--export-jsonl", help="Export all done companies to .jsonl.gz and exit.")
    args = parser.parse_args()

    if args.db:
        db_path = Path(args.db)
    elif args.shard:
        db_path = Path(args.shard).with_name(f"worker_{Path(args.shard).stem}.sqlite")
    else:
        print("ERROR: provide --shard <file.csv> and/or --db <file.sqlite>.", file=sys.stderr)
        return 2

    conn = open_db(db_path)

    if args.shard:
        shard_path = Path(args.shard)
        if not shard_path.exists():
            print(f"ERROR: shard file not found: {shard_path}", file=sys.stderr)
            return 2
        manifest_info = None
        if args.manifest:
            manifest_path = Path(args.manifest)
            if manifest_path.exists():
                manifest_info = verify_manifest(shard_path, manifest_path)
            else:
                print(f"ERROR: manifest file not found: {manifest_path}", file=sys.stderr)
                return 2
        loaded = load_shard_into_db(conn, shard_path, manifest_info, worker_name=args.worker_name)
        print(f"Loaded {shard_path.name} ({loaded:,} rows verified, existing progress preserved).")

    if args.retry_failed:
        cur = conn.execute("UPDATE companies SET status = 'pending', attempts = 0 WHERE status = 'failed'")
        conn.commit()
        print(f"Reset {cur.rowcount:,} failed rows back to pending.")

    if args.export_jsonl:
        out_path = Path(args.export_jsonl)
        n = export_jsonl_gz(conn, out_path)
        size_mb = out_path.stat().st_size / (1024 * 1024) if out_path.exists() else 0
        print(f"Exported {n:,} completed companies to {out_path} ({size_mb:.2f} MB)")
        return 0

    if args.status:
        counts = get_counts(conn)
        meta = dict(conn.execute("SELECT key, value FROM meta").fetchall())
        print(f"Database : {db_path}")
        print(f"State    : {meta.get('state', 'ready')}")
        if meta.get("worker_name"):
            print(f"Worker   : {meta['worker_name']}")
        if meta.get("batch_id"):
            print(f"Batch ID : {meta['batch_id']}")
        if meta.get("shard_file"):
            print(f"Shard    : {meta['shard_file']} (part {meta.get('part') or '?'})")
        pct = (counts["done"] / counts["total"] * 100.0) if counts["total"] else 0.0
        print(f"Progress : {counts['done']:,} / {counts['total']:,} ({pct:.2f}%)")
        print(f"Pending  : {counts['pending']:,}")
        print(f"Failed   : {counts['failed']:,}")
        return 0

    api_key = (args.api_key or os.environ.get("CH_API_KEY") or "").strip()
    if not api_key:
        if not sys.stdin.isatty():
            print("ERROR: no API key provided. Set CH_API_KEY environment variable or pass --api-key.", file=sys.stderr)
            return 2
        api_key = getpass.getpass("Enter your Companies House API key (hidden): ").strip()
    if not api_key:
        print("ERROR: API key cannot be empty.", file=sys.stderr)
        return 2

    return run_worker(
        conn=conn,
        db_path=db_path,
        api_key=api_key,
        share=args.share,
        workers=max(1, min(args.workers, 8)),
        base_url=args.base_url,
        batch_size=max(1, min(args.batch_size, 50)),
    )


if __name__ == "__main__":
    raise SystemExit(main())
