"""Leads saved accounts: stored per company, no duplicates, research fills gaps and pays per find."""
import httpx
import pytest

from app.core.tenancy import org_scope
from app.main import app
from app.services import credits as K
from tests.conftest import make_user

pytestmark = pytest.mark.db


def _client(token):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                             headers={"Authorization": f"Bearer {token}"})


async def test_saved_accounts_are_kept_without_copies_and_can_be_edited(db):
    _, token = await make_user(db, "la", "Admin", org_id="org_acme")
    async with _client(token) as c:
        r = await c.post("/api/leads/accounts", json={"accounts": [
            {"name": "Kirkgate Dental", "website": "www.kirkgatedental.co.uk", "phone": "0113 550 0412", "source": "scout"},
            {"name": "Headrow Lettings"},
            {"name": "Kirkgate Dental Studio", "website": "https://kirkgatedental.co.uk/contact"},  # same site
            {"name": "headrow lettings"},  # same name, no site
            {"name": ""},  # nothing to save
        ]})
        assert r.status_code == 200, r.text
        assert r.json()["added"] == 2 and r.json()["skipped"] == 3
        saved = {a["name"]: a for a in r.json()["accounts"]}
        assert saved["Kirkgate Dental"]["domain"] == "kirkgatedental.co.uk"
        assert saved["Kirkgate Dental"]["website"] == "https://www.kirkgatedental.co.uk"
        assert saved["Kirkgate Dental"]["source"] == "scout"
        # nothing made up for what was not given
        assert saved["Headrow Lettings"]["phone"] == "" and saved["Headrow Lettings"]["contact_name"] == ""

        listed = (await c.get("/api/leads/accounts")).json()["accounts"]
        assert sorted(a["name"] for a in listed) == ["Headrow Lettings", "Kirkgate Dental"]

        hid = saved["Headrow Lettings"]["id"]
        r = await c.patch(f"/api/leads/accounts/{hid}", json={"contact_name": "Tom Barker", "website": "headrowlettings.example"})
        assert r.status_code == 200 and r.json()["contact_name"] == "Tom Barker" and r.json()["domain"] == "headrowlettings.example"
        assert (await c.patch(f"/api/leads/accounts/{hid}", json={"name": "  "})).status_code == 400

        assert (await c.delete(f"/api/leads/accounts/{hid}")).status_code == 200
        assert [a["name"] for a in (await c.get("/api/leads/accounts")).json()["accounts"]] == ["Kirkgate Dental"]
        assert (await c.delete(f"/api/leads/accounts/{hid}")).status_code == 404


async def test_each_company_sees_only_its_own_accounts(db):
    _, token_a = await make_user(db, "la_a", "Admin", org_id="org_acme")
    _, token_b = await make_user(db, "la_b", "Admin", org_id="org_beta")
    async with _client(token_a) as a, _client(token_b) as b:
        mine = (await a.post("/api/leads/accounts", json={"accounts": [{"name": "Acme Only Ltd"}]})).json()["accounts"][0]
        assert (await b.get("/api/leads/accounts")).json()["accounts"] == []
        assert (await b.patch(f"/api/leads/accounts/{mine['id']}", json={"phone": "1"})).status_code == 404
        assert (await b.delete(f"/api/leads/accounts/{mine['id']}")).status_code == 404
        # the same company may be saved by another organisation: duplicates are per company
        assert (await b.post("/api/leads/accounts", json={"accounts": [{"name": "Acme Only Ltd"}]})).json()["added"] == 1


async def test_research_fills_only_empty_fields_and_pays_per_find(db, monkeypatch):
    calls = []

    async def fake_research(name, company=None, domain=None, person=None, place=None, page_url=None, **_):
        calls.append((company, place, page_url))
        if company == "Nothing Online Ltd":
            return {"phones": [], "emails": [], "keyPeople": [], "socials": {}, "overview": "No detailed summary found."}
        return {"domain": "https://briggateoptics.example", "phones": ["0113 550 0377"], "primaryPhone": "0113 550 0377",
                "emails": ["hello@briggateoptics.example"], "primaryEmail": "hello@briggateoptics.example",
                "otherOffices": [{"town": "York", "phone": "01904 496 0000"}],
                "overview": "Independent opticians in Leeds.", "openingHook": "pitch about voice AI",
                "keyPeople": [{"name": "Marcus Reid", "roleHint": "Owner", "source": "https://x.example"}],
                "socials": {}, "citations": [{"title": "Briggate Opticians", "url": "https://briggateoptics.example"}]}

    monkeypatch.setattr("app.api.lead_accounts.enrich_prospect_intelligence", fake_research)
    _, token = await make_user(db, "lr", "Admin", org_id="org_acme")
    with org_scope("org_acme"):
        await K.add_credits(db, "leadgen", 5, source="grant", note="Trial")
        await K.set_org_settings(db, {"enforce": True})
        await db.commit()
    async with _client(token) as c:
        accs = (await c.post("/api/leads/accounts", json={"accounts": [
            {"name": "Briggate Opticians", "phone": "0113 550 0100", "region": "Leeds", "source": "scout",
             "source_url": "https://briggateoptics.example/leeds"}, {"name": "Nothing Online Ltd"}]})).json()["accounts"]
        brig = next(a for a in accs if a["name"] == "Briggate Opticians")
        none = next(a for a in accs if a["name"] == "Nothing Online Ltd")

        # nothing found: nothing filled, nothing charged
        r = await c.post(f"/api/leads/accounts/{none['id']}/research")
        assert r.status_code == 200 and r.json()["research"]["overview"] == "" and r.json()["phone"] == ""
        with org_scope("org_acme"):
            assert await K.wallet_balance(db, "leadgen") == 5

        r = await c.post(f"/api/leads/accounts/{brig['id']}/research")
        assert r.status_code == 200, r.text
        got = r.json()
        assert got["phone"] == "0113 550 0100"  # the saved number is kept
        assert got["email"] == "hello@briggateoptics.example" and got["domain"] == "briggateoptics.example"
        assert got["contact_name"] == "Marcus Reid" and got["contact_title"] == "Owner"
        assert got["research"]["overview"] == "Independent opticians in Leeds."
        # researched for its town, from the page it was found on; another office's number kept apart
        assert calls[-1] == ("Briggate Opticians", "Leeds", "https://briggateoptics.example/leeds")
        assert got["research"]["other_offices"] == [{"town": "York", "phone": "01904 496 0000", "phone_screening": None}]
        assert "pitch" not in str(got["research"])  # the Voice sales line is not kept
        assert got["researched_at"]
        with org_scope("org_acme"):
            assert await K.wallet_balance(db, "leadgen") == 0

        # out of credits: refused before any search runs
        before = len(calls)
        r = await c.post(f"/api/leads/accounts/{brig['id']}/research")
        assert r.status_code == 402 and "Leads" in r.json()["detail"]
        assert len(calls) == before


def test_a_users_own_columns_are_cleaned_before_they_are_kept():
    from app.api.lead_accounts import MAX_CUSTOM_COLUMNS, clean_custom

    got = clean_custom({"  UK 03 Sic Desc. ": "Washing   of textiles", "Phone": "nope", "email": "x", "Nested": {"a": 1}, "Blank": "",
                        "x" * 80: "long name", "Big": "v" * 900})
    assert got["UK 03 Sic Desc."] == "Washing of textiles" and got["Blank"] == ""
    assert "Phone" not in got and "email" not in got and "Nested" not in got  # our own field names and non-text values never come through
    assert len(next(k for k in got if k.startswith("xxx"))) == 40 and len(got["Big"]) == 500
    assert clean_custom("not a dict") is None and clean_custom({}) is None
    assert len(clean_custom({f"col{i}": "v" for i in range(80)})) == MAX_CUSTOM_COLUMNS


async def test_columns_kept_from_an_import_are_saved_with_the_company_and_listed_back(db):
    _, token = await make_user(db, "lc", "Admin", org_id="org_acme")
    async with _client(token) as c:
        r = await c.post("/api/leads/accounts", json={"accounts": [
            {"name": "Thame Cleaners", "source": "import", "custom": {"URN": "69716", "Locality": "Oxfordshire"}},
            {"name": "Plain Co", "source": "import"},
        ]})
        assert r.status_code == 200, r.text
        by = {a["name"]: a for a in (await c.get("/api/leads/accounts")).json()["accounts"]}
        assert by["Thame Cleaners"]["custom"] == {"URN": "69716", "Locality": "Oxfordshire"}
        assert by["Plain Co"]["custom"] == {}


async def test_research_links_the_register_record_at_the_same_place_not_a_new_web_one(db, monkeypatch):
    """A saved company with no register link: the record we hold for its name at its postcode (a CQC premises) is linked, so the
    "Companies House number only" kind of rule doesn't hide it behind a web-search record with no postcode."""
    from sqlalchemy import String, select

    from app.models.models import BusinessRecord, LeadAccount
    from app.services import business_records as BR

    async def fake_research(name, company=None, domain=None, person=None, place=None, page_url=None, **_):
        return {"domain": "https://www.bbacare.example", "phones": ["020 8066 9239"], "primaryPhone": "020 8066 9239",
                "emails": [], "keyPeople": [], "socials": {}, "overview": "Home care in Brent."}

    monkeypatch.setattr("app.api.lead_accounts.enrich_prospect_intelligence", fake_research)
    await BR.bulk_upsert(db, source_id="ds_cqc", rows=[{"name": "BBA Care Ltd London", "postcode": "HA0 1TX", "status": "Active",
                                                       "website": "https://www.bbacare.example", "phone": "02080669239"}])
    await db.commit()
    cqc = (await db.execute(select(BusinessRecord).where(BusinessRecord.name == "BBA Care Ltd London"))).scalars().one()
    _, token = await make_user(db, "lk", "Admin", org_id="org_acme")
    with org_scope("org_acme"):
        await K.add_credits(db, "leadgen", 5, source="grant", note="Trial")
        await db.commit()
    async with _client(token) as c:
        acc = (await c.post("/api/leads/accounts", json={"accounts": [
            {"name": "BBA Care Ltd London", "region": "Brent", "postcode": "HA0 1TX", "source": "import"}]})).json()["accounts"][0]
        with org_scope("org_acme"):
            await db.execute(LeadAccount.__table__.update().where(LeadAccount.id == acc["id"]).values(business_record_id=None))
            await db.commit()
        assert (await c.post(f"/api/leads/accounts/{acc['id']}/research")).status_code == 200
    with org_scope("org_acme"):
        row = (await db.execute(select(LeadAccount).where(LeadAccount.id == acc["id"]))).scalars().one()
    assert row.business_record_id == cqc.id
    web = (await db.execute(select(BusinessRecord).where(BusinessRecord.sources.cast(String).like('%llm_web_search%')))).scalars().all()
    assert web == []  # no second, postcode-less record of the same company
