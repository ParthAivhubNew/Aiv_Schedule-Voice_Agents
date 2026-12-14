"""Team activity (plan 17, D3): who is on the page, the period, counts that add up to the totals and match the activity table, the badges,
and the CSV for someone allowed to export."""
from datetime import date, datetime, timedelta

import httpx
import pytest
from sqlalchemy import func, select, text

from app.core.tenancy import org_scope
from app.main import app
from app.models.models import AuditLog, BusinessActivity, ContactPermission, OperatorDataScope
from app.services import team_activity as TA
from tests.conftest import make_user

pytestmark = pytest.mark.db

ORG = "org_team"
HAS_C1 = hasattr(BusinessActivity, "outcome")  # workstream C's columns (outcome, follow-ups, flag, deleted)


def client(token):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", headers={"Authorization": f"Bearer {token}"})


def act(by, biz, kind, ago=timedelta(hours=1), **more):
    return BusinessActivity(org_id=ORG, business_id=biz, kind=kind, by_id=by.id, by_name=by.name, at=datetime.utcnow() - ago, **more)


async def world(db):
    await db.execute(text("INSERT INTO organizations (id, name, slug, status) VALUES (:i, 'Team Org', :i, 'active')"), {"i": ORG})
    await db.commit()
    adm, ta = await make_user(db, "tmadm", "Admin", org_id=ORG)
    boss, tb = await make_user(db, "tmboss", "Regional manager", org_id=ORG)
    lone, tl = await make_user(db, "tmlone", "Regional manager", org_id=ORG)
    ann, tann = await make_user(db, "ann", "Operator", org_id=ORG)
    ann.last_login_at = datetime.utcnow() - timedelta(hours=2)
    bob, _ = await make_user(db, "bob", "Operator", org_id=ORG)
    cat, _ = await make_user(db, "cat", "Operator", org_id=ORG)  # someone else's advisor
    _dan, tdan = await make_user(db, "dan", "Operator", org_id=ORG)  # no territory
    with org_scope(ORG):
        db.add_all([OperatorDataScope(operator_id=ann.id, org_id=ORG, districts=["BN1"], manager_id=boss.id),
                    OperatorDataScope(operator_id=bob.id, org_id=ORG, districts=["BN2", "BN3"], manager_id=boss.id),
                    OperatorDataScope(operator_id=cat.id, org_id=ORG, districts=["BN9"]),
                    act(ann, "b1", "visit"), act(ann, "b1", "call"), act(ann, "b2", "letter"), act(ann, "b3", "note"),
                    act(ann, "b4", "visit", ago=timedelta(days=60)),  # outside the period
                    act(bob, "b5", "visit"), act(bob, "b6", "visit"),
                    act(cat, "b7", "call"),
                    ContactPermission(org_id=ORG, business_id="b1", channel="email", granted=True, by_id=ann.id, by_name="Ann"),
                    ContactPermission(org_id=ORG, business_id="b2", channel="call", granted=True, by_id=ann.id, by_name="Ann"),
                    ContactPermission(org_id=ORG, business_id="b9", channel="email", granted=False, by_id=bob.id, by_name="Bob")])
        await db.commit()
    return {"ta": ta, "tb": tb, "tl": tl, "tann": tann, "tdan": tdan, "boss": boss, "ann": ann, "bob": bob, "cat": cat}


def last30():
    t = TA.today()
    return {"period": "custom", "from": (t - timedelta(days=30)).isoformat(), "to": t.isoformat()}


async def get(c, **params):
    r = await c.get("/api/team/activity", params=params)
    assert r.status_code == 200, r.text
    return r.json()


async def test_a_manager_sees_their_advisors_and_an_admin_sees_everyone_with_a_territory(db):
    w = await world(db)
    async with client(w["tb"]) as c:
        out = await get(c, **last30())
        assert out["scope"] == "manager" and out["banner"] == TA.BANNER
        assert [r["name"] for r in out["rows"]] == ["Ann", "Bob"] and out["advisors"] == 2
        ann = out["rows"][0]
        assert ann["districts"] == ["BN1"]
        assert (ann["contacted"], ann["visits"], ann["calls"], ann["letters"], ann["email_permissions"]) == (2, 1, 1, 1, 1)  # a note isn't a contact
        assert ann["last_signed_in"] and ann["last_activity"]
    async with client(w["ta"]) as c:
        out = await get(c, **last30())
        assert out["scope"] == "admin" and out["banner"] == "" and out["can_export"] is True
        assert [r["name"] for r in out["rows"]] == ["Ann", "Bob", "Cat"]  # Dan has no territory
    async with client(w["tl"]) as c:
        out = await get(c)
        assert out["rows"] == [] and out["message"] == TA.NO_ADVISORS
    async with client(w["tann"]) as c:  # an advisor isn't a manager: My activity, their own row only, no badges, no org-wide stage changes
        out = await get(c, **last30())
        assert out["scope"] == "self" and [r["name"] for r in out["rows"]] == ["Ann"] and out["banner"] == ""
        assert out["rows"][0]["badges"] == [] and out["badges"] == {}
        assert out["totals"]["visits"] == 1 and out["totals"]["contacted"] == 2  # Bob's and Cat's visits aren't hers
        r = await c.get("/api/team/stage-changes")
        assert r.status_code == 403 and r.json()["detail"] == TA.NOT_ALLOWED
    async with client(w["tdan"]) as c:  # no territory: nothing to show
        r = await c.get("/api/team/activity")
        assert r.status_code == 403 and r.json()["detail"] == TA.NO_OWN_TERRITORY


async def test_the_totals_are_the_sum_of_the_rows_and_match_the_activity_table(db):
    w = await world(db)
    async with client(w["ta"]) as c:
        out = await get(c, **last30())
    for k in TA.COUNTS:
        assert out["totals"][k] == sum(r[k] for r in out["rows"]), k
    p = TA.period_bounds(**{"period": "custom", "start": out["period"]["from"], "end": out["period"]["to"]})
    with org_scope(ORG):
        for kind, key in (("visit", "visits"), ("call", "calls"), ("letter", "letters")):
            n = (await db.execute(select(func.count()).select_from(BusinessActivity)
                                  .where(BusinessActivity.kind == kind, BusinessActivity.at >= p["start"], BusinessActivity.at < p["end"]))).scalar()
            assert out["totals"][key] == n, kind
    assert (out["totals"]["visits"], out["totals"]["calls"], out["totals"]["contacted"]) == (3, 2, 5)


async def test_the_period_follows_uk_weeks_and_months_and_checks_own_dates():
    monday_bst = datetime(2026, 6, 15, 10, 0)  # a Monday in summer time (UTC)
    p = TA.period_bounds("this_week", now=monday_bst)
    assert (p["from"], p["to"]) == ("2026-06-15", "2026-06-21")
    assert p["start"] == datetime(2026, 6, 14, 23, 0)  # midnight in the UK is 23:00 UTC in summer
    p = TA.period_bounds("last_week", now=datetime(2026, 12, 2, 12, 0))
    assert (p["from"], p["to"], p["start"], p["end"]) == ("2026-11-23", "2026-11-29", datetime(2026, 11, 23), datetime(2026, 11, 30))
    p = TA.period_bounds("this_month", now=datetime(2026, 2, 10))
    assert (p["from"], p["to"]) == ("2026-02-01", "2026-02-28")
    p = TA.period_bounds("custom", "2026-11-01", "2026-11-01")
    assert p["end"] - p["start"] == timedelta(days=1) and p["words"] == "for these dates"
    for bad in (("custom", "2026-11-02", "2026-11-01"), ("custom", "", ""), ("custom", "2025-01-01", "2026-06-01"), ("fortnight", "", "")):
        with pytest.raises(TA.TeamProblem) as err:
            TA.period_bounds(*bad)
        assert err.value.status == 400


def test_the_badges():
    now = datetime(2026, 12, 2, 12, 0)
    rows = [{"name": "A", "contacted": 9, "email_permissions": 0, "follow_ups_overdue": 0, "last_activity": now},
            {"name": "B", "contacted": 9, "email_permissions": 1, "follow_ups_overdue": 6, "last_activity": now},  # ties share it
            {"name": "C", "contacted": 2, "email_permissions": 4, "follow_ups_overdue": 0, "last_activity": now},  # top for permissions
            {"name": "D", "contacted": 1, "email_permissions": 0, "follow_ups_overdue": 0, "last_activity": now - timedelta(days=8)},
            {"name": "E", "contacted": 1, "email_permissions": 0, "follow_ups_overdue": 5, "last_activity": now - timedelta(days=6)},
            {"name": "F", "contacted": 0, "email_permissions": 0, "follow_ups_overdue": 0, "last_activity": None}]
    TA.badges(rows, now)
    assert [r["badges"] for r in rows] == [["champion"], ["champion", "support"], ["champion"], ["support"], ["on_track"], ["support"]]
    nobody = [{"name": "Z", "contacted": 0, "email_permissions": 0, "follow_ups_overdue": 0, "last_activity": now}]
    TA.badges(nobody, now)
    assert nobody[0]["badges"] == ["on_track"]  # nobody is champion of nothing


@pytest.mark.skipif(not HAS_C1, reason="needs workstream C's activity columns (C1)")
async def test_outcomes_follow_ups_flags_and_deleted_entries(db):
    w = await world(db)
    ann, bob = w["ann"], w["bob"]
    t = TA.today()
    with org_scope(ORG):
        db.add_all([act(ann, "c1", "visit", outcome="interested"), act(ann, "c1", "call", outcome="interested"),
                    act(ann, "c2", "visit", outcome="joined"),
                    act(ann, "c3", "call", outcome="no_answer", flag="Number is on TPS"),
                    act(ann, "c4", "visit", deleted_at=datetime.utcnow()),  # deleted: never counted
                    *[act(bob, f"f{i}", "note", follow_up_due=t - timedelta(days=1)) for i in range(6)],
                    act(bob, "f9", "note", follow_up_due=t - timedelta(days=1), follow_up_done_at=datetime.utcnow()),
                    act(bob, "f8", "note", follow_up_due=t)])  # due today: not overdue yet
        await db.commit()
    async with client(w["tb"]) as c:
        rows = {r["name"]: r for r in (await get(c, **last30()))["rows"]}
    a, b = rows["Ann"], rows["Bob"]
    assert (a["interested"], a["joined"], a["flagged_calls"]) == (1, 1, 1)
    assert a["visits"] == 3 and a["contacted"] == 5  # c4 is deleted
    assert b["follow_ups_overdue"] == 6 and "support" in b["badges"]


async def test_the_csv_is_for_someone_allowed_to_export_and_is_recorded(db):
    w = await world(db)
    async with client(w["tb"]) as c:
        out = await get(c, **last30())
        assert out["can_export"] is True
        r = await c.get("/api/team/activity.csv", params=last30())
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
        assert "attachment" in r.headers["content-disposition"]
        lines = r.content.decode("utf-8-sig").strip().splitlines()
        assert lines[0].startswith("Advisor,Territory,Last signed in,Businesses contacted,Visits,Calls,Letters,Email permissions")
        assert lines[1].startswith("Ann,BN1,") and lines[2].startswith("Bob,BN2 BN3,")
        assert lines[-1].startswith("Team total,2 advisors,,4,3,1,1,1,")
    with org_scope(ORG):
        assert (await db.execute(select(AuditLog.action).where(AuditLog.action == "team.activity_exported"))).scalars().all() == ["team.activity_exported"]
        db.add(OperatorDataScope(operator_id=w["boss"].id, org_id=ORG, districts=[], allow_export=False))
        await db.commit()
    async with client(w["tb"]) as c:
        assert (await get(c))["can_export"] is False
        r = await c.get("/api/team/activity.csv")
        assert r.status_code == 403 and "Export is switched off" in r.json()["detail"]
