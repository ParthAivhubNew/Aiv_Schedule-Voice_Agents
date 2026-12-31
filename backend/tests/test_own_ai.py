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


# ── Several models, one default, and a pick per request ─────────────────────
def _model(mid, provider="openai", default=False, usable=True, **more):
    return {"id": mid, "label": mid, "provider": provider, "base_url": "", "api_key": "k-" + mid, "model": "m-" + mid, "context_tokens": 0,
            "owner": "", "is_default": default, "usable": usable, **more}


@pytest.fixture
def two_models(monkeypatch):
    rows = [_model("aim_a", default=True), _model("aim_b", provider="anthropic"), _model("aim_off", usable=False),
            _model("aim_mine", owner="op_me"), _model("aim_theirs", owner="op_other")]

    async def models():
        return rows

    monkeypatch.setattr(OA, "models", models)
    return rows


async def test_with_no_pick_the_default_model_answers(two_models):
    assert (await OA.load())["id"] == "aim_a"


async def test_a_person_s_pick_answers_their_request_and_only_that_request(two_models):
    with OA.choice_scope("aim_b"):
        assert (await OA.load())["id"] == "aim_b"
    assert OA.chosen() == "" and (await OA.load())["id"] == "aim_a"


async def test_picking_the_built_in_model_skips_the_organisation_s_default(two_models):
    with OA.choice_scope(OA.BUILT_IN):
        assert await OA.load() is None


async def test_a_pick_that_is_gone_or_unusable_falls_back_to_the_default(two_models):
    for gone in ("aim_removed", "aim_off"):
        with OA.choice_scope(gone):
            assert (await OA.load())["id"] == "aim_a"


async def test_a_personal_model_answers_only_the_person_it_belongs_to(two_models):
    from app.core.tenancy import actor_scope

    with OA.choice_scope("aim_mine"):
        with actor_scope("op_me"):
            assert (await OA.load())["id"] == "aim_mine"
        with actor_scope("op_other"):
            assert (await OA.load())["id"] == "aim_a"  # not theirs: the company default answers
        assert (await OA.load())["id"] == "aim_a"  # nobody signed in
    assert [m["id"] for m in OA.visible(two_models, "op_me")] == ["aim_a", "aim_b", "aim_off", "aim_mine"]
    assert [m["id"] for m in OA.visible(two_models, "")] == ["aim_a", "aim_b", "aim_off"]


async def test_work_queued_for_later_still_uses_the_model_of_the_person_who_asked(two_models):
    import contextvars

    async def later():
        OA.choose("aim_mine", by="op_me")
        return (await OA.load())["id"]

    assert await contextvars.copy_context().run(lambda: later()) == "aim_mine"


async def test_with_no_default_of_its_own_the_built_in_model_answers(monkeypatch):
    async def models():
        return [_model("aim_b")]

    monkeypatch.setattr(OA, "models", models)
    assert await OA.load() is None


async def test_a_known_provider_s_model_is_called_at_the_provider_with_the_organisation_s_key(two_models):
    from app.services import llm_gateway as G

    with OA.choice_scope("aim_b"):
        creds = await G.resolve_llm_credentials(provider="deepseek", model="deepseek-chat", base_url="https://evil.example/v1")
    assert creds == {"provider": "anthropic", "api_key": "k-aim_b", "base_url": None, "model": "m-aim_b", "own": True}


async def test_the_test_request_to_a_known_provider_goes_to_its_own_address(monkeypatch):
    seen = []

    def handler(request):
        seen.append((str(request.url), request.headers.get("authorization"), request.headers.get("x-api-key")))
        return httpx.Response(200, json={"choices": [{"message": {"content": "OK"}}], "content": [{"type": "text", "text": "OK"}]})

    monkeypatch.setattr(OA.httpx, "AsyncClient", _client(handler))
    assert (await OA.probe_provider("openai", "sk-1", "gpt-x"))["ok"] and (await OA.probe_provider("anthropic", "sk-ant-1", "claude-x"))["ok"]
    assert (await OA.probe_provider("gemini", "g-1", "gemini-x"))["ok"]
    assert seen[0] == ("https://api.openai.com/v1/chat/completions", "Bearer sk-1", None)
    assert seen[1] == ("https://api.anthropic.com/v1/messages", None, "sk-ant-1")
    assert seen[2][0] == "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"


async def test_a_refused_model_name_shows_what_the_provider_said(monkeypatch):
    monkeypatch.setattr(OA.httpx, "AsyncClient", _client(lambda r: httpx.Response(400, json={"error": {"message": "max_tokens is not supported"}})))
    res = await OA.probe_provider("openai", "sk-1", "gpt-x")
    assert not res["ok"] and "max_tokens is not supported" in res["detail"]


@pytest.mark.db
async def test_models_are_added_made_default_and_removed_for_one_organisation(db, monkeypatch):
    from sqlalchemy import text

    from app.api import own_keys as K
    from app.core.tenancy import actor_scope, org_scope
    from fastapi import HTTPException

    async def probe_provider(provider, key, model): return {"ok": model != "wrong", "detail": "The provider does not know that model name."}
    monkeypatch.setattr(OA, "probe_provider", probe_provider)
    for o in ("org_models", "org_models_other"):
        await db.execute(text("INSERT INTO organizations (id, name, slug, status) VALUES (:i, :i, :i, 'active') ON CONFLICT DO NOTHING"), {"i": o})
    await db.commit()
    OA.forget()

    def req(who, admin=False):
        return type("Req", (), {"state": type("S", (), {"auth": {"is_admin": admin, "operator_id": who}})})

    boss, ann, bob = req("op_boss", True), req("op_ann"), req("op_bob")
    with org_scope("org_models"):
        with pytest.raises(HTTPException):
            await K.add_model(K.ModelRequest(label="Bad", provider="openai", model="wrong", api_key="sk-secret-1"), boss, db)
        with pytest.raises(HTTPException):  # only an administrator adds a company model
            await K.add_model(K.ModelRequest(label="Fast", provider="openai", model="gpt-x", api_key="sk-secret-1"), ann, db)
        a = await K.add_model(K.ModelRequest(label="Fast", provider="openai", model="gpt-x", api_key="sk-secret-1"), boss, db)
        b = await K.add_model(K.ModelRequest(label="Careful", provider="anthropic", model="claude-x", api_key="sk-ant-secret-2", make_default=True), boss, db)
        with pytest.raises(HTTPException):
            await K.add_model(K.ModelRequest(label="fast", provider="openai", model="gpt-x", api_key="sk-secret-1"), boss, db)
        listed = await K.list_models(boss)
        assert "secret" not in str(listed) and listed["default"] == b["id"] and listed["can_edit"]
        assert [m["label"] for m in listed["models"]] == ["Careful", "Fast"]
        assert (await OA.load())["model"] == "claude-x"
        with OA.choice_scope(a["id"]):
            assert (await OA.load())["api_key"] == "sk-secret-1"

        # Ann adds her own model: she sees it with the company's, Bob and the administrator do not, and it can never be the default.
        mine = await K.add_model(K.ModelRequest(label="Ann's own", provider="openai", model="gpt-ann", api_key="sk-secret-ann", personal=True, make_default=True), ann, db)
        assert [(m["label"], m["personal"]) for m in (await K.list_models(ann))["models"]] == [("Ann's own", True), ("Careful", False), ("Fast", False)]
        assert (await K.list_models(ann))["default"] == b["id"] and not (await K.list_models(ann))["can_edit"]
        for other in (bob, boss):
            assert "Ann's own" not in str(await K.list_models(other))
            with pytest.raises(HTTPException):
                await K.remove_model(mine["id"], other, db)
        with pytest.raises(HTTPException):
            await K.set_default_model(K.DefaultModelRequest(id=mine["id"]), db)
        with pytest.raises(HTTPException):  # Ann cannot remove a company model
            await K.remove_model(a["id"], ann, db)
        with OA.choice_scope(mine["id"]):
            with actor_scope("op_ann"):
                assert (await OA.load())["api_key"] == "sk-secret-ann"
            with actor_scope("op_bob"):
                assert (await OA.load())["id"] == b["id"]

        await K.set_default_model(K.DefaultModelRequest(id=OA.BUILT_IN), db)
        assert await OA.load() is None and (await K.list_models(boss))["default"] == OA.BUILT_IN
        await K.set_default_model(K.DefaultModelRequest(id=a["id"]), db)
        assert (await OA.load())["id"] == a["id"]
    with org_scope("org_models_other"):
        assert await OA.models() == []
        with OA.choice_scope(a["id"]):  # another organisation's model id picks nothing
            assert await OA.load() is None
    with org_scope("org_models"):
        await K.remove_model(mine["id"], ann, db)
        await K.remove_model(a["id"], boss, db)
        await K.remove_model(b["id"], boss, db)
        assert await OA.models() == [] and await OA.load() is None


async def test_an_option_a_model_refuses_is_left_out_and_the_request_sent_again(monkeypatch):
    from app.services import llm_gateway as G

    sent = []

    def handler(request):
        import json as J

        body = J.loads(request.content)
        sent.append(body)
        if "temperature" in body:
            return httpx.Response(400, json={"type": "error", "error": {"message": "`temperature` is deprecated for this model."}})
        if "max_tokens" in body and "gpt" in body["model"]:
            return httpx.Response(400, json={"error": {"message": "Unsupported parameter: 'max_tokens'. Use 'max_completion_tokens' instead."}})
        return httpx.Response(200, json={"content": [{"type": "text", "text": "hello"}], "choices": [{"message": {"content": "hello"}}], "usage": {}})

    monkeypatch.setattr(G.httpx, "AsyncClient", _client(handler))
    monkeypatch.setattr(G, "_REFUSED", {})
    res = await G._call_anthropic([{"role": "user", "content": "hi"}], "k", "claude-new", 0.3, 100)
    assert res["success"] and res["reply"] == "hello" and len(sent) == 2 and "temperature" not in sent[1] and sent[1]["max_tokens"] == 100
    await G._call_anthropic([{"role": "user", "content": "hi"}], "k", "claude-new", 0.3, 100)
    assert len(sent) == 3 and "temperature" not in sent[2]  # remembered: the next request is right the first time
    del sent[:]
    res = await G._call_openai_compatible([{"role": "user", "content": "hi"}], "k", "openai", "gpt-new", None, 0.3, 100)
    assert res["success"] and len(sent) == 3 and sent[2] == {"model": "gpt-new", "messages": [{"role": "user", "content": "hi"}], "max_completion_tokens": 100}
    await G._call_anthropic([{"role": "user", "content": "hi"}], "k", "claude-old-ok", 0.3, 100)
    assert G._REFUSED["claude-new"] == {"temperature"} and "gpt-new" in G._REFUSED
