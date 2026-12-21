"""Logo removal by email: which emails count, who may ask for which site, and what happens. No database or network."""
from app.services import logo_takedown as LT
from app.services.mail_transport import Incoming, parse_message


def _mail(frm="legal@acme.co.uk", subject="Please remove our logo", text="Please stop showing our logo.", **kw):
    return Incoming(uid=1, from_addr=frm, subject=subject, text=text, **kw)


def test_only_a_persons_request_about_a_logo_counts():
    assert LT.is_request(_mail())
    assert LT.is_request(_mail(subject="Logo", text="Kindly take it down from your site."))
    assert not LT.is_request(_mail(subject="Hello", text="Can we book a demo?"))
    assert not LT.is_request(_mail(subject="Hello", text="Remove me from your list."))  # an unsubscribe, not a logo
    assert not LT.is_request(_mail(auto_submitted=True))
    assert not LT.is_request(_mail(is_bounce=True))
    assert not LT.is_request(_mail(warmup_id="w1"))


def test_the_sender_can_only_ask_for_their_own_site():
    assert LT.site_of_domain("mail.acme.co.uk") == "acme.co.uk"
    assert LT.site_of_domain("eu.acme.com") == "acme.com"
    assert LT.sender_site("legal@mail.acme.co.uk") == "acme.co.uk"
    assert LT.sender_site("someone@gmail.com") == ""
    assert LT.decide(_mail(frm="someone@gmail.com")) == ("unverified", [], [])


def test_a_request_blocks_the_senders_site_and_its_named_sub_sites_only():
    m = _mail(text="Remove our logo from acme.co.uk and shop.acme.co.uk, and also rival.com. See logo.png. Thanks, legal@acme.co.uk")
    action, mine, others = LT.decide(m, own_site="ourapp.com")
    assert action == "block"
    assert mine == ["acme.co.uk", "shop.acme.co.uk"]
    assert others == ["rival.com"]


def test_a_forged_sender_is_not_trusted():
    assert LT.forged("mx.example; dmarc=fail header.from=acme.co.uk")
    assert LT.forged("spf=fail smtp.mailfrom=acme.co.uk")
    assert not LT.forged("spf=fail smtp.mailfrom=acme.co.uk; dkim=pass header.d=acme.co.uk")
    assert not LT.forged("")
    assert LT.decide(_mail(auth_results="dmarc=fail"))[0] == "unverified"


def test_the_receiving_servers_verdict_is_read_from_the_email():
    raw = (b"Authentication-Results: mx.ourapp.com; dmarc=fail header.from=acme.co.uk\r\n"
           b"From: Legal <legal@acme.co.uk>\r\nTo: hello@ourapp.com\r\nSubject: Remove our logo\r\n\r\nPlease remove our logo.\r\n")
    m = parse_message(raw, 7)
    assert "dmarc=fail" in m.auth_results and LT.decide(m)[0] == "unverified"


async def test_process_blocks_and_confirms_and_never_answers_itself(monkeypatch):
    from app.services import logo_job as LJ
    from app.services import mail_transport as T

    blocked, sent = [], []

    async def fake_block(db, host, reason, by):
        blocked.append((host, by))

    async def fake_send(settings, msg):
        sent.append(msg)

    class _Db:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def commit(self):
            pass

    import app.database as D

    monkeypatch.setattr(LJ, "block", fake_block)
    monkeypatch.setattr(T, "send", fake_send)
    monkeypatch.setattr(D, "AsyncSessionLocal", lambda: _Db())
    saved = {"email": "hello@ourapp.com", "settings": {}}
    mails = [_mail(), _mail(frm="someone@gmail.com"), _mail(frm="hello@ourapp.com"), _mail(subject="Demo?", text="Book a call")]
    assert await LT.process(mails, saved) == 1
    assert blocked == [("acme.co.uk", "legal@acme.co.uk")]
    assert [m["To"] for m in sent] == ["legal@acme.co.uk", "someone@gmail.com"]
    assert all(m["Auto-Submitted"] == "auto-replied" for m in sent)
    assert "stopped showing the logo for acme.co.uk" in sent[0].get_content()
    assert "own website" in sent[1].get_content()
