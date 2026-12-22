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


async def test_a_page_name_only_matches_a_company_of_that_whole_name(db, admin_token):
    from app.models.models import BusinessRecord
    from app.public_api import core

    core._WINDOWS.clear()
    db.add(BusinessRecord(id="br_cl", identity_hash="hcl", name="THE CLAUDE JESSETT TRUST COMPANY", status="Active", confidence_tier="verified_registry"))
    db.add(BusinessRecord(id="br_ac", identity_hash="hac", name="ACME WIDGETS LIMITED", status="Active", confidence_tier="verified_registry", domain="acme.co.uk"))
    await db.commit()
    async with _http(await _key(admin_token)) as c:
        look = lambda data: c.post("/v1/run", json={"plugin": "leads", "action": "company.lookup", "data": data})
        page = await look({"domain": "claude.ai", "name": "Claude"})
        typed = await look({"name": "Claude", "loose": 1})
        same = await look({"name": "Acme Widgets"})
        elsewhere = await look({"domain": "acme-widgets.com", "name": "Acme Widgets"})
    assert page.status_code == 200, page.text
    assert page.json()["matches"] == []
    assert [m["name"] for m in typed.json()["matches"]] == ["THE CLAUDE JESSETT TRUST COMPANY"]
    assert [m["name"] for m in same.json()["matches"]] == ["ACME WIDGETS LIMITED"]
    assert elsewhere.json()["matches"] == []  # that company has another website


async def test_a_social_site_is_never_the_company_and_a_page_number_finds_one(db, admin_token):
    from app.models.models import BusinessRecord
    from app.public_api import core

    core._WINDOWS.clear()
    db.add(BusinessRecord(id="br_yt", identity_hash="hyt", name="YOUTUBE LTD", status="Active", confidence_tier="verified_registry"))
    db.add(BusinessRecord(id="br_yp", identity_hash="hyp", name="DAVES VIDEOS LIMITED", status="Active", confidence_tier="verified_registry", domain="youtube.com"))
    db.add(BusinessRecord(id="br_nr", identity_hash="hnr", name="HARBOUR TRADING LIMITED", registration_number="00445796", status="Active", confidence_tier="verified_registry"))
    await db.commit()
    async with _http(await _key(admin_token)) as c:
        run = lambda action, data: c.post("/v1/run", json={"plugin": "leads", "action": action, "data": data})
        tube = await run("company.lookup", {"domain": "www.youtube.com", "name": "YouTube"})
        numbered = await run("company.lookup", {"domain": "harbourcafe.co.uk", "number": "445796"})
        on_directory = await run("company.lookup", {"domain": "yell.com", "number": "00445796"})
        mail = await run("email.sender", {"email": "noreply@youtube.com"})
    assert tube.status_code == 200 and tube.json()["matches"] == []
    assert numbered.json()["matched_by"] == "number" and numbered.json()["matches"][0]["id"] == "br_nr"
    assert on_directory.status_code == 200 and on_directory.json()["matches"] == []
    assert mail.json()["company"] is None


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
    assert rec["filled"] == {"website": False, "phone": False, "email": False, "description": False, "directors": True, "research": False}
    assert similar.status_code == 200, similar.text
    assert all(x["id"] != "br_call" for x in similar.json()["companies"])
    assert bad.status_code == 422
    acts = (await db.execute(__import__("sqlalchemy").select(BusinessActivity))).scalars().all()
    assert [(a.kind, a.outcome, a.business_id) for a in acts] == [("call", "voicemail", "br_call")]


async def test_a_reminder_a_deal_and_the_writing_kit_for_a_saved_lead(db, admin_token):
    from app.models.models import Deal, EmailTemplate, LeadAccount
    from app.public_api import core

    core._WINDOWS.clear()
    db.add(LeadAccount(id="acc_kit", name="ACME TOOLS LIMITED"))
    db.add(EmailTemplate(id="tpl_kit", name="Intro", subject="Quick question", body_text="Hi {{firstName}}"))
    await db.commit()
    key = await _key(admin_token)
    async with _http(key) as c:
        run = lambda action, data: c.post("/v1/run", json={"plugin": "leads", "action": action, "data": data})
        rem = await run("lead.followup", {"account_id": "acc_kit", "due_at": "2027-01-12T09:30:00Z", "what": "Chase the quote"})
        deal = await run("deal.create", {"account_id": "acc_kit", "name": "Rebuild", "value": 4800, "stage": "interested", "close_date": "2027-02-28"})
        kit = await run("email.kit", {"account_id": "acc_kit"})
        missing = await run("lead.followup", {"account_id": "acc_none", "due_at": "2027-01-12T09:30:00Z"})
    assert rem.status_code == 200, rem.text
    assert deal.status_code == 201, deal.text
    assert kit.status_code == 200 and [t["name"] for t in kit.json()["templates"]] == ["Intro"] and kit.json()["booking_link"].startswith("http") and kit.json()["crm"] == []
    assert missing.status_code == 404
    lead = await db.get(LeadAccount, "acc_kit")
    await db.refresh(lead)
    assert lead.next_action == "Chase the quote" and lead.next_action_at.year == 2027
    deals = (await db.execute(__import__("sqlalchemy").select(Deal))).scalars().all()
    assert [(d.name, d.lead_id) for d in deals] == [("Rebuild", "acc_kit")]


async def test_a_mobile_is_asked_for_then_arrives_by_the_signed_hook_and_is_charged_once(db, admin_token, monkeypatch):
    import httpx as _httpx

    from app.main import app
    from app.models.models import LinkedInPerson
    from app.public_api import core
    from app.services import apollo_pool
    from app.services import credits as K

    asked = []

    async def fake_call(client, method, url, json=None, **kw):
        asked.append(json)
        return type("R", (), {"status_code": 200, "json": lambda self: {"person": {"id": "x"}}})()

    monkeypatch.setattr(apollo_pool, "call", fake_call)
    core._WINDOWS.clear()
    db.add(LinkedInPerson(id="lp_mob", slug="mo-bile", url="https://www.linkedin.com/in/mo-bile", name="Mo Bile", first_name="Mo", last_name="Bile"))
    await db.commit()
    await K.add_credits(db, "leadgen", 50, source="grant")
    await db.commit()
    key = await _key(admin_token)
    async with _http(key) as c:
        first = (await c.post("/v1/run", json={"plugin": "leads", "action": "linkedin.person_phone", "id": "lp_mob"})).json()
        again = (await c.post("/v1/run", json={"plugin": "leads", "action": "linkedin.person_phone", "id": "lp_mob"})).json()
    assert first["pending"] and again["pending"] and len(asked) == 1 and asked[0]["reveal_phone_number"] is True
    hook = asked[0]["webhook_url"]
    path = hook[hook.index("/api/hooks/"):]
    payload = {"people": [{"id": "x", "phone_numbers": [{"sanitized_number": "+447700900456", "type_cd": "mobile"}]}]}
    async with _httpx.AsyncClient(transport=_httpx.ASGITransport(app=app), base_url="http://test") as anon:
        assert (await anon.post(path, json=payload)).json()["kept"] is True
        assert (await anon.post(path, json=payload)).json()["kept"] is True
        assert (await anon.post("/api/hooks/person-phone/forged", json=payload)).status_code == 404
    async with _http(key) as c:
        done = (await c.post("/v1/run", json={"plugin": "leads", "action": "linkedin.person_phone", "id": "lp_mob"})).json()
    assert done["found"] and done["phone"] == "+447700900456" and done["charged"] is False and len(asked) == 1


async def test_similar_people_are_the_same_kind_of_role_at_similar_companies(db, admin_token):
    from app.models.models import BusinessRecord, LeadAccount, LinkedInPerson
    from app.public_api import core

    core._WINDOWS.clear()
    db.add(BusinessRecord(id="br_me", identity_hash="hme", name="AIRE ACCOUNTS LIMITED", status="Active", confidence_tier="verified_registry", sic_codes="|69201|", postcode="LS1 4AP"))
    db.add(BusinessRecord(id="br_peer", identity_hash="hpeer", name="CALDER BOOKS LIMITED", status="Active", confidence_tier="verified_registry", sic_codes="|69201|", postcode="LS6 1AA",
                          officers=[{"name": "DEE DIRECTOR", "role": "director"}, {"name": "SID SEC", "role": "secretary"}, {"name": "OLD GONE", "role": "director", "resigned_on": "2020-01-01"}]))
    db.add(BusinessRecord(id="br_far", identity_hash="hfar", name="BRISTOL BOOKS LIMITED", status="Active", confidence_tier="verified_registry", sic_codes="|69201|", postcode="BS1 1AA"))
    db.add(LinkedInPerson(slug="fin-dir", url="https://www.linkedin.com/in/fin-dir", name="Fay Finance", title="Finance Director", business_id="br_peer"))
    db.add(LinkedInPerson(slug="ops-man", url="https://www.linkedin.com/in/ops-man", name="Oli Ops", title="Operations Manager", business_id="br_peer"))
    db.add(LinkedInPerson(slug="far-fd", url="https://www.linkedin.com/in/far-fd", name="Far Away", title="Finance Director", business_id="br_far"))
    db.add(LinkedInPerson(slug="gone", url="https://www.linkedin.com/in/gone", name="Hidden Person", title="Finance Director", business_id="br_peer", suppressed=True))
    db.add(LeadAccount(id="acc_fay", name="CALDER BOOKS LIMITED", linkedin_url="https://www.linkedin.com/in/fin-dir/"))
    await db.commit()
    async with _http(await _key(admin_token)) as c:
        run = lambda data: c.post("/v1/run", json={"plugin": "leads", "action": "people.similar", "data": data})
        fd = await run({"company_id": "br_me", "title": "Head of Finance"})
        bosses = (await run({"company_id": "br_me"})).json()["people"]
    assert fd.status_code == 200, fd.text
    got = fd.json()["people"]
    assert [(p["name"], p["saved"], p["on_record"]) for p in got] == [("Fay Finance", True, False)]
    assert got[0]["company_name"] == "CALDER BOOKS LIMITED"
    assert [p["name"] for p in bosses] == ["Fay Finance", "DEE DIRECTOR"]  # no title: directors; not the secretary or anyone who resigned


def test_linkedin_industry_becomes_trade_searches_most_exact_first():
    from app.public_api.leads import town_of, trade_phrases

    assert trade_phrases("Wholesale Building Materials") == ["Wholesale Building Materials", "Building Materials"]
    assert trade_phrases("Construction") == ["Construction"]
    assert trade_phrases("") == []
    assert town_of("Hull, East Yorkshire") == "Hull"


async def test_a_company_seen_only_on_linkedin_gets_similar_companies_and_their_directors_by_trade_and_town(db, admin_token):
    from app.models.models import BusinessRecord
    from app.public_api import core

    core._WINDOWS.clear()
    db.add(BusinessRecord(id="br_bm", identity_hash="hbm", name="HULL TIMBER LIMITED", status="Active", confidence_tier="verified_registry",
                          industry="Building materials", region="Hull", postcode="HU1 1AA", officers=[{"name": "TIM BER", "role": "director"}]))
    await db.commit()
    async with _http(await _key(admin_token)) as c:
        run = lambda action, data: c.post("/v1/run", json={"plugin": "leads", "action": action, "data": data})
        cos = await run("company.similar", {"company_id": "", "industry": "Wholesale Building Materials", "place": "Hull, East Yorkshire"})
        bosses = await run("people.similar", {"company_id": "", "industry": "Wholesale Building Materials", "place": "Hull, East Yorkshire"})
        none = await run("company.similar", {"company_id": ""})
    assert cos.status_code == 200, cos.text
    assert [x["name"] for x in cos.json()["companies"]] == ["HULL TIMBER LIMITED"]
    assert [p["name"] for p in bosses.json()["people"]] == ["TIM BER"]
    assert none.json()["companies"] == []


async def test_with_nobody_in_that_role_nearby_the_directors_of_similar_companies_are_given_instead(db, admin_token):
    from app.models.models import BusinessRecord
    from app.public_api import core

    core._WINDOWS.clear()
    db.add(BusinessRecord(id="br_it", identity_hash="hit", name="READING DATA LIMITED", status="Active", confidence_tier="verified_registry", sic_codes="|62012|", postcode="RG1 1AA"))
    db.add(BusinessRecord(id="br_it2", identity_hash="hit2", name="THAMES BI LIMITED", status="Active", confidence_tier="verified_registry", sic_codes="|62012|", postcode="RG2 2AA",
                          officers=[{"name": "RAJ BOSS", "role": "director"}]))
    await db.commit()
    async with _http(await _key(admin_token)) as c:
        got = await c.post("/v1/run", json={"plugin": "leads", "action": "people.similar", "data": {"company_id": "br_it", "title": "Head of IT Operation"}})
        draft = await c.post("/v1/run", json={"plugin": "leads", "action": "linkedin.draft", "data": {"page": {"url": "https://www.linkedin.com/in/x"}}})
    assert got.status_code == 200, got.text
    assert got.json()["role_matched"] is False
    assert [p["name"] for p in got.json()["people"]] == ["RAJ BOSS"]
    assert draft.status_code == 422  # the page doesn't show who it is yet


async def test_a_web_found_copy_uses_its_register_record_and_looks_further_than_its_own_area(db, admin_token):
    from app.models.models import BusinessRecord
    from app.public_api import core

    core._WINDOWS.clear()
    db.add(BusinessRecord(id="br_web", identity_hash="hweb", name="AIVHUB LTd", confidence_tier="llm_fallback"))
    db.add(BusinessRecord(id="br_reg", identity_hash="hreg", name="AIVHUB LTD", status="Active", registration_number="09941441",
                          confidence_tier="verified_registry", sic_codes="|62012|", postcode="SW1A 1AA"))
    db.add(BusinessRecord(id="br_far", identity_hash="hfar", name="LEEDS CODE LIMITED", status="Active", confidence_tier="verified_registry",
                          sic_codes="|62012|", postcode="LS1 1AA", officers=[{"name": "ANA LEED", "role": "director"}]))
    await db.commit()
    async with _http(await _key(admin_token)) as c:
        cos = await c.post("/v1/run", json={"plugin": "leads", "action": "company.similar", "data": {"company_id": "br_web"}})
        bosses = await c.post("/v1/run", json={"plugin": "leads", "action": "people.similar", "data": {"company_id": "br_web"}})
    assert cos.status_code == 200, cos.text
    assert [x["name"] for x in cos.json()["companies"]] == ["LEEDS CODE LIMITED"]
    assert [p["name"] for p in bosses.json()["people"]] == ["ANA LEED"]


async def test_a_lead_gets_an_owner_and_follow_ups_can_be_listed_and_done(db, admin_token):
    from datetime import datetime, timedelta

    from sqlalchemy import select

    from app.models.models import LeadAccount, Operator
    from app.public_api import core

    core._WINDOWS.clear()
    team = (await db.execute(select(Operator).where(Operator.is_active.is_(True)))).scalars().all()
    boss = team[0]
    now = datetime.utcnow()
    db.add_all([LeadAccount(id="acc_late", name="LATE LTD", next_action_at=now - timedelta(days=1), next_action="Call back"),
                LeadAccount(id="acc_soon", name="SOON LTD", next_action_at=now + timedelta(days=3), next_action="Send quote"),
                LeadAccount(id="acc_far", name="FAR LTD", next_action_at=now + timedelta(days=40)),
                LeadAccount(id="acc_none", name="NONE LTD")])
    await db.commit()
    async with _http(await _key(admin_token)) as c:
        run = lambda action, data, id=None: c.post("/v1/run", json={"plugin": "leads", "action": action, "data": data, "id": id})
        owned = await run("lead.owner", {"account_id": "acc_late", "owner_id": boss.id})
        stranger = await run("lead.owner", {"account_id": "acc_late", "owner_id": "op_not_here"})
        week = (await run("followup.list", {"who": "everyone", "when": "week"})).json()["data"]
        late = (await run("followup.list", {"who": "everyone", "when": "overdue"})).json()["data"]
        done = await run("followup.done", {}, "acc_late")
        after = (await run("followup.list", {"who": "everyone", "when": "all"})).json()["data"]
        rec = (await run("lead.record", {"account_id": "acc_late"})).json()
    assert owned.status_code == 200, owned.text
    assert owned.json()["owner"]["id"] == boss.id and any(t["id"] == boss.id for t in owned.json()["team"])
    assert stranger.status_code == 422
    assert [(x["name"], x["overdue"]) for x in week] == [("LATE LTD", True), ("SOON LTD", False)]
    assert week[0]["owner"] == (boss.name or boss.username) and [x["name"] for x in late] == ["LATE LTD"]
    assert done.status_code == 200 and [x["name"] for x in after] == ["SOON LTD", "FAR LTD"]
    assert rec["saved"]["owner"]["id"] == boss.id and rec["saved"]["next_action_at"] is None
    assert any("Done: Call back" in a["summary"] for a in rec["activity"])
