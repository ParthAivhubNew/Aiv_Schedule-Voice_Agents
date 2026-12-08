"""One price table, fractional credits and the reconciliation (error 45)."""
import pytest

pytestmark = pytest.mark.db


async def test_charges_are_exact_not_rounded_up(db):
    from app.services import credits as K

    await K.add_credits(db, "leadgen", 20, source="grant", note="Test")
    await K.set_org_settings(db, {"enforce": True})
    assert await K.charge(db, "lead_tps_check", 4 / 5, "tps:a", "TPS/CTPS check: 4 numbers") == 1.6  # 2 credits per 5 numbers, 4 numbers
    assert await K.charge(db, "check_email", 1, "mail:a", "Contact email check") == 2.5
    await db.commit()
    assert await K.wallet_balance(db, "leadgen") == 15.9  # 20 - 1.6 - 2.5


async def test_the_ledger_adds_up_to_the_balance(db):
    from app.services import credits as K

    await K.add_credits(db, "leadgen", 550, source="grant", note="Test")
    await K.set_org_settings(db, {"enforce": True})
    await K.charge(db, "check_email", 2, "mail:b", "Contact email check")
    await K.charge(db, "lead_tps_check", 0.8, "tps:b", "TPS/CTPS check")
    await K.remove_credits(db, "leadgen", 3, note="Adjustment")
    await db.commit()
    row = (await K.reconcile(db, "leadgen"))[0]
    assert row["added"] == 550 and row["used"] == 6.6 and row["adjusted"] == -3
    assert row["ledger_net"] == 540.4 == row["in_batches"] and row["balance"] == 540.4
    assert row["difference"] == 0 and row["ok"]


async def test_credits_that_do_not_add_up_are_reported(db):
    from app.models.models import CreditGrant
    from app.services import credits as K

    await K.add_credits(db, "leadgen", 100, source="grant", note="Test")
    await db.commit()
    grant = (await db.execute(__import__("sqlalchemy").select(CreditGrant))).scalars().first()
    grant.remaining = 89  # 11 credits gone with no line in the ledger
    await db.commit()
    row = (await K.reconcile(db, "leadgen"))[0]
    assert row["ok"] is False and row["difference"] == 11


async def test_ledger_lines_are_named_as_the_price_list_names_them(db):
    from app.services import credits as K

    await K.add_credits(db, "leadgen", 10, source="grant", note="Test")
    await K.charge(db, "check_email", 1, "mail:c", "x")
    await db.commit()
    card = await K.rates(db)
    month = (await K.usage_month(db, __import__("datetime").datetime.utcnow().strftime("%Y-%m")))
    assert month["items"][0]["label"] == card["check_email"]["label"] and month["totals"]["used"] == 2.5
