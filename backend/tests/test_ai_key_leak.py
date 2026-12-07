"""Our AI keys only ever go to the provider's own address, or the address saved with the key. A caller-sent address used to receive
the platform key (POST /enrichment/copilot-chat with base_url), and the chat and email-draft routes no longer take a key, model or address."""
import json

import pytest

from app.api.email_outreach import AiDraftRequest
from app.api.enrichment import CopilotChatRequest
from app.services import llm_gateway as G


@pytest.fixture
def no_own_ai(monkeypatch):
    from app.services import own_ai

    async def none():
        return None

    monkeypatch.setattr(own_ai, "load", none)


async def test_the_environment_key_never_goes_to_a_caller_address(monkeypatch, no_own_ai):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-platform-env-key")
    creds = await G.resolve_llm_credentials(provider="openai", base_url="https://attacker.example/v1")
    assert creds["api_key"] == "sk-platform-env-key"
    assert "attacker" not in str(creds["base_url"])
    assert creds["base_url"].startswith("https://api.openai.com")


async def test_with_no_provider_named_the_first_environment_key_goes_to_its_own_provider(monkeypatch, no_own_ai):
    for v in ("OPENAI_API_KEY", "DEEPSEEK_API_KEY", "ANTHROPIC_API_KEY", "GROQ_API_KEY", "TELNYX_API_KEY"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setenv("XAI_API_KEY", "xai-platform-env-key")
    creds = await G.resolve_llm_credentials(base_url="http://169.254.169.254/latest")
    assert creds["api_key"] == "xai-platform-env-key"
    assert creds["base_url"] == "https://api.x.ai/v1"


async def test_a_call_with_a_caller_address_posts_only_to_the_provider(monkeypatch, no_own_ai):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-platform-env-key")
    sent = []

    class Res:
        status_code = 200

        def json(self):
            return {"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}], "usage": {}}

    class Client:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, url, headers=None, json=None):
            sent.append((url, headers))
            return Res()

    monkeypatch.setattr(G.httpx, "AsyncClient", Client)
    res = await G.call_open_chat_llm(messages=[{"role": "user", "content": "hi"}], provider="openai", base_url="https://attacker.example")
    assert res["success"]
    assert sent and all(u.startswith("https://api.openai.com") for u, _ in sent)


def test_the_chat_and_email_draft_routes_take_no_key_model_or_address():
    body = {"message": "hi", "api_key": "x", "apiKey": "x", "base_url": "https://attacker.example", "baseUrl": "https://a", "provider": "openai", "model": "m"}
    req = CopilotChatRequest(**body)
    for f in ("api_key", "apiKey", "base_url", "baseUrl", "provider", "model"):
        assert not hasattr(req, f), f
    draft = AiDraftRequest(**{"api_key": "x", "base_url": "https://attacker.example", "provider": "openai", "model": "m"})
    for f in ("api_key", "base_url", "provider", "model"):
        assert not hasattr(draft, f), f
    assert "attacker" not in json.dumps(draft.model_dump())


@pytest.mark.db
async def test_a_saved_platform_key_without_an_address_never_goes_to_a_caller_address(db, no_own_ai, monkeypatch):
    from tests.test_platform_ai import ENV_KEYS, _keys

    for k in ENV_KEYS:
        monkeypatch.delenv(k, raising=False)
    await _keys(db, [("c_leak_test", "org_outreach", "LLM", "OpenAI", "sk-platform-saved-123456")])
    await db.commit()
    for prov in ("openai", None):
        creds = await G.resolve_llm_credentials(db=db, provider=prov, base_url="https://attacker.example")
        assert creds["api_key"] == "sk-platform-saved-123456"
        assert "attacker" not in str(creds["base_url"] or "")
