"""The contact-status engine: the stored row says what the live path (territory.snapshot_rows + decide_one) says, a change redoes just the
rows it touches, a shared change (TPS) reaches every organisation, an aged TPS result is swept, and the counts come from the table."""
from datetime import datetime, timedelta

import pytest
from sqlalchemy import select, text

from app.core.tenancy import org_scope, system_scope
from app.models.models import (BusinessRecord as B, ContactPermission, ContactStatus, ContactStatusDirty, ContactStatusSharedDirty, DoNotContact, OperatorDataScope,
                               PhoneScreening, SuppressedCompany)
from app.services import contact_rules as CR
from app.services import contact_status as CS
from app.services import tenant_policy as TP
from app.services import territory as T
from tests.conftest import make_user

pytestmark = pytest.mark.db

ORG = "org_cs"


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    TP.invalidate()
    monkeypatch.setattr(T, "BUILD_INLINE", True)
    yield
    TP.invalidate()


def rec(n, name, postcode, category="Private Limited Company", number=None, phone="", email="", raw=None):
    return B(id=f"b{n}", identity_hash=f"h{n}", name=name, registration_number=number if number is not None else f"0123456{n}", postcode=postcode,
             status="Active", company_category=category, sic_codes="|43220|", sic_text="x", sources=[{"source_id": "ds_companies_house"}],
             rank_score=0, region="BRIGHTON", industry="Plumbing", phone=phone, email=email, raw_data=raw or {}, address=f"{n} High St")


async def world(db):
    await db.execute(text("INSERT INTO organizations (id, name, slug, status) VALUES (:i, 'Test Org', :i, 'active')"), {"i": ORG})
    await db.commit()
    u1, _t = await make_user(db, "csone", "Operator", org_id=ORG)
    with org_scope(ORG):
        db.add_all([OperatorDataScope(operator_id=u1.id, org_id=ORG, districts=["BN1"]), SuppressedCompany(org_id=ORG, company_number="01234563", label="member")])
        await db.commit()
    db.add_all([
        rec(1, "Alpha Ltd", "BN1 1AA", phone="01273 100001", email="info@alpha.co.uk"),
        rec(2, "Sam the Sole Trader", "BN1 2AA", category="", number="ICO-Z0000002", phone="01273 100002", email="sam@samsplumbing.co.uk"),
        rec(3, "Member Co Ltd", "BN1 3AA"),
        rec(4, "Gee Ltd", "BN1 4AA", raw={"google_places:ChIJtest12345": {"place_id": "ChIJtest12345"}}),
        rec(5, "NoPhone Ltd", "BN1 5AA"),
        PhoneScreening(number="+441273100001", tps_status="clear", ctps=False, screened_at=datetime.utcnow(), provider="test"),
        PhoneScreening(number="+441273100002", tps_status="listed", ctps=False, screened_at=datetime.utcnow(), provider="test"),
    ])
    await db.commit()
    TP.invalidate()
    return u1


async def stored(db):
    with org_scope(ORG):
        return {r.business_id: r for r in (await db.execute(select(ContactStatus))).scalars().all()}


async def build(db):
    """Build the territory snapshot and fill the table from it, as the app does."""
    with org_scope(ORG):
        snap = (await T.snapshot_for(db, ORG, ["BN1"]))["snapshot"]
        await CS.fill_snapshot(db, ORG, snap.id)
        return snap


async def test_the_stored_row_matches_the_live_decision_for_every_business(db):
    await world(db)
    snap = await build(db)
    rows = await stored(db)
    with org_scope(ORG):
        live = await T.snapshot_rows(db, ORG, snap.id)
    assert {f["id"] for f, _ in live} == set(rows) and "b3" not in rows  # the member is not in the territory
    for f, o in live:
        want, row = T.decide_one(f, o), rows[f["id"]]
        assert CS.channels_of(row) == want, f["name"]
        assert CS.tiles_of(row) == CR.tile_of(want)
        assert row.status == o["status"]["code"] and row.dnc == CR.is_dnc(want) and row.district == "BN1"


async def test_counts_come_from_the_table_and_match_the_page_counts(db):
    await world(db)
    await build(db)
    with org_scope(ORG):
        got = await CS.counts(db, ORG)
        page = await T.listing(db, ORG, ["BN1"], owner="")
    for tile in ("all", "call", "email", "visit", "contacted", "not_contacted"):
        assert got[tile] == page["counts"][tile], tile


async def test_numbers_waiting_for_a_tps_check_are_counted_and_aged_ones_told_apart(db):
    await world(db)
    db.add(rec(6, "Fresh Need Ltd", "BN1 6AA", phone="01273 100006"))
    await db.commit()
    with system_scope():
        await db.execute(text("UPDATE phone_screenings SET screened_at = :t WHERE number = '+441273100001'"), {"t": datetime.utcnow() - timedelta(days=20)})
        await db.commit()
    TP.invalidate()
    await build(db)
    with org_scope(ORG):
        got = await CS.counts(db, ORG)
    assert got["tps_due"] == 2 and got["tps_aged"] == 1  # Alpha's check is 20 days old; Fresh Need was never checked


async def test_the_needs_tps_check_card_lists_those_numbers_and_recheck_all_reads_them_in_batches(db):
    await world(db)
    db.add(rec(6, "Fresh Need Ltd", "BN1 6AA", phone="01273 100006"))
    await db.commit()
    with system_scope():
        await db.execute(text("UPDATE phone_screenings SET screened_at = :t WHERE number = '+441273100001'"), {"t": datetime.utcnow() - timedelta(days=20)})
        await db.commit()
    TP.invalidate()
    await build(db)
    with org_scope(ORG):
        page = await T.listing(db, ORG, ["BN1"], tile="tps_due")
        first, left = await T.tps_due_batch(db, ORG, ["BN1"], limit=1)
        second, left2 = await T.tps_due_batch(db, ORG, ["BN1"], after=first[0][0], limit=1)
        rest, left3 = await T.tps_due_batch(db, ORG, ["BN1"], after=second[0][0], limit=1)
    assert {r["name"] for r in page["rows"]} == {"Alpha Ltd", "Fresh Need Ltd"} and page["total"] == 2
    alpha = next(r for r in page["rows"] if r["name"] == "Alpha Ltd")
    assert alpha["tps"]["due"] is True and alpha["tps"]["checked_at"]
    assert left == 2 and left2 == 1 and rest == [] and left3 == 0 and first[0][0] != second[0][0]


async def test_a_change_redoes_just_that_business_at_once(db):
    await world(db)
    await build(db)
    with org_scope(ORG):
        db.add(DoNotContact(id="dnc1", business_id="b1", channels=["call", "email", "social"], reason="asked", at=datetime.utcnow()))
        await db.commit()
        assert (await stored(db))["b1"].can_call == "yes"  # nothing has redone it yet
        await CS.touch(db, ["b1"], "dnc")
        await db.commit()
    row = (await stored(db))["b1"]
    assert row.can_call == "no" and row.call_reason == "dnc" and row.can_email == "no"
    assert row.can_visit == "yes"  # the entry covers call, email and social only


async def test_a_permission_moves_a_sole_trader_from_ask_to_yes(db):
    await world(db)
    await build(db)
    assert (await stored(db))["b2"].can_email == "ask"
    with org_scope(ORG):
        db.add(ContactPermission(business_id="b2", channel="email", granted=True, method="visit", wording="ok", email="sam@samsplumbing.co.uk",
                                 at=datetime.utcnow()))
        await db.commit()
        await CS.touch(db, ["b2"], "permission")
        await db.commit()
    row = (await stored(db))["b2"]
    assert row.can_email == "yes" and row.email_reason == "email_permission" and row.has_permission


async def test_a_shared_tps_result_reaches_every_organisation_through_the_hook_and_the_worker(db):
    await world(db)
    await build(db)
    with org_scope("org_default"):  # a second organisation holds the same number
        await CS.upsert(db, [CS.row_from("org_default", {"id": "b2", "district": "BN1", "corporate": False, "phone": "01273 100002", "email": ""},
                                         {"tps": {"checked_at": None}}, {c: {"state": "no", "reason": ""} for c in CR.CHANNELS})])
        await db.commit()
    assert (await stored(db))["b2"].call_reason == "on_tps"
    # A screening result written anywhere (here a plain ORM update) queues its number with no call to this module.
    row = await db.get(PhoneScreening, "+441273100002")
    row.tps_status, row.screened_at = "clear", datetime.utcnow()
    await db.commit()
    with system_scope():
        assert (await db.execute(select(ContactStatusSharedDirty).where(ContactStatusSharedDirty.key == "+441273100002"))).first()
    assert await CS.drain() == 3  # both organisations' b2, and b1 (its number's seeded screening was queued when the test inserted it)
    assert (await stored(db))["b2"].call_reason != "on_tps"
    with system_scope():
        assert (await db.execute(select(ContactStatusDirty))).first() is None
        assert (await db.execute(select(ContactStatusSharedDirty))).first() is None


async def test_a_do_not_contact_written_anywhere_queues_the_business_in_the_same_transaction(db):
    await world(db)
    await build(db)
    with org_scope(ORG):
        db.add(DoNotContact(id="dnc2", phone="01273100001", channels=["call"], reason="asked", at=datetime.utcnow()))  # by number, not by business
        await db.commit()
        queued = {r.business_id for r in (await db.execute(select(ContactStatusDirty))).scalars().all()}
    assert queued == {"b1"}
    await CS.drain()
    assert (await stored(db))["b1"].call_reason == "dnc"
    with org_scope(ORG):  # a rolled-back change queues nothing
        db.add(DoNotContact(id="dnc3", business_id="b4", channels=["call"], reason="asked", at=datetime.utcnow()))
        await db.flush()
        await db.rollback()
        await db.commit()
        assert (await db.execute(select(ContactStatusDirty))).first() is None


async def test_an_aged_tps_result_is_swept_into_the_queue(db):
    await world(db)
    await build(db)
    old = datetime.utcnow() - timedelta(days=30)
    with org_scope(ORG):
        await db.execute(text("UPDATE contact_status SET tps_checked_at = :o WHERE business_id = 'b1'"), {"o": old})
        await db.commit()
    assert (await stored(db))["b1"].can_call == "yes"
    assert await CS.sweep_tps(db) == 1
    await db.execute(text("UPDATE phone_screenings SET screened_at = :o WHERE number = '+441273100001'"), {"o": old})
    await db.commit()
    await CS.drain()
    row = (await stored(db))["b1"]
    assert row.can_call == "no" and row.call_reason == "check_tps"


async def test_screens_that_only_show_the_status_read_the_stored_row_and_fill_a_missing_one(db):
    await world(db)  # no snapshot built: no rows stored yet
    with org_scope(ORG):
        got = await CS.for_businesses(db, ["b1", "b2", "b4", "nope"])
    assert set(got) == {"b1", "b2", "b4"}  # a business that is not on the register has no answer
    assert got["b1"]["call"]["state"] == "yes" and got["b1"]["email"]["state"] == "yes" and got["b1"]["status"] == "new"
    assert got["b2"]["call"] == {"state": "no", "reason": CR.ON_TPS} and got["b2"]["email"]["state"] == "ask"
    assert got["b4"]["call"]["state"] == "google"
    assert "b1" in await stored(db)  # filled once; the next read is a plain select
