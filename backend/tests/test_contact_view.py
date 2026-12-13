"""One rule for a company's phone, email and website on every screen: what is saved on your copy of the company, else the company
record's own value. What a web search found but did not save is never shown as the company's phone or email, called or shared."""
from datetime import datetime
from types import SimpleNamespace

import httpx
import pytest

from app.core.tenancy import org_scope
from app.main import app
from app.services import check_picks as P
from app.services import contact_view as CV
from app.services import credits as K
from app.services.identity import lead_phone
from tests.conftest import make_user

# Priory Park Hair Salon (Newcastle-under-Lyme, ST5): its web research found five numbers, the first a Newcastle upon Tyne salon's.
PRIORY_PHONES = ["01912366227", "01912852912", "0191 414 4773", "07825703624", "+44 7711 043067"]
PICK = {"kind": "pick", "field": "phone", "applied": False, "options": [{"value": v, "source": "Web search"} for v in PRIORY_PHONES]}


def acc(**kw):
    base = dict(id="acc_1", business_record_id="biz_1", phone="", email="", website="", field_sources={}, verification={}, research={},
                researched_at=None, updated_at=datetime(2026, 12, 13))
    base.update(kw)
    return SimpleNamespace(**base)


def card(**kw):
    base = {"id": "biz_1", "name": "PRIORY PARK HAIR SALON LTD", "phone": "", "email": "", "website": "", "field_sources": {}, "closed": {}}
    base.update(kw)
    return base


def test_a_number_research_found_but_did_not_save_is_never_shown_as_the_phone():
    a = acc(research={"phones": PRIORY_PHONES, "emails": ["newcastle@capitalhb.co.uk"]}, verification={"fixes": [PICK]})
    got = CV.overlay(card(), a)
    assert got["phone"] == "" and got["email"] == ""
    assert got["held"] == []
    assert got["picks"] == {"phone": 5}  # the row says five answers wait to be chosen from, instead of showing the first


def test_what_is_saved_on_your_copy_is_shown_with_where_it_came_from():
    a = acc(phone="0118 958 1956", email="info@berkstaxonline.com", field_sources={"phone": "web", "email": "web"})
    got = CV.overlay(card(phone="", closed={"phone": True}), a)
    assert (got["phone"], got["email"]) == ("0118 958 1956", "info@berkstaxonline.com")
    assert got["held"] == ["phone", "email"] and got["field_sources"] == {"phone": "web", "email": "web"}
    assert got["closed"] == {}  # yours to see, nothing held back behind Reveal


def test_your_saved_value_wins_over_the_record_and_never_carries_the_records_source():
    a = acc(phone="01782 642470")  # saved before sources were recorded
    got = CV.overlay(card(phone="0191 236 6227", field_sources={"phone": "scrape"}), a)
    assert got["phone"] == "01782 642470" and "phone" not in got["field_sources"]


def test_a_saved_company_brings_its_check_so_the_row_doesnt_say_not_checked():
    a = acc(verification={"checked_at": "2026-12-13T15:21:11Z", "stages": ["registry", "web"], "verdict": "verified", "fixes": [PICK]})
    got = CV.overlay(card(), a)
    assert got["verification"]["checked_at"] == "2026-12-13T15:21:11Z" and "fixes" not in got["verification"]


def test_several_saved_copies_of_one_company_the_one_holding_most_wins():
    empty, full = acc(id="a", phone=""), acc(id="b", phone="0118 958 1956", email="info@x.co.uk")
    assert CV.overlay_all([card()], [full, empty])[0]["phone"] == "0118 958 1956"
    assert CV.overlay_all([card()], [empty, full])[0]["phone"] == "0118 958 1956"
    assert CV.overlay_all([card(id="biz_other")], [full])[0]["phone"] == ""  # another company's saved copy is never used


def test_the_dialler_calls_only_the_saved_number():
    assert lead_phone(acc(research={"phones": PRIORY_PHONES, "team": [{"name": "A", "phone": "0191 1"}]})) == ""
    assert lead_phone(acc(phone=" 01782 642470 ")) == "01782 642470"


def test_a_guess_undone_by_a_pick_loses_its_source_too():
    a = acc(phone=PRIORY_PHONES[0], field_sources={"phone": "web", "website": "import"}, research={"phones": PRIORY_PHONES})
    assert P.add_picks(a, {"phone": "", "email": ""}, {}) == 1
    assert a.phone == "" and a.field_sources == {"website": "import"}


# ---- with the database ----------------------------------------------------------------------------------------------------------

def _client(token):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", headers={"Authorization": f"Bearer {token}"})


async def _register_company(db, name="PRIORY PARK HAIR SALON LTD", postcode="ST5 1BT"):
    from sqlalchemy import select

    from app.models.models import BusinessRecord
    from app.services import business_records as BR

    await BR.bulk_upsert(db, source_id="ds_companies_house", rows=[{"name": name, "postcode": postcode, "status": "Active", "registration_number": "04649298"}])
    await db.commit()
    return (await db.execute(select(BusinessRecord).where(BusinessRecord.name == name))).scalars().one()


@pytest.mark.db
async def test_research_on_a_linked_company_makes_no_second_record_and_shares_no_unchecked_number(db, monkeypatch):
    from sqlalchemy import String, select

    from app.models.models import BusinessRecord, LeadAccount

    async def fake_research(name, company=None, domain=None, person=None, place=None, page_url=None, **_):
        return {"phones": PRIORY_PHONES[:1], "primaryPhone": PRIORY_PHONES[0], "emails": ["newcastle@capitalhb.co.uk"],
                "primaryEmail": "newcastle@capitalhb.co.uk", "keyPeople": [], "socials": {}, "overview": "A hair salon."}

    monkeypatch.setattr("app.api.lead_accounts.enrich_prospect_intelligence", fake_research)
    biz = await _register_company(db)
    _, token = await make_user(db, "cv1", "Admin", org_id="org_acme")
    with org_scope("org_acme"):
        await K.add_credits(db, "leadgen", 5, source="grant", note="Trial")
        await db.commit()
    async with _client(token) as c:
        a = (await c.post("/api/leads/accounts", json={"accounts": [{"name": biz.name, "postcode": "ST5 1BT", "source": "import"}]})).json()["accounts"][0]
        with org_scope("org_acme"):
            await db.execute(LeadAccount.__table__.update().where(LeadAccount.id == a["id"]).values(business_record_id=biz.id))
            await db.commit()
        assert (await c.post(f"/api/leads/accounts/{a['id']}/research")).status_code == 200
    web = (await db.execute(select(BusinessRecord).where(BusinessRecord.sources.cast(String).like('%llm_web_search%')))).scalars().all()
    assert web == []  # no postcode-less copy of the company carrying this search's phone for every other organisation
    await db.refresh(biz)
    assert biz.phone in ("", None) and (biz.shared_research or {}).get("overview") == "A hair salon."


@pytest.mark.db
async def test_a_record_made_from_a_web_search_never_gives_its_phone_or_email_to_a_saved_company(db):
    from app.api.lead_accounts import _apply_shared_record
    from app.services import business_records as BR

    await BR.upsert(db, source_id="llm_web_search", source_type="llm_fallback", confidence_tier="llm_fallback",
                    data={"name": "Solo Trader Plumbing", "phone": "0191 236 6227", "email": "newcastle@capitalhb.co.uk", "region": "Stoke"})
    await db.commit()
    from app.models.models import LeadAccount

    row = LeadAccount(name="Solo Trader Plumbing", domain="", postcode="", phone="", email="", industry="", region="", field_sources={})
    shared = await _apply_shared_record(db, row)
    assert shared is not None and row.business_record_id == shared.id  # still linked, so its dossier and name are used
    assert row.phone == "" and row.email == ""


@pytest.mark.db
async def test_the_company_panel_shows_the_same_saved_phone_as_the_row(db, monkeypatch):
    from app.models.models import LeadAccount
    from app.services import company_contacts as CC

    monkeypatch.setattr(CC, "people_stale", lambda biz: False)  # no live register call in a test
    biz = await _register_company(db, name="ACCOUNTING SERVICES TAXA LTD", postcode="RG30 2SS")
    _, token = await make_user(db, "cv2", "Admin", org_id="org_acme")
    async with _client(token) as c:
        a = (await c.post("/api/leads/accounts", json={"accounts": [{"name": biz.name, "postcode": "RG30 2SS", "source": "import"}]})).json()["accounts"][0]
        with org_scope("org_acme"):
            await db.execute(LeadAccount.__table__.update().where(LeadAccount.id == a["id"]).values(
                business_record_id=biz.id, phone="0118 958 1956", email="info@berkstaxonline.com", field_sources={"phone": "web", "email": "web"},
                verification={"fixes": [{**PICK, "field": "website", "options": []}]}))
            await db.commit()
        r = await c.post(f"/api/leads/companies/{biz.id}/contacts", json={"include_web": False})
        assert r.status_code == 200, r.text
        stored = r.json()["stored"]
    assert (stored["phone"], stored["email"]) == ("0118 958 1956", "info@berkstaxonline.com")
    assert stored["sources"] == {"phone": "web", "email": "web"} and stored["saved"] is True
