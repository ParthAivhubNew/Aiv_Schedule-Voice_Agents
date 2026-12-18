"""The Leads assistant picks tools, shows what it did, and only proposes anything that costs credits or changes a list."""
import json

import httpx
import pytest
from sqlalchemy import select

from app.api import lead_assistant as LA
from app.core.tenancy import org_scope
from app.main import app
from app.models.models import BusinessRecord, LeadAccount
from app.services import business_records, llm_gateway
from tests.conftest import make_user

pytestmark = pytest.mark.db


def _client(token):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", headers={"Authorization": f"Bearer {token}"})


def _sent(kw):
    """Everything the model is sent: the system prompt and the messages (tool results arrive as messages after the chat)."""
    return (kw.get("system_prompt") or "") + "\n" + "\n".join(str(m.get("content") or "") for m in kw.get("messages") or [])


def _call(name, **args):
    return {"id": f"c_{name}", "function": {"name": name, "arguments": json.dumps(args)}}


def _rows():
    return [BusinessRecord(id=f"b{i}", identity_hash=f"h{i}", name=name, region="Leeds", sic_text="56101 - Licensed restaurants", status="Active",
                           raw_data={}, sources=[], rank_score=0) for i, name in enumerate(["Brew House Ltd", "Corner Cafe Ltd"])]


@pytest.fixture(autouse=True)
def fakes(monkeypatch):
    state = {"plan": {"success": True, "reply": "Hello", "tool_calls": []}, "answer": {"success": True, "reply": "I found 2 companies."}}

    async def plan(**_):
        return state["plan"]

    async def answer(**_):
        return state["answer"]

    async def search(db, filters, **_):
        return {"total": 2, "total_capped": False, "rows": _rows()}

    monkeypatch.setattr(llm_gateway, "call_open_chat_llm_with_tools", plan)
    monkeypatch.setattr(llm_gateway, "call_open_chat_llm", answer)
    monkeypatch.setattr(business_records, "search_filtered", search)
    return state


async def test_a_search_shows_what_it_did_and_returns_stored_companies(db, fakes):
    fakes["plan"] = {"success": True, "reply": "", "tool_calls": [_call("search_companies", sector=["restaurant"], towns=["Leeds"])]}
    _, token = await make_user(db, "as1", "Admin", org_id="org_as1")
    async with _client(token) as c:
        r = (await c.post("/api/leads/assistant/ask", json={"message": "cafes in Leeds"})).json()
    assert "2 companies" in r["reply"] and "Leeds" in r["reply"]
    assert r["found"]["total"] == 2 and [x["name"] for x in r["found"]["top"]] == ["Brew House Ltd", "Corner Cafe Ltd"]
    searched = [s for s in r["steps"] if s["label"] == "Searched the company register"]
    assert searched and "2 found" in searched[0]["detail"]
    assert r["proposals"] == []


async def test_saving_to_a_list_is_only_proposed_never_done(db, fakes):
    fakes["plan"] = {"success": True, "reply": "", "tool_calls": [_call("search_companies", sector=["restaurant"], towns=["Leeds"]),
                                                                   _call("add_to_list", list_name="Leeds cafes", how_many=500)]}
    _, token = await make_user(db, "as2", "Admin", org_id="org_as2")
    async with _client(token) as c:
        r = (await c.post("/api/leads/assistant/ask", json={"message": "save cafes in Leeds to a list called Leeds cafes"})).json()
        p = r["proposals"][0]
        # 500 asked: never more than 200 at once, and never more than the search found.
        assert p["kind"] == "add_to_list" and p["params"]["list_name"] == "Leeds cafes" and p["params"]["filters"]
        total = p["params"]["total"]
        assert p["params"]["how_many"] == (min(200, total) if total else 200)
        assert (await db.execute(select(LeadAccount))).scalars().all() == []  # nothing was saved: the person confirms on screen
    from app.api import lead_assistant as LA

    assert LA.save_proposal("p0", "Big", {"towns": ["Leeds"]}, {"total": 5000, "top": []}, 500)["params"]["how_many"] == 200


async def test_a_check_is_proposed_for_a_real_list_and_a_made_up_one_is_not(db, fakes):
    fakes["plan"] = {"success": True, "reply": "", "tool_calls": [_call("check_list", list_name="aivhub"), _call("start_campaign", list_name="Nope")]}
    _, token = await make_user(db, "as3", "Admin", org_id="org_as3")
    async with _client(token) as c:
        r = (await c.post("/api/leads/assistant/ask", json={"message": "check my aivhub list", "lists": [{"id": "l1", "name": "AIVHUB", "count": 3}]})).json()
    assert [(p["kind"], p["params"]["list_id"]) for p in r["proposals"]] == [("check_list", "l1")]


async def test_a_plain_question_needs_no_tool(db, fakes):
    fakes["plan"] = {"success": True, "reply": "Cold emails work best when short.", "tool_calls": []}
    _, token = await make_user(db, "as4", "Admin", org_id="org_as4")
    async with _client(token) as c:
        r = (await c.post("/api/leads/assistant/ask", json={"message": "how long should a cold email be?"})).json()
    assert r["reply"] == "Cold emails work best when short." and r["steps"] == [] and r["found"] is None


async def test_when_the_ai_is_down_the_person_is_told_and_not_charged_a_message(db, fakes):
    fakes["plan"] = {"success": False, "error": "boom", "tool_calls": [], "reply": ""}
    _, token = await make_user(db, "as5", "Admin", org_id="org_as5")
    async with _client(token) as c:
        r = await c.post("/api/leads/assistant/ask", json={"message": "hi"})
    assert r.status_code == 502 and "did not answer" in r.json()["detail"]
    assert await LA._spent_today(db) == 0


async def test_there_is_no_daily_cap_and_only_a_burst_is_stopped(db, fakes, monkeypatch):
    from app.services import assistant_engine as AE
    from app.services import credits

    _, token = await make_user(db, "as6", "Admin", org_id="org_as6")
    with org_scope("org_as6"):
        await credits._put_doc(db, LA._usage_key(), {"n": 5000})  # far past the old 200 a day
        await db.commit()
    async with _client(token) as c:
        assert (await c.post("/api/leads/assistant/ask", json={"message": "hi"})).status_code == 200
        AE._hits.clear()
        monkeypatch.setattr(AE, "PER_MINUTE", 2)
        assert (await c.post("/api/leads/assistant/ask", json={"message": "one"})).status_code == 200
        assert (await c.post("/api/leads/assistant/ask", json={"message": "two"})).status_code == 200
        r = await c.post("/api/leads/assistant/ask", json={"message": "three"})
        assert r.status_code == 429 and "a lot of messages" in r.json()["detail"]
    AE._hits.clear()


async def test_a_search_ends_with_a_draft_card_and_a_pick_one_not_a_list(db, fakes):
    fakes["plan"] = {"success": True, "reply": "", "tool_calls": [_call("search_companies", sector=["restaurant"], towns=["Leeds"], limit=200)]}
    _, token = await make_user(db, "as9", "Admin", org_id="org_as9")
    async with _client(token) as c:
        r = (await c.post("/api/leads/assistant/ask", json={"message": "give me 200 cafes in Leeds"})).json()
    v = r["view"]
    assert v["kind"] == "companies" and v["title"] == "Companies view" and v["total"] == 2 and v["screen"] == "find_leads"
    assert v["filter_count"] >= 2 and "Leeds" in v["summary"] and "Status" not in v["summary"]
    ids = [x["id"] for x in r["choices"]]
    assert ids[0] == "open" and r["choices"][0]["recommended"] and r["choices"][0]["open"] == "view"
    assert sum(1 for x in r["choices"] if x["recommended"]) == 1 and {"narrow", "save"} <= set(ids)
    assert all(x["prompt"] or x["open"] for x in r["choices"])
    narrow = next(x for x in r["choices"] if x["id"] == "narrow")  # "Narrow down the list": an email or a phone number, either one
    assert narrow["prompt"] == "Only the ones with an email or a phone number"


async def test_an_answer_with_nothing_found_has_no_card_and_no_choices(db, fakes):
    fakes["plan"] = {"success": True, "reply": "Cold emails work best when short.", "tool_calls": []}
    _, token = await make_user(db, "as10", "Admin", org_id="org_as10")
    async with _client(token) as c:
        r = (await c.post("/api/leads/assistant/ask", json={"message": "how long should a cold email be?"})).json()
    assert r["view"] is None and r["choices"] == []


async def test_the_profile_is_read_from_the_site_and_not_saved(db, monkeypatch):
    async def page(url, max_chars=6000):
        return "Brew House", "We roast coffee for offices across Yorkshire and deliver weekly. " * 4

    async def fields(**_):
        return {"company": "Brew House", "sells": "Roasted coffee for offices.", "audience": "Offices in Yorkshire", "offer": "", "tone": "friendly"}

    monkeypatch.setattr(LA, "fetch_text", page)
    monkeypatch.setattr(llm_gateway, "extract_structured", fields)
    _, token = await make_user(db, "as7", "Admin", org_id="org_as7")
    async with _client(token) as c:
        r = (await c.post("/api/leads/assistant/profile-from-site", json={"url": "brewhouse.example"})).json()
    assert r["website"] == "https://brewhouse.example" and r["profile"]["sells"] == "Roasted coffee for offices."


async def test_an_unreadable_site_gives_a_plain_reason(db, monkeypatch):
    async def page(url, max_chars=6000):
        raise LA.FetchRefused("That website could not be found.")

    monkeypatch.setattr(LA, "fetch_text", page)
    _, token = await make_user(db, "as8", "Admin", org_id="org_as8")
    async with _client(token) as c:
        r = await c.post("/api/leads/assistant/profile-from-site", json={"url": "nowhere.example"})
    assert r.status_code == 400 and r.json()["detail"] == "That website could not be found."


async def test_questions_about_my_own_leads_are_answered_from_my_data(db, fakes, monkeypatch):
    seen = {}

    async def answer(**kw):
        seen["prompt"] = _sent(kw)
        return {"success": True, "reply": "Done."}

    monkeypatch.setattr(llm_gateway, "call_open_chat_llm", answer)
    fakes["plan"] = {"success": True, "reply": "", "tool_calls": [_call("my_data", topic="pipeline")]}
    _, token = await make_user(db, "as9", "Admin", org_id="org_as9")
    for org, rows in (("org_as9", [LeadAccount(id="la1", name="A", email="a@a.test", stage="new"), LeadAccount(id="la2", name="B", phone="0113", stage="interested")]),
                      ("other", [LeadAccount(id="la3", name="C", email="c@c.test", stage="won")])):
        with org_scope(org):
            db.add_all(rows)
            await db.commit()
    async with _client(token) as c:
        r = (await c.post("/api/leads/assistant/ask", json={"message": "how are my leads doing?"})).json()
    assert "Saved companies: 2" in seen["prompt"] and "new 1" in seen["prompt"] and "interested 1" in seen["prompt"] and "won" not in seen["prompt"]
    assert r["steps"][0]["label"] == "Read your saved companies"


async def test_every_reply_carries_suggestions_and_remembered_notes_reach_the_model(db, fakes, monkeypatch):
    seen = {}

    async def plan(**kw):
        seen["prompt"] = _sent(kw)
        return {"success": True, "reply": "Hi", "tool_calls": []}

    monkeypatch.setattr(llm_gateway, "call_open_chat_llm_with_tools", plan)
    _, token = await make_user(db, "as10", "Admin", org_id="org_as10")
    async with _client(token) as c:
        r = (await c.post("/api/leads/assistant/ask", json={"message": "hi", "memory": ["Only suggest companies with a website"]})).json()
    assert "Only suggest companies with a website" in seen["prompt"]
    assert r["suggestions"] and len(r["suggestions"]) <= 6 and "hi" not in [s.lower() for s in r["suggestions"]]


def test_suggestions_follow_the_state_of_the_chat():
    after_search = LA.suggestions(found=True, proposals=False, lists=[], has_profile=True)
    assert "Only the ones with an email" in after_search and "Save these to a new list" in after_search
    with_lists = LA.suggestions(found=False, proposals=False, lists=[{"name": "Leeds cafes"}], has_profile=True)
    assert with_lists[0] == "Check my list “Leeds cafes”"
    assert "Help me describe my business" in LA.suggestions(found=False, proposals=False, lists=[], has_profile=False)


async def test_tools_chain_over_rounds_and_each_round_sees_the_last(db, fakes, monkeypatch):
    seen = []
    plans = [{"success": True, "reply": "", "tool_calls": [_call("my_data", topic="customer_profile")]},
             {"success": True, "reply": "", "tool_calls": [_call("search_companies", sector=["restaurant"], towns=["Leeds"])]},
             {"success": True, "reply": "Here are 2 like your best customers.", "tool_calls": []}]

    async def plan(**kw):
        seen.append(_sent(kw))
        return plans[len(seen) - 1]

    monkeypatch.setattr(llm_gateway, "call_open_chat_llm_with_tools", plan)
    _, token = await make_user(db, "as11", "Admin", org_id="org_as11")
    async with _client(token) as c:
        r = (await c.post("/api/leads/assistant/ask", json={"message": "find companies like my best customers"})).json()
    assert len(seen) == 3 and "no saved companies yet" in seen[1]
    assert "Search (" in seen[2]
    assert "2 companies" in r["reply"] and "Leeds" in r["reply"] and r["found"]["total"] == 2


async def test_one_tool_failing_does_not_lose_the_turn(db, fakes, monkeypatch):
    async def boom(db, filters, **_):
        raise RuntimeError("register down")

    monkeypatch.setattr(business_records, "search_filtered", boom)
    fakes["plan"] = {"success": True, "reply": "", "tool_calls": [_call("search_companies", sector=["restaurant"]), _call("show_credits")]}
    _, token = await make_user(db, "as12", "Admin", org_id="org_as12")
    async with _client(token) as c:
        r = await c.post("/api/leads/assistant/ask", json={"message": "cafes and my credits"})
    assert r.status_code == 200
    labels = [s["label"] for s in r.json()["steps"]]
    assert "Read your credits" in labels and any(l.startswith("Could not finish") for l in labels)


async def test_the_same_call_is_never_run_twice(db, fakes):
    fakes["plan"] = {"success": True, "reply": "", "tool_calls": [_call("show_credits")]}
    _, token = await make_user(db, "as13", "Admin", org_id="org_as13")
    async with _client(token) as c:
        r = (await c.post("/api/leads/assistant/ask", json={"message": "credits?"})).json()
    assert [s["label"] for s in r["steps"]] == ["Read your credits"]


async def test_web_search_is_only_offered_when_the_toggle_is_on_and_is_a_proposal(db, fakes, monkeypatch):
    tools_seen = []

    async def plan(**kw):
        tools_seen.append([t["function"]["name"] for t in kw["tools"]])
        return fakes["plan"]

    monkeypatch.setattr(llm_gateway, "call_open_chat_llm_with_tools", plan)
    fakes["plan"] = {"success": True, "reply": "", "tool_calls": [_call("search_web", query="dental practices in Leeds")]}
    _, token = await make_user(db, "as14", "Admin", org_id="org_as14")
    async with _client(token) as c:
        off = (await c.post("/api/leads/assistant/ask", json={"message": "web search dentists in Leeds"})).json()
        on = (await c.post("/api/leads/assistant/ask", json={"message": "web search dentists in Leeds", "web_search": True})).json()
    assert "search_web" not in tools_seen[0] and "search_web" in tools_seen[-1]
    assert off["proposals"] == []  # a model that calls it anyway is refused by the server
    p = on["proposals"][0]
    assert p["kind"] == "web_search" and p["params"] == {"query": "dental practices in Leeds", "count": 8, "include_big": False}


async def test_a_thin_register_result_offers_the_web(db, fakes, monkeypatch):
    async def few(db, filters, **_):
        return {"total": 1, "total_capped": False, "rows": _rows()[:1]}

    monkeypatch.setattr(business_records, "search_filtered", few)
    fakes["plan"] = {"success": True, "reply": "", "tool_calls": [_call("search_companies", sector=["restaurant"], towns=["Leeds"])]}
    _, token = await make_user(db, "as15", "Admin", org_id="org_as15")
    async with _client(token) as c:
        off = (await c.post("/api/leads/assistant/ask", json={"message": "cafes in Leeds"})).json()
        on = (await c.post("/api/leads/assistant/ask", json={"message": "cafes in Leeds", "web_search": True})).json()
    assert off["suggestions"][0] == "Turn on Web search to look beyond the register"
    assert on["suggestions"][0] == "Search the web for these"
    assert on["state"]["last_names"] == ["Brew House Ltd"]


async def test_the_last_results_reach_the_model_so_the_second_one_resolves(db, fakes, monkeypatch):
    seen = {}

    async def plan(**kw):
        seen["prompt"] = _sent(kw)
        return {"success": True, "reply": "ok", "tool_calls": []}

    monkeypatch.setattr(llm_gateway, "call_open_chat_llm_with_tools", plan)
    _, token = await make_user(db, "as16", "Admin", org_id="org_as16")
    async with _client(token) as c:
        await c.post("/api/leads/assistant/ask", json={"message": "save the second one", "state": {"last_names": ["Brew House Ltd", "Corner Cafe Ltd"]}})
    assert "2. Corner Cafe Ltd" in seen["prompt"]


async def test_the_daily_count_is_still_kept_in_the_database_for_reports(db, fakes):
    _, token = await make_user(db, "as17", "Admin", org_id="org_as17")
    async with _client(token) as c:
        for _ in range(3):
            assert (await c.post("/api/leads/assistant/ask", json={"message": "hi"})).status_code == 200
    with org_scope("org_as17"):
        assert await LA._spent_today(db) == 3  # counted, never refused


def test_the_tool_set_is_small_and_every_tool_says_when_to_use_it():
    names = [t["function"]["name"] for t in LA.TOOLS]
    assert len(names) == len(set(names)) and len(names) <= 10  # seven for the work itself, plus planning, switching and writing a workflow
    assert {"propose_plan", "use_plugin"} <= set(names)
    assert all(t["function"]["description"].startswith("USE") for t in LA.TOOLS + [LA.WEB_TOOL])
    assert "search_web" not in names  # only added when the person switches Web search on


async def test_the_stream_sends_each_step_as_it_happens_then_the_same_reply(db, fakes):
    fakes["plan"] = {"success": True, "reply": "", "tool_calls": [_call("search_companies", sector=["restaurant"], towns=["Leeds"])]}
    _, token = await make_user(db, "as_stream", "Admin", org_id="org_as_stream")
    async with _client(token) as c:
        r = await c.post("/api/leads/assistant/ask/stream", json={"message": "cafes in Leeds"})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    events = [json.loads(line[6:]) for line in r.text.split("\n\n") if line.startswith("data: ")]
    kinds = [e["type"] for e in events]
    assert kinds[0] == "status" and "tool" in kinds and "step" in kinds and "ui" in kinds and kinds[-1] == "final"
    assert kinds.index("tool") < kinds.index("step") < kinds.index("final")
    assert "2 companies" in events[-1]["result"]["reply"] and events[-1]["result"]["found"]["total"] == 2


async def test_the_stream_refuses_a_burst_before_it_opens(db, fakes, monkeypatch):
    from app.services import assistant_engine as AE

    AE._hits.clear()
    monkeypatch.setattr(AE, "PER_MINUTE", 1)
    _, token = await make_user(db, "as_stream2", "Admin", org_id="org_as_stream2")
    async with _client(token) as c:
        assert (await c.post("/api/leads/assistant/ask/stream", json={"message": "hi"})).status_code == 200
        assert (await c.post("/api/leads/assistant/ask/stream", json={"message": "again"})).status_code == 429
    AE._hits.clear()


async def test_a_slow_count_that_finds_nobody_is_not_called_10000(monkeypatch):
    """Tester 1.7: electricians in OX with an email or phone. The quick count ran out of time (it stands at 10,000+), the exact count said 0,
    and the chat still said "10,000+" because a 0 from the summary was read as "no answer". The grid said 0."""
    async def summary(db, filters):
        return {"total": 0, "total_capped": False, "total_all": None}

    monkeypatch.setattr(business_records, "search_summary", summary)
    assert await LA._exact_total(None, {}, 10_000, True) == (0, False, False)

    async def under_cap(db, filters):
        return {"total": 37, "total_capped": False, "total_all": None}

    monkeypatch.setattr(business_records, "search_summary", under_cap)
    assert await LA._exact_total(None, {}, 10_000, True) == (37, False, False)

    async def over_cap(db, filters):
        return {"total": 10_000, "total_capped": True, "total_all": 57_000}

    monkeypatch.setattr(business_records, "search_summary", over_cap)
    assert await LA._exact_total(None, {}, 10_000, True) == (57_000, False, False)

    async def too_slow(db, filters):
        raise RuntimeError("canceling statement due to statement timeout")

    monkeypatch.setattr(business_records, "search_summary", too_slow)
    assert await LA._exact_total(None, {}, 10_000, True) == (10_000, True, False)  # really over the cap: stays "10,000+"
    # a quick count that ran out of time (a stand-in, maybe small) is still being counted: no figure, the list finishes it (13 Dec)
    assert await LA._exact_total(None, {}, 10_000, True, True) == (10_000, True, True)
    assert await LA._exact_total(None, {}, 19, False) == (19, False, False)


async def _ask(db, name, message):
    _, token = await make_user(db, name, "Admin", org_id=f"org_{name}")
    async with _client(token) as c:
        r = await c.post("/api/leads/assistant/ask", json={"message": message})
    assert r.status_code == 200
    return r.json()


async def test_a_sized_search_still_answers_when_the_ai_writes_nothing(db, fakes, monkeypatch):
    async def market(db, args):
        return {"filters": {"sector": ["IT"], "employees_min": 20}, "total": 37, "capped": False, "pending": False, "tiers": {}, "saved": 0,
                "has_website": 30, "has_email": 20, "has_phone": 25, "broadened": False}

    monkeypatch.setattr(LA, "_market", market)
    fakes["plan"] = {"success": True, "reply": "", "tool_calls": [_call("search_companies", sector=["IT"], employees_min=20, count_only=True)]}
    fakes["answer"] = {"success": False, "error": "provider down"}
    r = await _ask(db, "fb1", "find IT companies with 20+ employee in oxfordshire")
    assert "could not be written" not in r["reply"] and "37 companies" in r["reply"]


async def test_a_search_answer_never_carries_the_failure_text(db, fakes):
    fakes["plan"] = {"success": True, "reply": "", "tool_calls": [_call("search_companies", sector=["restaurant"], towns=["Leeds"])]}
    fakes["answer"] = {"success": True, "reply": ""}
    r = await _ask(db, "fb2", "cafes in Leeds")
    assert "could not be written" not in r["reply"] and "2 companies" in r["reply"]


async def test_an_answer_held_back_is_replaced_by_what_was_done(db, fakes, monkeypatch):
    monkeypatch.setattr(LA.AE, "check_reply", lambda reply, system: LA.AE.FAILED_REPLY)
    fakes["plan"] = {"success": True, "reply": "", "tool_calls": [_call("show_credits")]}
    r = await _ask(db, "fb3", "how many credits do I have")
    assert "could not be written" not in r["reply"] and r["reply"].startswith("Read your credits")


async def test_a_turn_that_runs_out_of_time_after_the_search_still_answers(db, fakes, monkeypatch):
    import asyncio

    async def slow(**_):
        await asyncio.sleep(2)
        return {"success": True, "reply": "late"}

    monkeypatch.setattr(LA, "TURN_TIMEOUT_S", 0.5)
    monkeypatch.setattr(llm_gateway, "call_open_chat_llm", slow)
    fakes["plan"] = {"success": True, "reply": "", "tool_calls": [_call("search_companies", sector=["restaurant"], towns=["Leeds"])]}
    r = await _ask(db, "fb4", "cafes in Leeds")
    assert "2 companies" in r["reply"] and r["found"]["total"] == 2


def test_steps_reply_uses_the_last_finished_step():
    from app.services import assistant_engine as AE

    assert AE.steps_reply([{"label": "Read your calls", "detail": "3 calls today."}]) == "Read your calls: 3 calls today. Tell me what you'd like to do next."
    assert "nothing was spent" in AE.steps_reply([{"label": "Could not finish: x", "detail": "", "failed": True}])
    assert AE.steps_reply([]) == ""


async def test_a_slow_extra_count_never_loses_the_search(db, fakes, monkeypatch):
    import asyncio

    from app.services import accounts_employees

    async def slow_no_figure(db, filters, seconds=0):
        await asyncio.sleep(3)
        return {"count": 5, "more": False, "known": True}

    monkeypatch.setattr(accounts_employees, "no_figure", slow_no_figure)
    monkeypatch.setattr(LA, "TURN_TIMEOUT_S", 1.0)
    monkeypatch.setattr(LA, "SPARE_S", 0.0)
    fakes["plan"] = {"success": True, "reply": "", "tool_calls": [_call("search_companies", sector=["software"], towns=["Leeds"], employees_min=20)]}
    r = await _ask(db, "fb5", "find software companies with 20+ employees in Leeds")
    assert "2 companies" in r["reply"] and r["found"]["total"] == 2 and "could not be written" not in r["reply"]


async def test_little_time_left_after_a_search_answers_without_more_ai_calls(db, fakes, monkeypatch):
    calls = []

    async def plan(**_):
        calls.append(1)
        return {"success": True, "reply": "", "tool_calls": [_call("search_companies", sector=["restaurant"], towns=["Leeds"])]}

    async def never(**_):
        raise AssertionError("no time for the final write-up")

    monkeypatch.setattr(llm_gateway, "call_open_chat_llm_with_tools", plan)
    monkeypatch.setattr(llm_gateway, "call_open_chat_llm", never)
    monkeypatch.setattr(LA, "TURN_TIMEOUT_S", 5.0)
    monkeypatch.setattr(LA, "SPARE_S", 6.0)
    r = await _ask(db, "fb6", "cafes in Leeds")
    assert len(calls) == 1 and "2 companies" in r["reply"] and r["found"]["total"] == 2


async def test_a_slow_search_keeps_going_and_the_stream_stays_alive(db, fakes, monkeypatch):
    import asyncio
    import json as _json

    real = LA._run_search

    async def slow(db, args, left=lambda: 60.0):
        await asyncio.sleep(1.0)
        return await real(db, args, left)

    monkeypatch.setattr(LA, "_run_search", slow)
    monkeypatch.setattr(LA, "HEARTBEAT_S", 0.2)
    fakes["plan"] = {"success": True, "reply": "", "tool_calls": [_call("search_companies", sector=["restaurant"], towns=["Leeds"])]}
    _, token = await make_user(db, "fb7", "Admin", org_id="org_fb7")
    async with _client(token) as c:
        r = await c.post("/api/leads/assistant/ask/stream", json={"message": "cafes in Leeds"})
    evs = [_json.loads(line[6:]) for line in r.text.splitlines() if line.startswith("data: ")]
    kinds = [e["type"] for e in evs]
    assert "ping" in kinds and kinds[-1] == "final" and evs[-1]["result"]["found"]["total"] == 2
    built = [s for e in evs if e["type"] == "step" for s in [e["step"]] if s["label"] == "Built the search"]
    assert built and "Leeds" in built[0]["detail"]
