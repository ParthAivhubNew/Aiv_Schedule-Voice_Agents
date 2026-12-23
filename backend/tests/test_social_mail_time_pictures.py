"""Approval mail at the time asked for in the chat, and posts made from the person's own pictures (no database)."""
import asyncio
import json
from datetime import datetime
from types import SimpleNamespace

from app.services import approval_mail as AM
from app.services.org_settings import org_instant_ms

HOUR = 3600 * 1000


def _post(rule=None, due=None, **kw):
    return SimpleNamespace(id=kw.get("id", "p"), approval_mail=rule, asap=False, due_at_ms=due, status="awaiting_approval",
                           approval_requested_at=None, gen_state="done", copy="Text", channels=["linkedin"], title="T",
                           image_url=None, schedule_id=None)


def test_mail_rules_are_cleaned_into_what_is_stored():
    at = AM.clean_mail_rule({"at": "2026-12-28 09:00"}, "Europe/London")
    assert at == {"atMs": org_instant_ms("2026-12-28", "09:00", "Europe/London")}
    assert AM.clean_mail_rule({"daysBefore": 2, "time": "08:30"}, "UTC") == {"daysBefore": 2, "time": "08:30"}
    assert AM.clean_mail_rule({"daysBefore": "3", "time": "nonsense"}, "UTC") == {"daysBefore": 3}
    assert AM.clean_mail_rule({"hoursBefore": 3}, "UTC") == {"hoursBefore": 3.0}
    assert AM.clean_mail_rule({}, "UTC") is None and AM.clean_mail_rule(None, "UTC") is None
    assert AM.clean_mail_rule({"at": "not a date"}, "UTC") is None


def test_mail_time_follows_the_rule_and_never_comes_too_late():
    due = org_instant_ms("2026-12-30", "10:00", "UTC")
    assert AM.mail_at_ms(_post(None, due), due, "UTC") is None
    assert AM.mail_at_ms(_post({"hoursBefore": 3}, due), due, "UTC") == due - 3 * HOUR
    two_days = AM.mail_at_ms(_post({"daysBefore": 2, "time": "09:00"}, due), due, "UTC")
    assert two_days == org_instant_ms("2026-12-28", "09:00", "UTC")
    # Asked for after the slot: it still goes out an hour before.
    late = AM.mail_at_ms(_post({"atMs": due + HOUR}, due), due, "UTC")
    assert late == due - AM.LATEST_MAIL_BEFORE_MS


def test_held_posts_wait_for_their_time_and_send_again_ignores_it(monkeypatch):
    now = org_instant_ms("2026-12-22", "12:00", "UTC")
    due = org_instant_ms("2026-12-30", "10:00", "UTC")
    held = _post({"atMs": now + 24 * HOUR}, due, id="held")
    free = _post(None, due, id="free")
    sent = []

    class FakeDb:
        async def execute(self, _q):
            return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: [held, free]))

        def add(self, _row):
            pass

        async def commit(self):
            pass

    async def org(_db):
        return {"approverEmails": ["boss@example.com"], "timezone": "UTC", "timeFormat": "24h"}

    async def company(_db):
        return "Co"

    async def schedules(_db, _posts):
        return {}

    async def send(_db, to, subject, html_body, text_body):
        sent.append(subject)
        return {"ok": True}

    monkeypatch.setattr(AM, "load_org", org)
    monkeypatch.setattr(AM, "_company_name", company)
    monkeypatch.setattr(AM, "_schedules_for", schedules)
    monkeypatch.setattr(AM, "_send", send)
    monkeypatch.setattr(AM, "_log_row", lambda *a, **k: None)

    n = asyncio.run(AM.request_approvals(FakeDb(), now, lambda p: p.due_at_ms, "https://x.test", force=False))
    assert n == 0 or (free.approval_requested_at and not held.approval_requested_at)
    free.approval_requested_at = datetime.utcnow()  # whether or not the batch wait let it go, only "held" is left
    assert asyncio.run(AM.request_approvals(FakeDb(), now, lambda p: p.due_at_ms, "https://x.test")) == 0
    assert held.approval_requested_at is None
    assert asyncio.run(AM.request_approvals(FakeDb(), now + 25 * HOUR, lambda p: p.due_at_ms, "https://x.test", force=True)) == 1
    assert held.approval_requested_at is not None


def _reply(plan):
    return "Done.\n```plan\n" + json.dumps(plan) + "\n```"


def test_planner_reads_the_mail_time_and_hands_out_attached_pictures():
    from app.api.scheduler import _extract_plan_from_text

    pics = [{"id": "med_a", "url": "/m/a.jpg", "name": "a.jpg"}, {"id": "med_b", "url": "/m/b.jpg", "name": "b.jpg"}]
    plan = _extract_plan_from_text(_reply({"approvalEmail": {"daysBefore": 1, "time": "09:00"}, "posts": [
        {"date": "2026-12-28", "headline": "One", "angle": "x", "pictures": [2]},
        {"date": "2026-12-29", "headline": "Two", "angle": "y", "pictures": [1, 2]},
    ]}), "2026-12-22", set(), pics)
    assert plan["approvalEmail"] == {"daysBefore": 1, "time": "09:00"}
    assert [m["id"] for m in plan["posts"][0]["media"]] == ["med_b"]
    assert [m["id"] for m in plan["posts"][1]["media"]] == ["med_a", "med_b"]

    shared = _extract_plan_from_text(_reply({"posts": [{"headline": "A"}, {"headline": "B"}, {"headline": "C"}]}), "2026-12-22", set(), pics)
    assert [len(p.get("media") or []) for p in shared["posts"]] == [1, 1, 0]  # one each, the rest get AI pictures
    assert shared["approvalEmail"] is None

    one = [pics[0]]
    two_networks = _extract_plan_from_text(_reply({"posts": [
        {"date": "2026-12-28", "channel": "linkedin", "headline": "Same"},
        {"date": "2026-12-28", "channel": "instagram", "headline": "Same"},
    ]}), "2026-12-22", set(), one)
    assert [[m["id"] for m in p["media"]] for p in two_networks["posts"]] == [["med_a"], ["med_a"]]

    carousel = _extract_plan_from_text(_reply({"posts": [{"headline": "All of them"}]}), "2026-12-22", set(), pics)
    assert [m["id"] for m in carousel["posts"][0]["media"]] == ["med_a", "med_b"]


def test_only_library_pictures_reach_the_planner():
    from app.api.plugin_assistant import _attached

    got = _attached({"pictures": [{"id": "med_1", "name": "x\ny.jpg", "url": "/m/1.jpg"}, {"id": "http://evil", "name": "z"}, "junk"]})
    assert got == [{"id": "med_1", "name": "x y.jpg", "url": "/m/1.jpg"}]


def test_one_written_post_waits_for_the_rest_of_its_plan(monkeypatch):
    now = org_instant_ms("2026-12-22", "12:00", "UTC")
    due = org_instant_ms("2026-12-30", "10:00", "UTC")
    done = _post(None, due, id="done")
    writing = _post(None, due, id="writing")
    writing.gen_state = "writing"
    sent = []

    class FakeDb:
        async def execute(self, _q):
            return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: [done, writing]))

        def add(self, _row):
            pass

        async def commit(self):
            pass

    async def org(_db):
        return {"approverEmails": ["boss@example.com"], "timezone": "UTC", "timeFormat": "24h"}

    async def noop(*_a):
        return {}

    async def send(_db, to, subject, html_body, text_body):
        sent.append(subject)
        return {"ok": True}

    monkeypatch.setattr(AM, "load_org", org)
    monkeypatch.setattr(AM, "_company_name", lambda _db: asyncio.sleep(0, "Co"))
    monkeypatch.setattr(AM, "_schedules_for", noop)
    monkeypatch.setattr(AM, "_send", send)
    monkeypatch.setattr(AM, "_log_row", lambda *a, **k: None)
    clock = [1000.0]
    monkeypatch.setattr(AM.time, "time", lambda: clock[0])
    AM._changed_at.clear()

    run = lambda: asyncio.run(AM.request_approvals(FakeDb(), now, lambda p: p.due_at_ms, "https://x.test"))  # noqa: E731
    assert run() == 0
    clock[0] += AM.BATCH_WAIT_S + 1
    assert run() == 0 and not sent  # the quiet time passed, but the plan's other post is still being written
    writing.gen_state = "done"
    assert run() == 0  # just finished: the usual quiet time first
    clock[0] += AM.BATCH_WAIT_S + 1
    assert run() == 2 and sent == ["Co: 2 posts waiting for your approval"]


def test_writing_hold_has_a_limit(monkeypatch):
    now = org_instant_ms("2026-12-22", "12:00", "UTC")
    done = _post(None, now + 100 * HOUR, id="done2")
    stuck = _post(None, now + 100 * HOUR, id="stuck")
    stuck.gen_state = "writing"

    class FakeDb:
        async def execute(self, _q):
            return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: [done, stuck]))

        def add(self, _row):
            pass

        async def commit(self):
            pass

    async def org(_db):
        return {"approverEmails": ["boss@example.com"], "timezone": "UTC", "timeFormat": "24h"}

    async def noop(*_a):
        return {}

    monkeypatch.setattr(AM, "load_org", org)
    monkeypatch.setattr(AM, "_company_name", lambda _db: asyncio.sleep(0, "Co"))
    monkeypatch.setattr(AM, "_schedules_for", noop)
    monkeypatch.setattr(AM, "_send", lambda *a: asyncio.sleep(0, {"ok": True}))
    monkeypatch.setattr(AM, "_log_row", lambda *a, **k: None)
    clock = [5000.0]
    monkeypatch.setattr(AM.time, "time", lambda: clock[0])
    AM._changed_at.clear()

    run = lambda: asyncio.run(AM.request_approvals(FakeDb(), now, lambda p: p.due_at_ms, "https://x.test"))  # noqa: E731
    assert run() == 0
    clock[0] += AM.WRITING_HOLD_S + 1
    assert run() == 1
