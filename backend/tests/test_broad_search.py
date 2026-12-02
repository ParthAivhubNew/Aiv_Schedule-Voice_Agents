"""Find Leads never fails for being broad: the first page always shows, with a warning, and the pages still work."""
import httpx
import pytest
from sqlalchemy import text

from app.main import app
from app.services import business_records as BR
from tests.conftest import make_user

CAFE = "56102 - Unlicensed restaurants and cafes"


def _row(number, name, born):
    return {"name": name, "registration_number": number, "sic_text": CAFE, "industry": CAFE, "region": "LEEDS", "postcode": "LS1 4AP",
            "status": "Active", "incorporation_date": born, "company_category": "Private Limited Company", "raw": {"CompanyNumber": number}}


@pytest.fixture(autouse=True)
def _fresh_caches():
    from app.api import lead_accounts

    lead_accounts._PAGE_CACHE.clear()
    BR._RANKING[0] = 0.0
    BR._TOTALS.clear()
    BR._SLOW_ORDERS.clear()
    yield
    BR._SLOW_ORDERS.clear()


async def _seed(db):
    await BR.bulk_upsert(db, source_id="ds_ch", rows=[
        _row("001", "Old Cafe Ltd", "01/01/1990"),
        _row("002", "Undated Cafe A Ltd", ""),
        _row("003", "New Cafe Ltd", "06/06/2024"),
        _row("004", "Undated Cafe B Ltd", ""),
        _row("005", "Mid Cafe Ltd", "02/02/2015"),
    ])
    await db.commit()


def _client(token):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", headers={"Authorization": f"Bearer {token}"})


async def _page(c, offset=0, limit=2, sort="newest"):
    r = await c.post("/api/leads/search", json={"filters": {"towns": ["Leeds"]}, "sort": sort, "limit": limit, "offset": offset})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.mark.db
async def test_newest_first_lists_every_dated_company_before_the_undated_ones_across_pages(db):
    await _seed(db)
    _, token = await make_user(db, "bs1", "Admin", org_id="org_acme")
    async with _client(token) as c:
        pages = [[x["name"] for x in (await _page(c, offset))["companies"]] for offset in (0, 2, 4, 6)]
    names = [n for p in pages for n in p]
    assert [len(p) for p in pages] == [2, 2, 1, 0]
    assert names[:3] == ["New Cafe Ltd", "Mid Cafe Ltd", "Old Cafe Ltd"]
    assert sorted(names[3:]) == ["Undated Cafe A Ltd", "Undated Cafe B Ltd"]  # after every dated one, each once (register order)


@pytest.mark.db
async def test_a_count_that_runs_out_of_time_still_shows_the_page_as_more_than_the_cap(db, monkeypatch):
    await _seed(db)

    async def slow_count(db_, where):
        await db_.execute(text("SELECT pg_sleep(2)"))
        return 0

    monkeypatch.setattr(BR, "COUNT_SECONDS", 1)
    monkeypatch.setattr(BR, "_capped_count", slow_count)
    _, token = await make_user(db, "bs2", "Admin", org_id="org_acme")
    async with _client(token) as c:
        out = await _page(c, limit=25, sort="best")
    assert len(out["companies"]) == 5 and out["total_capped"] is True and not out["slow_note"]
    assert out["total_pending"] is True  # "10,000+" is a stand-in: the screen takes the summary's real count when it comes


@pytest.mark.db
async def test_a_page_that_cant_be_sorted_in_time_shows_in_register_order_with_a_warning_and_pages_on(db, monkeypatch):
    await _seed(db)
    real = BR._newest_rows
    calls = []

    async def slow_newest(db_, *args):
        calls.append(1)
        await db_.execute(text("SELECT pg_sleep(2)"))
        return await real(db_, *args)

    monkeypatch.setattr(BR, "PAGE_SECONDS", 1)
    monkeypatch.setattr(BR, "_newest_rows", slow_newest)
    _, token = await make_user(db, "bs3", "Admin", org_id="org_acme")
    async with _client(token) as c:
        first = await _page(c, 0)
        second = await _page(c, 2)
        third = await _page(c, 4)
    assert "newest first" in first["slow_note"] and second["slow_note"] and first["sort_used"] == "register"
    names = [x["name"] for p in (first, second, third) for x in p["companies"]]
    assert sorted(names) == sorted(set(names)) and len(names) == 5  # every company once, in one order across the pages
    assert len(calls) == 1  # once newest-first ran out of time, the later pages go straight to register order


@pytest.mark.db
async def test_a_register_order_page_is_never_kept_as_the_answer_for_that_search(db, monkeypatch):
    await _seed(db)
    real = BR._newest_rows

    async def slow_newest(db_, *args):
        await db_.execute(text("SELECT pg_sleep(2)"))
        return await real(db_, *args)

    monkeypatch.setattr(BR, "PAGE_SECONDS", 1)
    monkeypatch.setattr(BR, "_newest_rows", slow_newest)
    _, token = await make_user(db, "bs4", "Admin", org_id="org_acme")
    async with _client(token) as c:
        assert (await _page(c, 0))["slow_note"]
        BR._SLOW_ORDERS.clear()
        monkeypatch.setattr(BR, "_newest_rows", real)  # the database has caught up: the order asked for comes back
        again = await _page(c, 0)
    assert not again["slow_note"] and [x["name"] for x in again["companies"]] == ["New Cafe Ltd", "Mid Cafe Ltd"]
