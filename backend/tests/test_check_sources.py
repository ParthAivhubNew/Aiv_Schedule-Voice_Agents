"""The check screen names every place a run asks, and only the ones that can really run (services/company_check_job.run_sources)."""
from app.services import company_check_job as J


def keys(ready, options):
    return [s["key"] for s in J.run_sources(ready, options)]


def test_every_source_that_can_run_is_listed_in_the_order_a_company_meets_them():
    got = keys({"sources": [object()], "deep": True}, {"email": True, "social": True})
    assert got == ["records", "register", "web", "website", "email", "phone", "finder", "social"]


def test_a_source_that_cannot_run_is_not_counted():
    assert keys({"sources": [], "deep": False}, {}) == ["records", "website", "email", "phone"]
    assert "register" in keys({"sources": [object()], "deep": False}, {})
    assert "web" not in keys({"sources": [object()], "deep": False}, {})


def test_only_google_and_apollo_are_named_and_only_where_the_call_says_so():
    from app.services import company_check as CC

    chips = J.run_sources({"sources": [object()], "deep": True}, {"email": True, "social": True, "web": True})
    labels = {s["key"]: s["label"] for s in chips}
    assert labels["web"] == "Web search (Google)"  # the deep search is a Google Places lookup
    assert labels["research"] == "Web research" and labels["finder"] == "Contact email finder"  # no single provider answers these, so none is named
    text = " ".join(labels.values()).lower()
    for supplier in ("telnyx", "xai", "provero", "companies house", "apollo", "hunter"):
        assert supplier not in text
    assert CC.finder_label("apollo") == "Apollo" and CC.finder_label("Apollo:people") == "Apollo"
    assert CC.finder_label("hunter") == "Email finder" and CC.finder_label(None) == "Email finder"


def test_enrich_contact_searches_the_web_again_for_companies_already_researched(monkeypatch):
    import asyncio
    from types import SimpleNamespace

    done = SimpleNamespace(researched_at="2026-11-01", contact_name="", phone="")
    fresh = SimpleNamespace(researched_at=None, contact_name="", phone="")

    async def ready():
        return {"sources": [], "registry": False, "deep": False, "email": False, "phone": False}

    async def rates(db):
        return {}

    async def balance(db, plugin):
        return 0

    monkeypatch.setattr(J, "readiness", ready)
    monkeypatch.setattr(J.credit, "rates", rates)
    monkeypatch.setattr(J.credit, "wallet_balance", balance)
    monkeypatch.setattr(J.cc, "price_parts", lambda *a, **k: {"registry": 0, "deep": 0, "email": 0, "web": 0, "phone": 0, "social": 0, "total": 0})
    plain = asyncio.run(J.estimate(None, [done, done, fresh], False, True))
    again = asyncio.run(J.estimate(None, [done, done, fresh], False, True, False, False, True))
    assert plain["web_rows"] == 1  # only the one never looked up
    assert again["web_rows"] == 3  # every company, even the two already researched


def test_a_search_that_finds_nothing_is_marked_and_a_find_is_not():
    from app.services import company_check as CC

    assert CC.nothing_new({"spent": {"registry": 1, "web": 0, "deep": 0, "email": 0}}) is True
    assert CC.nothing_new({"spent": {"web": 1}}) is False  # the web search found something
    assert CC.nothing_new({"spent": {"web": 0, "email": 1}}) is False  # an email was found
    assert CC.nothing_new({"spent": {"registry": 1}}) is False  # the web was never searched, so nothing can be said
    assert CC.nothing_new({}) is False


def test_apollo_is_named_on_the_finder_chip_only_when_it_is_one_of_the_finders():
    with_apollo = {s["key"]: s for s in J.run_sources({"sources": [], "deep": False, "finders": ["hunter", "apollo"]}, {"email": True})}
    assert with_apollo["finder"]["providers"] == ["apollo"]
    without = {s["key"]: s for s in J.run_sources({"sources": [], "deep": False, "finders": ["hunter"]}, {"email": True})}
    assert without["finder"]["providers"] == []
    assert "hunter" not in str(without)  # no other finder is ever named


def test_ticked_sources_switch_the_steps_on_and_off():
    base = lambda: {"sources": [object()], "registry": True, "deep": True, "email": True, "finders": ["hunter", "apollo"], "phone": True}
    everything = J.apply_selection(base(), None)
    assert everything["deep"] and everything["registry"] and everything["phone"] and everything["only_finders"] is None
    some = J.apply_selection(base(), ["companies_house", "key_apollo"])
    assert some["registry"] and not some["deep"] and not some["phone"] and some["finders"] == ["apollo"] and some["only_finders"] == ["apollo"]
    assert some["web_on"] is False  # Tavily was not ticked
    none_of_the_finders = J.apply_selection(base(), ["key_google_places", "key_tavily"])
    assert none_of_the_finders["email"] is False and none_of_the_finders["deep"] and none_of_the_finders["web_on"] is True
    assert none_of_the_finders["sources"] == [] and none_of_the_finders["registry"] is False
