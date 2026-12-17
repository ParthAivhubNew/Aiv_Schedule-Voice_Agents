"""Deals on the one pipeline (a booked meeting opens one; won or lost moves the company too), the report, and the one-way CRM sync: only
the organisation's own records go, values that may not leave the app are left out, and a second sync updates instead of adding."""
import json
import time

import httpx
import pytest

from app.services import crm_sync as CRM


def test_the_crm_sign_in_state_is_signed_names_the_organisation_and_expires():
    s = CRM.make_state("org_a", "salesforce", now=1000)
    assert CRM.read_state(s, now=1100) == ("org_a", "salesforce")
    assert CRM.read_state(s.replace("org_a", "org_b"), now=1100) == ("", "")
    assert CRM.read_state(s, now=1000 + 901) == ("", "")
    assert CRM.read_state("junk") == ("", "")


@pytest.mark.db
async def test_a_booked_meeting_opens_a_deal_and_won_moves_the_company(client, db):
    from app.core.tenancy import org_scope
    from app.models.models import Deal, LeadAccount
    from app.services import deals as D

    with org_scope("org_default"):
        db.add(LeadAccount(id="la_d1", name="Bright Cafe"))
        await db.commit()
        d = await D.from_meeting(db, {"id": "mt_1", "lead_id": "la_d1"})
        again = await D.from_meeting(db, {"id": "mt_2", "lead_id": "la_d1"})
        await db.commit()
    assert d.stage == "meeting" and d.source == "meeting" and again.id == d.id
    assert (await db.get(LeadAccount, "la_d1")).stage == "meeting"
    r = await client.patch(f"/api/deals/{d.id}", json={"stage": "won", "value": 4200})
    assert r.status_code == 200, r.text
    db.expire_all()
    assert (await db.get(LeadAccount, "la_d1")).stage == "won"
    assert (await client.post("/api/deals", json={"lead_id": "nope"})).status_code == 422
    assert (await client.post("/api/deals", json={"lead_id": "la_d1", "stage": "imaginary"})).status_code == 422
    rep = (await client.get("/api/deals/report")).json()
    assert rep["won"] == 1 and rep["won_value"] == 4200 and rep["win_rate"] == 100 and rep["won_by_source"][0]["source"] == "meeting"
    assert await D.from_meeting(db, {"lead_id": ""}) is None
    assert len((await db.execute(__import__("sqlalchemy").select(Deal))).scalars().all()) == 1


@pytest.mark.db
async def test_a_sync_sends_owned_records_leaves_out_restricted_values_and_updates_next_time(db, monkeypatch):
    from app.core.tenancy import org_scope
    from app.models.models import ContactEvent, CrmLink, LeadAccount
    from app.services import credits as K
    from app.services.secret_box import seal_secret

    sent = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content or b"{}")
        sent.append((request.method, request.url.path, body))
        if request.method == "POST":
            return httpx.Response(201, json={"id": f"sf_{len(sent)}"})
        return httpx.Response(204)

    with org_scope("org_default"):
        db.add(LeadAccount(id="la_c1", name="Harbour Foods", website="https://harbour.co.uk", phone="0113 200 0000", contact_name="Cara Diaz",
                           contact_title="Director", email="cara@harbour.co.uk", field_sources={"phone": "apollo"}))
        db.add(ContactEvent(id="ce_1", lead_id="la_c1", kind="call", summary="Spoke to Cara"))
        await K._put_doc(db, "crm:org_default:salesforce", {"access": seal_secret("tok"), "refresh": seal_secret("r"), "instance_url": "https://acme.my.salesforce.com",
                                                             "expires_at": time.time() + 3600})
        await db.commit()
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            first = await CRM.sync(db, "org_default", "salesforce", http=http)
            await db.commit()
            second = await CRM.sync(db, "org_default", "salesforce", http=http)
            await db.commit()
    assert first == {"company": 1, "contact": 1, "activity": 1} and second == {"company": 1, "contact": 1}
    account = sent[0]
    assert account[0] == "POST" and account[1].endswith("/sobjects/Account") and account[2]["Name"] == "Harbour Foods"
    assert "Phone" not in account[2] and account[2]["Website"] == "https://harbour.co.uk"
    contact = sent[1][2]
    assert contact["LastName"] == "Diaz" and contact["Email"] == "cara@harbour.co.uk" and contact["AccountId"] == "sf_1" and "Phone" not in contact
    assert [m for m, _, _ in sent[3:]] == ["PATCH", "PATCH"]
    links = (await db.execute(__import__("sqlalchemy").select(CrmLink))).scalars().all()
    assert sorted((x.kind, x.status) for x in links) == [("activity", "synced"), ("company", "synced"), ("contact", "synced")]
