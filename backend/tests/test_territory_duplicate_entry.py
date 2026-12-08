"""A double tap must not log the same entry twice (error 26): the same person, business and entry within 60 seconds is one entry."""
import pytest
from sqlalchemy import select

from app.core.tenancy import org_scope
from app.models.models import BusinessActivity
from tests.test_territory import ORG, client, fresh, world  # noqa: F401

pytestmark = pytest.mark.db


async def test_the_same_letter_tapped_again_within_a_minute_is_saved_once(db):
    w = await world(db)
    async with client(w["t1"]) as c:
        for _ in range(3):
            r = await c.post("/api/territory/business/b2/activities", json={"kind": "letter", "client_id": f"tap-{_}-aaaaaaaa"})
            assert r.status_code == 200, r.text
    with org_scope(ORG):
        rows = (await db.execute(select(BusinessActivity).where(BusinessActivity.kind == "letter"))).scalars().all()
    assert len(rows) == 1


async def test_a_different_note_is_a_different_entry(db):
    w = await world(db)
    async with client(w["t1"]) as c:
        await c.post("/api/territory/business/b2/activities", json={"kind": "note", "note": "First", "client_id": "n1-aaaaaaaa"})
        await c.post("/api/territory/business/b2/activities", json={"kind": "note", "note": "Second", "client_id": "n2-aaaaaaaa"})
    with org_scope(ORG):
        assert len((await db.execute(select(BusinessActivity).where(BusinessActivity.kind == "note"))).scalars().all()) == 2


async def test_letters_tapped_at_the_same_moment_are_saved_once(db):
    import asyncio

    w = await world(db)
    async with client(w["t1"]) as c:
        rs = await asyncio.gather(*[c.post("/api/territory/business/b2/activities", json={"kind": "letter", "client_id": f"par-{i}-aaaaaaaa"}) for i in range(4)])
    assert all(r.status_code == 200 for r in rs)
    with org_scope(ORG):
        assert len((await db.execute(select(BusinessActivity).where(BusinessActivity.kind == "letter"))).scalars().all()) == 1
