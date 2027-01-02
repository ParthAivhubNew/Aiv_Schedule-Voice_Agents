"""One credits ledger: a versioned price list, a charge key so a retry never charges twice, lines that carry their own price, and the nightly check."""
from datetime import datetime, timedelta

import pytest
from sqlalchemy import select, text

from app.models.models import CreditBalanceDay, CreditEntry, PriceList
from app.services import credits as K

pytestmark = pytest.mark.db

TODAY = datetime.utcnow().replace(hour=12, minute=0, second=0, microsecond=0)
YESTERDAY_AT = TODAY - timedelta(days=1)
YESTERDAY = YESTERDAY_AT.strftime("%Y-%m-%d")


async def fund(db, amount=100):
    await K.add_credits(db, "leadgen", amount, source="grant", note="Test")
    await K.add_credits(db, "scheduler", 50, source="grant", note="Test")
    await K.set_org_settings(db, {"enforce": True})
    await db.commit()


async def lines(db):
    return (await db.execute(select(CreditEntry).where(CreditEntry.kind == "usage"))).scalars().all()


async def test_a_retried_charge_with_the_same_key_charges_once(db):
    await fund(db)
    assert await K.charge(db, "check_email", 1, "mail:x", "Email check", idem="mail:x:check_email") == 5
    assert await K.charge(db, "check_email", 1, "mail:x", "Email check", idem="mail:x:check_email") == 0  # the retry
    await db.commit()
    assert len(await lines(db)) == 1 and await K.wallet_balance(db, "leadgen") == 95  # nothing was taken from the batch the second time
    assert (await K.reconcile(db, "leadgen"))[0]["ok"]


async def test_a_call_that_runs_longer_tops_up_and_a_retry_of_either_does_not(db):
    await K.add_credits(db, "voice", 100, source="grant", note="Test")
    await db.commit()
    assert await K.charge(db, "voice_minute", 3, "call:a", "Call", idem="call:a:upto:3") == 3
    assert await K.charge(db, "voice_minute", 2, "call:a", "Call", idem="call:a:upto:5") == 2  # the call ran two minutes longer
    assert await K.charge(db, "voice_minute", 2, "call:a", "Call", idem="call:a:upto:5") == 0  # a retry of the top-up
    await db.commit()
    assert await K.wallet_balance(db, "voice") == 95
    assert sum(l.quantity for l in await lines(db)) == 5


async def test_confirm_charges_a_held_job_once_at_the_price_it_was_held(db):
    await fund(db)
    await K.set_rates(db, {"ai_post": 2})  # version 1
    ok, _why = await K.hold(db, [{"ref": "gen:1", "item": "ai_post", "quantity": 1}])
    assert ok
    await K.set_rates(db, {"ai_post": 9})  # version 2, while the job runs
    assert await K.confirm(db, "gen:1", "ai_post", 1) == 2
    assert await K.confirm(db, "gen:1", "ai_post", 1) == 0
    await db.commit()
    (line,) = await lines(db)
    assert (line.unit_price, line.price_version, line.idem_key) == (2, 1, "gen:1:ai_post")


async def test_a_new_price_is_a_new_version_and_old_lines_keep_theirs(db):
    await fund(db)
    await K.set_rates(db, {"ai_post": 2})
    await K.charge(db, "ai_post", 1, "gen:a", "Post")
    await K.set_rates(db, {"ai_post": 3}, by="Staff")
    await K.set_rates(db, {"ai_post": 3})  # unchanged: no new version
    await K.charge(db, "ai_post", 1, "gen:b", "Post")
    await db.commit()
    rows = (await db.execute(select(PriceList.version, PriceList.credits).where(PriceList.item == "ai_post").order_by(PriceList.version))).all()
    assert [(v, float(c)) for v, c in rows] == [(1, 2.0), (2, 3.0)]
    old, new = sorted(await lines(db), key=lambda l: l.ref)
    assert (old.unit_price, old.price_version, old.amount) == (2, 1, -2) and (new.unit_price, new.price_version, new.amount) == (3, 2, -3)
    assert (await K.rates(db, at=datetime.utcnow() - timedelta(days=1)))["ai_post"]["version"] is None  # before the list existed: the standard price


async def test_the_nightly_check_passes_and_is_kept_for_every_day(db):
    await fund(db)
    await K.charge(db, "check_email", 2, "mail:n", "Email check")
    await db.commit()
    assert await K.nightly_check(db, TODAY) == []
    await db.commit()
    rows = (await db.execute(select(CreditBalanceDay).where(CreditBalanceDay.day == YESTERDAY))).scalars().all()
    assert {r.wallet for r in rows} == set(K.WALLETS) and all(r.ok for r in rows)
    assert await K.nightly_check(db, TODAY) == []  # already checked: nothing more to do
    status = await K.nightly_status(db)
    assert status["days_failed"] == 0 and status["latest"]["leadgen"]["ok"]


async def test_a_ledger_line_changed_after_the_check_is_caught_the_next_night(db):
    await fund(db, 100)
    await K.charge(db, "check_email", 2, "mail:t", "Email check")  # today: 5 credits
    await db.commit()
    await db.execute(text("UPDATE credit_ledger SET created_at = :d"), {"d": YESTERDAY_AT})
    await db.commit()
    assert await K.nightly_check(db, TODAY) == []  # closing 95
    await db.commit()
    await db.execute(text("UPDATE credit_ledger SET amount = -1 WHERE kind = 'usage'"))  # someone edits the past
    await db.commit()
    failed = await K.nightly_check(db, TODAY + timedelta(days=1))
    assert failed and any("changed or removed" in p or "disagree" in p for f in failed for p in f["problems"])


async def test_a_usage_line_that_does_not_match_its_price_fails_the_check(db):
    await fund(db)
    await K.set_rates(db, {"check_email": 2.5})
    await K.charge(db, "check_email", 2, "mail:p", "Email check")
    await db.commit()
    await db.execute(text("UPDATE credit_ledger SET created_at = :d, unit_price = 9 WHERE kind = 'usage'"), {"d": YESTERDAY_AT})
    await db.commit()
    failed = await K.nightly_check(db, TODAY)
    assert any("do not match the price list" in p for f in failed for p in f["problems"])


async def own_model_post(db, monkeypatch):
    async def yes():
        return True

    await fund(db)
    await K.set_rates(db, {"ai_post": 2, "ai_image": 1})
    monkeypatch.setattr(K, "using_own_model", yes)
    for item in ("ai_post", "ai_image"):
        assert (await K.hold(db, [{"ref": f"gen:{item}", "item": item, "quantity": 1}]))[0]
        assert await K.confirm(db, f"gen:{item}", item, 1) == 0.3
    await db.commit()
    await db.execute(text("UPDATE credit_ledger SET created_at = :d"), {"d": YESTERDAY_AT})
    await db.commit()


async def test_work_on_the_companys_own_ai_model_passes_the_check(db, monkeypatch):
    await own_model_post(db, monkeypatch)
    assert await K.nightly_check(db, TODAY) == []


async def test_any_other_price_on_those_items_still_fails(db, monkeypatch):
    await own_model_post(db, monkeypatch)
    await db.execute(text("UPDATE credit_ledger SET unit_price = 0.7, amount = -0.7 WHERE item = 'ai_post'"))
    await db.commit()
    assert any(K.PRICE_MISMATCH in p for f in await K.nightly_check(db, TODAY) for p in f["problems"])


async def test_a_day_failed_only_on_prices_is_judged_again_the_next_night(db, monkeypatch):
    await own_model_post(db, monkeypatch)
    assert await K.nightly_check(db, TODAY) == []
    await db.execute(text("UPDATE credit_balance_day SET ok = false, problems = '[\"8 usage line(s) do not match the price list: cr_1\"]' WHERE wallet = 'scheduler'"))
    await db.commit()
    assert (await K.nightly_status(db))["days_failed"] == 1
    assert await K.nightly_check(db, TODAY + timedelta(days=1)) == []
    await db.commit()
    assert (await K.nightly_status(db))["days_failed"] == 0


async def test_saving_the_price_list_keeps_a_part_credit_price(db, monkeypatch):
    assert (await K.set_rates(db, {"ai_own_model": 0.3}))["ai_own_model"]["credits"] == 0.3
    await own_model_post(db, monkeypatch)
    assert await K.nightly_check(db, TODAY) == []


async def test_own_model_work_charged_at_the_old_rounded_fee_still_passes(db, monkeypatch):
    await own_model_post(db, monkeypatch)
    await db.execute(text("UPDATE credit_ledger SET unit_price = 0.5, amount = -0.5 WHERE kind = 'usage'"))
    await db.execute(text("UPDATE credit_grants SET remaining = remaining - 0.4 WHERE wallet = 'scheduler'"))
    await db.commit()
    assert await K.nightly_check(db, TODAY) == []
