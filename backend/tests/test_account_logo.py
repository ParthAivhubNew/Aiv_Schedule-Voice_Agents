"""A saved company's logo comes from its own website through our server, and is refused outside the person's areas."""
import httpx
import pytest
from sqlalchemy import text

from app.main import app
from tests.conftest import make_user

pytestmark = pytest.mark.db


def _client(token):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", headers={"Authorization": f"Bearer {token}"})


async def test_logo_for_a_saved_company(db, monkeypatch):
    from app.services import logos

    seen = []

    async def fake(site):
        seen.append(site)
        return (b"\x89PNG-fake", "image/png") if "acme" in site else None

    monkeypatch.setattr(logos, "logo_for", fake)
    _, token = await make_user(db, "logo1", "Admin", org_id="org_logo1")
    async with _client(token) as c:
        made = (await c.post("/api/leads/accounts", json={"accounts": [{"name": "Acme Ltd", "website": "https://acme.example"}, {"name": "No Site Ltd"}, {"name": "Other Ltd", "website": "https://other.example"}]})).json()["accounts"]
        by_name = {a["name"]: a["id"] for a in made}
        ok = await c.get(f"/api/leads/accounts/{by_name['Acme Ltd']}/logo")
        assert ok.status_code == 200 and ok.headers["content-type"] == "image/png" and ok.content.startswith(b"\x89PNG")
        assert (await c.get(f"/api/leads/accounts/{by_name['No Site Ltd']}/logo")).status_code == 204  # no website: no lookup at all
        assert (await c.get(f"/api/leads/accounts/{by_name['Other Ltd']}/logo")).status_code == 204  # the site has no icon: an ordinary answer
        assert seen == ["https://acme.example", "https://other.example"]
        assert (await c.get("/api/leads/accounts/acc_missing/logo")).status_code == 404


async def test_logo_is_refused_outside_the_persons_areas(db, monkeypatch):
    from app.services import logos

    async def fake(site):
        return (b"\x89PNG-fake", "image/png")

    monkeypatch.setattr(logos, "logo_for", fake)
    await db.execute(text("INSERT INTO organizations (id, name, slug, status) VALUES ('org_logo2','org_logo2','org_logo2','active')"))
    await db.commit()
    _, admin = await make_user(db, "boss4", "Admin", org_id="org_logo2")
    lim, limited = await make_user(db, "lim4", "Membership advisor", org_id="org_logo2")
    async with _client(admin) as a:
        assert (await a.put(f"/api/org/data-access/{lim.id}", json={"districts": ["HA0"]})).status_code == 200
        made = (await a.post("/api/leads/accounts", json={"accounts": [{"name": "Far Away Ltd", "website": "https://far.example", "postcode": "BN14 9AA"}]})).json()["accounts"]
    async with _client(limited) as c:
        r = await c.get(f"/api/leads/accounts/{made[0]['id']}/logo")
        assert r.status_code == 403


async def test_a_blocked_logo_is_never_shown_or_fetched(db, monkeypatch):
    from app.services import logo_job as LJ
    from app.services import logos

    seen = []

    async def fake(site):
        seen.append(site)
        return (b"\x89PNG-fake", "image/png")

    monkeypatch.setattr(logos, "logo_for", fake)
    _, token = await make_user(db, "logo5", "Admin", org_id="org_logo5")
    async with _client(token) as c:
        made = (await c.post("/api/leads/accounts", json={"accounts": [{"name": "Takedown Ltd", "website": "https://shop.takedown.example"}]})).json()["accounts"]
        url = f"/api/leads/accounts/{made[0]['id']}/logo"
        assert (await c.get(url)).status_code == 200
        row = await LJ.block(db, "https://www.takedown.example/", "Asked by email", "staff@test")
        await db.commit()
        assert row["host"] == "takedown.example"
        assert (await c.get(url)).status_code == 204  # the parent's block covers the sub-site
        assert [b["host"] for b in await LJ.blocked_list(db)] == ["takedown.example"]
        assert await LJ.unblock(db, "takedown.example") is True
        await db.commit()
        assert (await c.get(url)).status_code == 200
    assert seen == ["https://shop.takedown.example", "https://shop.takedown.example"]
