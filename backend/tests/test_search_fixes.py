"""The Leads finder fixes from the 3 Nov test report: words, postcodes, wildcards, ages, contact filters."""
import pytest
from sqlalchemy.dialects import postgresql

from app.services import business_records as BR
from app.services import search_synonyms as SYN


def sql(filters) -> str:
    conds = BR._filter_conditions(BR.normalize_filters(filters))
    text = " AND ".join(str(c.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True})) for c in conds)
    return text.replace("%%", "%").replace("\\\\", "\\")  # undo the literal-rendering escapes


def test_accountancy_accounting_and_accountants_mean_the_same_thing():
    a, _ = SYN.expand("accountancy")
    b, sics = SYN.expand("Accounting")
    assert set(a) >= {"accounting", "accountants", "bookkeeping"} and set(b) >= {"accountancy"} and sics == ["69201", "69202", "69203"]
    assert SYN.expand("plumbing")[1] == ["43220"] and SYN.expand("zzqxvkw") == (["zzqxvkw"], [])


def test_keyword_search_also_matches_the_groups_sic_codes():
    q = sql({"keyword": ["accountancy"]})
    assert "69201" in q and "69203" in q and "accounting" in q.lower()


def test_short_words_match_whole_words_in_names_and_trade_text():
    q = sql({"keyword": ["tax"]})
    assert r"~* '\mtax\M'" in q  # "Stax" and "Mr Taxi" no longer match
    assert r"sic_text ~* '\mtax\M'" in q  # the trade text is whole-word too: "Taxi operation" is not "tax"


def test_longer_words_must_start_a_word_and_other_text_keeps_the_contains_match():
    assert r"~* '\maccountancy'" in sql({"keyword": ["accountancy"]})  # "Accountancy Ltd" and "Accountancyfirst", but "dental" is not "Accidental"
    assert "ILIKE '%e-commerce%'" in sql({"keyword": ["e-commerce"]})


def test_postcode_ls1_is_the_ls1_district_only():
    q = sql({"postcode_prefixes": ["ls1"]})
    assert "LIKE 'LS1 %'" in q and "business_records.postcode = 'LS1'" in q  # LS1 and LS1 4AB, never LS10 to LS19


def test_a_prefix_ending_in_a_letter_or_with_a_space_is_read_as_typed():
    assert "LIKE 'LS%'" in sql({"postcode_prefixes": ["LS"]})
    assert "LIKE 'LS1 4%'" in sql({"postcode_prefixes": ["LS1 4"]})


@pytest.mark.parametrize("bad", ["%", "*", "a", "_%"])
def test_wildcards_and_one_letter_searches_are_refused_at_once(bad):
    with pytest.raises(ValueError, match="at least two"):
        BR.check_filters({"keyword": [bad]})


def test_ages_are_checked():
    with pytest.raises(ValueError, match="negative"):
        BR.check_filters({"min_age_years": -5})
    with pytest.raises(ValueError, match="above the oldest"):
        BR.check_filters({"min_age_years": 10, "max_age_years": 2})
    BR.check_filters({"min_age_years": 2, "max_age_years": 10, "keyword": ["tax"]})


def test_the_assistant_never_breaks_on_junk_terms():
    assert "keyword" not in BR.normalize_filters({"keyword": ["%", "*"]})


def test_each_contact_filter_reads_its_own_column():
    for key, col in (("has_website", "website"), ("has_email", "email"), ("has_phone", "phone")):
        q = sql({key: True})
        assert f"business_records.{col}" in q, key
        for other in {"website", "email", "phone"} - {col}:
            assert f"business_records.{other}," not in q


@pytest.mark.db
async def test_the_report_cases_against_a_real_database(db):
    from app.models.models import BusinessRecord

    def rec(i, name, pc="LS1 4AB", sic="|82990", status="Active"):
        return BusinessRecord(id=f"br{i}", identity_hash=f"h{i}", name=name, status=status, postcode=pc, sic_codes=sic, sic_text="", industry="", region="Leeds", website="", email="", phone="")

    db.add_all([rec(1, "Stax Ltd"), rec(2, "Mr Taxi"), rec(3, "Leeds Tax Advisers"), rec(4, "Smith Accountancy Ltd", sic="|69201"),
                rec(5, "Jones & Co", sic="|69202"), rec(6, "North Books", pc="LS14 2XY"), rec(7, "East Books", pc="LS10 1AA"), rec(8, "Exact Books", pc="LS1")])
    await db.commit()

    async def names(filters):
        out = await BR.search_filtered(db, filters, limit=50, stats=False)
        return sorted(r.name for r in out["rows"])

    assert await names({"keyword": ["tax"]}) == ["Jones & Co", "Leeds Tax Advisers", "Smith Accountancy Ltd"]  # no Stax, no Mr Taxi
    assert await names({"keyword": ["accountancy"]}) == await names({"keyword": ["accounting"]})  # the same intent, the same answer
    got = await names({"keyword": ["accountancy"]})
    assert "Smith Accountancy Ltd" in got and "Jones & Co" in got
    ls1 = await names({"postcode_prefixes": ["LS1"]})
    assert "North Books" not in ls1 and "East Books" not in ls1 and "Exact Books" in ls1


def test_a_directory_page_saved_as_the_website_does_not_count_as_having_one():
    q = sql({"has_website": True})
    assert "food.gov.uk" in q and "NOT" in q and "yell.com" in q


def test_a_directory_page_is_never_stored_as_a_websites():
    assert BR.own_site("https://ratings.food.gov.uk/business/12") == "" and BR.own_site("https://www.facebook.com/acme") == ""
    assert BR.own_site("https://acme.co.uk") == "https://acme.co.uk" and BR.own_site("") == ""


def test_the_sector_box_gets_synonyms_and_whole_words_too():
    q = sql({"sector": ["accounting", "bookkeeping", "tax"], "postcode_prefixes": ["RG2"]})
    assert "69201" in q and r"sic_text ~* '\mtax\M'" in q and "sic_text ILIKE '%tax%'" not in q
    assert r"industry ~* '\mtax\M'" in q


def test_a_typo_of_a_trade_still_means_the_trade():
    assert SYN.expand("accoutants")[1] == ["69201", "69202", "69203"] and SYN.expand("acountant")[1] == ["69201", "69202", "69203"]
    assert SYN.expand("taxi")[1] == ["49320"]  # taxis, never read as the accountants' "tax" and SYN.expand("plumers")[1] == ["43220"]


def test_not_keyword_is_whole_word_too():
    assert r"~* '(\m(tax)(s|es)?\M)'" in sql({"keyword": ["plumber"], "not_keyword": ["tax"]})  # whole word, plural tolerant


@pytest.mark.db
async def test_the_accountants_in_rg2_request_returns_accountants_only(db):
    from app.models.models import BusinessRecord

    def rec(i, name, sic_text, sic, pc="RG2 7AA"):
        return BusinessRecord(id=f"rg{i}", identity_hash=f"rh{i}", name=name, status="Active", postcode=pc, sic_codes=sic, sic_text=sic_text, industry="", region="Reading", website="", email="", phone="")

    db.add_all([rec(1, "Reading Taxi Corporation", "49320 - Taxi operation", "|49320|"), rec(2, "RG2 Driver Services", "49320 - Taxi operation", "|49320|"),
                rec(3, "Smith & Co Accountants", "69201 - Accounting and auditing activities", "|69201|"), rec(4, "Oak Tax Advisers", "69203 - Tax consultancy", "|69203|"),
                rec(5, "Elsewhere Accountants", "69201 - Accounting and auditing activities", "|69201|", pc="SW1 1AA")])
    await db.commit()

    async def names(filters):
        return sorted(r.name for r in (await BR.search_filtered(db, filters, limit=50, stats=False))["rows"])

    want = ["Oak Tax Advisers", "Smith & Co Accountants"]
    assert await names({"sector": ["accounting", "bookkeeping", "tax"], "postcode_prefixes": ["RG2"]}) == want
    assert await names({"keyword": ["accountants"], "postcode_prefixes": ["RG2"]}) == want
    assert await names({"keyword": ["accoutants"], "postcode_prefixes": ["RG2"]}) == want  # the user's typo
    assert await names({"keyword": ["tax"], "postcode_prefixes": ["RG2"]}) == want  # and no taxi firms for "tax"


@pytest.mark.db
async def test_the_assistant_lists_the_number_asked_for_and_never_drops_the_trade(db):
    from app.api import lead_assistant as LA
    from app.models.models import BusinessRecord

    db.add_all([BusinessRecord(id=f"as{i}", identity_hash=f"ah{i}", name=f"Firm {i} Accountants", status="Active", postcode="RG2 7AA", sic_codes="|69201|",
                               sic_text="69201 - Accounting and auditing activities", industry="", region="Reading", website="", email="", phone="") for i in range(30)]
               + [BusinessRecord(id="as_taxi", identity_hash="ah_taxi", name="Reading Taxi Corporation", status="Active", postcode="RG2 7AB", sic_codes="|49320|",
                                 sic_text="49320 - Taxi operation", industry="", region="Reading", website="", email="", phone="")])
    await db.commit()
    res = await LA._run_search(db, {"sector": ["accoutants"], "postcode_prefixes": ["RG2"], "limit": 20})
    assert res["total"] == 30 and len(res["top"]) == 20 and res["asked"] == 20  # 20 listed of 30, no taxi firm
    assert all("Taxi" not in c["name"] for c in res["top"])
    assert len((await LA._run_search(db, {"sector": ["accounting"], "postcode_prefixes": ["RG2"]}))["top"]) == LA.TOP  # no number asked: a short preview

    turn = LA._Turn(LA.AskIn(message="find", web_search=False), [])  # the real request, so a new field never breaks the test
    await LA._tool_search(db, turn, {"sector": ["accounting"], "postcode_prefixes": ["RG2"], "limit": 5})
    first = turn.found
    await LA._tool_search(db, turn, {"postcode_prefixes": ["RG2"]})  # a second round that lost the trade
    assert turn.found is first and any("left out the trade" in n for n in turn.notes)


def test_the_company_search_route_refuses_wildcards_and_negative_ages_before_they_are_tidied_away():
    from fastapi import HTTPException

    from app.api.lead_accounts import _refuse_bad_filters

    for bad in ({"keyword": ["%"]}, {"keyword": ["*"]}, {"min_age_years": -5, "keyword": ["accountancy"]}, {"min_age_years": 10, "max_age_years": 2}):
        with pytest.raises(HTTPException) as err:
            _refuse_bad_filters(bad)
        assert err.value.status_code == 422
    _refuse_bad_filters({"keyword": ["accountancy"], "towns": ["Leeds"]})


def test_schools_and_community_places_are_left_out_unless_asked_for():
    q = sql({"keyword": ["dentist"], "towns": ["Manchester"]})
    assert "registration_number" in q and "school" in q and "community" in q
    assert "school" not in sql({"keyword": ["dentist"], "include_non_business": True})  # the toggle includes them
    assert "school" not in sql({"keyword": ["nursery"]})  # searching for one means wanting them


def test_a_slip_in_a_town_is_offered_the_right_town():
    from app.services import search_towns as ST

    assert ST.suggest(["Leds"]) == {"Leds": "Leeds"} and ST.suggest(["Mancester"]) == {"Mancester": "Manchester"}
    assert ST.suggest(["Leeds"]) == {} and ST.suggest(["Zzzzz"]) == {}


@pytest.mark.db
async def test_main_activity_first_no_community_centres_and_honest_labels(db):
    from app.models.models import BusinessRecord
    from app.services import lead_filters

    def rec(i, name, industry, sic, sic_text, regno=""):
        return BusinessRecord(id=f"mo{i}", identity_hash=f"mh{i}", name=name, registration_number=regno, status="Active", postcode="RG2 7AA", sic_codes=sic, sic_text=sic_text,
                              industry=industry, region="READING", website="", email="", phone="", confidence_tier="verified_registry", rank_score=50 if i == 1 else 10)

    db.add_all([rec(1, "Used Cars Ltd", "Sale of used cars", "|45112|69201|", "45112 - Sale of used cars | 69201 - Accounting", regno="01234567"),
                rec(2, "Smith Accountants Ltd", "Accounting", "|69201|", "69201 - Accounting and auditing activities", regno="07654321"),
                rec(3, "Wythenshawe Forum", "Community services - Healthcare", "|94990|", "dentist services"),
                rec(4, "Reading Dental Practice", "Dentist", "|86230|", "86230 - Dental practice activities")])
    await db.commit()
    first = [r.name for r in (await BR.search_filtered(db, {"keyword": ["accountants"]}, limit=5, stats=False, sort="newest"))["rows"]]
    best = (await BR.search_filtered(db, {"keyword": ["accountants"]}, limit=5, stats=False, sort="best"))["rows"]
    assert first == ["Smith Accountants Ltd", "Used Cars Ltd"]  # newest-first (the live fallback while ranking is not built) puts the main trade first too
    assert [r.name for r in best] == ["Smith Accountants Ltd", "Used Cars Ltd"]  # main activity ahead of a side activity, though the side one ranks higher
    assert "Wythenshawe Forum" not in [r.name for r in (await BR.search_filtered(db, {"keyword": ["dentist"]}, limit=5, stats=False))["rows"]]
    assert "Wythenshawe Forum" in [r.name for r in (await BR.search_filtered(db, {"keyword": ["dentist"], "include_non_business": True}, limit=5, stats=False))["rows"]]
    cards = {r.name: lead_filters.card(r) for r in (await BR.search_filtered(db, {"include_non_business": True}, limit=10, stats=False))["rows"]}
    assert cards["Reading Dental Practice"]["tier"] == "premises_listing" and cards["Smith Accountants Ltd"]["tier"] == "verified_registry"
    assert cards["Smith Accountants Ltd"]["region"] == "Reading"


def test_a_trade_matches_the_main_activity_unless_side_activities_are_asked_for():
    q = sql({"sector": ["accountants"], "postcode_prefixes": ["RG2"]})
    assert "LIKE '|69201%'" in q and "LIKE '%|69201%'" not in q  # the first (main) SIC code only
    assert "split_part" in q  # and the first entry of the trade text
    wide = sql({"sector": ["accountants"], "include_secondary_activity": True})
    assert "LIKE '%|69201%'" in wide and "split_part" not in wide
    assert "LIKE '|62020%'" in sql({"sic_codes": ["62020"]})
    assert BR.normalize_filters({"include_secondary_activity": 1})["include_secondary_activity"] is True
    assert "include_secondary_activity" in BR.FILTER_KEYS


def test_the_assistant_tool_offers_the_side_activity_switch():
    from app.api import lead_assistant as LA

    props = LA.TOOLS[0]["function"]["parameters"]["properties"]
    assert props["include_secondary_activity"]["type"] == "boolean" and "sector" in props


def _rg2_companies():
    from app.models.models import BusinessRecord

    from datetime import date

    made = []

    def rec(key, name, sic, sic_text, rank=10, born="2015-01-01"):
        made.append(key)
        return BusinessRecord(id=f"m2{key}", identity_hash=f"m2h{key}", name=name, registration_number=f"0900{len(made):04d}", status="Active",
                              postcode="RG2 7AA", sic_codes=sic, sic_text=sic_text, industry="", region="Reading", website="", email="", phone="",
                              rank_score=rank, incorporated_on=date.fromisoformat(born))

    acc = "69201 - Accounting and auditing activities"
    return [
        *[rec(f"acc{i}", f"Reading Ledger Partners {i}", "|69201|", acc, born=f"201{i}-01-01") for i in range(6)],
        rec("cars1", "JXMBOSS LTD", "|45112|47910|69201|", "45112 - Sale of used cars and light motor vehicles | 47910 - Retail sale via mail order | " + acc, rank=20050, born="2024-06-01"),
        rec("cars2", "SKOENIX GLOBAL LTD", "|45112|69201|", "45112 - Sale of used cars and light motor vehicles | " + acc, rank=20040, born="2024-05-01"),
        rec("estate", "WESTMINSTER VENTURES LTD", "|68100|69202|", "68100 - Buying and selling of own real estate | 69202 - Bookkeeping activities", rank=20030, born="2024-04-01"),
        rec("it", "QUANTUM FINDATA LTD", "|62020|69201|", "62020 - Information technology consultancy activities | " + acc, rank=20020, born="2024-03-01"),
        rec("taxi", "Reading Taxi Corporation", "|49320|", "49320 - Taxi operation", born="2024-02-01"),
        rec("centre", "Whitley Community Centre", "|88990|", "88990 - Other social work activities without accommodation n.e.c.", born="2024-01-01"),
    ]


SIDE = {"JXMBOSS LTD", "SKOENIX GLOBAL LTD", "WESTMINSTER VENTURES LTD", "QUANTUM FINDATA LTD"}


@pytest.mark.db
async def test_accountants_in_rg2_are_companies_whose_main_activity_is_accounting(db):
    from app.api import lead_assistant as LA

    db.add_all(_rg2_companies())
    await db.commit()
    mains = {f"Reading Ledger Partners {i}" for i in range(6)}

    for sort in ("best", "newest"):
        out = await BR.search_filtered(db, {"sector": ["accountants"], "postcode_prefixes": ["RG2"]}, limit=50, stats=False, sort=sort)
        assert {r.name for r in out["rows"]} == mains and out["broadened"] is False, sort
    for typed in ({"keyword": ["accoutants"]}, {"keyword": ["accountancy"]}, {"sector": ["accounting", "bookkeeping", "tax"]}, {"sic_codes": ["69201"]}):
        out = await BR.search_filtered(db, {**typed, "postcode_prefixes": ["RG2"]}, limit=50, stats=False)
        assert {r.name for r in out["rows"]} == mains, typed

    # The count, the summary and the assistant agree with the list.
    filters = {"sector": ["accountants"], "postcode_prefixes": ["RG2"]}
    summary = await BR.search_summary(db, filters)
    assert summary["total"] == 6 and summary["broadened"] is False
    res = await LA._run_search(db, {**filters, "limit": 20})
    assert res["total"] == 6 and {c["name"] for c in res["top"]} == mains and res["broadened"] is False
    market = await LA._market(db, filters)
    assert market["total"] == 6 and market["broadened"] is False

    # Asking for side activities takes them in, main trade still first in both sorts.
    wide = {**filters, "include_secondary_activity": True}
    for sort in ("best", "newest"):
        out = await BR.search_filtered(db, wide, limit=50, stats=False, sort=sort)
        names = [r.name for r in out["rows"]]
        assert set(names) == mains | SIDE and set(names[:6]) == mains and out["broadened"] is False, sort
    assert (await BR.search_summary(db, wide))["total"] == 10

    # Never a taxi firm or a community centre.
    out = await BR.search_filtered(db, {"keyword": ["tax"], "postcode_prefixes": ["RG2"]}, limit=50, stats=False)
    assert {r.name for r in out["rows"]} == mains

    # Leaving out a word takes out the companies it describes.
    out = await BR.search_filtered(db, {**wide, "not_keyword": ["used cars"]}, limit=50, stats=False)
    assert {r.name for r in out["rows"]} == mains | {"WESTMINSTER VENTURES LTD", "QUANTUM FINDATA LTD"}


@pytest.mark.db
async def test_a_thin_trade_search_takes_in_side_activities_and_says_so(db):
    from app.api import lead_assistant as LA
    from app.services import lead_filters

    db.add_all([c for c in _rg2_companies() if not c.name.startswith("Reading Ledger Partners") or c.name.endswith(" 0")])
    await db.commit()
    filters = {"sector": ["accountants"], "postcode_prefixes": ["RG2"]}

    for sort in ("best", "newest"):
        out = await BR.search_filtered(db, filters, limit=50, stats=False, sort=sort)
        names = [r.name for r in out["rows"]]
        assert out["broadened"] is True and out["total"] == 5, sort
        assert names[0] == "Reading Ledger Partners 0" and set(names[1:]) == SIDE, sort  # main trade first, though the others rank higher
    summary = await BR.search_summary(db, filters)
    assert summary["total"] == 5 and summary["broadened"] is True
    assert "side activity" in lead_filters.broadened_note(out["filters"])

    res = await LA._run_search(db, {**filters, "limit": 20})
    assert res["total"] == 5 and len(res["top"]) == 5 and res["broadened"] is True
    turn = LA._Turn(LA.AskIn(message="find", web_search=False), [])  # the real request, so a new field never breaks the test
    await LA._tool_search(db, turn, {**filters, "limit": 20})
    assert any("side activity" in n and "Tell the person" in n for n in turn.notes)

    market = await LA._market(db, filters)
    assert market["total"] == 5 and market["broadened"] is True and market["has_email"] == 0

    # "How many accountants in RG2": a sized search still moves the Find Leads list and gets its card, listing nobody in the chat.
    sized = LA._Turn(LA.AskIn(message="how many", web_search=False), [])
    await LA._tool_search(db, sized, {**filters, "count_only": True})
    assert sized.found["filters"] == BR.normalize_filters({"sic_codes": ["69201", "69202", "69203"], "postcode_prefixes": ["RG2"]}) and sized.found["total"] == 5  # the trade word is searched as its SIC codes and sized.found["top"] == []
    assert LA.found_view(sized.found)["total"] == 5 and LA.found_choices(sized.found)[0]["id"] == "open"
    # "Narrow down the list" keeps the ones with an email or a phone; not offered once the search already asks for a contact.
    assert next(c for c in LA.found_choices(sized.found) if c["id"] == "narrow")["prompt"] == "Only the ones with an email or a phone number"
    for key in ("has_email", "has_phone", "has_email_or_phone"):
        assert "narrow" not in [c["id"] for c in LA.found_choices({**sized.found, "filters": {**sized.found["filters"], key: True}})]
    # A count that lost the trade of this turn's search answers the count but leaves the list on the trade.
    await LA._tool_search(db, sized, {"postcode_prefixes": ["RG2"], "count_only": True})
    assert sized.found["filters"] == BR.normalize_filters({"sic_codes": ["69201", "69202", "69203"], "postcode_prefixes": ["RG2"]})

    people = await BR.search_people(db, filters)
    assert people["broadened"] is True and set(people["fill_ids"]) == {"m2acc0", "m2cars1", "m2cars2", "m2estate", "m2it"}

    # A trade nobody has, even as a side activity, is not "broadened": it is simply empty.
    none = await BR.search_filtered(db, {"sector": ["zzqx florist"], "postcode_prefixes": ["RG2"]}, limit=5, stats=False)
    assert none["total"] == 0 and none["broadened"] is False


@pytest.mark.db
async def test_email_or_phone_keeps_companies_with_either_one(db):
    from app.models.models import BusinessRecord

    rows = {"eo_mail": ("a@x.co", ""), "eo_phone": ("", "0118 000"), "eo_both": ("b@x.co", "0118 001"), "eo_none": ("", "")}
    db.add_all([BusinessRecord(id=i, identity_hash=f"h_{i}", name=f"Oxon Firm {i}", status="Active", postcode="OX1 1AA", sic_codes="|69201|",
                               sic_text="69201 - Accounting and auditing activities", industry="", region="Oxford", website="", email=e, phone=p)
                for i, (e, p) in rows.items()])
    await db.commit()
    base = {"towns": ["Oxford"]}
    got = await BR.search_filtered(db, {**base, "has_email_or_phone": True}, limit=10, exclude_ids=[], stats=False)
    assert {r.id for r in got["rows"]} == {"eo_mail", "eo_phone", "eo_both"}  # either one is enough; no contact at all is left out
    assert BR.normalize_filters({**base, "has_email_or_phone": True})["has_email_or_phone"] is True
    from app.services import lead_filters
    assert "Has email or phone" in lead_filters.describe({**base, "has_email_or_phone": True})



@pytest.mark.db
async def test_narrowing_to_a_contact_nobody_has_finds_none_and_keeps_the_filter(db):
    from app.api import lead_assistant as LA
    from app.models.models import BusinessRecord

    db.add_all([BusinessRecord(id=f"ab{i}", identity_hash=f"hab{i}", name=f"Abingdon Ledger {i} Accountants", status="Active", postcode="OX14 1AA",
                               sic_codes="|69201|", sic_text="69201 - Accounting and auditing activities", industry="", region="Abingdon",
                               website="", email="", phone="") for i in range(3)])
    await db.commit()
    turn = LA._Turn(LA.AskIn(message="only the ones with an email or a phone number", web_search=False), [])
    await LA._tool_search(db, turn, {"sector": ["accountants"], "towns": ["Abingdon"], "has_email_or_phone": True})
    # No fallback: none of the three has a contact, so none is found and the filter stays as asked (never the three without one).
    assert turn.found["total"] == 0 and turn.found["top"] == [] and not turn.found.get("closest_match")
    assert turn.found["filters"]["has_email_or_phone"] is True
