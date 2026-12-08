"""Workflows that work on a list: list.imported, check.completed and enrich.completed start them; check_list and enrich_list stop with their price
and wait for the person; once approved the check starts and the run waits for it to end before the next block; declining ends the run; a
workflow never starts a campaign (ask_campaign only tells the person); and two rules can never loop."""
from datetime import datetime, timedelta

import pytest
from sqlalchemy import select

from app.core.tenancy import org_scope
from app.models.models import LeadAccount, Notification, WorkflowRun
from app.services import automation_cap, company_check_job as job
from app.services import credits as credit
from app.services import workflows as W
from tests.conftest import make_user
from tests.test_workflows import _client, _fire, _plan_check_off, _runs, _save  # noqa: F401  (_plan_check_off is an autouse fixture)

pytestmark = pytest.mark.db

PIPELINE = {"name": "Pipeline", "event": "list.imported", "when": {}, "do": [
    {"type": "action", "action": "check_list", "value": ""},
    {"type": "action", "action": "enrich_list", "value": ""},
    {"type": "action", "action": "ask_campaign", "value": ""}]}


@pytest.fixture
def check_job(monkeypatch):
    """A stand-in for the check job: prices a list, records each start, and reports whether it has ended."""
    seen = {"starts": [], "price": 100, "balance": 5000, "charged": 100, "status": "done"}

    async def estimate(db, accounts, *a, **k):
        return {"max_credits": {"total": seen["price"]}, "balance": seen["balance"], "companies": len(accounts)}

    async def start(db, accounts, *a, source=None, **k):
        seen["starts"].append(source)
        return {"job": {"job_id": f"chk_{len(seen['starts'])}", "status": seen["status"], "done": len(accounts), "counts": {"ready": len(accounts)}, "charged": {"total": seen["charged"]}}}

    async def get_job(job_id):
        return {"job_id": job_id, "status": seen["status"], "done": 3, "counts": {"ready": 3}, "charged": {"total": seen["charged"]}}

    monkeypatch.setattr(job, "estimate", estimate)
    monkeypatch.setattr(job, "start", start)
    monkeypatch.setattr(job, "get_job", get_job)
    return seen


async def _list(db, org, name="Leeds cafes", n=3):
    with org_scope(org):
        ids = [f"acc_{org}_{i}" for i in range(n)]
        for i in ids:
            db.add(LeadAccount(id=i, name=f"Cafe {i}"))
        await credit.add_credits(db, "leadgen", 5000, source="topup", note="Test")  # the daily limit never goes above the balance
        await db.commit()
        await credit._put_doc(db, f"leadlists:{org}", {"lists": [{"id": "lst_1", "name": name, "ids": ids, "owner_id": "someone"}]})
        await db.commit()
        await db.rollback()


async def _run_of(db, org):
    db.expire_all()
    with org_scope(org):
        run = (await db.execute(select(WorkflowRun).order_by(WorkflowRun.created_at.desc()).limit(1))).scalars().first()
        out = (run.id, run.status, [dict(l) for l in run.log], [dict(s) for s in run.queue])
        await db.rollback()
    return out


async def _event(org, name="Leeds cafes", chain=0, id="lst_1:b1", event="list.imported"):
    await _fire(org, event, {"id": id, "list_id": "lst_1", "list_name": name, "count": 3, "chain": chain})


async def test_a_list_event_stops_at_the_price_and_spends_nothing_until_approved(db, check_job):
    await make_user(db, "wp1", "Admin", org_id="org_wp1")
    await _list(db, "org_wp1")
    await _save(db, "org_wp1", PIPELINE)
    await _event("org_wp1")
    _, status, log, queue = await _run_of(db, "org_wp1")
    assert status == "approval" and "waiting for your approval: up to 100 credits on 3 companies" in log[-1]["result"]
    assert queue[0]["action"] == "check_list" and queue[0]["value"] == "Leeds cafes" and queue[0]["quote"]["credits"] == 100  # the list behind the event was filled in
    assert check_job["starts"] == []
    with org_scope("org_wp1"):
        assert (await automation_cap.status(db))["used"] == 0
        assert (await db.execute(select(Notification).where(Notification.text.like("%needs your approval%")))).scalars().first() is not None
        await db.rollback()


async def test_approving_starts_the_check_and_the_run_waits_for_it_then_asks_again_for_the_enrich(db, check_job):
    _, token = await make_user(db, "wp2", "Admin", org_id="org_wp2")
    await _list(db, "org_wp2")
    await _save(db, "org_wp2", PIPELINE)
    check_job["status"] = "running"
    await _event("org_wp2")
    run_id = (await _run_of(db, "org_wp2"))[0]
    async with _client(token) as c:
        r = await c.post(f"/api/together/workflow-runs/{run_id}/approve", json={"action": "approve"})
        assert r.status_code == 200 and r.json()["run"]["status"] == "waiting"
    assert len(check_job["starts"]) == 1 and check_job["starts"][0]["kind"] == "check" and check_job["starts"][0]["list"] == "Leeds cafes"
    # the check is still going: waking the run changes nothing
    with org_scope("org_wp2"):
        run = await db.get(WorkflowRun, run_id)
        run.resume_at = datetime.utcnow() - timedelta(seconds=1)
        await db.commit()
    assert await W.resume_due() == 1
    assert (await _run_of(db, "org_wp2"))[1] == "waiting" and len(check_job["starts"]) == 1
    # it ends: the run carries on to the enrich, which asks for its own approval
    check_job["status"] = "done"
    with org_scope("org_wp2"):
        run = await db.get(WorkflowRun, run_id)
        run.resume_at = datetime.utcnow() - timedelta(seconds=1)
        await db.commit()
    await W.resume_due()
    _, status, log, queue = await _run_of(db, "org_wp2")
    assert status == "approval" and queue[0]["action"] == "enrich_list" and any("Checked 3 of 3 companies" in l["result"] for l in log)


async def test_the_whole_pipeline_ends_with_a_notice_and_never_starts_a_campaign(db, check_job):
    _, token = await make_user(db, "wp3", "Admin", org_id="org_wp3")
    await _list(db, "org_wp3")
    await _save(db, "org_wp3", PIPELINE)
    await _event("org_wp3")
    run_id = (await _run_of(db, "org_wp3"))[0]
    async with _client(token) as c:
        await c.post(f"/api/together/workflow-runs/{run_id}/approve", json={"action": "approve"})
        for _ in range(2):  # check, then enrich: each wakes once and asks (the second time) for its approval
            with org_scope("org_wp3"):
                run = await db.get(WorkflowRun, run_id)
                run.resume_at = datetime.utcnow() - timedelta(seconds=1)
                await db.commit()
            await W.resume_due()
            if (await _run_of(db, "org_wp3"))[1] == "approval":
                await c.post(f"/api/together/workflow-runs/{run_id}/approve", json={"action": "approve"})
    with org_scope("org_wp3"):
        run = await db.get(WorkflowRun, run_id)
        run.resume_at = datetime.utcnow() - timedelta(seconds=1)
        await db.commit()
    await W.resume_due()
    _, status, log, _ = await _run_of(db, "org_wp3")
    assert status == "done" and "is ready for an email campaign" in log[-1]["result"]
    assert [s["kind"] for s in check_job["starts"]] == ["check", "enrich"]
    with org_scope("org_wp3"):
        assert (await db.execute(select(Notification).where(Notification.text.like("%ready%")))).scalars().first() is not None
        await db.rollback()


async def test_declining_ends_the_run_there_and_nothing_starts(db, check_job):
    _, token = await make_user(db, "wp4", "Admin", org_id="org_wp4")
    await _list(db, "org_wp4")
    await _save(db, "org_wp4", PIPELINE)
    await _event("org_wp4")
    run_id = (await _run_of(db, "org_wp4"))[0]
    async with _client(token) as c:
        r = await c.post(f"/api/together/workflow-runs/{run_id}/approve", json={"action": "decline"})
        assert r.status_code == 200 and r.json()["run"]["status"] == "stopped"
        assert "You stopped here" in r.json()["run"]["log"][-1]["result"]
    assert check_job["starts"] == []
    with org_scope("org_wp4"):
        assert (await automation_cap.status(db))["used"] == 0


async def test_a_price_over_the_daily_limit_shows_the_reason_and_cannot_be_approved(db, check_job):
    _, token = await make_user(db, "wp5", "Admin", org_id="org_wp5")
    await _list(db, "org_wp5")
    await _save(db, "org_wp5", PIPELINE)
    with org_scope("org_wp5"):
        await automation_cap.set_cap(db, 50)
    await _event("org_wp5")
    run_id, status, log, _ = await _run_of(db, "org_wp5")
    assert status == "approval" and "limit" in log[-1]["result"] and log[-1]["ok"] is False
    async with _client(token) as c:
        r = await c.post(f"/api/together/workflow-runs/{run_id}/approve", json={"action": "approve"})
        assert r.status_code == 409 and "50" in r.json()["detail"]
    assert check_job["starts"] == []


async def test_two_rules_that_start_each_other_stop_after_three_in_a_row(db, check_job):
    await make_user(db, "wp6", "Admin", org_id="org_wp6")
    await _list(db, "org_wp6")
    notify = {"name": "Tell me", "event": "check.completed", "when": {}, "do": [{"type": "action", "action": "ask_campaign", "value": ""}]}
    await _save(db, "org_wp6", notify)
    await _event("org_wp6", event="check.completed", chain=3, id="chk_x")
    runs = await _runs(db, "org_wp6")
    assert runs[0][0] == "skipped" and "followed each other" in runs[0][1][0][1]
    await _event("org_wp6", event="check.completed", chain=1, id="chk_y")
    assert (await _runs(db, "org_wp6"))[-1][0] == "done"


def test_a_check_that_starts_a_check_is_not_allowed_and_the_new_events_are_listed():
    assert W.clean_workflow({"name": "Loop", "event": "check.completed", "do": [{"type": "action", "action": "check_list", "value": ""}]}) is None
    assert W.clean_workflow({"name": "Loop", "event": "enrich.completed", "do": [{"type": "action", "action": "enrich_list", "value": ""}]}) is None
    ok = W.clean_workflow({"name": "Fine", "event": "check.completed", "do": [{"type": "action", "action": "enrich_list", "value": ""}]})
    assert ok and ok["do"][0]["value"] == ""
    assert {"list.imported", "check.completed", "enrich.completed"} <= set(W.EVENTS)
    assert {"check_list", "enrich_list", "ask_campaign"} <= set(W.ACTIONS)
    assert W.clean_workflow(next(t for t in W.TEMPLATES if t["id"] == "t_pipeline") | {"name": "T"}) is not None


async def test_saving_companies_into_a_list_starts_the_workflow_by_itself(db, check_job):
    import asyncio

    _, token = await make_user(db, "wp7", "Admin", org_id="org_wp7")
    with org_scope("org_wp7"):
        await credit.add_credits(db, "leadgen", 5000, source="topup", note="Test")  # the daily limit never goes above the balance
        await db.commit()
    await _save(db, "org_wp7", PIPELINE)
    async with _client(token) as c:
        r = await c.post("/api/leads/accounts", json={"accounts": [{"name": "Brew House Ltd"}, {"name": "Corner Cafe Ltd"}], "list_name": "Leeds cafes"})
        assert r.status_code == 200 and r.json()["list"]["name"] == "Leeds cafes"
    for _ in range(50):  # the event goes out in the background
        runs = await _runs(db, "org_wp7")
        if runs:
            break
        await asyncio.sleep(0.2)
    assert runs and runs[0][0] == "approval" and "2 companies" in runs[0][1][-1][1]
    assert check_job["starts"] == []


def _template(id):
    t = next(t for t in W.TEMPLATES if t["id"] == id)
    return {"name": t["name"], "event": t["event"], "when": t["when"], "do": t["do"]}


async def test_the_check_and_tell_me_template_waits_for_the_check_price(db, check_job):
    await make_user(db, "wt1", "Admin", org_id="org_wt1")
    await _list(db, "org_wt1")
    await _save(db, "org_wt1", _template("t_check_only"))
    await _event("org_wt1")
    _, status, log, queue = await _run_of(db, "org_wt1")
    assert status == "approval" and queue[0]["action"] == "check_list" and queue[0]["value"] == "Leeds cafes" and check_job["starts"] == []


async def test_the_enrich_after_check_template_waits_for_the_enrich_price(db, check_job):
    await make_user(db, "wt2", "Admin", org_id="org_wt2")
    await _list(db, "org_wt2")
    await _save(db, "org_wt2", _template("t_after_check"))
    await _event("org_wt2", event="check.completed", id="chk_1")
    _, status, log, queue = await _run_of(db, "org_wt2")
    assert status == "approval" and queue[0]["action"] == "enrich_list" and queue[0]["value"] == "Leeds cafes" and check_job["starts"] == []


async def test_the_ready_template_tells_the_person_and_starts_nothing(db, check_job):
    await make_user(db, "wt3", "Admin", org_id="org_wt3")
    await _list(db, "org_wt3")
    await _save(db, "org_wt3", _template("t_ready"))
    await _event("org_wt3", event="enrich.completed", id="enr_1")
    _, status, log, _q = await _run_of(db, "org_wt3")
    assert status == "done" and check_job["starts"] == []


async def test_the_new_company_template_adds_a_note_and_tells_the_person(db):
    from tests.test_workflows import _lead
    await make_user(db, "wt4", "Admin", org_id="org_wt4")
    await _lead(db, "org_wt4")
    await _save(db, "org_wt4", _template("t_new_company"))
    await _fire("org_wt4", "lead.created", {"id": "la_w1", "lead_id": "la_w1"})
    runs = await _runs(db, "org_wt4")
    assert runs and runs[0][0] == "done", runs
    assert [l[0] for l in runs[0][1]][:2] == ["Add a note to the lead's timeline", "Send me a notification"], runs
