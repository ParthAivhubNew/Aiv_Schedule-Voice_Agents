"""Steps and stages reach the chat while a tool is still working, not all at once at the end."""
import asyncio
import json
import time

from app.services import assistant_engine as AE
from app.services import llm_gateway


async def test_a_step_is_sent_before_the_tool_finishes(monkeypatch):
    plans = [{"success": True, "reply": "", "tool_calls": [{"id": "c1", "function": {"name": "slow", "arguments": json.dumps({})}}]},
             {"success": True, "reply": "Done.", "tool_calls": []}]

    async def plan(**_):
        return plans.pop(0)

    monkeypatch.setattr(llm_gateway, "call_open_chat_llm_with_tools", plan)
    steps, notes, stage = [], [], {"now": ""}

    async def slow(name, args):
        steps.append({"label": "Searched the company register", "detail": "2 found", "ms": 1})
        stage["now"] = "Counting companies with no staff figure"
        await asyncio.sleep(0.8)
        notes.append("result")

    async def count():
        return None

    seen, started = [], time.monotonic()
    async for ev in AE.run_rounds(db=None, system="s", tools=[], messages=[{"role": "user", "content": "x"}], notes=notes, run_tool=slow,
                                  steps=steps, scope="t", label="t", count_message=count, doing={"slow": "Searching"}, progress=lambda: stage["now"]):
        seen.append((ev["type"], ev.get("text") or (ev.get("step") or {}).get("label"), time.monotonic() - started))
    step_at = next(t for kind, what, t in seen if kind == "step")
    status_at = next(t for kind, what, t in seen if kind == "status" and what == "Counting companies with no staff figure")
    assert step_at < 0.6 and status_at < 0.6  # the tool sleeps 0.8s after both happen
    assert [k for k, w, _ in seen].count("step") == 1


async def test_a_stopped_turn_stops_the_tool(monkeypatch):
    async def plan(**_):
        return {"success": True, "reply": "", "tool_calls": [{"id": "c1", "function": {"name": "slow", "arguments": "{}"}}]}

    monkeypatch.setattr(llm_gateway, "call_open_chat_llm_with_tools", plan)
    finished = []

    async def slow(name, args):
        await asyncio.sleep(2)
        finished.append(1)

    async def count():
        return None

    gen = AE.run_rounds(db=None, system="s", tools=[], messages=[{"role": "user", "content": "x"}], notes=[], run_tool=slow, steps=[],
                        scope="t", label="t", count_message=count, doing={}).__aiter__()

    async def drain():
        async for _ in gen:
            pass

    try:
        await asyncio.wait_for(drain(), timeout=0.5)
    except asyncio.TimeoutError:
        pass
    await asyncio.sleep(2.2)
    assert finished == []
