"""The My territory list order: best fit first, then a reason to contact now, then name without leading punctuation."""
from datetime import date, timedelta

from app.services import territory as T

TODAY = date(2026, 12, 4)


def test_name_key_ignores_leading_punctuation():
    names = ["&INC", "& HALT", "'THE GEORGE", "0X DEAD", "Acme"]
    assert sorted(names, key=T.name_key) == ["0X DEAD", "Acme", "& HALT", "&INC", "'THE GEORGE"]
    assert T.name_key("& HALT LIMITED") == "halt limited"
    assert T.name_key("'The George") == "the george"
    assert T.name_key("&&&") == "&&&"


def test_reason_rank_order():
    new_dir = {"new_director_on": (TODAY - timedelta(days=30)).isoformat()}
    new_co = {"incorporated_on": TODAY - timedelta(days=100)}
    old = {"incorporated_on": TODAY - timedelta(days=4000), "new_director_on": (TODAY - timedelta(days=400)).isoformat()}
    assert [T.reason_rank(f, TODAY) for f in (new_dir, new_co, old, {})] == [0, 1, 2, 2]


def test_property_company_names_are_recognised():
    assert T._RTM.search("27 ELM ROAD RTM COMPANY LIMITED")
    assert not T._RTM.search("ARTMAN PLUMBING LTD")
    assert "freehold" in T.PROPERTY_NAME_WORDS and T.PROPERTY_SIC == "98000"
