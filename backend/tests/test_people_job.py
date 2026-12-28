"""The people job: reading each company's directors from the registry in the background, under its rate limit, without ever recording a
failed call as "this company has no officers"."""
import asyncio
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy.future import select

from app.models.models import BusinessRecord, DataSource, DataSourceRun
from app.services import data_source_connector as connector
from app.services import data_sources as DS

CFG = {"officers_endpoint": "/company/{id}/officers?items_per_page=100", "officers_items_path": "items",
       "officers_field_map": {"name": "name", "role": "officer_role", "nationality": "nationality"},
       "psc_endpoint": "/company/{id}/persons-with-significant-control", "psc_items_path": "items",
       "psc_field_map": {"name": "name", "nature_of_control": "natures_of_control"}}


def test_the_job_leaves_room_for_the_app():
    assert DS.people_interval(75) == pytest.approx(0.6667, rel=1e-3)  # 450 calls in 5 minutes, not 600
    assert DS.people_interval(500) == DS.people_interval(90) and DS.people_interval(1) == DS.people_interval(10)  # never past 90%, never under 10%


def test_the_estimate_counts_two_calls_a_company_when_owners_are_read_too():
    assert DS.people_days(500_000, 75, False) == pytest.approx(500_000 / 129_600, rel=1e-3)
    assert DS.people_days(500_000, 75, True) == pytest.approx(2 * DS.people_days(500_000, 75, False))


def _source(key="k"):
    return SimpleNamespace(base_url="https://api.test", auth_type="api_key_basic", api_key=key, config=CFG, name="Companies House")


def _answer(monkeypatch, handler):
    monkeypatch.setattr(connector, "_client", lambda source: httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="https://api.test"))


async def test_officers_are_mapped_and_a_company_the_register_has_none_for_is_empty(monkeypatch):
    def handler(request):
        if "00000404" in request.url.path:
            return httpx.Response(404)
        return httpx.Response(200, json={"items": [{"name": "MURPHY, Ken", "officer_role": "director", "nationality": "Irish"}]})

    _answer(monkeypatch, handler)
    got = await connector.fetch_people(_source(), "00445790")
    assert got["officers"] == [{"name": "MURPHY, Ken", "role": "director", "nationality": "Irish"}]
    assert got["docs"]["officers"]["json"]["items"][0]["officer_role"] == "director"  # the full reply is kept too
    none = await connector.fetch_people(_source(), "00000404")
    assert none["officers"] == [] and none["docs"] == {"officers": {"status": 404, "json": None}}


async def test_owners_are_read_only_when_asked(monkeypatch):
    seen = []

    def handler(request):
        seen.append(request.url.path)
        return httpx.Response(200, json={"items": [{"name": "Jo", "natures_of_control": ["ownership-of-shares-25-to-50-percent"]}]})

    _answer(monkeypatch, handler)
    await connector.fetch_people(_source(), "00445790")
    assert len(seen) == 1
    got = await connector.fetch_people(_source(), "00445790", owners=True)
    assert len(seen) == 3 and got["significant_control"][0]["nature_of_control"] == "ownership-of-shares-25-to-50-percent"


async def test_a_busy_registry_a_refused_key_and_an_outage_are_errors_not_empty_answers(monkeypatch):
    _answer(monkeypatch, lambda r: httpx.Response(429, headers={"Retry-After": "30"}))
    with pytest.raises(connector.RateLimited) as busy:
        await connector.fetch_people(_source(), "00445790")
    assert busy.value.wait == 30
    _answer(monkeypatch, lambda r: httpx.Response(401))
    with pytest.raises(connector.KeyRejected):
        await connector.fetch_people(_source(), "00445790")
    _answer(monkeypatch, lambda r: httpx.Response(503))
    with pytest.raises(connector.ConnectorError):
        await connector.fetch_people(_source(), "00445790")
    with pytest.raises(connector.KeyRejected):
        await connector.fetch_people(_source(key=""), "00445790")


# ── the loop, on a real database ─────────────────────────────────────────────────────────────────────
def _company(number, name, rank, status="Active", tier="verified_registry"):
    return BusinessRecord(id=f"br_{number}", identity_hash=f"h_{number}", name=name, registration_number=number, status=status,
                          confidence_tier=tier, rank_score=rank)


async def _setup(db, companies):
    db.add(DataSource(id="ds_companies_house", name="Companies House (UK)", kind="api", base_url="https://api.test", auth_type="api_key_basic",
                      api_key="k", config=CFG, run_state="idle", status="active"))
    for c in companies:
        db.add(c)
    await db.commit()


async def _start(db, **kw):
    source = (await db.execute(select(DataSource).where(DataSource.id == "ds_companies_house"))).scalars().first()
    run = await DS.start_people_run(db, source, **kw)
    await db.commit()
    return run.id


@pytest.mark.db
async def test_the_job_reads_best_ranked_first_and_skips_what_it_should(db, monkeypatch):
    await _setup(db, [_company("00000001", "Low", 10), _company("00000002", "High", 900), _company("00000003", "Mid", 500),
                      _company("00000004", "Closed Ltd", 999, status="Dissolved"), _company("CC-100200", "A Charity", 998),
                      _company("00000005", "Broken", 700), _company("00000006", "Nobody", 600)])
    order = []

    async def fake(source, number, **kw):
        order.append(number)
        if number == "00000005":
            raise connector.ConnectorError("503 from the registry")
        return {"officers": [] if number == "00000006" else [{"name": f"A, {number}", "role": "director"}]}

    monkeypatch.setattr(connector, "fetch_people", fake)
    monkeypatch.setattr(DS, "people_interval", lambda share: 0)
    run_id = await _start(db, limit=100)
    await DS.run_people(run_id)

    assert list(dict.fromkeys(order)) == ["00000002", "00000005", "00000006", "00000003", "00000001"]  # best first; no dissolved company, no charity number
    assert order.count("00000005") == 2  # transient ConnectorError is retried once
    db.expire_all()
    rows = {r.registration_number: r for r in (await db.execute(select(BusinessRecord))).scalars().all()}
    assert rows["00000002"].officers == [{"name": "A, 00000002", "role": "director", "v": 2}] and rows["00000002"].people_checked_at
    assert rows["00000006"].officers == [] and rows["00000006"].people_checked_at  # had none: read, so not asked again
    assert rows["00000005"].people_checked_at is None and rows["00000005"].officers is None  # a failed call is not "no officers"
    assert rows["00000004"].people_checked_at is None and rows["CC-100200"].people_checked_at is None
    run = (await db.execute(select(DataSourceRun).where(DataSourceRun.id == run_id))).scalars().first()
    assert run.status == "done" and (run.records_found, run.records_new, run.records_updated) == (4, 3, 1) and run.cursor["failed"] == 1


@pytest.mark.db
async def test_the_job_stops_at_the_number_asked_for_and_picks_up_where_it_left_off(db, monkeypatch):
    await _setup(db, [_company(f"0000000{i}", f"Co {i}", 100 - i) for i in range(1, 6)])
    seen = []

    async def fake(source, number, **kw):
        seen.append(number)
        return {"officers": [{"name": "A, B", "role": "director"}]}

    monkeypatch.setattr(connector, "fetch_people", fake)
    monkeypatch.setattr(DS, "people_interval", lambda share: 0)
    await DS.run_people(await _start(db, limit=2))
    assert seen == ["00000001", "00000002"]
    await DS.run_people(await _start(db, limit=2))
    assert seen == ["00000001", "00000002", "00000003", "00000004"]  # the next run starts at the next unread company


@pytest.mark.db
async def test_a_busy_registry_makes_the_job_wait_and_then_carry_on(db, monkeypatch):
    await _setup(db, [_company("00000001", "One", 50), _company("00000002", "Two", 40)])
    calls = {"n": 0}
    waited = []

    async def fake(source, number, **kw):
        calls["n"] += 1
        if calls["n"] == 1:
            raise connector.RateLimited(7)
        return {"officers": [{"name": "A, B", "role": "director"}]}

    real_sleep = asyncio.sleep

    async def sleep(seconds):
        waited.append(seconds)
        await real_sleep(0)

    monkeypatch.setattr(connector, "fetch_people", fake)
    monkeypatch.setattr(DS, "people_interval", lambda share: 0)
    monkeypatch.setattr(DS.asyncio, "sleep", sleep)
    run_id = await _start(db, limit=10)
    await DS.run_people(run_id)
    assert 7 in waited
    db.expire_all()
    run = (await db.execute(select(DataSourceRun).where(DataSourceRun.id == run_id))).scalars().first()
    assert run.status == "done" and run.records_found == 2  # the company that hit the limit was read after the wait, not lost


@pytest.mark.db
async def test_a_refused_key_ends_the_run_with_the_reason(db, monkeypatch):
    await _setup(db, [_company("00000001", "One", 50)])

    async def fake(source, number, **kw):
        raise connector.KeyRejected("401: the API key was rejected")

    monkeypatch.setattr(connector, "fetch_people", fake)
    monkeypatch.setattr(DS, "people_interval", lambda share: 0)
    run_id = await _start(db, limit=10)
    await DS.run_people(run_id)
    db.expire_all()
    run = (await db.execute(select(DataSourceRun).where(DataSourceRun.id == run_id))).scalars().first()
    source = (await db.execute(select(DataSource).where(DataSource.id == "ds_companies_house"))).scalars().first()
    assert run.status == "error" and "rejected" in run.error_message and source.run_state == "error"


@pytest.mark.db
async def test_a_stopped_run_does_not_read_any_more(db, monkeypatch):
    await _setup(db, [_company("00000001", "One", 50)])
    monkeypatch.setattr(connector, "fetch_people", lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not be called")))
    run_id = await _start(db, limit=10)
    source = (await db.execute(select(DataSource).where(DataSource.id == "ds_companies_house"))).scalars().first()
    await DS.stop_run(db, source)
    await db.commit()
    await DS.run_people(run_id)


@pytest.mark.db
async def test_the_job_will_not_start_without_a_key_a_sensible_size_or_while_another_run_is_active(db):
    await _setup(db, [_company("00000001", "One", 50)])
    source = (await db.execute(select(DataSource).where(DataSource.id == "ds_companies_house"))).scalars().first()
    with pytest.raises(ValueError, match="from 1 to"):
        await DS.start_people_run(db, source, limit=0)
    await DS.start_people_run(db, source, limit=5)
    await db.commit()
    with pytest.raises(ValueError, match="already"):
        await DS.start_people_run(db, source, limit=5)
    source.api_key = ""
    with pytest.raises(ValueError, match="API key"):
        await DS.start_people_run(db, source, limit=5)


@pytest.mark.db
async def test_the_admin_screen_reports_how_many_are_read_and_how_many_are_waiting(db, staff):
    await _setup(db, [_company("00000001", "Read", 50), _company("00000002", "Waiting", 40), _company("00000003", "Also waiting", 30)])
    biz = (await db.execute(select(BusinessRecord).where(BusinessRecord.registration_number == "00000001"))).scalars().first()
    from datetime import datetime

    biz.people_checked_at, biz.officers = datetime.utcnow(), [{"name": "A, B", "role": "director"}]
    await db.commit()
    r = await staff.get("/api/admin-api/data-sources/ds_companies_house/people-status")
    assert r.status_code == 200, r.text
    assert r.json() == {"read": 1, "withPeople": 1, "waiting": 2, "fullRead": 0}
    bad = await staff.post("/api/admin-api/data-sources/ds_companies_house/start", json={"job": "people", "limit": 0})
    assert bad.status_code == 400


async def test_a_full_read_keeps_every_reply_and_asks_for_charges_and_insolvency_only_when_the_profile_has_them(monkeypatch):
    seen = []

    def handler(request):
        path = request.url.path
        seen.append(path.rsplit("/", 1)[-1])
        if path.endswith("/00445790"):
            return httpx.Response(200, json={"company_number": "00445790", "has_charges": True, "has_insolvency_history": False})
        return httpx.Response(200, json={"items": [{"name": "X", "officer_role": "director"}], "total_count": 1})

    _answer(monkeypatch, handler)
    got = await connector.fetch_people(_source(), "00445790", extras=True)
    assert seen == ["officers", "00445790", "filing-history", "charges"]
    assert set(got["docs"]) == {"officers", "profile", "filing_history", "charges"}
    assert got["docs"]["profile"]["json"]["has_charges"] is True
    seen.clear()
    got = await connector.fetch_people(_source(), "00445790", extras=True, officers=False)
    assert "officers" not in got and seen[0] == "00445790"


async def test_a_halted_pacer_gives_no_more_slots():
    pacer = connector.Pacer(0)
    await pacer.wait()
    pacer.halt()
    with pytest.raises(connector.Halted):
        await pacer.wait()


def test_the_estimate_counts_a_full_read():
    assert DS.people_days(100_000, 75, False, extras=True) == pytest.approx(3.4 * DS.people_days(100_000, 75, False))


@pytest.mark.db
async def test_a_full_read_job_saves_the_replies_and_skips_fresh_officers(db, monkeypatch):
    from datetime import datetime

    from app.models.models import RegistryDoc

    fresh = _company("00000002", "Fresh", 40)
    fresh.officers, fresh.people_checked_at = [{"name": "Old, One", "role": "director", "v": 2}], datetime.utcnow()
    await _setup(db, [_company("00000001", "New", 50), fresh])
    asked = {}

    async def fake(source, number, **kw):
        asked[number] = kw
        docs = {"profile": {"status": 200, "json": {"company_number": number}}, "filing_history": {"status": 200, "json": {"items": []}}}
        out = {"docs": docs}
        if kw.get("officers"):
            docs["officers"] = {"status": 200, "json": {"items": [{"name": "New, Two"}]}}
            out["officers"] = [{"name": "New, Two"}]
        return out

    monkeypatch.setattr(connector, "fetch_people", fake)
    monkeypatch.setattr(DS, "people_interval", lambda share: 0)
    await DS.run_people(await _start(db, limit=10, extras=True))
    assert asked["00000001"]["officers"] is True and asked["00000002"]["officers"] is False and asked["00000001"]["extras"] is True
    db.expire_all()
    rows = {r.registration_number: r for r in (await db.execute(select(BusinessRecord))).scalars().all()}
    assert rows["00000001"].registry_read_at and rows["00000002"].registry_read_at
    assert rows["00000002"].officers == [{"name": "Old, One", "role": "director", "v": 2}]  # not read again, kept
    kinds = {(d.company_number, d.kind) for d in (await db.execute(select(RegistryDoc))).scalars().all()}
    assert kinds == {("00000001", "profile"), ("00000001", "filing_history"), ("00000001", "officers"), ("00000002", "profile"), ("00000002", "filing_history")}


@pytest.mark.db
async def test_opening_a_company_reads_the_extras_in_the_background(db, monkeypatch):
    from app.models.models import RegistryDoc
    from app.services import registry_docs

    await _setup(db, [_company("00000001", "New", 50)])
    biz = (await db.execute(select(BusinessRecord))).scalars().one()
    gate = asyncio.Event()
    asked = []

    async def fake(source, number, kinds, **kw):
        await gate.wait()
        asked.append(list(kinds))
        return {k: {"status": 200, "json": {"items": []}} for k in kinds}

    monkeypatch.setattr(connector, "fetch_registry", fake)
    monkeypatch.setattr(registry_docs, "_later_on", True)
    source = SimpleNamespace(id="ds_companies_house", name="CH", kind="api", base_url="", auth_type="none", api_key="", config={})
    docs = {"profile": {"status": 200, "json": {"company_number": "00000001", "has_charges": True}}}
    assert registry_docs.read_extras_later(biz, source, docs) is True
    assert registry_docs.read_extras_later(biz, source, docs) is False  # already running for this company
    assert asked == []  # the caller returned before any registry call
    gate.set()
    await asyncio.gather(*registry_docs._pending)
    assert asked == [["filing_history", "charges"]]
    db.expire_all()
    assert (await db.execute(select(BusinessRecord))).scalars().one().registry_read_at
    assert {d.kind for d in (await db.execute(select(RegistryDoc))).scalars().all()} == {"filing_history", "charges"}


@pytest.mark.db
async def test_an_api_lookup_keeps_the_register_row_and_saves_the_replies(db):
    from app.models.models import RegistryDoc
    from app.services import business_records

    db.add(BusinessRecord(id="br_x", identity_hash=business_records.identity_hash(registration_number="00445790", domain="", name="Acme Ltd", postcode=""),
                          name="Acme Ltd", registration_number="00445790", status="Active", confidence_tier="verified_registry",
                          raw_data={"ds_companies_house": {"CompanyNumber": "00445790", "Mortgages.NumMortCharges": "2"}}))
    await db.commit()
    docs = {"profile": {"status": 200, "json": {"company_number": "00445790", "has_charges": True}}}
    row = await business_records.upsert(db, source_id="ds_companies_house", source_type="api", confidence_tier="verified_registry",
                                        data={"name": "ACME LTD", "registration_number": "00445790", "raw": {"company_number": "00445790"},
                                              "registry_docs": docs})
    await db.commit()
    assert row.id == "br_x" and row.raw_data["ds_companies_house"]["Mortgages.NumMortCharges"] == "2"
    saved = (await db.execute(select(RegistryDoc))).scalars().all()
    assert [(d.kind, d.payload["has_charges"]) for d in saved] == [("profile", True)]


# ── keeping it going ─────────────────────────────────────────────────────────────────────────────────
@pytest.fixture
def quick(monkeypatch):
    waited = []
    real_sleep = asyncio.sleep

    async def sleep(seconds):
        waited.append(seconds)
        await real_sleep(0)

    monkeypatch.setattr(DS, "people_interval", lambda share: 0)
    monkeypatch.setattr(DS.asyncio, "sleep", sleep)
    return waited


async def _run_row(db, run_id):
    db.expire_all()
    return (await db.execute(select(DataSourceRun).where(DataSourceRun.id == run_id))).scalars().first()


@pytest.mark.db
async def test_an_outage_is_waited_out_and_no_company_is_lost(db, monkeypatch, quick):
    await _setup(db, [_company(f"000000{i:02d}", f"Co {i}", 100 - i) for i in range(1, 13)])

    async def fake(source, number, **kw):
        if quick.count(60) + quick.count(120) < 2:
            raise connector.Unreachable("Couldn't reach the registry: name resolution")
        return {"officers": [{"name": "A, B", "role": "director"}]}

    monkeypatch.setattr(connector, "fetch_people", fake)
    run_id = await _start(db, limit=100)
    await DS.run_people(run_id)
    run = await _run_row(db, run_id)
    assert run.status == "done" and run.records_found == 12 and run.cursor["failed"] == 0
    assert 60 in quick and 120 in quick


@pytest.mark.db
async def test_companies_the_registry_always_fails_on_do_not_block_the_rest(db, monkeypatch, quick):
    await _setup(db, [_company(f"000000{i:02d}", f"Co {i}", 100 - i) for i in range(1, 41)])

    async def fake(source, number, **kw):
        if int(number) <= 26:
            raise connector.ConnectorError("500 from the registry")
        return {"officers": [{"name": "A, B", "role": "director"}]}

    monkeypatch.setattr(connector, "fetch_people", fake)
    run_id = await _start(db, limit=100)
    await DS.run_people(run_id)
    run = await _run_row(db, run_id)
    assert run.status == "done" and run.records_found == 14 and run.cursor["failed"] == 26


@pytest.mark.db
async def test_a_database_error_is_tried_again_with_the_right_counts(db, monkeypatch, quick):
    from sqlalchemy.exc import OperationalError

    from app.services import registry_docs

    await _setup(db, [_company(f"0000000{i}", f"Co {i}", 100 - i) for i in range(1, 6)])
    calls = {"n": 0}

    async def fake(source, number, **kw):
        return {"officers": [{"name": "A, B", "role": "director"}]}

    async def save(*a, **k):
        calls["n"] += 1
        if calls["n"] == 3:
            raise OperationalError("INSERT", {}, Exception("deadlock detected"))
        return 0

    monkeypatch.setattr(connector, "fetch_people", fake)
    monkeypatch.setattr(registry_docs, "save", save)
    run_id = await _start(db, limit=100)
    await DS.run_people(run_id)
    run = await _run_row(db, run_id)
    assert run.status == "done" and (run.records_found, run.records_new) == (5, 5) and DS.CRASH_WAIT in quick
    assert run_id not in DS._live_people


@pytest.mark.db
async def test_a_company_the_database_refuses_is_passed_over(db, monkeypatch, quick):
    from sqlalchemy.exc import DataError

    from app.services import registry_docs

    await _setup(db, [_company(f"0000000{i}", f"Co {i}", 100 - i) for i in range(1, 6)])

    async def fake(source, number, **kw):
        return {"officers": [{"name": "A, B", "role": "director"}]}

    async def save(_db, number, *a, **k):
        if number == "00000002":
            raise DataError("INSERT", {}, Exception("bad character"))
        return 0

    monkeypatch.setattr(connector, "fetch_people", fake)
    monkeypatch.setattr(registry_docs, "save", save)
    run_id = await _start(db, limit=100)
    await DS.run_people(run_id)
    run = await _run_row(db, run_id)
    assert run.status == "done" and run.records_found == 4


@pytest.mark.db
async def test_only_a_dead_running_directors_run_is_started_again(db, monkeypatch):
    await _setup(db, [_company("00000001", "One", 50)])
    for rid, status, cursor in [("dead", "running", {"people": True}), ("alive", "running", {"people": True}), ("bulk", "running", {"bulk": True}),
                                ("stopped", "done", {"people": True}), ("paused", "paused", {"people": True}),
                                ("failed", "error", {"people": True}), ("stuck", "stuck", {"people": True})]:
        db.add(DataSourceRun(id=rid, source_id="ds_companies_house", status=status, cursor=cursor))
    await db.commit()
    started = []

    async def fake_run(run_id):
        started.append(run_id)

    monkeypatch.setattr(DS, "run_people", fake_run)
    monkeypatch.setattr(DS, "_live_people", {"alive"})
    assert await DS.revive_people_runs() == 1
    await asyncio.sleep(0)
    assert started == ["dead"]


async def test_a_run_with_a_live_loop_is_not_started_twice(monkeypatch):
    async def loop(*a):
        raise AssertionError("must not run")

    monkeypatch.setattr(DS, "_people_loop", loop)
    monkeypatch.setattr(DS, "_live_people", {"r1"})
    await DS.run_people("r1")


@pytest.mark.db
async def test_the_store_is_searched_once_for_many_batches_and_every_company_is_read_once(db, monkeypatch, quick):
    await _setup(db, [_company(f"000000{i:02d}", f"Co {i}", 100 - i) for i in range(1, 61)])
    searches, seen = [], []
    real = DS._people_todo

    def todo(*a, **k):
        searches.append(1)
        return real(*a, **k)

    async def fake(source, number, **kw):
        seen.append(number)
        return {"officers": [{"name": "A, B", "role": "director"}]}

    monkeypatch.setattr(DS, "_people_todo", todo)
    monkeypatch.setattr(connector, "fetch_people", fake)
    run_id = await _start(db, limit=100)
    await DS.run_people(run_id)
    assert seen == [f"000000{i:02d}" for i in range(1, 61)]
    assert len(searches) == 2  # one that found all 60, one that found nothing left
    assert (await _run_row(db, run_id)).records_found == 60


@pytest.mark.db
async def test_a_users_lookup_uses_the_second_key_and_the_job_the_first(db, monkeypatch, quick):
    from app.services import business_records

    await _setup(db, [_company("00000001", "One", 50)])
    source = (await db.execute(select(DataSource))).scalars().one()
    source.config = {**CFG, "lookup_api_key": "users-key"}
    await db.commit()
    used = {}

    async def search(src, query, *a, **k):
        used["user"] = src.api_key
        return []

    async def fake(src, number, **kw):
        used["job"] = src.api_key
        return {"officers": []}

    async def nothing(*a, **k):
        return None

    monkeypatch.setattr(connector, "search", search)
    monkeypatch.setattr(connector, "fetch_people", fake)
    monkeypatch.setattr(business_records, "lookup_scrape", nothing)
    await business_records.lookup(db, registration_number="09999999")
    await DS.run_people(await _start(db, limit=10))
    assert used == {"user": "users-key", "job": "k"}


async def _runs(db):
    db.expire_all()
    return (await db.execute(select(DataSourceRun).order_by(DataSourceRun.started_at))).scalars().all()


@pytest.mark.db
async def test_the_full_read_starts_by_itself_once_and_only_when_every_company_is_read(db, monkeypatch, quick):
    await _setup(db, [_company(f"0000000{i}", f"Co {i}", 100 - i) for i in range(1, 4)])

    async def fake(source, number, **kw):
        out = {"docs": {"profile": {"status": 200, "json": {}}} if kw.get("extras") else {}}
        return {**out, "officers": [{"name": "A, B", "role": "director"}]} if kw.get("officers", True) else out

    monkeypatch.setattr(connector, "fetch_people", fake)
    await DS.run_people(await _start(db, limit=2))
    assert await DS.start_full_read_when_due() == 0  # it ended at its number, one company is still waiting

    await DS.run_people(await _start(db, limit=100, share=100))
    assert await DS.start_full_read_when_due() == 1
    assert await DS.start_full_read_when_due() == 0  # already running
    await asyncio.gather(*list(DS._background_tasks))
    full = (await _runs(db))[-1]
    assert full.status == "done" and full.cursor["extras"] is True and full.cursor["share"] == 100 and full.records_found == 3
    assert await DS.start_full_read_when_due() == 0  # finished: not started again


@pytest.mark.db
async def test_a_stopped_directors_run_never_starts_the_full_read(db):
    await _setup(db, [_company("00000001", "One", 50)])
    await _start(db, limit=10)
    source = (await db.execute(select(DataSource))).scalars().one()
    await DS.stop_run(db, source)
    await db.commit()
    assert await DS.start_full_read_when_due() == 0


@pytest.mark.db
async def test_staff_are_told_when_the_full_read_cannot_start_and_it_is_tried_again(db, monkeypatch, quick):
    from app.services import ai_errors

    await _setup(db, [])
    await DS.run_people(await _start(db, limit=10))
    told = []

    async def alert(code, detail, **kw):
        told.append(detail)

    async def refuse(*a, **k):
        raise ValueError("The full-read queue index is not built yet.")

    monkeypatch.setattr(ai_errors, "alert_staff", alert)
    with monkeypatch.context() as m:
        m.setattr(DS, "start_people_run", refuse)
        assert await DS.start_full_read_when_due() == 0 and "index" in told[0]
    assert await DS.start_full_read_when_due() == 1
    await asyncio.gather(*list(DS._background_tasks))
