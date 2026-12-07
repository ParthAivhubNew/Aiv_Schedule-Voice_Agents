"""Every AI call is recorded with the person who made it and the part of its input served from the provider's prompt cache, including calls
made without a database session (live voice calls, the post planner) and streamed answers."""
import asyncio

import pytest

from app.services import llm_gateway as G
from app.services.ai_pricing import _cost


class _Price:
    def __init__(self, i, o, c=0.0):
        self.price_in_usd, self.price_out_usd, self.price_cached_in_usd, self.confirmed = i, o, c, True


def test_every_provider_reports_input_cached_and_output_the_same_way():
    assert G._usage({"prompt_tokens": 1000, "completion_tokens": 50, "prompt_tokens_details": {"cached_tokens": 800}}) == \
        {"input": 1000, "cached": 800, "output": 50}
    assert G._usage({"prompt_tokens": 1000, "completion_tokens": 5, "prompt_cache_hit_tokens": 600})["cached"] == 600  # DeepSeek
    # Anthropic counts cache reads and writes apart from input_tokens: all of it is input.
    assert G._usage({"input_tokens": 100, "cache_read_input_tokens": 900, "cache_creation_input_tokens": 0, "output_tokens": 7}, anthropic=True) == \
        {"input": 1000, "cached": 900, "output": 7}
    assert G._usage(None) == {"input": 0, "cached": 0, "output": 0}


def test_cached_input_costs_its_own_price_and_never_less_than_nothing():
    # 1000 input of which 800 cached, 100 output; $1 per 1K input, $0.10 per 1K cached, $2 per 1K output.
    cost, priced = _cost(_Price(1.0, 2.0, 0.1), "llm", 1000, 100, 0, cached_tokens=800)
    assert priced and abs(cost - (0.2 + 0.08 + 0.2)) < 1e-9
    # No cached price typed in yet: cached input counts as normal input, so cost is never under-counted.
    cost, _ = _cost(_Price(1.0, 2.0), "llm", 1000, 100, 0, cached_tokens=800)
    assert abs(cost - 1.2) < 1e-9
    cost, _ = _cost(_Price(1.0, 0.0, 0.1), "llm", 100, 0, 0, cached_tokens=5000)  # a bad count is capped at the input
    assert abs(cost - 0.01) < 1e-9


async def test_a_call_without_a_session_is_recorded_in_the_background_with_the_person(monkeypatch):
    seen = []

    async def fake_record(db, **fields):
        from app.core.tenancy import current_actor, current_org

        seen.append({**fields, "org": current_org(), "who": current_actor()})
        return 0.0

    class Session:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def commit(self):
            pass

    monkeypatch.setattr("app.services.ai_pricing.record_usage", fake_record)
    monkeypatch.setattr("app.database.AsyncSessionLocal", lambda: Session())
    monkeypatch.setattr(G, "_record_in_background", True)
    from app.core.tenancy import actor_scope, org_scope

    with org_scope("org_usage_test"), actor_scope("op_usage_test"):
        await G._record(None, "voice", {"success": True, "provider": "xai", "model": "m", "usage": {"input": 10, "cached": 4, "output": 2}})
    await asyncio.gather(*list(G._pending_records))
    assert seen == [{"plugin": "voice", "kind": "llm", "provider": "xai", "model": "m", "input_tokens": 10, "output_tokens": 2,
                     "cached_tokens": 4, "org": "org_usage_test", "who": "op_usage_test"}]


async def test_a_streamed_answer_is_recorded_with_its_token_counts(monkeypatch):
    recorded = []

    async def fake_record(db, scope, result):
        recorded.append((scope, result))

    lines = ['data: {"choices":[{"delta":{"content":"Hel"}}]}', 'data: {"choices":[{"delta":{"content":"lo"}}]}',
             'data: {"choices":[],"model":"grok-x","usage":{"prompt_tokens":900,"completion_tokens":3,"prompt_tokens_details":{"cached_tokens":700}}}',
             "data: [DONE]"]
    sent = {}

    class Resp:
        status_code = 200

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def aiter_lines(self):
            for line in lines:
                yield line

    class Client:
        def stream(self, method, url, headers=None, json=None):
            sent["payload"] = json
            return Resp()

    async def creds(**k):
        return {"provider": "xai", "api_key": "k", "base_url": None, "model": "grok-x"}

    monkeypatch.setattr(G, "_record", fake_record)
    monkeypatch.setattr(G, "_get_llm_client", lambda: Client())
    monkeypatch.setattr(G, "resolve_llm_credentials", creds)
    out = [t async for t in G.stream_open_chat_llm(messages=[{"role": "user", "content": "hi"}], system_prompt="s", scope="voice")]
    assert "".join(out) == "Hello"
    assert sent["payload"]["stream_options"] == {"include_usage": True}
    assert recorded == [("voice", {"success": True, "usage": {"input": 900, "cached": 700, "output": 3}, "provider": "xai", "model": "grok-x"})]


async def test_anthropic_calls_ask_for_the_prompt_cache_on_every_kind_of_call(monkeypatch):
    payloads = []

    class Res:
        status_code = 200

        def json(self):
            return {"content": [{"type": "text", "text": "ok"}], "usage": {"input_tokens": 1, "output_tokens": 1}}

    class Client:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, url, headers=None, json=None):
            payloads.append(json)
            return Res()

    async def creds(**k):
        return {"provider": "anthropic", "api_key": "sk-ant-x", "base_url": None, "model": "claude-x"}

    monkeypatch.setattr(G.httpx, "AsyncClient", Client)
    monkeypatch.setattr(G, "_get_llm_client", lambda: Client())
    monkeypatch.setattr(G, "resolve_llm_credentials", creds)
    await G.call_open_chat_llm(messages=[{"role": "user", "content": "hi"}], system_prompt="rules")
    await G.call_open_chat_llm_with_tools(messages=[{"role": "user", "content": "hi"}], tools=[], system_prompt="rules")
    assert len(payloads) == 2
    for p in payloads:
        assert p["system"] == [{"type": "text", "text": "rules", "cache_control": {"type": "ephemeral"}}]


@pytest.mark.db
async def test_usage_is_stored_with_the_person_and_the_cached_part(db):
    from sqlalchemy import select

    from app.core.tenancy import actor_scope
    from app.models.models import AiUsage
    from app.services.ai_pricing import record_usage, usage_by_person

    with actor_scope("op_person_1"):
        await record_usage(db, plugin="leadgen", kind="llm", provider="xai", model="m-usage-test", input_tokens=1000, output_tokens=10,
                           cached_tokens=750)
    await db.commit()
    row = (await db.execute(select(AiUsage).where(AiUsage.model == "m-usage-test"))).scalars().first()
    assert row.operator_id == "op_person_1" and row.cached_input_tokens == 750
    rep = await usage_by_person(db, 7)
    mine = [x for x in rep["items"] if x["operatorId"] == "op_person_1"]
    assert mine and mine[0]["cachedInputTokens"] == 750 and mine[0]["inputTokens"] == 1000
