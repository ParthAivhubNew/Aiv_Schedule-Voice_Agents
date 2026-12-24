"""No post is made for a network with no connected account, wherever it comes from."""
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
async def test_the_chat_plans_only_for_connected_accounts(client, db, monkeypatch):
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
    assert none["posts"] == [] and "No social account is connected yet" in none["reply"]

    db.add(SocialAccount(id="acc_li", platform="linkedin", status="connected", access_token="t"))
    db.add(SocialAccount(id="acc_fb", platform="facebook", status="expired", access_token="t"))
    await db.commit()
    res = (await client.post("/api/scheduler/chat-plan", json=ask)).json()
    assert [p["channel"] for p in res["posts"]] == ["linkedin"]
    assert "Facebook and Instagram are not connected, so I left them out." in res["reply"] and res["leftOut"]
    assert "Connected networks: linkedin" in seen["prompt"]


def _day(n):
    return (datetime.utcnow() + timedelta(days=n)).date().isoformat()


async def _login(db, platform, status="connected"):
    from app.models.models import SocialAccount

    acc = SocialAccount(id=f"acc_{platform}", platform=platform, status=status, access_token="t")
    db.add(acc)
    await db.commit()
    return acc


@pytest.mark.db
async def test_a_post_cannot_be_saved_or_moved_to_a_network_that_is_not_connected(client, db):
    from app.models.models import SocialPost

    acc = await _login(db, "linkedin")
    body = {"id": "v2_a", "title": "T", "copy": "C", "date": _day(5), "time": "09:00"}
    refused = await client.post("/api/scheduler/posts/create", json={**body, "channels": ["facebook"]})
    assert refused.status_code == 400 and refused.json()["detail"] == "Facebook is not connected. Connect it under Accounts first."
    assert (await client.post("/api/scheduler/posts/v2_b/publish", json={"copy": "C", "channels": ["facebook"]})).status_code == 400
    assert (await db.execute(select(SocialPost))).scalars().all() == []

    assert (await client.post("/api/scheduler/posts/create", json={**body, "channels": ["linkedin"]})).status_code == 200
    assert (await client.patch("/api/scheduler/posts/v2_a", json={"channel": "facebook"})).status_code == 400
    acc.status = "expired"  # a post made before the login ended can still be edited
    await db.commit()
    assert (await client.patch("/api/scheduler/posts/v2_a", json={"copy": "New"})).status_code == 200
    assert (await client.post("/api/scheduler/posts/create", json={**body, "channels": ["linkedin"], "copy": "Newer"})).status_code == 200


@pytest.mark.db
async def test_test_mode_needs_no_login(client):
    from app.database import AsyncSessionLocal
    from app.services import social_test_mode

    async with AsyncSessionLocal() as s:
        await social_test_mode.put(s, on=True)
    res = await client.post("/api/scheduler/posts/create", json={"id": "v2_t", "title": "T", "copy": "C", "channels": ["facebook"], "date": _day(5), "time": "09:00"})
    assert res.status_code == 200


@pytest.mark.db
async def test_a_schedule_makes_posts_for_connected_networks_only(client, db):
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


@pytest.mark.db
async def test_import_leaves_out_rows_for_networks_that_are_not_connected(client, db):
    await _login(db, "linkedin")
    csv = f"date,time,channels,text\n{_day(9)},10:00,linkedin,Hello\n{_day(9)},11:00,\"linkedin, facebook\",Hello again\n"
    body = (await client.post("/api/scheduler/import/check", files={"file": ("p.csv", io.BytesIO(csv.encode()), "text/csv")})).json()
    assert body["summary"]["ready"] == 1 and body["rows"][1]["issues"] == ["Facebook is not connected. Connect it under Accounts first."]
    out = (await client.post("/api/scheduler/import/commit", json={"rows": body["rows"]})).json()
    assert out["created"] == 1 and out["failed"][0]["row"] == 3
