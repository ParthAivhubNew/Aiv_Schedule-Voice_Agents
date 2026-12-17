"""Sign in with LinkedIn: only an existing account whose email LinkedIn has verified, only with this browser's own nonce, never a new company."""
import httpx
import pytest

from app.api import linkedin_signin as LS


def test_the_state_needs_this_browsers_nonce_and_expires():
    s = LS.make_state("abc", now=1000)
    assert LS.state_ok(s, "abc", now=1100)
    assert not LS.state_ok(s, "other", now=1100)
    assert not LS.state_ok(s, "abc", now=1000 + LS.STATE_TTL + 1)
    assert not LS.state_ok(s.replace("abc", "abd"), "abd", now=1100)


def _http():
    from app.main import app

    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


@pytest.mark.db
async def test_a_verified_linkedin_email_signs_in_its_account_and_nothing_else_does(db, client, monkeypatch):
    from sqlalchemy import select

    from app.models.models import Operator

    op = (await db.execute(select(Operator).limit(1))).scalars().first()
    if not op.email:
        op.email = "owner.linkedin@example.test"
        await db.commit()
    who = {"email": op.email.upper(), "email_verified": True}

    async def identity(code):
        return dict(who)

    monkeypatch.setattr(LS, "_linkedin_identity", identity)
    state = LS.make_state("n1")
    async with _http() as c:
        bad = await c.get("/api/auth/linkedin/callback", params={"code": "x", "state": state}, cookies={LS.NONCE_COOKIE: "n2"})
        good = await c.get("/api/auth/linkedin/callback", params={"code": "x", "state": state}, cookies={LS.NONCE_COOKIE: "n1"})
        who.update(email_verified=False)
        unverified = await c.get("/api/auth/linkedin/callback", params={"code": "x", "state": state}, cookies={LS.NONCE_COOKIE: "n1"})
        who.update(email="nobody@nowhere.test", email_verified=True)
        stranger = await c.get("/api/auth/linkedin/callback", params={"code": "x", "state": state}, cookies={LS.NONCE_COOKIE: "n1"})
    assert bad.status_code == 307 and "signin=linkedin_failed" in bad.headers["location"]
    assert good.status_code == 307 and "signin=" not in good.headers["location"] and "outreach_rt=" in good.headers.get("set-cookie", "")
    assert "signin=linkedin_unverified" in unverified.headers["location"]
    assert "signin=linkedin_no_account" in stranger.headers["location"]
    assert len((await db.execute(select(Operator))).scalars().all()) >= 1


async def test_linkedin_sign_in_is_off_wherever_the_company_switched_google_off(monkeypatch):
    from types import SimpleNamespace

    from app.api.auth import signin_refusal
    from app.services import tenant_policy as TP

    op = SimpleNamespace(id="op_x", org_id="org_default")
    rules = {"password": True, "google": False, "microsoft": True}

    async def effective(db_, org_id=None):
        return SimpleNamespace(data={"signin": dict(rules)})

    monkeypatch.setattr(TP, "effective", effective)
    assert "LinkedIn" in await signin_refusal(None, op, "linkedin")
    rules["google"] = True
    assert await signin_refusal(None, op, "linkedin") == ""
