"""Any post can be planned and saved without an account; approving or publishing one needs an account to send it from."""
import io
import json
import time
from datetime import datetime, timedelta

import pytest
from sqlalchemy.future import select

from app.api import scheduler as S


def _plan(*channels):
    return {"channels": list(channels), "deleteIds": [], "posts": [{"id": f"v2_{c}", "existing": False, "channel": c, "headline": "H"} for c in channels]}


def test_posts_for_networks_that_are_not_connected_are_taken_out():
    plan = _plan("linkedin", "facebook", "instagram", "facebook")
    assert S._drop_unconnected(plan, {"linkedin"}) == ["Facebook", "Instagram"]
    assert [p["channel"] for p in plan["posts"]] == ["linkedin"] and plan["channels"] == ["linkedin"]
    untouched = _plan("facebook")
    assert S._drop_unconnected(untouched, None) == [] and len(untouched["posts"]) == 1  # test mode


def test_a_post_on_the_calendar_keeps_its_other_changes():
    plan = {"channels": [], "deleteIds": [], "posts": [
        {"id": "a", "existing": True, "channel": "facebook", "time": "10:00"}, {"id": "b", "existing": True, "channel": "facebook"},
        {"id": "c", "existing": True, "headline": "New"}]}
    assert S._drop_unconnected(plan, {"x"}) == ["Facebook"]
    assert plan["posts"] == [{"id": "a", "existing": True, "time": "10:00"}, {"id": "c", "existing": True, "headline": "New"}]


def test_the_reason_reads_well():
    assert S._not_connected_text(["Facebook", "Instagram", "X"], {"linkedin"}, True).startswith("Facebook, Instagram and X are not connected, so I left them out.")
    assert S._not_connected_text(["Facebook"], {"linkedin"}, False).startswith("Facebook is not connected, so I made no posts.")
    assert S._not_connected_text(["LinkedIn"], set(), False).startswith("No social account is connected yet")


@pytest.mark.db
async def test_the_chat_plans_drafts_for_accounts_not_connected_yet(client, db, monkeypatch):
    from app.models.models import SocialAccount
    from app.services import llm_gateway

    block = {"posts": [{"date": "2030-01-10", "channel": c, "headline": "Same"} for c in ("linkedin", "facebook", "instagram")]}
    seen = {}

    async def fake(**kw):
        seen["prompt"] = kw["system_prompt"]
        return {"success": True, "reply": "Planned.\n```plan\n" + json.dumps(block) + "\n```"}

    async def ai(*_a, **_k):
        return {"error": "", "api_key": "k", "provider": "openai", "model": "m", "base_url": ""}

    monkeypatch.setattr(llm_gateway, "call_open_chat_llm", fake)
    monkeypatch.setattr(S, "_resolve_text_ai", ai)
    ask = {"text": "Post this on Facebook, LinkedIn and Instagram"}

    none = (await client.post("/api/scheduler/chat-plan", json=ask)).json()
    assert [p["channel"] for p in none["posts"]] == ["linkedin", "facebook", "instagram"]
    assert "saved as drafts and nothing goes out" in none["reply"] and "made no posts" not in none["reply"]
    assert "Connected networks: none" in seen["prompt"] and 'or says "my connected networks", plan for linkedin' in seen["prompt"]
    api = (await client.post("/api/scheduler/chat-plan", json={**ask, "connectedOnly": True})).json()
    assert api["posts"] == [] and "No social account is connected yet, so I made no posts" in api["reply"]

    db.add(SocialAccount(id="acc_li", platform="linkedin", status="connected", access_token="t"))
    db.add(SocialAccount(id="acc_fb", platform="facebook", status="expired", access_token="t"))
    await db.commit()
    res = (await client.post("/api/scheduler/chat-plan", json=ask)).json()
    assert len(res["posts"]) == 3 and not res["leftOut"]
    assert "Facebook and Instagram are not connected, so posts for them are saved as drafts" in res["reply"] and res["needsAccount"]
    assert "Connected networks: linkedin" in seen["prompt"]


def _day(n):
    return (datetime.utcnow() + timedelta(days=n)).date().isoformat()


async def _login(db, platform, status="connected"):
    from app.models.models import SocialAccount

    acc = SocialAccount(id=f"acc_{platform}", platform=platform, status=status, access_token="t")
    db.add(acc)
    await db.commit()
    return acc


async def _status(db, post_id):
    from app.models.models import SocialPost

    db.expire_all()
    return (await db.execute(select(SocialPost.status).where(SocialPost.id == post_id))).scalar()


@pytest.mark.db
async def test_a_post_is_saved_without_an_account_but_not_approved_or_published(client, db):
    body = {"id": "v2_a", "title": "T", "copy": "C", "date": _day(5), "time": "09:00", "channels": ["facebook"]}
    assert (await client.post("/api/scheduler/posts/create", json=body)).status_code == 200
    assert (await client.patch("/api/scheduler/posts/v2_a", json={"copy": "New", "channel": "x"})).status_code == 200
    refused = await client.post("/api/scheduler/posts/create", json={**body, "status": "approved"})
    assert refused.status_code == 400 and refused.json()["detail"] == "Facebook is not connected. Connect it under Accounts first."
    assert (await client.post("/api/scheduler/posts/create", json={**body, "id": "v2_n", "status": "approved"})).status_code == 400
    assert (await client.post("/api/scheduler/posts/v2_a/publish", json={})).status_code == 400
    assert (await client.post("/api/scheduler/posts/v2_b/publish", json={"copy": "C", "channels": ["facebook"]})).status_code == 400
    assert await _status(db, "v2_a") == "awaiting_approval" and await _status(db, "v2_b") is None and await _status(db, "v2_n") is None

    await _login(db, "facebook")
    assert (await client.post("/api/scheduler/posts/create", json={**body, "copy": "New", "status": "approved"})).status_code == 200
    assert await _status(db, "v2_a") == "approved"


@pytest.mark.db
async def test_approvers_are_asked_once_an_account_is_connected(client, db, monkeypatch):
    from app.models.models import SocialEmail
    from app.services import approval_mail

    sent = []

    async def send(_db, to, subject, html_body, _text):
        sent.append(html_body)
        return {"ok": True}

    monkeypatch.setattr(approval_mail, "_send", send)
    await client.put("/api/profile/org", json={"timezone": "UTC", "approverEmails": ["boss@example.com"]})
    await client.post("/api/scheduler/posts/create", json={"id": "v2_a", "title": "T", "copy": "C", "date": _day(5), "time": "09:00", "channels": ["facebook"]})
    now, due = time.time() * 1000, lambda p: S._due_ms(p, "UTC")
    assert await approval_mail.request_approvals(db, now, due, "http://test", force=True) == 0 and not sent

    acc = await _login(db, "facebook")
    assert await approval_mail.request_approvals(db, now, due, "http://test", force=True) == 1 and len(sent) == 1
    token = __import__("re").search(r"review\?t=([^\"&]+)", sent[0]).group(1)
    await db.delete(acc)
    await db.commit()
    assert "Facebook is not connected" in await approval_mail.review_action(db, token, "approve", "v2_a", "")
    assert await _status(db, "v2_a") == "awaiting_approval"
    await _login(db, "facebook")
    assert await approval_mail.review_action(db, token, "approve", "v2_a", "") == "Approved 1 post."
    assert (await db.execute(select(SocialEmail))).scalars().first()


@pytest.mark.db
async def test_a_draft_past_its_time_is_not_blamed_on_the_approvers(client, db):
    from app.models.models import Notification, SocialPost

    db.add(SocialPost(id="v2_old", title="Old", copy="C", channels=["facebook"], status="awaiting_approval", time="09:00",
                      due_at_ms=time.time() * 1000 - 3_600_000, slot_date_ms=time.time() * 1000 - 3_600_000))
    await db.commit()
    res = await S.run_publish_due(db)
    assert res["missed"] == ["v2_old"] and res["published"] == res["failed"] == []
    texts = " ".join(n.text for n in (await db.execute(select(Notification))).scalars().all())
    assert "because no account is connected for it" in texts and "nobody approved" not in texts


@pytest.mark.db
async def test_test_mode_needs_no_login(client):
    from app.database import AsyncSessionLocal
    from app.services import social_test_mode

    async with AsyncSessionLocal() as s:
        await social_test_mode.put(s, on=True)
    res = await client.post("/api/scheduler/posts/create", json={"id": "v2_t", "title": "T", "copy": "C", "channels": ["facebook"], "date": _day(5), "time": "09:00"})
    assert res.status_code == 200


@pytest.mark.db
async def test_a_schedule_skips_a_login_that_ended_and_drafts_for_one_never_connected(client, db):
    from app.models.models import SocialPost
    from app.services import schedule_engine

    await client.put("/api/profile/org", json={"timezone": "UTC"})
    await _login(db, "linkedin")
    face = await _login(db, "facebook", "expired")
    body = {"name": "Tips", "plan": "Tips", "channels": ["linkedin", "facebook"], "pattern": "daily", "startDate": _day(1), "endDate": _day(2), "time": "09:00"}
    refused = await client.post("/api/scheduler/schedules", json=body)
    assert refused.status_code == 400 and refused.json()["detail"].startswith("Facebook is not connected.")

    face.status = "connected"
    await db.commit()
    made = await client.post("/api/scheduler/schedules", json=body)
    assert made.json()["schedule"]["posts"] == 4
    face.status = "expired"
    await db.commit()
    changed = await client.put(f"/api/scheduler/schedules/{made.json()['schedule']['id']}", json={**body, "time": "10:00"})  # keeps the network it had
    assert changed.status_code == 200, changed.text
    await schedule_engine.tick(db, time.time() * 1000, "http://test")
    db.expire_all()
    assert [p.channels for p in (await db.execute(select(SocialPost))).scalars().all()] == [["linkedin"], ["linkedin"]]

    never = await client.post("/api/scheduler/schedules", json={**body, "name": "Ideas", "channels": ["instagram"]})
    assert never.json()["schedule"]["posts"] == 2  # never connected: kept as drafts


@pytest.mark.db
async def test_import_keeps_rows_for_networks_that_are_not_connected_as_drafts(client, db):
    from app.models.models import SocialPost

    await _login(db, "linkedin")
    csv = f"date,time,channels,text\n{_day(9)},10:00,linkedin,Hello\n{_day(9)},11:00,\"linkedin, facebook\",Hello again\n"
    body = (await client.post("/api/scheduler/import/check", files={"file": ("p.csv", io.BytesIO(csv.encode()), "text/csv")})).json()
    assert body["summary"]["ready"] == 2 and any("No Facebook account is connected" in n for n in body["rows"][1]["notes"])
    out = (await client.post("/api/scheduler/import/commit", json={"rows": body["rows"], "approve": True})).json()
    assert out["created"] == 3 and out["drafts"] == 1 and not out["failed"]
    rows = (await db.execute(select(SocialPost.channels, SocialPost.status))).all()
    assert sorted((c[0], st) for c, st in rows) == [("facebook", "awaiting_approval"), ("linkedin", "approved"), ("linkedin", "approved")]
