"""The real scenario: a person limited to HA0 and LS1 imports a file whose companies were already saved from an earlier import (with postcodes
outside those areas), after fixing the postcodes in the file. The list must then show the companies that are now inside their areas."""
import httpx
import pytest
from sqlalchemy import text

from app.main import app
from tests.conftest import make_user

pytestmark = pytest.mark.db

ORG = "org_lim"
NAMES = ["Alpha Care Ltd", "Beta Care Ltd", "Gamma Care Ltd", "Delta Care Ltd", "Epsilon Care Ltd", "Zeta Care Ltd"]
OLD = ["BN14 9AA", "BN15 9AA", "BN16 9AA", "BN17 9AA", "BN18 9AA", "BN20 9AA"]  # where the first import left them: all outside HA0 and LS1


def _client(token):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", headers={"Authorization": f"Bearer {token}"})


def _file_rows(new_last_two=True):
    """The rows of the file: every company, the last two now with the postcodes the person put in."""
    rows = []
    for i, name in enumerate(NAMES):
        postcode = OLD[i]
        if new_last_two and i == 4:
            postcode = "HA0 1AA"
        if new_last_two and i == 5:
            postcode = "LS1 4AB"
        rows.append({"name": name, "postcode": postcode, "source": "import"})
    return rows


async def _world(db):
    from sqlalchemy import select

    from app.models.models import Operator

    await db.execute(text("INSERT INTO organizations (id, name, slug, status) VALUES (:i, :i, :i, 'active')"), {"i": ORG})
    await db.commit()
    _, admin = await make_user(db, "boss2", "Admin", org_id=ORG)
    lim, limited = await make_user(db, "lim", "Membership advisor", org_id=ORG)
    async with _client(admin) as a:
        r = await a.put(f"/api/org/data-access/{lim.id}", json={"districts": ["HA0", "LS1"]})
        assert r.status_code == 200, r.text
    return admin, limited


async def _first_import(c):
    """The earlier import: the same companies with the old postcodes, saved into the list "Kevin"."""
    r = await c.post("/api/leads/accounts", json={"accounts": _file_rows(new_last_two=False), "list_name": "Kevin"})
    assert r.status_code == 200, r.text
    return r.json()


async def _what_the_person_sees(c):
    lists = (await c.get("/api/leads/lists")).json()["lists"]
    kevin = next((l for l in lists if l["name"] == "Kevin"), None)
    accounts = (await c.get("/api/leads/accounts")).json()
    rows = accounts["accounts"] if isinstance(accounts, dict) else accounts
    return kevin, sorted(a["name"] for a in rows if not a.get("outside_area"))


async def test_a_limited_person_sees_nothing_after_the_first_import(db):
    """Where the person started: the file was saved but none of its companies sits inside HA0 or LS1."""
    _, limited = await _world(db)
    async with _client(limited) as c:
        first = await _first_import(c)
        assert first["added"] == 6
        assert first.get("outside_access") == 6 and sorted(first["areas"]) == ["HA0", "LS1"]
        kevin, visible = await _what_the_person_sees(c)
        assert visible == []
        assert kevin is None or len(kevin["ids"]) == 6


async def test_reimporting_with_replace_moves_the_last_two_inside_the_areas(db):
    """The fix: replace what is saved with the file, and the two companies with HA0 and LS1 postcodes appear in the list."""
    _, limited = await _world(db)
    async with _client(limited) as c:
        await _first_import(c)
        counted = (await c.post("/api/leads/accounts", json={"accounts": _file_rows(), "dry_run": True, "on_existing": "skip"})).json()
        assert counted["dry_run"] is True and counted["matched"] == 6 and counted["added"] == 0  # all six are already saved: the app asks first
        kevin_before, visible_before = await _what_the_person_sees(c)
        assert visible_before == []  # counting wrote nothing

        out = (await c.post("/api/leads/accounts", json={"accounts": _file_rows(), "list_name": "Kevin", "on_existing": "update"})).json()
        assert out["added"] == 0 and out["matched"] == 6
        assert out.get("outside_access") == 4  # four are still in BN14-BN18, outside the person's areas
        kevin, visible = await _what_the_person_sees(c)
        assert visible == ["Epsilon Care Ltd", "Zeta Care Ltd"]
        assert kevin is not None and len(kevin["ids"]) == 6


async def test_keeping_what_is_saved_leaves_the_list_empty_as_before(db):
    _, limited = await _world(db)
    async with _client(limited) as c:
        await _first_import(c)
        await c.post("/api/leads/accounts", json={"accounts": _file_rows(), "list_name": "Kevin", "on_existing": "skip"})
        _, visible = await _what_the_person_sees(c)
        assert visible == []
