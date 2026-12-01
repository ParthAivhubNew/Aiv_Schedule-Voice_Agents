"""Find Leads: filled-in and well-known companies first, Full/Partial/Basic counts, saved counts, exclude filters, people."""
import httpx
import pytest

from app.main import app
from app.services import business_records as BR
from tests.conftest import make_user

CAFE = "56102 - Unlicensed restaurants and cafes"


def test_rank_orders_by_filled_in_then_prominence():
    plc = BR.rank_score_of(filled=4, prominence=BR.prominence_points(size_band="medium_large", company_category="Public Limited Company", source_count=1, has_site=True))
    small = BR.rank_score_of(filled=4, prominence=BR.prominence_points(source_count=1, has_site=True))
    half = BR.rank_score_of(filled=2, prominence=99)
    bare = BR.rank_score_of(filled=0, prominence=5)
    assert plc > small > half > bare
    assert [BR.profile_of(x) for x in (plc, small, half, bare, None)] == ["full", "full", "partial", "basic", "basic"]


def test_plc_is_not_guessed_from_a_word_inside_another_word():
    assert BR.prominence_points(company_category="Private Limited Company") == 0
    assert BR.prominence_points(company_category="Public Limited Company") == 20
    assert BR.prominence_points(company_category="PLC") == 20


pytestmark_db = pytest.mark.db


def _row(number, name, born, category="Private Limited Company", accounts="MICRO ENTITY", **extra):
    return {"name": name, "registration_number": number, "sic_text": CAFE, "industry": CAFE.split(" | ")[0], "region": "LEEDS",
            "postcode": "LS1 4AP", "status": "Active", "incorporation_date": born, "accounts_category": accounts,
            "company_category": category, "raw": {"CompanyNumber": number}, **extra}


@pytest.fixture(autouse=True)
def _fresh_caches():
    from app.api import lead_accounts

    lead_accounts._PAGE_CACHE.clear()
    BR._RANKING[0] = 0.0
    BR._TOTALS.clear()
    BR._COMPLETE[0], BR._COMPLETE[1] = 0.0, []  # the complete companies are kept for 20 minutes: never carry another test's ids over
    yield


def _client(token):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", headers={"Authorization": f"Bearer {token}"})


async def _seed(db):
    await BR.bulk_upsert(db, source_id="ds_ch", rows=[
        _row("001", "Tiny Cafe Ltd", "06/06/2024"),
        _row("002", "Big Cafe Group PLC", "01/01/1990", category="Public Limited Company", accounts="FULL",
             website="bigcafe.com", phone="0113 111", email="hi@bigcafe.com", description="Coffee chain"),
        _row("003", "Mid Cafe Ltd", "02/02/2015", accounts="SMALL", website="midcafe.co.uk", phone="0113 222", email="a@midcafe.co.uk", description="One cafe"),
        _row("004", "Half Cafe Ltd", "03/03/2020", website="halfcafe.co.uk", phone="0113 333"),
    ])
    await db.commit()


async def _seed_software(db):
    soft = "62012 - Business and domestic software development"
    await BR.bulk_upsert(db, source_id="ds_ch", rows=[_row("201", "Brightcode Software Ltd", "05/05/2021", sic_text=soft, industry=soft, website="brightcode.co.uk", phone="0113 444", email="a@brightcode.co.uk", description="Software house"),
                                                       _row("202", "Plain Software Ltd", "06/06/2019", sic_text=soft, industry=soft)])
    await db.commit()


async def _search(c, **body):
    r = await c.post("/api/leads/search", json={"filters": {"towns": ["Leeds"], **body.pop("filters", {})}, **body})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.mark.db
async def test_best_match_puts_full_profiles_and_big_names_first_and_counts_the_tiers(db):
    await _seed(db)
    _, token = await make_user(db, "fl", "Admin", org_id="org_acme")
    async with _client(token) as c:
        out = await _search(c)
        assert [x["name"] for x in out["companies"]] == ["Big Cafe Group PLC", "Mid Cafe Ltd", "Half Cafe Ltd", "Tiny Cafe Ltd"]
        assert [x["profile"] for x in out["companies"]] == ["full", "full", "partial", "basic"]
        assert out["total"] == 4
        summary = (await c.post("/api/leads/search/summary", json={"filters": {"towns": ["Leeds"]}})).json()
        assert summary["tiers"] == {"full": 2, "partial": 1, "basic": 1, "capped": False} and summary["total"] == 4
        newest = await _search(c, sort="newest")
        assert [x["name"] for x in newest["companies"]] == ["Tiny Cafe Ltd", "Half Cafe Ltd", "Mid Cafe Ltd", "Big Cafe Group PLC"]
        by_name = await _search(c, sort="name")
        assert by_name["companies"][0]["name"] == "Big Cafe Group PLC" and by_name["companies"][-1]["name"] == "Tiny Cafe Ltd"


@pytest.mark.db
async def test_a_search_that_fits_nothing_shows_the_closest_companies_and_says_what_was_given_up(db):
    await _seed(db)
    _, token = await make_user(db, "fl2", "Admin", org_id="org_acme")
    async with _client(token) as c:
        out = await _search(c, filters={"size_bands": ["dormant"]})
        assert out["companies"][0]["name"] == "Big Cafe Group PLC" and out["relaxed"] == ["company size and type"]
        assert "closest" in out["broadened_note"]
        named = await _search(c, filters={"name_contains": "Big Zzz Holdings", "has_email": True})
        assert [x["name"] for x in named["companies"]] == ["Big Cafe Group PLC"]
        assert named["relaxed"] == ["must-have email, phone and website", "the words after the first in the company name"]
        exact = await _search(c)
        assert exact["relaxed"] == []
        nothing = await c.post("/api/leads/search", json={"filters": {"towns": ["Nowhereville"]}})
        assert nothing.json()["companies"] == [] and nothing.json()["relaxed"] == []  # the bare place finds nothing: the true answer, nothing invented


@pytest.mark.db
async def test_saved_counts_and_filter_cover_only_your_own_lists(db):
    await _seed(db)
    _, token = await make_user(db, "fl2", "Admin", org_id="org_acme")
    _, other = await make_user(db, "fl3", "Admin", org_id="org_other")
    async with _client(token) as c, _client(other) as o:
        first = await _search(c)
        mid = next(x for x in first["companies"] if x["name"] == "Mid Cafe Ltd")
        r = await c.post("/api/leads/accounts", json={"accounts": [{"name": mid["name"], "website": mid["website"], "business_record_id": mid["id"]}]})
        assert r.status_code == 200 and r.json()["added"] == 1
        out = await _search(c)
        assert [x["name"] for x in out["companies"] if x["saved"]] == ["Mid Cafe Ltd"]
        mine = (await c.post("/api/leads/search/summary", json={"filters": {"towns": ["Leeds"]}})).json()
        assert mine["saved_total"] == 1
        theirs = (await o.post("/api/leads/search/summary", json={"filters": {"towns": ["Leeds"]}})).json()
        assert theirs["saved_total"] == 0  # another organisation's lists are not counted
        only = await _search(c, filters={"saved": "only"})
        assert [x["name"] for x in only["companies"]] == ["Mid Cafe Ltd"]
        new = await _search(c, filters={"saved": "exclude"})
        assert "Mid Cafe Ltd" not in [x["name"] for x in new["companies"]] and new["total"] == 3


@pytest.mark.db
async def test_exclude_filters_remove_matches_without_losing_rows_with_empty_fields(db):
    await _seed(db)
    _, token = await make_user(db, "fl4", "Admin", org_id="org_acme")
    async with _client(token) as c:
        out = await _search(c, filters={"not_keyword": ["Tiny"], "not_company_category": ["public limited"]})
        assert sorted(x["name"] for x in out["companies"]) == ["Half Cafe Ltd", "Mid Cafe Ltd"]
        assert any("Not about" in ch for ch in out["chips"])
        # Every company is in Leeds, so leaving Leeds out fits nothing: the closest companies are shown, and it says what was given up.
        none_left = await _search(c, filters={"not_towns": ["Leeds"]})
        assert none_left["relaxed"] == ["leave-out filters"] and "closest" in none_left["broadened_note"]


@pytest.mark.db
async def test_a_lookup_that_adds_contact_details_lifts_the_company(db):
    await _seed(db)
    before = (await BR.search_filtered(db, {"towns": ["Leeds"], "name_contains": "Tiny"}))["rows"][0]
    assert BR.profile_of(before.rank_score) == "basic"
    row = await BR.upsert(db, source_id="web", source_type="scrape", confidence_tier="scraped",
                          data={"name": "Tiny Cafe Ltd", "registration_number": "001", "website": "tiny.cafe", "phone": "0113 9", "email": "x@tiny.cafe", "description": "A cafe"})
    assert BR.profile_of(row.rank_score) == "full"


@pytest.mark.db
async def test_people_tab_lists_registry_people_and_says_which_companies_still_need_reading(db):
    await _seed(db)
    big = (await BR.search_filtered(db, {"towns": ["Leeds"], "name_contains": "Big"}))["rows"][0]
    big.officers = [{"name": "SMITH, Jane", "role": "director", "appointed_on": "2020-01-01"},
                    {"name": "BROWN, Tom", "role": "director", "appointed_on": "2019-01-01", "resigned_on": "2022-01-01"}]
    await db.commit()
    _, token = await make_user(db, "fl5", "Admin", org_id="org_acme")
    async with _client(token) as c:
        r = await c.post("/api/leads/people/search", json={"filters": {"towns": ["Leeds"]}})
        assert r.status_code == 200, r.text
        out = r.json()
        assert [p["name"] for p in out["people"]] == ["SMITH, Jane"]  # the resigned one is not listed
        assert out["people"][0]["company"]["name"] == "Big Cafe Group PLC" and out["companies_total"] == 1
        assert len(out["fill_ids"]) == 3 and big.id not in out["fill_ids"]
        none = await c.post("/api/leads/people/search", json={"filters": {"towns": ["Leeds"]}, "title": "secretary"})
        assert none.json()["people"] == []


@pytest.mark.db
async def test_opening_with_no_filters_lists_complete_trading_companies_first_then_every_other_company(db):
    await _seed(db)
    soft = "62012 - Business and domestic software development"
    await BR.bulk_upsert(db, source_id="ds_ch", rows=[_row("201", "Brightcode Software Ltd", "05/05/2021", sic_text=soft, industry=soft)])
    await db.commit()
    _, token = await make_user(db, "fl6", "Admin", org_id="org_acme")
    async with _client(token) as c:
        r = await c.post("/api/leads/search", json={"filters": {}})
        assert r.status_code == 200, r.text
        out = r.json()
        names = [x["name"] for x in out["companies"]]
        # The whole register as one list: the trading companies with a full record and their own website first, then the rest, best first.
        assert names[:2] == ["Big Cafe Group PLC", "Mid Cafe Ltd"]
        assert sorted(names) == sorted(["Big Cafe Group PLC", "Mid Cafe Ltd", "Half Cafe Ltd", "Tiny Cafe Ltd", "Brightcode Software Ltd"])  # no one shown twice or left out
        assert out["total"] == 5 and out["total_all"] is None  # only counted separately when there are more than 10,000
        cafes = (await c.post("/api/leads/search", json={"filters": {"towns": ["Leeds"]}})).json()
        assert cafes["companies"][0]["name"] == "Big Cafe Group PLC"
        assert (await c.post("/api/leads/people/search", json={"filters": {}})).status_code == 200


@pytest.mark.db
async def test_before_the_ranking_job_has_run_the_list_still_opens_newest_first(db, monkeypatch):
    await _seed(db)

    async def not_ready(_db):
        return False

    monkeypatch.setattr(BR, "ranking_ready", not_ready)
    _, token = await make_user(db, "fl7", "Admin", org_id="org_acme")
    async with _client(token) as c:
        out = (await c.post("/api/leads/search", json={"filters": {"towns": ["Leeds"]}})).json()
        assert out["ranked"] is False and out["tiers"] is None
        assert out["companies"][0]["name"] == "Tiny Cafe Ltd"  # newest first, no sort by rank


@pytest.mark.db
async def test_find_website_tries_the_web_then_the_deeper_search_and_charges_only_for_a_find(db, monkeypatch):
    from app.core.tenancy import org_scope
    from app.services import credits as K

    await BR.bulk_upsert(db, source_id="ds_ch", rows=[_row("101", "Web Cafe Ltd", "01/01/2015"), _row("102", "Deep Cafe Ltd", "01/01/2015"),
                                                       _row("103", "Hidden Cafe Ltd", "01/01/2015"), _row("104", "Has Site Ltd", "01/01/2015", website="has.co.uk")])
    await db.commit()
    ids = {r.name: r.id for r in (await BR.search_filtered(db, {"towns": ["Leeds"]}))["rows"]}

    async def fake_web(_db, biz, refresh=False, want="all", hint=""):
        if biz.name == "Web Cafe Ltd":
            found = {"found": True, "cached": False, "website": "webcafe.co.uk", "phones": ["0113 000 111"], "emails": [], "team": []}
            biz.raw_data = {**(biz.raw_data or {}), "contacts_web": found}  # the real lookup keeps what it finds here
            return found
        return {"found": False, "cached": False, "website": "", "phones": [], "emails": [], "team": []}

    async def fake_places(query, **_):
        return {"place_id": "p1", "website": "https://deepcafe.co.uk", "phone": "0113 222 333", "name": "Deep Cafe"} if "Deep" in query else None

    async def deep_cafe_site(url, max_chars=6000):  # the company's own site, which is what confirms Google's lead
        return "Deep Cafe", "Welcome to Deep Cafe in Leeds. Call us on 0113 222 333."

    monkeypatch.setattr("app.services.company_contacts.web_contacts", fake_web)
    monkeypatch.setattr("app.api.lead_accounts.search_deeper", fake_places)
    monkeypatch.setattr("app.services.web_harness.fetch_text", deep_cafe_site)
    _, token = await make_user(db, "fl8", "Admin", org_id="org_acme")
    with org_scope("org_acme"):
        await K.add_credits(db, "leadgen", 200, source="grant", note="Trial")
        await db.commit()
    async with _client(token) as c:
        r = await c.post(f"/api/leads/companies/{ids['Web Cafe Ltd']}/find-website")
        assert r.status_code == 200, r.text
        web = r.json()
        assert web["found"] and web["source"] == "web" and web["charged"] == 1
        assert web["company"]["web_website"] == "webcafe.co.uk" and web["company"]["website"] == ""  # labelled, not mixed into the registry's own field

        r = await c.post(f"/api/leads/companies/{ids['Deep Cafe Ltd']}/find-website")
        deep = r.json()
        assert deep["found"] and deep["source"] == "deep" and deep["company"]["website"] == "https://deepcafe.co.uk"
        assert deep["company"]["phone"] == "" and deep["company"]["held"]["phone"] is True  # the website button opens the website only; the phone it turned up on the way stays closed

        with org_scope("org_acme"):
            before = await K.wallet_balance(db, "leadgen")
        miss_r = await c.post(f"/api/leads/companies/{ids['Hidden Cafe Ltd']}/find-website")
        assert miss_r.status_code == 200, miss_r.text
        miss = miss_r.json()
        assert not miss["found"] and miss["charged"] == 0 and "search again" in miss["note"]
        with org_scope("org_acme"):
            assert await K.wallet_balance(db, "leadgen") == before

        already = (await c.post(f"/api/leads/companies/{ids['Has Site Ltd']}/find-website")).json()
        assert already["found"] and already["source"] == "stored" and already["charged"] == 0
        assert (await c.post("/api/leads/companies/nope/find-website")).status_code == 404



def test_a_register_or_rating_page_is_never_taken_for_the_company_own_website():
    from app.services import site_check as S

    assert not S.plausible_site("Creative Cheesecakes", "https://ratings.food.gov.uk/")
    assert not S.plausible_site("Acme Ltd", "https://find-and-update.company-information.service.gov.uk/company/123")
    assert not S.plausible_site("Acme Ltd", "https://www.facebook.com/acme")
    assert not S.plausible_site("Creative Cheesecakes", "https://totallyunrelated.co.uk")  # a web find must carry the company's name
    assert S.plausible_site("Creative Cheesecakes", "https://www.creativecheesecakes.co.uk/")
    assert S.plausible_site("Teddy Bears Pre-School", "https://teddybears-preschool.co.uk")
    assert S.plausible_site("Leeds City Council", "https://www.leeds.gov.uk")
    assert S.plausible_site("Totally Unrelated Name", "https://registry-copy.co.uk", strict=False)  # a stored registry value is only checked for listing sites


def test_a_logo_is_found_from_the_sites_icon_links_best_first():
    from app.services import logos

    html = ('<link rel="icon" href="/small.png" sizes="16x16"><link rel="apple-touch-icon" href="/touch.png"><link rel="mask-icon" href="/m.svg">'
            '<link rel="shortcut icon" href="https://cdn.example/f.ico">')
    assert logos._icon_links(html, "https://acme.co.uk/") == ["https://acme.co.uk/touch.png", "https://acme.co.uk/small.png", "https://cdn.example/f.ico"]
    assert logos._kind(b"\x89PNG\r\n\x1a\nxxxx") == "image/png" and logos._kind(b"<html>") == ""


async def test_a_logo_is_never_fetched_from_a_private_address(tmp_path, monkeypatch):
    from app.services import logos

    monkeypatch.setattr(logos, "LOGO_DIR", tmp_path)
    assert await logos.logo_for("http://127.0.0.1/") is None
    assert await logos.logo_for("localhost") is None


@pytest.mark.db
async def test_the_opening_list_is_ready_before_anyone_asks(db):
    from app.api import lead_accounts

    await _seed(db)
    await _seed_software(db)
    assert not lead_accounts._PAGE_CACHE
    await lead_accounts.warm_browse_pages()
    assert len(lead_accounts._PAGE_CACHE) == 3  # one per usual page size
    _, token = await make_user(db, "fl9", "Admin", org_id="org_acme")
    async with _client(token) as c:
        out = (await c.post("/api/leads/search", json={"filters": {}, "limit": 25})).json()
        assert out["companies"][0]["name"] == "Big Cafe Group PLC" and out["timing_ms"] is not None  # the best complete trading company leads
        assert "saved" in out["companies"][0]  # saved marks are still worked out for this organisation


@pytest.mark.db
async def test_an_empty_register_is_never_remembered_as_the_answer(db):
    from app.api import lead_accounts

    await lead_accounts.warm_browse_pages()  # nothing imported yet
    assert not lead_accounts._PAGE_CACHE
    await _seed(db)
    await _seed_software(db)
    _, token = await make_user(db, "fl10", "Admin", org_id="org_acme")
    async with _client(token) as c:
        assert (await c.post("/api/leads/search", json={"filters": {}})).json()["total"] == 6  # every company, not the empty answer from before the import


def test_only_a_real_shaped_uk_phone_is_kept_from_the_web():
    from app.services.company_contacts import is_uk_phone as ok

    assert ok("0113 550 0123") and ok("+44 113 550 0123") and ok("07700 900123") and ok("01455 698494") and ok("0800 123 4567")
    assert not ok("0911 111 1111") and not ok("+1 415 555 2671") and not ok("12345") and not ok("0000000000") and not ok("01132")


@pytest.mark.db
async def test_find_phone_looks_for_a_phone_only_and_is_charged_only_for_a_find(db, monkeypatch):
    from app.core.tenancy import org_scope
    from app.services import credits as K

    await BR.bulk_upsert(db, source_id="ds_ch", rows=[_row("201", "Phone Cafe Ltd", "01/01/2015"), _row("202", "Silent Cafe Ltd", "01/01/2015")])
    await db.commit()
    ids = {r.name: r.id for r in (await BR.search_filtered(db, {"towns": ["Leeds"]}))["rows"]}
    calls = []

    async def fake_web(_db, biz, refresh=False, want="all", hint=""):
        calls.append(biz.name)
        if biz.name == "Phone Cafe Ltd":
            found = {"found": True, "cached": False, "website": "", "phones": ["0113 550 0123"], "emails": [], "team": [], "guardrail": True}
            biz.raw_data = {**(biz.raw_data or {}), "contacts_web": found}
            return found
        return {"found": False, "cached": False, "website": "", "phones": [], "emails": [], "team": []}

    async def no_places(query, **_):
        return None

    monkeypatch.setattr("app.services.company_contacts.web_contacts", fake_web)
    monkeypatch.setattr("app.api.lead_accounts.search_deeper", no_places)
    _, token = await make_user(db, "fl9", "Admin", org_id="org_acme")
    with org_scope("org_acme"):
        await K.add_credits(db, "leadgen", 50, source="grant", note="Trial")
        await db.commit()
    async with _client(token) as c:
        got = (await c.post(f"/api/leads/companies/{ids['Phone Cafe Ltd']}/find-website", json={"kind": "phone"})).json()
        assert got["found"] and got["source"] == "web" and got["charged"] == 1 and got["company"]["web_phone"] == "0113 550 0123"
        assert got["company"]["website"] == "" and got["company"]["web_website"] == ""  # the website button is untouched
        again = (await c.post(f"/api/leads/companies/{ids['Phone Cafe Ltd']}/find-website", json={"kind": "phone"})).json()
        assert again["source"] == "stored" and again["charged"] == 0
        with org_scope("org_acme"):
            before = await K.wallet_balance(db, "leadgen")
        miss = (await c.post(f"/api/leads/companies/{ids['Silent Cafe Ltd']}/find-website", json={"kind": "phone"})).json()
        assert not miss["found"] and miss["charged"] == 0 and "search again" in miss["note"]
        with org_scope("org_acme"):
            assert await K.wallet_balance(db, "leadgen") == before


def test_a_search_hit_is_only_taken_when_it_is_the_same_business():
    from app.services.site_check import same_business as same

    assert same("Teddy Bears Pre-School", "Teddybears Pre-School")           # split in the register, run together on its own site
    assert same("Teddy Bears Pre-School", "Teddybears Pre-School | Hitchin")
    assert same("Creative Cheesecakes", "Creative Cheesecakes Ltd") and same("Corner Cafe Ltd", "The Corner Cafe")
    assert same("Puff&Dessert / Mysuru Special Cuisine", "Mysuru Special Cuisine")
    assert not same("Be Sweet", "Sweet Dreams Bakery")                        # one shared word is not enough
    assert not same("Teddy Bears Pre-School", "Tesco Express") and not same("Joe's Kitchen", "Marks and Spencer")


@pytest.mark.db
async def test_a_saved_company_shows_the_email_you_hold_so_search_never_offers_to_find_it_again(db):
    """B3 from the 13 Nov test: Polo was saved with a phone and email, yet search offered a paid lookup for them."""
    await _seed(db)
    _, token = await make_user(db, "fl4", "Admin", org_id="org_acme")
    async with _client(token) as c:
        half = next(x for x in (await _search(c))["companies"] if x["name"] == "Half Cafe Ltd")
        assert not half["email"]  # the register has no email for it
        r = await c.post("/api/leads/accounts", json={"accounts": [{"name": half["name"], "email": "owner@halfcafe.co.uk", "phone": "0113 999 0000", "business_record_id": half["id"]}]})
        assert r.status_code == 200 and r.json()["added"] == 1
        again = next(x for x in (await _search(c))["companies"] if x["name"] == "Half Cafe Ltd")
        assert again["saved"] and again["email"] == "owner@halfcafe.co.uk" and "email" in again["held"]
        assert "email" not in (again.get("closed") or {})


@pytest.mark.db
async def test_the_opening_list_is_kept_through_a_company_update_and_shows_its_new_details(db):
    """Reading a person's areas can take half a minute, so the opening list is kept when a company's details change (a website or phone
    found); only the pages of typed searches are forgotten. The kept list keeps its order and reads its rows fresh."""
    from sqlalchemy import update

    from app.api import lead_accounts
    from app.models.models import BusinessRecord

    await _seed(db)
    await _seed_software(db)
    _, token = await make_user(db, "fl11", "Admin", org_id="org_acme")
    async with _client(token) as c:
        first = (await c.post("/api/leads/search", json={"filters": {}, "limit": 25})).json()
        await c.post("/api/leads/search", json={"filters": {"towns": ["Leeds"]}, "limit": 25})
        assert len(lead_accounts._PAGE_CACHE) == 2
        top = first["companies"][0]
        await db.execute(update(BusinessRecord).where(BusinessRecord.id == top["id"]).values(name="Big Cafe Renamed PLC"))
        await db.commit()
        lead_accounts.forget_pages()
        assert len(lead_accounts._PAGE_CACHE) == 1  # the typed search is forgotten, the opening list is kept
        again = (await c.post("/api/leads/search", json={"filters": {}, "limit": 25})).json()
        assert [x["id"] for x in again["companies"]] == [x["id"] for x in first["companies"]]
        assert again["companies"][0]["name"] == "Big Cafe Renamed PLC"


@pytest.mark.db
async def test_people_opening_the_list_at_once_share_one_reading(db, monkeypatch):
    """Four people opening Find Leads at the same moment used to start four readings of the same areas, and all four ran out of time."""
    import asyncio

    from app.api import lead_accounts

    await _seed(db)
    await _seed_software(db)
    calls = []
    real = lead_accounts._search_companies

    async def counted(body, session):
        calls.append(body.sort)
        await asyncio.sleep(0.05)
        return await real(body, session)

    monkeypatch.setattr(lead_accounts, "_search_companies", counted)
    _, token = await make_user(db, "fl12", "Admin", org_id="org_acme")
    async with _client(token) as c:
        outs = await asyncio.gather(*[c.post("/api/leads/search", json={"filters": {}, "limit": 25}) for _ in range(4)])
    assert all(o.status_code == 200 for o in outs)
    assert len({tuple(x["id"] for x in o.json()["companies"]) for o in outs}) == 1
    assert len(lead_accounts._PAGE_CACHE) == 1  # one reading kept; the other three were served it
