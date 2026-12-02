"""Find Leads' opening list is never lost to a restart and never keeps the screen waiting on Best fit (2026-12-02: right after a restart
the Best fit list took 50-71 s, longer than the browser waits, and "Opening the register" span and failed)."""
import time

import pytest

from app.api import lead_accounts as LA
from app.services import page_store


@pytest.fixture(autouse=True)
def _clean():
    LA._PAGE_CACHE.clear()
    LA._OPENING_BG.clear()
    yield
    LA._PAGE_CACHE.clear()


def _fake_store(monkeypatch):
    kept = {}

    async def get(key):
        return kept.get(key)

    async def put(key, answer, ttl):
        kept[key] = (0.0, answer)

    monkeypatch.setattr(page_store, "get", get)
    monkeypatch.setattr(page_store, "put", put)
    return kept


async def test_without_redis_the_store_answers_at_once_and_backs_off(monkeypatch):
    from app.config import settings

    monkeypatch.setattr(page_store, "_client", None)
    monkeypatch.setattr(page_store, "_down_until", 0.0)
    monkeypatch.setattr(settings, "REDIS_URL", "redis://127.0.0.1:1/0")  # nothing listens there
    started = time.monotonic()
    assert await page_store.get("k") is None
    await page_store.put("k", {"companies": []}, 60)
    assert time.monotonic() - started < 3
    assert page_store._redis() is None  # left alone for a minute, so a missing Redis never slows a search


async def test_opening_lists_are_kept_in_redis_and_come_back_after_a_restart(monkeypatch):
    kept = _fake_store(monkeypatch)
    await LA._keep("opening", {"companies": [{"id": "a"}]}, LA._BROWSE_TTL)
    await LA._keep("typed", {"companies": [{"id": "b"}]}, LA._PAGE_TTL)
    assert set(kept) == {"opening"}  # only the slow opening lists go to Redis

    LA._PAGE_CACHE.clear()  # a restart empties the server's memory
    hit = await LA._kept("opening")
    assert hit and hit[1]["companies"] == [{"id": "a"}] and hit[2] == LA._BROWSE_TTL
    assert "opening" in LA._PAGE_CACHE  # put back in memory: the next one doesn't ask Redis
    assert await LA._kept("typed") is None
    kept["lapsed"] = (LA._BROWSE_TTL + 1, {"companies": []})
    assert await LA._kept("lapsed") is None


@pytest.mark.db
async def test_best_fit_that_is_not_ready_answers_with_best_match_and_is_worked_out_behind(db, monkeypatch):
    from app.services import business_records as BR
    from app.services import icp as ICP
    from app.services import tenant_policy as TP

    _fake_store(monkeypatch)
    ctx = object()

    async def context(_db):
        return ctx

    monkeypatch.setattr(ICP, "context", context)
    monkeypatch.setattr(LA, "_fit_key", lambda c: "icp-1")
    asked = []

    async def search(body, _db, refresh=False):
        asked.append(body.sort)
        return {"companies": [{"id": "x"}], "total": 1, "chips": []}

    monkeypatch.setattr(LA, "_search_companies", search)
    behind = []
    monkeypatch.setattr(LA, "_finish_opening_in_background", lambda body: behind.append(body.sort))

    body = LA.SearchIn(filters={}, sort="fit", limit=25, offset=0)
    out = await LA.search_companies(body, db)
    assert out["fit_pending"] is True and out["fit_pending_note"] == LA.FIT_PENDING_NOTE
    assert asked == ["best"] and behind == ["fit"]  # best match now, Best fit worked out in the background

    # Once Best fit is kept, it is served as usual.
    filters, default_on = BR.with_default_browse({})
    key = LA._key_for(BR.normalize_filters(filters), body, default_on, await TP.effective(db), ctx)
    await LA._keep(key, {"companies": []}, LA._BROWSE_TTL)
    asked.clear()
    out = await LA.search_companies(LA.SearchIn(filters={}, sort="fit", limit=25, offset=0), db)
    assert "fit_pending" not in out and asked == ["fit"]

    # Another page, or a search with filters, is never swapped for best match.
    asked.clear()
    await LA.search_companies(LA.SearchIn(filters={}, sort="fit", limit=25, offset=25), db)
    assert asked == ["fit"]
