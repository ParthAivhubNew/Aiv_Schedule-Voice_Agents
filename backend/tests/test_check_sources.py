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
    assert labels["web"] == "Web search (Google)"  # the deep search is a Google Places lookup (no names given: the old words)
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


def test_tps_screening_runs_only_when_ticked_and_is_named_on_the_run():
    base = lambda: {"sources": [], "registry": False, "deep": False, "email": False, "finders": [], "phone": True, "tps": True}
    assert J.apply_selection(base(), None)["tps"] is False  # paid for on its own: never part of a run nobody ticked it for
    assert J.apply_selection(base(), ["telnyx_lookup", "provero_tps"])["tps"] is True
    assert J.apply_selection(base(), ["telnyx_lookup"])["tps"] is False
    assert J.apply_selection({**base(), "tps": False}, ["provero_tps"])["tps"] is False  # ticked, but the screening service isn't set up
    assert "screening" in [s["key"] for s in J.run_sources({"sources": []}, {"tps": True})]
    assert "screening" not in [s["key"] for s in J.run_sources({"sources": []}, {})]


def test_tps_screening_is_priced_per_five_numbers_in_the_most_a_run_can_cost():
    from app.services import company_check as CC

    rates = {"lead_tps_check": {"credits": 2}}
    p = CC.price_parts(rates, 3, 0, registry=False, deep=False, email=False, tps_numbers=6)
    assert p["tps"] == 3 and p["total"] == 3  # 6 numbers = 1.2 units x 2 credits = 2.4 -> 3
    assert CC.price_parts(rates, 3, 0, registry=False, deep=False, email=False)["tps"] == 0


def test_what_each_source_did_is_added_up_per_run():
    total = {}
    J.tally_trail(total, {"records": {"state": "asked", "found": True, "sources": ["ds_companies_house", "ds_ico"]},
                          "finder": {"state": "skipped", "why": "no_contact"},
                          "phone": {"state": "asked", "found": True}})
    J.tally_trail(total, {"records": {"state": "asked", "found": False, "sources": []},
                          "finder": {"state": "asked", "found": True, "by": "Hunter"},
                          "phone": {"state": "skipped", "why": "no_phone"}})
    assert total["records"]["asked"] == 2 and total["records"]["found"] == 1
    assert total["records"]["sources"] == {"ds_companies_house": 1, "ds_ico": 1}
    assert total["finder"] == {"asked": 1, "found": 1, "skipped": {"no_contact": 1}, "by": {"Hunter": 1}, "sources": {}}
    assert total["phone"]["asked"] == 1 and total["phone"]["skipped"] == {"no_phone": 1}
    assert J.tally_trail({}, None) == {}


def test_the_phone_check_says_why_a_company_was_not_asked():
    from app.services import company_check as CC

    assert CC.phone_trail({"state": "ok"}, {"verified": True}) == {"state": "asked", "found": True}
    assert CC.phone_trail({"state": "ok"}, {"state": "ok"}) == {"state": "asked", "found": False}  # asked, the network had no answer
    assert CC.phone_trail({"state": "none"}, {}) == {"state": "skipped", "why": "no_phone"}
    assert CC.phone_trail({"state": "invalid"}, {}) == {"state": "skipped", "why": "bad_phone"}
    assert CC.record_sources([{"source_id": "ds_ico"}, {"x": 1}, "junk"]) == ["ds_ico"]
    assert CC.record_sources(None) == []


def test_social_pages_say_when_web_search_is_off_instead_of_none_found():
    assert J.social_trail(True, 2, True) == {"state": "asked", "found": True}
    assert J.social_trail(True, 1, False) == {"state": "asked", "found": True}  # the company's own website still gave a page
    assert J.social_trail(True, 0, True) == {"state": "asked", "found": False}
    assert J.social_trail(True, 0, False) == {"state": "skipped", "why": "search_off"}
    assert J.social_trail(False, 0, True) == {"state": "skipped", "why": "no_record"}


def test_ticking_companies_house_under_our_records_asks_the_live_register():
    from types import SimpleNamespace

    ch, cqc = SimpleNamespace(id="ds_companies_house"), SimpleNamespace(id="ds_cqc")
    base = lambda: {"sources": [ch, cqc], "registry": True, "deep": False, "email": False, "finders": [], "phone": False}
    on = J.apply_selection(base(), ["ds_companies_house", "ds_cqc"])
    assert on["sources"] == [ch] and on["registry"] is True  # only Companies House is asked live
    off = J.apply_selection(base(), ["ds_cqc"])
    assert off["sources"] == [] and off["registry"] is False


def test_a_company_with_no_contact_is_looked_up_by_its_longest_serving_director():
    from app.services import company_check as CC

    officers = [
        {"name": "NEWER, Anna Jane", "role": "director", "appointed_on": "2022-02-01"},
        {"name": "FOUNDER, Brian George", "role": "director", "appointed_on": "2015-08-17"},
        {"name": "LEFT, Carol", "role": "director", "appointed_on": "2010-01-01", "resigned_on": "2020-01-01"},
        {"name": "ACME SECRETARIES LIMITED", "role": "corporate-secretary", "appointed_on": "2009-01-01"},
        {"name": "SECRETARY, Dan", "role": "secretary", "appointed_on": "2001-01-01"},
    ]
    assert CC.director_contact(officers) == "Brian Founder"  # current, a person, a director, and the longest serving
    assert CC.director_contact([{"name": "ACME HOLDINGS LTD", "role": "corporate-director"}]) == ""
    assert CC.director_contact(None) == ""


def test_the_director_becomes_the_contact_only_with_the_email_found_for_them():
    from app.services import company_check as CC

    free = {"phone": {}}
    blank = CC.build_fixes({"email": "", "contact_name": ""}, None, free, "brian@acme.co.uk", director="Brian Founder")
    assert [(f["field"], f["kind"]) for f in blank] == [("email", "fill"), ("contact_name", "fill")]
    held = CC.build_fixes({"email": "info@acme.co.uk", "contact_name": ""}, None, free, "brian@acme.co.uk", director="Brian Founder")
    assert [(f["field"], f["kind"]) for f in held] == [("email", "fix"), ("contact_name", "fix")]  # offered together, never half-applied
    assert CC.build_fixes({"email": "", "contact_name": ""}, None, free, "", director="Brian Founder") == []
    named = CC.build_fixes({"email": "", "contact_name": "Zoe Smith"}, None, free, "zoe@acme.co.uk")
    assert [f["field"] for f in named] == ["email"]


def test_finders_asked_by_a_directors_name_are_counted():
    total = J.tally_trail({}, {"finder": {"state": "asked", "found": True, "by": "Hunter", "via": "director"}})
    J.tally_trail(total, {"finder": {"state": "asked", "found": False, "via": ""}})
    assert total["finder"]["asked"] == 2 and total["finder"]["via"] == {"director": 1}


def test_running_sources_take_the_data_sources_screens_names():
    """Plan 17, A1: the Google search and TPS screening are named as the Data sources screen names them, from the window's own list."""
    listed = {"web": [{"id": "key_google_places", "name": "Google Places (key)"}], "screening": [{"id": "provero_tps", "name": "TPS & CTPS screening"}],
              "email": [{"id": "hunter", "name": "Hunter"}]}
    names = J.source_names(listed)
    assert names == {"key_google_places": "Google Places (key)", "provero_tps": "TPS & CTPS screening", "hunter": "Hunter"}
    labels = {s["key"]: s["label"] for s in J.run_sources({"sources": [], "deep": True}, {"tps": True}, names)}
    assert labels["web"] == "Google Places (key)" and labels["screening"] == "TPS & CTPS screening"
    assert J._picked_names(listed, ["provero_tps"]) == [{"id": "provero_tps", "name": "TPS & CTPS screening", "step": "screening"}]
    assert J._picked_names(listed, None) == [] and J.source_names({}) == {}
