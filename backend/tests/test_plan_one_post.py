"""The chat plans one post when no number was given, never in the past, and is honest about who gets approval emails."""
import asyncio
import json
from types import SimpleNamespace

import pytest

from app.api import plugin_assistant as PA
from app.api import scheduler as S
from app.services import org_settings

TODAY = "2026-12-28"


def _plan(count_given, *channels, date="2027-01-01"):
    data = {"posts": [{"date": date, "channel": c, "headline": f"H {i}"} for i, c in enumerate(channels)]}
    if count_given is not None:
        data["countGiven"] = count_given
    return S._extract_plan_from_text("ok\n```plan\n" + json.dumps(data) + "\n```", TODAY)


def test_no_number_means_one_post():
    plan = _plan(False, "linkedin", "instagram", "threads", "facebook")
    assert S._keep_one_post(plan, "plan me some posts for new year about my company")
    assert [p["channel"] for p in plan["posts"]] == ["linkedin"] and plan["channels"] == ["linkedin"]


def test_each_named_network_keeps_the_post():
    plan = _plan(False, "linkedin", "linkedin", "facebook", "threads")
    assert S._keep_one_post(plan, "a new year post on LinkedIn and Facebook")
    assert [p["channel"] for p in plan["posts"]] == ["linkedin", "facebook"]


def test_a_given_number_and_edits_are_left_alone():
    for given in (True, None):
        plan = _plan(given, "linkedin", "x", "x")
        assert not S._keep_one_post(plan, "plan 3 posts") and len(plan["posts"]) == 3
    plan = _plan(False, "linkedin", "x")
    plan["posts"] += [{"id": "a", "existing": True}, {"id": "b", "existing": True}]
    assert S._keep_one_post(plan, "a post") and [p.get("id") for p in plan["posts"][1:]] == ["a", "b"]


def test_new_posts_are_never_in_the_past():
    assert [p["date"] for p in _plan(True, "x", "x", date="2026-12-03")["posts"]] == ["2026-12-29", "2026-12-30"]
    assert _plan(True, "x", date=TODAY)["posts"][0]["date"] == TODAY


def _turn(message):
    said = SimpleNamespace(message=message, workspace={"posts": []}, db=None, notes=[], cards=[], verbatim=[])
    said.propose = lambda kind, title, detail, params: said.cards.append((title, detail))
    said.step = lambda *_a, **_k: None
    return said


def _run(monkeypatch, message, approvers, plan, pinned=()):
    async def fake_plan(_payload, _db):
        return {"status": "ok", "reply": "ok", "plan": plan}

    async def org(_db):
        return {"approverEmails": approvers}

    monkeypatch.setattr(S, "chat_plan", fake_plan)
    monkeypatch.setattr(org_settings, "load_org", org)
    t = _turn(message)
    t.workspace["pinnedDates"] = list(pinned)
    asyncio.run(PA._plan_posts(t, {"request": "New Year posts"}))
    return t


def test_the_card_asks_for_more_and_says_who_gets_the_mail(monkeypatch):
    ask = "plan me some posts and make sure the approval mails reach to Boss@example.com. good quality"
    t = _run(monkeypatch, ask, [], _plan(False, "linkedin"))
    assert t.cards[0][0] == "Write this post" and "do not go to boss@example.com yet" in t.cards[0][1]
    assert "asking whether they want more" in t.notes[0]
    t = _run(monkeypatch, ask, ["boss@example.com"], _plan(True, "linkedin", "x"))
    assert t.cards[0][0] == "Write these posts" and t.cards[0][1].endswith("Approval emails go to boss@example.com.")
    assert "want more" not in t.notes[0]


def test_an_address_outside_an_approval_request_is_not_mentioned(monkeypatch):
    t = _run(monkeypatch, "a post telling people to write to hi@example.com", [], _plan(False, "linkedin"))
    assert "Approval" not in t.cards[0][1]


def test_the_card_names_the_pinned_day_and_the_chat_offers_the_next_one(monkeypatch):
    t = _run(monkeypatch, "a new year post", [], _plan(False, "linkedin", date="2027-01-01"), ["2027-01-04", "2027-01-01"])
    assert "Uses your pinned day: Fri 1 Jan." in t.cards[0][1]
    assert "They also pinned Mon 4 Jan" in t.notes[0]
    t = _run(monkeypatch, "a post on 5 January", [], _plan(False, "linkedin", date="2027-01-05"), ["2027-01-01"])
    assert "pinned" not in t.cards[0][1] and "pinned" not in t.notes[0]


def test_an_old_pinned_day_is_ignored(monkeypatch):
    from app.services import llm_gateway

    seen = {}

    async def fake(**kw):
        seen["prompt"] = kw["system_prompt"]
        posts = [{"date": "2030-01-01", "channel": c, "headline": "H"} for c in ("linkedin", "x", "facebook")]
        return {"success": True, "reply": "Planned 3.\n```plan\n" + json.dumps({"countGiven": False, "posts": posts}) + "\n```"}

    async def ai(*_a, **_k):
        return {"error": "", "api_key": "k", "provider": "openai", "model": "m", "base_url": ""}

    class Db:
        async def execute(self, *_a, **_k):
            return SimpleNamespace(scalars=lambda: SimpleNamespace(first=lambda: None, all=lambda: []), all=lambda: [], first=lambda: None)

        async def rollback(self):
            pass

    async def networks(_db):
        return None

    async def backup(_db, _kind, attempt):
        return await attempt("main")

    from app.services import platform_ai

    monkeypatch.setattr(llm_gateway, "call_open_chat_llm", fake)
    monkeypatch.setattr(S, "_resolve_text_ai", ai)
    monkeypatch.setattr(S, "_connected_networks", networks)
    monkeypatch.setattr(platform_ai, "run_with_backup", backup)
    res = asyncio.run(S.chat_plan({"text": "some new year posts", "pinnedDates": ["2020-01-01", "2099-01-01"], "targetDate": "2020-01-01"}, Db()))
    assert "2020-01-01" not in seen["prompt"] and "Pinned dates: 2099-01-01" in seen["prompt"]
    assert len(res["posts"]) == 1 and res["reply"].startswith("I planned one post")


def test_a_new_site_address_in_front_of_our_own_picture_is_not_an_edit():
    from app.services.post_versions import _same

    was = {"title": "T", "copy": "C", "image_url": "/api/scheduler/media/aa.jpg"}
    assert _same(was, {**was, "image_url": "https://x.test/api/scheduler/media/aa.jpg"})
    assert not _same(was, {**was, "image_url": "https://x.test/api/scheduler/media/bb.jpg"})
    assert not _same({**was, "image_url": "https://a.test/p.jpg"}, {**was, "image_url": "https://b.test/p.jpg"})


def _assistant(monkeypatch, answer):
    async def fake_plan(_payload, _db):
        return answer

    async def org(_db):
        return {"approverEmails": []}

    monkeypatch.setattr(S, "chat_plan", fake_plan)
    monkeypatch.setattr(org_settings, "load_org", org)
    t = _turn("three posts, one a day")
    asyncio.run(PA._plan_posts(t, {"request": "three posts, one a day"}))
    return t


def test_with_no_account_the_card_is_there_and_says_drafts(monkeypatch):
    plan = _plan(True, "linkedin", "linkedin", "linkedin")
    note = S._needs_account_text(plan, set())
    t = _assistant(monkeypatch, {"status": "ok", "reply": "ok", "plan": plan, "needsAccount": note})
    assert len(t.cards) == 1 and "3 new posts for LinkedIn" in t.cards[0][1] and "saved as drafts and nothing goes out" in t.cards[0][1]
    assert "never say no posts can be made" in t.notes[-1] and not t.verbatim


def test_with_an_account_nothing_is_said_about_connecting(monkeypatch):
    plan = _plan(True, "linkedin")
    assert S._needs_account_text(plan, {"linkedin"}) == S._needs_account_text(plan, None) == ""
    t = _assistant(monkeypatch, {"status": "ok", "reply": "ok", "plan": plan, "needsAccount": ""})
    assert "connect" not in t.cards[0][1].lower() and "drafts" not in t.notes[-1]


def test_an_answer_without_a_plan_never_claims_an_outline(monkeypatch):
    t = _assistant(monkeypatch, {"status": "ok", "reply": "Try a tip a day.", "plan": None})
    assert not t.cards and t.verbatim == ["Try a tip a day."] and "no outline or card is on screen" in t.notes[-1]


def test_a_reply_that_claims_posts_is_told_from_advice():
    for said in ("I've planned **5 posts** for next week.", "They're on the calendar now as an outline.", "I scheduled three posts for Monday."):
        assert S._CLAIMS_POSTS.search(said), said
    for said in ("Try posting on Tuesdays.", "I've added a hook to your caption.", "Your calendar has three posts planned."):
        assert not S._CLAIMS_POSTS.search(said), said


@pytest.mark.db
async def test_a_plan_left_out_is_asked_for_again_and_never_claimed(client, monkeypatch):
    from app.services import llm_gateway

    claim, asked = "I've planned 5 posts. They're on the calendar now as an outline.", []
    replies = []

    async def fake(**kw):
        asked.append([m["content"] for m in kw["messages"]])
        return {"success": True, "reply": replies.pop(0)}

    async def ai(*_a, **_k):
        return {"error": "", "api_key": "k", "provider": "openai", "model": "m", "base_url": ""}

    monkeypatch.setattr(llm_gateway, "call_open_chat_llm", fake)
    monkeypatch.setattr(S, "_resolve_text_ai", ai)
    ask = {"text": "Plan 1 post for next week"}
    block = json.dumps({"countGiven": True, "posts": [{"date": "2030-01-10", "channel": "linkedin", "headline": "H"}]})
    replies[:] = [claim, f"Planned one post.\n```plan\n{block}\n```"]
    good = (await client.post("/api/scheduler/chat-plan", json=ask)).json()
    assert len(good["posts"]) == 1 and asked[1][-1] == S.PLAN_MISSING
    replies[:] = [claim, claim]
    bad = (await client.post("/api/scheduler/chat-plan", json=ask)).json()
    assert bad["status"] == "error" and not bad["posts"] and "nothing was added" in bad["reply"]


def test_the_networks_are_offered_when_none_was_named():
    plan = {"posts": [{"channel": "instagram", "date": "2099-01-01"}]}
    both = {"instagram", "linkedin", "facebook"}
    assert S.network_choice(plan, "a post for new year by our organization", both) == {
        "options": ["linkedin", "facebook", "instagram"], "picked": ["linkedin", "facebook", "instagram"]}
    assert S.network_choice(plan, "a new year post on Instagram", both) is None  # they said where
    assert S.network_choice(plan, "a new year post", {"instagram"}) is None  # only one to offer
    assert S.network_choice({"posts": [{"id": "p1", "existing": True, "channel": "x"}]}, "reword it", both) is None
    test_mode = S.network_choice(plan, "a new year post", None)  # nothing connected in test mode: all on offer, the planned one ticked
    assert test_mode["picked"] == ["instagram"] and len(test_mode["options"]) > 3
