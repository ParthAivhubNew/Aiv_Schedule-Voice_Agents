"""The same staff alert again, while the last one is unseen, updates that one instead of adding a row (plan 13). A restart used to add
an identical config-check alert (CFG-01) every time, until the banner said "36 alerts need a look" about one thing."""
import pytest

pytestmark = pytest.mark.db


async def test_a_repeated_alert_is_counted_not_added(db):
    from app.services import ai_errors

    for _ in range(3):
        await ai_errors.alert_staff("CFG-01", "block: stripe_test; warn: staff_email", org_id="platform")
    items = await ai_errors.alerts(db)
    assert len(items) == 1
    one = items[0]
    assert one["count"] == 3 and one["first_at"] <= one["at"] and not one["seen"]

    # Something different is its own row, on top.
    await ai_errors.alert_staff("CFG-01", "warn: staff_email", org_id="platform")
    db.expire_all()
    items = await ai_errors.alerts(db)
    assert [a["detail"] for a in items] == ["warn: staff_email", "block: stripe_test; warn: staff_email"]

    # A new reference is a new incident: never merged into the last one.
    await ai_errors.alert_staff("AI-99", "KeyError", ref="ERR-1", org_id="acme")
    await ai_errors.alert_staff("AI-99", "KeyError", ref="ERR-2", org_id="acme")
    db.expire_all()
    assert len([a for a in await ai_errors.alerts(db) if a["code"] == "AI-99"]) == 2

    # Once dismissed, the same alert again starts a fresh row.
    first = next(a for a in await ai_errors.alerts(db) if a["detail"].startswith("block"))
    await ai_errors.dismiss(db, first["id"])
    await db.commit()
    await ai_errors.alert_staff("CFG-01", "block: stripe_test; warn: staff_email", org_id="platform")
    db.expire_all()
    rows = [a for a in await ai_errors.alerts(db) if a["detail"].startswith("block")]
    assert len(rows) == 2 and rows[0]["id"] != first["id"] and not rows[0].get("count")


async def test_staff_get_one_digest_email_with_a_link_per_alert(db, monkeypatch):
    from app.config import settings
    from app.services import ai_errors

    sent = []

    async def capture(items):
        sent.append(items)

    monkeypatch.setattr(ai_errors, "_email_digest", capture)
    monkeypatch.setattr(settings, "PUBLIC_BASE_URL", "https://app.example.com")

    await ai_errors.alert_staff("CFG-01", "warn: staff_email", org_id="platform")
    await ai_errors.alert_staff("PRICE-01", "Used with no price: x", org_id="platform")
    await ai_errors.alert_staff("CRED-01", "credits do not add up", org_id="org_default")
    assert await ai_errors.send_digest() == 3
    assert len(sent) == 1 and {a["code"] for a in sent[0]} == {"CFG-01", "PRICE-01", "CRED-01"}

    # Within the hour nothing more is sent, and what was mailed is never mailed again.
    await ai_errors.alert_staff("SIGN-01", "40 new companies", org_id="platform")
    assert await ai_errors.send_digest() == 0
    assert await ai_errors.send_digest(force=True) == 1 and [a["code"] for a in sent[1]] == ["SIGN-01"]

    # An urgent alert does not wait for the hour.
    await ai_errors.alert_staff("AI-02", "401 invalid key", org_id="platform")
    assert await ai_errors.send_digest() == 1

    line = ai_errors._digest_line(sent[0][0], "https://app.example.com")
    assert 'href="https://app.example.com/admin/' in line and "Open issue page" in line
    assert ai_errors.alert_page("PRICE-01", "platform") == "balances"
    assert ai_errors.alert_page("CRED-01", "org_default") == "clients/org_default"
    assert ai_errors.alert_page("CFG-01", "platform") == "dashboard"
