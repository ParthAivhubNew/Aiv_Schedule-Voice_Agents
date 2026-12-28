"""A post goes out from the account picked on it, or the default one, and never from any other."""
from types import SimpleNamespace

import pytest

from app.services import social_publisher as P


def _acc(id, name, remote="", default=False, token="t", status="connected", platform="linkedin"):
    return SimpleNamespace(id=id, handle=name, label=name, account_id=remote, is_default=default, access_token=token,
                           status=status, platform=platform, extra={})


def _post(pick=None):
    return SimpleNamespace(channels=["linkedin"], channel_options={"_accounts": {"linkedin": pick}} if pick else {},
                           copy="Hello", title="T", hook="", hashtags=[], image_url=None, media=[], first_comment="", alt_text="",
                           adapt_per_channel=False)


MAIN = _acc("a1", "Main", "r1", default=True)
OTHER = _acc("a2", "Other", "r2")


async def _send(monkeypatch, post, accounts):
    sent = []

    async def fake(acc, text, **k):
        sent.append(acc.id)
        return {"ok": True, "platform": "linkedin"}

    async def allowed(_):
        return ""

    monkeypatch.setattr(P, "publish_to_account", fake)
    monkeypatch.setattr("app.services.social_rules.network_refusal", allowed)
    return sent, await P.publish_post_to_accounts(post, accounts)


async def test_the_picked_account_wins_over_the_default(monkeypatch):
    sent, _ = await _send(monkeypatch, _post({"id": "a2", "remote": "r2", "name": "Other"}), [MAIN, OTHER])
    assert sent == ["a2"]
    sent, _ = await _send(monkeypatch, _post(), [OTHER, MAIN])
    assert sent == ["a1"]


async def test_a_picked_account_that_is_gone_sends_nothing(monkeypatch):
    sent, out = await _send(monkeypatch, _post({"id": "a9", "remote": "r9", "name": "Gone"}), [MAIN, OTHER])
    assert sent == [] and out["ok"] is False
    assert "Gone" in out["results"][0]["error"] and out["results"][0]["kind"] == "login"


async def test_the_same_account_connected_again_is_still_found(monkeypatch):
    sent, _ = await _send(monkeypatch, _post({"id": "old", "remote": "r2", "name": "Other"}), [MAIN, OTHER])
    assert sent == ["a2"]


@pytest.mark.parametrize("accounts", [
    [_acc("a1", "Main", default=True, token="", status="expired"), OTHER],
    [_acc("a1", "Main"), OTHER],
    [],
])
async def test_no_clear_account_sends_nothing(monkeypatch, accounts):
    sent, out = await _send(monkeypatch, _post(), accounts)
    assert sent == [] and out["ok"] is False


async def test_the_only_account_is_used_without_a_default(monkeypatch):
    sent, _ = await _send(monkeypatch, _post(), [OTHER])
    assert sent == ["a2"]


async def _seed(db, **post):
    from app.models.models import SocialAccount, SocialPost

    for a in (MAIN, OTHER):
        db.add(SocialAccount(id=a.id, platform="linkedin", handle=a.handle, label=a.label, account_id=a.account_id,
                             access_token="t", is_default=a.is_default, status="connected", extra={}))
    db.add(SocialPost(**{"id": "v2_p", "title": "T", "copy": "Hello", "channels": ["linkedin"], "status": "approved", **post}))
    await db.commit()


@pytest.mark.db
async def test_picking_an_account_after_approval_needs_approval_again(client, db):
    await _seed(db)
    res = await client.patch("/api/scheduler/posts/v2_p", json={"channelOptions": {"_accounts": {"linkedin": {"id": "a2"}}}})
    assert res.status_code == 200, res.text
    post = res.json()["post"]
    assert post["status"] == "awaiting_approval"
    assert post["channelOptions"]["_accounts"]["linkedin"] == {"id": "a2", "remote": "r2", "name": "Other"}
    bad = await client.patch("/api/scheduler/posts/v2_p", json={"channelOptions": {"_accounts": {"linkedin": {"id": "nope"}}}})
    assert bad.status_code == 400


@pytest.mark.db
async def test_editing_a_schedule_keeps_a_post_whose_account_was_picked(client, db):
    from datetime import date, timedelta

    from sqlalchemy import select

    from app.models.models import SocialPost

    await _seed(db)
    body = {"name": "Tips", "plan": "Tips", "channels": ["linkedin"], "pattern": "daily", "time": "09:00",
            "startDate": (date.today() + timedelta(days=2)).isoformat()}
    sched = (await client.post("/api/scheduler/schedules", json=body)).json()["schedule"]
    pid = (await db.execute(select(SocialPost.id).where(SocialPost.schedule_id == sched["id"]).order_by(SocialPost.occurrence))).scalars().first()
    res = await client.patch(f"/api/scheduler/posts/{pid}", json={"channelOptions": {"_accounts": {"linkedin": {"id": "a2"}}}})
    assert res.status_code == 200, res.text
    edited = await client.put(f"/api/scheduler/schedules/{sched['id']}", json={**body, "time": "10:00"})
    assert edited.json()["replaced"] > 0
    db.expire_all()
    kept = await db.get(SocialPost, pid)
    assert kept is not None and P.chosen_account(kept, "linkedin")["id"] == "a2"


@pytest.mark.db
async def test_a_new_default_leaves_approved_posts_where_they_were_approved_for(client, db):
    from sqlalchemy import select

    from app.models.models import SocialAccount, SocialPost

    await _seed(db)
    res = await client.post("/api/scheduler/accounts/a2/default")
    assert res.json() == {"status": "ok", "keptPosts": 1, "keptOn": "Main"}
    db.expire_all()
    rows = (await db.execute(select(SocialAccount.id).where(SocialAccount.is_default.is_(True)))).scalars().all()
    assert rows == ["a2"]
    post = (await db.execute(select(SocialPost))).scalars().one()
    assert post.status == "approved" and post.channel_options["_accounts"]["linkedin"]["id"] == "a1"


@pytest.mark.db
async def test_disconnecting_the_default_does_not_move_its_approved_posts(client, db):
    from sqlalchemy import select

    from app.models.models import SocialAccount, SocialPost

    await _seed(db)
    assert (await client.delete("/api/scheduler/accounts/a1")).json()["keptPosts"] == 1
    db.expire_all()
    left = (await db.execute(select(SocialAccount))).scalars().one()
    post = (await db.execute(select(SocialPost))).scalars().one()
    assert left.id == "a2" and left.is_default
    assert P.account_for_post(post, [left], "linkedin")[0] is None


@pytest.mark.db
async def test_two_accounts_with_one_name_stay_two_accounts(db, monkeypatch):
    from sqlalchemy import select

    from app.models.models import SocialAccount
    from app.services import social_oauth as O

    async def ok(_):
        return {"ok": True}

    monkeypatch.setattr(O, "test_account", ok)
    for remote in ("r1", "r2"):
        await O.upsert_oauth_account(db, {"ok": True, "platform": "linkedin", "access_token": remote, "account_id": remote, "handle": "Sam Lee"})
        await db.commit()
    rows = (await db.execute(select(SocialAccount).order_by(SocialAccount.account_id))).scalars().all()
    assert [(r.account_id, r.is_default) for r in rows] == [("r1", True), ("r2", False)]
