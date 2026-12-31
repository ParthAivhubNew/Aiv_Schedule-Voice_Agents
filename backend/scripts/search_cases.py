"""The automated search test set (T-3): every case in tests/search_cases.json is a sentence, the search it must become, and how many companies it must find.

    python scripts/search_cases.py                 offline: the sentence's expected model filters go through the same code checks the app uses (what the build runs)
    python scripts/search_cases.py --live URL      live: asks a running server, checks the filters and the count range, writes the report

Live needs SEARCH_CASES_USER and SEARCH_CASES_PASSWORD (an account on that server). The report is search_cases_report.md and .json, to ship with the release.
Exit code 1 when any case fails.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "tests" / "search_cases.json"


def load_cases() -> List[Dict[str, Any]]:
    return json.loads(CASES.read_text(encoding="utf-8"))["cases"]


def _same(want: Any, got: Any) -> bool:
    if isinstance(want, dict) and "has" in want:
        return isinstance(got, list) and {str(x).lower() for x in want["has"]} <= {str(x).lower() for x in got}
    low = lambda v: sorted(str(x).strip().lower() for x in v)
    if isinstance(want, list):
        return isinstance(got, list) and low(want) == low(got)
    return want == got


def check_filters(case: Dict[str, Any], filters: Dict[str, Any], *, changes: Optional[List[str]] = None, clarify: bool = False, refuse: bool = False,
                  unused: Optional[List[str]] = None) -> List[str]:
    """What is wrong with the search this case produced (empty = it passes)."""
    expect = case.get("expect") or {}
    problems: List[str] = []
    if bool(expect.get("refuse")) != bool(refuse):
        problems.append(f"expected {'a refusal' if expect.get('refuse') else 'no refusal'}, got {'one' if refuse else 'none'}")
    if bool(expect.get("clarify")) != bool(clarify):
        problems.append(f"expected {'a question' if expect.get('clarify') else 'no question'}, got {'one' if clarify else 'none'}")
    for key, want in (expect.get("filters") or {}).items():
        if not _same(want, (filters or {}).get(key)):
            problems.append(f"{key}: expected {want}, got {(filters or {}).get(key)}")
    for key in expect.get("absent") or []:
        if (filters or {}).get(key):
            problems.append(f"{key}: expected none, got {filters.get(key)}")
    if unused is not None and not clarify and not refuse and sorted(unused) != sorted(expect.get("unused") or []):
        problems.append(f"could not use: expected {expect.get('unused') or 'nothing'}, got {unused or 'nothing'}")
    need = expect.get("changes_contain")
    if need and changes is not None and not any(need in c for c in changes):
        problems.append(f"expected a note containing “{need}”")
    return problems


def run_offline() -> List[Dict[str, Any]]:
    sys.path.insert(0, str(ROOT))
    from app.services import business_records, search_check, search_guard

    results = []
    for case in load_cases():
        checked = search_guard.guard(case["q"], dict(case.get("model") or {}), {}, bcorp_listed=bool(case.get("bcorp_listed")))
        filters = {} if (checked.refuse or checked.clarify) else business_records.normalize_filters(checked.filters)
        if checked.clarify:
            filters = business_records.normalize_filters(checked.filters)
        unused = search_check.unused(case["q"], filters, case.get("not_used") or [])
        problems = check_filters(case, filters, changes=checked.changes, clarify=bool(checked.clarify), refuse=bool(checked.refuse), unused=unused)
        results.append({"id": case["id"], "q": case["q"], "ok": not problems, "problems": problems, "filters": filters, "count": None})
    return results


def _both_ways(client: Any, base: str, head: Dict[str, str], case: Dict[str, Any], filters: Dict[str, Any], count: Optional[int]) -> List[str]:
    """The same sentence in "Describe who you're after" must give the same filters and count, and the list must hold the companies the case names."""
    def ask(path: str, body: Dict[str, Any]) -> Dict[str, Any]:
        r = client.post(f"{base}/api/leads{path}", headers=head, json=body)
        return r.json() if r.status_code == 200 else {"failed": r.status_code}

    said = ask("/understand", {"text": case["q"]})
    if not said.get("understood"):
        return [f"the search box did not search: {said.get('message') or said.get('failed')}"]
    problems = [f"search box: {p}" for p in check_filters(case, said["filters"])]
    for key in (case["expect"].get("filters") or {}):
        if not _same(said["filters"].get(key), filters.get(key)):
            problems.append(f"{key}: the assistant used {filters.get(key)}, the search box {said['filters'].get(key)}")
    listed = ask("/search", {"filters": said["filters"]})
    if listed.get("total") != count:
        problems.append(f"the assistant found {count}, the search box {listed.get('total', listed)}")
    named = case.get("companies") or {}
    for wanted, names in ((True, named.get("in") or []), (False, named.get("not_in") or [])):
        for name in names:
            got = ask("/search", {"filters": {**said["filters"], "name_contains": name}})
            if "failed" in got:
                problems.append(f"{name} could not be looked for: the server answered {got['failed']}")
            elif bool(got.get("total")) != wanted:
                problems.append(f"{name} is {'missing' if wanted else 'in the list'}")
    return problems


def run_live(base: str) -> List[Dict[str, Any]]:
    import httpx

    user, password = os.getenv("SEARCH_CASES_USER", ""), os.getenv("SEARCH_CASES_PASSWORD", "")
    if not user or not password:
        raise SystemExit("Set SEARCH_CASES_USER and SEARCH_CASES_PASSWORD for the live run.")
    base = base.rstrip("/")
    with httpx.Client(timeout=180.0) as client:
        token = client.post(f"{base}/api/auth/login", json={"username": user, "password": password}).raise_for_status().json()["access_token"]
        head = {"Authorization": f"Bearer {token}"}
        results = []
        for case in load_cases():
            if "bcorp_listed" in case:
                continue  # the server decides from its own data whether B Lab's list is loaded
            r = client.post(f"{base}/api/leads/assistant/ask", headers=head, json={"message": case["q"]})
            if r.status_code != 200:
                results.append({"id": case["id"], "q": case["q"], "ok": False, "problems": [f"server answered {r.status_code}"], "filters": {}, "count": None})
                continue
            body = r.json()
            found = body.get("found") or {}
            filters = found.get("filters") or body.get("filters") or {}
            asked = bool(body.get("choices")) and not found
            problems = check_filters(case, filters, changes=None, clarify=asked and bool((case.get("expect") or {}).get("clarify")),
                                     refuse=not found and not asked and bool((case.get("expect") or {}).get("refuse")))
            count = found.get("total")
            window = case.get("count")
            if window and (count is None or not window[0] <= count <= window[1]):
                problems.append(f"count {count} outside {window[0]} to {window[1]}")
            if found and case["id"].startswith("d23-"):
                problems += _both_ways(client, base, head, case, filters, count)
            results.append({"id": case["id"], "q": case["q"], "ok": not problems, "problems": problems, "filters": filters, "count": count})
    return results


def write_report(results: List[Dict[str, Any]], where: str, directory: Path) -> None:
    failed = [r for r in results if not r["ok"]]
    lines = [f"# Search test report", "", f"Run {datetime.utcnow():%Y-%m-%d %H:%M} UTC ({where}). {len(results) - len(failed)} of {len(results)} passed.", "",
             "| Search | Result | Found | Notes |", "|---|---|---|---|"]
    for r in results:
        lines.append(f"| {r['q']} | {'pass' if r['ok'] else 'FAIL'} | {r['count'] if r['count'] is not None else ''} | {'; '.join(r['problems'])} |")
    (directory / "search_cases_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (directory / "search_cases_report.json").write_text(json.dumps({"where": where, "results": results}, indent=2, default=str), encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", metavar="URL", default="")
    ap.add_argument("--out", default=".")
    args = ap.parse_args()
    results = run_live(args.live) if args.live else run_offline()
    write_report(results, args.live or "offline", Path(args.out))
    for r in results:
        print(("pass " if r["ok"] else "FAIL ") + r["q"] + ("" if r["ok"] else "  -> " + "; ".join(r["problems"])))
    return 0 if all(r["ok"] for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
