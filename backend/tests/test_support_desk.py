import hashlib
import hmac
import time
import uuid
import json

import httpx
import pytest
from sqlalchemy import select

from app.config import settings
from app.core.tenancy import org_scope
from app.main import app
from app.models.models import Notification, Operator, SupportTicket
from app.services import support_desk as SD
from tests.conftest import make_user

SECRET = "whsec_test_only"


@pytest.fixture
def remote(monkeypatch):
    calls = []
    counter = {"n": 40}

    async def fake_send(method, path, **kw):
        calls.append({"method": method, "path": path, **kw})
        if method == "POST" and path == "/api/external/tickets":
            counter["n"] += 1
            files = [{"name": f[1][0], "size": len(f[1][1])} for f in kw.get("files") or []]
            return {"success": True, "ticket_id": "uuid-x", "ticket_number": f"AIV-{counter['n']}", "status": "OPEN", "files": files}
        if method == "GET":
            return {"success": True, "ticket": {"status": "IN_PROGRESS"}, "agent": {"name": "Agent Smith", "email": "a@example.com"},
                    "messages": [{"id": "1", "sender_name": "Agent Smith", "sender_type": "agent", "content": "Looking now",
                                  "created_at": "2026-12-15T10:00:00Z"}]}
        if path == "/api/external/embed-token":
            return {"success": True, "token": "aaa.bbb.ccc", "expires_in": 1800}
        return {"success": True}

    monkeypatch.setattr(SD, "_send", fake_send)
    return calls


async def _person(db, username, role="Operator", email=True, org_id="org_default"):
    op, token = await make_user(db, username, role, org_id=org_id)
    if email:
        with org_scope(org_id):
            row = await db.get(Operator, op.id)
            row.email = f"{username}@example.com"
            await db.commit()
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                             headers={"Authorization": f"Bearer {token}"})


async def test_ticket_is_raised_as_the_signed_in_person(db, funded_house_org, remote):
    async with await _person(db, "ann") as c:
        r = await c.post("/api/support/tickets", data={"subject": "Calls drop", "description": "After 10 seconds", "priority": "high",
                                                      "where": "Voice > Calls", "email": "someone-else@example.com"},
                         files=[("files", ("call.log", b"trace", "text/plain"))])
    assert r.status_code == 200, r.text
    assert r.json()["ticket_number"] == "AIV-41" and r.json()["files"] == ["call.log"]
    sent = remote[0]["data"]
    assert sent["email"] == "ann@example.com" and sent["name"] == "Ann" and sent["company"] == "Default"
    assert sent["priority"] == "HIGH" and "Voice > Calls" in sent["description"]
    with org_scope("org_default"):
        row = (await db.execute(select(SupportTicket))).scalar_one()
    assert row.operator_id == "op_ann" and row.subject == "Calls drop"


async def test_no_email_on_profile_is_explained(db, funded_house_org, remote):
    async with await _person(db, "bob", email=False) as c:
        r = await c.post("/api/support/tickets", data={"subject": "x", "description": "y"})
    assert r.status_code == 400 and "email address to your profile" in r.json()["detail"]
    assert remote == []


async def test_files_are_checked_before_sending(db, funded_house_org, remote):
    async with await _person(db, "cat") as c:
        r = await c.post("/api/support/tickets", data={"subject": "x", "description": "y"},
                         files=[("files", ("run.exe", b"MZ", "application/octet-stream"))])
    assert r.status_code == 400 and "run.exe" in r.json()["detail"]
    assert remote == []


async def test_only_the_raiser_or_an_admin_reads_a_ticket(db, funded_house_org, remote):
    async with await _person(db, "ann") as ann:
        number = (await ann.post("/api/support/tickets", data={"subject": "s", "description": "d"})).json()["ticket_number"]
        mine = await ann.get(f"/api/support/tickets/{number}")
        assert mine.status_code == 200
        assert mine.json()["agent_name"] == "Agent Smith" and mine.json()["messages"][0]["body"] == "Looking now"
    async with await _person(db, "dan") as dan:
        assert (await dan.get(f"/api/support/tickets/{number}")).status_code == 404
        assert (await dan.post(f"/api/support/tickets/{number}/messages", data={"message": "hi"})).status_code == 404
        assert (await dan.get("/api/support/tickets")).json()["tickets"] == []
        before = len(remote)
        assert (await dan.get("/api/support/tickets/AIV-1")).status_code == 404
        assert len(remote) == before
    async with await _person(db, "eve", "Admin") as eve:
        assert (await eve.get(f"/api/support/tickets/{number}")).status_code == 200
        assert len((await eve.get("/api/support/tickets")).json()["tickets"]) == 1


async def test_another_organisation_never_sees_the_ticket(db, funded_house_org, remote):
    async with await _person(db, "ann") as ann:
        number = (await ann.post("/api/support/tickets", data={"subject": "s", "description": "d"})).json()["ticket_number"]
    async with await _person(db, "zed", "Admin", org_id="org_other") as zed:
        assert (await zed.get(f"/api/support/tickets/{number}")).status_code in (402, 403, 404)
        listed = await zed.get("/api/support/tickets")
        assert listed.status_code != 200 or listed.json()["tickets"] == []


async def test_reply_sends_text_as_json_and_files_as_multipart(db, funded_house_org, remote):
    async with await _person(db, "ann") as ann:
        number = (await ann.post("/api/support/tickets", data={"subject": "s", "description": "d"})).json()["ticket_number"]
        assert (await ann.post(f"/api/support/tickets/{number}/messages", data={"message": "Restarted it"})).status_code == 200
        assert (await ann.post(f"/api/support/tickets/{number}/messages", data={"message": ""},
                               files=[("files", ("more.log", b"x", "text/plain"))])).status_code == 200
        assert (await ann.post(f"/api/support/tickets/{number}/messages", data={"message": " "})).status_code == 400
    text_call, file_call = [c for c in remote if c["path"] == "/api/external/tickets/messages"]
    assert text_call["json"] == {"ticket_id": number, "message": "Restarted it", "sender_name": "Ann", "sender_email": "ann@example.com"}
    assert file_call["data"]["ticket_id"] == number and file_call["files"][0][1][0] == "more.log"


async def test_support_down_gives_a_plain_message(db, funded_house_org, monkeypatch):
    class Down:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def request(self, *a, **k):
            raise httpx.ConnectError("refused")

    async with await _person(db, "ann") as c:
        monkeypatch.setattr(SD.httpx, "AsyncClient", Down)
        r = await c.post("/api/support/tickets", data={"subject": "s", "description": "d"})
    assert r.status_code == 502 and r.json()["detail"] == SD.UNREACHABLE


async def test_api_key_goes_in_the_header_only_when_set(monkeypatch):
    monkeypatch.setattr(settings, "SUPPORT_API_KEY", None)
    assert "X-API-Key" not in SD._headers()
    monkeypatch.setattr(settings, "SUPPORT_API_KEY", "k-123")
    assert SD._headers()["X-API-Key"] == "k-123"


def _sign(body: bytes, ts: str) -> str:
    return "sha256=" + hmac.new(SECRET.encode(), ts.encode() + b"." + body, hashlib.sha256).hexdigest()


def test_signature_covers_the_timestamp_and_the_body():
    body, now = b'{"event":"x"}', 1_800_000_000
    ts = str(now)
    assert SD.signature_ok(body, _sign(body, ts), ts, SECRET, now=now)
    assert SD.signature_ok(body, _sign(body, ts), ts, SECRET, now=now + 299)
    assert not SD.signature_ok(body, _sign(body, ts), ts, SECRET, now=now + 301)  # an old call replayed
    assert not SD.signature_ok(body, _sign(body, ts), str(now + 1), SECRET, now=now)  # timestamp changed after signing
    assert not SD.signature_ok(body + b" ", _sign(body, ts), ts, SECRET, now=now)
    assert not SD.signature_ok(body, _sign(body, ts)[7:], ts, SECRET, now=now)  # only the agreed sha256= form
    assert not SD.signature_ok(body, _sign(body, ts), "", SECRET, now=now)
    assert not SD.signature_ok(body, _sign(body, ts), ts, "", now=now)


async def _raise_ticket(db, remote):
    async with await _person(db, "ann") as ann:
        return (await ann.post("/api/support/tickets", data={"subject": "s", "description": "d"})).json()["ticket_number"]


async def _hook(anon, payload, sign=True, event_id=""):
    body, ts = json.dumps(payload).encode(), str(int(time.time()))
    headers = {"Content-Type": "application/json", "X-Webhook-Timestamp": ts, "X-Webhook-Id": event_id or uuid.uuid4().hex}
    if sign:
        headers["X-Webhook-Signature"] = _sign(body, ts)
    return await anon.post("/api/webhooks/ticketing", content=body, headers=headers)


async def test_webhook_needs_a_valid_signature(db, funded_house_org, anon, remote, monkeypatch):
    monkeypatch.setattr(settings, "SUPPORT_WEBHOOK_SECRET", SECRET)
    assert (await _hook(anon, {"event": "ticket.assigned"}, sign=False)).status_code == 401
    monkeypatch.setattr(settings, "SUPPORT_WEBHOOK_SECRET", None)
    assert (await _hook(anon, {"event": "ticket.assigned"})).status_code == 401


async def test_webhook_events_reach_the_raiser(db, funded_house_org, anon, remote, monkeypatch):
    monkeypatch.setattr(settings, "SUPPORT_WEBHOOK_SECRET", SECRET)
    number = await _raise_ticket(db, remote)
    r = await _hook(anon, {"event": "message.created", "data": {"ticket_number": number, "body": "Your own words", "is_agent": False}})
    assert r.json()["result"] == "own message"
    for payload in (
        {"event": "ticket.assigned", "data": {"ticket_number": number, "agent": {"name": "Agent Smith", "email": "a@example.com"}}},
        {"event": "message.created", "data": {"ticket_number": number, "sender_name": "Agent Smith", "content": "Raise the heap", "sender_type": "agent"}},
        {"event": "ticket.status_changed", "data": {"ticket_number": number, "status": "RESOLVED"}},
    ):
        r = await _hook(anon, payload)
        assert r.status_code == 200 and r.json()["result"] == "ok", r.text
    assert (await _hook(anon, {"event": "ticket.assigned", "data": {"ticket_number": "AIV-99999"}})).json()["result"] == "unknown ticket"
    db.expire_all()
    with org_scope("org_default"):
        row = (await db.execute(select(SupportTicket))).scalar_one()
        notes = (await db.execute(select(Notification).order_by(Notification.created_at))).scalars().all()
    assert row.status == "RESOLVED" and row.agent_name == "Agent Smith" and row.unread
    assert [n.operator_id for n in notes] == ["op_ann"] * 3
    assert "Support replied on " + number + ": Raise the heap" in [n.text for n in notes]
    assert notes[-1].text == f"Your support ticket {number} was resolved."
    assert notes[0].link == {"app": "support", "ticket": number}


async def _op_id(db, username):
    with org_scope("org_default"):
        return (await db.execute(select(Operator.id).where(Operator.username == username))).scalar_one()


async def test_a_ticket_raised_in_their_screen_reaches_the_requester(db, funded_house_org, anon, remote, monkeypatch):
    monkeypatch.setattr(settings, "SUPPORT_WEBHOOK_SECRET", SECRET)
    (await _person(db, "ann"))
    ann = await _op_id(db, "ann")
    data = {"ticket_number": "OUT-7", "subject": "Export stuck", "status": "OPEN", "priority": "HIGH",
            "requester": {"email": "ann@example.com", "external_id": ann}}
    r = await _hook(anon, {"event": "ticket.assigned", "data": {**data, "agent": {"name": "Dev One"}}})
    assert r.json()["result"] == "ok", r.text
    r = await _hook(anon, {"event": "ticket.status_changed", "data": {**data, "status": "RESOLVED"}})
    assert r.json()["result"] == "ok"
    no_owner = {"ticket_number": "OUT-8", "requester": {"email": "x@example.com", "external_id": "nobody"}}
    assert (await _hook(anon, {"event": "ticket.assigned", "data": no_owner})).json()["result"] == "unknown ticket"
    db.expire_all()
    with org_scope("org_default"):
        row = (await db.execute(select(SupportTicket))).scalar_one()
        notes = (await db.execute(select(Notification).order_by(Notification.created_at))).scalars().all()
    assert (row.ticket_number, row.operator_id, row.subject, row.priority, row.status, row.agent_name) == \
        ("OUT-7", ann, "Export stuck", "HIGH", "RESOLVED", "Dev One")
    assert [n.operator_id for n in notes] == [ann, ann]
    async with await _person(db, "bob") as bob:
        assert (await bob.get("/api/support/tickets/OUT-7")).status_code == 404


async def test_setup_creates_the_admin_and_syncs_users_silently(db, funded_house_org, remote):
    (await _person(db, "ann"))
    (await _person(db, "nomail", email=False))
    n = await SD.provision(db, "admin@example.com", "Ada", "Admin", batch=1)
    syncs = [c["json"] for c in remote if c["path"] == "/api/external/users/sync"]
    assert n == len(syncs) >= 1
    assert syncs[0]["adminEmail"] == "admin@example.com" and syncs[0]["adminFirstName"] == "Ada"
    assert all("adminEmail" not in s for s in syncs[1:])
    users = [u for s in syncs for u in s["users"]]
    assert all(s["tenantSlug"] == "outreach" for s in syncs)
    assert all(u["user_type"] == "customer_user" and u["externalId"] for u in users)
    assert "ann@example.com" in [u["email"] for u in users] and all("@" in u["email"] for u in users)
    with pytest.raises(SD.SupportError):
        await SD.provision(db, "not-an-address")


async def test_a_retried_event_is_recorded_once(db, funded_house_org, anon, remote, monkeypatch):
    monkeypatch.setattr(settings, "SUPPORT_WEBHOOK_SECRET", SECRET)
    number = await _raise_ticket(db, remote)
    payload = {"event": "ticket.status_changed", "data": {"ticket_number": number, "new_status": "RESOLVED"}}
    assert (await _hook(anon, payload, event_id="evt_1")).json()["result"] == "ok"
    assert (await _hook(anon, payload, event_id="evt_1")).json()["result"] == "already handled"
    db.expire_all()
    with org_scope("org_default"):
        assert len((await db.execute(select(Notification))).scalars().all()) == 1


async def test_embed_link_is_signed_for_the_signed_in_person(db, funded_house_org, remote, monkeypatch):
    monkeypatch.setattr(settings, "SUPPORT_API_KEY", "key_test_only")
    SD._synced.clear()
    async with await _person(db, "ann") as c:
        r = await c.post("/api/support/embed", json={"email": "someone-else@example.com"})
        again = await c.post("/api/support/embed")
    assert r.status_code == 200, r.text
    assert r.json() == {"url": "https://support.aivhub.com/embed?token=aaa.bbb.ccc", "expires_in": 1800}
    assert again.status_code == 200
    sync, token = remote[0], remote[1]
    assert sync["path"] == "/api/external/users/sync" and sync["json"]["tenantSlug"] == "outreach"
    assert sync["json"]["users"][0]["email"] == "ann@example.com"
    assert token["path"] == "/api/external/embed-token"
    assert token["json"]["email"] == "ann@example.com" and token["json"]["company"] == "Default"
    assert token["json"]["externalId"] and token["json"]["externalId"] == sync["json"]["users"][0]["externalId"]
    assert [c["path"] for c in remote].count("/api/external/users/sync") == 1


async def test_embed_link_needs_a_key_and_an_email(db, funded_house_org, remote, monkeypatch):
    monkeypatch.setattr(settings, "SUPPORT_API_KEY", None)
    async with await _person(db, "ann") as c:
        assert (await c.post("/api/support/embed")).status_code == 503
    monkeypatch.setattr(settings, "SUPPORT_API_KEY", "key_test_only")
    async with await _person(db, "bob", email=False) as c:
        assert (await c.post("/api/support/embed")).status_code == 400
    assert remote == []
