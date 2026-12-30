"""D-22: what Google lists that no register does is a separate, view-only group: nothing of it is kept, counted or exported."""
import json
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.future import select

from app.core.tenancy import org_scope
from app.models.models import CreditEntry
from app.services import business_records as BR
from app.services import credits as K
from app.services import google_group as GG
from app.services import places, tenant_policy as TP

pytestmark = pytest.mark.db
URL = "/api/leads/search/google-group"
GARAGES = {"filters": {"areas": ["Langley, Slough"], "sic_codes": ["45200"]}}
L = places.find("Langley, Slough")


def _g(name, postcode="SL3 8HA", lat=None, lng=None, **kw):
    return {"displayName": {"text": name}, "formattedAddress": f"1 High St, Langley, Slough {postcode}, UK",
            "location": {"latitude": L.lat if lat is None else lat, "longitude": L.lng if lng is None else lng},
            "internationalPhoneNumber": "+44 1753 000001", "websiteUri": "https://secret-garage.example", "businessStatus": "OPERATIONAL",
            "googleMapsUri": "https://maps.google.com/?cid=9", **kw}


@pytest.fixture
def google(monkeypatch):
    from app.api import lead_accounts as LA

    LA._GOOGLE_VIEW_HITS.clear()
    state = {"asked": [], "found": [_g("Unlisted Motors")]}

    async def ask(words, place):
        state["asked"].append(words)
        return (state["found"], "found") if state["found"] is not None else (None, "error")

    monkeypatch.setattr(GG, "ask_google", ask)
    yield state
    LA._GOOGLE_VIEW_HITS.clear()


async def _fund(db):
    with org_scope("org_default"):
        await K.add_credits(db, "leadgen", 50)
        await db.commit()


async def _charges(db):
    with org_scope("org_default"):
        return len((await db.execute(select(CreditEntry).where(CreditEntry.item == "google_view"))).scalars().all())


async def test_shown_live_without_ids_and_nothing_is_kept(client, db, google):
    await _fund(db)
    before = (await db.execute(text("SELECT count(*) FROM business_records"))).scalar()
    r = await client.post(URL, json=GARAGES)
    assert r.status_code == 200, r.text
    body = r.json()
    assert google["asked"] == ["garages in Langley, Slough"] and r.headers["cache-control"] == "no-store"
    assert [x["name"] for x in body["rows"]] == ["Unlisted Motors"] and "id" not in body["rows"][0] and body["attribution"] == "Google"
    assert (await db.execute(text("SELECT count(*) FROM business_records"))).scalar() == before
    tables = (await db.execute(text("SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' AND table_type = 'BASE TABLE'"))).scalars().all()
    for t in tables:
        kept = (await db.execute(text(f"SELECT count(*) FROM \"{t}\" x WHERE x::text ILIKE ANY (ARRAY['%Unlisted Motors%', '%secret-garage%', '%1753 000001%'])"))).scalar()
        assert not kept, t


async def test_charged_once_a_day_and_only_when_something_is_shown(client, db, google):
    await _fund(db)
    google["found"] = []
    assert (await client.post(URL, json=GARAGES)).json()["credits_charged"] == 0
    google["found"] = None
    assert (await client.post(URL, json=GARAGES)).status_code == 503 and await _charges(db) == 0
    google["found"] = [_g("Unlisted Motors")]
    assert [(await client.post(URL, json=GARAGES)).json()["credits_charged"] for _ in range(2)] == [1, 0]
    assert await _charges(db) == 1


async def test_refused_without_credits_before_google_is_asked(client, db, google):
    assert (await client.post(URL, json=GARAGES)).status_code == 402 and google["asked"] == []


async def test_leaves_out_what_is_held_closed_or_outside_the_area(client, db, google):
    await _fund(db)
    await BR.bulk_upsert(db, source_id="ds_companies_house", rows=[
        {"name": "HELD MOTORS LIMITED", "registration_number": "09999991", "postcode": "SL3 8HA", "status": "Active"}])
    await BR.bulk_upsert(db, source_id="ds_ico", rows=[
        {"name": "Jane Smith", "registration_number": "ICO-ZA9", "postcode": "SL3 8HA", "status": "Active", "trading_names": "Jane's Autos|"}])
    await db.commit()
    google["found"] = [_g("Held Motors"), _g("Jane's Autos"), _g("Shut Garage", businessStatus="CLOSED_PERMANENTLY"),
                       _g("Far Garage", lat=51.9), _g("No Postcode", ""), _g("Unlisted Motors")]
    assert [x["name"] for x in (await client.post(URL, json=GARAGES)).json()["rows"]] == ["Unlisted Motors"]


async def test_an_opted_out_number_is_left_out(client, db, google):
    from app.services import optouts

    await _fund(db)
    await optouts.record(db, "", "+44 1753 000001")
    await db.commit()
    assert (await client.post(URL, json=GARAGES)).json()["rows"] == []


@pytest.mark.parametrize("filters", [{"sic_codes": ["45200"]}, {"areas": ["Langley, Slough"], "sic_codes": ["45200"], "legal_form": "company"},
                                     {"towns": ["Slough", "Leeds"]}, {"areas": ["Langley, Slough"], "sic_codes": ["01110"]}])
async def test_searches_google_cannot_answer_are_refused_free(client, db, google, filters):
    await _fund(db)
    assert (await client.post(URL, json={"filters": filters})).status_code == 422
    assert google["asked"] == [] and await _charges(db) == 0


@pytest.mark.parametrize("rules,status,names", [
    ([{"kind": "ch_number_only", "value": "", "mode": "exclude"}], 422, None),
    ([{"kind": "sic", "value": "45", "mode": "exclude"}], 422, None),
    ([{"kind": "name_word", "value": "unlisted", "mode": "exclude"}], 200, []),
    ([{"kind": "postcode", "value": "SL3", "mode": "exclude"}], 200, []),
    ([{"kind": "name_word", "value": "bakery", "mode": "exclude"}], 200, ["Unlisted Motors"])])
async def test_the_organisations_rules_hold(client, db, google, monkeypatch, rules, status, names):
    await _fund(db)

    async def effective(*a, **k):
        return TP.Policy("org_default", rules=rules)

    monkeypatch.setattr(TP, "effective", effective)
    r = await client.post(URL, json=GARAGES)
    assert r.status_code == status, r.text
    if names is not None:
        assert [x["name"] for x in r.json()["rows"]] == names


async def test_a_person_with_their_own_areas_sees_only_those(client, db, google, monkeypatch):
    await _fund(db)

    async def effective(*a, **k):
        return TP.Policy("org_default").for_user(["SL1"])

    monkeypatch.setattr(TP, "effective", effective)
    assert (await client.post(URL, json=GARAGES)).json()["rows"] == []


async def test_the_question_stays_inside_the_place(monkeypatch):
    sent = {}

    async def call(provider, op, ask, **kw):
        def answer(request):
            sent.update(json.loads(request.content), mask=request.headers["X-Goog-FieldMask"])
            return httpx.Response(200, json={"places": [_g("A")]})

        async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as c:
            a = await ask(c, "test-key")
        assert "cache_key" not in kw
        return SimpleNamespace(data=a.data, outcome=a.outcome)

    monkeypatch.setattr("app.services.enrichment_service.call_provider", call)
    found, outcome = await GG.ask_google("garages in Langley, Slough", L)
    box = sent["locationRestriction"]["rectangle"]
    assert outcome == "found" and len(found) == 1 and "places.id" not in sent["mask"]
    assert box["low"]["latitude"] < L.lat < box["high"]["latitude"] and box["low"]["longitude"] < L.lng < box["high"]["longitude"]
