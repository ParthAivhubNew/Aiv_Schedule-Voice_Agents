"""Tests for the standalone distributed Companies House shard worker."""
from __future__ import annotations

import csv
import gzip
import hashlib
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_WORKER_DIR = _ROOT / "tools" / "ch_worker"
if str(_WORKER_DIR) not in sys.path:
    sys.path.insert(0, str(_WORKER_DIR))

import ch_worker  # noqa: E402


def _make_shard(path: Path, numbers: list[str], mode: str = "both") -> str:
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["company_number", "mode", "owners"])
        for n in numbers:
            w.writerow([n, mode, "0"])
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _start_fake_ch(routes: dict[str, tuple[int, dict | None]]):
    calls: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            calls.append(self.path)
            auth = self.headers.get("Authorization", "")
            if not auth.startswith("Basic "):
                self.send_response(401)
                self.end_headers()
                return
            path_only = self.path.split("?")[0]
            status, body = routes.get(path_only, (404, None))
            self.send_response(status)
            if status == 429:
                self.send_header("Retry-After", "5")
            if body is not None:
                raw = json.dumps(body).encode("utf-8")
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
            else:
                self.end_headers()

        def log_message(self, format, *args):  # noqa: A002
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{port}", calls


def test_manifest_verification_and_resume(tmp_path: Path):
    shard = tmp_path / "shard_1.csv"
    sha = _make_shard(shard, ["00000001", "00000002"], mode="both")
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({
        "batch_id": "test_batch",
        "shards": [{"part": 1, "file": "shard_1.csv", "sha256": sha}],
    }), encoding="utf-8")

    routes = {
        "/company/00000001": (200, {"company_name": "Alpha Ltd", "has_charges": True, "has_insolvency_history": False}),
        "/company/00000001/officers": (200, {"items": [{"name": "DOE, Jane", "officer_role": "director"}]}),
        "/company/00000001/filing-history": (200, {"items": []}),
        "/company/00000001/charges": (200, {"items": [{"status": "outstanding"}]}),
        "/company/00000002": (200, {"company_name": "Beta Ltd", "has_charges": False, "has_insolvency_history": False}),
        "/company/00000002/officers": (200, {"items": []}),
        "/company/00000002/filing-history": (200, {"items": []}),
    }
    server, base_url, calls = _start_fake_ch(routes)
    try:
        db_path = tmp_path / "worker_shard_1.sqlite"
        conn = ch_worker.open_db(db_path)
        info = ch_worker.verify_manifest(shard, manifest)
        assert info["batch_id"] == "test_batch"
        ch_worker.load_shard_into_db(conn, shard, info)

        # First run downloads both companies
        rc = ch_worker.run_worker(conn, db_path, "secret-key-123", share=100, workers=2, base_url=base_url, batch_size=10)
        assert rc == 0
        counts = ch_worker.get_counts(conn)
        assert counts == {"pending": 0, "done": 2, "failed": 0, "total": 2}
        # API key must never appear anywhere in the SQLite file
        assert b"secret-key-123" not in db_path.read_bytes()

        # Re-loading and re-running makes ZERO additional API calls (resume/idempotency)
        calls_after_first = len(calls)
        ch_worker.load_shard_into_db(conn, shard, info)
        rc2 = ch_worker.run_worker(conn, db_path, "secret-key-123", share=100, workers=2, base_url=base_url, batch_size=10)
        assert rc2 == 0
        assert len(calls) == calls_after_first

        # Verify charges fetched only for company with has_charges=True
        assert any("/company/00000001/charges" in c for c in calls)
        assert not any("/company/00000002/charges" in c for c in calls)

        # Export jsonl.gz round-trip check
        out_gz = tmp_path / "shard_1_export.jsonl.gz"
        exported = ch_worker.export_jsonl_gz(conn, out_gz)
        assert exported == 2
        with gzip.open(out_gz, "rt", encoding="utf-8") as gz:
            rows = [json.loads(line) for line in gz]
        assert {r["company_number"] for r in rows} == {"00000001", "00000002"}
        alpha = next(r for r in rows if r["company_number"] == "00000001")
        assert set(alpha["docs"].keys()) == {"profile", "officers", "filing_history", "charges"}
        conn.close()
    finally:
        server.shutdown()


def test_pause_file_stops_cleanly(tmp_path: Path):
    shard = tmp_path / "shard_1.csv"
    _make_shard(shard, ["00000001"], mode="officers")
    db_path = tmp_path / "worker_shard_1.sqlite"
    conn = ch_worker.open_db(db_path)
    ch_worker.load_shard_into_db(conn, shard)
    (tmp_path / "PAUSE").write_text("", encoding="utf-8")

    rc = ch_worker.run_worker(conn, db_path, "any-key", share=100, workers=1, base_url="http://127.0.0.1:9", batch_size=5)
    assert rc == 0
    assert ch_worker.get_counts(conn)["pending"] == 1
    conn.close()


def test_key_rejected_halts_without_failing_company(tmp_path: Path):
    shard = tmp_path / "shard_1.csv"
    _make_shard(shard, ["00000001"], mode="officers")
    server, base_url, _ = _start_fake_ch({"/company/00000001/officers": (401, None)})
    try:
        db_path = tmp_path / "worker_shard_1.sqlite"
        conn = ch_worker.open_db(db_path)
        ch_worker.load_shard_into_db(conn, shard)
        rc = ch_worker.run_worker(conn, db_path, "bad-key", share=100, workers=1, base_url=base_url, batch_size=5)
        assert rc == 1
        assert ch_worker.get_counts(conn) == {"pending": 1, "done": 0, "failed": 0, "total": 1}
        conn.close()
    finally:
        server.shutdown()


def test_manifest_mismatch_refused(tmp_path: Path):
    shard = tmp_path / "shard_1.csv"
    _make_shard(shard, ["00000001"], mode="officers")
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({
        "batch_id": "test_batch",
        "shards": [{"part": 1, "file": "shard_1.csv", "sha256": "0" * 64}],
    }), encoding="utf-8")
    with pytest.raises(SystemExit):
        ch_worker.verify_manifest(shard, manifest)
