"""My territory through the API (api/territory.py): whose territory, members hidden, tile counts that match the list, the side panel showing a
number or an address only for an allowed channel, permissions as new rows, do-not-contact that keeps the business visible, logged visits, the
live Google number that is never stored, and who may do what."""
from datetime import datetime

import httpx
import pytest
from sqlalchemy import select, text

from app.core.tenancy import TENANT_TABLES, org_scope
from app.main import app
from app.models.models import (AuditLog, BusinessActivity, BusinessRecord as B, ContactPermission, DoNotContact, FsbImportRow,
                               OperatorDataScope, PhoneScreening, SuppressedCompany, TerritoryFact, TerritorySnapshot)
from app.services import tenant_policy as TP
from app.services import territory as T
from tests.conftest import make_user

pytestmark = pytest.mark.db

ORG = "org_tt"


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    TP.invalidate()
    monkeypatch.setattr(T, "BUILD_INLINE", True)  # the snapshot is built inside the request, so each test reads a ready territory
    yield
    TP.invalidate()


def client(token):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", headers={"Authorization": f"Bearer {token}"})


def rec(n, name, postcode, category="Private Limited Company", number=None, phone="", email="", raw=None):
    return B(id=f"b{n}", identity_hash=f"h{n}", name=name, registration_number=number if number is not None else f"0123456{n}", postcode=postcode,
             status="Active", company_category=category, sic_codes="|43220|", sic_text="x", sources=[{"source_id": "ds_companies_house"}],
             rank_score=0, region="BRIGHTON", industry="Plumbing", phone=phone, email=email, raw_data=raw or {}, address=f"{n} High St")


async def world(db):
    await db.execute(text("INSERT INTO organizations (id, name, slug, status) VALUES (:i, 'Test Org', :i, 'active')"), {"i": ORG})
    await db.commit()
    adm, ta = await make_user(db, "tadm", "Admin", org_id=ORG)
    u1, t1 = await make_user(db, "tone", "Operator", org_id=ORG)
    u2, t2 = await make_user(db, "ttwo", "Operator", org_id=ORG)
    _v, tv = await make_user(db, "tview", "Viewer", org_id=ORG)
    with org_scope(ORG):
        db.add_all([OperatorDataScope(operator_id=u1.id, org_id=ORG, districts=["BN1"]), OperatorDataScope(operator_id=u2.id, org_id=ORG, districts=["BN2"]),
                    OperatorDataScope(operator_id=_v.id, org_id=ORG, districts=["BN1"]),
                    SuppressedCompany(org_id=ORG, company_number="01234563", label="member"),
                    FsbImportRow(org_id=ORG, import_id="fsi_1", source_record_id="001", name="Matched", match_status="auto", match_company_number="01234566")])
        await db.commit()
    db.add_all([
        rec(1, "Alpha Ltd", "BN1 1AA", phone="01273 100001", email="info@alpha.co.uk"),
        rec(2, "Sam the Sole Trader", "BN1 2AA", category="", number="ICO-Z0000002", phone="01273 100002", email="sam@samsplumbing.co.uk"),
        rec(3, "Member Co Ltd", "BN1 3AA"),
        rec(4, "Gee Ltd", "BN1 4AA", raw={"google_places:ChIJtest12345": {"place_id": "ChIJtest12345"}}),
        rec(5, "Far Ltd", "BN2 5AA", phone="01273 100005"),
        rec(6, "Matched Ltd", "BN1 6AA"),
        PhoneScreening(number="+441273100001", tps_status="clear", ctps=False, screened_at=datetime.utcnow(), provider="test"),
        PhoneScreening(number="+441273100002", tps_status="listed", ctps=False, screened_at=datetime.utcnow(), provider="test"),
    ])
    await db.commit()
    TP.invalidate()
    return {"adm": ta, "t1": t1, "t2": t2, "tv": tv, "u1": u1, "u2": u2}


async def page(c, **params):
    r = await c.get("/api/territory", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def names(out):
    return sorted(row["name"] for row in out["rows"])


async def test_an_advisor_sees_their_districts_without_members_and_the_tiles_match_the_list(db):
    w = await world(db)
    async with client(w["t1"]) as c:
        out = await page(c)
        assert names(out) == ["Alpha Ltd", "Gee Ltd", "Sam the Sole Trader"]  # BN2, the member list and the Salesforce match are left out
        assert {k: out["counts"][k] for k in ("all", "call", "email", "visit", "follow_up")} == {"all": 3, "call": 1, "email": 1, "visit": 2, "follow_up": 0}
        assert "flagged" not in out["counts"]  # an advisor's own list: calls to check are for administrators and managers
        assert out["counts"]["not_contacted"] == 3 and out["counts"]["contacted"] == 0  # D4's activity filters, counted for every list
        for tile in ("all", "call", "email", "visit", "follow_up"):
            assert (await page(c, tile=tile))["total"] == out["counts"][tile]
        rows = {r["name"]: r for r in out["rows"]}
        assert rows["Sam the Sole Trader"]["channels"]["email"]["state"] == "ask"
        assert rows["Sam the Sole Trader"]["reason"] == "Call: Number is on TPS · Email: Sole trader: ask permission first"
        assert rows["Gee Ltd"]["channels"]["call"]["state"] == "google"
        assert "phone" not in rows["Alpha Ltd"] and "email" not in rows["Alpha Ltd"]  # the list never carries contact details


async def test_another_territory_is_closed_to_an_advisor_and_open_to_an_admin(db):
    w = await world(db)
    async with client(w["t1"]) as c:
        assert (await c.get("/api/territory/business/b5")).status_code == 404  # BN2 is not theirs
        assert (await c.get("/api/territory", params={"for": w["u2"].id})).status_code == 403
        assert (await c.get("/api/territory/people")).status_code == 403
    async with client(w["adm"]) as c:
        r = await c.get("/api/territory")
        assert r.status_code == 409 and "Choose an advisor" in r.json()["detail"]
        people = (await c.get("/api/territory/people")).json()["people"]
        assert {p["id"] for p in people} >= {w["u1"].id, w["u2"].id}
        assert names(await page(c, **{"for": w["u2"].id})) == ["Far Ltd"]


async def test_the_panel_shows_a_number_or_address_only_for_an_allowed_channel(db):
    w = await world(db)
    async with client(w["t1"]) as c:
        alpha = (await c.get("/api/territory/business/b1")).json()
        assert alpha["phone"] == "01273 100001" and alpha["email"] == "info@alpha.co.uk"
        sam = (await c.get("/api/territory/business/b2")).json()
        assert sam["type"] == "Sole trader" and sam["phone"] == "" and sam["email"] == ""
        assert sam["channels"]["email"]["action"] == "record_permission"
        assert any(x["from"] == "Companies House" for x in sam["where_from"])
        assert (await c.get("/api/territory/business/b3")).status_code == 404  # a member is never opened


async def test_a_permission_is_a_new_row_each_time_and_is_audited(db):
    w = await world(db)
    async with client(w["t1"]) as c:
        r = await c.post("/api/territory/business/b2/permissions", json={"channel": "email", "method": "visit", "person_name": "Sam",
                                                                         "wording": "Happy to get emails about membership.",
                                                                         "email": "sam@samsplumbing.co.uk"})
        assert r.status_code == 200, r.text
        out = r.json()
        assert out["channels"]["email"]["state"] == "yes" and out["email"] == "sam@samsplumbing.co.uk"
        assert out["channels"]["call"]["reason"] == "Number is on TPS"  # email permission is not call permission
        assert (await c.post("/api/territory/business/b2/permissions", json={"channel": "email", "method": "visit", "wording": ""})).status_code == 400
        r = await c.post("/api/territory/business/b2/permissions", json={"channel": "email", "granted": False, "method": "call", "wording": "Asked us to stop"})
        assert r.json()["channels"]["email"]["reason"] == "Withdrew email permission"
        assert [p["granted"] for p in r.json()["permissions"]] == [False, True]
    with org_scope(ORG):
        rows = (await db.execute(select(ContactPermission).where(ContactPermission.business_id == "b2"))).scalars().all()
        assert len(rows) == 2 and {r.by_name for r in rows} == {"Tone"}
        assert {"permission.recorded", "permission.withdrawn"} <= set((await db.execute(select(AuditLog.action))).scalars().all())


async def test_do_not_contact_blocks_everything_and_the_business_stays_listed(db):
    w = await world(db)
    async with client(w["t1"]) as c:
        out = (await c.post("/api/territory/business/b1/do-not-contact", json={"reason": "Asked on the doorstep"})).json()
        assert out["dnc"] is True and out["phone"] == "" and out["email"] == ""
        assert all(out["channels"][ch]["reason"] == "Asked not to be contacted" for ch in ("visit", "post", "call", "email"))
        listed = await page(c)
        row = next(r for r in listed["rows"] if r["name"] == "Alpha Ltd")
        assert row["dnc"] is True and listed["rows"][-1]["name"] == "Alpha Ltd"  # greyed and last, not gone
        assert listed["counts"]["call"] == 0
    with org_scope(ORG):
        entry = (await db.execute(select(DoNotContact).where(DoNotContact.business_id == "b1"))).scalars().one()
        assert entry.phone and entry.email == "info@alpha.co.uk"  # calls and campaigns elsewhere skip it too


async def test_a_logged_visit_shows_on_the_row(db):
    w = await world(db)
    async with client(w["t1"]) as c:
        assert (await c.post("/api/territory/business/b2/activities", json={"kind": "dance"})).status_code == 400
        r = await c.post("/api/territory/business/b2/activities", json={"kind": "visit", "outcome": "no_answer", "note": "Left a leaflet"})
        assert r.status_code == 200 and r.json()["activities"][0]["kind"] == "visit"
        row = next(x for x in (await page(c))["rows"] if x["id"] == "b2")
        assert row["last"]["kind"] == "visit" and row["last"]["by_name"] == "Tone"
    with org_scope(ORG):
        assert (await db.execute(select(BusinessActivity))).scalars().one().note == "Left a leaflet"


async def test_googles_number_is_read_live_decided_like_any_number_and_never_stored(db, monkeypatch):
    from app.api import territory as API

    w = await world(db)
    live = {"phone": "+44 1273 999999"}

    async def fake(db_, biz):
        return {"found": True, "details": dict(live), "note": "Shown live from Google.", "credits_charged": 1}

    monkeypatch.setattr(API, "_google_number", fake)
    async with client(w["t1"]) as c:
        r = await c.post("/api/territory/business/b4/google")
        assert r.status_code == 200, r.text
        assert r.json()["number"] == "" and r.json()["call"]["reason"] == "Check TPS/CTPS first"  # unchecked: not handed over to dial
        db.add(PhoneScreening(number="+441273999999", tps_status="clear", ctps=False, screened_at=datetime.utcnow(), provider="test"))
        await db.commit()
        r = (await c.post("/api/territory/business/b4/google")).json()
        assert r["number"] == "+44 1273 999999" and r["call"]["state"] == "yes" and r["attribution"] == "Google"
    biz = (await db.execute(select(B).where(B.id == "b4"))).scalars().one()
    await db.refresh(biz)
    assert biz.phone == "" and "999999" not in str(biz.raw_data)  # nothing from Google was kept on the record


async def test_a_viewer_can_look_but_not_record(db):
    w = await world(db)
    async with client(w["tv"]) as c:
        assert (await c.get("/api/territory")).status_code == 200
        r = await c.post("/api/territory/business/b2/activities", json={"kind": "visit"})
        assert r.status_code == 403


def test_the_new_tables_are_row_level_secured():
    assert {"contact_permissions", "business_activities", "territory_snapshots", "territory_facts"} <= set(TENANT_TABLES)


# -- snapshots: the slow read happens once, in the background ------------------------------------------------------------
async def snapshots(db):
    with org_scope(ORG):
        return (await db.execute(select(TerritorySnapshot).order_by(TerritorySnapshot.started_at))).scalars().all()


async def test_the_territory_is_read_once_and_kept_without_any_google_value(db):
    w = await world(db)
    async with client(w["t1"]) as c:
        await page(c)
        await page(c, tile="call")
    snaps = await snapshots(db)
    assert [(s.status, s.row_count, s.districts_key) for s in snaps] == [("ready", 3, "BN1")]
    with org_scope(ORG):
        facts = {f.business_id: f for f in (await db.execute(select(TerritoryFact))).scalars().all()}
    assert set(facts) == {"b1", "b2", "b4"}
    assert facts["b4"].phone == "" and facts["b4"].google_phone is True  # only "Google lists one"; never the number


async def test_a_new_member_changes_the_snapshot_and_the_old_one_is_dropped(db):
    w = await world(db)
    async with client(w["t1"]) as c:
        assert "Alpha Ltd" in names(await page(c))
        with org_scope(ORG):
            db.add(SuppressedCompany(org_id=ORG, company_number="01234561", label="joined"))
            await db.commit()
        TP.invalidate()
        assert "Alpha Ltd" not in names(await page(c))
    snaps = await snapshots(db)
    assert len(snaps) == 1 and snaps[0].row_count == 2


async def test_the_first_open_says_it_is_getting_ready_then_the_background_build_fills_it(db, monkeypatch):
    import asyncio

    w = await world(db)
    monkeypatch.setattr(T, "BUILD_INLINE", False)
    async with client(w["t1"]) as c:
        first = await page(c)
        assert first["building"] is True and first["rows"] == [] and first["counts"] is None
        await asyncio.gather(*list(T._TASKS))
        ready = await page(c)
        assert ready["building"] is False and ready["counts"]["all"] == 3


async def test_a_day_old_snapshot_is_served_while_the_new_one_is_built(db, monkeypatch):
    import asyncio
    from datetime import timedelta

    w = await world(db)
    async with client(w["t1"]) as c:
        await page(c)
        with org_scope(ORG):
            await db.execute(TerritorySnapshot.__table__.update().values(built_at=datetime.utcnow() - timedelta(hours=T.FRESH_HOURS + 1)))
            await db.commit()
        monkeypatch.setattr(T, "BUILD_INLINE", False)
        stale = await page(c)
        assert stale["stale"] is True and stale["counts"]["all"] == 3  # nobody waits for the rebuild
        await asyncio.gather(*list(T._TASKS))
    assert [s.status for s in await snapshots(db)] == ["ready"]


async def test_the_hourly_refresh_builds_every_advisors_territory_once(db):
    w = await world(db)
    assert await T.refresh_all() == 2  # BN1 (two people share it) and BN2
    assert await T.refresh_all() == 0  # fresh: nothing to do
    assert sorted(s.districts_key for s in await snapshots(db)) == ["BN1", "BN2"]



async def test_the_counts_are_read_from_the_stored_rows_and_an_action_changes_them_at_once(db, monkeypatch):
    w = await world(db)
    calls = []
    real = T.snapshot_rows

    async def counting(db_, org, snap_id, q="", ids=None):
        calls.append(ids is None)
        return await real(db_, org, snap_id, q, ids)

    async with client(w["t1"]) as c:
        await page(c)  # the first open of a territory stores its rows
        monkeypatch.setattr(T, "snapshot_rows", counting)
        before = await page(c, tile="call")
        assert calls.count(True) == 0  # counts and the filter are queries on the table: the whole territory is not decided again
        assert before["counts"]["call"] == 1
        await c.post("/api/territory/business/b1/do-not-contact", json={})
        after = await page(c)
        assert after["counts"]["call"] == 0 and after["counts"]["all"] == before["counts"]["all"]


async def test_new_in_your_areas_lists_new_companies_and_new_directors_newest_first(db):
    # plan 16, step 1.3: registered, or a director appointed, in the last 30 days; only the territory's own businesses; newest first.
    from datetime import timedelta

    from sqlalchemy import update

    w = await world(db)
    today = datetime.utcnow().date()
    await db.execute(update(B).where(B.id == "b1").values(incorporated_on=today - timedelta(days=10)))
    await db.execute(update(B).where(B.id == "b4").values(officers=[{"name": "NEW, Person", "appointed_on": (today - timedelta(days=5)).isoformat()},
                                                                  {"name": "OLD, Person", "appointed_on": "2010-01-01"}]))
    await db.execute(update(B).where(B.id == "b2").values(incorporated_on=today - timedelta(days=100),  # not new
                                                          officers=[{"name": "GONE, Person", "appointed_on": (today - timedelta(days=3)).isoformat(),
                                                                     "resigned_on": (today - timedelta(days=1)).isoformat()}]))  # resigned: not new
    await db.execute(update(B).where(B.id.in_(["b3", "b5"])).values(incorporated_on=today - timedelta(days=2)))  # a member, and BN2
    await db.commit()
    async with client(w["t1"]) as c:
        out = await page(c)
        new = out["new_in_area"]
        assert new["days"] == 30 and new["total"] == 2
        assert [r["id"] for r in new["rows"]] == ["b4", "b1"]
        assert new["rows"][0]["why"].startswith("New director ") and new["rows"][1]["why"].startswith("Registered ")
        assert (await page(c, page=2))["new_in_area"] is None  # only with the first page
    with org_scope(ORG):
        facts = {f.business_id: f for f in (await db.execute(select(TerritoryFact))).scalars().all()}
    assert facts["b1"].incorporated_on == today - timedelta(days=10)
    assert facts["b4"].new_director_on == (today - timedelta(days=5)).isoformat()
    assert facts["b2"].new_director_on == ""  # the only recent one resigned


# -- plan 17, C1: what came of each contact, and the lead status -----------------------------------------------------------
async def log(c, biz, **body):
    return await c.post(f"/api/territory/business/{biz}/activities", json=body)


async def row_of(c, biz):
    return next(x for x in (await page(c))["rows"] if x["id"] == biz)


@pytest.mark.parametrize("outcome,status", [("interested", "Interested"), ("not_now", "Not now"), ("joined", "Joined FSB"),
                                            ("do_not_contact", "Do not contact"), ("ceased_trading", "Ended"), ("no_answer", "Contacted")])
async def test_each_outcome_sets_the_lead_status(db, outcome, status):
    w = await world(db)
    async with client(w["t1"]) as c:
        assert (await row_of(c, "b1"))["status"]["label"] == "New"
        r = await log(c, "b1", kind="visit", outcome=outcome, spoke_to="owner")
        assert r.status_code == 200, r.text
        assert r.json()["status"]["label"] == status and r.json()["saved"]["outcome"] == outcome
        assert (await row_of(c, "b1"))["status"]["label"] == status


async def test_a_later_no_answer_keeps_an_earlier_interest_and_a_letter_or_note_alone(db):
    w = await world(db)
    async with client(w["t1"]) as c:
        assert (await log(c, "b2", kind="note", note="Owner is Sam")).json()["status"]["label"] == "New"  # a note isn't a contact
        assert (await log(c, "b2", kind="letter")).json()["status"]["label"] == "Contacted"  # one tap, no outcome
        await log(c, "b2", kind="visit", outcome="interested")
        out = (await log(c, "b2", kind="visit", outcome="no_answer")).json()
        assert out["status"]["label"] == "Interested"
        assert (await row_of(c, "b2"))["last"]["outcome_label"] == "No answer or not in"


async def test_asked_not_to_be_contacted_blocks_every_channel_at_once(db):
    w = await world(db)
    async with client(w["t1"]) as c:
        out = (await log(c, "b1", kind="call", outcome="do_not_contact", spoke_to="manager")).json()
        assert out["dnc"] is True
        assert all(out["channels"][ch]["reason"] == "Asked not to be contacted" for ch in ("visit", "post", "call", "email"))
        assert (await page(c))["counts"]["call"] == 0


async def test_ceased_trading_is_ended_and_kept_out_of_calls_and_campaigns(db):
    w = await world(db)
    async with client(w["t1"]) as c:
        out = (await log(c, "b1", kind="visit", outcome="ceased_trading")).json()
        assert out["status"]["code"] == "ended" and out["dnc"] is True
    with org_scope(ORG):
        entry = (await db.execute(select(DoNotContact).where(DoNotContact.business_id == "b1"))).scalars().one()
        assert entry.reason == "Ceased trading" and {"call", "email"} <= set(entry.channels) and entry.phone


async def test_a_wrong_number_blocks_calls_to_that_number_only(db):
    w = await world(db)
    async with client(w["t1"]) as c:
        out = (await log(c, "b1", kind="call", outcome="wrong_number")).json()
        assert out["channels"]["call"]["state"] == "no" and out["channels"]["email"]["state"] == "yes"
        assert out["dnc"] is False and out["status"]["label"] == "Contacted"
    with org_scope(ORG):
        entry = (await db.execute(select(DoNotContact).where(DoNotContact.reason == "Wrong number"))).scalars().one()
        assert entry.channels == ["call"] and entry.phone and entry.business_id is None


async def test_the_outcome_must_fit_the_kind(db):
    w = await world(db)
    async with client(w["t1"]) as c:
        for body in ({"kind": "visit"}, {"kind": "call"}, {"kind": "visit", "outcome": "voicemail"}, {"kind": "visit", "outcome": "wrong_number"},
                     {"kind": "note", "outcome": "interested"}, {"kind": "call", "outcome": "made_up"},
                     {"kind": "visit", "outcome": "interested", "spoke_to": "the cat"}, {"kind": "note", "note": "x" * 1001}):
            r = await log(c, "b1", **body)
            assert r.status_code == 400, body
        assert (await log(c, "b1", kind="call", outcome="voicemail")).status_code == 200
    with org_scope(ORG):
        assert len((await db.execute(select(BusinessActivity))).scalars().all()) == 1


async def test_the_time_it_happened_and_the_follow_up(db):
    from datetime import timedelta

    w = await world(db)
    now = datetime.utcnow()
    async with client(w["t1"]) as c:
        assert (await log(c, "b1", kind="note", occurred_at=(now + timedelta(hours=2)).isoformat() + "Z")).status_code == 400
        assert (await log(c, "b1", kind="note", occurred_at=(now - timedelta(days=31)).isoformat() + "Z")).status_code == 400
        assert (await log(c, "b1", kind="note", follow_up="next year")).status_code == 400
        assert (await log(c, "b1", kind="note", follow_up=(now - timedelta(days=2)).date().isoformat())).status_code == 400
        when = (now - timedelta(days=3)).replace(microsecond=0)
        saved = (await log(c, "b1", kind="visit", outcome="not_now", occurred_at=when.isoformat() + "Z", follow_up="1w")).json()["saved"]
        assert saved["at"].startswith(when.isoformat()) and saved["follow_up_due"] == (now.date() + timedelta(days=7)).isoformat()


async def test_a_replayed_entry_is_saved_once(db):
    w = await world(db)
    async with client(w["t1"]) as c:
        body = {"kind": "visit", "outcome": "interested", "client_id": "act_0123456789abcdef", "created_offline": True}
        first = (await log(c, "b1", **body)).json()["saved"]
        again = (await log(c, "b1", **body)).json()["saved"]
        assert first["id"] == again["id"]
        assert (await log(c, "b1", **{**body, "client_id": "bad id!"})).status_code == 400
    with org_scope(ORG):
        rows = (await db.execute(select(BusinessActivity))).scalars().all()
        assert len(rows) == 1 and rows[0].created_offline is True


async def test_the_panel_offers_the_outcomes_for_each_kind(db):
    w = await world(db)
    async with client(w["t1"]) as c:
        out = (await c.get("/api/territory/business/b1")).json()
        codes = {k: [o["code"] for o in v] for k, v in out["outcomes"].items()}
        assert codes["call"] == ["no_answer", "voicemail", "interested", "not_now", "wrong_number", "ceased_trading", "joined", "do_not_contact"]
        assert "voicemail" not in codes["visit"] and codes["letter"] == [] and codes["note"] == []


# -- plan 17, C3: follow-ups ------------------------------------------------------------------------------------------------
async def test_follow_ups_due_have_their_own_tile_oldest_first_and_close_on_the_next_entry(db):
    from datetime import timedelta

    from sqlalchemy import update

    w = await world(db)
    async with client(w["t1"]) as c:
        await log(c, "b1", kind="visit", outcome="not_now", follow_up="3d")
        await log(c, "b2", kind="note", note="Ring back", follow_up="1w")
        await log(c, "b4", kind="note", note="Not due yet", follow_up="2w")
        out = await page(c)
        assert out["counts"]["follow_up"] == 0  # nothing is due today yet
        # Move the first two into the past: b2 became due before b1.
        with org_scope(ORG):
            today = datetime.utcnow().date()
            await db.execute(update(BusinessActivity).where(BusinessActivity.business_id == "b1").values(follow_up_due=today))
            await db.execute(update(BusinessActivity).where(BusinessActivity.business_id == "b2").values(follow_up_due=today - timedelta(days=2)))
            await db.commit()
        due = await page(c, tile="follow_up")
        assert [r["id"] for r in due["rows"]] == ["b2", "b1"] and due["counts"]["follow_up"] == 2 == due["total"]
        assert due["rows"][0]["follow_up_due"] == (today - timedelta(days=2)).isoformat()
        # Another advisor's follow-ups aren't theirs to do.
    async with client(w["adm"]) as c:
        assert (await page(c, **{"for": w["u2"].id}))["counts"]["follow_up"] == 0
    async with client(w["t1"]) as c:
        await log(c, "b2", kind="letter")
        after = await page(c, tile="follow_up")
        assert [r["id"] for r in after["rows"]] == ["b1"]
    with org_scope(ORG):
        old = (await db.execute(select(BusinessActivity).where(BusinessActivity.business_id == "b2", BusinessActivity.kind == "note"))).scalars().one()
        assert old.follow_up_done_at is not None


# -- plan 17, C4: contacted recently by another advisor ----------------------------------------------------------------------
async def test_another_advisor_sees_a_recent_contact_for_thirty_days(db):
    from datetime import timedelta

    from sqlalchemy import update

    w = await world(db)
    with org_scope(ORG):
        await db.execute(update(OperatorDataScope).where(OperatorDataScope.operator_id == w["u2"].id).values(districts=["BN1", "BN2"]))
        await db.commit()
    async with client(w["t1"]) as c:
        await log(c, "b1", kind="call", outcome="no_answer")
        await log(c, "b2", kind="note", note="A note isn't a contact")
        assert (await row_of(c, "b1"))["recent_other"] is None  # their own call
    async with client(w["t2"]) as c:
        rows = {r["id"]: r for r in (await page(c))["rows"]}
        assert rows["b1"]["recent_other"]["by_name"] == "Tone" and rows["b1"]["recent_other"]["kind"] == "call"
        assert rows["b2"]["recent_other"] is None
        assert (await c.get("/api/territory/business/b1")).json()["recent_other"]["kind"] == "call"
    with org_scope(ORG):
        await db.execute(update(BusinessActivity).values(occurred_at=datetime.utcnow() - timedelta(days=31)))
        await db.commit()
    async with client(w["t2"]) as c:
        assert (await row_of(c, "b1"))["recent_other"] is None


# -- plan 17, C5: the email address a sole trader gives ----------------------------------------------------------------------
async def test_the_address_a_sole_trader_gives_becomes_their_email_here(db):
    from app.models.models import LeadAccount

    w = await world(db)
    await db.execute(text("UPDATE business_records SET email = '' WHERE id = 'b2'"))
    await db.commit()
    with org_scope(ORG):
        db.add(LeadAccount(id="la_b2", name="Sam the Sole Trader", business_record_id="b2", email=""))
        await db.commit()
    async with client(w["t1"]) as c:
        before = (await c.get("/api/territory/business/b2")).json()
        assert before["channels"]["email"] == {"state": "no", "reason": "No email address yet", "action": "record_permission"}
        body = {"channel": "email", "method": "visit", "wording": "Yes, email me."}
        assert (await c.post("/api/territory/business/b2/permissions", json=body)).status_code == 400  # the address is needed
        out = (await c.post("/api/territory/business/b2/permissions", json={**body, "email": "Sam@Example.co.uk"})).json()
        assert out["channels"]["email"]["state"] == "yes" and out["email"] == "sam@example.co.uk"
        assert out["email_source"] == "From the business itself"
        assert out["permissions"][0]["email"] == "sam@example.co.uk"
        assert next(r for r in (await page(c))["rows"] if r["id"] == "b2")["channels"]["email"]["state"] == "yes"
        # A withdrawal stops it, and the address goes on the suppression list.
        out = (await c.post("/api/territory/business/b2/permissions", json={"channel": "email", "granted": False, "method": "call"})).json()
        assert out["channels"]["email"]["state"] == "no" and out["email"] == ""
    with org_scope(ORG):
        acc = (await db.execute(select(LeadAccount).where(LeadAccount.id == "la_b2"))).scalars().one()
        assert acc.email == "sam@example.co.uk" and acc.field_sources["email"] == "business"
    from app.models.models import EmailSuppression

    assert "sam@example.co.uk" in {e.lower() for e in (await db.execute(select(EmailSuppression.email))).scalars().all()}


async def test_they_said_yes_to_email_on_the_outcome_sheet(db):
    w = await world(db)
    async with client(w["t1"]) as c:
        bad = await log(c, "b2", kind="visit", outcome="interested", email_permission={"granted": True, "email": "nope"})
        assert bad.status_code == 400 and "email address" in bad.json()["detail"]
        out = (await log(c, "b2", kind="visit", outcome="interested", email_permission={"granted": True, "email": "sam@samsplumbing.co.uk"})).json()
        assert out["channels"]["email"]["state"] == "yes"
        assert out["permissions"][0]["method"] == "visit" and "Test Org" in out["permissions"][0]["wording"]


# -- plan 17, C6: a call against the rules is kept and flagged (D3) ----------------------------------------------------------
async def test_a_call_to_a_tps_number_is_kept_flagged_and_shown_to_admins(db):
    w = await world(db)
    async with client(w["t1"]) as c:
        r = await log(c, "b2", kind="call", outcome="interested", spoke_to="owner")  # Sam is a sole trader on TPS
        assert r.status_code == 200, r.text
        assert r.json()["saved"]["flag"] == "Number is on TPS"
        assert r.json()["message"] == "Logged. This number is on TPS, so your administrator will see this call."
        ok = (await log(c, "b1", kind="call", outcome="interested")).json()  # a company, number clear: allowed
        assert ok["saved"]["flag"] == "" and ok["message"] == "Logged."
        # A "do not contact" outcome blocks calls only after the call: the call itself was allowed.
        assert (await log(c, "b1", kind="call", outcome="do_not_contact")).json()["saved"]["flag"] == ""
        mine = await page(c)
        assert "flagged" not in mine["counts"]  # advisors don't get the administrators' filter
        assert (await page(c, tile="flagged"))["tile"] == "all"
    async with client(w["adm"]) as c:
        out = await page(c, **{"for": w["u1"].id})
        assert out["counts"]["flagged"] == 1
        assert [r["id"] for r in (await page(c, tile="flagged", **{"for": w["u1"].id}))["rows"]] == ["b2"]
    with org_scope(ORG):
        assert "activity.flagged" in set((await db.execute(select(AuditLog.action))).scalars().all())
        assert len((await db.execute(select(BusinessActivity))).scalars().all()) == 3  # nothing refused


# -- plan 17, C7: edit or delete your own entry within 24 hours ---------------------------------------------------------------
async def test_an_advisor_edits_or_deletes_only_their_own_entry_within_a_day_and_the_old_version_stays(db):
    from datetime import timedelta

    from sqlalchemy import update

    from app.models.models import BusinessActivityVersion

    w = await world(db)
    async with client(w["t1"]) as c:
        saved = (await log(c, "b1", kind="visit", outcome="not_now", note="Busy")).json()["saved"]
        other = (await log(c, "b4", kind="note", note="Gone by tomorrow")).json()["saved"]
        panel = (await c.get("/api/territory/business/b1")).json()
        assert panel["activities"][0]["can_edit"] is True
        r = await c.patch(f"/api/territory/activities/{saved['id']}", json={"outcome": "interested", "note": "Come back Tuesday"})
        assert r.status_code == 200, r.text
        assert r.json()["status"]["label"] == "Interested" and r.json()["saved"]["edited"] is True
        assert (await c.patch(f"/api/territory/activities/{saved['id']}", json={"outcome": "voicemail"})).status_code == 400  # not for a visit
    async with client(w["adm"]) as c:  # nobody but the advisor changes or deletes their entries
        assert (await c.patch(f"/api/territory/activities/{saved['id']}", json={"note": "x"})).status_code == 403
        assert (await c.delete(f"/api/territory/activities/{saved['id']}")).status_code == 403
    async with client(w["t2"]) as c:
        assert (await c.delete(f"/api/territory/activities/{saved['id']}")).status_code == 403
    with org_scope(ORG):
        old = (await db.execute(select(BusinessActivityVersion))).scalars().one()
        assert old.activity_id == saved["id"] and old.old["outcome"] == "not_now" and old.old["note"] == "Busy"
        await db.execute(update(BusinessActivity).where(BusinessActivity.id == other["id"]).values(at=datetime.utcnow() - timedelta(hours=25)))
        await db.commit()
    async with client(w["t1"]) as c:
        assert (await c.patch(f"/api/territory/activities/{other['id']}", json={"note": "late"})).status_code == 403  # more than 24 hours
        r = await c.delete(f"/api/territory/activities/{saved['id']}")
        assert r.status_code == 200 and r.json()["status"]["label"] == "New" and r.json()["activities"] == []
        assert (await row_of(c, "b1"))["last"] is None
        assert (await c.patch(f"/api/territory/activities/{saved['id']}", json={"note": "x"})).status_code == 404
    with org_scope(ORG):
        kept = (await db.execute(select(BusinessActivity).where(BusinessActivity.id == saved["id"]))).scalars().one()
        assert kept.deleted_at is not None and kept.note == "Come back Tuesday"  # hidden, never removed
        assert {"activity.edited", "activity.deleted"} <= set((await db.execute(select(AuditLog.action))).scalars().all())


def test_the_versions_table_is_row_level_secured():
    assert "business_activity_versions" in TENANT_TABLES


# -- plan 17, C8: the soft opt-in ---------------------------------------------------------------------------------------------
async def test_a_soft_opt_in_lets_a_sole_trader_be_emailed_like_a_permission(db):
    w = await world(db)
    async with client(w["t1"]) as c:
        base = {"channel": "email", "method": "soft_opt_in", "email": "sam@samsplumbing.co.uk"}
        assert (await c.post("/api/territory/business/b2/permissions", json={**base, "basis": "friend"})).status_code == 400
        assert (await c.post("/api/territory/business/b2/permissions", json={**base, "basis": "lapsed_customer"})).status_code == 400  # no date
        assert (await c.post("/api/territory/business/b2/permissions", json={**base, "channel": "call", "basis": "lapsed_customer",
                                                                           "basis_on": "2025-06-01"})).status_code == 400  # email only
        r = await c.post("/api/territory/business/b2/permissions", json={**base, "basis": "lapsed_customer", "basis_on": "2025-06-01"})
        assert r.status_code == 200, r.text
        out = r.json()
        assert out["channels"]["email"]["state"] == "yes" and out["channels"]["email"]["reason"].startswith("Soft opt-in")
        p = out["permissions"][0]
        assert p["method"] == "soft_opt_in" and p["basis"] == "lapsed_customer" and p["basis_on"] == "2025-06-01"
        assert "Past (lapsed) customer since 2025-06-01" in p["wording"]
        assert out["channels"]["call"]["reason"] == "Number is on TPS"  # never a call permission


# -- plan 17, C9: the advisor's own CSV ---------------------------------------------------------------------------------------
async def test_an_advisor_exports_only_their_own_activity_and_only_with_export_on(db):
    import csv
    import io

    from sqlalchemy import update

    w = await world(db)
    with org_scope(ORG):
        await db.execute(update(OperatorDataScope).where(OperatorDataScope.operator_id == w["u2"].id).values(districts=["BN1", "BN2"]))
        await db.commit()
    async with client(w["t1"]) as c:
        await log(c, "b1", kind="visit", outcome="interested", spoke_to="owner", note="=HYPERLINK(1)", follow_up="1w")
        await log(c, "b2", kind="letter")
    async with client(w["t2"]) as c:
        await log(c, "b1", kind="call", outcome="no_answer")
    async with client(w["t1"]) as c:
        r = await c.get("/api/territory/activities.csv")
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
        rows = list(csv.reader(io.StringIO(r.text)))
        assert rows[0] == T.CSV_COLUMNS and len(rows) == 3  # their visit and letter; not the other advisor's call
        visit = rows[1]
        assert visit[1:6] == ["Alpha Ltd", "01234561", "Visit", "Spoke: interested", "The owner"]
        assert visit[6] == "'=HYPERLINK(1)" and visit[8] == "no"  # never run as a formula
        assert (await c.get("/api/territory/activities.csv", params={"from": "2030-01-02", "to": "2030-01-01"})).status_code == 400
        old = await c.get("/api/territory/activities.csv", params={"from": "2020-01-01", "to": "2020-01-31"})
        assert len(list(csv.reader(io.StringIO(old.text)))) == 1
    with org_scope(ORG):
        await db.execute(update(OperatorDataScope).where(OperatorDataScope.operator_id == w["u1"].id).values(allow_export=False))
        await db.commit()
    async with client(w["t1"]) as c:
        assert (await c.get("/api/territory/activities.csv")).status_code == 403


# -- Improvement 2.2: lit buttons and the filters for every advisor ----------------------------------------------------------
async def test_notes_follow_ups_and_do_not_contact_are_filters_and_rows_say_what_was_logged(db):
    w = await world(db)
    async with client(w["t1"]) as c:
        await log(c, "b2", kind="note", note="Owner is Sam", follow_up="1w")
        await log(c, "b4", kind="letter")
        await c.post("/api/territory/business/b1/do-not-contact", json={"reason": "Asked on the doorstep"})
        out = await page(c)
        assert out["counts"]["noted"] == 1 and out["counts"]["follow_up_set"] == 1 and out["counts"]["dnc"] == 1
        rows = {r["id"]: r for r in out["rows"]}
        assert rows["b2"]["logged"] == ["note"] and rows["b4"]["logged"] == ["letter"]
        assert [r["id"] for r in (await page(c, tile="noted"))["rows"]] == ["b2"]
        assert [r["id"] for r in (await page(c, tile="follow_up_set"))["rows"]] == ["b2"]
        assert [r["id"] for r in (await page(c, tile="dnc"))["rows"]] == ["b1"]
        assert (await c.get("/api/territory/business/b2")).json()["logged"] == ["note"]
