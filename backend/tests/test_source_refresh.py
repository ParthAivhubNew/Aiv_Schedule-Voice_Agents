"""Official registers are loaded again on a schedule, and a late one is flagged to staff (error 41)."""
from datetime import datetime, timedelta

import pytest
from sqlalchemy import select

from app.models.models import DataSource, DataSourceRun
from app.services import data_sources as DS

pytestmark = pytest.mark.db


def _source(sid, name):
    return DataSource(id=sid, name=name, kind="api", run_state="idle",
                      config={"bulk_index_url": "https://x.test/", "bulk_link_pattern": "x"} if False else {"bulk_url": "https://x.test/f.csv"})


async def _wire(monkeypatch):
    spawned, alerts = [], []
    monkeypatch.setattr(DS, "spawn", lambda coro: (spawned.append(coro.cr_frame.f_locals.get("run_id")), coro.close()))
    monkeypatch.setattr("app.services.data_source_connector.is_bulk", lambda s: True)

    async def alert(code, detail, **kw):
        alerts.append((code, detail))

    monkeypatch.setattr("app.services.ai_errors.alert_staff", alert)
    return spawned, alerts


async def test_a_source_past_its_schedule_is_loaded_again_and_a_fresh_one_is_left(db, monkeypatch):
    spawned, alerts = await _wire(monkeypatch)
    now = datetime.utcnow()
    db.add_all([_source("ds_food_hygiene", "Food Hygiene"), _source("ds_ico", "ICO"), _source("ds_charity_commission", "Charity Commission")])
    await db.flush()
    db.add_all([DataSourceRun(id="r1", source_id="ds_food_hygiene", status="done", finished_at=now - timedelta(days=8)),
                DataSourceRun(id="r2", source_id="ds_ico", status="done", finished_at=now - timedelta(days=2)),
                DataSourceRun(id="r3", source_id="ds_charity_commission", status="done", finished_at=now - timedelta(days=10))])
    await db.commit()
    got = await DS.refresh_due(db)
    assert got["started"] == ["Food Hygiene"] and got["late"] == []  # weekly: 8 days is due; 2 days is not; monthly: 10 days is not
    assert len(spawned) == 1 and alerts == []


async def test_a_load_a_restart_paused_is_carried_on_and_a_long_overdue_one_alerts_staff(db, monkeypatch):
    spawned, alerts = await _wire(monkeypatch)
    now = datetime.utcnow()
    db.add(_source("ds_ico", "ICO"))
    await db.flush()
    db.add(DataSourceRun(id="r9", source_id="ds_ico", status="paused", cursor={"bulk": True}, finished_at=None))
    await db.commit()
    got = await DS.refresh_due(db)  # never loaded at all: due, and late
    assert got["started"] == ["ICO"] and got["late"] == ["ICO"] and spawned == ["r9"]
    assert alerts and alerts[0][0] == "DS-02" and "ICO" in alerts[0][1]
    run = (await db.execute(select(DataSourceRun).where(DataSourceRun.id == "r9"))).scalars().first()
    assert run.status == "running"
