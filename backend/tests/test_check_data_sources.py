"""The data sources behind each step of Enrich contact: listed with their real status, so one that is switched off still shows, with the reason."""
import httpx
import pytest
from sqlalchemy import text

from app.main import app
from app.services import tenant_policy as TP
from tests.conftest import make_user

pytestmark = pytest.mark.db


def _client(token):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", headers={"Authorization": f"Bearer {token}"})


async def test_every_step_lists_its_sources_and_the_email_services(db):
    _, token = await make_user(db, "src1", "Admin", org_id="org_src1")
    async with _client(token) as c:
        r = await c.get("/api/leads/checks/sources")
        assert r.status_code == 200, r.text
        got = r.json()
    assert set(got) == {"records", "register", "web", "research", "email", "phone", "screening"}
    assert got["web"][0]["name"] == "Google Places"
    assert got["email"], "the email finders are listed one by one"
    for items in got.values():
        for s in items:
            assert s["name"] and s["status"] and "why" in s and "logo" in s


async def test_google_is_listed_with_its_reason_when_the_companys_rules_switch_it_off(db):
    from app.models.models import Brand

    db.add(Brand(id="brd_src2", name="S", display_name="S", status="active", policy=TP.clean_policy({"restricted_sources": {"google": True}})))
    await db.execute(text("INSERT INTO organizations (id, name, slug, status, brand_id) VALUES ('org_src2','org_src2','org_src2','active','brd_src2')"))
    await db.commit()
    TP.invalidate()
    _, token = await make_user(db, "src2", "Admin", org_id="org_src2")
    async with _client(token) as c:
        got = (await c.get("/api/leads/checks/sources")).json()
    google = got["web"][0]
    assert google["name"] == "Google Places" and google["status"] == "off"
    assert "rules" in google["why"].lower()
