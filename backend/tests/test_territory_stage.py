"""One status per business (error 44): a logged territory activity moves the saved company's stage, which Lists and the assistant read."""
import pytest
from sqlalchemy import select

from app.core.tenancy import org_scope
from app.models.models import LeadAccount
from app.services import territory as T
from tests.test_territory import ORG, client, fresh, world  # noqa: F401

pytestmark = pytest.mark.db


def test_the_stage_only_moves_forward_and_do_not_contact_always_applies():
    assert T.stage_after("new", "contacted") == "contacted"
    assert T.stage_after("interested", "contacted") == "interested"
    assert T.stage_after("contacted", "interested") == "interested"
    assert T.stage_after("meeting", "not_now") == "meeting"
    assert T.stage_after("won", "ended") == "won" and T.stage_after("contacted", "ended") == "lost"
    assert T.stage_after("interested", "do_not_contact") == "do_not_contact"
    assert T.stage_after("new", "new") == "new"


async def _stage(db):
    with org_scope(ORG):
        return (await db.execute(select(LeadAccount.stage).where(LeadAccount.id == "la_1"))).scalar()


async def test_a_letter_then_an_interested_visit_move_the_saved_company(db):
    w = await world(db)
    with org_scope(ORG):
        db.add(LeadAccount(id="la_1", name="Far Ltd", business_record_id="b5"))
        await db.commit()
    assert await _stage(db) in (None, "new")
    async with client(w["t2"]) as c:
        assert (await c.post("/api/territory/business/b5/activities", json={"kind": "letter", "client_id": "stg-letter-aaaa"})).status_code == 200
        db.expire_all()
        assert await _stage(db) == "contacted"
        r = await c.post("/api/territory/business/b5/activities", json={"kind": "visit", "outcome": "interested", "client_id": "stg-visit-aaaa"})
        assert r.status_code == 200, r.text
    db.expire_all()
    assert await _stage(db) == "interested"


async def test_the_catch_up_brings_companies_logged_before_this_change_into_line(db):
    w = await world(db)
    with org_scope(ORG):
        db.add(LeadAccount(id="la_1", name="Far Ltd", business_record_id="b5", stage="new"))
        await db.commit()
    async with client(w["t2"]) as c:
        await c.post("/api/territory/business/b5/activities", json={"kind": "visit", "outcome": "interested", "client_id": "stg-old-aaaaaa"})
    with org_scope(ORG):
        acct = await db.get(LeadAccount, "la_1")
        acct.stage = "new"  # as it stood before this change
        await db.commit()
        assert await T.backfill_stages(db) >= 1
        await db.commit()
    db.expire_all()
    assert await _stage(db) == "interested"
