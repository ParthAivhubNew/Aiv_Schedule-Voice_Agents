"""Approval mail at the time asked for in the chat, and posts made from the person's own pictures (no database)."""
import asyncio
import json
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


def _mail_setup(monkeypatch, posts, approvers=("boss@example.com",)):
    """Fakes the database and the mail sender; returns the sent subjects, the clock and a runner."""
    sent, clock = [], [1000.0]

    class FakeDb:
        async def execute(self, query):
            if getattr(query, "is_update", False):
                values = query.compile().params
                hit = [p for p in posts if p.id in values.values() and p.approval_requested_at is None]
                for p in hit:
                    p.approval_requested_at = values["approval_requested_at"]
                return SimpleNamespace(rowcount=len(hit))
            return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: [p for p in posts if p.approval_requested_at is None]))

        def add(self, _row):
            pass

        async def commit(self):
            pass

        async def refresh(self, _row):
            pass

    async def send(_db, to, subject, html_body, text_body):
        sent.append((to, subject, text_body))
        return {"ok": True}

    org = {"approverEmails": list(approvers), "timezone": "UTC", "timeFormat": "24h"}
    from app.api import scheduler

    monkeypatch.setattr(scheduler, "_publishable_networks", lambda _db: asyncio.sleep(0, None))
    monkeypatch.setattr(AM, "load_org", lambda _db: asyncio.sleep(0, org))
    monkeypatch.setattr(AM, "_company_name", lambda _db: asyncio.sleep(0, "Co"))
    monkeypatch.setattr(AM, "_schedules_for", lambda *_a: asyncio.sleep(0, {}))
    monkeypatch.setattr(AM, "_send", send)
    monkeypatch.setattr(AM, "_log_row", lambda *a, **k: None)
    monkeypatch.setattr(AM.time, "time", lambda: clock[0])
    AM._changed_at.clear()

    def run(now, **kw):
        return asyncio.run(AM.request_approvals(FakeDb(), now, lambda p: p.due_at_ms, "https://x.test", **kw))

    return sent, clock, run


NOW = org_instant_ms("2026-12-22", "12:00", "UTC")
DUE = org_instant_ms("2026-12-30", "10:00", "UTC")


def test_held_posts_wait_for_their_time_and_send_again_ignores_it(monkeypatch):
    held, free = _post({"atMs": NOW + 24 * HOUR}, DUE, id="held"), _post(None, DUE, id="free")
    _sent, clock, run = _mail_setup(monkeypatch, [held, free])
    assert run(NOW) == 0
    clock[0] += AM.QUIET_WAIT_S + 1
    assert run(NOW) == 1 and free.approval_requested_at and held.approval_requested_at is None
    assert run(NOW, force=True) == 1 and held.approval_requested_at


def test_one_mail_per_posting_day_to_every_approver(monkeypatch):
    alone, early, late = _post(None, DUE, id="a"), _post(None, DUE + 24 * HOUR, id="b"), _post(None, DUE + 26 * HOUR, id="c")
    alone.title, early.title, late.title = "One\nline", "Two", "Three"
    sent, clock, run = _mail_setup(monkeypatch, [late, early, alone], ("boss@example.com", "ann@example.com"))
    run(NOW)
    clock[0] += AM.QUIET_WAIT_S + 1
    assert run(NOW) == 3
    one, two = 'Co: approve "One line" (LinkedIn, Wed 30 Dec · 10:00)', "Co: approve 2 posts (Thursday 31 December)"
    assert [(to, subject) for to, subject, _ in sent] == [
        ("boss@example.com", one), ("ann@example.com", one), ("boss@example.com", two), ("ann@example.com", two)]
    assert sent[2][2].index("Two") < sent[2][2].index("Three") and "One" not in sent[2][2]
    assert len({text.split("review?t=")[1].split()[0] for *_, text in sent}) == 4  # a link of its own each
    assert run(NOW) == 0


def test_the_day_is_the_companys_own_day():
    late = org_instant_ms("2026-12-30", "23:30", "UTC")
    assert AM._day_key(_post(None, late), late, "UTC") == "2026-12-30"
    assert AM._day_key(_post(None, late), late, "Asia/Kolkata") == "2026-12-31"


def test_a_day_waits_for_its_own_posts_but_not_for_other_days(monkeypatch):
    done, writing, other = _post(None, DUE, id="done"), _post(None, DUE + HOUR, id="writing"), _post(None, DUE + 24 * HOUR, id="other")
    writing.gen_state = "writing"
    sent, clock, run = _mail_setup(monkeypatch, [done, writing, other])
    assert run(NOW) == 0
    clock[0] += AM.QUIET_WAIT_S + 1
    assert run(NOW) == 1 and other.approval_requested_at and done.approval_requested_at is None
    writing.gen_state = "done"
    assert run(NOW) == 0  # just finished: the usual quiet time first
    clock[0] += AM.QUIET_WAIT_S + 1
    assert run(NOW) == 2 and len(sent) == 2


def test_a_stuck_post_does_not_hold_its_day_for_ever(monkeypatch):
    done, stuck = _post(None, DUE, id="done"), _post(None, DUE, id="stuck")
    stuck.gen_state = "writing"
    _sent, clock, run = _mail_setup(monkeypatch, [done, stuck])
    run(NOW)
    clock[0] += AM.DAY_WAIT_S + 1
    assert run(NOW) == 1 and stuck.approval_requested_at is None


def test_right_now_posts_share_one_mail_without_the_quiet_wait(monkeypatch):
    first, second = _post(None, NOW, id="a"), _post(None, NOW, id="b")
    first.asap = second.asap = True
    second.gen_state = "writing"
    sent, _clock, run = _mail_setup(monkeypatch, [first, second])
    assert run(NOW) == 0
    second.gen_state = "done"
    assert run(NOW) == 2 and [s[1] for s in sent] == ["Co: approve 2 posts (Goes out once approved)"]


def test_a_big_plan_is_spread_over_rounds_soonest_day_first(monkeypatch):
    posts = [_post(None, DUE + i * 24 * HOUR, id=f"p{i:02}") for i in range(AM.MAX_DAYS_PER_ROUND + 3)]
    _sent, clock, run = _mail_setup(monkeypatch, posts[::-1])
    run(NOW)
    clock[0] += AM.QUIET_WAIT_S + 1
    assert run(NOW) == AM.MAX_DAYS_PER_ROUND
    assert [p.id for p in posts if p.approval_requested_at is None] == ["p10", "p11", "p12"]
    assert run(NOW) == 3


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
