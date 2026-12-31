from app.services import lead_filters
from app.services.search_guard import guard, summary_line
from app.services import search_guard


def test_certification_is_refused_not_excluded():
    g = guard("ISO 9001 companies in high wycombe", {"not_keyword": ["iso 9001"], "towns": ["High Wycombe"]})
    assert g.refuse and "ISO 9001" in g.refuse


def test_b_corp_filters_on_the_websites_own_claim_never_excludes():
    g = guard("B Corp companies in Oxfordshire", {"not_keyword": ["b corp"], "postcode_prefixes": ["OX"]})
    assert not g.refuse and g.filters["site"] == ["bcorp"] and "not_keyword" not in g.filters
    assert any("on their own websites" in c and "not loaded" in c for c in g.changes)
    assert "record_sources" not in g.filters


def test_b_corp_uses_b_lab_list_when_loaded_never_both():
    g = guard("B Corp companies in Leeds", {"not_keyword": ["b corp"], "towns": ["Leeds"], "site": ["bcorp", "hiring"]}, bcorp_listed=True)
    assert not g.refuse and g.filters["record_sources"] == ["bcorp"] and g.filters["site"] == ["hiring"]
    assert g.filters["towns"] == ["Leeds"] and "not_keyword" not in g.filters
    assert any("B Lab's list" in c for c in g.changes) and not any("own websites" in c for c in g.changes)
    assert "site" not in guard("B Corp companies in Leeds", {"towns": ["Leeds"]}, bcorp_listed=True).filters
    for said in ("B Corps in Leeds", "bcorps in leeds"):
        g = guard(said, {"towns": ["Leeds"]}, bcorp_listed=True)
        assert not g.clarify and g.filters["record_sources"] == ["bcorp"]
    assert guard("B Corps in Leeds", {"towns": ["Leeds"]}).filters["site"] == ["bcorp"]


def test_b_lab_search_keeps_the_trade_as_text_and_warns_on_postcodes():
    g = guard("B Corp cafes in Oxfordshire", {"sector": ["cafe"], "sic_codes": ["56102"], "towns": ["Oxford"]}, bcorp_listed=True)
    assert g.filters["sector"] == ["cafe"] and "sic_codes" not in g.filters and g.filters["record_sources"] == ["bcorp"]
    assert any("no postcodes" in c for c in g.changes)
    plain = guard("B Corp cafes", {"sector": ["cafe"]}, bcorp_listed=True)
    assert "sic_codes" not in plain.filters and not any("no postcodes" in c for c in plain.changes)
    codes_only = guard("only B Corps", {"sic_codes": ["43220"]}, bcorp_listed=True)
    assert any("no SIC codes" in c for c in codes_only.changes)


def test_profile_shows_the_b_lab_fact_apart_from_the_website_claim():
    from datetime import date
    from types import SimpleNamespace

    from app.services.company_profile import signals

    def biz(status, sources, site=None):
        return SimpleNamespace(status=status, incorporated_on=None, incorporation_date="", size_band="", company_category="Certified B Corporation",
                               name="Acme", sources=sources, raw_data={"site_signals": site} if site else {})

    today = date(2026, 12, 11)
    on = [{"source_id": "ds_bcorp"}]
    got = {s["key"]: s for s in signals(biz("Active", on, {"bcorp": True}), {}, [], [], today)}
    assert got["bcorp_blab"]["label"] == "Certified B Corp (B Lab)" and "also on B Lab's list" in got["bcorp"]["detail"]
    assert {s["key"]: s for s in signals(biz("Inactive", on), {}, [], [], today)}["bcorp_blab"]["label"] == "Decertified B Corp (B Lab)"
    alone = {s["key"]: s for s in signals(biz("Active", [{"source_id": "ds_companies_house"}], {"bcorp": True}), {}, [], [], today)}
    assert "bcorp_blab" not in alone and "Not matched to a record from B Lab's list" in alone["bcorp"]["detail"]


def test_b_lab_filter_is_kept_shown_and_counts_as_narrowing():
    from app.services import business_records, lead_filters

    n = business_records.normalize_filters({"record_sources": ["bcorp"]})
    assert n["record_sources"] == ["bcorp"] and business_records.has_narrowing(n)
    assert not business_records.has_narrowing(business_records.normalize_filters({"record_sources": ["ch"]}))
    assert any("Certified B Corp (B Lab list)" in c for c in lead_filters.describe(n))


def test_misspelt_b_corp_offers_b_lab_when_loaded():
    g = guard("bcrop companies", {"keyword": ["crop"]}, bcorp_listed=True)
    assert g.clarify and "B Lab" in g.clarify["question"]


def test_site_signals_read_the_b_corp_claim_with_its_page():
    from app.services import site_signals

    got = site_signals.extract([{"url": "https://a.example/", "text": "Welcome"}, {"url": "https://a.example/about", "text": "We are proud to be a Certified B Corporation."}])
    assert got["bcorp"] is True and got["bcorp_url"] == "https://a.example/about"
    assert site_signals.extract([{"url": "https://b.example/", "text": "We are not a corp, just friends."}])["bcorp"] is False


def test_b_corp_site_filter_is_kept_and_shown():
    from app.services import business_records, lead_filters

    n = business_records.normalize_filters({"postcode_prefixes": ["OX"], "site": ["bcorp", "nonsense"]})
    assert n["site"] == ["bcorp"]
    assert any("B Corp" in c for c in lead_filters.describe(n))


def test_misspelt_certification_asks():
    g = guard("bcrop companies", {"keyword": ["crop"]})
    assert g.clarify and not g.refuse


def test_staff_count_is_not_a_size_band():
    g = guard("companies with 20 and over staff in Reading", {"size_bands": ["Medium"], "towns": ["Reading"]})
    assert not g.refuse and "size_bands" not in g.filters and g.filters["towns"] == ["Reading"]
    assert g.filters["employees_min"] == 20


def test_unasked_exclusion_dropped_and_asked_one_kept():
    assert "not_keyword" not in guard("plumbers in Leeds", {"sector": ["plumber"], "not_keyword": ["church"]}).filters
    assert guard("plumbers in Leeds not churches", {"sector": ["plumber"], "not_keyword": ["church"]}).filters["not_keyword"] == ["church"]


def test_trade_becomes_sic_codes():
    g = guard("electricians in Oxford", {"sector": ["electrician"], "towns": ["Oxford"]})
    assert g.filters["sic_codes"] == ["43210"] and "sector" not in g.filters


def test_phone_and_email_means_both_and_or_means_either():
    both = guard("plumbers with phone and email", {"sector": ["plumber"], "has_email_or_phone": True}).filters
    assert both["has_phone"] and both["has_email"] and "has_email_or_phone" not in both
    either = guard("plumbers with phone or email", {"sector": ["plumber"], "has_phone": True, "has_email": True}).filters
    assert either["has_email_or_phone"] and "has_phone" not in either


def test_same_input_same_output():
    f = {"sector": ["plumber"], "towns": ["Reading"]}
    assert guard("plumbers in Reading", f).filters == guard("plumbers in Reading", f).filters


def test_summary_line_counts():
    assert "415 companies" in summary_line({"towns": ["Reading"]}, 415)


def test_county_uses_postcode_areas_not_town_list():
    g = guard("cafes in Oxfordshire", {"keyword": ["cafe"], "towns": ["Oxford", "Banbury", "Witney", "Bicester"]})
    assert g.filters["postcode_prefixes"] == ["OX"] and "towns" not in g.filters


def test_one_named_town_is_kept():
    g = guard("cafes in Oxford", {"keyword": ["cafe"], "towns": ["Oxford"]})
    assert g.filters["towns"] == ["Oxford"] and "postcode_prefixes" not in g.filters


def test_reply_is_built_from_the_count_and_drops_model_numbers():
    from app.services.search_guard import reply_text
    out = reply_text("Plumbers · 415 companies", ["Read \"phone and email\" as both"], [], "I found 9,205 of them. Here is the list. Start with the ones that have a website.")
    assert out == "Plumbers · 415 companies. Start with the ones that have a website."


def test_why_matched_names_trade_place_and_contact():
    from app.services.search_guard import why_matched
    card = {"industry": "Plumbing", "postcode": "OX1 2AB", "phone": "01865 000000", "region": "Oxford"}
    out = why_matched(card, {"sic_codes": ["43220"], "postcode_prefixes": ["OX"], "has_phone": True})
    assert "Plumbing" in out and "OX1 2AB" in out and "has a phone" in out


def test_why_matched_gives_sic_staff_and_sources():
    from app.services.search_guard import why_matched, why_sources
    card = {"industry": "Electrical installation", "sic_text": "43210 - Electrical installation", "postcode": "OX4 1AA", "tier": "verified_registry",
            "registration_number": "123", "employees": 24, "employees_on": "2025-03-31", "employees_source": "filed"}
    f = {"sic_codes": ["43210"], "postcode_prefixes": ["OX"], "employees_min": 11}
    assert why_matched(card, f) == "SIC 43210 · Postcode OX4 1AA · 24 staff (accounts 2025)"
    assert "filed accounts, from Companies House, for the year to 2025-03-31" in why_sources(card, f)
    assert "staff" not in why_matched({**card, "employees": None}, f)


def test_local_authority_filter_is_known_and_described():
    from app.services import business_records, lead_filters
    f = business_records.normalize_filters({"sector": ["plumber"], "local_authorities": ["Cherwell"]})
    assert f["local_authorities"] == ["Cherwell"]
    assert "Local authority: Cherwell" in lead_filters.describe(f)


def test_contact_notes_show_tps_and_sole_trader():
    from app.api.lead_accounts import contact_notes
    assert contact_notes({"phone": "01865 1", "registration_number": "123", "phone_screening": {"status": "listed"}})["phone"].startswith("On the TPS")
    assert contact_notes({"phone": "01865 1", "email": "a@b.c", "registration_number": ""}) == {"phone": "Sole trader: ask first", "email": "Sole trader: ask first"}
    assert contact_notes({"phone": "01865 1", "registration_number": "123"}) == {}


def test_thin_contacts_message():
    from app.services.search_guard import thin_contacts
    assert "Only 3%" in thin_contacts(1000, 30)
    assert thin_contacts(1000, 400) == "" and thin_contacts(0, 0) == "" and thin_contacts(10, None) == ""
    assert thin_contacts(120, 0).startswith("None of these has a phone number on file yet")  # not "Only 0%"


def test_count_slices_cover_every_postcode_letter_and_the_rest():
    from app.services import business_records
    assert business_records.COUNT_PARTS[:2] == ["A", "B"] and business_records.COUNT_PARTS[-1] == "" and len(business_records.COUNT_PARTS) == 27


def test_searched_mark_uses_the_research_check_or_a_missed_lookup():
    from datetime import datetime
    from types import SimpleNamespace
    from app.services.reveals import searched_of
    acct = SimpleNamespace(researched_at=datetime(2026, 12, 8, 12, 44), verification={"checked_at": "2026-12-09T09:00:00Z"})
    got = searched_of({"missed": {"website": "2026-12-07T10:00:00Z"}}, acct)
    assert got["at"] == "2026-12-09T09:00:00Z" and got["researched"] and got["checked"]
    assert searched_of({"missed": {"phone": "2026-12-07T10:00:00Z"}})["researched"] is False
    assert searched_of({}) is None


def test_a_county_the_model_turned_into_towns_becomes_postcode_areas():
    g = guard("plumbers in oxfordshire", {"sector": ["plumber"], "towns": ["Oxford", "Oxfordshire"]})
    assert g.filters["postcode_prefixes"] == ["OX"] and "towns" not in g.filters  # was Town "Oxford, Oxfordshire"
    g = guard("plumbers in oxfordshire", {"sector": ["plumber"]})
    assert g.filters["postcode_prefixes"] == ["OX"]  # a county with no town at all is still a place
    g = guard("plumbers in Oxford, Oxfordshire", {"sector": ["plumber"], "towns": ["Oxford"]})
    assert g.filters["towns"] == ["Oxford"] and "postcode_prefixes" not in g.filters  # the town they typed is kept


def test_trade_words_become_sic_codes_with_a_named_chip():
    from app.services import lead_filters, search_synonyms

    g = guard("plumbers in Reading", {"sector": ["plumber", "plumbing", "heating"], "towns": ["Reading"]})
    assert g.filters["sic_codes"] == ["43220"] and "sector" not in g.filters  # "heating" was the model's own synonym
    assert "Plumbers (SIC 43220)" in lead_filters.describe(g.filters)
    g = guard("electricians in Oxford", {"sector": ["electrician", "electrical"], "towns": ["Oxford"]})
    assert g.filters["sic_codes"] == ["43210"]
    assert search_synonyms.sic_label(["56102"]) == "Cafes (SIC 56102)"
    assert search_synonyms.sic_label(["12345"]) == "SIC: 12345"
    g = guard("plumbers and gardeners in Leeds", {"sector": ["plumber", "gardener"]})
    assert set(g.filters["sic_codes"]) == {"43220", "81300"}


def test_a_trade_with_no_entry_keeps_the_words_the_person_typed():
    g = guard("yoga studios in Leeds", {"sector": ["yoga studio", "yoga"]})
    assert g.filters["sector"] == ["yoga studio", "yoga"] and "sic_codes" not in g.filters


def test_a_county_is_one_chip():
    from app.services import lead_filters, search_guard

    g = guard("plumbers in oxfordshire", {"sector": ["plumber"], "towns": ["Oxford", "Banbury", "Witney"]})
    chips = lead_filters.describe(g.filters)
    assert "Oxfordshire (by postcode area)" in chips and not any(c.startswith("Postcode") or c.startswith("Town") for c in chips)
    assert search_guard.county_label(["OX"]) == "Oxfordshire (by postcode area)" and search_guard.county_label(["EC1", "M1"]) == ""
    assert search_guard.county_label(["LE"]) == ""  # Leicestershire and Rutland share LE: no guess


def test_misspelt_county_is_corrected_and_said():
    g = guard("plumbers in oxfordhisre", {"sector": ["plumber"], "towns": ["Oxfordhisre"]})
    assert g.filters["postcode_prefixes"] == ["OX"] and "towns" not in g.filters
    assert any('Searching for Oxfordshire (you typed "oxfordhisre")' in c for c in g.changes)
    assert guard("plumbers in Lancaster", {"towns": ["Lancaster"]}).filters == {"towns": ["Lancaster"]}
    g = guard("bcrop companies in oxfordhisre", {"keyword": ["crop"]})
    assert g.clarify and "B Corp" in g.clarify["question"] and not g.filters.get("sic_codes")


def test_under_a_million_turnover_asks_where_and_never_small():
    g = guard("Companies with under £1 Million in Revenue", {"size_bands": ["micro", "small"]})
    assert g.filters["size_bands"] == ["micro"]
    assert g.clarify and "Anywhere in the UK" in g.clarify["options"]
    assert any("micro-entity" in c for c in g.changes)


def test_turnover_with_a_place_runs_micro_only():
    g = guard("yes use micro only, in Oxfordshire revenue under £1m", {"postcode_prefixes": ["OX"], "size_bands": ["small"]})
    assert not g.clarify and not g.refuse and g.filters["size_bands"] == ["micro"]


def test_other_turnover_amounts_are_refused():
    assert guard("turnover over £5m", {}).refuse
    assert guard("revenue under £10 million", {}).refuse


def test_a_code_nobody_asked_for_is_not_widened_by_default():
    g = guard("cafes in OX1 and OX2", {"sector": ["cafes"], "sic_codes": ["56102", "56101"], "postcode_prefixes": ["OX1", "OX2"]})
    assert g.filters["sic_codes"] == ["56102"]
    assert "widened_from" not in g.filters
    assert g.widen_offers == [{"term": "Restaurants (SIC 56101)", "short": "restaurants", "sic_codes": ["56101"]}]


def test_also_include_merges_with_current_search():
    cur = {"sic_codes": ["56102"], "towns": ["Brighton"], "has_phone": True, "has_email": True}
    g = guard("Also include restaurants", {"sector": ["restaurants"]}, current=cur)
    assert g.filters["towns"] == ["Brighton"]
    assert g.filters["has_phone"] is True and g.filters["has_email"] is True
    assert set(g.filters["sic_codes"]) == {"56102", "56101"}


def test_asked_trades_are_not_a_widening():
    g = guard("cafes and restaurants in Leeds", {"sic_codes": ["56102", "56101"]})
    assert "widened_from" not in g.filters


def test_widened_from_survives_normalising_and_shows_as_a_chip():
    from app.services import business_records, lead_filters

    n = business_records.normalize_filters({"sic_codes": ["56102"], "widened_from": [{"term": "Restaurants (SIC 56101)", "sic_codes": ["56101"]}]})
    assert n["widened_from"][0]["sic_codes"] == ["56101"]
    assert any("Also including" in c for c in lead_filters.describe(n))


def test_d_and_b_is_coming_soon_and_b_lab_is_a_register():
    from app.services import connector_catalog as CC

    soon = {c["id"]: c for c in CC.COMING_SOON}
    assert soon["dun_bradstreet"]["pricing"] == "dun_bradstreet"
    assert not CC.NOT_CONNECTED
    assert "ds_bcorp" in CC.REGISTER_TEXT
    assert "Dun & Bradstreet" in guard("turnover over £5m", {}).refuse


def test_a_follow_up_refines_the_search_on_screen():
    on_screen = {"sic_codes": ["43220"], "postcode_prefixes": ["OX"], "status": "Active"}
    g = guard("only ones with a phone", {"has_phone": True}, on_screen)
    assert g.filters["sic_codes"] == ["43220"] and g.filters["postcode_prefixes"] == ["OX"] and g.filters["has_phone"] is True
    g = guard("cafes in Leeds", {"sector": ["cafe"], "towns": ["Leeds"]}, on_screen)  # a new trade and place is a new search
    assert "postcode_prefixes" not in g.filters and g.filters["towns"] == ["Leeds"]
    assert guard("only ones with a phone", {"has_phone": True}, {}).filters == {"has_phone": True}


def test_districts_near_takes_a_town_a_district_or_a_postcode(monkeypatch):
    import asyncio
    from app.services import geocoding, icp

    calls = []

    async def fake_get(path, params):
        calls.append((path, params))
        if path == "/places":
            return {"result": [{"name_1": "Witney", "latitude": 51.78, "longitude": -1.48}]}
        if path.startswith("/outcodes/"):
            return {"result": {"latitude": 52.06, "longitude": -1.34}}
        return {"result": {"latitude": 52.06, "longitude": -1.34}}

    async def fake_ring(poly):
        return ["OX28", "OX29"]

    monkeypatch.setattr(geocoding, "_get", fake_get)
    monkeypatch.setattr(geocoding, "outcodes_for_area", fake_ring)
    town = asyncio.run(icp.districts_near("Witney", 10))
    assert town == {"label": "Witney", "miles": 10.0, "districts": ["OX28", "OX29"]} and calls[0][0] == "/places"
    district = asyncio.run(icp.districts_near("ox16", 0.1))
    assert district["label"] == "OX16" and district["districts"][0] == "OX16" and district["miles"] == 0.5
    full = asyncio.run(icp.districts_near("OX16 0AA", 3))
    assert full["label"] == "OX16 0AA" and full["districts"][0] == "OX16"


def test_near_keeps_a_town_label_and_drops_nothing_else():
    from app.services import business_records, lead_filters
    f = business_records.normalize_filters({"sector": ["cafe"], "near": {"postcode": "Chipping Norton", "miles": 10, "districts": ["OX7"]}})
    assert f["near"] == {"postcode": "Chipping Norton", "miles": 10.0, "districts": ["OX7"]}
    assert "Within 10 miles of Chipping Norton" in lead_filters.describe(f)


def test_b_corp_is_never_searched_as_a_trade_word():
    """Tester, 13 Dec: "bcorp companies in oxfordshire" became Sector: b corp, bcorp, b corporation next to the B Corp filter, so a company had
    to be classed "B Corp" as well and nobody matched. B Corp is a certification: the words go, the B Corp filter and the area stay."""
    g = guard("bcorp companies in oxfordshire", {"sector": ["b corp", "bcorp", "b corporation"], "towns": ["Oxfordshire"]}, {})
    assert "sector" not in g.filters and g.filters["site"] == ["bcorp"] and g.filters["postcode_prefixes"] == ["OX"]
    kept = guard("B Corp accountants in Leeds", {"keyword": ["accountants", "B Corp"], "towns": ["Leeds"]}, {})
    assert kept.filters["keyword"] == ["accountants"]
    certified = guard("bcorp companies in oxfordshire", {"sector": ["certified b corp"], "towns": ["Oxfordshire"]}, {})
    assert "sector" not in certified.filters and certified.filters["site"] == ["bcorp"]
    trade = guard("B Corp accountants in Oxfordshire", {"sector": ["B Corp accountants"], "towns": ["Oxfordshire"]}, {})
    plain = guard("B Corp accountants in Oxfordshire", {"sector": ["accountants"], "towns": ["Oxfordshire"]}, {})
    assert trade.filters == plain.filters and trade.filters["sic_codes"] == ["69201", "69202", "69203"]  # the trade stays, searched by its codes
    listed = guard("b corps in oxfordshire", {"sector": ["b corps"], "towns": ["Oxfordshire"]}, {}, bcorp_listed=True)
    assert "sector" not in listed.filters and listed.filters["record_sources"] == ["bcorp"]


def test_the_website_claim_is_described_once():
    chips = lead_filters.describe({"site": ["bcorp"], "postcode_prefixes": ["OX"]})
    assert "Own website: says it is a B Corp" in chips and not any(c.strip() == "Website" or c.startswith("Website ") for c in chips)


def test_a_staff_range_is_read_as_a_range():
    cases = {
        "accountants with 10 to 49 employees in Manchester": (10, 49),
        "accountants with 10-49 staff in Manchester": (10, 49),
        "accountants with 10 – 49 employees": (10, 49),
        "firms from 50 to 249 employees in Leeds": (50, 249),
        "between 10 and 49 employees": (10, 49),
        "companies with employees between 20 and 99": (20, 99),
        "companies with staff of 5 to 9": (5, 9),
        "IT companies with 20+ employees": (20, None),
        "companies with under 10 staff": (None, 9),
        "companies with 1,000 to 4,999 employees": (1000, 4999),
    }
    for message, (lo, hi) in cases.items():
        f = guard(message, {"employees_min": 49}).filters
        assert (f.get("employees_min"), f.get("employees_max")) == (lo, hi), message


def test_the_trade_the_person_named_decides_the_codes_whatever_the_model_sent():
    asked = "find IT companies with 20+ employee in oxfordshire"
    model_tries = [{"sector": ["software development"]}, {"sector": ["it consultancy"]}, {"sector": ["it", "information technology", "computer"]},
                   {"sic_codes": ["62020"]}, {"sector": ["software development", "it consultancy"]}]
    got = {tuple(guard(asked, {**m, "postcode_prefixes": ["OX"]}).filters["sic_codes"]) for m in model_tries}
    assert got == {("62011", "62012", "62020", "62030", "62090")}
    g = guard("how many IT companies with 20+ employees in oxfordshire", {"sector": ["it consultancy"], "postcode_prefixes": ["OX"]})
    assert tuple(g.filters["sic_codes"]) == ("62011", "62012", "62020", "62030", "62090") and "sector" not in g.filters


def test_a_trade_the_person_excludes_is_not_added():
    g = guard("plumbers in Leeds but not electricians", {"sector": ["plumbers"], "towns": ["Leeds"]})
    assert g.filters["sic_codes"] == ["43220"]


def test_the_it_codes_show_as_one_chip():
    assert lead_filters.describe({"sic_codes": ["62011", "62012", "62020", "62030", "62090"]})[0].startswith("IT companies (SIC")


def test_a_new_place_keeps_the_trade_on_screen_exactly():
    cur = {"sic_codes": ["62011", "62012", "62020", "62090"], "postcode_prefixes": ["OX"]}
    for said, model in [("now show me in Berkshire", {"sector": ["software development"], "postcode_prefixes": ["RG", "SL"]}),
                        ("show me all over Leeds and Bradford", {"sic_codes": ["62012"], "towns": ["Leeds", "Bradford"]}),
                        ("same in Reading please", {"sector": ["it consultancy"], "towns": ["Reading"]})]:
        f = guard(said, model, current=cur).filters
        assert f["sic_codes"] == cur["sic_codes"] and "sector" not in f, said
    moved = guard("now show me in Berkshire", {"sector": ["software development"], "postcode_prefixes": ["RG", "SL"]}, current=cur)
    assert moved.filters["postcode_prefixes"] == ["RG", "SL"] and any("Kept the trade" in c for c in moved.changes)


def test_a_new_trade_the_person_typed_replaces_the_old_one():
    cur = {"sic_codes": ["62011", "62012"], "postcode_prefixes": ["OX"]}
    assert guard("now accountants in Berkshire", {"sector": ["accountants"], "postcode_prefixes": ["RG", "SL"]}, current=cur).filters["sic_codes"] == ["69201", "69202", "69203"]
    it = guard("show me IT companies in Berkshire", {"sector": ["it consultancy"], "postcode_prefixes": ["RG", "SL"]}, current=cur).filters
    assert it["sic_codes"] == ["62011", "62012", "62020", "62030", "62090"]
    word = guard("florists there", {"sector": ["florists"], "postcode_prefixes": ["OX"]}, current=cur).filters
    assert word["sic_codes"] == ["47760"]


def test_a_trade_also_takes_the_food_and_care_registers_own_type():
    # their records carry no SIC code: by codes alone "restaurants in Leeds" found 6 of about 1,950, and "pubs in Cherwell" none
    g = guard("restaurants in Leeds", {"sector": ["restaurant"], "towns": ["Leeds"]})
    assert g.filters["sic_codes"] == ["56101"] and g.filters["industry_types"] == ["Restaurant/Cafe/Canteen"]
    assert any("carry no SIC code" in c for c in g.changes)
    assert guard("pubs in Banbury", {"sector": ["pub"], "towns": ["Banbury"]}).filters["industry_types"] == ["Pub/bar/nightclub"]
    assert guard("care homes in Brighton", {"sector": ["care home"], "towns": ["Brighton"]}).filters["industry_types"] == ["Residential homes", "Nursing homes"]
    # a trade the model named in other words than the person's still counts
    assert guard("places to eat in Leeds", {"sector": ["restaurants"], "towns": ["Leeds"]}).filters["industry_types"] == ["Restaurant/Cafe/Canteen"]


def test_a_trade_with_no_register_type_and_codes_the_person_picked_stay_as_they_are():
    assert "industry_types" not in guard("plumbers in Leeds", {"sector": ["plumber"], "towns": ["Leeds"]}).filters
    picked = {"sic_codes": ["56101"], "towns": ["Leeds"]}  # chosen in the Industry picker: a follow-up must not widen it
    assert "industry_types" not in guard("only the ones with a phone", {"has_phone": True}, current=picked).filters
    assert guard("restaurants not takeaways in Leeds", {"sector": ["restaurant"], "towns": ["Leeds"]}).filters["industry_types"] == ["Restaurant/Cafe/Canteen"]


def test_a_follow_up_keeps_the_register_type_and_a_new_trade_drops_it():
    cur = {"sic_codes": ["56101"], "industry_types": ["Restaurant/Cafe/Canteen"], "towns": ["Leeds"]}
    assert guard("only the ones with a phone", {"has_phone": True}, current=cur).filters["industry_types"] == ["Restaurant/Cafe/Canteen"]
    assert guard("now show me in Bradford", {"sector": ["restaurant"], "towns": ["Bradford"]}, current=cur).filters["industry_types"] == ["Restaurant/Cafe/Canteen"]
    assert "industry_types" not in guard("plumbers instead", {"sector": ["plumber"], "towns": ["Leeds"]}, current=cur).filters
    more = guard("Also include takeaways", {"sic_codes": ["56101", "56103"], "towns": ["Leeds"]}, current=cur).filters
    assert more["industry_types"] == ["Restaurant/Cafe/Canteen", "Takeaway/sandwich shop"]


def test_a_tiny_share_with_a_phone_is_not_said_as_zero_percent():
    from app.services.search_guard import thin_contacts

    assert thin_contacts(1947, 1).startswith("Fewer than 1% of these have a phone number")
    assert thin_contacts(100, 5).startswith("Only 5% of these")


def test_started_in_the_last_days_uses_the_new_company_window():
    from app.api.lead_assistant import _started_window

    args = {"towns": ["Manchester"], "started_within_days": 30, "max_age_years": 1}
    add, said = _started_window(args)
    assert add == {"signals": ["new_company"], "new_company_days": 30} and "last 30 days" in said
    assert "max_age_years" not in args and "started_within_days" not in args  # an age in years gave every company under a year old
    add, said = _started_window({"started_within_days": 7})
    assert add["new_company_days"] == 30 and "7 days asked for" in said  # the nearest window the search has, and the person is told
    assert _started_window({"started_within_days": 180})[0]["new_company_days"] == 365
    assert _started_window({"started_within_days": 800})[0] == {"max_age_years": 3}
    assert _started_window({"towns": ["Leeds"]}) is None


def test_a_website_search_that_finds_nobody_offers_the_list_without_it():
    from app.api.lead_assistant import gap_choices

    got = gap_choices({"asked": "website", "remove": ["has_website"], "offer": "Show the 1,947 without “Has website”"})
    assert got and got[0]["label"].startswith("Show the 1,947") and got[0]["prompt"] == "Show them all, without the website filter"


def test_a_year_is_not_said_as_years():
    assert "Age: under 1 year" in lead_filters.describe({"max_age_years": 1})
    assert "Age: under 2 years" in lead_filters.describe({"max_age_years": 2})


def test_the_offer_to_show_them_without_a_website_takes_the_filter_off():
    cur = {"sic_codes": ["56101"], "industry_types": ["Restaurant/Cafe/Canteen"], "towns": ["Leeds"], "has_website": True}
    g = guard("Show them all, without the website filter", {"sic_codes": ["56101"], "towns": ["Leeds"], "has_website": True}, current=cur)
    assert "has_website" not in g.filters and g.filters["industry_types"] == ["Restaurant/Cafe/Canteen"]
    assert any("website filter" in c for c in g.changes)
    assert guard("only the ones with a website", {"has_website": True}, current={"towns": ["Leeds"]}).filters["has_website"] is True


def test_a_staff_search_that_finds_nobody_offers_the_ones_with_no_figure():
    from app.api.lead_assistant import gap_choices

    got = gap_choices({"asked": "employees", "remove": [], "offer": "Include the 240 with no staff figure"})
    assert got and got[0]["prompt"] == "Include the companies with no employee figure"


def test_the_word_companies_is_not_read_as_it_companies():
    from app.services import search_synonyms
    from app.services.search_guard import _typed_codes

    assert search_synonyms.expand("companies")[1] == [] and search_synonyms.expand("the companies")[1] == []
    assert search_synonyms.expand("accoutants")[1] == ["69201", "69202", "69203"]  # a misspelt trade is still read
    assert search_synonyms.expand("sofware companies")[1] == ["62011", "62012"]
    assert _typed_codes("Include the companies with no employee figure") == set()
    cur = {"sic_codes": ["69201", "69202", "69203"], "towns": ["Bristol"], "employees_min": 10}
    g = guard("Include the companies with no employee figure", {"include_no_employees": True}, current=cur)
    assert g.filters["sic_codes"] == cur["sic_codes"] and g.filters["include_no_employees"] is True  # the trade was taken off: all of Bristol came back


def test_a_question_about_the_search_on_screen_is_not_a_new_search():
    from app.api.lead_assistant import _same_search

    on_screen = {"sic_codes": ["86230"], "towns": ["Leeds"], "status": "Active", "industry_types": ["Dentist"]}
    assert _same_search({"towns": ["Leeds"], "sic_codes": ["86230"], "industry_types": ["Dentist"]}, on_screen)  # "show more", "why only 8?"
    assert not _same_search({**on_screen, "has_phone": True}, on_screen)  # a real change still answers with the search line
    assert not _same_search(on_screen, {})  # the first search of a chat


# A kind of the trade no register records ("Indian vegetarian" restaurants): kept beside the filters, said plainly, and put to Google.
def test_a_kind_the_register_does_not_record_is_kept_but_never_narrows_the_search():
    said = "find me indian vegeterian restaurant in reading uk"
    out = search_guard.guard(said, {"sector": ["restaurant", "indian"], "name_contains": "indian", "speciality": "Indian vegetarian restaurant", "towns": ["Reading"]}, {})
    assert out.filters["speciality"] == "Indian vegetarian"  # the trade word is not part of the kind
    assert "sector" not in out.filters and "name_contains" not in out.filters  # "Royal Tandoori" is not hidden for lacking the word
    assert out.filters["sic_codes"] == ["56101"]
    note = search_guard.speciality_note(out.filters)
    assert '"Indian vegetarian"' in note and "See what Google lists" in note
    assert "Google" not in search_guard.speciality_note({"speciality": "vegan", "towns": ["Leeds", "York"]})  # Google is asked about one place only
    assert search_guard.speciality_note({"towns": ["Reading"]}) == ""


def test_a_kind_the_person_did_not_type_is_dropped_and_a_typed_one_follows_the_search():
    assert "speciality" not in search_guard.guard("restaurants in reading", {"sector": ["restaurant"], "speciality": "fine dining", "towns": ["Reading"]}, {}).filters
    on_screen = {"sic_codes": ["56101"], "industry_types": ["Restaurant/Cafe/Canteen"], "towns": ["Reading"], "speciality": "Indian vegetarian"}
    assert search_guard.guard("only ones with a phone", {"has_phone": True}, on_screen).filters["speciality"] == "Indian vegetarian"


def test_google_is_asked_for_the_kind_and_the_trades_everyday_name():
    from app.services import business_records, google_group

    f = business_records.normalize_filters({"sic_codes": ["56101"], "industry_types": ["Restaurant/Cafe/Canteen"], "towns": ["Reading"], "speciality": "Indian  vegetarian!"})
    assert f["speciality"] == "Indian vegetarian"
    assert google_group.looked_for(f) == "Indian vegetarian restaurants"
    assert google_group.looked_for({"sic_codes": ["56101"], "industry_types": ["Restaurant/Cafe/Canteen"]}) == "restaurants"
    assert google_group.looked_for({"industry_types": ["Dentist"]}) == "Dentist"
