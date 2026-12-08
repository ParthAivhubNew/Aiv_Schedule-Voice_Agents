"""A plan step that costs credits (run_check, run_enrich): it stops and shows its price, spends nothing until the person approves, runs by itself
once they do, and ends the whole plan if they do not. It always stays inside the organisation's daily limit for automated steps."""
import asyncio

import pytest

from app.core.tenancy import org_scope
from app.models.models import LeadAccount
from app.services import agent_runs as AR
from app.services import automation_cap, company_check_job as job
from app.services import credits as credit
from tests.conftest import make_user
from tests.test_agent_runs import _client, _plan, _wait, fakes  # noqa: F401  (fakes is a fixture)

pytestmark = pytest.mark.db

CHECK = {"plugin": "leads", "tool": "run_check", "args": {"list_name": "Leeds cafes"}, "label": "Check the Leeds cafes list"}


@pytest.fixture
def check_job(monkeypatch):
    """A stand-in for the check job: it prices a list, records every start, and reports a finished run."""
    seen = {"starts": 0, "price": 100, "balance": 5000, "charged": 100}

    async def estimate(db, accounts, *a, **k):
        return {"max_credits": {"total": seen["price"]}, "balance": seen["balance"], "companies": len(accounts)}

    async def start(db, accounts, *a, **k):
        seen["starts"] += 1
        return {"job": {"job_id": "chk_test", "status": "done", "done": len(accounts), "counts": {"ready": len(accounts)}, "charged": {"total": seen["charged"]}}}

    monkeypatch.setattr(job, "estimate", estimate)
    monkeypatch.setattr(job, "start", start)
    monkeypatch.setattr(AR, "POLL_S", 0.01)
    return seen


async def _list(db, org, owner_id, name="Leeds cafes", n=3):
    with org_scope(org):
        ids = [f"acc_{org}_{i}" for i in range(n)]
        for i in ids:
            db.add(LeadAccount(id=i, name=f"Cafe {i}"))
        await credit.add_credits(db, "leadgen", 5000, source="topup", note="Test")  # the limit never goes above the balance
        await db.commit()
        await credit._put_doc(db, f"leadlists:{org}", {"lists": [{"id": "lst_1", "name": name, "ids": ids, "owner_id": owner_id}]})
        await db.commit()


async def _start(c, run):
    assert (await c.post(f"/api/agent/runs/{run['id']}/start")).status_code == 200
    return await _wait(c, run["id"], ("waiting",))


async def test_a_paid_step_shows_its_price_and_spends_nothing_until_approved(db, fakes, check_job):
    check_job["charged"] = 40  # counted for the most it could cost (100), then 60 handed back
    op, token = await make_user(db, "pd1", "Admin", org_id="org_pd1")
    await _list(db, "org_pd1", op.id)
    async with _client(token) as c:
        run = await _plan(c, fakes, steps=[CHECK])
        assert run["steps"][0]["kind"] == "paid"
        waiting = await _start(c, run)
        step = waiting["steps"][0]
        assert step["state"] == "approval"
        assert step["quote"]["companies"] == 3 and step["quote"]["credits"] == 100 and step["quote"]["problem"] == ""
        assert step["quote"]["cap_left"] == automation_cap.DEFAULT_CAP
        await asyncio.sleep(0.3)
        assert check_job["starts"] == 0
        with org_scope("org_pd1"):
            assert (await automation_cap.status(db))["used"] == 0
        assert (await c.post(f"/api/agent/runs/{run['id']}/approve", json={"action": "approve"})).status_code == 200
        done = await _wait(c, run["id"], ("done",))
        assert done["steps"][0]["state"] == "done" and "Checked 3 of 3 companies in “Leeds cafes”" in done["steps"][0]["result"]
        assert check_job["starts"] == 1
        with org_scope("org_pd1"):
            assert (await automation_cap.status(db))["used"] == 40  # only what it really cost counts


async def test_a_check_then_an_enrich_each_ask_for_their_own_approval(db, fakes, check_job):
    op, token = await make_user(db, "pd2", "Admin", org_id="org_pd2")
    await _list(db, "org_pd2", op.id)
    enrich = {**CHECK, "tool": "run_enrich", "label": "Enrich the list"}
    async with _client(token) as c:
        run = await _plan(c, fakes, steps=[CHECK, enrich])
        await _start(c, run)
        await c.post(f"/api/agent/runs/{run['id']}/approve", json={"action": "approve"})
        second = await _wait(c, run["id"], ("waiting",))
        assert [s["state"] for s in second["steps"]] == ["done", "approval"] and check_job["starts"] == 1
        await c.post(f"/api/agent/runs/{run['id']}/approve", json={"action": "approve"})
        done = await _wait(c, run["id"], ("done",))
        assert [s["state"] for s in done["steps"]] == ["done", "done"] and "Enriched" in done["steps"][1]["result"] and check_job["starts"] == 2


async def test_not_approving_stops_the_whole_plan_there_and_says_so(db, fakes, check_job):
    op, token = await make_user(db, "pd3", "Admin", org_id="org_pd3")
    await _list(db, "org_pd3", op.id)
    enrich = {**CHECK, "tool": "run_enrich", "label": "Enrich the list"}
    async with _client(token) as c:
        run = await _plan(c, fakes, steps=[CHECK, enrich])
        await _start(c, run)
        r = await c.post(f"/api/agent/runs/{run['id']}/approve", json={"action": "decline"})
        stopped = r.json()["run"]
        assert stopped["status"] == "cancelled" and [s["state"] for s in stopped["steps"]] == ["skipped", "skipped"]
        assert "You stopped" in stopped["steps"][0]["result"] and "Not run" in stopped["steps"][1]["result"]
        assert stopped["summary"].startswith("You stopped the plan at “Check the Leeds cafes list” (up to 100 credits)")
        await asyncio.sleep(0.3)
        assert check_job["starts"] == 0
        with org_scope("org_pd3"):
            assert (await automation_cap.status(db))["used"] == 0


async def test_a_step_over_the_daily_limit_cannot_be_approved(db, fakes, check_job):
    check_job["price"] = 300
    op, token = await make_user(db, "pd4", "Admin", org_id="org_pd4")
    await _list(db, "org_pd4", op.id)
    with org_scope("org_pd4"):
        await automation_cap.set_cap(db, 250)
    async with _client(token) as c:
        run = await _plan(c, fakes, steps=[CHECK])
        waiting = await _start(c, run)
        assert "limit" in waiting["steps"][0]["quote"]["problem"]
        r = await c.post(f"/api/agent/runs/{run['id']}/approve", json={"action": "approve"})
        assert r.status_code == 409 and "250" in r.json()["detail"]
        assert check_job["starts"] == 0


async def test_not_enough_credits_cannot_be_approved(db, fakes, check_job):
    check_job["balance"] = 20
    op, token = await make_user(db, "pd5", "Admin", org_id="org_pd5")
    await _list(db, "org_pd5", op.id)
    async with _client(token) as c:
        run = await _plan(c, fakes, steps=[CHECK])
        await _start(c, run)
        r = await c.post(f"/api/agent/runs/{run['id']}/approve", json={"action": "approve"})
        assert r.status_code == 409 and "you have 20" in r.json()["detail"]
        assert check_job["starts"] == 0


async def test_another_persons_list_is_not_usable(db, fakes, check_job):
    await make_user(db, "pd6a", "Admin", org_id="org_pd6")
    _, token = await make_user(db, "pd6b", "Membership advisor", org_id="org_pd6")
    await _list(db, "org_pd6", "op_pd6a")  # made by someone else
    async with _client(token) as c:
        run = await _plan(c, fakes, steps=[CHECK])
        waiting = await _start(c, run)
        assert "no list called" in waiting["steps"][0]["quote"]["problem"]
        assert (await c.post(f"/api/agent/runs/{run['id']}/approve", json={"action": "approve"})).status_code == 409
        assert check_job["starts"] == 0


async def test_the_job_refusing_to_start_hands_the_count_back(db, fakes, check_job, monkeypatch):
    async def refuse(db_, accounts, *a, **k):
        return {"error": "A check is already running. Let it finish or cancel it first."}

    monkeypatch.setattr(job, "start", refuse)
    op, token = await make_user(db, "pd7", "Admin", org_id="org_pd7")
    await _list(db, "org_pd7", op.id)
    async with _client(token) as c:
        run = await _plan(c, fakes, steps=[CHECK])
        await _start(c, run)
        await c.post(f"/api/agent/runs/{run['id']}/approve", json={"action": "approve"})
        failed = await _wait(c, run["id"], ("failed",))
        assert "already running" in failed["steps"][0]["result"] and "Nothing was spent" in failed["steps"][0]["result"]
        with org_scope("org_pd7"):
            assert (await automation_cap.status(db))["used"] == 0


async def test_the_daily_limit_is_per_organisation_and_only_an_admin_changes_it(db, fakes):
    _, admin = await make_user(db, "pd8a", "Admin", org_id="org_pd8")
    _, member = await make_user(db, "pd8b", "Membership advisor", org_id="org_pd8")
    with org_scope("org_pd8"):
        await credit.add_credits(db, "leadgen", 5000, source="topup", note="Test")
        await db.commit()
    async with _client(admin) as a, _client(member) as m:
        assert (await a.get("/api/agent/limit")).json()["cap"] == automation_cap.DEFAULT_CAP
        assert (await m.put("/api/agent/limit", json={"cap": 5})).status_code == 403
        assert (await a.put("/api/agent/limit", json={"cap": 500})).json()["cap"] == 500
        assert (await a.put("/api/agent/limit", json={"cap": -1})).status_code == 400
    _, other = await make_user(db, "pd8c", "Admin", org_id="org_pd8_other")
    with org_scope("org_pd8_other"):
        await credit.add_credits(db, "leadgen", 5000, source="topup", note="Test")
        await db.commit()
    async with _client(other) as o:
        assert (await o.get("/api/agent/limit")).json()["cap"] == automation_cap.DEFAULT_CAP  # another organisation is untouched


async def test_the_cap_refuses_to_go_over_and_a_new_day_starts_at_zero(db, monkeypatch):
    with org_scope("org_pd9"):
        await credit.add_credits(db, "leadgen", 5000, source="topup", note="Test")
        await db.commit()
        await automation_cap.set_cap(db, 100)
        assert (await automation_cap.take(db, 70))["used"] == 70
        assert await automation_cap.take(db, 31) is None  # 70 + 31 is over 100: nothing counted
        assert (await automation_cap.status(db))["used"] == 70
        assert (await automation_cap.take(db, 30))["left"] == 0
        monkeypatch.setattr(automation_cap, "today", lambda: "2999-01-01")
        assert (await automation_cap.status(db))["used"] == 0


async def test_the_default_limit_is_the_plan_allowance_over_working_days_and_never_above_the_balance(db):
    from app.services import credits as K

    with org_scope("org_cap_plan"):
        await K.add_credits(db, "leadgen", 550, source="plan", note="Plan")
        await db.commit()
        assert (await automation_cap.status(db))["cap"] == 25  # 550 a month over 22 working days
        await automation_cap.set_cap(db, 5000)
        assert (await automation_cap.status(db))["cap"] == 550  # an admin's number still stops at the balance


async def test_with_no_plan_the_default_is_held_down_to_the_balance(db):
    from app.services import credits as K

    with org_scope("org_cap_topup"):
        await K.add_credits(db, "leadgen", 409, source="topup", note="Top-up")
        await db.commit()
        assert (await automation_cap.status(db))["cap"] == 409  # no plan to divide: the old 1,000 default, held down to the 409 left
