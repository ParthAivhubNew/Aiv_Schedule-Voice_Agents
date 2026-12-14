"""Check companies: the decision rules, the pricing, and a whole run through the API."""
import asyncio

import httpx
import pytest

from app.main import app
from app.services import company_check as cc
from app.services import company_check_job as job
from app.services import credits as K
from tests.conftest import make_user


# ── rules (no database) ─────────────────────────────────────────────────────────────────────────
def test_names_match_through_ltd_and_punctuation():
    assert cc.name_score("Acme Ltd", "ACME LIMITED") == 1.0
    assert cc.name_score("Smith & Sons Ltd.", "Smith and Sons Limited") == 1.0
    assert cc.name_score("Acme Ltd", "Zenith Plumbing Ltd") < cc.NAME_MATCH_MIN
    assert cc.name_score("", "Acme") == 0.0


def test_status_words_are_read_the_same_across_registers():
    assert cc.status_class("Active") == "active" and cc.status_class("Registered") == "active"
    for dead in ("Dissolved", "In Administration", "Removed", "liquidation", "Closed"):
        assert cc.status_class(dead) == "dead"
    assert cc.status_class("") == "" and cc.status_class("pending") == ""


def test_best_hit_prefers_the_closest_name_then_an_active_company():
    hits = [{"name": "Acme Trading Ltd", "status": "Active"}, {"name": "Acme Ltd", "status": "Dissolved"},
            {"name": "Acme Ltd", "status": "Active", "registration_number": "01234567"}]
    hit, score = cc.best_hit(hits, "ACME LIMITED")
    assert score == 1.0 and hit["status"] == "Active" and hit["registration_number"] == "01234567"
    assert cc.best_hit([{"name": "Totally Different Co"}], "Acme Ltd")[0] is None


def test_email_and_phone_shapes():
    assert cc.email_shape("Jo.Bloggs@Acme.co.uk") == (True, "acme.co.uk")
    assert cc.email_shape("not-an-email")[0] is False and cc.email_shape("a@b")[0] is False
    assert cc.phone_shape("") == "none"
    assert cc.phone_shape("0113 550 0412") == "ok" and cc.phone_shape("+44 113 550 0412") == "ok"
    assert cc.phone_shape("12345") == "invalid" and cc.phone_shape("0000000000") == "invalid"


def test_website_helpers():
    assert cc.is_parked("<h1>This domain is for sale</h1>") and not cc.is_parked("<h1>Welcome to Acme</h1>")
    assert cc.name_on_page("Acme Plumbing Ltd", "<title>Acme Plumbing - Leeds</title>")
    assert not cc.name_on_page("Acme Plumbing Ltd", "<title>Hello world</title>")


def _decide(**ev):
    return cc.decide({"website": {"state": "live", "name_seen": True}, **ev})


def test_verdicts():
    active = {"found": True, "status": "Active"}
    dead = {"found": True, "status": "Dissolved"}
    assert _decide(registry=active)["verdict"] == "verified"
    assert _decide(registry=dead)["verdict"] == "problem"
    assert _decide(store={"status": "Active", "ago": "3 days ago"})["verdict"] == "verified"
    # the live register is newer than our stored copy, so it decides
    out = _decide(store={"status": "Active"}, registry=dead)
    assert out["verdict"] == "problem" and any("register is newer" in r for r in out["reasons"])
    # nothing knows the company: the deep web search decides
    assert _decide(deep={"found": True, "business_status": "OPERATIONAL"})["verdict"] == "looks_ok"
    assert _decide(deep={"found": True, "business_status": "CLOSED_PERMANENTLY"})["verdict"] == "problem"
    # no deep search match but the website is live and shows the name
    assert _decide(deep={"found": False})["verdict"] == "looks_ok"
    assert cc.decide({"deep": {"found": False}, "website": {"state": "none"}})["verdict"] == "not_found"
    assert cc.decide({"registry": {"state": "pending"}, "website": {"state": "none"}})["verdict"] == "unclear"
    assert cc.decide({"registry": {"state": "off"}, "deep": {"state": "off"}, "website": {"state": "none"}})["verdict"] == "unclear"
    # a dead website is mentioned but doesn't undo a register match
    out = cc.decide({"registry": active, "website": {"state": "dead"}})
    assert out["verdict"] == "verified" and any("Website isn't working" in r for r in out["reasons"])


def test_no_supplier_names_reach_the_reasons():
    out = _decide(registry={"found": True, "status": "Active"}, store={"status": "Active"}, deep={"found": True})
    text = " ".join(out["reasons"]).lower()
    for banned in ("companies house", "google", "telnyx", "hunter", "icypeas"):
        assert banned not in text


def test_a_run_is_priced_per_step_and_rounded_up_once():
    rates = {"check_registry": {"credits": 1}, "google_deep_search": {"credits": 2}, "check_email": {"credits": 5}}
    p = cc.price_parts(rates, 1000, 3, registry=True, deep=True, email=True)
    assert p == {"registry": 0, "deep": 2000, "email": 15, "web": 0, "phone": 0, "social": 0, "tps": 0, "total": 2015}  # register free; 3 companies x 5 = 15
    rates["lead_lookup"] = {"credits": 5}
    assert cc.price_parts(rates, 10, 0, registry=False, deep=False, email=False, web_rows=4)["web"] == 20
    assert cc.price_parts(rates, 10, 10, registry=False, deep=False, email=False)["total"] == 0
    rates["lead_phone_check"] = {"credits": 1}
    assert cc.price_parts(rates, 10, 0, registry=False, deep=False, email=False, phone_rows=11)["phone"] == 3
    rates_social = {**rates, "lead_social": {"credits": 2}}
    p = cc.price_parts(rates_social, 10, 0, registry=False, deep=False, email=False, social_pages=40)
    assert p["social"] == 80 and p["total"] == 80  # 11 numbers, 5 to a credit


def test_a_uk_number_saved_without_its_zero_is_tried_as_a_uk_number():
    assert cc.phone_candidates("7702167658") == ["+447702167658", "+7702167658"]
    assert cc.phone_candidates("07702 167658") == ["+447702167658"]
    assert cc.phone_candidates("+1 202 555 0143") == ["+12025550143"]


async def test_the_phone_network_decides_and_the_missing_zero_becomes_a_fix(monkeypatch):
    from types import SimpleNamespace

    from app.services import number_check as NC

    class Net:
        async def lookup_number(self, e164):
            from app.services.telnyx_client import TelnyxError
            if e164 == "+447702167658":
                return {"carrier": {"type": "mobile", "normalized_carrier": "EE"}, "country_code": "GB"}
            raise TelnyxError("unknown", 404)

    async def no_cache(db, phones):
        return {}

    async def keep(db, rows):
        return None

    monkeypatch.setattr(NC, "cached_answers", no_cache)
    monkeypatch.setattr(NC, "remember", keep)
    ctx = SimpleNamespace(phone_sem=asyncio.Semaphore(2), phone_client=Net())
    state, asked = await cc.verify_phone({"id": "a", "name": "R S Cars", "phone": "7702167658"}, {"state": "ok"}, ctx)
    assert asked == 1 and state["verified"] is True and state["suggest"] == "07702167658" and state["carrier"] == "EE"
    fixes = cc.build_fixes({"phone": "7702167658", "email": ""}, None, {"phone": state}, "")
    assert [(f["field"], f["from"], f["to"], f["kind"]) for f in fixes] == [("phone", "7702167658", "07702167658", "fix")]
    state, asked = await cc.verify_phone({"id": "b", "name": "X", "phone": "02080580305"}, {"state": "ok"}, ctx)
    assert state["state"] == "invalid" and state["verified"] is False and asked == 1


# ── a whole run through the API ─────────────────────────────────────────────────────────────────
db_only = pytest.mark.db


def _client(token):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                             headers={"Authorization": f"Bearer {token}"})


async def _wait(c, status="running", tries=100):
    for _ in range(tries):
        j = (await c.get("/api/leads/checks/latest")).json()["job"]
        if j and j["status"] != status:
            return j
        await asyncio.sleep(0.1)
    raise AssertionError("the check never finished")


@pytest.fixture
def fake_world(monkeypatch):
    """No network: one register that knows Acme (active) and Gone Ltd (dissolved), a web search that
    knows Cafe Nero Local, and websites that load unless they contain 'dead'."""
    calls = {"registry": 0, "deep": 0, "email": 0}

    async def readiness():
        from types import SimpleNamespace
        return {"sources": [SimpleNamespace(id="ds_x", config={})], "registry": True, "deep": True, "email": True, "phone": False}

    async def registry(sources, paces, name):
        calls["registry"] += 1
        known = {"acme ltd": {"found": True, "status": "Active", "name": "Acme Ltd", "score": 1.0, "_source": "ds_x", "_tier": "verified_registry",
                              "registration_number": "01234567"},
                 "gone ltd": {"found": True, "status": "Dissolved", "name": "Gone Ltd", "score": 1.0, "_source": "ds_x", "_tier": "verified_registry",
                              "registration_number": "07654321"}}
        return known.get(name.lower(), {"found": False, "asked": True})

    async def web(url, name):
        return {"state": "dead"} if "dead" in (url or "") else {"state": "live" if url else "none", "name_seen": True}

    async def mx(domain):
        return "invalid" if domain.startswith("nomail") else "ok"

    async def places(query, **_):
        calls["deep"] += 1
        return {"name": "Cafe Nero Local", "business_status": "OPERATIONAL", "phone": "", "website": "", "place_id": "p1", "rating": 4} if "Nero" in query else None

    async def find_email(row, ctx):
        calls["email"] += 1
        return "tom.barker@acme.co.uk" if row["name"] == "Acme Ltd" else ""

    async def save(db, reg, store):
        return None

    monkeypatch.setattr(job, "readiness", readiness)
    monkeypatch.setattr(cc, "live_registry", registry)
    monkeypatch.setattr(cc, "website_state", web)
    monkeypatch.setattr(cc, "email_domain_state", mx)
    monkeypatch.setattr(cc, "_find_email", find_email)
    monkeypatch.setattr(cc, "save_register_answer", save)
    monkeypatch.setattr("app.services.enrichment_service.search_google_places", places)
    return calls


@db_only
async def test_a_selected_list_is_checked_charged_once_and_nothing_saved_is_overwritten(db, fake_world):
    _, token = await make_user(db, "chk", "Admin", org_id="org_acme")
    from app.core.tenancy import org_scope

    with org_scope("org_acme"):
        await K.add_credits(db, "leadgen", 500, note="test")
        await db.commit()
    async with _client(token) as c:
        saved = (await c.post("/api/leads/accounts", json={"accounts": [
            {"name": "Acme Ltd", "website": "acme.co.uk", "email": "info@acme.co.uk", "phone": "0113 550 0412", "contact_name": "Tom Barker"},
            {"name": "Gone Ltd", "website": "dead-gone.co.uk", "email": "x@nomail-gone.co.uk"},
            {"name": "Cafe Nero Local", "website": "nerolocal.co.uk", "phone": "123"},
            {"name": "Mystery Co", "website": ""},
            {"name": "Not Picked Ltd"},
        ]})).json()["accounts"]
        ids = [a["id"] for a in saved[:4]]

        est = (await c.post("/api/leads/checks/estimate", json={"ids": ids, "include_email": True})).json()
        assert est["companies"] == 4 and est["with_contact"] == 1
        assert est["max_credits"] == {"registry": 4, "deep": 8, "email": 5, "web": 0, "phone": 0, "total": 17}  # 1 company x 5

        started = await c.post("/api/leads/checks", json={"ids": ids, "include_email": True})
        assert started.status_code == 200, started.text
        # a second run can't start while one is going
        assert (await c.post("/api/leads/checks", json={"ids": ids})).status_code == 409
        done = await _wait(c)
        assert done["status"] == "done" and done["done"] == 4
        assert done["counts"]["verified"] == 1 and done["counts"]["problem"] == 1 and done["counts"]["looks_ok"] == 1 and done["counts"]["not_found"] == 1
        # 4 register questions at 1; two web searches but only Cafe Nero found anything (2); one email found, 5
        assert done["recent"] and done["now"] == []  # the screen is told who was checked, and nothing is left "in progress"
        assert done["charged"]["registry"] == 4 and done["charged"]["deep"] == 2 and done["charged"]["email"] == 5
        assert fake_world["email"] == 1

        listed = {a["name"]: a for a in (await c.get("/api/leads/accounts")).json()["accounts"]}
        acme = listed["Acme Ltd"]["verification"]
        assert acme["verdict"] == "verified" and acme["email"]["state"] == "found" and acme["email"]["found"] == "tom.barker@acme.co.uk" and acme["phone"]["state"] == "ok"
        assert listed["Gone Ltd"]["verification"]["verdict"] == "problem"
        assert listed["Gone Ltd"]["verification"]["email"]["state"] == "invalid"
        assert listed["Gone Ltd"]["verification"]["website"]["state"] == "dead"
        assert listed["Cafe Nero Local"]["verification"]["verdict"] == "looks_ok"
        assert listed["Cafe Nero Local"]["verification"]["phone"]["state"] == "invalid"
        assert listed["Mystery Co"]["verification"]["verdict"] == "not_found"
        assert listed["Not Picked Ltd"]["verification"] is None
        # what the user saved is untouched
        assert listed["Acme Ltd"]["email"] == "info@acme.co.uk" and listed["Gone Ltd"]["website"].endswith("dead-gone.co.uk")

    with org_scope("org_acme"):
        assert await K.wallet_balance(db, "leadgen") == 500 - (4 + 2 + 3)
        assert await K.held(db, "leadgen") == 0


@db_only
async def test_select_all_cancel_and_the_credit_hold(db, fake_world):
    _, token = await make_user(db, "chk2", "Admin", org_id="org_acme")
    from app.core.tenancy import org_scope

    with org_scope("org_acme"):
        await K.add_credits(db, "leadgen", 3, note="test")
        await db.commit()
    async with _client(token) as c:
        await c.post("/api/leads/accounts", json={"accounts": [{"name": f"Co {i} Ltd"} for i in range(5)]})
        # 5 companies could cost 5 + 10 credits at most; the wallet has 3
        r = await c.post("/api/leads/checks", json={"all": True})
        assert r.status_code == 402, r.text
        assert (await c.post("/api/leads/checks", json={"ids": []})).status_code == 400
        assert (await c.get("/api/leads/checks/chk_nope")).status_code == 404

    with org_scope("org_acme"):
        assert await K.held(db, "leadgen") == 0 and await K.wallet_balance(db, "leadgen") == 3


@db_only
async def test_a_company_only_sees_its_own_checks(db, fake_world):
    _, token_a = await make_user(db, "chk3a", "Admin", org_id="org_acme")
    _, token_b = await make_user(db, "chk3b", "Admin", org_id="org_beta")
    from app.core.tenancy import org_scope

    with org_scope("org_acme"):
        await K.add_credits(db, "leadgen", 100, note="test")
        await db.commit()
    async with _client(token_a) as a, _client(token_b) as b:
        await a.post("/api/leads/accounts", json={"accounts": [{"name": "Acme Ltd"}]})
        started = (await a.post("/api/leads/checks", json={"all": True})).json()["job"]
        await _wait(a)
        assert (await b.get(f"/api/leads/checks/{started['job_id']}")).status_code == 404
        assert (await b.get("/api/leads/checks/latest")).json()["job"] is None


@db_only
async def test_our_records_match_by_link_site_or_one_exact_registry_name(db):
    from datetime import datetime, timedelta

    from app.models.models import BusinessRecord

    def rec(i, name, **kw):
        return BusinessRecord(id=f"biz_{i}", identity_hash=f"h{i}", name=name, confidence_tier=kw.pop("tier", "verified_registry"), **kw)

    db.add_all([
        rec(1, "Acme Plumbing Ltd", status="Active", registration_number="01111111", last_verified_at=datetime.utcnow() - timedelta(days=3)),
        rec(2, "Twin Name Ltd", status="Active", last_verified_at=datetime.utcnow()),
        rec(3, "Twin Name Ltd", status="Dissolved", last_verified_at=datetime.utcnow()),
        rec(4, "Old Records Ltd", status="Active", last_verified_at=datetime.utcnow() - timedelta(days=90)),
        rec(5, "Site Match Ltd", status="Active", domain="sitematch.co.uk", last_verified_at=datetime.utcnow()),
    ])
    await db.commit()
    row = lambda **kw: {"name": "", "domain": "", "business_record_id": "", **kw}  # noqa: E731

    one = await cc.store_check(db, row(name="ACME PLUMBING LIMITED"))
    assert one["status"] == "Active" and one["strong"] and one["fresh"] and one["registration_number"] == "01111111"
    twin = await cc.store_check(db, row(name="Twin Name Ltd"))
    assert twin and not twin["strong"]  # two records share the name: not solid enough to skip the live register
    old = await cc.store_check(db, row(name="Old Records Ltd"))
    assert old["strong"] and not old["fresh"]  # solid, but the monthly copy is too old to trust alone
    assert (await cc.store_check(db, row(name="Site Match Limited", domain="sitematch.co.uk")))["id"] == "biz_5"
    assert await cc.store_check(db, row(name="Unrelated Name Ltd", domain="sitematch.co.uk")) is None  # a shared website alone is not enough
    assert (await cc.store_check(db, row(name="Whatever Ltd", business_record_id="biz_4")))["id"] == "biz_4"
    assert await cc.store_check(db, row(name="Nobody Knows Ltd")) is None


async def test_live_register_reads_a_hit_and_slows_down_when_told(monkeypatch):
    from types import SimpleNamespace

    from app.services import data_source_connector as connector

    src = SimpleNamespace(id="ds_x", config={"trust_tier": "verified_registry", "search_field_map": {
        "name": "title", "registration_number": "company_number", "status": "company_status"}}, min_delay_ms=0)
    monkeypatch.setattr(cc, "REGISTRY_MIN_GAP_S", 0)
    answers = [[{"title": "Other Co", "company_number": "1", "company_status": "active"},
                {"title": "ACME LTD", "company_number": "01234567", "company_status": "dissolved"}]]

    async def search(source, query, limit=10):
        if not answers:
            raise connector.ConnectorError("429: slow down")
        return answers.pop()

    monkeypatch.setattr(connector, "_raw_search", search)
    paces = {"ds_x": cc.Pace()}
    hit = await cc.live_registry([src], paces, "Acme Ltd")
    assert hit["found"] and hit["registration_number"] == "01234567" and hit["status"] == "dissolved" and hit["_tier"] == "verified_registry"
    slow = await cc.live_registry([src], paces, "Acme Ltd")
    assert slow == {"state": "pending"}  # it told us to slow down: the row moves on, flagged pending
    assert await cc.live_registry([src], paces, "Acme Ltd") == {"state": "pending"}  # and isn't asked again for a minute


async def test_a_register_that_cannot_be_reached_is_not_charged_for(monkeypatch):
    from types import SimpleNamespace

    from app.services import data_source_connector as connector

    async def broken(source, query, limit=10):
        raise connector.ConnectorError("No API key saved for this source yet.")

    monkeypatch.setattr(connector, "_raw_search", broken)
    monkeypatch.setattr(cc, "REGISTRY_MIN_GAP_S", 0)
    src = SimpleNamespace(id="ds_x", config={"search_field_map": {"name": "title"}}, min_delay_ms=0)
    assert await cc.live_registry([src], {"ds_x": cc.Pace()}, "Acme Ltd") == {"state": "off"}


async def test_the_live_search_settings_are_added_without_touching_staff_edits():
    import json

    from sqlalchemy import text

    from app.core import migrations
    from app.database import Base, engine
    import app.models.models  # noqa: F401

    if "sqlite" in str(engine.url):
        pytest.skip("needs the test database")
    try:
        async with engine.begin() as conn:
            for sid, cfg in (("ds_companies_house", {"search_endpoint": "/search/companies", "search_field_map": {"name": "custom"}}),
                             ("ds_food_hygiene", {"headers": {"x-api-version": "2"}})):
                await conn.execute(text("DELETE FROM data_sources WHERE id = :i"), {"i": sid})
                await conn.execute(text("INSERT INTO data_sources (id, name, kind, config, run_state, status) VALUES (:i, :i, 'api', CAST(:c AS JSON), 'idle', 'active')"),
                                   {"i": sid, "c": json.dumps(cfg)})
            await migrations._live_registry_check_config(conn)
            got = {r[0]: r[1] for r in (await conn.execute(text("SELECT id, config FROM data_sources WHERE id IN ('ds_companies_house','ds_food_hygiene')"))).all()}
            await conn.execute(text("DELETE FROM data_sources WHERE id IN ('ds_companies_house','ds_food_hygiene')"))
    except Exception as err:
        pytest.skip(f"database not reachable: {err}")
    assert got["ds_companies_house"]["search_field_map"] == {"name": "custom"}  # staff's own mapping is kept
    assert got["ds_food_hygiene"]["search_endpoint"] == "/Establishments" and got["ds_food_hygiene"]["headers"] == {"x-api-version": "2"}
    assert got["ds_food_hygiene"]["search_defaults"] == {"status": "Active"}


def test_a_number_is_matched_to_what_the_company_publishes():
    html = '<a href="tel:+44 7702 167658">Call</a> <p>Office: 01865 123456</p> <p>Ref 12345678901234</p>'
    nums = cc.page_phones(html)
    assert "7702167658" in nums and "1865123456" in nums
    assert cc.phone_ownership("07702167658", site=nums)["match"] == "website"
    assert cc.phone_ownership("7702167658", site=nums)["match"] == "website"  # Excel dropped the 0
    assert cc.phone_ownership("0113 550 0412", site=nums)["match"] == "differs"
    assert cc.phone_ownership("0113 550 0412", site=[], place="+44 113 550 0412")["match"] == "Google listing"
    assert cc.phone_ownership("0113 550 0412", site=[]) == {}


# ── forcing a source to be asked again (plan 17, A2) ────────────────────────────────────────────────
STORE_ACTIVE = {"status": "Active", "strong": True, "fresh": True, "ago": "", "sources": [], "id": "rec1", "postcode": "", "phone": "", "on": "2026-12-01"}


@pytest.fixture
def one_company(monkeypatch):
    """check_row with no network: our records know the company (active), Google says it closed for good, and a finder answers."""
    calls = {"places": 0, "finder": 0, "register": 0}

    async def store(db, row):
        return dict(STORE_ACTIVE)

    async def free(row, ctx):
        return {"website": {"state": "live", "name_seen": True}, "email": {"state": "ok", "note": "Format and mail server look right"},
                "phone": {"state": "ok", "note": ""}}

    async def places(query, **_):
        calls["places"] += 1
        return {"name": "Acme Ltd", "business_status": "CLOSED_PERMANENTLY", "phone": "01632 960000", "website": "https://acme.example",
                "name_match": True, "postcode_match": True}

    async def find_email(row, ctx, contact=""):
        calls["finder"] += 1
        return "tom.barker@acme.co.uk"

    async def registry(sources, paces, name, regno=""):
        calls["register"] += 1
        return {"found": True, "status": "Active", "name": "Acme Ltd"}

    async def save(db, reg, store):
        return None

    monkeypatch.setattr(cc, "store_check", store)
    monkeypatch.setattr(cc, "_free_checks", free)
    monkeypatch.setattr(cc, "_find_email", find_email)
    monkeypatch.setattr(cc, "live_registry", registry)
    monkeypatch.setattr(cc, "save_register_answer", save)
    monkeypatch.setattr("app.services.enrichment_service.search_google_places", places)
    return calls


def _ctx(force=(), registry=False):
    return cc.Context(org_id="org_f", job_id="j_f", registry_sources=[object()] if registry else [], paces={}, deep_ready=True, finders=None,
                      find_emails=True, check_phones=False, web_sem=asyncio.Semaphore(2), dns_sem=asyncio.Semaphore(2),
                      deep_sem=asyncio.Semaphore(2), email_sem=asyncio.Semaphore(2), force=set(force))


ROW = {"id": "a1", "name": "Acme Ltd", "website": "acme.co.uk", "domain": "acme.co.uk", "phone": "0113 550 0412", "email": "tom.barker@acme.co.uk",
       "contact_name": "Tom Barker", "region": "", "business_record_id": "rec1", "registration_number": "", "postcode": ""}


async def test_google_is_asked_about_a_known_company_only_when_forced(one_company):
    plain = await cc.check_row(dict(ROW), _ctx())
    assert one_company["places"] == 0 and plain["trail"]["web"] == {"state": "skipped", "why": "contacts_known"}

    forced = await cc.check_row(dict(ROW), _ctx({"deep"}))
    assert one_company["places"] == 1
    assert forced["trail"]["web"] == {"state": "asked", "found": True, "forced": True}
    # Google's "closed for good" never overrides our records: it is a reason line, not the Ended verdict
    assert forced["verdict"] == "verified"
    assert any("permanently closed" in r and "decide" in r for r in forced["reasons"])
    assert "Deep web search: permanently closed" not in forced["reasons"]
    # Google's details are still stripped once the verdict is made: nothing of theirs becomes a fix
    assert not any("01632" in str(f.get("to")) or "acme.example" in str(f.get("to")) for f in forced.get("fixes") or [])


def test_google_closed_still_ends_a_company_nobody_else_knows():
    out = cc.decide({"deep": {"found": True, "business_status": "CLOSED_PERMANENTLY"}, "website": {"state": "none"}})
    assert out["verdict"] == "problem" and out["reasons"] == ["Deep web search: permanently closed"]
    reg = cc.decide({"registry": {"found": True, "status": "Active"}, "deep": {"found": True, "business_status": "CLOSED_PERMANENTLY"}, "website": {"state": "live"}})
    assert reg["verdict"] == "verified" and any("permanently closed" in r for r in reg["reasons"])


async def test_the_finder_runs_despite_a_matching_email_on_file_only_when_forced(one_company):
    plain = await cc.check_row(dict(ROW), _ctx())
    assert one_company["finder"] == 0 and plain["trail"]["finder"] == {"state": "skipped", "why": "email_on_file"}
    forced = await cc.check_row(dict(ROW), _ctx({"finder"}))
    assert one_company["finder"] == 1 and forced["trail"]["finder"]["forced"] is True and forced["trail"]["finder"]["state"] == "asked"


async def test_the_register_is_asked_despite_recent_records_only_when_forced(one_company):
    plain = await cc.check_row(dict(ROW), _ctx(registry=True))
    assert one_company["register"] == 0 and plain["trail"]["register"] == {"state": "skipped", "why": "records_recent", "on": "2026-12-01"}
    forced = await cc.check_row(dict(ROW), _ctx({"register"}, registry=True))
    assert one_company["register"] == 1 and forced["trail"]["register"] == {"state": "asked", "found": True, "forced": True}


async def test_web_search_runs_for_a_known_company_missing_a_phone_and_keeps_only_what_its_site_confirms(one_company, monkeypatch):
    seen = []

    async def confirm(name, postcode, place, number=""):
        seen.append(place["phone"])
        return {"website": "https://acme.example", "phone": "01632 960000"}

    monkeypatch.setattr("app.services.web_harness.confirm_place", confirm)
    row = {**ROW, "phone": ""}
    ctx = _ctx()
    ctx.find_contacts = True
    out = await cc.check_row(row, ctx)
    assert one_company["places"] == 1 and seen == ["01632 960000"]
    assert out["trail"]["web"] == {"state": "asked", "found": True, "via": "missing_phone"}
    fills = {f["field"]: f for f in out.get("fixes") or []}
    assert fills["phone"]["to"] == "01632 960000" and fills["phone"]["kind"] == "fill"
    assert "website" not in fills  # the row had a website: the confirmed one is not offered over it
    assert {"field": "phone", "value": "01632 960000", "source": "Company website"} in out["findings"]


async def test_a_phone_only_google_had_is_never_kept(one_company, monkeypatch):
    async def confirm(name, postcode, place, number=""):
        return {}

    monkeypatch.setattr("app.services.web_harness.confirm_place", confirm)
    ctx = _ctx()
    ctx.find_contacts = True
    out = await cc.check_row({**ROW, "phone": ""}, ctx)
    assert one_company["places"] == 1
    assert not any(f["field"] == "phone" for f in out.get("fixes") or [])
    assert {"field": "phone", "value": "", "source": "Google Places API", "live": True} in out["findings"]


async def test_no_web_search_without_a_gap_even_when_finding_contacts(one_company):
    ctx = _ctx()
    ctx.find_contacts = True
    out = await cc.check_row(dict(ROW), ctx)
    assert one_company["places"] == 0 and out["trail"]["web"] == {"state": "skipped", "why": "contacts_known"}


def test_the_oldest_register_copy_date_is_kept():
    total = job.tally_trail({}, {"register": {"state": "skipped", "why": "records_recent", "on": "2026-12-05"}})
    total = job.tally_trail(total, {"register": {"state": "skipped", "why": "records_recent", "on": "2026-11-20"}})
    assert total["register"]["on"] == "2026-11-20" and total["register"]["skipped"]["records_recent"] == 2


def test_forced_asks_are_counted_and_only_ticked_sources_can_be_forced():
    total = job.tally_trail({}, {"web": {"state": "asked", "found": True, "forced": True}})
    total = job.tally_trail(total, {"web": {"state": "asked", "found": False}})
    assert total["web"]["asked"] == 2 and total["web"]["forced"] == 1
    ready = {"finders": ["hunter", "apollo"]}
    kept, steps = job.apply_force(ready, ["key_google_places", "hunter", "provero_tps"], ["key_google_places", "hunter", "key_tavily", "nonsense", "provero_tps"])
    assert kept == ["key_google_places", "hunter", "provero_tps"] and steps == {"deep", "finder", "screening"}
    assert job.apply_force(ready, None, ["ds_companies_house", "key_apollo"]) == (["ds_companies_house", "key_apollo"], {"register", "finder"})
    assert job.apply_force(ready, [], ["key_google_places"]) == ([], set())
    assert job.apply_force(ready, ["x"], None) == ([], set())


@db_only
async def test_the_estimate_goes_up_when_research_or_screening_is_forced_and_the_api_ignores_unticked_ids(db, fake_world, monkeypatch):
    from datetime import datetime

    from sqlalchemy import update

    from app.models.models import LeadAccount

    async def readiness():
        from types import SimpleNamespace
        return {"sources": [SimpleNamespace(id="ds_x", config={})], "registry": True, "deep": True, "email": True, "phone": False, "tps": True, "finders": []}

    async def numbers(db, ids):
        return ["01135500412", "01135500413", "01135500414"]

    async def plan(db, nums):  # two of the three were screened in the last 28 days
        return [], nums[:1]

    monkeypatch.setattr(job, "readiness", readiness)
    monkeypatch.setattr(job, "_uk_numbers", numbers)
    monkeypatch.setattr("app.api.tps_check._plan", plan)
    _, token = await make_user(db, "chkf", "Admin", org_id="org_force")
    async with _client(token) as c:
        saved = (await c.post("/api/leads/accounts", json={"accounts": [{"name": "Acme Ltd"}, {"name": "Beta Ltd"}, {"name": "Gamma Ltd"}]})).json()["accounts"]
        ids = [a["id"] for a in saved]
        from app.core.tenancy import org_scope

        with org_scope("org_force"):
            await db.execute(update(LeadAccount).where(LeadAccount.id.in_(ids[:2])).values(researched_at=datetime.utcnow()))
            await db.commit()
        body = {"ids": ids, "include_web": True, "sources": ["key_tavily", "provero_tps", "telnyx_lookup"]}
        plain = (await c.post("/api/leads/checks/estimate", json=body)).json()
        assert plain["web_rows"] == 1 and plain["tps_numbers"] == 1 and plain["force"] == []
        forced = (await c.post("/api/leads/checks/estimate", json={**body, "force": ["key_tavily", "provero_tps", "key_google_places"]})).json()
        assert forced["force"] == ["key_tavily", "provero_tps"]  # Google isn't ticked, so forcing it is ignored
        assert forced["web_rows"] == 3 and forced["tps_numbers"] == 3
        assert forced["max_credits"]["web"] > plain["max_credits"]["web"] and forced["max_credits"]["tps"] > plain["max_credits"]["tps"]
        assert forced["max_credits"]["total"] > plain["max_credits"]["total"]
        assert (await c.post("/api/leads/checks/estimate", json={**body, "force": "key_tavily"})).status_code == 422
