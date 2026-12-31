"""T-3: the test searches in search_cases.json must keep producing the searches they expect. A failure fails the build."""
import importlib.util
import json
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("search_cases", BACKEND / "scripts" / "search_cases.py")
SC = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(SC)

OFFLINE = {r["id"]: r for r in SC.run_offline()}


@pytest.mark.parametrize("case", SC.load_cases(), ids=lambda c: c["id"])
def test_a_test_search_becomes_the_search_it_expects(case):
    result = OFFLINE[case["id"]]
    assert result["ok"], f"“{case['q']}”: " + "; ".join(result["problems"])


def test_the_checker_catches_a_wrong_search():
    case = {"expect": {"filters": {"sic_codes": ["43220"], "postcode_prefixes": ["OX"]}, "absent": ["towns"]}}
    assert SC.check_filters(case, {"sic_codes": ["43220"], "postcode_prefixes": ["OX"]}) == []
    wrong = SC.check_filters(case, {"sic_codes": ["43210"], "postcode_prefixes": ["OX"], "towns": ["oxford"]})
    assert any("sic_codes" in p for p in wrong) and any("towns" in p for p in wrong)
    assert SC.check_filters({"expect": {"refuse": True}}, {}, refuse=False)


def test_the_checker_catches_a_condition_nobody_was_told_about():
    case = {"expect": {"filters": {}, "unused": ["family-run"]}}
    assert SC.check_filters(case, {}, unused=["family-run"]) == []
    assert SC.check_filters(case, {}, unused=[]) and SC.check_filters({"expect": {}}, {}, unused=["Langley"])


def test_a_count_window_is_part_of_the_case_file():
    cases = json.loads((BACKEND / "tests" / "search_cases.json").read_text(encoding="utf-8"))["cases"]
    assert next(c for c in cases if c["id"] == "plumbers-oxfordshire")["count"] == [380, 600]


def test_a_turnover_request_is_answered_by_the_checks_before_the_model():
    import sys
    sys.path.insert(0, str(BACKEND))
    from app.services import search_guard

    ask = search_guard.turnover_precheck("Companies with under £1 Million in Revenue", {})
    assert ask and ask.clarify and "Where?" in ask.clarify["question"] and ask.clarify["options"][0] == "My territory"
    refuse = search_guard.turnover_precheck("companies with turnover over £5m", {})
    assert refuse and "Dun & Bradstreet is not connected" in refuse.refuse
    assert search_guard.turnover_precheck("plumbers in Reading", {}) is None
    assert search_guard.turnover_precheck("under £1 million turnover", {"towns": ["bath"]}) is None
