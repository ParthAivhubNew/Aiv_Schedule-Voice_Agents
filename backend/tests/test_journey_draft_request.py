"""Write it for me: the request reaches the writer with what the person typed, and a failure never shows them code."""
import ast
from collections import Counter
from pathlib import Path

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.api import journeys as A
from app.database import get_db


class _Db:
    async def commit(self):
        pass


def _client(monkeypatch, ai_draft):
    async def summary(db, camp, org):
        return camp

    monkeypatch.setattr(A, "current", lambda request: {"org_id": "org", "operator_id": "op"})
    monkeypatch.setattr(A.J, "ai_draft", ai_draft)
    monkeypatch.setattr(A.J, "summary", summary)
    app = FastAPI()
    app.include_router(A.router, prefix="/api")
    app.dependency_overrides[get_db] = lambda: _Db()
    return TestClient(app)


def test_what_the_person_typed_reaches_the_writer(monkeypatch):
    seen = {}

    async def ai_draft(db, ctx, **kw):
        seen.update(kw)
        return {"id": "j1"}

    r = _client(monkeypatch, ai_draft).post("/api/journeys/draft", json={"goal": "Introduce us to dentists", "channels": ["call"], "count": 3})
    assert r.status_code == 200 and r.json() == {"journey": {"id": "j1"}}
    assert seen["goal"] == "Introduce us to dentists" and seen["channels"] == ["call"] and seen["count"] == 3


def test_a_linkedin_task_draft_still_gets_its_page(monkeypatch):
    seen = {}

    async def draft_linkedin(db, ctx, task_id, page):
        seen.update(task=task_id, page=page)
        return {"text": "Hi"}

    client = _client(monkeypatch, None)
    monkeypatch.setattr(A.J, "draft_linkedin", draft_linkedin)
    assert client.post("/api/journeys/tasks/t1/draft", json={"page": {"name": "Jo"}}).status_code == 200
    assert seen == {"task": "t1", "page": {"name": "Jo"}}


@pytest.mark.parametrize("error, status, says", [
    (AttributeError("'X' object has no attribute 'goal'"), 503, "Try again in a minute"),
    (HTTPException(status_code=429, detail="You've reached today's limit for AI writing."), 429, "today's limit"),
])
def test_a_failure_is_said_in_plain_words(monkeypatch, error, status, says):
    async def ai_draft(db, ctx, **kw):
        raise error

    r = _client(monkeypatch, ai_draft).post("/api/journeys/draft", json={"goal": "x"})
    assert r.status_code == status and says in r.json()["detail"] and "attribute" not in r.json()["detail"]


def test_no_file_defines_the_same_class_twice():
    """Routes look a request's class up by name when the app starts, so a second class with that name silently replaces the first."""
    twice = {}
    for f in (Path(__file__).parents[1] / "app").rglob("*.py"):
        names = Counter(n.name for n in ast.parse(f.read_text(encoding="utf-8-sig")).body if isinstance(n, ast.ClassDef))
        if again := [k for k, v in names.items() if v > 1]:
            twice[f.name] = again
    assert twice == {}
