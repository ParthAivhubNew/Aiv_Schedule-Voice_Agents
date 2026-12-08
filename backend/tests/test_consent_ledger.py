"""The consent ledger: a web form cannot be sent without the box ticked and leaves a full proof line; any consent written anywhere leaves a
line; a campaign emails a sole trader only on a ledger line, and an unsubscribe ends it; administrators read and export the history."""
import asyncio
from datetime import datetime

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select, text

from app.core.tenancy import org_scope
from app.models.models import ConsentLedger, EmailSuppression, InboundForm, InboundSubmission, LeadAccount
from app.services import consent_ledger as CL
from app.services import inbound_forms as IF
from app.services import journeys as J

pytestmark = pytest.mark.db


def sole_trader(lead_id="acc_s1", email="sam@samsplumbing.co.uk", **kw):
    return LeadAccount(id=lead_id, name="Sam the Plumber", email=email, verification={"verdict": "person"}, **kw)


async def decide(db, lead_id):
    accounts, records = await J._eligibility_inputs(db, [{"lead_id": lead_id}])
    return J.eligible_person(accounts[lead_id], records, {"email": accounts[lead_id].email})


async def test_a_form_answer_needs_the_box_ticked_and_leaves_a_proof_line(db, monkeypatch):
    from app.api import inbound_forms as API

    async def mail_ok(domain):
        return True

    monkeypatch.setattr(IF, "has_mail_server", mail_ok)
    fields = IF.clean_fields([{"id": "name", "type": "name", "label": "Name", "required": True}, {"id": "email", "type": "email", "label": "Email"}])
    db.add(InboundForm(id="frm_c", name="Contact", fields=fields, published_fields=fields, status="published", public_key="c" * 24, schema_version=3,
                       settings=IF.clean_settings({"list_name": "Web leads", "consent_text": "I agree to hear from Acme by email.",
                                                   "privacy_url": "https://acme.example/privacy"})))
    await db.commit()
    app = FastAPI()
    app.include_router(API.public_router)
    url = "/f/" + "c" * 24 + "/submit"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app, client=("203.0.113.9", 4000)), base_url="http://t") as c:
        page = await c.get("/f/" + "c" * 24 + "/page")
        assert 'id="q__consent"' in page.text and "checked" not in page.text.split('id="q__consent"')[1].split(">")[0]  # a box, never pre-ticked
        assert "I agree to hear from Acme by email." in page.text and 'href="https://acme.example/privacy"' in page.text
        no = await c.post(url, json={"name": "Sam", "email": "sam@samsplumbing.co.uk"}, headers={"user-agent": "TestBrowser/1"})
        assert no.status_code == 422 and "_consent" in no.json()["errors"]
        ok = await c.post(url, json={"name": "Sam", "email": "sam@samsplumbing.co.uk", "_consent": True}, headers={"user-agent": "TestBrowser/1"})
        assert ok.status_code == 200
    await asyncio.sleep(2.5)  # the background review approves it
    with org_scope("org_default"):
        assert len((await db.execute(select(InboundSubmission))).scalars().all()) == 1  # the unticked answer saved nothing
        lead = (await db.execute(select(LeadAccount))).scalars().one()
        assert lead.consent_basis == "opted_in"
        lines = (await db.execute(select(ConsentLedger))).scalars().all()
        assert len(lines) == 1  # one act, one line (the account hook did not log it again)
        line = lines[0]
        assert (line.event, line.source, line.form_id, line.lead_id) == ("granted", "form", "frm_c", lead.id)
        assert line.wording == "I agree to hear from Acme by email." and line.privacy_url == "https://acme.example/privacy"
        assert line.ip == "203.0.113.9" and line.user_agent == "TestBrowser/1" and line.source_ref.startswith("sub_") and line.address == "sam@samsplumbing.co.uk"


async def test_consent_given_any_other_way_leaves_a_line_and_a_campaign_may_then_email_a_sole_trader(db):
    with org_scope("org_default"):
        db.add(sole_trader())
        await db.commit()
        assert (await decide(db, "acc_s1"))["email"] is False  # a sole trader with no consent: reached another way
        acc = await db.get(LeadAccount, "acc_s1")
        acc.consent_basis = "opted_in"  # whoever writes it, the hook logs it
        await db.commit()
        lines = (await db.execute(select(ConsentLedger))).scalars().all()
        assert [(x.event, x.source, x.basis) for x in lines] == [("granted", "account", "opted_in")]
        assert (await decide(db, "acc_s1"))["email"] is True


async def test_a_consent_with_no_ledger_line_does_not_send_and_an_unsubscribe_ends_it(db):
    with org_scope("org_default"):
        db.add(sole_trader(consent_basis=""))
        await db.commit()
        acc = await db.get(LeadAccount, "acc_s1")
        acc.consent_basis = "opted_in"
        await db.commit()
        assert (await decide(db, "acc_s1"))["email"] is True
        await db.execute(text("DELETE FROM consent_ledger"))  # a consent basis on the account that no record backs
        await db.commit()
        assert (await decide(db, "acc_s1"))["email"] is False
        db.add(CL.line(event="granted", lead_id="acc_s1", address="sam@samsplumbing.co.uk", basis="opted_in", source="form", at=datetime(2026, 1, 1)))
        await db.commit()
        assert (await decide(db, "acc_s1"))["email"] is True
        db.add(EmailSuppression(id="sup1", org_id="org_default", email="sam@samsplumbing.co.uk", reason="unsubscribe", source="link"))
        await db.commit()
        newest = (await CL.newest_by_company(db, [await db.get(LeadAccount, "acc_s1")]))["acc_s1"]
        assert newest.event == "unsubscribed" and newest.source == "unsubscribe"
        assert (await decide(db, "acc_s1"))["email"] is False  # the unsubscribe is the newest line


async def test_administrators_read_and_export_the_history_and_others_cannot(client, db):
    with org_scope("org_default"):
        db.add(sole_trader())
        await db.commit()
        acc = await db.get(LeadAccount, "acc_s1")
        acc.consent_basis = "existing_customer"
        await db.commit()
    got = await client.get("/api/leads/consent/history", params={"lead_id": "acc_s1"})
    assert got.status_code == 200 and got.json()["count"] == 1 and got.json()["lines"][0]["basis"] == "existing_customer"
    csv = await client.get("/api/leads/consent/history", params={"lead_id": "acc_s1", "format": "csv"})
    assert csv.headers["content-type"].startswith("text/csv") and csv.text.splitlines()[0].startswith("when,event,channel")
    assert (await client.get("/api/leads/consent/history")).status_code == 400  # say which company
    assert "=" not in CL.to_csv([{**CL.view(CL.line(event="granted", wording="=HYPERLINK(1)")), "at": ""}]).split("\n")[1].split(",")[11][:1]  # a formula is neutralised


async def test_a_staff_member_without_admin_rights_is_refused(db):
    from tests.conftest import make_user

    _op, token = await make_user(db, "advisor1", "Operator")
    from app.main import app

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", headers={"Authorization": f"Bearer {token}"}) as c:
        assert (await c.get("/api/leads/consent/history", params={"lead_id": "x"})).status_code in (403, 404)
