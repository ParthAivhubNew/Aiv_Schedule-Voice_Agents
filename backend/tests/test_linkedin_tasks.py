"""LinkedIn steps in journeys: the action is kept on the step and the task, the task carries the person's profile so the extension can show it
on that page, the AI text is written only when asked, and one organisation never sees another's tasks."""
from datetime import timedelta

import pytest

from app.models.models import JourneyTask
from app.services import journeys as J
from tests.test_email_outreach import MONDAY_10, _run, mail  # noqa: F401
from tests.test_journeys import EMAIL, _enr, _go, _journey, _lead, _people, _ready, _voice_minutes  # noqa: F401


def test_a_linkedin_step_keeps_its_action_and_a_connect_note_is_cut_to_linkedins_limit():
    steps = J.clean_steps([EMAIL, {"channel": "linkedin_task", "delay_days": 1, "linkedin_action": "connect", "body": "x" * 500}])
    assert steps[1]["linkedin_action"] == "connect" and len(steps[1]["body"]) == J.CONNECT_NOTE_LIMIT
    assert steps[1]["title"] == "Send a connection request"
    assert J.clean_steps([EMAIL, {"channel": "linkedin_task"}])[1]["linkedin_action"] == "view"
    assert J.clean_steps([EMAIL, {"channel": "task", "linkedin_action": "connect"}])[1]["linkedin_action"] == ""
    with pytest.raises(J.JourneyError):
        J.clean_steps([EMAIL, {"channel": "linkedin_task", "linkedin_action": "send_spam"}])


@pytest.mark.db
async def test_a_linkedin_step_becomes_a_task_with_the_profile_the_text_and_the_extension_finds_it(client, db, mail):
    mb = await _ready(client, db)
    await _lead(db, id="la_ann", name="Co ann Ltd", linkedin_url="https://www.linkedin.com/in/Ann-Lee-123/")
    j = await _journey(client, mb, [{"channel": "linkedin_task", "linkedin_action": "message", "body": "Hi {{first_name}}, thanks for reading."}, {**EMAIL, "delay_days": 2}])
    assert j["steps"][0]["linkedin_action"] == "message"
    await _people(client, j["id"], "ann@client.com", lead_ids=["la_ann"])
    await _go(client, j["id"])
    await _run(db, MONDAY_10)
    await _run(db, MONDAY_10 + timedelta(minutes=1))
    tasks = (await client.get("/api/journeys/tasks")).json()["tasks"]
    assert len(tasks) == 1, [(e.status, e.current_step, e.waiting_on, e.next_action_at, e.finish_reason) for e in await _enr(db, j["id"])]
    t = tasks[0]
    assert (t["kind"], t["linkedin_action"], t["notes"]) == ("linkedin_task", "message", "Hi Ann, thanks for reading.")
    assert t["linkedin_url"] == "https://www.linkedin.com/in/ann-lee-123/"
    found = await J.linkedin_tasks_for(db, "ann-lee-123")
    assert [x["id"] for x in found] == [t["id"]]
    assert await J.linkedin_tasks_for(db, "someone-else") == []


@pytest.mark.db
async def test_a_company_page_is_not_taken_for_a_persons_profile(client, db, mail):
    mb = await _ready(client, db)
    await _lead(db, id="la_co", name="Co bob Ltd", linkedin_url="https://www.linkedin.com/company/bob-co/")
    j = await _journey(client, mb, [{"channel": "linkedin_task", "linkedin_action": "view"}, {**EMAIL, "delay_days": 2}])
    await _people(client, j["id"], "bob@client.com", lead_ids=["la_co"])
    await _go(client, j["id"])
    await _run(db, MONDAY_10)
    await _run(db, MONDAY_10 + timedelta(minutes=1))
    t = (await client.get("/api/journeys/tasks")).json()["tasks"][0]
    assert t["linkedin_url"] == ""


@pytest.mark.db
async def test_the_ai_text_is_written_on_request_saved_on_the_task_and_never_for_a_closed_task(client, db, mail, monkeypatch):
    from app.core.tenancy import org_scope
    from app.services import email_writer as W

    mb = await _ready(client, db)
    j = await _journey(client, mb, [EMAIL, {"channel": "linkedin_task", "delay_days": 1, "linkedin_action": "connect"}])
    seen = {}

    async def fake_ask(db_, system, user, **kw):
        seen["user"] = user
        return {"text": "Hello Ann, I help Leeds firms like Acme. Happy to connect."}

    monkeypatch.setattr(W, "_ask", fake_ask)
    monkeypatch.setattr(W, "violations", lambda text, allowed, max_words=150: [])
    with org_scope("org_default"):
        db.add(JourneyTask(id="jt_li", campaign_id=j["id"], enrollment_id="en_x", kind="linkedin_task", linkedin_action="connect", linkedin_slug="ann",
                           title="Send a connection request", contact="Ann", company="Acme", status="open"))
        await db.commit()
    r = await client.post("/api/journeys/tasks/jt_li/draft", json={"page": {"headline": "Director at Acme", "location": "Leeds"}})
    assert r.status_code == 200, r.text
    assert r.json()["text"].startswith("Hello Ann")
    assert "Director at Acme" in seen["user"] and "connection note" in seen["user"]
    db.expire_all()
    assert (await db.get(JourneyTask, "jt_li")).notes.startswith("Hello Ann")
    await J.complete_task(db, "jt_li", "done")
    await db.commit()
    r = await client.post("/api/journeys/tasks/jt_li/draft", json={})
    assert r.status_code >= 400


@pytest.mark.db
async def test_another_organisations_linkedin_tasks_are_never_shown(client, db, mail):
    from app.core.tenancy import org_scope

    mb = await _ready(client, db)
    j = await _journey(client, mb, [EMAIL, {"channel": "linkedin_task", "delay_days": 1}])
    with org_scope("org_other"):
        db.add(JourneyTask(id="jt_other", org_id="org_other", campaign_id="c_other", enrollment_id="en_o", kind="linkedin_task", linkedin_slug="ann", status="open"))
        await db.commit()
    with org_scope("org_default"):
        db.add(JourneyTask(id="jt_mine", campaign_id=j["id"], enrollment_id="en_m", kind="linkedin_task", linkedin_slug="ann", status="open"))
        await db.commit()
    with org_scope("org_default"):
        assert [t["id"] for t in await J.linkedin_tasks_for(db, "ann")] == ["jt_mine"]
