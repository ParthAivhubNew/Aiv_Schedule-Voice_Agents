"""The extension's LinkedIn calls through the one endpoint (/v1/run): a profile read, its email found once and charged once, the person
saved as a lead, and a company page matched by its website."""
import httpx
import pytest

pytestmark = [pytest.mark.db, pytest.mark.usefixtures("funded_house_org")]


def _http(token):
    from app.main import app

    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", headers={"Authorization": f"Bearer {token}"})


async def _key(admin_token):
    async with _http(admin_token) as c:
        r = await c.post("/api/developer/keys", json={"name": "Extension", "scopes": ["leads:search"], "live": True})
    assert r.status_code == 200, r.text
    return r.json()["secret"]


async def test_a_profile_is_read_its_email_found_once_and_the_person_saved(db, admin_token, monkeypatch):
    from app.models.models import BusinessRecord, LeadAccount
    from app.public_api import core
    from app.services import credits as K
    from app.services import enrichment_waterfall as EW
    from app.services import linkedin_people as LP

    asked = []

    async def finder(**kw):
        asked.append(kw)
        return {"found": True, "email": "ann@brightcafe.co.uk", "verification_status": "verified", "source": "cache", "cost_credits": 1}

    monkeypatch.setattr(EW, "lookup_person_waterfall", finder)
    core._WINDOWS.clear()
    LP._ORG_READS.clear()
    db.add(BusinessRecord(id="br_api_li", identity_hash="hapili", name="BRIGHT CAFE LIMITED", registration_number="00445792", status="Active",
                          confidence_tier="verified_registry", domain="brightcafe.co.uk", website="https://brightcafe.co.uk", phone="+441132000009"))
    await db.commit()
    await K.add_credits(db, "leadgen", 50, source="grant")
    await db.commit()
    key = await _key(admin_token)
    read = {"url": "https://www.linkedin.com/in/ann-lee", "name": "Ann Lee", "headline": "Director at Bright Cafe Limited", "location": "Leeds"}
    async with _http(key) as c:
        r = await c.post("/v1/run", json={"plugin": "leads", "action": "linkedin.person", "data": read})
        assert r.status_code == 200, r.text
        person = r.json()["person"]
        assert person["company"]["id"] == "br_api_li" and person["company"]["phone"] == "+441132000009" and person["email"] == ""
        e1 = (await c.post("/v1/run", json={"plugin": "leads", "action": "linkedin.person_email", "id": person["id"]})).json()
        e2 = (await c.post("/v1/run", json={"plugin": "leads", "action": "linkedin.person_email", "id": person["id"]})).json()
        saved = await c.post("/v1/run", json={"plugin": "leads", "action": "linkedin.person_save", "id": person["id"]})
        bad = await c.post("/v1/run", json={"plugin": "leads", "action": "linkedin.person", "data": {**read, "url": "https://www.linkedin.com/company/x"}})
        rules = (await c.post("/v1/run", json={"plugin": "leads", "action": "linkedin.rules"})).json()
    assert e1["found"] and e1["charged"] and e2["found"] and not e2["charged"] and len(asked) == 1
    assert saved.status_code == 200, saved.text
    lead = (await db.execute(__import__("sqlalchemy").select(LeadAccount))).scalars().all()
    assert [(a.name, a.contact_name, a.linkedin_url, a.business_record_id, a.email) for a in lead] == [
        ("BRIGHT CAFE LIMITED", "Ann Lee", "https://www.linkedin.com/in/ann-lee", "br_api_li", "ann@brightcafe.co.uk")]
    assert bad.status_code == 422
    assert rules["person"]["name"]


async def test_a_company_page_is_matched_by_its_website_and_keeps_the_page(db, admin_token):
    from app.models.models import BusinessRecord
    from app.public_api import core

    core._WINDOWS.clear()
    db.add(BusinessRecord(id="br_api_lic", identity_hash="hapilic", name="ACME TOOLS LIMITED", registration_number="00445793", status="Active",
                          confidence_tier="verified_registry", domain="acmetools.co.uk", website="https://acmetools.co.uk"))
    await db.commit()
    key = await _key(admin_token)
    async with _http(key) as c:
        r = await c.post("/v1/run", json={"plugin": "leads", "action": "linkedin.company",
                                           "data": {"url": "https://www.linkedin.com/company/acme-tools/about/", "name": "Acme Tools", "website": "https://www.acmetools.co.uk/"}})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["matched_by"] == "domain" and body["matches"][0]["id"] == "br_api_lic"
    await db.refresh(await db.get(BusinessRecord, "br_api_lic"))
    biz = await db.get(BusinessRecord, "br_api_lic")
    assert biz.raw_data["linkedin"]["company"]["url"] == "https://www.linkedin.com/company/acme-tools"


async def test_a_gmail_sender_is_matched_by_domain_but_never_by_free_mail(db, admin_token):
    from app.models.models import BusinessRecord, LeadAccount
    from app.public_api import core

    core._WINDOWS.clear()
    db.add(BusinessRecord(id="br_api_gm", identity_hash="hapigm", name="QUAY TOOLS LIMITED", registration_number="00445795", status="Active",
                          confidence_tier="verified_registry", domain="quaytools.co.uk"))
    db.add(LeadAccount(id="la_api_gm", name="QUAY TOOLS LIMITED", business_record_id="br_api_gm"))
    await db.commit()
    key = await _key(admin_token)
    async with _http(key) as c:
        r = await c.post("/v1/run", json={"plugin": "leads", "action": "email.sender", "data": {"email": "Sam@QuayTools.co.uk", "name": "Sam"}})
        free = await c.post("/v1/run", json={"plugin": "leads", "action": "email.sender", "data": {"email": "sam@gmail.com"}})
        bad = await c.post("/v1/run", json={"plugin": "leads", "action": "email.sender", "data": {"email": "nope"}})
    assert r.status_code == 200, r.text
    got = r.json()
    assert got["company"]["id"] == "br_api_gm" and got["saved"]["id"] == "la_api_gm" and got["journeys"] == [] and got["opted_out"] is False
    assert free.json()["company"] is None and free.json()["saved"] is None
    assert bad.status_code == 422


async def test_a_search_page_is_read_and_the_ticked_people_saved_into_a_list(db, admin_token):
    from app.models.models import BusinessRecord, LeadAccount
    from app.public_api import core
    from app.services import linkedin_people as LP

    core._WINDOWS.clear()
    LP._ORG_READS.clear()
    db.add(BusinessRecord(id="br_api_ls", identity_hash="hapils", name="HARBOUR FOODS LIMITED", registration_number="00445794", status="Active",
                          confidence_tier="verified_registry", domain="harbourfoods.co.uk"))
    await db.commit()
    key = await _key(admin_token)
    people = [{"url": "https://www.linkedin.com/in/cara-diaz", "name": "Cara Diaz", "headline": "Director at Harbour Foods Limited"},
              {"url": "https://www.linkedin.com/in/dan-ng", "name": "Dan Ng", "headline": "Looking for work"},
              {"url": "https://www.linkedin.com/company/not-a-person", "name": "Not A Person"}]
    async with _http(key) as c:
        r = await c.post("/v1/run", json={"plugin": "leads", "action": "linkedin.search", "data": {"url": "https://www.linkedin.com/search/results/people/", "people": people}})
        assert r.status_code == 200, r.text
        got = r.json()["people"]
        assert [(p["name"], p["company_known"]) for p in got] == [("Cara Diaz", True), ("Dan Ng", False)]
        r = await c.post("/v1/run", json={"plugin": "leads", "action": "linkedin.people_save", "data": {"ids": [p["id"] for p in got], "list_name": "Food directors"}})
    assert r.status_code == 200, r.text
    assert r.json() == {"added": 1, "matched": 0, "no_company": 1}
    leads = (await db.execute(__import__("sqlalchemy").select(LeadAccount))).scalars().all()
    assert [(a.name, a.contact_name, a.business_record_id) for a in leads] == [("HARBOUR FOODS LIMITED", "Cara Diaz", "br_api_ls")]


async def test_a_linkedin_task_is_found_on_its_profile_written_and_marked_done(db, admin_token, monkeypatch):
    from app.models.models import JourneyTask
    from app.public_api import core
    from app.services import email_writer as W

    async def fake_ask(db_, system, user, **kw):
        return {"text": "Hello Ann, happy to connect."}

    monkeypatch.setattr(W, "_ask", fake_ask)
    monkeypatch.setattr(W, "violations", lambda text, allowed, max_words=150: [])
    core._WINDOWS.clear()
    db.add(JourneyTask(id="jt_api_li", campaign_id="c_none", enrollment_id="en_none", kind="linkedin_task", linkedin_action="connect",
                       linkedin_slug="ann-lee", title="Send a connection request", contact="Ann Lee", status="open"))
    await db.commit()
    key = await _key(admin_token)
    async with _http(key) as c:
        found = (await c.post("/v1/run", json={"plugin": "leads", "action": "linkedin.tasks", "data": {"url": "https://uk.linkedin.com/in/Ann-Lee/"}})).json()
        drafted = await c.post("/v1/run", json={"plugin": "leads", "action": "linkedin.task_draft", "id": "jt_api_li", "data": {"page": {"url": "https://www.linkedin.com/in/ann-lee", "name": "Ann Lee", "headline": "Director"}}})
        done = await c.post("/v1/run", json={"plugin": "leads", "action": "linkedin.task_done", "id": "jt_api_li", "data": {"status": "done"}})
        again = (await c.post("/v1/run", json={"plugin": "leads", "action": "linkedin.tasks", "data": {"url": "https://www.linkedin.com/in/ann-lee"}})).json()
    assert [t["id"] for t in found["tasks"]] == ["jt_api_li"]
    assert drafted.status_code == 200, drafted.text
    assert drafted.json()["text"] == "Hello Ann, happy to connect."
    assert done.status_code == 200, done.text
    assert done.json()["task"]["status"] == "done" and again["tasks"] == []


async def test_the_record_shows_notes_lists_colleagues_and_a_flag_lands_on_the_timeline(db, admin_token):
    from app.models.models import BusinessRecord, LeadAccount, LinkedInPerson
    from app.public_api import core

    core._WINDOWS.clear()
    db.add(BusinessRecord(id="br_rec", identity_hash="hrec", name="ACME TOOLS LIMITED", status="Active", confidence_tier="verified_registry",
                          officers=[{"name": "JANE ROE", "role": "director"}, {"name": "OLD BOY", "role": "director", "resigned_on": "2020-01-01"}]))
    db.add(LeadAccount(id="acc_rec", name="ACME TOOLS LIMITED", business_record_id="br_rec", phone="+441132000123"))
    db.add(LinkedInPerson(slug="sam-lee", url="https://www.linkedin.com/in/sam-lee", name="Sam Lee", title="Sales Director", business_id="br_rec"))
    await db.commit()
    key = await _key(admin_token)
    async with _http(key) as c:
        run = lambda action, data: c.post("/v1/run", json={"plugin": "leads", "action": action, "data": data})
        lst = await c.post("/v1/run", json={"plugin": "leads", "action": "list.create", "data": {"name": "Toolmakers", "ids": ["acc_rec"]}})
        assert lst.status_code == 201, lst.text
        added = await run("lead.note_add", {"company_id": "br_rec", "text": "Owner wants a call in May."})
        assert added.status_code == 201, added.text
        flag = await run("lead.flag", {"account_id": "acc_rec", "field": "phone", "value": "+441132000123"})
        assert flag.status_code == 200, flag.text
        rec = await run("lead.record", {"company_id": "br_rec"})
        crm = await run("crm.push", {"account_id": "acc_rec", "provider": "hubspot"})
    assert rec.status_code == 200, rec.text
    out = rec.json()
    assert out["saved"]["id"] == "acc_rec" and [l["name"] for l in out["lists"]] == ["Toolmakers"]
    assert [n["text"] for n in out["notes"]] == ["Owner wants a call in May."]
    assert [(p["name"], p["on_record"]) for p in out["colleagues"]] == [("Sam Lee", False), ("JANE ROE", True)]
    assert any("reported the phone" in a["summary"] for a in out["activity"]) and out["crm"] == []
    assert crm.status_code == 400  # no CRM connected
    lead = await db.get(LeadAccount, "acc_rec")
    await db.refresh(lead)
    assert lead.verification["phone"]["state"] == "invalid"


async def test_a_logged_call_shows_on_the_record_with_why_now_signals_and_similar_companies(db, admin_token):
    from app.models.models import BusinessActivity, BusinessRecord, LeadAccount, LinkedInPerson

    from app.public_api import core

    core._WINDOWS.clear()
    db.add(BusinessRecord(id="br_call", identity_hash="hcall", name="LEEDS LOCKS LIMITED", status="Active", confidence_tier="verified_registry",
                          sic_codes="|80200|", postcode="LS1 4AP", officers=[{"name": "ANN NEW", "role": "director", "appointed_on": "2026-12-01"}]))
    db.add(BusinessRecord(id="br_twin", identity_hash="htwin", name="KIRKSTALL KEYS LIMITED", status="Active", confidence_tier="verified_registry",
                          sic_codes="|80200|", postcode="LS5 3HP"))
    db.add(LeadAccount(id="acc_call", name="LEEDS LOCKS LIMITED", business_record_id="br_call", linkedin_url="", phone="+441132000777"))
    db.add(LinkedInPerson(slug="kay-roe", url="https://www.linkedin.com/in/kay-roe", name="Kay Roe", title="Owner", business_id="br_call"))
    db.add(LeadAccount(id="acc_kay", name="LEEDS LOCKS LIMITED", linkedin_url="https://www.linkedin.com/in/kay-roe/"))
    await db.commit()
    key = await _key(admin_token)
    async with _http(key) as c:
        run = lambda action, data: c.post("/v1/run", json={"plugin": "leads", "action": action, "data": data})
        logged = await run("lead.call_log", {"company_id": "br_call", "outcome": "voicemail", "note": "Try after 2pm"})
        assert logged.status_code == 201, logged.text
        rec = (await run("lead.record", {"company_id": "br_call"})).json()
        similar = await run("company.similar", {"company_id": "br_call"})
        bad = await run("lead.call_log", {"company_id": "br_call", "outcome": "sold"})
    assert any("logged a call: Left voicemail. Try after 2pm" in a["summary"] for a in rec["activity"])
    assert [(p["name"], p["saved"]) for p in rec["colleagues"]][:1] == [("Kay Roe", True)]
    assert isinstance(rec["signals"], list) and rec["visits"] == []
    assert similar.status_code == 200, similar.text
    assert all(x["id"] != "br_call" for x in similar.json()["companies"])
    assert bad.status_code == 422
    acts = (await db.execute(__import__("sqlalchemy").select(BusinessActivity))).scalars().all()
    assert [(a.kind, a.outcome, a.business_id) for a in acts] == [("call", "voicemail", "br_call")]
