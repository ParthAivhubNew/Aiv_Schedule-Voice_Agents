"""The shared LinkedIn people store: what a page read may set, and the guards against a bad or scripted read. No database needed."""
from types import SimpleNamespace

from app.public_api import run as RUN
from app.services import linkedin_people as LP


def test_only_person_profiles_are_accepted_and_keyed_without_case():
    assert LP.profile_key("https://uk.linkedin.com/in/Ann-Lee-12/?trk=x") == ("ann-lee-12", "https://www.linkedin.com/in/Ann-Lee-12")
    assert LP.profile_key("https://www.linkedin.com/in/ren%C3%A9-dupont")[0] == "rené-dupont"
    assert LP.profile_key("https://www.linkedin.com/company/acme") == ("", "")
    assert LP.profile_key("https://evil.example/in/ann") == ("", "")
    assert LP.profile_key("https://www.linkedin.com/in/" + "a" * 120) == ("", "")


def test_a_read_is_cut_to_size_and_the_headline_gives_title_and_company():
    got = LP.clean_read({"name": "  Ann   Lee ", "headline": "Operations Director at Bright Cafe Ltd | Coffee", "location": "x" * 500,
                         "company_linkedin": "https://www.linkedin.com/company/bright-cafe/about/"})
    assert got["name"] == "Ann Lee"
    assert got["title"] == "Operations Director" and got["company_name"] == "Bright Cafe Ltd"
    assert len(got["location"]) == LP.FIELDS["location"]
    assert got["company_linkedin"] == "https://www.linkedin.com/company/bright-cafe"
    assert LP.clean_read({"company_linkedin": "https://www.linkedin.com/in/someone"})["company_linkedin"] == ""


def test_a_read_never_blanks_a_held_value_and_marks_what_it_set():
    person = SimpleNamespace(name="Ann Lee", first_name="Ann", last_name="Lee", headline="Director", title="Director",
                             company_name="Bright Cafe", company_linkedin="", location="Leeds", sources={"title": "licensed"})
    assert LP.merge_read(person, {"name": "", "headline": "", "title": "Managing Director", "company_name": "", "company_linkedin": "", "location": ""})
    assert person.company_name == "Bright Cafe" and person.location == "Leeds"
    assert person.title == "Managing Director" and person.sources["title"] == "page"
    assert not LP.merge_read(person, {"name": "Ann Lee", "headline": "", "title": "", "company_name": "", "company_linkedin": "", "location": ""})


def test_a_read_with_a_different_name_is_the_last_page_or_made_up_and_is_ignored():
    person = SimpleNamespace(name="Ann Lee", first_name="Ann", last_name="Lee", headline="Director", title="Director",
                             company_name="Bright Cafe", company_linkedin="", location="Leeds", sources={})
    assert not LP.merge_read(person, {"name": "Bob Ray", "headline": "Plumber", "title": "", "company_name": "Ray Ltd", "company_linkedin": "", "location": ""})
    assert person.headline == "Director" and person.company_name == "Bright Cafe"
    assert LP.merge_read(person, {"name": "Dr Ann Lee", "headline": "", "title": "", "company_name": "", "company_linkedin": "", "location": "York"})


def test_the_company_shown_on_the_profile_must_be_the_registered_one():
    assert LP.names_fit("Bright Cafe", "BRIGHT CAFE LIMITED")
    assert not LP.names_fit("Bright Cafe", "OLD EMPLOYER LTD")


def test_names_split_into_first_and_last():
    assert LP.split_name("Dr Ann Marie Lee") == ("Dr", "Lee")
    assert LP.split_name("Ann Lee (She/Her)") == ("Ann", "Lee")
    assert LP.split_name("Madonna") == ("Madonna", "")


def test_one_organisation_cannot_send_profiles_faster_than_a_person_reads():
    LP._ORG_READS.clear()
    assert all(LP.org_may_read("o1", 1000.0 + i * 0.1) for i in range(LP.ORG_READS_PER_MINUTE))
    assert not LP.org_may_read("o1", 1005.0)
    assert LP.org_may_read("o2", 1005.0)
    assert LP.org_may_read("o1", 1070.0)


def test_the_extension_reaches_the_linkedin_calls_through_the_one_endpoint():
    leads = RUN.ACTIONS["leads"]
    assert leads["linkedin.person"] == ("POST", "/leads/linkedin/people", False)
    assert leads["linkedin.person_email"][2] and leads["linkedin.person_save"][2]
    assert leads["linkedin.company"][0] == "POST" and leads["linkedin.rules"][0] == "GET"


# ── database ────────────────────────────────────────────────────────────────
import pytest  # noqa: E402


async def _allowed(db, item):
    return True, ""


@pytest.mark.db
async def test_a_read_person_is_shared_but_a_found_email_belongs_to_one_organisation(db, monkeypatch):
    from app.core.tenancy import org_scope
    from app.database import AsyncSessionLocal
    from app.models.models import BusinessRecord, CompanyContactPoint, LinkedInPerson
    from app.services import enrichment_waterfall as EW

    asked = []

    async def finder(**kw):
        asked.append(kw)
        return {"found": True, "email": "ann@brightcafe.co.uk", "verification_status": "verified", "source": "cache", "cost_credits": 1}

    monkeypatch.setattr(EW, "lookup_person_waterfall", finder)
    monkeypatch.setattr(__import__("app.services.credits", fromlist=["can_start"]), "can_start", _allowed)
    LP._ORG_READS.clear()
    db.add(BusinessRecord(id="br_li1", identity_hash="hli1", name="BRIGHT CAFE LIMITED", registration_number="00445791", status="Active",
                          confidence_tier="verified_registry", domain="brightcafe.co.uk", website="https://brightcafe.co.uk"))
    db.add(CompanyContactPoint(id="cp_li1", business_record_id="br_li1", kind="linkedin", value="https://www.linkedin.com/company/bright-cafe",
                               norm="linkedin/company/bright-cafe", source="web"))
    await db.commit()
    read = {"url": "https://www.linkedin.com/in/Ann-Lee", "name": "Ann Lee", "headline": "Director at Bright Cafe",
            "company_linkedin": "https://www.linkedin.com/company/bright-cafe/"}
    with org_scope("org_a"):
        async with AsyncSessionLocal() as s:
            person = await LP.record_read(s, read, "org_a")
            await s.commit()
            assert person.business_id == "br_li1" and person.domain == "brightcafe.co.uk" and person.seen_count == 1
            first = await LP.find_email(s, person, "org_a")
            again = await LP.find_email(s, person, "org_a")
            shown = await LP.card(s, person)
    assert first["charged"] and not again["charged"] and len(asked) == 1
    assert asked[0]["domain"] == "brightcafe.co.uk" and asked[0]["first_name"] == "Ann" and asked[0]["last_name"] == "Lee"
    assert shown["email"] == "ann@brightcafe.co.uk" and shown["company"]["id"] == "br_li1"
    with org_scope("org_b"):
        async with AsyncSessionLocal() as s:
            person = await LP.record_read(s, {**read, "location": "Leeds"}, "org_b")
            await s.commit()
            theirs = await LP.card(s, person)
    assert theirs["name"] == "Ann Lee" and theirs["location"] == "Leeds" and theirs["email"] == ""
    assert theirs["seen_count"] == 2
    rows = (await db.execute(__import__("sqlalchemy").select(LinkedInPerson))).scalars().all()
    assert len(rows) == 1


@pytest.mark.db
async def test_a_trading_name_still_finds_the_company_by_the_found_email_or_the_saved_lead(db):
    from app.core.tenancy import org_scope
    from app.database import AsyncSessionLocal
    from app.models.models import BusinessRecord, LeadAccount, LinkedInPersonReveal

    LP._ORG_READS.clear()
    db.add(BusinessRecord(id="br_li9", identity_hash="hli9", name="NORTHWIND LTD", registration_number="00445799", status="Active",
                          confidence_tier="verified_registry", domain="northwind.co.uk", website="https://northwind.co.uk"))
    await db.commit()
    read = {"url": "https://www.linkedin.com/in/maya-dee", "name": "Maya Dee", "headline": "Engineer at Northern Wind Analytics",
            "company_name": "Northern Wind Analytics"}
    with org_scope("org_a"):
        async with AsyncSessionLocal() as s:
            person = await LP.record_read(s, read, "org_a")
            assert (await LP.card(s, person))["company"] is None
            s.add(LinkedInPersonReveal(org_id="org_a", person_id=person.id, kind="email", value="maya@northwind.co.uk", status="verified"))
            await s.commit()
            mine = await LP.card(s, person)
            assert mine["company"]["id"] == "br_li9" and person.business_id is None
    with org_scope("org_b"):
        async with AsyncSessionLocal() as s:
            person = await LP.record_read(s, read, "org_b")
            assert (await LP.card(s, person))["company"] is None
            s.add(LeadAccount(id="la_li9", org_id="org_b", name="Northern Wind Analytics", linkedin_url=read["url"], stage="new"))
            await s.commit()
            theirs = await LP.card(s, person)
    assert theirs["company"]["id"] == "" and theirs["company"]["saved"]["id"] == "la_li9"


@pytest.mark.db
async def test_nobody_found_is_remembered_for_the_organisation_and_not_charged(db, monkeypatch):
    from app.core.tenancy import org_scope
    from app.database import AsyncSessionLocal
    from app.services import enrichment_waterfall as EW

    asked = []

    async def finder(**kw):
        asked.append(kw)
        return {"found": False, "detail": "No verified email found for this person."}

    monkeypatch.setattr(EW, "lookup_person_waterfall", finder)
    monkeypatch.setattr(__import__("app.services.credits", fromlist=["can_start"]), "can_start", _allowed)
    LP._ORG_READS.clear()
    with org_scope("org_a"):
        async with AsyncSessionLocal() as s:
            person = await LP.record_read(s, {"url": "https://www.linkedin.com/in/bob-ray", "name": "Bob Ray", "company_name": "Ray Plumbing"}, "org_a")
            await s.commit()
            first = await LP.find_email(s, person, "org_a")
            again = await LP.find_email(s, person, "org_a")
            shown = await LP.card(s, person)
    assert not first["found"] and not first["charged"] and not again["found"] and len(asked) == 1
    assert shown["email_missed"] and shown["email"] == ""


def test_only_our_own_extension_reads_linkedin_and_partners_never_get_it():
    import io
    import json
    import zipfile

    from app import partner_kit as K
    from app.services import partners as PT

    own = K.own_extension_files(client_id="pk_own", host="https://app.example/")
    manifest = json.loads(own["manifest.json"])
    assert manifest["host_permissions"] == ["https://www.linkedin.com/*", "https://mail.google.com/*", "https://calendar.google.com/*", "http://*/*", "https://*/*"]  # all sites: the page button
    assert [c["js"] for c in manifest["content_scripts"]] == [["linkedin_reader.js", "linkedin.js"], ["gmail.js"], ["calendar.js"], ["crm.js"], ["launcher.js"]]
    assert json.loads(own["config.json"]) == {**json.loads(own["config.json"]), "clientId": "pk_own", "host": "https://app.example", "linkedin": True}
    assert "sidepanel.js" in own and "icons/icon48.png" in own
    partner = zipfile.ZipFile(io.BytesIO(K.build_snippet(client_id="pk_p", host="https://app.example", company="Acme")))
    names = partner.namelist()
    assert not any("linkedin" in n or "gmail" in n or "calendar" in n or "crm.js" in n or "notices.js" in n for n in names)
    assert "notices.js" in own and "crm.js" in own
    assert {"alarms", "notifications"} <= set(manifest["permissions"])  # desktop notices: our own build only
    pm = json.loads(partner.read("extension/manifest.json"))
    assert "host_permissions" not in pm and "content_scripts" not in pm and pm["key"] != manifest["key"]
    assert "linkedin" not in json.loads(partner.read("extension/config.json"))
    assert PT.OWN_EXTENSION_ID in PT.extension_ids() and PT.EXTENSION_ID in PT.extension_ids()


def test_no_credits_means_no_paid_lookup_at_all(monkeypatch):
    import asyncio

    from app.services import credits as K

    called = []

    async def refuse(db, item):
        return False, "Not enough credits."

    async def licensed(db, person):
        called.append(person)
        return "x.co.uk"

    monkeypatch.setattr(K, "can_start", refuse)
    monkeypatch.setattr(LP, "_licensed_domain", licensed)

    async def none_held(db, person_id):
        return {}

    monkeypatch.setattr(LP, "reveals_of", none_held)
    person = SimpleNamespace(id="lp1", suppressed=False, first_name="Ann", last_name="Lee", domain="", company_name="Bright Cafe")
    got = asyncio.run(LP.find_email(None, person, "org_a"))
    assert got["error"] == "insufficient_credits" and not called


def test_an_opt_out_link_carries_the_linkedin_profile_and_old_links_still_work():
    from app.services import optouts as OO

    tok = OO.make_token("ann@x.co.uk", "", linkedin="https://www.linkedin.com/in/ann-lee")
    assert OO.read_token_full(tok) == ("ann@x.co.uk", "", "https://www.linkedin.com/in/ann-lee")
    assert OO.read_token(tok) == ("ann@x.co.uk", "")
    assert OO.read_token_full(OO.make_token("bo@x.co.uk", "0113")) == ("bo@x.co.uk", "0113", "")


@pytest.mark.db
async def test_an_opted_out_person_is_removed_everywhere_and_not_added_back(db, monkeypatch):
    from sqlalchemy import select, text

    from app.core.tenancy import org_scope, system_scope
    from app.database import AsyncSessionLocal
    from app.models.models import LinkedInPerson, LinkedInPersonReveal
    from app.services import enrichment_waterfall as EW
    from app.services import optouts as OO

    async def finder(**kw):
        return {"found": True, "email": "cara@diaz.co.uk", "verification_status": "verified"}

    async def no_charge(db, p, q):
        return None

    monkeypatch.setattr(EW, "lookup_person_waterfall", finder)
    monkeypatch.setattr(EW, "_charge_company_email", no_charge)
    monkeypatch.setattr(__import__("app.services.credits", fromlist=["can_start"]), "can_start", _allowed)
    LP._ORG_READS.clear()
    read = {"url": "https://www.linkedin.com/in/cara-diaz", "name": "Cara Diaz", "company_name": "Diaz Design", "headline": "Founder at Diaz Design"}
    with org_scope("org_a"):
        async with AsyncSessionLocal() as s:
            person = await LP.record_read(s, read, "org_a")
            person.domain = "diaz.co.uk"
            await s.commit()
            assert (await LP.find_email(s, person, "org_a"))["found"]
    with system_scope():
        async with AsyncSessionLocal() as s:
            assert await OO.scrub_linkedin(s, "cara@diaz.co.uk", "") == 1
    LP._ORG_READS.clear()
    with org_scope("org_b"):
        async with AsyncSessionLocal() as s:
            again = await LP.record_read(s, read, "org_b")
            await s.commit()
            assert again.suppressed and again.name == ""
            assert (await LP.card(s, again)) == {"id": again.id, "suppressed": True}
    with system_scope():
        async with AsyncSessionLocal() as s:
            assert (await s.execute(select(LinkedInPersonReveal))).scalars().all() == []
            await OO.record(s, "dee@fox.co.uk")
            await s.commit()
    monkeypatch.setattr(EW, "lookup_person_waterfall", lambda **kw: _found("dee@fox.co.uk"))
    with org_scope("org_a"):
        async with AsyncSessionLocal() as s:
            dee = await LP.record_read(s, {"url": "https://www.linkedin.com/in/dee-fox", "name": "Dee Fox", "company_name": "Fox Ltd"}, "org_a")
            dee.domain = "fox.co.uk"
            await s.commit()
            got = await LP.find_email(s, dee, "org_a")
    assert not got["found"] and not got["charged"]


async def _found(email):
    return {"found": True, "email": email, "verification_status": "verified"}


@pytest.mark.db
async def test_profiles_nobody_opened_for_two_years_are_deleted_but_opt_out_markers_stay(db):
    from datetime import datetime, timedelta

    from sqlalchemy import select

    from app.core.tenancy import system_scope
    from app.database import AsyncSessionLocal
    from app.models.models import LinkedInPerson
    from app.services import data_retention as DR

    old = datetime.utcnow() - timedelta(days=800)
    db.add_all([LinkedInPerson(slug="old-one", url="https://www.linkedin.com/in/old-one", last_seen_at=old),
                LinkedInPerson(slug="gone-one", url="https://www.linkedin.com/in/gone-one", last_seen_at=old, suppressed=True),
                LinkedInPerson(slug="new-one", url="https://www.linkedin.com/in/new-one", last_seen_at=datetime.utcnow())])
    await db.commit()
    with system_scope():
        async with AsyncSessionLocal() as s:
            cutoff = datetime.utcnow() - timedelta(days=730)
            assert await DR._count(s, "linkedin_people", cutoff) == 1
            await DR._apply(s, "linkedin_people", cutoff)
            await s.commit()
            left = sorted(p.slug for p in (await s.execute(select(LinkedInPerson))).scalars().all())
    assert left == ["gone-one", "new-one"]


@pytest.mark.db
async def test_a_pasted_linkedin_address_finds_the_person_or_company_we_hold(db, client):
    from app.core.tenancy import org_scope
    from app.database import AsyncSessionLocal
    from app.models.models import BusinessRecord, CompanyContactPoint

    LP._ORG_READS.clear()
    db.add(BusinessRecord(id="br_li3", identity_hash="hli3", name="BRIGHT CAFE LIMITED", registration_number="00445793", status="Active",
                          confidence_tier="verified_registry", domain="brightcafe.co.uk"))
    db.add(CompanyContactPoint(id="cp_li3", business_record_id="br_li3", kind="linkedin", value="https://www.linkedin.com/company/bright-cafe",
                               norm="linkedin/company/bright-cafe", source="web"))
    await db.commit()
    with org_scope("org_default"):
        async with AsyncSessionLocal() as s:
            await LP.record_read(s, {"url": "https://www.linkedin.com/in/ann-lee", "name": "Ann Lee", "headline": "Director at Bright Cafe",
                                     "company_linkedin": "https://www.linkedin.com/company/bright-cafe/"}, "org_default")
            await s.commit()
    r = await client.get("/api/leads/linkedin-address", params={"url": "https://uk.linkedin.com/in/Ann-Lee/?trk=x"})
    assert r.status_code == 200, r.text
    got = r.json()
    assert got["kind"] == "person" and got["person"]["name"] == "Ann Lee" and got["business_id"] == "br_li3"
    got = (await client.get("/api/leads/linkedin-address", params={"url": "https://www.linkedin.com/company/bright-cafe/about/"})).json()
    assert (got["kind"], got["business_id"], got["person"]) == ("company", "br_li3", None)
    got = (await client.get("/api/leads/linkedin-address", params={"url": "https://www.linkedin.com/in/nobody-known"})).json()
    assert (got["kind"], got["business_id"], got["person"]) == ("person", "", None)
    r = await client.post("/api/leads/accounts", json={"accounts": [{"name": "Bright Cafe", "linkedin_url": "https://www.linkedin.com/in/ann-lee", "source": "import"}]})
    assert r.status_code == 200, r.text
    from app.models.models import LeadAccount

    db.expire_all()
    row = (await db.execute(__import__("sqlalchemy").select(LeadAccount).where(LeadAccount.name == "Bright Cafe"))).scalars().first()
    assert row.business_record_id == "br_li3" and row.contact_name == "Ann Lee"


@pytest.mark.db
async def test_a_saved_contact_who_moved_company_is_told_to_each_organisation_that_saved_them(db, monkeypatch):
    from app.core.tenancy import org_scope
    from app.database import AsyncSessionLocal
    from app.models.models import LeadAccount, Notification
    from app.services import connections as C

    emitted = []
    monkeypatch.setattr(C, "emit", lambda org, ev, data, eid="": emitted.append((org, ev, data["lead_id"])))
    LP._ORG_READS.clear()
    for org, lid in (("org_a", "la_jc_a"), ("org_b", "la_jc_b")):
        with org_scope(org):
            async with AsyncSessionLocal() as s:
                s.add(LeadAccount(id=lid, name="Bright Cafe", linkedin_url="https://www.linkedin.com/in/Ann-Lee/"))
                await s.commit()
    with org_scope("org_c"):
        async with AsyncSessionLocal() as s:
            s.add(LeadAccount(id="la_jc_c", name="Other", linkedin_url="https://www.linkedin.com/in/ann-lee-2/"))
            await s.commit()
    read = {"url": "https://www.linkedin.com/in/ann-lee", "name": "Ann Lee", "headline": "Director at Bright Cafe"}
    with org_scope("org_a"):
        async with AsyncSessionLocal() as s:
            await LP.record_read(s, read, "org_a")
            await s.commit()
    assert emitted == []
    with org_scope("org_c"):
        async with AsyncSessionLocal() as s:
            await LP.record_read(s, {**read, "headline": "Head of Sales at Harbour Foods"}, "org_c")
            await s.commit()
    assert emitted == []  # a company taken only from the headline never alerts
    LP._ORG_READS.clear()
    with org_scope("org_b"):
        async with AsyncSessionLocal() as s:
            await LP.record_read(s, {**read, "headline": "Head of Sales at Harbour Foods", "company_name": "Harbour Foods Ltd"}, "org_b")
            await s.commit()
    assert sorted(emitted) == [("org_a", "contact.job_changed", "la_jc_a"), ("org_b", "contact.job_changed", "la_jc_b")]
    with org_scope("org_a"):
        async with AsyncSessionLocal() as s:
            notes = (await s.execute(__import__("sqlalchemy").select(Notification))).scalars().all()
    assert len(notes) == 1 and "now works at Harbour Foods" in notes[0].text and notes[0].link == {"app": "leads", "id": "la_jc_a"}


def test_register_names_are_read_first_name_first():
    from app.services import linkedin_people as LP

    assert LP.register_name("MEHTA, Hemantkumar Bhupatrai") == ("Hemantkumar", "Mehta")
    assert LP.register_name("SMITH-JONES, Dr Anne Marie") == ("Anne", "Smith-Jones")
    assert LP.register_name("Hemantkumar Mehta") == ("Hemantkumar", "Mehta")
    assert LP.same_full_name("MEHTA, Hemantkumar Bhupatrai", "Hemantkumar Mehta")
    assert not LP.same_full_name("MEHTA, Jitendrakumar Bhupatrai", "Hemantkumar Mehta")


def test_the_linkedin_search_is_name_and_company_words_only():
    from app.services import linkedin_people as LP

    assert LP.linkedin_search_url("Hemantkumar", "Mehta", "AIVHUB LTD") == "https://www.linkedin.com/search/results/people/?keywords=Hemantkumar%20Mehta%20Aivhub"
    assert LP.linkedin_search_url("Ann", "Lee", "BRIGHT CAFE HOLDINGS LIMITED").endswith("keywords=Ann%20Lee%20Bright%20Cafe")


def test_a_register_person_is_one_row_with_every_role_and_joins_their_linkedin_row():
    from types import SimpleNamespace

    from app.public_api.leads import _colleagues

    biz = SimpleNamespace(officers=[{"name": "MEHTA, Hemantkumar Bhupatrai", "role": "secretary"},
                                    {"name": "MEHTA, Hemantkumar Bhupatrai", "role": "director"},
                                    {"name": "MEHTA, Jitendrakumar Bhupatrai", "role": "director"},
                                    {"name": "OLD, Person", "role": "director", "resigned_on": "2020-01-01"}])
    seen = [SimpleNamespace(id="lp1", name="Jitendrakumar Mehta", title="Founder", headline="", url="https://www.linkedin.com/in/jm")]
    rows = _colleagues(biz, seen, set())
    assert [(r["name"], r.get("register_roles")) for r in rows] == [
        ("Jitendrakumar Mehta", ["director"]),
        ("MEHTA, Hemantkumar Bhupatrai", ["secretary", "director"]),
    ]
