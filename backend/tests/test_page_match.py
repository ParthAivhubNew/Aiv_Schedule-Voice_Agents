"""One decision from both search engines' results: accept only when an engine rates the page high, the name fits, and no other organisation is also strong."""
from app.services import page_match as PM


def cand(url, name_score, **row):
    return {"value": url, "score": name_score, "_row": {"title": "t", "snippet": "s", **row}}


LI = "https://www.linkedin.com/company/"


def test_one_strong_page_is_used_even_when_only_one_engine_saw_it():
    url, opts = PM.decide({"tavily": [], "deepseek": [cand(LI + "greggs-plc", 100, rerank_score=1.65)]}, "Greggs PLC")
    assert url == LI + "greggs-plc" and opts[0]["strong"]


def test_a_lookalike_the_engine_rates_low_is_not_used():
    url, opts = PM.decide({"tavily": [cand(LI + "smith-&-sons-renovations", 76, score=0.35)], "deepseek": [cand(LI + "m-smith-joinery", 73, rerank_score=0.004)]}, "Smith and Sons Joinery Limited")
    assert url is None and opts  # asked, not guessed


def test_a_high_engine_score_without_a_fitting_name_is_not_used():
    url, _ = PM.decide({"tavily": [cand(LI + "other-company", 40, score=0.9)]}, "Acme Consulting Limited")
    assert url is None


def test_two_different_organisations_both_strong_means_ask():
    url, opts = PM.decide({"tavily": [cand(LI + "abc-gas-and-plumbing", 88, score=0.66), cand(LI + "abc-plumbing-heating", 76, score=0.74)]}, "ABC Plumbing Limited")
    assert url is None and len(opts) == 2


def test_the_ltd_twin_of_a_page_is_the_same_organisation():
    assert PM.org_key(LI + "acme-ltd") == PM.org_key(LI + "acme") == PM.org_key(LI + "Acme-Limited")
    url, _ = PM.decide({"tavily": [cand(LI + "acme", 100, score=0.8), cand(LI + "acme-ltd", 95, score=0.7)]}, "Acme Limited")
    assert url == LI + "acme"


def test_the_same_page_written_two_ways_is_one_page():
    url, opts = PM.decide({"tavily": [cand(LI + "bill%27s-restaurants", 100, score=0.76)], "deepseek": [cand(LI + "bill's-restaurants", 98, rerank_score=1.31)]}, "Bill's Restaurants Limited")
    assert url and len(opts) == 1 and opts[0]["engines"] == ["deepseek", "tavily"] and "Both searches found it" in opts[0]["reasons"]


def test_rejected_page_is_remembered_and_pasted_page_replaces_it():
    from types import SimpleNamespace
    from app.services import linkedin_lookup as LI, social_lookup as SL

    biz = SimpleNamespace(raw_data={})
    LI.reject(biz, "", "https://www.linkedin.com/company/acme-uk")
    assert biz.raw_data["linkedin"]["company"]["rejected"] == ["https://www.linkedin.com/company/acme-uk"]
    LI.pasted(biz, "", "https://www.linkedin.com/company/acme")
    slot = biz.raw_data["linkedin"]["company"]
    assert slot["url"].endswith("/acme") and slot["by"] == "paste" and slot["rejected"]
    SL.reject(biz, "facebook", "https://www.facebook.com/wrong")
    SL.pasted(biz, "facebook", "https://www.facebook.com/right")
    assert biz.raw_data["socials"]["facebook"]["url"].endswith("/right") and biz.raw_data["socials"]["facebook"]["rejected"]
