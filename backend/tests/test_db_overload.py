"""2026-12-02: paging Find Leads became slow and the server failed to start once. Ten big list reads ran side by side on the database,
three copies of the Companies House feed's company list were read at once, later pages started two-minute background reads, and the
start-up re-ran exclusive-lock DDL on every table and deadlocked with searches still running."""
import asyncio

import pytest
from fastapi import HTTPException

from app.api import lead_accounts as LA


@pytest.mark.db
async def test_a_repeat_start_up_takes_no_exclusive_locks(db):
    from sqlalchemy import event

    from app.core.tenancy import ensure_tenancy
    from app.database import engine

    seen = []

    def record(conn, cursor, statement, params, context, many):
        seen.append(" ".join(statement.split()[:2]).upper())

    event.listen(engine.sync_engine, "before_cursor_execute", record)
    try:
        async with engine.begin() as conn:
            await ensure_tenancy(conn)  # the schema fixture already ran it once: nothing is missing now
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", record)
    locking = [s for s in seen if s.split()[0] in ("ALTER", "DROP") or s in ("CREATE POLICY", "CREATE INDEX", "CREATE UNIQUE", "CREATE TRIGGER")]
    assert locking == [], locking


async def test_the_feeds_read_the_company_list_once_when_they_ask_together(monkeypatch):
    from app.services import registry_feeds as RF

    loads = []

    async def load():
        loads.append(1)
        await asyncio.sleep(0.05)
        RF._KNOWN["00000001"] = ("Acme", "Active", "BN1 1AA")
        RF._known_at = __import__("time").time()
        return RF._KNOWN

    RF._KNOWN.clear()
    monkeypatch.setattr(RF, "_known_at", 0.0)
    monkeypatch.setattr(RF, "_load_known", load)
    answers = await asyncio.gather(*(RF.known_companies() for _ in range(3)))
    assert len(loads) == 1 and all("00000001" in a for a in answers)
    RF._KNOWN.clear()


@pytest.mark.db
async def test_a_slow_later_page_does_not_start_a_background_read(db, monkeypatch):
    async def slow(body, _db, refresh=False):
        raise HTTPException(status_code=504, detail="too broad")

    started = []
    monkeypatch.setattr(LA, "_search_companies", slow)
    monkeypatch.setattr(LA, "_finish_opening_in_background", lambda body: started.append(body.offset))
    with pytest.raises(HTTPException) as err:
        await LA.search_companies(LA.SearchIn(filters={}, sort="best", limit=25, offset=50), db)
    assert err.value.status_code == 503 and "taking too long" in err.value.detail and started == []
    with pytest.raises(HTTPException) as err:
        await LA.search_companies(LA.SearchIn(filters={}, sort="best", limit=25, offset=0), db)
    assert err.value.status_code == 503 and started == [0]  # only the first page is finished behind the scenes


def test_big_list_reads_wait_their_turn():
    assert LA._HEAVY._value == 3 and LA._BACKGROUND._value == 1
    source = open(LA.__file__).read()
    assert "async with _HEAVY:" in source
    assert source.count("async with _BACKGROUND") == 3  # the shared warm-up, each person's warm-up, a list finished in the background


@pytest.mark.db
async def test_a_start_up_column_is_only_added_when_it_is_missing(db):
    from sqlalchemy import event, text

    from app.core.schema_guard import add_column
    from app.database import engine

    seen = []

    def record(conn, cursor, statement, params, context, many):
        seen.append(statement)

    async with engine.begin() as conn:
        await conn.execute(text("CREATE TABLE IF NOT EXISTS zz_guard (id VARCHAR PRIMARY KEY)"))
    event.listen(engine.sync_engine, "before_cursor_execute", record)
    try:
        async with engine.begin() as conn:
            await add_column(conn, "ALTER TABLE zz_guard ADD COLUMN IF NOT EXISTS note TEXT;")
            await add_column(conn, "ALTER TABLE zz_guard ADD COLUMN IF NOT EXISTS note TEXT;")
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", record)
        async with engine.begin() as conn:
            await conn.execute(text("DROP TABLE IF EXISTS zz_guard"))
    assert sum(1 for s in seen if s.lstrip().upper().startswith("ALTER")) == 1  # added once; the second time only looked
