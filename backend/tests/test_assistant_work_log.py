"""The chat's work log: the AI's opening line, the planned actions, each action's start, steps and finish, and a retry of one action."""
import json

from app.services import assistant_engine as AE
from app.services import llm_gateway

TOOLS = [AE.tool("find", "f"), AE.tool("save", "s")]


def _calls(*names_args):
    return [{"id": f"c{i}", "function": {"name": n, "arguments": json.dumps(a)}} for i, (n, a) in enumerate(names_args)]


async def _run(monkeypatch, plans, tool, first=None):
    async def plan(**_):
        return plans.pop(0)

    monkeypatch.setattr(llm_gateway, "call_open_chat_llm_with_tools", plan)
    steps, notes, out, seen = [], [], AE.Rounds(), []

    async def run_tool(name, args):
        await tool(name, args, steps, notes)

    async def count():
        return None

    async for ev in AE.run_rounds(db=None, system="s", tools=TOOLS, messages=[{"role": "user", "content": "x"}], notes=notes, run_tool=run_tool,
                                  steps=steps, scope="t", label="t", count_message=count, doing={"find": "Searching", "save": "Saving"}, out=out, first=first):
        seen.append(ev)
    return seen, out


async def test_the_log_says_what_it_will_do_then_each_action_in_order(monkeypatch):
    plans = [{"success": True, "reply": "I'll find accountants in Leeds, then save them.", "tool_calls": _calls(("find", {"query": "accountants", "town": "Leeds", "company_id": "x"}), ("save", {"name": "Leeds"}))},
             {"success": True, "reply": "Done.", "tool_calls": []}]

    async def tool(name, args, steps, notes):
        steps.append({"label": "Searched" if name == "find" else "Saved a list", "detail": "12 found" if name == "find" else "12 added", "ms": 3,
                      **({"open": {"kind": "results"}} if name == "find" else {})})
        notes.append(name)

    seen, out = await _run(monkeypatch, plans, tool)
    kinds = [e["type"] for e in seen if e["type"] != "status"]
    assert kinds == ["narrate", "plan", "tool", "step", "act_done", "tool", "step", "act_done"]
    assert [i["label"] for i in seen[2]["items"]] == ["Searching", "Saving"]
    first_tool = next(e for e in seen if e["type"] == "tool")
    assert first_tool["id"] == "a1" and first_tool["arg"] == "accountants, Leeds"
    assert all(e.get("act") for e in seen if e["type"] == "step")
    assert out.log[0] == {"kind": "say", "text": "I'll find accountants in Leeds, then save them."}
    acts = [e for e in out.log if e["kind"] == "act"]
    assert [a["id"] for a in acts] == ["a1", "a2"] and all(a["done"] and a["ok"] for a in acts)
    assert acts[0]["steps"][0]["open"] == {"kind": "results"} and "retry" not in acts[0]
    assert out.reply == "Done." and [p["id"] for p in out.plan] == ["a1", "a2"]


async def test_a_failed_action_is_marked_and_can_be_retried_alone(monkeypatch):
    plans = [{"success": True, "reply": "", "tool_calls": _calls(("find", {"query": "dentists"}))}, {"success": True, "reply": "Sorry.", "tool_calls": []}]

    async def broken(name, args, steps, notes):
        raise RuntimeError("down")

    seen, out = await _run(monkeypatch, plans, broken)
    done = next(e for e in seen if e["type"] == "act_done")
    assert done["ok"] is False and done["retry"] == {"name": "find", "args": {"query": "dentists"}}
    assert not any(e["type"] == "narrate" for e in seen)

    asked = []
    plans = [{"success": True, "reply": "Found them.", "tool_calls": []}]

    async def works(name, args, steps, notes):
        asked.append((name, args))
        notes.append("ok")

    first = AE.retry_call(done["retry"], TOOLS)
    seen, out = await _run(monkeypatch, plans, works, first=first)
    assert asked == [("find", {"query": "dentists"})] and out.reply == "Found them." and plans == []


def test_a_retry_only_runs_a_tool_this_assistant_has():
    assert AE.retry_call({"name": "delete_everything", "args": {}}, TOOLS) is None
    assert AE.retry_call({"name": "find", "args": {"q": "x" * 5000}}, TOOLS) is None
    assert AE.retry_call("find", TOOLS) is None
    assert AE.retry_call({"name": "find", "args": {"q": "a"}}, TOOLS) == ("find", {"q": "a"})


def test_an_action_is_described_in_plain_words_without_ids():
    assert AE.describe_args({"query": "cafes", "list_id": "L1", "token": "t", "days": 30, "web": True}) == "cafes, days 30"
    assert AE.describe_args({"towns": ["Leeds", "York", "Hull", "Bath"]}) == "Leeds, York, Hull, Bath"
    assert AE.describe_args({"keyword": ["procurement", "procurement manager", "purchasing manager", "buyer"], "towns": ["Reading"]}) == "procurement manager +2 more, Reading"
    assert len(AE.describe_args({"brief": "x" * 200})) <= 40


def test_an_action_cut_off_after_its_result_counts_as_done_and_late_steps_get_rows():
    found = {"label": "Searched the company register", "detail": "40 found", "ms": 900}
    log = [{"kind": "act", "id": "a1", "label": "Searching", "steps": [found], "ok": True, "ms": 0, "done": False},
           {"kind": "act", "id": "a2", "label": "Counting", "steps": [], "ok": True, "ms": 0, "done": False}]
    out = AE.settle_log(log, [found, {"label": "Also noted", "detail": "Few have a phone."}])
    assert out[0]["done"] and out[0]["ok"] and out[0]["ms"] == 900
    assert out[1]["done"] is False
    assert [a["label"] for a in out] == ["Searching", "Counting", "Also noted"] and out[2]["done"]
