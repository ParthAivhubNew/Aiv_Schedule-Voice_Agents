"""Research uses a page only when the page is about the company. On 29 Dec 2026 a Slough facilities firm got its search supplier's own summary,
emails and social pages, and the AI caller's first line was built from them."""
from types import SimpleNamespace

import pytest

from app.services import check_picks as P
from app.services import contact_points, email_writer, lead_calls
from app.services import contact_view as CV
from app.services import enrichment_service as E
from app.services import page_identity as PI

NAME = "HI-SPEC FACILITIES SERVICES LTD"
TAVILY = {"title": "Tavily", "description": "Tavily is the real-time search engine built for AI agents.", "phones": ["020 7946 0000"],
          "emails": ["sales@tavily.com", "support@tavily.com", "hello@company.com"], "socials": {"linkedin": "https://linkedin.com/company/tavily"},
          "team": [], "pages": [{"url": "https://tavily.com", "text": "Tavily. Search for agents. Specialist facilities services."}]}
OWN = {"title": "Hi-Spec Facilities Services", "description": "Cleaning and maintenance across Slough.", "phones": ["01753 555111"],
       "emails": ["info@hi-specservices.co.uk", "hello@company.com"], "socials": {}, "team": [],
       "pages": [{"url": "https://hi-specservices.co.uk", "text": "Hi Spec Facilities Services Ltd, Riding Court Road, Slough SL3 9JT"}]}
RESULTS = [
    {"title": "Tavily: search for AI agents", "snippet": "Real-time search and services. sales@tavily.com. Jane Smith, CEO", "url": "https://tavily.com"},
    {"title": "Specialist facilities - Preqin", "snippet": "Specialist facilities services data 020 7946 1111", "url": "https://www.preqin.com/x"},
    {"title": "HI-SPEC FACILITIES SERVICES LTD - Endole", "snippet": "Hi-Spec Facilities Services Ltd, Slough SL3 9JT. Tel 01753 555222. help@endole.co.uk", "url": "https://open.endole.co.uk/insight/company/04373379"},
]


def _web(monkeypatch, results, sites):
    crawled = []

    async def search(query, max_results=5):
        return results

    async def crawl(url, **_):
        crawled.append(url)
        return sites.get(url, {"phones": [], "emails": [], "socials": {}, "pages": []})

    monkeypatch.setattr(E, "search_open_web", search)
    monkeypatch.setattr(E, "crawl_homepage_contacts", crawl)
    return crawled


async def _research():
    return await E.enrich_prospect_intelligence(NAME, company=NAME, place="Slough", postcode="SL3 9JT", company_number="04373379", deep=False)


async def test_another_companys_site_gives_nothing(monkeypatch):
    crawled = _web(monkeypatch, RESULTS, {"https://tavily.com": TAVILY})
    d = await _research()
    assert "tavily" not in str(d).lower() and "preqin" not in str(d).lower() and "company.com" not in str(d)
    assert crawled == [] and d["keyPeople"] == [] and d["socials"] == {} and d["domain"] == ""
    assert d["phones"] == ["01753 555222"] and d["emails"] == []  # the directory names the company; its own address is not the company's
    assert d["foundOn"] == {"01753 555222": ["https://open.endole.co.uk/insight/company/04373379"]}


async def test_nothing_about_the_company_means_nothing_found(monkeypatch):
    _web(monkeypatch, RESULTS[:2], {"https://tavily.com": TAVILY})
    d = await _research()
    assert d["overview"] == "No detailed summary found." and not (d["phones"] or d["emails"] or d["socials"] or d["citations"])


async def test_the_companys_own_site_is_still_used(monkeypatch):
    own = {"title": "Hi-Spec Facilities Services", "snippet": "Cleaning in Slough", "url": "https://hi-specservices.co.uk/contact"}
    _web(monkeypatch, [*RESULTS, own], {"https://tavily.com": TAVILY, "https://hi-specservices.co.uk": OWN})
    d = await _research()
    assert d["overview"] == OWN["description"] and d["domain"] == "https://hi-specservices.co.uk"
    assert d["primaryPhone"] == "01753 555111" and d["emails"] == ["info@hi-specservices.co.uk"]
    assert d["foundOn"]["01753 555111"] == ["https://hi-specservices.co.uk"]


@pytest.mark.parametrize("name,text,want", [
    (NAME, "Hi Spec Facilities, Slough", True), (NAME, "HiSpec Facilities Services", True), (NAME, "specialist facilities services", False),
    ("Marks & Spencer plc", "Marks and Spencer", True), ("BP PLC", "bpm music", False), ("BP PLC", "BP in London", True),
    ("Teddy Bears Pre-School", "TeddyBears PreSchool", True), ("Smith Services Ltd", "Smith is a surname", False), ("", "anything", False)])
def test_the_name_must_really_be_there(name, text, want):
    assert PI.names_company(name, text) is want


def test_a_site_must_show_the_place_the_number_or_a_matching_address():
    ok = lambda url, text, **k: PI.is_own_site(NAME, url, text, **{"postcode": "SL3 9JT", "place": "Slough", "number": "04373379", **k})
    assert ok("https://hsf.example", "Company number 04373379")
    assert ok("https://hsf.example", "Hi-Spec Facilities Services, Slough")
    assert not ok("https://hsf.example", "Hi-Spec Facilities Services")
    assert not ok("https://hsf.example", "Hi-Spec Facilities Services, Leeds LS1 4AB")
    assert not ok("https://open.endole.co.uk", "Hi-Spec Facilities Services Ltd 04373379 Slough")


def test_unproven_research_is_not_said_to_anyone():
    old = {"overview": "Tavily is a search engine.", "phones": ["01753 1"], "emails": ["sales@tavily.com"]}
    lead = SimpleNamespace(name=NAME, research=old)
    assert lead_calls.opening_line(lead) == ""
    assert "search engine" in lead_calls.opening_line(SimpleNamespace(name=NAME, research={**old, "proven": True}))
    assert not PI.proven(old) and not PI.proven(None)


def _acc(**kw):
    return SimpleNamespace(**{"id": "a1", "business_record_id": "biz1", "name": NAME, "phone": "", "email": "", "website": "", "domain": "",
                              "field_sources": {}, "researched_at": None, "updated_at": None, "research": {}, "verification": {}, **kw})


def test_the_row_carries_the_options_with_where_each_was_seen():
    a = _acc(research={"proven": True, "phones": ["01753 1", "01753 2"], "emails": ["sales@tavily.com", "info@hispecfacilities.co.uk", "hello@company.com"],
                       "found_on": {"01753 1": ["https://x.example"]}})
    P.add_picks(a, {"phone": "", "email": ""}, a.verification)
    card = CV.overlay({"id": "biz1"}, a)
    assert card["picks"] == {"phone": 2, "email": 2}  # the example address is not offered, and the count agrees with the list
    assert card["pick_options"]["phone"][0] == {"value": "01753 1", "sources": ["https://x.example"], "reasons": [], "account_id": "a1"}
    assert [(o["value"], bool(o["reasons"])) for o in card["pick_options"]["email"]] == [("info@hispecfacilities.co.uk", False), ("sales@tavily.com", True)]


def test_none_of_these_closes_the_question_and_saves_nothing():
    a = _acc(research={"phones": ["01753 1", "01753 2"]})
    P.add_picks(a, {"phone": "", "email": ""}, a.verification)
    P.none_of_these(a, "phone")
    assert a.phone == "" and P.open_picks(a) == [] and CV.open_picks(a) == {}


@pytest.mark.db
async def test_a_pick_made_anywhere_is_free_and_every_screen_agrees(db):
    import httpx
    from sqlalchemy import select

    from app.core.tenancy import org_scope
    from app.main import app
    from app.models.models import BusinessRecord, LeadAccount
    from app.services import business_records as BR
    from tests.conftest import make_user

    await BR.bulk_upsert(db, source_id="ds_companies_house", rows=[{"name": NAME, "postcode": "SL3 9JT", "status": "Active", "registration_number": "04373379"}])
    await db.commit()
    biz = (await db.execute(select(BusinessRecord))).scalars().one()
    _, token = await make_user(db, "pick1", "Admin", org_id="org_acme")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", headers={"Authorization": f"Bearer {token}"}) as c:
        a = (await c.post("/api/leads/accounts", json={"accounts": [{"name": NAME, "postcode": "SL3 9JT", "source": "import"}]})).json()["accounts"][0]
        fixes = [{"kind": "pick", "field": f, "applied": False, "options": [{"value": v} for v in vals]}
                 for f, vals in (("phone", ["01753 555111", "01753 555222"]), ("email", ["info@hispecfacilities.co.uk", "sales@hispecfacilities.co.uk"]))]
        with org_scope("org_acme"):
            await db.execute(LeadAccount.__table__.update().where(LeadAccount.id == a["id"]).values(business_record_id=biz.id, verification={"fixes": fixes}))
            await db.commit()
        got = (await c.get(f"/api/leads/companies/{biz.id}/profile")).json()["company"]
        assert [o["value"] for o in got["pending"]["phone"]] == ["01753 555111", "01753 555222"] and got["pending"]["phone"][0]["account_id"] == a["id"]
        r = (await c.post(f"/api/leads/checks/picks/{a['id']}", json={"field": "phone", "value": "01753 555222"})).json()
        assert r["company_id"] == biz.id and r["company"]["phone"] == "01753 555222" and r["company"]["picks"] == {"email": 2}
        r = (await c.post(f"/api/leads/checks/picks/{a['id']}", json={"field": "email", "none": True})).json()
        assert r["company"]["picks"] == {} and not r["company"]["email"]
        got = (await c.get(f"/api/leads/companies/{biz.id}/profile")).json()["company"]
        assert not got["pending"].get("phone") and not got["pending"].get("email")


def test_old_research_counts_as_not_done_so_enrich_looks_again():
    from datetime import datetime

    when = datetime(2026, 12, 1)
    assert PI.researched(_acc(researched_at=when, research={"overview": "x", "proven": True})) and PI.researched(_acc(researched_at=when, research=None))
    assert not PI.researched(_acc(researched_at=when, research={"overview": "Tavily"})) and not PI.researched(_acc())


HI_SPEC = {"research": {"overview": "Tavily", "phones": ["01753 1", "01753 2"], "emails": ["sales@tavily.com", "support@tavily.com", "hello@company.com"]},
           "verification": {"checked_at": "x", "fixes": [
               {"kind": "pick", "field": "phone", "applied": False, "options": [{"value": "01753 1"}, {"value": "01753 2"}]},
               {"kind": "pick", "field": "email", "applied": False, "options": [{"value": v} for v in ("sales@tavily.com", "support@tavily.com", "hello@company.com")]}]}}


def test_choices_saved_before_the_check_never_offer_another_firms_address():
    from app.api import lead_accounts as LA

    a = _acc(**HI_SPEC, region="")
    assert CV.open_picks(a) == {"phone": 2} and "email" not in CV.overlay({"id": "biz1"}, a)["pick_options"]
    assert "tavily" not in str(P.shown_check(a)) and [f["field"] for f in P.shown_check(a)["fixes"]] == ["phone"]
    assert "tavily" not in str(P.as_cards([a]))
    assert all(o["reasons"] for o in P.options_for(a)["phone"])
    assert P.choose_best(a) == [] and a.phone == "" and a.email == ""  # a doubtful one is never saved in bulk
    with pytest.raises(P.PickError):
        P.choose(a, "email", "sales@tavily.com")
    assert PI.usable(a.research) == {"proven": False} and LA.card_numbers({"phone": "01753 9", "research": a.research}) == ["01753 9"]
    P.choose(a, "phone", "01753 2")
    assert a.phone == "01753 2" and P.open_picks(a) == []


def test_a_short_domain_that_starts_the_name_is_not_doubted():
    assert P.mismatch(_acc(name="AO World plc"), "email", "sales@ao.com") == ""
    assert P.mismatch(_acc(), "email", "sales@tavily.com") and not P.mismatch(_acc(), "email", "sales@hi-spec.co.uk")


LIVE = [  # what the search really answered on 29 Dec 2026
    {"title": "Hi-spec Facilities Services Ltd", "url": "https://tavily.com/knowledge/company/d1Xltocnym0I",
     "snippet": "# Hi-spec Facilities Services Ltd\nWebsite: www.hispecservices.co.uk\nAlso known as: hi-spec services\nHeadquarters: Dartford, Kent, United Kingdom"},
    {"title": "Hi-Spec Facilities Services Ltd Officers & Ownership | Zavia", "url": "https://zavia.ai/companies/hi-spec-facilities-services-ltd-gb-23051844",
     "snippet": "# Hi-spec Facilities Services LTD\nReg. no.04373379\n\nCitySlough\n\nWebsitehispecservices.co.uk\n\nSourceCompanies"},
]
SITE = {"title": "Hi-Spec", "description": "Cleaning for the NHS and schools.", "phones": ["01322 555111"], "emails": ["info@hispecservices.co.uk"],
        "socials": {}, "team": [], "pages": [{"url": "https://hispecservices.co.uk", "text": "Hi-Spec Services, Dartford DA1 1AA"}]}


async def test_a_directory_leads_to_the_site_it_states_not_to_its_own_home_page(monkeypatch):
    crawled = _web(monkeypatch, LIVE, {"https://tavily.com": TAVILY, "https://hispecservices.co.uk": SITE})
    d = await _research()
    assert crawled == ["https://hispecservices.co.uk"]
    assert d["domain"] == "https://hispecservices.co.uk" and d["overview"] == SITE["description"] and d["emails"] == ["info@hispecservices.co.uk"]


async def test_a_stated_site_in_another_town_needs_a_page_with_the_company_number(monkeypatch):
    _web(monkeypatch, LIVE[:1], {"https://hispecservices.co.uk": SITE})
    d = await _research()
    assert d["domain"] == "" and d["emails"] == [] and "tavily" not in d["overview"].lower()


@pytest.mark.parametrize("domain,name,want", [
    ("hispecservices.co.uk", NAME, True), ("ao.com", "AO World plc", True), ("tavily.com", NAME, False), ("hiservices.co.uk", NAME, False),
    ("smithservices.co.uk", "Smith Accounting Ltd", False), ("", NAME, False)])
def test_a_domain_may_be_the_start_of_the_name(domain, name, want):
    assert PI.domain_fits(domain, name) is want
