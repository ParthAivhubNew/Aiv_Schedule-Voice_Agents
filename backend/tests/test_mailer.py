"""System mail: one branded design, with the software's own logo attached to each message."""
from app.core import mailer


def test_render_uses_the_logo_and_builds_a_plain_text_copy():
    m = mailer.render("Welcome", ["Hi Sam &#128075;"], {"label": "Go", "url": "https://x.test/a?b=1&c=2"},
                      note="Valid for 3 days.", highlights=[("One", "First thing")])
    assert "cid:brand-logo" in m["html"] and "BY AIVHUB" in m["html"] and "First thing" in m["html"]
    assert "Hi Sam" in m["text"] and "&#" not in m["text"] and "Go: https://x.test/a?b=1&c=2" in m["text"]


async def test_the_logo_travels_inside_the_message(monkeypatch):
    sent = {}
    monkeypatch.setattr(mailer, "configured", lambda: True)
    monkeypatch.setattr(mailer, "_sender", lambda: ("Outreach", "no-reply@example.com"))
    monkeypatch.setattr(mailer, "_send_sync", lambda msg: sent.setdefault("msg", msg))
    m = mailer.render("Hi", ["x"])
    assert (await mailer.send_system_email("a@b.co", "Subject", m["html"], m["text"]))["ok"]
    kinds = [p.get_content_type() for p in sent["msg"].walk()]
    assert kinds == ["multipart/alternative", "text/plain", "multipart/related", "text/html", "image/png"]
    assert sent["msg"].get_body(("html",)) is not None


async def test_a_missing_logo_file_does_not_stop_the_mail(monkeypatch):
    sent = {}
    monkeypatch.setattr(mailer, "configured", lambda: True)
    monkeypatch.setattr(mailer, "_sender", lambda: ("Outreach", "no-reply@example.com"))
    monkeypatch.setattr(mailer, "_send_sync", lambda msg: sent.setdefault("msg", msg))
    monkeypatch.setattr(mailer, "LOGO_FILE", "/nowhere/logo.png")
    m = mailer.render("Hi", ["x"])
    assert (await mailer.send_system_email("a@b.co", "Subject", m["html"], m["text"]))["ok"]


def _stub(monkeypatch, sent, bounced=False):
    monkeypatch.setattr(mailer, "configured", lambda: True)
    monkeypatch.setattr(mailer, "_sender", lambda: ("Outreach", "no-reply@example.com"))
    monkeypatch.setattr(mailer, "_send_sync", lambda msg: sent.append(msg))

    async def _bounced(_addr):
        return bounced

    monkeypatch.setattr(mailer, "_hard_bounced", _bounced)


async def test_the_same_email_goes_to_one_address_three_times_an_hour(monkeypatch):
    sent = []
    _stub(monkeypatch, sent)
    results = [await mailer.send_system_email("limit-test@b.co", "Your code", "<p>1</p>", "1") for _ in range(4)]
    assert [r["ok"] for r in results] == [True, True, True, False] and len(sent) == 3
    assert (await mailer.send_system_email("limit-test@b.co", "Another subject", "<p>1</p>", "1"))["ok"]


async def test_nothing_is_sent_to_an_address_that_hard_bounced(monkeypatch):
    sent = []
    _stub(monkeypatch, sent, bounced=True)
    res = await mailer.send_account_email("gone@b.co", "Your code", "<p>1</p>", "1")
    assert res["skipped"] and not sent


def test_a_no_reply_service_sends_system_mail_from_its_own_address(monkeypatch):
    for k, v in {"NOREPLY_MAIL_HOST": "smtp.svc.test", "NOREPLY_MAIL_USER": "u", "NOREPLY_MAIL_PASSWORD": "p",
                 "NOREPLY_MAIL_FROM": "no-reply@aivhub.com"}.items():
        monkeypatch.setenv(k, v)
    assert mailer.configured() and mailer._sender()[1] == "no-reply@aivhub.com"
