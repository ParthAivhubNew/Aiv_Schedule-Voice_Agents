"""Website visitors follow the Leads level an admin gives in Users & roles; call questions follow Analytics."""
from app.core import permissions as P


def _may(levels, path, method="GET"):
    need = P.required(path, method)
    return need is None or P.allows({k: levels.get(k, P.NONE) for k in P.SECTION_KEYS}, *need)


def test_visitor_names_need_leads_access():
    assert not _may({"scheduler": P.FULL, "calling": P.FULL}, "/site/visitors")
    assert not _may({"scheduler": P.FULL}, "/site/tracker")
    assert _may({"leadgen": P.VIEW}, "/site/visitors")


def test_a_viewer_cannot_change_the_websites():
    assert not _may({"leadgen": P.VIEW}, "/site/tracker", "PUT")
    assert _may({"leadgen": P.FULL}, "/site/tracker", "PUT")


def test_call_questions_follow_call_stats():
    assert not _may({"leadgen": P.FULL}, "/site/call-questions")
    assert _may({"analytics": P.VIEW}, "/site/call-questions")


def test_the_public_snippet_needs_no_role():
    assert P.required("/v/abc/hit", "POST") is None
