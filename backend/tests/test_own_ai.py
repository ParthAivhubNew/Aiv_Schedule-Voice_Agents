"""The organisation's own AI model: the address is checked before this server will call it, one test request is sent, and a saved model answers
that organisation's AI calls (a key and a model name are optional)."""
import httpx
import pytest

from app.services import own_ai as OA


@pytest.mark.parametrize("address,word", [
    ("http://example.com/v1", "https"), ("https://localhost/v1", "private"), ("https://127.0.0.1/v1", "private"), ("https://10.0.0.5/v1", "private"),
    ("https://192.168.1.9/v1", "private"), ("https://169.254.169.254/latest", "private"), ("https://[::1]/v1", "private"), ("https://host.docker.internal/v1", "private"),
    ("https://box.internal/v1", "private"), ("https://user:pw@example.com/v1", "login"), ("https://", "valid"),
])
async def test_an_address_that_could_reach_our_own_network_is_refused(address, word):
    assert word in await OA.address_problem(address)


async def test_a_public_address_is_allowed():
    assert await OA.address_problem("https://8.8.8.8/v1") == ""


def test_the_address_may_be_pasted_with_or_without_the_chat_path():
    assert OA.chat_url("https://h.example/v1/") == "https://h.example/v1/chat/completions"
    assert OA.chat_url("https://h.example/v1/chat/completions") == "https://h.example/v1/chat/completions"


def test_tokens_per_request_must_be_a_sensible_number():
    assert OA.context_problem(32000) == "" and "number" in OA.context_problem("") and "between" in OA.context_problem(10)


def test_the_answer_is_limited_to_half_the_stated_context():
    assert OA.cap(8000, {"context_tokens": 4096}) == 2048
    assert OA.cap(300, {"context_tokens": 4096}) == 300
    assert OA.cap(8000, {}) == 8000


def _client(handler):
    real = httpx.AsyncClient
    return lambda **kw: real(transport=httpx.MockTransport(handler), **{k: v for k, v in kw.items() if k != "transport"})


async def test_the_test_request_sends_no_key_and_no_model_when_none_were_given(monkeypatch):
    seen = {}

    def handler(request):
        seen["auth"] = request.headers.get("authorization")
        seen["body"] = request.content.decode()
        seen["url"] = str(request.url)
        return httpx.Response(200, json={"choices": [{"message": {"content": "OK"}}]})

    monkeypatch.setattr(OA.httpx, "AsyncClient", _client(handler))
    res = await OA.probe("https://h.example/v1", "", "")
    assert res["ok"] and seen["auth"] is None and '"model"' not in seen["body"] and seen["url"] == "https://h.example/v1/chat/completions"
    res = await OA.probe("https://h.example/v1", "k123", "my-model")
    assert res["ok"] and seen["auth"] == "Bearer k123" and '"model":"my-model"' in seen["body"].replace(" ", "")


@pytest.mark.parametrize("status,word", [(401, "key"), (404, "/v1"), (500, "500"), (302, "redirect")])
async def test_a_failing_answer_says_what_to_check(monkeypatch, status, word):
    monkeypatch.setattr(OA.httpx, "AsyncClient", _client(lambda r: httpx.Response(status, json={})))
    res = await OA.probe("https://h.example/v1", "k", "")
    assert not res["ok"] and word in res["detail"]


async def test_an_answer_that_is_not_openai_style_is_not_accepted(monkeypatch):
    monkeypatch.setattr(OA.httpx, "AsyncClient", _client(lambda r: httpx.Response(200, json={"text": "hi"})))
    res = await OA.probe("https://h.example/v1", "", "")
    assert not res["ok"] and "OpenAI" in res["detail"]


@pytest.mark.db
async def test_a_saved_model_answers_that_organisations_calls_and_not_another_s(db, monkeypatch):
    from sqlalchemy import text

    from app.api import own_keys as K
    from app.core.tenancy import org_scope
    from app.services import llm_gateway as G

    async def fine(address): return ""
    async def probe(address, key="", model=""): return {"ok": True, "detail": "It answered."}
    monkeypatch.setattr(OA, "address_problem", fine)
    monkeypatch.setattr(OA, "probe", probe)
    for o in ("org_ownai", "org_other"):
        await db.execute(text("INSERT INTO organizations (id, name, slug, status) VALUES (:i, :i, :i, 'active') ON CONFLICT DO NOTHING"), {"i": o})
    await db.commit()
    OA.forget()
    with org_scope("org_ownai"):
        out = await K.save_own_ai(K.OwnAiRequest(base_url="https://h.example/v1/chat/completions", model="", api_key="", context_tokens=8000), db)
        assert out["success"]
        status = await K.status(db)
        assert status["ai"] == {"connected": True, "base_url": "https://h.example/v1", "model": "", "context_tokens": 8000, "has_key": False}
        creds = await G.resolve_llm_credentials(db=db, provider="deepseek", model="gpt-4o-mini")
    assert creds["base_url"] == "https://h.example/v1" and creds["model"] == "default" and creds["api_key"] == "" and creds["context_tokens"] == 8000
    with org_scope("org_other"):
        assert await OA.load() is None  # another organisation never sees it
    with org_scope("org_ownai"):
        assert (await K.remove_own_ai(db))["success"] and await OA.load() is None
