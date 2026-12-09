"""Find Leads phase 4: radius districts, "reasons to get in touch now" filters, and saved searches that top up a list."""
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy.dialects import postgresql

from app.services import business_records as BR
from app.services import saved_searches as SS


def sql(f):
    from sqlalchemy import and_

    conds = BR._filter_conditions(BR.normalize_filters(f))
    return str(and_(*conds).compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": False}))


def test_normalize_near_keeps_valid_districts():
    out = BR.normalize_filters({"near": {"postcode": "ls1 4ap", "miles": 5, "districts": ["LS1", "ls2", "junk", "EC1A", "DROP TABLE;", "LS1"]}})
    assert out["near"]["districts"] == ["LS1", "LS2", "EC1A"]
    assert out["near"]["postcode"] == "LS1 4AP" and out["near"]["miles"] == 5
    many = [f"A{i}" for i in range(10)] + [f"AB{i}" for i in range(10)] + [f"{a}{b}{c}" for a in "ABCDEFGH" for b in "ABCDEFGHIJ" for c in range(10)]
    capped = BR.normalize_filters({"near": {"postcode": "LS1 4AP", "miles": 500, "districts": many}})["near"]
    assert len(capped["districts"]) == BR.MAX_DISTRICTS and capped["miles"] == 50
    assert "near" not in BR.normalize_filters({"near": {"postcode": "LS1 4AP", "miles": 5, "districts": ["nope"]}})
    assert "near" not in BR.normalize_filters({"near": {"districts": ["LS1"]}})  # no miles


def test_signals_filter_sql_builds():
    for key in BR.SIGNAL_KEYS:
        text = sql({"signals": [key]})
        assert "business_records" in text
    assert "accounts_due_on BETWEEN" in sql({"signals": ["accounts_due"]})
    assert "incorporated_on >" in sql({"signals": ["new_company"]})
    director = sql({"signals": ["new_director"]})
    # written exactly as its index is (core/migrations.py NEWEST_DIRECTOR_INDEX), so the filter is an index lookup
    assert "br_newest_director(business_records.officers) >=" in director and "business_records.officers IS NOT NULL" in director
    both = sql({"signals": ["accounts_due", "new_company"]})
    assert " OR " in both
    assert BR.normalize_filters({"signals": ["new_director", "bogus"]})["signals"] == ["new_director"]
    assert BR.has_narrowing(BR.normalize_filters({"signals": ["new_company"]}))
    assert BR.has_narrowing(BR.normalize_filters({"near": {"postcode": "LS1 4AP", "miles": 5, "districts": ["LS1"]}}))


def test_signal_windows_are_kept_only_beside_their_signal():
    # plan 16, step 1.2: "New company" can look back 30, 90 or 365 days and "New director" 30 or 90.
    out = BR.normalize_filters({"signals": ["new_company", "new_director"], "new_company_days": "30", "new_director_days": 30})
    assert out["new_company_days"] == 30 and out["new_director_days"] == 30
    assert "new_company_days" not in BR.normalize_filters({"signals": ["accounts_due"], "new_company_days": 30})  # no signal, no window
    assert "new_company_days" not in BR.normalize_filters({"signals": ["new_company"], "new_company_days": 7})  # not a window offered
    assert "new_director_days" not in BR.normalize_filters({"signals": ["new_director"], "new_director_days": 365})
    assert "new_company_days" not in BR.normalize_filters({"signals": ["new_company"], "new_company_days": "junk"})
    from app.services import lead_filters

    chips = lead_filters.describe(BR.normalize_filters({"signals": ["new_company", "new_director"], "new_company_days": 30, "new_director_days": 30}))
    assert "New company (30 days)" in chips and "New director (30 days)" in chips


def test_filed_late_condition_uses_past_due():
    from app.services import fit_score as FS

    today = date(2026, 11, 11)
    cond = BR._signal_condition("filed_late", today).compile(dialect=postgresql.dialect())
    text = str(cond)
    assert "accounts_due_on <" in text and "lower(coalesce(business_records.status" in text
    assert today - timedelta(days=FS.OVERDUE_GRACE_DAYS) in cond.params.values()

    late = SimpleNamespace(status="Active", accounts_due_on=date(2026, 9, 1), confstmt_due_on=None, incorporated_on=None, officers=None, raw_data=None)
    assert [s["label"] for s in FS.signals(late, today)] == ["Accounts overdue"]
    closed = SimpleNamespace(**{**late.__dict__, "status": "Dissolved"})
    assert FS.signals(closed, today) == []


def test_describe_names_radius_and_signals():
    from app.services import lead_filters

    chips = lead_filters.describe(BR.normalize_filters({"near": {"postcode": "ls1 4ap", "miles": 5, "districts": ["LS1"]}, "signals": ["new_director"]}))
    assert "Within 5 miles of LS1 4AP" in chips and "New director (90 days)" in chips


# ── saved searches, on an in-memory settings store ─────────────────────────
@pytest.fixture
def store(monkeypatch):
    docs = {}

    async def get(db, key):
        return dict(docs.get(key) or {})

    async def put(db, key, data):
        docs[key] = data

    class Db:
        async def commit(self):
            pass

    from app.core.tenancy import org_scope
    from app.services import credits

    monkeypatch.setattr(credits, "_get_doc", get)
    monkeypatch.setattr(credits, "_put_doc", put)
    with org_scope("org_t"):
        yield Db(), docs


def biz(i):
    return SimpleNamespace(id=f"b{i}", name=f"Co {i}", website="", phone="", email="", industry="", region="Leeds", status="Active", sic_text="",
                           registration_number=f"0000000{i}", postcode="LS1 4AP", address="")


def stub_search(monkeypatch, rows, saved):
    seen_args = {}

    async def fake_search(db, filters, **kw):
        seen_args["filters"], seen_args["exclude"] = filters, kw.get("exclude_ids")
        return {"rows": [r for r in rows if r.id not in (kw.get("exclude_ids") or [])], "total": len(rows)}

    async def fake_save(db, body, owner):
        saved.append([a.business_record_id for a in body.accounts])
        return {"added": len(body.accounts)}

    async def fake_list(db, list_id, list_name, ids, owner=""):
        return {"id": "lst_1", "name": list_name, "count": 0}

    from app.api import lead_accounts, lead_lists

    monkeypatch.setattr(BR, "search_filtered", fake_search)
    monkeypatch.setattr(lead_accounts, "save_accounts", fake_save)
    monkeypatch.setattr(lead_lists, "put_in_list", fake_list)
    return seen_args


async def test_saved_search_run_adds_only_new(store, monkeypatch):
    db, docs = store
    rows, saved = [biz(1), biz(2)], []
    args = stub_search(monkeypatch, rows, saved)
    s = await SS.create(db, "Leeds accountants", {"sic_codes": ["69201"]}, "", True, "Ann")
    assert saved == [["b1", "b2"]] and s["last_added"] == 2 and set(s["seen_ids"]) == {"b1", "b2"} and s["list_id"] == "lst_1"
    assert args["filters"]["saved"] == "exclude"  # companies already saved are never added twice
    rows.append(biz(3))
    stored = (await SS.load(db))[0]
    assert await SS.run_one(db, stored) == 1
    assert saved[-1] == ["b3"] and stored["last_added"] == 1 and stored["seen_ids"] == ["b1", "b2", "b3"]
    assert await SS.run_one(db, stored) == 0 and stored["last_added"] == 0
    assert len(saved) == 2  # nothing new: nothing saved


async def test_saved_search_needs_a_narrowing_filter(store, monkeypatch):
    db, _ = store
    stub_search(monkeypatch, [], [])
    with pytest.raises(SS.SavedSearchError):
        await SS.create(db, "Everything", {}, "", False, "Ann")


async def test_weekly_runs_once_per_7_days(store, monkeypatch):
    db, docs = store
    rows, saved = [biz(1)], []
    stub_search(monkeypatch, rows, saved)
    SS._ran_day.clear()
    sent = []

    async def fake_notify(event, subject, lines, button=None, only_user_ids=None):
        sent.append((event, subject, lines))

    from app.core import notify

    monkeypatch.setattr(notify, "notify", fake_notify)
    t0 = datetime(2026, 11, 2, 8, 0)
    s = await SS.create(db, "Weekly one", {"sic_codes": ["69201"]}, "", True, "Ann")
    s["last_run_at"] = (t0 - timedelta(days=8)).isoformat() + "Z"
    await SS._save(db, [s], "org_t")
    rows.append(biz(2))
    assert await SS.weekly(db, "org_t", t0) == 1
    assert sent and sent[0][0] == "weekly_summary" and "new company in Weekly one" in sent[0][2][0]
    assert await SS.weekly(db, "org_t", t0 + timedelta(hours=5)) == 0  # same day: the guard stops a second run
    rows.append(biz(3))
    assert await SS.weekly(db, "org_t", t0 + timedelta(days=3)) == 0  # a new day but not 7 days yet
    assert await SS.weekly(db, "org_t", t0 + timedelta(days=7, minutes=1)) == 1


async def test_a_daily_search_runs_each_day_and_tells_the_person_who_saved_it(store, monkeypatch):
    # plan 16, step 1.3: every day, and the email goes to its maker only (the admins' summary is for searches saved before makers were kept).
    db, docs = store
    rows, saved = [biz(1)], []
    stub_search(monkeypatch, rows, saved)
    SS._ran_day.clear()
    sent = []

    async def fake_notify(event, subject, lines, button=None, only_user_ids=None):
        sent.append((event, subject, lines, only_user_ids))

    from app.core import notify

    monkeypatch.setattr(notify, "notify", fake_notify)
    t0 = datetime(2026, 12, 2, 6, 0)
    s = await SS.create(db, "New in BN1", {"sic_codes": ["69201"]}, "", False, "Ann", every="daily", owner_id="op_ann")
    assert SS.every_of(s) == "daily" and s["weekly"] is True
    shown = SS.public(s)
    assert shown["every"] == "daily" and "created_by_id" not in shown and "seen_ids" not in shown
    s["last_run_at"] = (t0 - timedelta(days=1)).isoformat() + "Z"
    await SS._save(db, [s], "org_t")
    rows.append(biz(2))
    assert await SS.weekly(db, "org_t", t0) == 1
    assert sent == [("saved_search_new", "1 new company from your saved searches", ["<b>1</b> new company in New in BN1"], ["op_ann"])]
    rows.append(biz(3))
    assert await SS.weekly(db, "org_t", t0 + timedelta(days=1)) == 1  # the next day, not a week later
    assert await SS.weekly(db, "org_t", t0 + timedelta(days=1, hours=2)) == 0  # once a day


def test_how_often_reads_old_searches_and_takes_only_known_choices():
    assert SS.every_of({"weekly": True}) == "weekly" and SS.every_of({"weekly": False}) == "" and SS.every_of({}) == ""
    s = {"weekly": True}
    SS.set_every(s, "daily")
    assert s == {"weekly": True, "every": "daily"}
    SS.set_every(s, "hourly")  # not a choice: only when run by hand
    assert SS.every_of(s) == "" and s["weekly"] is False


async def test_run_keeps_a_rename_made_while_it_ran(store, monkeypatch):
    db, docs = store
    rows, saved = [biz(1)], []
    stub_search(monkeypatch, rows, saved)
    s = await SS.create(db, "Old name", {"sic_codes": ["69201"]}, "", False, "Ann")
    stale = (await SS.load(db))[0]
    other = await SS.load(db)
    other[0]["name"] = "New name"
    await SS._save(db, other)  # a rename lands while the run is reading
    rows.append(biz(2))
    got = await SS.run_by_id(db, stale["id"])
    assert got["name"] == "New name" and (await SS.load(db))[0]["name"] == "New name"
    assert (await SS.load(db))[0]["last_added"] == 1
    await SS._save(db, [])  # deleted while running: the run does not bring it back
    assert (await SS._store_run(db, stale))["id"] == stale["id"] and await SS.load(db) == []


async def test_failed_weekly_day_is_retried(store, monkeypatch):
    db, docs = store
    stub_search(monkeypatch, [biz(1)], [])
    SS._ran_day.clear()
    s = await SS.create(db, "W", {"sic_codes": ["69201"]}, "", True, "Ann")
    s["last_run_at"] = None
    await SS._save(db, [s], "org_t")

    async def boom(db, s, now=None):
        raise RuntimeError("down")

    monkeypatch.setattr(SS, "run_one", boom)
    t0 = datetime(2026, 11, 2, 8, 0)
    assert await SS.weekly(db, "org_t", t0) == 0
    assert "org_t" not in SS._ran_day


async def test_saved_search_reads_past_an_all_old_first_page(store, monkeypatch):
    db, docs = store
    old = [biz(i) for i in range(1, 4)]
    new = biz(9)
    calls = []

    async def fake_search(db, filters, **kw):
        calls.append(kw.get("offset"))
        pages = {0: old, 3: [new]}
        return {"rows": pages.get(kw.get("offset") or 0, []), "total": 4}

    monkeypatch.setattr(SS, "MAX_ADDS_PER_RUN", 3)
    monkeypatch.setattr(BR, "search_filtered", fake_search)
    saved = []

    async def fake_save(db, body, owner):
        saved.append([a.business_record_id for a in body.accounts])
        return {"added": len(body.accounts)}

    from app.api import lead_accounts

    monkeypatch.setattr(lead_accounts, "save_accounts", fake_save)
    s = {"id": "ss_1", "filters": {"sic_codes": ["69201"]}, "seen_ids": ["b1", "b2", "b3"], "list_id": "l"}
    assert await SS.run_one(db, s) == 1 and saved == [["b9"]] and calls == [0, 3]


# ── the real queries, on Postgres ──────────────────────────────────────────
@pytest.mark.db
async def test_signal_and_radius_filters_run_on_postgres(db):
    from app.models.models import BusinessRecord

    today = datetime.utcnow().date()
    recent = (today - timedelta(days=10)).isoformat()
    old = (today - timedelta(days=400)).isoformat()

    def mk(i, **kw):
        base = dict(id=f"r{i}", identity_hash=f"h{i}", name=f"Firm {i}", status="Active", postcode="LS1 4AP", sic_codes="|69201|")
        base.update(kw)
        return BusinessRecord(**base)

    db.add_all([
        mk(1, officers=[{"name": "A", "role": "director", "appointed_on": recent}]),
        mk(2, officers=[{"name": "B", "role": "director", "appointed_on": old}]),
        mk(3, officers=[{"name": "C", "role": "director", "appointed_on": recent, "resigned_on": recent}]),
        mk(4, officers="not a list"),
        mk(5, accounts_due_on=today - timedelta(days=45)),
        mk(6, accounts_due_on=today + timedelta(days=20), postcode="M1 1AA"),
        mk(7, incorporated_on=today - timedelta(days=30), postcode="M1 1AA"),
        mk(8, accounts_due_on=today - timedelta(days=45), status="Dissolved"),
    ])
    await db.commit()

    async def ids(f):
        res = await BR.search_filtered(db, {"sic_codes": ["69201"], **f}, limit=50, stats=False, broaden=False)
        return {r.id for r in res["rows"]}

    assert await ids({"signals": ["new_director"]}) == {"r1"}
    assert await ids({"signals": ["filed_late"]}) == {"r5"}
    assert await ids({"signals": ["accounts_due"]}) == {"r6"}
    assert await ids({"signals": ["accounts_due", "new_company"]}) == {"r6", "r7"}
    assert await ids({"near": {"postcode": "LS1 4AP", "miles": 5, "districts": ["LS1", "LS2"]}}) >= {"r1", "r2", "r5"}
    assert not await ids({"near": {"postcode": "LS1 4AP", "miles": 5, "districts": ["LS1", "LS2"]}, "signals": ["new_company"]})
    assert await ids({"near": {"postcode": "M1 1AA", "miles": 5, "districts": ["M1"]}, "signals": ["new_company"]}) == {"r7"}
    # plan 16, step 1.2: a shorter window. r7 was incorporated 30 days ago, so the last 30 days leave it out and 90 keep it.
    assert await ids({"signals": ["new_company"], "new_company_days": 30}) == set()
    assert await ids({"signals": ["new_company"], "new_company_days": 90}) == {"r7"}
    assert await ids({"signals": ["new_director"], "new_director_days": 30}) == {"r1"}  # appointed 10 days ago
