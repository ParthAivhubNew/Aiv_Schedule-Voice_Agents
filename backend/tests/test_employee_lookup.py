"""D-22: a company left out of a staff-number search for having no figure gets one from its latest filed accounts, in the background."""
import httpx
import pytest
from sqlalchemy import text

from app.services import business_records as BR
from app.services import employee_lookup as EL

pytestmark = pytest.mark.db
SMALL = {"postcode_prefixes": ["SL3"], "employees_max": 19}


def _accounts(n, end="2025-06-30"):
    return (f'<html><xbrli:context id="c"><xbrli:period><xbrli:endDate>{end}</xbrli:endDate></xbrli:period></xbrli:context>'
            f'<ix:nonFraction name="core:AverageNumberEmployeesDuringPeriod" contextRef="c">{n}</ix:nonFraction></html>')


@pytest.fixture
def registry(monkeypatch):
    """A fake Companies House: company -> its accounts newest first, None for a filing with no web page."""
    from app.services import data_source_connector as connector

    state = {"filed": {}, "calls": [], "status": None, "links": "https://frontend-doc-api.company-information.service.gov.uk"}

    def answer(request):
        state["calls"].append(str(request.url))
        if state["status"]:
            return httpx.Response(state["status"].pop(0) if len(state["status"]) > 1 else state["status"][0], headers={"Retry-After": "5"})
        parts = request.url.path.split("/")
        if request.url.host.startswith("document-api"):
            number, i = parts[2].split("-")
            page = state["filed"][number][int(i)]
            return httpx.Response(200, text=page) if page else httpx.Response(406)
        filed = state["filed"].get(parts[2])
        if filed is None:
            return httpx.Response(404)
        return httpx.Response(200, json={"items": [{"links": {"document_metadata": f"{state['links']}/document/{parts[2]}-{i}"}} for i in range(len(filed))]})

    monkeypatch.setattr(connector, "_client", lambda s: httpx.AsyncClient(transport=httpx.MockTransport(answer), base_url="https://registry.test"))
    monkeypatch.setattr(EL, "CALL_EVERY", 0.0)
    EL._QUEUE.clear()
    EL._WORKER[0] = None
    yield state
    EL._QUEUE.clear()


async def _load(db, *numbers, key="test-key"):
    from app.models.models import DataSource

    db.add(DataSource(id=EL.SOURCE_ID, name="Companies House", kind="api", base_url="https://registry.test", auth_type="api_key_basic", api_key=key))
    await BR.bulk_upsert(db, source_id=EL.SOURCE_ID, rows=[{"name": f"CO {n} LIMITED", "registration_number": n, "postcode": "SL3 8HA", "status": "Active"} for n in numbers])
    await db.commit()


async def _figures(db):
    await db.rollback()
    return dict((r[0], r[1]) for r in (await db.execute(text("SELECT registration_number, employees FROM business_records"))).all())


async def test_a_missing_figure_is_read_and_the_company_joins_the_list(db, registry):
    await _load(db, "05087115", "04781010", "00000009")
    registry["filed"] = {"05087115": [_accounts(17)], "04781010": [None, _accounts(2)]}
    assert await BR.search_filtered(db, SMALL, apply_policy=False, stats=False) and (await EL.queue_missing(db, SMALL))["count"] == 3
    await EL._WORKER[0]
    assert await _figures(db) == {"05087115": 17, "04781010": 2, "00000009": None}
    out = await BR.search_filtered(db, SMALL, apply_policy=False, stats=False)
    assert {r.registration_number for r in out["rows"]} == {"05087115", "04781010"}
    assert await EL.queue_missing(db, SMALL) == {}


async def test_only_a_staff_search_in_a_place_asks(db, registry):
    await _load(db, "05087115")
    for f in ({"employees_max": 19}, {"postcode_prefixes": ["SL3"]}, {**SMALL, "include_no_employees": True}, {**SMALL, "postcode_prefixes": ["LS1"]}):
        assert await EL.queue_missing(db, f) == {}
    assert registry["calls"] == []


async def test_nothing_is_asked_without_a_key(db, registry):
    await _load(db, "05087115", key="")
    assert await EL.queue_missing(db, SMALL) == {}


async def test_a_refused_key_stops_the_queue(db, registry):
    await _load(db, "05087115", "04781010")
    registry["status"] = [401]
    assert (await EL.queue_missing(db, SMALL))["count"] == 2
    await EL._WORKER[0]
    assert len(registry["calls"]) == 1 and not EL._QUEUE


async def test_slow_down_is_obeyed_and_the_company_is_tried_again(db, registry, monkeypatch):
    waits = []

    async def sleep(s):
        waits.append(s)
        registry["status"] = None if s == 5.0 else registry["status"]

    await _load(db, "05087115")
    registry["filed"] = {"05087115": [_accounts(17)]}
    registry["status"] = [429]
    monkeypatch.setattr(EL.asyncio, "sleep", sleep)
    assert (await EL.queue_missing(db, SMALL))["count"] == 1
    await EL._WORKER[0]
    assert 5.0 in waits and (await _figures(db))["05087115"] == 17


async def test_the_search_says_how_many_are_being_looked_up(client, db, registry):
    await _load(db, "05087115")
    registry["filed"] = {"05087115": [_accounts(17)]}
    first = (await client.post("/api/leads/search", json={"filters": SMALL})).json()
    assert first["staff_lookup"] == {"count": 1, "minutes": 1} and first["no_employee_figure"] == 1
    await EL._WORKER[0]
    again = (await client.post("/api/leads/search", json={"filters": SMALL})).json()
    assert [c["registration_number"] for c in again["companies"]] == ["05087115"] and not again["staff_lookup"]


async def _directors_run(db, share, status="running"):
    from app.models.models import DataSourceRun

    db.add(DataSourceRun(id="dsr_test", source_id=EL.SOURCE_ID, status=status, cursor={"people": True, "share": share}))
    await db.commit()


@pytest.mark.parametrize("share,status,pace", [(75, "running", 4.0), (90, "running", 10.0), (95, "running", None), (100, "running", None), (100, "paused", 1.25)])
async def test_a_directors_run_on_the_same_key_comes_first(db, registry, monkeypatch, share, status, pace):
    monkeypatch.setattr(EL, "CALL_EVERY", 1.25)
    await _load(db, "05087115")
    await _directors_run(db, share, status)
    assert await EL._pace(EL.SOURCE_ID) == pytest.approx(pace) if pace else await EL._pace(EL.SOURCE_ID) is None
    if pace is None:
        assert await EL.queue_missing(db, SMALL) == {} and registry["calls"] == []


async def test_no_link_at_all_is_tried_again_the_next_day(db, registry, monkeypatch):
    import re

    monkeypatch.setattr(EL, "_DOC_ID", re.compile("nothing matches this"))
    await _load(db, "05087115")
    registry["filed"] = {"05087115": [_accounts(17)]}
    await EL.start(["05087115"], await EL._source())
    await EL._WORKER[0]
    await db.rollback()
    assert (await db.execute(text("SELECT outcome FROM employee_lookups"))).scalar() == "failed"


async def test_the_script_reads_chosen_companies_now(db, registry, capsys):
    from scripts.lookup_staff_figures import main

    await _load(db, "05087115", "00000009")
    registry["filed"] = {"05087115": [_accounts(17)]}
    assert await main(["05087115", "00000009"]) == 0
    out = capsys.readouterr().out
    assert "05087115: 17 staff" in out and "00000009: no readable figure" in out and (await _figures(db))["05087115"] == 17
