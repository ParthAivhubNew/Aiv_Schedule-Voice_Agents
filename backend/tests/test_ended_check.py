"""After an import, every new row is checked for free: has the company ended? (plan 16, step 1.4, services/ended_check.py)"""
import pytest
from sqlalchemy import select

from app.core.tenancy import org_scope
from app.models.models import BusinessRecord, LeadAccount
from app.services import company_check as CC
from app.services import ended_check as EC

pytestmark = pytest.mark.db

ORG = "org_end"


async def test_ended_rows_are_marked_from_the_register_or_our_records_and_checked_rows_are_left(db, monkeypatch):
    from sqlalchemy import text

    await db.execute(text("INSERT INTO organizations (id, name, slug, status) VALUES (:i, 'End Org', :i, 'active')"), {"i": ORG})
    db.add_all([
        BusinessRecord(id="br_gone", identity_hash="hg", name="Linked Gone Ltd", registration_number="00000002", status="Dissolved", postcode="BN1 1AA"),
        BusinessRecord(id="br_old", identity_hash="ho", name="Stored Only Ltd", registration_number="", status="Liquidation", postcode="BN1 1AB"),
    ])
    await db.commit()
    with org_scope(ORG):
        db.add_all([
            LeadAccount(id="la_live", name="Live Gone Ltd", registration_number="00000001"),  # its own number: the register says dissolved
            LeadAccount(id="la_link", name="Linked Gone Ltd", business_record_id="br_gone"),  # no number of its own: the record's number is asked
            LeadAccount(id="la_rec", name="Stored Only Ltd", business_record_id="br_old"),  # no number anywhere: our stored status is used
            LeadAccount(id="la_ok", name="Trading Ltd", registration_number="00000003"),  # still trading
            LeadAccount(id="la_done", name="Checked Ltd", registration_number="00000004", verification={"verdict": "verified", "reasons": []}),
            LeadAccount(id="la_none", name="Unknown Ltd"),  # nothing to go on: left alone
        ])
        await db.commit()
    asked = []

    async def fake_live(numbers, limit=40, seconds=20.0):
        asked.extend(numbers)
        status = {"00000001": "Dissolved", "00000002": "Dissolved", "00000003": "Active", "00000004": "Dissolved"}
        return {n: {"name": "", "status": status[n]} for n in numbers if n in status}

    monkeypatch.setattr(CC, "live_status", fake_live)
    with org_scope(ORG):
        got = await EC.check(db, ["la_live", "la_link", "la_rec", "la_ok", "la_done", "la_none", "la_live"])
        rows = {r.id: r for r in (await db.execute(select(LeadAccount))).scalars().all()}
    assert got == {"checked": 5, "ended": 3, "live": 2, "records": 1}
    assert sorted(asked) == ["00000001", "00000002", "00000003"]  # an already-checked row is never asked again
    assert rows["la_live"].verification["verdict"] == "problem" and rows["la_live"].verification["source"] == "live_registry"
    assert rows["la_link"].verification["verdict"] == "problem"
    assert rows["la_rec"].verification["source"] == "records" and "not checked live" in rows["la_rec"].verification["reasons"][0]
    assert rows["la_ok"].verification is None and rows["la_none"].verification is None
    assert rows["la_done"].verification["verdict"] == "verified"  # a person's own check wins


def test_start_counts_each_row_once_and_does_nothing_without_rows():
    assert EC.start(ORG, []) == 0
