"""Answers from forms already on an organisation's own website: what is read, what is refused, and how an answer names the visitor."""
import asyncio
import json

import httpx
import pytest
from sqlalchemy import select

from app.services import site_forms as SF
from app.services import site_visits as SV


def _f(k, v, l="", t="text", a=""):
    return {"k": k, "v": v, "l": l, "t": t, "a": a}


ANSWER = [_f("firstname", "Ann"), _f("lastname", "Lee"), _f("your-email", "Ann@BrightCafe.co.uk", t="email"), _f("tel", "+44 20 7123 0958", t="tel"),
          _f("company", "Bright Cafe"), _f("teamSize", "11-50", "Team size"), _f("msg", "Please call", "Message *", "textarea")]


def test_a_forms_questions_are_matched_to_lead_details():
    email, fields, answers = SF.read_answer(ANSWER)
    assert email == "ann@brightcafe.co.uk"
    by = {f["maps_to"]: answers[f["id"]] for f in fields}
    assert by["contact_name"] == "Ann Lee" and by["name"] == "Bright Cafe" and by["phone"] == "+44 20 7123 0958" and by["notes"] == "Please call"
    assert by["custom:teamsize"] == "11-50"
    assert [f["type"] for f in fields].count("email") == 1


def test_lookalike_questions_are_not_mistaken_for_lead_details():
    _, fields, _ = SF.read_answer([_f("email", "a@b.co.uk"), _f("company_size", "10"), _f("username", "ann1"), _f("event_name", "Expo")])
    assert {f["maps_to"] for f in fields} == {"email", "custom:company_size", "custom:username", "custom:event_name"}


@pytest.mark.parametrize("extra", [_f("pw", "x", t="password"), _f("password", "x"), _f("cardNumber", "1"), _f("n", "1", a="cc-number", l="Card number"), _f("cvv", "123")])
def test_forms_with_a_password_or_card_are_never_read(extra):
    assert SF.read_answer(ANSWER + [extra]) is None


def test_private_answers_are_left_out_and_an_email_is_needed():
    _, _, answers = SF.read_answer(ANSWER + [_f("ni", "QQ123456C", "National Insurance"), _f("ref", "4111 1111 1111 1111"), _f("dob", "1.1.1990")])
    assert not {"ni", "ref", "dob"} & set(answers)
    assert SF.read_answer([_f("name", "Ann")]) is None and SF.read_answer("x") is None


def test_one_form_keeps_one_key_across_embeds_and_visits():
    guid = "1f2e3d4c-aaaa-bbbb-cccc-0123456789ab"
    assert SF.form_key("a.uk", {"id": f"hsForm_{guid}_4411"}, []) == SF.form_key("a.uk", {"id": guid}, [])
    assert SF.form_key("a.uk", {"id": "f-1766000000"}, []) == SF.form_key("a.uk", {"id": "f-1766999999"}, [])
    assert SF.form_key("a.uk", {"id": "x"}, []) != SF.form_key("b.uk", {"id": "x"}, [])


def test_the_snippet_reads_forms_only_when_switched_on():
    assert 'FORM = ""' in SV.script("st_abc12345") and "/api/v/st_abc12345/form" in SV.script("st_abc12345", True)


def _http():
    from app.main import app

    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


@pytest.fixture
def quiet(monkeypatch):
    """No background review: each test approves by itself."""
    from app.public_api import core
    from app.services import inbound_forms as IF

    core._WINDOWS.clear()
    monkeypatch.setattr(IF, "start_review", lambda *_: None)
    monkeypatch.setattr(IF, "maybe_sweep", lambda: None)


def _body(fields=None, vid="v1", url="https://www.acme.co.uk/contact?token=x", form=None):
    return json.dumps({"vid": vid, "url": url, "form": form or {"id": "contact", "title": "Talk to us"}, "fields": fields or ANSWER})


async def _on(client):
    r = await client.put("/api/site/tracker", json={"domains": ["acme.co.uk"]})
    assert r.json()["capture_forms"] is False
    r = await client.put("/api/site/tracker", json={"capture_forms": True})
    assert r.json()["domains"] == ["acme.co.uk"] and r.json()["capture_forms"] is True
    return r.json()["key"]


@pytest.mark.db
async def test_an_answer_names_the_visitors_earlier_visits_and_becomes_a_lead_without_consent(client, db, quiet):
    from app.core.tenancy import org_scope
    from app.models.models import ConsentLedger, LeadAccount

    key = await _on(client)
    async with _http() as c:
        await c.post(f"/api/v/{key}/hit", content='{"vid":"v1","url":"https://acme.co.uk/pricing"}')
        await c.post(f"/api/v/{key}/hit", content='{"vid":"v2","url":"https://acme.co.uk/"}')
        assert (await client.get("/api/site/visitors")).json()["anonymous_visitors"] == 2
        assert (await c.post(f"/api/v/{key}/form", content=_body())).status_code == 204
    form = (await client.get("/api/inbound/forms")).json()["forms"][0]
    assert (form["kind"], form["status"], form["name"], form["page_url"]) == ("site", "collecting", "Talk to us", "https://www.acme.co.uk/contact")
    sub = (await client.get("/api/inbound/submissions")).json()["submissions"][0]
    assert sub["status"] == "pending" and sub["page"] == "https://www.acme.co.uk/contact" and sub["consent"] == {}
    seen = (await client.get("/api/site/visitors")).json()
    assert seen["anonymous_visitors"] == 1 and seen["known"][0]["email"] == "ann@brightcafe.co.uk" and seen["known"][0]["pages"] == ["https://acme.co.uk/pricing"]

    lead_id = (await client.post(f"/api/inbound/submissions/{sub['id']}/approve")).json()["lead_id"]
    async with _http() as c:
        await c.post(f"/api/v/{key}/hit", content='{"vid":"v1","url":"https://acme.co.uk/about"}')
    known = (await client.get("/api/site/visitors")).json()["known"]
    assert len(known) == 1 and known[0]["lead_id"] == lead_id and known[0]["views"] == 2 and known[0]["company"] == "Bright Cafe"
    with org_scope("org_default"):
        lead = await db.get(LeadAccount, lead_id)
        assert lead.contact_name == "Ann Lee" and lead.source == "inbound_form" and lead.consent_basis != "opted_in"
        assert (await db.execute(select(ConsentLedger))).scalars().all() == []


@pytest.mark.db
async def test_a_second_try_completes_the_first_even_after_it_was_saved(client, db, quiet):
    from app.core.tenancy import org_scope
    from app.models.models import LeadAccount

    key = await _on(client)
    async with _http() as c:
        await c.post(f"/api/v/{key}/form", content=_body([_f("email", "ann@brightcafe.co.uk")]))
        sub = (await client.get("/api/inbound/submissions")).json()["submissions"][0]
        lead_id = (await client.post(f"/api/inbound/submissions/{sub['id']}/approve")).json()["lead_id"]
        await c.post(f"/api/v/{key}/form", content=_body())
    subs = (await client.get("/api/inbound/submissions")).json()["submissions"]
    assert len(subs) == 1 and subs[0]["answers"]["tel"] == "+44 20 7123 0958"
    with org_scope("org_default"):
        assert (await db.get(LeadAccount, lead_id)).phone == "+44 20 7123 0958"


@pytest.mark.db
async def test_what_is_not_taken(client, db, quiet, monkeypatch):
    key = await _on(client)
    async with _http() as c:
        await c.post(f"/api/v/{key}/form", content=_body(url="https://evil.com/contact"))
        await c.post(f"/api/v/{key}/form", content=_body(ANSWER + [_f("password", "x")]))
        assert (await c.post(f"/api/v/{key}/form", content="[]")).status_code == 400
        assert (await c.post(f"/api/v/{key}/form", content="x" * 30_000)).status_code == 413
        assert (await c.post("/api/v/st_nosuchkey123/form", content="{}")).status_code == 404
        assert (await client.get("/api/inbound/forms")).json()["forms"] == []

        monkeypatch.setattr(SF, "MAX_SITE_FORMS", 1)
        await c.post(f"/api/v/{key}/form", content=_body())
        await c.post(f"/api/v/{key}/form", content=_body(form={"id": "other"}))
        forms = (await client.get("/api/inbound/forms")).json()["forms"]
        assert len(forms) == 1
        fid = forms[0]["id"]

        assert (await client.post(f"/api/inbound/forms/{fid}/publish")).status_code == 400
        assert (await client.post(f"/api/inbound/forms/{fid}/collect", json={"on": False})).json()["status"] == "paused"
        await c.post(f"/api/v/{key}/form", content=_body([_f("email", "bob@other.co.uk")]))
        assert (await c.get(f"/api/f/{forms[0]['public_key']}/page")).status_code == 404
        await client.post(f"/api/inbound/forms/{fid}/collect", json={"on": True})
        await client.put("/api/site/tracker", json={"capture_forms": False})
        await c.post(f"/api/v/{key}/form", content=_body([_f("email", "bob@other.co.uk")]))
    assert [s["email"] for s in (await client.get("/api/inbound/submissions")).json()["submissions"]] == ["ann@brightcafe.co.uk"]


@pytest.mark.db
async def test_two_first_answers_at_once_make_one_form(client, db, quiet):
    key = await _on(client)
    async with _http() as c:
        await asyncio.gather(*(c.post(f"/api/v/{key}/form", content=_body([_f("email", f"p{i}@brightcafe.co.uk")], vid=f"v{i}")) for i in range(4)))
    forms = (await client.get("/api/inbound/forms")).json()["forms"]
    assert len(forms) == 1 and forms[0]["submissions"] == 4


@pytest.mark.db
async def test_a_visit_named_by_a_campaign_email_keeps_its_name(client, db, quiet):
    from app.core.tenancy import org_scope
    from app.models.models import EmailCampaign, EmailEnrollment, LeadAccount

    key = await _on(client)
    with org_scope("org_default"):
        db.add(LeadAccount(id="la_sf", name="First Co"))
        db.add(EmailCampaign(id="c_sf", name="Spring"))
        await db.flush()
        db.add(EmailEnrollment(id="en_sf", campaign_id="c_sf", email="first@first.co.uk", lead_id="la_sf", status="active"))
        await db.commit()
    async with _http() as c:
        await c.post(f"/api/v/{key}/hit", content=json.dumps({"vid": "v1", "tag": SV.visit_tag("en_sf"), "url": "https://acme.co.uk/"}))
        await c.post(f"/api/v/{key}/form", content=_body())
    assert [k["email"] for k in (await client.get("/api/site/visitors")).json()["known"]] == ["first@first.co.uk"]


@pytest.mark.db
async def test_the_migration_can_run_twice(db):
    from app.core.migrations import _site_forms
    from app.database import engine

    for _ in range(2):
        async with engine.begin() as conn:
            await _site_forms(conn)
