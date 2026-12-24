"""End-to-end flows against PostgreSQL: versions, approval, publishing, schedules, voices."""
import time
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy.future import select

pytestmark = [pytest.mark.db, pytest.mark.usefixtures("every_network_connected")]


def _today():
    """"Today" as the server sees it once a test sets the org's timezone to UTC — not the test
    machine's own local date, which drifts a day ahead of UTC for hours at a time outside UTC."""
    return datetime.now(timezone.utc).date()


@pytest.fixture
def sent_mail(monkeypatch):
    """Capture outgoing email instead of sending it."""
    from app.services import approval_mail

    box = []

    async def fake_send(db, to, subject, html_body, text_body):
        box.append({"to": to, "subject": subject, "text": text_body})
        return {"ok": True, "from": "scheduler@test"}

    monkeypatch.setattr(approval_mail, "_send", fake_send)
    return box


async def _post(client, pid, **kw):
    body = {"id": pid, "title": "T " + pid, "copy": "Copy " + pid, "channels": ["linkedin"],
            "status": "awaiting_approval", "date": "2030-01-10", "time": "09:00", **kw}
    res = await client.post("/api/scheduler/posts/create", json=body)
    assert res.status_code == 200, res.text
    return res.json()["post"]


# ── Manual edits and versions ───────────────────────────────────────────────

async def test_hand_edits_keep_versions_and_undo(client):
    await _post(client, "v2_e1")
    r = await client.patch("/api/scheduler/posts/v2_e1", json={"copy": "Mine"})
    assert r.json()["post"]["editedByUser"] is True
    for i in range(12):
        await client.patch("/api/scheduler/posts/v2_e1", json={"copy": f"edit {i}"})
    versions = (await client.get("/api/scheduler/posts/v2_e1/versions")).json()["versions"]
    assert len(versions) == 10 and versions[0]["copy"] == "edit 11"
    r = await client.post(f"/api/scheduler/posts/v2_e1/versions/{versions[3]['id']}/restore")
    assert r.json()["post"]["copy"] == versions[3]["copy"]
    assert (await client.patch("/api/scheduler/posts/v2_e1", json={"title": " "})).status_code == 400
    assert (await client.patch("/api/scheduler/posts/v2_e1", json={"time": "25:00", "date": "2030-01-10"})).status_code == 400


async def test_live_posts_cannot_be_edited(client, db):
    from app.models.models import SocialPost

    await _post(client, "v2_live")
    post = (await db.execute(select(SocialPost).where(SocialPost.id == "v2_live"))).scalars().first()
    post.status = "published"
    await db.commit()
    assert (await client.patch("/api/scheduler/posts/v2_live", json={"copy": "x"})).status_code == 409


# ── Approval ────────────────────────────────────────────────────────────────

async def test_mail_links_open_for_a_company_that_is_not_the_default_one(anon, db):
    from app.core.tenancy import org_scope
    from app.database import AsyncSessionLocal
    from app.models.models import Organization, SocialEmail, SocialPost, SocialSchedule
    from app.services import approval_mail

    db.add(Organization(id="org_b", name="B", slug="b"))
    await db.commit()
    stamp = datetime.utcnow().replace(microsecond=0)
    with org_scope("org_b"):
        async with AsyncSessionLocal() as odb:
            odb.add(SocialPost(id="b1", title="B post", copy="Words", channels=["linkedin"], status="awaiting_approval",
                               slot_date_ms=(time.time() + 86400) * 1000, due_at_ms=(time.time() + 86400) * 1000, approval_requested_at=stamp))
            odb.add(SocialEmail(id="apr_b", post_id="b1", subject="Approve",
                                post_data={"kind": "approval", "postIds": ["b1"], "requestedAt": stamp.isoformat()}))
            odb.add(SocialSchedule(id="sch_b", theme="B schedule", focus="F", channels=["linkedin"], time="09:00", end_date="2027-01-31"))
            await odb.commit()
    expires = int(time.time()) + 3600
    token = approval_mail.sign({"r": "apr_b", "m": "boss@b.test", "x": expires})
    page = await anon.get("/api/scheduler/review", params={"t": token})
    assert "B post" in page.text and "no longer valid" not in page.text
    done = await anon.post("/api/scheduler/review", data={"t": token, "post": "b1", "action": "approve"})
    assert "Approved 1 post" in done.text
    assert "no longer valid" in (await anon.get("/api/scheduler/review", params={"t": token + "x"})).text

    keep = approval_mail.sign({"s": "sch_b", "e": "2027-01-31", "m": "boss@b.test", "x": expires})
    assert "B schedule" in (await anon.get("/api/scheduler/schedule-extend", params={"t": keep})).text
    assert "Done. It now runs until" in (await anon.post("/api/scheduler/schedule-extend", data={"t": keep})).text


async def test_approval_email_link_and_stale_browser(client, db, sent_mail):
    from app.services import approval_mail
    from app.api.scheduler import _due_ms

    await client.put("/api/profile/org", json={"approverEmails": ["boss@test.local"], "timezone": "UTC"})
    await _post(client, "v2_a1")
    await _post(client, "v2_a2", copy="")  # nothing written yet: not sent for review
    n = await approval_mail.request_approvals(db, time.time() * 1000, lambda p: _due_ms(p, "UTC"), "http://test", force=True)
    assert n == 1 and sent_mail[0]["to"] == "boss@test.local"
    token = sent_mail[0]["text"].split("review?t=")[1].split()[0]

    page = await client.get("/api/scheduler/review", params={"t": token})
    assert "Approve" in page.text  # viewing changes nothing
    assert (await client.get("/api/scheduler/posts")).json()[0]["status"] == "awaiting_approval"

    done = await client.post("/api/scheduler/review", data={"t": token, "post": "v2_a1", "action": "approve"})
    assert "Approved 1 post" in done.text
    replay = await client.post("/api/scheduler/review", data={"t": token, "post": "v2_a1", "action": "approve"})
    assert "Nothing changed" in replay.text

    # A browser tab that still thinks the post is waiting must not undo the approval.
    kept = await _post(client, "v2_a1", knownStatus="awaiting_approval", copy="Copy v2_a1")
    assert kept["status"] == "approved" and kept["approvedBy"] == "boss@test.local"
    # Changing the text after approval sends it back for review.
    back = (await client.patch("/api/scheduler/posts/v2_a1", json={"copy": "new words"})).json()["post"]
    assert back["status"] == "awaiting_approval"


async def test_a_day_of_posts_shares_one_mail_and_a_failed_one_is_reported(client, db, sent_mail, monkeypatch):
    from app.services import approval_mail

    await client.put("/api/profile/org", json={"approverEmails": ["boss@test.local"], "timezone": "UTC"})
    day, other = ((_today() + timedelta(days=n)).isoformat() for n in (3, 4))
    for pid, date in (("v2_m1", day), ("v2_m2", day), ("v2_m3", day), ("v2_m4", other)):
        await _post(client, pid, date=date)
    res = (await client.post("/api/scheduler/approval/resend")).json()
    assert res["posts"] == 4 and len(sent_mail) == 2
    token, single = (m["text"].split("review?t=")[1].split()[0] for m in sent_mail)
    page = (await client.get("/api/scheduler/review", params={"t": token})).text
    assert "3 posts to approve" in page and "Approve all 3 posts" in page
    alone = (await client.get("/api/scheduler/review", params={"t": single})).text
    assert "1 post to approve" in alone and "Approve all" not in alone
    one = (await client.post("/api/scheduler/review", data={"t": token, "post": "v2_m1", "action": "reject", "note": "Too long"})).text
    assert "Rejected 1 post" in one and "2 posts to approve" in one and "Already handled" in one
    done = (await client.post("/api/scheduler/review", data={"t": token, "post": "all", "action": "approve"})).text
    assert "Approved 2 posts" in done and "All done" in done  # the link covers its own day only
    assert "1 post to approve" in (await client.get("/api/scheduler/review", params={"t": single})).text
    assert (await approval_mail.mail_status(db))["failed"] == []

    async def broken(*_a, **_k):
        return {"ok": False, "error": "Mailbox full"}

    monkeypatch.setattr(approval_mail, "_send", broken)
    await _post(client, "v2_m5")
    await client.post("/api/scheduler/approval/resend")
    assert (await approval_mail.mail_status(db))["failed"] == [{"to": "boss@test.local", "error": "Mailbox full"}]


async def test_missed_approval_and_publish_retry(client, db, sent_mail, monkeypatch):
    from app.api import scheduler
    from app.models.models import SocialPost

    await client.put("/api/profile/org", json={"approverEmails": ["boss@test.local"], "timezone": "UTC"})
    past = (_today() - timedelta(days=1)).isoformat()
    await _post(client, "v2_miss", date=past)
    await _post(client, "v2_pub", date=past, status="approved")

    error = {"text": "503: Service Unavailable"}  # a busy network: retried

    async def always_fail(post, accounts, base, **kw):
        return {"ok": False, "allOk": False, "results": [{"ok": False, "platform": "linkedin", "error": error["text"]}]}

    monkeypatch.setattr(scheduler, "publish_post_to_accounts", always_fail)
    res = await scheduler.run_publish_due(db)
    assert res["missed"] == ["v2_miss"] and res["retrying"] == ["v2_pub"]
    post = (await db.execute(select(SocialPost).where(SocialPost.id == "v2_pub"))).scalars().first()
    await db.refresh(post)
    assert post.status == "approved" and post.publish_attempts == 1 and post.retry_at_ms > time.time() * 1000

    # The network then says the login has expired: retrying cannot fix that, so it stops at once.
    error["text"] = "401: token expired"
    post.retry_at_ms = time.time() * 1000 - 1000  # the retry is due
    await db.commit()
    res = await scheduler.run_publish_due(db)
    await db.refresh(post)
    assert post.status == "failed" and res["retrying"] == [] and post.publish_attempts == 1
    assert any("failed" in m["subject"] for m in sent_mail)


# ── Schedules ───────────────────────────────────────────────────────────────

async def test_schedule_makes_posts_ahead_and_keeps_hand_edits(client, db):
    from app.models.models import SocialPost

    await client.put("/api/profile/org", json={"timezone": "UTC"})
    start = (_today() + timedelta(days=1)).isoformat()
    res = await client.post("/api/scheduler/schedules", json={
        "name": "Daily tips", "plan": "Tips", "channels": ["linkedin", "x"], "pattern": "daily",
        "startDate": start, "time": "09:00",
    })
    assert res.status_code == 200, res.text
    sched = res.json()["schedule"]
    assert sched["posts"] == 28  # 14 days ahead x 2 channels, not the whole 3 months
    posts = (await db.execute(select(SocialPost).where(SocialPost.schedule_id == sched["id"]))).scalars().all()
    first = sorted(posts, key=lambda p: p.occurrence)[0]
    busy = await client.patch(f"/api/scheduler/posts/{first.id}", json={"copy": "my own words"})
    assert busy.status_code == 409  # still queued for the AI writer
    first.gen_state = None  # the writer finished
    await db.commit()
    edited = await client.patch(f"/api/scheduler/posts/{first.id}", json={"copy": "my own words"})
    assert edited.status_code == 200

    res = await client.put(f"/api/scheduler/schedules/{sched['id']}", json={
        "name": "Weekly tips", "plan": "Tips", "channels": ["linkedin"], "pattern": "weekly",
        "weekdays": ["MO"], "startDate": start, "time": "10:00",
    })
    assert res.json()["replaced"] == 27
    kept = (await db.execute(select(SocialPost).where(SocialPost.id == first.id))).scalars().first()
    await db.refresh(kept)
    assert kept.detached and kept.copy == "my own words"

    res = await client.delete(f"/api/scheduler/schedules/{sched['id']}")
    assert res.status_code == 200
    left = (await db.execute(select(SocialPost).where(SocialPost.schedule_id == sched["id"]))).scalars().all()
    assert [p.id for p in left] == [first.id]


async def test_custom_dates_write_each_dates_own_topic(client, db):
    from app.models.models import SocialGenJob, SocialPost

    await client.put("/api/profile/org", json={"timezone": "UTC"})
    d1, d2 = (_today() + timedelta(days=2)).isoformat(), (_today() + timedelta(days=4)).isoformat()
    res = await client.post("/api/scheduler/schedules", json={
        "name": "Launch week", "plan": "", "channels": ["linkedin"], "pattern": "dates", "time": "09:00",
        "customDates": [d1, d2], "dateTopics": {d1: "Onboarding checklist", d2: "Why spreadsheets break"},
    })
    assert res.status_code == 200, res.text
    assert res.json()["schedule"]["dateTopics"][d1] == "Onboarding checklist"
    posts = (await db.execute(select(SocialPost).where(SocialPost.occurrence.in_([d1, d2])))).scalars().all()
    assert len(posts) == 2
    jobs = (await db.execute(select(SocialGenJob))).scalars().all()
    assert sorted(j.headline for j in jobs) == ["Onboarding checklist", "Why spreadsheets break"]
    assert all(j.plan.startswith(j.headline) for j in jobs)



async def test_daily_schedule_takes_a_topic_per_day(client, db):
    from app.models.models import SocialGenJob

    await client.put("/api/profile/org", json={"timezone": "UTC"})
    days = [(_today() + timedelta(days=i)).isoformat() for i in (1, 2, 3)]
    body = {"name": "Three days", "plan": "", "channels": ["linkedin"], "pattern": "daily", "time": "09:00",
            "startDate": days[0], "endDate": days[-1]}
    preview = (await client.post("/api/scheduler/schedules/preview", json=body)).json()
    assert preview["schedule"]["allDates"] == days
    missing = await client.post("/api/scheduler/schedules", json={**body, "dateTopics": {days[0]: "Pricing"}})
    assert missing.status_code == 400 and "2 still without one" in missing.json()["detail"]
    res = await client.post("/api/scheduler/schedules", json={
        **body, "plan": "We sell ops software", "dateTopics": {days[0]: "Pricing", days[2]: "Roadmap"}})
    assert res.status_code == 200, res.text
    jobs = {j.date: j for j in (await db.execute(select(SocialGenJob))).scalars().all()}
    assert jobs[days[0]].headline == "Pricing" and "We sell ops software" in jobs[days[0]].plan
    assert jobs[days[1]].headline == "" and jobs[days[2]].plan.startswith("Roadmap")

# ── Chat protection of hand-edited posts ────────────────────────────────────

async def test_bulk_chat_rewrite_skips_hand_edited_posts(client, db):
    from app.api.scheduler import _protect_hand_edits

    for pid in ("v2_c1", "v2_c2"):
        await _post(client, pid)
    await client.patch("/api/scheduler/posts/v2_c2", json={"title": "Our hiring story"})
    plan = {"posts": [{"id": "v2_c1", "existing": True, "revision": "shorter"},
                      {"id": "v2_c2", "existing": True, "revision": "shorter"}]}
    assert await _protect_hand_edits(db, plan, "", "make all shorter") == 1
    assert "revision" not in plan["posts"][1]
    plan["posts"][1]["revision"] = "shorter"
    assert await _protect_hand_edits(db, plan, "", "shorter, including our hiring story") == 0


# ── Voice library ───────────────────────────────────────────────────────────

async def _tts(db, name, key="sk_test_key_123456"):
    from app.models.models import Connection

    db.add(Connection(id="c_" + name.lower(), group_name="Text-to-Speech", name=name,
                      status="connected" if key else "not_configured", config={"api_key": key} if key else {}))
    await db.commit()


async def test_voice_library_picks_and_guards(client, db):
    from app.services.voice_plugin_plan import get_active_stack, set_active_stack

    await set_active_stack({"engine": "livekit", "voice_kind": "", "voice_ref": ""})
    await _tts(db, "Cartesia")
    lib = (await client.get("/api/voices/library")).json()
    assert lib["active"]["status"] == "missing" and lib["builtins"] == []

    assert (await client.post("/api/voices/active", json={"kind": "builtin", "ref": "ara"})).status_code == 400
    bad = await client.post("/api/voices", json={"provider": "cartesia", "voiceId": "sk_car_abcdef123"})
    assert "API key" in bad.json()["detail"]

    lib = (await client.post("/api/voices", json={"provider": "cartesia", "voiceId": "a0e99841-438c-4a64-b679-ae501e7d6091", "label": "Sarah", "useForCalls": True})).json()
    assert lib["active"]["status"] == "ok" and lib["active"]["label"] == "Sarah"
    assert get_active_stack()["tts"] == "Cartesia"
    vid = lib["active"]["id"]
    assert (await client.delete(f"/api/voices/{vid}")).status_code == 400  # the call voice

    await set_active_stack({"engine": "xai"})
    lib = (await client.post("/api/voices/active", json={"kind": "builtin", "ref": "ara-uk"})).json()
    assert lib["active"]["status"] == "ok" and get_active_stack()["tts"] == "xAI built-in (ara-uk)"


async def test_call_plan_uses_the_picked_voice_and_fails_clearly_without_its_key(client, db):
    from app.models.models import Connection
    from app.services.voice_plugin_plan import resolve_voice_plan, set_active_stack

    db.add(Connection(id="c_twilio", group_name="Telephony", name="Twilio", status="connected",
                      config={"api_key": "0123456789abcdef0123456789abcdef", "account_sid": "AC" + "0" * 32}))
    db.add(Connection(id="c_xai", group_name="Voice Orchestration", name="xAI Voice Agent", status="connected",
                      config={"api_key": "xai-test"}))
    # A Deepgram key could stand in as TTS; it must never speak in place of the picked voice.
    db.add(Connection(id="c_dg", group_name="Speech-to-Text", name="Deepgram", status="connected",
                      config={"api_key": "dg-test"}))
    await db.commit()
    await _tts(db, "Cartesia")
    await set_active_stack({"engine": "xai", "carrier": "Twilio"})
    lib = (await client.post("/api/voices", json={"provider": "cartesia", "voiceId": "a0e99841-438c-4a64-b679-ae501e7d6091", "useForCalls": True})).json()
    plan = await resolve_voice_plan()
    assert plan.external_tts and plan.tts.provider == "cartesia" and plan.tts.voice_id.startswith("a0e99841")

    from app.api.connections import ClearKeyRequest, clear_connection_key

    await clear_connection_key(ClearKeyRequest(layer="Text-to-Speech", provider="Cartesia"), db)
    with pytest.raises(ValueError, match="no cartesia key"):
        await resolve_voice_plan()
    assert (await client.get("/api/voices/library")).json()["active"]["status"] == "key_missing"

    await client.post("/api/voices/active", json={"kind": "builtin", "ref": "rex"})
    plan = await resolve_voice_plan()
    assert plan.voice_name == "rex" and not plan.external_tts
    assert lib["active"]["id"]


async def test_voice_stack_lives_in_the_database(db):
    import json

    from app.services import voice_plugin_plan as vp

    with open(vp.LEGACY_STACK_FILE, "w", encoding="utf-8") as f:
        json.dump({"engine": "xai", "carrier": "Telnyx"}, f)
    stack = await vp.load_active_stack()
    assert stack["engine"] == "xai" and stack["carrier"] == "Telnyx"  # moved in from the old file

    await vp.set_active_stack({"engine": "livekit"})
    with open(vp.LEGACY_STACK_FILE, "w", encoding="utf-8") as f:
        json.dump({"engine": "openai"}, f)  # the file no longer matters
    vp._stack = {}  # a fresh process (or another worker) reads the database
    assert (await vp.load_active_stack())["engine"] == "livekit"
    assert vp.get_active_stack()["carrier"] == "Telnyx"
