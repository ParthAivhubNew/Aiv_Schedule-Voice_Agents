"""Telegram channels and Meta's uninstall/delete callbacks (no database, no network)."""
import base64
import hashlib
import hmac
import json
from types import SimpleNamespace

import httpx

from app.api import scheduler as S
from app.services import social_deauth as D
from app.services import social_publisher as P
from app.services import social_telegram as T

TOKEN = "123456789:AAH-abcdefghijklmnopqrstuvwxyz012345"


def _account(**kw):
    base = dict(id="soc_telegram_1", platform="telegram", account_id="-1001234567890", handle="@demo",
                access_token=TOKEN, extra={"username": "demochan"})
    base.update(kw)
    return SimpleNamespace(**base)


def _post(**kw):
    base = dict(id="p1", title="T", copy="Hello", hook="", hashtags=[], cta="", adapt_per_channel=False,
                linkedin_copy=None, x_copy=None, facebook_copy=None, instagram_copy=None, threads_copy=None,
                channels=["telegram"], image_url=None, media=None, channel_options=None)
    base.update(kw)
    return SimpleNamespace(**base)


class Recorder:
    def __init__(self, replies=None):
        self.calls = []
        self.replies = replies or {}

    async def __call__(self, token, method, data=None, files=None, timeout=60.0):
        self.calls.append((method, dict(data or {}), sorted((files or {}).keys())))
        reply = self.replies.get(method, {"message_id": 7})
        if isinstance(reply, Exception):
            raise reply
        return reply


def test_channel_ref():
    assert T.channel_ref("@demochan") == "@demochan"
    assert T.channel_ref("demochan") == "@demochan"
    assert T.channel_ref("https://t.me/demochan") == "@demochan"
    assert T.channel_ref("t.me/demochan?x=1") == "@demochan"
    assert T.channel_ref("-1001234567890") == "-1001234567890"
    assert T.channel_ref("bad name!") == ""
    assert T.channel_ref("") == ""


def test_permalink_public_and_private():
    assert T.permalink({"id": "-100123", "username": "demochan"}, 5) == "https://t.me/demochan/5"
    assert T.permalink({"id": "-1001234567890", "username": ""}, 5) == "https://t.me/c/1234567890/5"
    assert T.permalink({"id": "-4567", "username": ""}, 5) == ""


def test_connect_code_is_per_org():
    a, b = T.connect_code("org_a"), T.connect_code("org_b")
    assert a.startswith("OUTREACH-") and a != b and a == T.connect_code("org_a")


async def test_token_never_in_errors(monkeypatch):
    assert TOKEN not in T.hide_token(f"https://api.telegram.org/bot{TOKEN}/sendMessage failed", "")

    class FakeClient:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, url, **k):
            raise httpx.ConnectError(f"cannot reach {url}")

    monkeypatch.setattr(T.httpx, "AsyncClient", FakeClient)
    try:
        await T.call(TOKEN, "getMe")
    except T.TelegramError as e:
        assert TOKEN not in str(e)
        assert P.failure_kind({"error": str(e)}) == "temporary"
    else:
        raise AssertionError("expected TelegramError")


def test_failure_kinds():
    assert P.failure_kind({"error": "Telegram 403: Forbidden: bot was kicked from the channel chat"}) == "login"
    assert P.failure_kind({"error": "Telegram 429: Too Many Requests: retry after 5"}) == "temporary"
    assert P.failure_kind({"error": "Telegram 400: Bad Request: message text is empty"}) == "permanent"


def test_channel_issues():
    assert P.channel_issues(_post()) == []
    long = P.channel_issues(_post(copy="a" * 5000))
    assert long and long[0]["kind"] == "length" and "4096" in long[0]["problem"]
    many = [{"url": f"https://x/{i}.png", "kind": "image"} for i in range(11)]
    assert P.channel_issues(_post(media=many))[0]["kind"] == "media"


async def test_publish_text_only(monkeypatch):
    rec = Recorder()
    monkeypatch.setattr(T, "call", rec)
    res = await T.publish(_account(), TOKEN, "Hello channel", [])
    assert res == {"ok": True, "platform": "telegram", "id": "7", "url": "https://t.me/demochan/7"}
    assert rec.calls[0][0] == "sendMessage" and "parse_mode" not in rec.calls[0][1]


async def test_publish_album_with_caption(monkeypatch):
    rec = Recorder({"sendMediaGroup": [{"message_id": 9}, {"message_id": 10}]})
    monkeypatch.setattr(T, "call", rec)

    async def fake_bytes(url, kind="image"):
        return b"x" * 300, "image/png" if kind == "image" else "video/mp4"

    monkeypatch.setattr(P, "media_bytes", fake_bytes)
    items = [{"url": "https://x/1.png", "kind": "image"}, {"url": "https://x/2.mp4", "kind": "video"}]
    res = await T.publish(_account(), TOKEN, "Short caption", items)
    method, data, files = rec.calls[0]
    assert method == "sendMediaGroup" and files == ["f0", "f1"]
    media = json.loads(data["media"])
    assert media[0] == {"type": "photo", "media": "attach://f0", "caption": "Short caption"}
    assert media[1]["type"] == "video"
    assert res["ok"] and res["id"] == "9" and len(rec.calls) == 1


async def test_long_text_with_picture_goes_as_reply(monkeypatch):
    rec = Recorder({"sendPhoto": {"message_id": 11}})
    monkeypatch.setattr(T, "call", rec)

    async def fake_bytes(url, kind="image"):
        return b"x" * 300, "image/png"

    monkeypatch.setattr(P, "media_bytes", fake_bytes)
    text = "b" * 2000
    res = await T.publish(_account(), TOKEN, text, [{"url": "https://x/1.png", "kind": "image"}])
    assert [c[0] for c in rec.calls] == ["sendPhoto", "sendMessage"]
    assert rec.calls[0][1]["caption"] == ""
    assert rec.calls[1][1]["text"] == text and json.loads(rec.calls[1][1]["reply_parameters"]) == {"message_id": 11}
    assert res["id"] == "11"


async def test_too_big_video_is_refused(monkeypatch):
    monkeypatch.setattr(T, "call", Recorder())

    async def fake_bytes(url, kind="image"):
        return b"x" * (T.UPLOAD_LIMIT + 1), "video/mp4"

    monkeypatch.setattr(P, "media_bytes", fake_bytes)
    res = await T.publish(_account(), TOKEN, "Hi", [{"url": "https://x/1.mp4", "kind": "video"}])
    assert not res["ok"] and "50 MB" in res["error"] and P.failure_kind(res) == "permanent"


async def test_verify_channel_needs_code_and_admin(monkeypatch):
    code = T.connect_code("org_a")
    chat = {"id": -1001234567890, "type": "channel", "title": "Demo", "username": "demochan", "description": ""}
    replies = {"getMe": {"id": 42, "username": "outreach_bot"}, "getChat": chat,
               "getChatMember": {"status": "administrator", "can_post_messages": True}}
    monkeypatch.setattr(T, "call", Recorder(replies))
    res = await T.verify_channel(TOKEN, "@demochan", code)
    assert not res["ok"] and code in res["error"]

    chat["description"] = f"Our news. {code}"
    replies["getChatMember"] = {"status": "member"}
    res = await T.verify_channel(TOKEN, "@demochan", code)
    assert not res["ok"] and "not an admin" in res["error"]

    replies["getChatMember"] = {"status": "administrator", "can_post_messages": False}
    assert "can't post" in (await T.verify_channel(TOKEN, "@demochan", code))["error"]

    replies["getChatMember"] = {"status": "administrator", "can_post_messages": True}
    res = await T.verify_channel(TOKEN, "@demochan", code)
    assert res["ok"] and res["chat"]["id"] == -1001234567890
    fields = T.account_fields(res["chat"], res["bot"])
    assert fields["account_id"] == "-1001234567890" and fields["handle"] == "@demochan"


async def test_verify_channel_not_found(monkeypatch):
    replies = {"getMe": {"id": 42, "username": "outreach_bot"},
               "getChat": T.TelegramError("Telegram 400: Bad Request: chat not found")}
    monkeypatch.setattr(T, "call", Recorder(replies))
    res = await T.verify_channel(TOKEN, "@nochan", "CODE")
    assert not res["ok"] and "@outreach_bot" in res["error"]


async def test_channel_taken_by_another_org(monkeypatch):
    import app.database as database

    class FakeSession:
        def __init__(self, rows):
            self.rows = rows

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def execute(self, stmt):
            return SimpleNamespace(all=lambda: self.rows)

    monkeypatch.setattr(database, "AsyncSessionLocal", lambda: FakeSession([("org_b",)]))
    assert await S._telegram_chat_taken("-100123", "org_a") is True
    assert await S._telegram_chat_taken("-100123", "org_b") is False
    monkeypatch.setattr(database, "AsyncSessionLocal", lambda: FakeSession([]))
    assert await S._telegram_chat_taken("-100123", "org_a") is False


def _signed(payload, secret):
    body = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")
    sig = base64.urlsafe_b64encode(hmac.new(secret.encode(), body.encode(), hashlib.sha256).digest()).decode().rstrip("=")
    return f"{sig}.{body}"


def test_signed_request():
    good = _signed({"algorithm": "HMAC-SHA256", "user_id": "555"}, "s3cret")
    assert D.parse_signed_request(good, "s3cret")["user_id"] == "555"
    assert D.parse_signed_request(good, "other") is None
    assert D.parse_signed_request("garbage", "s3cret") is None
    assert D.parse_signed_request(_signed({"algorithm": "NONE", "user_id": "1"}, "s3cret"), "s3cret") is None


async def test_bad_signature_does_nothing():
    assert await D.handle("threads", "bad.sig", "s3cret", erase=True) is None


def test_deletion_status_page_escapes_code():
    html = D.deletion_status_html("<script>abc123")
    assert "<script>" not in html and "scriptabc123" in html


async def test_refused_text_reply_keeps_the_post_published(monkeypatch):
    rec = Recorder({"sendPhoto": {"message_id": 12},
                    "sendMessage": T.TelegramError("Telegram 429: Too Many Requests: retry after 3")})
    monkeypatch.setattr(T, "call", rec)

    async def fake_bytes(url, kind="image"):
        return b"x" * 300, "image/png"

    monkeypatch.setattr(P, "media_bytes", fake_bytes)
    res = await T.publish(_account(), TOKEN, "c" * 1500, [{"url": "https://x/1.png", "kind": "image"}])
    assert res["ok"] and res["id"] == "12" and res["textReply"]["ok"] is False
