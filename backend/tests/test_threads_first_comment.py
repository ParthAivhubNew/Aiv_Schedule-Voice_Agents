"""The first comment on Threads: Threads can take a few seconds to find what was only just made (no network)."""
import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest

from app.services import social_publisher as P

NOT_FOUND = {"error": {"message": "The requested resource does not exist", "code": 24, "error_subcode": 4279009}}
ACCOUNT = SimpleNamespace(platform="threads", account_id="u1", access_token="t")


@pytest.fixture
def threads(monkeypatch):
    """A pretend Threads: state["publish"] is the queue of answers to threads_publish; everything else works."""
    state = {"publish": [], "ready_after": 0, "calls": []}

    def answer(request):
        path = request.url.path.rsplit("/", 1)[-1]
        state["calls"].append(path)
        if request.method == "GET":
            fields = request.url.params.get("fields", "")
            if "status_code" in fields:
                return httpx.Response(400, json={"error": {"message": "nonexisting field (status_code)"}})
            if "status" in fields:
                state["ready_after"] -= 1
                return httpx.Response(200, json={"status": "IN_PROGRESS" if state["ready_after"] >= 0 else "FINISHED"})
            return httpx.Response(200, json={"permalink": "https://www.threads.com/p/1"})
        if path == "threads_publish":
            code, body = state["publish"].pop(0) if state["publish"] else (200, {"id": "live"})
            return httpx.Response(code, content=json.dumps(body))
        return httpx.Response(200, json={"id": "container"})

    real = httpx.AsyncClient
    monkeypatch.setattr(P.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(answer)))
    slept = []

    async def no_sleep(seconds):
        slept.append(seconds)

    monkeypatch.setattr(asyncio, "sleep", no_sleep)
    state["slept"] = slept
    return state


async def test_the_reply_is_tried_again_until_threads_finds_the_post(threads):
    threads["publish"] = [(400, NOT_FOUND), (400, NOT_FOUND)]
    assert await P._post_first_comment(ACCOUNT, "t", "threads", {"id": "p1"}, "Hello") == {"ok": True}
    assert threads["calls"].count("threads_publish") == 3


async def test_another_refusal_is_reported_at_once(threads):
    threads["publish"] = [(400, {"error": {"message": "No permission", "code": 10}})]
    out = await P._post_first_comment(ACCOUNT, "t", "threads", {"id": "p1"}, "Hello")
    assert not out["ok"] and "No permission" in out["error"] and threads["calls"].count("threads_publish") == 1


async def test_a_post_waits_until_its_container_is_ready(threads):
    threads["ready_after"] = 3
    out = await P._publish_threads(ACCOUNT, "t", "Hello", [{"kind": "image", "url": "https://x.test/a.jpg"}])
    assert out["ok"] and len(threads["slept"]) == 3 and threads["calls"].index("threads_publish") > 3
