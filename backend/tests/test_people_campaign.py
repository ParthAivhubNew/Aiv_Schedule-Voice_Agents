"""People tab to campaign: paid emails come back with the list, a person's own email is never lost to the company inbox, Unsorted can be used."""
import httpx
import pytest

from app.main import app
from app.services import business_records as BR, person_emails as PE
from tests.conftest import make_user
from tests.test_find_leads_ranking import _seed

pytestmark = pytest.mark.db


def _client(token):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", headers={"Authorization": f"Bearer {token}"})


async def _company(db):
    await _seed(db)
    big = (await BR.search_filtered(db, {"towns": ["Leeds"], "name_contains": "Big"}))["rows"][0]
    big.officers = [{"name": "SMITH, Jane", "role": "director", "appointed_on": "2020-01-01"}]
    big.email = "info@bigcafe.co.uk"
    await db.commit()
    return big.id, big.name


async def test_an_email_already_paid_for_is_shown_in_the_list(db):
    cid, _ = await _company(db)
    _, token = await make_user(db, "pc1", "Admin", org_id="org_acme")
    from app.core.tenancy import org_scope

    with org_scope("org_acme"):
        await PE.keep(db, cid, "SMITH, Jane", "Jane", "Smith", "jane@bigcafe.co.uk", "verified", "x")
        await db.commit()
    async with _client(token) as c:
        r = await c.post("/api/leads/people/search", json={"filters": {"towns": ["Leeds"]}})
        assert r.json()["people"][0]["work_email"] == "jane@bigcafe.co.uk"


async def test_a_persons_own_email_is_kept_when_the_company_was_saved_first(db):
    cid, name = await _company(db)
    _, token = await make_user(db, "pc2", "Admin", org_id="org_acme")
    row = {"name": name, "business_record_id": cid, "source": "scout"}
    async with _client(token) as c:
        await c.post("/api/leads/accounts", json={"accounts": [{**row, "email": "info@bigcafe.co.uk"}]})
        r = await c.post("/api/leads/accounts", json={"accounts": [{**row, "contact_name": "Jane Smith", "email": "jane@bigcafe.co.uk"}], "list_name": "Go"})
        assert r.json()["added"] == 1 and r.json()["accounts"][0]["email"] == "jane@bigcafe.co.uk"


async def test_a_person_saved_with_the_shared_inbox_gets_their_own_email_later(db):
    cid, name = await _company(db)
    _, token = await make_user(db, "pc3", "Admin", org_id="org_acme")
    row = {"name": name, "business_record_id": cid, "source": "scout", "contact_name": "Jane Smith"}
    async with _client(token) as c:
        await c.post("/api/leads/accounts", json={"accounts": [{**row, "email": "info@bigcafe.co.uk"}]})
        r = await c.post("/api/leads/accounts", json={"accounts": [{**row, "email": "jane@bigcafe.co.uk"}], "list_name": "Go"})
        assert r.json()["matched"] == 1 and r.json()["updated"][0]["email"] == "jane@bigcafe.co.uk"


async def test_unsorted_can_be_the_list_for_a_campaign(db):
    from app.api.lead_lists import VIRTUAL_ID
    from app.core.tenancy import org_scope
    from app.services import journeys as J

    _, token = await make_user(db, "pc4", "Admin", org_id="org_acme")
    async with _client(token) as c:
        await c.post("/api/leads/accounts", json={"accounts": [{"name": "Loose Ltd", "email": "a@loose.co.uk"}]})
    with org_scope("org_acme"):
        assert "a@loose.co.uk" in [p["email"] for p in await J.people_from_list(db, VIRTUAL_ID, 5000)]


async def test_find_people_only_asks_about_numbers_companies_house_can_answer(db):
    await _seed(db)
    rows = (await BR.search_filtered(db, {"towns": ["Leeds"]}))["rows"]
    rows[0].registration_number, rows[1].registration_number = "CC-1123456", "CE012345"
    await db.commit()
    out = await BR.search_people(db, {"towns": ["Leeds"]})
    assert set(out["fill_ids"]) == {r.id for r in rows[2:]}
