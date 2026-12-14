"""An advisor's own workflows (Improvement 2.3): they start only from what that advisor logs in My territory, use only steps that cost nothing
and contact nobody, stay apart from the organisation's workflows, and tell only their owner."""
from datetime import datetime, timedelta

import pytest
from sqlalchemy import select, update

from app.core.tenancy import org_scope
from app.main import app
from app.models.models import BusinessActivity, OperatorDataScope, WorkflowRun
from app.services import connections as CONN
from app.services import tenant_policy as TP
from app.services import territory as T
from app.services import workflows as W
from tests.test_territory import ORG, client, world

pytestmark = pytest.mark.db

NOT_NOW = {"name": "Not now: two weeks", "event": "territory.logged", "when": {"outcome": "not_now"},
           "do": [{"type": "action", "action": "territory_follow_up", "value": "", "days": 14}]}


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    from app.api.connected_home import need_any_plan

    TP.invalidate()
    monkeypatch.setattr(T, "BUILD_INLINE", True)
    app.dependency_overrides[need_any_plan] = lambda: None
    fired = []
    monkeypatch.setattr(CONN, "emit", lambda org, event, data, event_id="": fired.append((org, event, data)))
    yield fired
    app.dependency_overrides.pop(need_any_plan, None)
    TP.invalidate()


async def fire(fired):
    for org, event, data in list(fired):
        with org_scope(org):
            await W.on_event(org, event, data)
    fired.clear()


async def runs(db):
    db.expire_all()
    with org_scope(ORG):
        rows = (await db.execute(select(WorkflowRun).order_by(WorkflowRun.created_at))).scalars().all()
        out = [(r.workflow_name, r.status, [l["result"] for l in r.log]) for r in rows]
        await db.rollback()
    return out


async def test_an_advisor_saves_only_safe_workflows_and_the_organisations_stay_untouched(db, setup):
    w = await world(db)
    async with client(w["adm"]) as c:
        r = await c.put("/api/together/workflows", json={"workflows": [{"name": "Org one", "event": "call.completed", "when": {},
                                                                        "do": [{"type": "action", "action": "set_stage", "value": "interested"}]}]})
        assert r.status_code == 200, r.text
    async with client(w["t1"]) as c:
        for bad in ({**NOT_NOW, "do": [{"type": "action", "action": "webhook", "value": "https://example.com/hook"}]},
                    {**NOT_NOW, "do": [{"type": "action", "action": "send_email", "value": "Hi", "subject": "Hi"}]},
                    {**NOT_NOW, "do": [{"type": "action", "action": "add_dnc", "value": "x"}]},
                    {**NOT_NOW, "event": "call.completed", "when": {}}):
            r = await c.put("/api/together/my-workflows", json={"workflows": [bad]})
            assert r.status_code == 400, bad
        r = await c.put("/api/together/my-workflows", json={"workflows": [NOT_NOW]})
        assert r.status_code == 200, r.text
        mine = (await c.get("/api/together/my-workflows")).json()
        assert [x["name"] for x in mine["workflows"]] == ["Not now: two weeks"] and mine["own"] is True
        assert set(mine["action_info"]) == W.OWN_ACTIONS and set(mine["event_info"]) == W.OWN_EVENTS
        assert (await c.put("/api/together/workflows", json={"workflows": []})).status_code == 403  # the organisation's list is not theirs
    async with client(w["adm"]) as c:
        out = (await c.get("/api/together/workflows")).json()
        assert [x["name"] for x in out["workflows"]] == ["Org one"]
        assert [(x["name"], x["owner_name"]) for x in out["advisor_workflows"]] == [("Not now: two weeks", "Tone")]
        await c.put("/api/together/workflows", json={"workflows": out["workflows"]})  # an admin saving the org list keeps the advisor's
        wid = out["advisor_workflows"][0]["id"]
        assert (await c.put(f"/api/together/advisor-workflows/{wid}/enabled", json={"enabled": False})).json()["workflow"]["enabled"] is False
    async with client(w["t1"]) as c:
        mine = (await c.get("/api/together/my-workflows")).json()["workflows"]
        assert mine[0]["enabled"] is False and mine[0]["off_by_admin"] is True
        await c.put("/api/together/my-workflows", json={"workflows": [{**mine[0], "enabled": True}]})  # the advisor can't switch it back on
        assert (await c.get("/api/together/my-workflows")).json()["workflows"][0]["enabled"] is False
    async with client(w["adm"]) as c:
        await c.put(f"/api/together/advisor-workflows/{wid}/enabled", json={"enabled": True})
    async with client(w["t1"]) as c:
        assert (await c.get("/api/together/my-workflows")).json()["workflows"][0]["enabled"] is True


async def test_a_logged_not_now_plans_the_follow_up_once_and_only_for_its_owner(db, setup):
    w = await world(db)
    u2 = w["u2"].id
    async with client(w["t1"]) as c:
        await c.put("/api/together/my-workflows", json={"workflows": [NOT_NOW]})
        r = await c.post("/api/territory/business/b1/activities", json={"kind": "visit", "outcome": "not_now", "client_id": "act_00000000-aaaa-4aaa-8aaa-000000000001"})
        assert r.status_code == 200, r.text
    replay = list(setup)
    await fire(setup)
    setup.extend(replay)
    await fire(setup)  # the same entry again: it already ran
    assert await runs(db) == [("Not now: two weeks", "done", [f"planned a follow-up on Alpha Ltd for {(datetime.utcnow() + timedelta(days=14)).strftime('%d %b')}"])]
    async with client(w["t1"]) as c:
        due = (await c.get("/api/territory", params={"tile": "follow_up_set"})).json()
        assert [x["id"] for x in due["rows"]] == ["b1"]
    with org_scope(ORG):
        await db.execute(update(OperatorDataScope).where(OperatorDataScope.operator_id == u2).values(districts=["BN1", "BN2"]))
        await db.commit()
    async with client(w["t2"]) as c:  # someone else logging the same thing doesn't run Tone's workflow
        await c.post("/api/territory/business/b2/activities", json={"kind": "visit", "outcome": "not_now"})
    await fire(setup)
    assert len(await runs(db)) == 1
    async with client(w["t1"]) as c:
        mine = (await c.get("/api/together/my-workflows/runs")).json()["runs"]
        assert [r["workflow_name"] for r in mine] == ["Not now: two weeks"]
    async with client(w["t2"]) as c:
        assert (await c.get("/api/together/my-workflows/runs")).json()["runs"] == []
        assert (await c.post(f"/api/together/my-workflows/runs/{mine[0]['id']}/cancel")).status_code == 404
        assert mine[0]["id"] not in [r["id"] for r in (await c.get("/api/together/workflow-runs")).json()["runs"]]  # nor in the organisation's list
    async with client(w["adm"]) as c:
        assert mine[0]["id"] in [r["id"] for r in (await c.get("/api/together/workflow-runs")).json()["runs"]]


async def test_a_reminder_reaches_only_its_owner_and_a_note_starts_nothing_again(db, setup):
    w = await world(db)
    u1 = w["u1"].id
    flow = {"name": "Remind me", "event": "territory.logged", "when": {"kind": "call"},
            "do": [{"type": "action", "action": "territory_note", "value": "Called by the workflow"},
                   {"type": "action", "action": "notify", "value": "Ring {{business}} back"}]}
    async with client(w["t1"]) as c:
        assert (await c.put("/api/together/my-workflows", json={"workflows": [flow]})).status_code == 200
        await c.post("/api/territory/business/b1/activities", json={"kind": "call", "outcome": "no_answer"})
    assert len(setup) == 1
    await fire(setup)
    assert setup == []  # the note the workflow wrote doesn't start a workflow
    with org_scope(ORG):
        notes = (await db.execute(select(BusinessActivity).where(BusinessActivity.kind == "note"))).scalars().all()
        assert [(n.note, n.by_id) for n in notes] == [("Called by the workflow", u1)]
        await db.rollback()
    async with client(w["t1"]) as c:
        assert [n["text"] for n in (await c.get("/api/profile/notifications")).json()] == ["Ring Alpha Ltd back"]
    async with client(w["t2"]) as c:
        assert (await c.get("/api/profile/notifications")).json() == []
    async with client(w["adm"]) as c:
        assert (await c.get("/api/profile/notifications")).json() == []


async def test_a_run_that_waited_stops_when_the_business_left_the_territory(db, setup):
    w = await world(db)
    flow = {"name": "Later", "event": "territory.logged", "when": {}, "do": [{"type": "wait", "hours": 24}, {"type": "action", "action": "notify", "value": "Go back"}]}
    async with client(w["t1"]) as c:
        await c.put("/api/together/my-workflows", json={"workflows": [flow]})
        await c.post("/api/territory/business/b1/activities", json={"kind": "letter"})
    await fire(setup)
    with org_scope(ORG):
        await db.execute(update(OperatorDataScope).where(OperatorDataScope.operator_id == w["u1"].id).values(districts=["BN9"]))
        await db.execute(update(WorkflowRun).values(resume_at=datetime.utcnow() - timedelta(minutes=1)))
        await db.commit()
    await W.resume_due()
    got = await runs(db)
    assert got[0][1] == "stopped" and got[0][2][-1] == "The business is no longer in their territory."


async def test_someone_without_a_territory_has_no_own_workflows(db, setup):
    w = await world(db)
    async with client(w["adm"]) as c:  # the admin in this world has no territory
        r = await c.get("/api/together/my-workflows")
        assert r.status_code == 403 and "territory" in r.json()["detail"]
