"""D-2: a staff-number search over a big area never fails on the "no employee figure" count, and employee figures load from every accounts file."""
import zipfile
from datetime import date

from app.services import accounts_employees as AE
from app.services import business_records as BR

PAGE = """<html><body>
<xbrli:context id="cur"><xbrli:entity/><xbrli:period><xbrli:endDate>{end}</xbrli:endDate></xbrli:period></xbrli:context>
<ix:nonFraction name="core:AverageNumberEmployeesDuringPeriod" contextRef="cur" scale="0">{n}</ix:nonFraction>
</body></html>"""


def _rec(i, number, **kw):
    from app.models.models import BusinessRecord

    return BusinessRecord(id=f"d2{i}", identity_hash=f"d2h{i}", name=f"Spark {i} Ltd", registration_number=number, status="Active", postcode="NE1 1AA",
                          sic_codes="|43210|", sic_text="43210 - Electrical installation", industry="", region="Newcastle", website="", email="", phone="", **kw)


BASE = {"postcode_prefixes": ["NE"], "sic_codes": ["43210"]}


def test_zip_links_read_both_companies_house_pages():
    page = ('<a href="Accounts_Bulk_Data-2026-12-04.zip">x</a> <a href="Accounts_Bulk_Data-2026-12-04.zip">again</a>'
            '<a href="/archive/Accounts_Monthly_Data-November2026.zip">m</a> <a href="other.zip">no</a>')
    links = AE.zip_links(page, "https://download.companieshouse.gov.uk/en_accountsdata.html")
    assert links == ["https://download.companieshouse.gov.uk/Accounts_Bulk_Data-2026-12-04.zip",
                     "https://download.companieshouse.gov.uk/archive/Accounts_Monthly_Data-November2026.zip"]


def test_one_row_per_company_keeps_the_newest_accounts():
    rows = [{"number": "1", "employees": 5, "on": date(2023, 1, 1)}, {"number": "1", "employees": 9, "on": date(2024, 1, 1)},
            {"number": "2", "employees": 3, "on": None}]
    assert sorted((r["number"], r["employees"]) for r in AE._latest_each(rows)) == [("1", 9), ("2", 3)]


async def test_newer_figure_wins_and_an_older_file_does_not_overwrite(db, tmp_path):
    db.add(_rec(1, "10000001"))
    await db.commit()
    new, old = tmp_path / "new.zip", tmp_path / "old.zip"
    with zipfile.ZipFile(new, "w") as zf:
        zf.writestr("Prod223_1_10000001_20250331.html", PAGE.format(end="2025-03-31", n=30))
    with zipfile.ZipFile(old, "w") as zf:
        zf.writestr("Prod223_1_10000001_20240331.html", PAGE.format(end="2024-03-31", n=4))
    assert (await AE.load_accounts(str(new)))["updated"] == 1
    assert (await AE.load_accounts(str(old)))["updated"] == 0
    db.expire_all()
    row = (await BR.search_filtered(db, {**BASE, "employees_min": 20}, limit=5, stats=False))["rows"][0]
    assert (row.employees, row.employees_on) == (30, date(2025, 3, 31))


async def test_no_figure_count_is_capped_and_says_more(db, monkeypatch):
    db.add_all([_rec(i, f"2000000{i}") for i in range(1, 6)])
    await db.commit()
    monkeypatch.setattr(BR, "COUNT_CAP", 3)
    nf = await AE.no_figure(db, {**BASE, "employees_min": 10})
    assert nf == {"count": 3, "more": True, "known": True}


async def test_a_count_that_runs_out_of_time_leaves_the_search_working(db, monkeypatch):
    db.add_all([_rec(1, "30000001", employees=12, employees_on=date(2025, 1, 1), employees_source="filed"), _rec(2, "30000002")])
    await db.commit()

    async def ran_out(_db, _seconds, _work):
        return None, False

    monkeypatch.setattr(BR, "_within", ran_out)
    out = await BR.search_filtered(db, {**BASE, "employees_min": 10}, limit=5, stats=False)
    nf = await AE.no_figure(db, out["filters"])
    assert nf == {"count": 0, "more": True, "known": False}
    assert [r.name for r in out["rows"]] == ["Spark 1 Ltd"]


async def test_no_figure_uses_the_same_matching_as_the_search(db, monkeypatch):
    db.add_all([_rec(1, "40000001"), _rec(2, "40000002")])
    await db.commit()
    seen = {}
    real = BR.matching

    async def spy(db_, f, extra=None, **kw):
        seen["called"] = kw.get("apply_policy", True)
        return await real(db_, f, extra, **kw)

    monkeypatch.setattr(BR, "matching", spy)
    nf = await AE.no_figure(db, {**BASE, "employees_min": 10})
    assert nf["count"] == 2 and seen["called"] is True
    assert await AE.no_figure(db, BASE) == {"count": 0, "more": False, "known": True}


async def test_coverage_is_the_share_of_active_companies_with_a_figure(db, monkeypatch):
    db.add_all([_rec(1, "50000001", employees=3), _rec(2, "50000002"), _rec(3, "50000003"), _rec(4, "50000004", employees=0)])
    await db.commit()
    saved = {}

    async def patch_state(feed, **fields):
        saved.update(fields)

    async def get_state():
        return {"accounts": saved}

    from app.services import registry_feeds as RF

    monkeypatch.setattr(RF, "patch_state", patch_state)
    monkeypatch.setattr(RF, "get_state", get_state)
    out = await AE.refresh_coverage()
    assert (out["coverage_held"], out["coverage_active"], out["coverage_pct"]) == (2, 4, 50.0)
    assert await AE.coverage_line() == "Employee figures, from filed accounts, are held for 50% of active companies."


async def test_load_new_files_reads_each_file_once(monkeypatch):
    from app.services import registry_feeds as RF

    state = {"accounts": {"files": ["Accounts_Bulk_Data-2026-12-04.zip"]}}

    async def get_state():
        return state

    async def patch_state(feed, **fields):
        state[feed] = {**state.get(feed, {}), **fields}

    class Resp:
        status_code = 200
        text = '<a href="Accounts_Bulk_Data-2026-12-04.zip">a</a><a href="Accounts_Bulk_Data-2026-12-05.zip">b</a>'

    class Client:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def get(self, url):
            return Resp()

    loaded = []

    async def fake_load(url):
        loaded.append(url.rsplit("/", 1)[-1])
        return {"files": 10, "with_figure": 7, "updated": 6}

    async def no_coverage():
        return {}

    import httpx

    monkeypatch.setattr(RF, "get_state", get_state)
    monkeypatch.setattr(RF, "patch_state", patch_state)
    monkeypatch.setattr(httpx, "AsyncClient", Client)
    monkeypatch.setattr(AE, "_download_and_load", fake_load)
    monkeypatch.setattr(AE, "refresh_coverage", no_coverage)
    done = await AE.load_new_files()
    assert loaded == ["Accounts_Bulk_Data-2026-12-05.zip"]
    assert done == {"files_loaded": 1, "with_figure": 7, "updated": 6}
    assert "Accounts_Bulk_Data-2026-12-05.zip" in state["accounts"]["files"]
    assert (await AE.load_new_files())["files_loaded"] == 0


async def test_past_the_cap_the_whole_no_figure_count_is_added_up_in_slices(db, monkeypatch):
    from app.models.models import BusinessRecord

    db.add_all([_rec(i, f"6000000{i}") for i in range(1, 6)])
    db.add(BusinessRecord(id="d2x", identity_hash="d2xh", name="Spark Leeds Ltd", registration_number="60000009", status="Active", postcode="LS1 1AA",
                          sic_codes="|43210|", sic_text="43210 - Electrical installation", industry="", region="Leeds", website="", email="", phone=""))
    db.add(_rec(7, "60000007", employees=40, employees_on=date(2025, 1, 1), employees_source="filed"))
    await db.commit()
    monkeypatch.setattr(BR, "COUNT_CAP", 2)
    f = {"sic_codes": ["43210"], "employees_min": 10}
    assert (await AE.no_figure(db, f))["more"] is True
    assert await AE.no_figure_full(db, f) == {"count": 6, "exact": True}
    assert await BR.count_part(db, f, BR.COUNT_PARTS.index("N"), no_employee_figure=True) == 5


async def test_a_slice_that_runs_out_is_cut_finer_and_still_counted(db, monkeypatch):
    db.add_all([_rec(i, f"7000000{i}") for i in range(1, 4)])
    await db.commit()
    monkeypatch.setattr(BR, "COUNT_CAP", 1)
    real = BR.count_part

    async def slow_letter(db_, filters, part, broadened=False, prefix="", no_employee_figure=False):
        if BR.COUNT_PARTS[part] == "N" and not prefix:
            raise RuntimeError("canceling statement due to statement timeout")
        return await real(db_, filters, part, broadened, prefix, no_employee_figure)

    monkeypatch.setattr(BR, "count_part", slow_letter)
    assert await AE.no_figure_full(db, {**BASE, "employees_min": 10}) == {"count": 3, "exact": True}
