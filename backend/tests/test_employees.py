"""AI-6: employee numbers from filed accounts: the iXBRL reader, the loader, the filter, the chip and the sentence parser."""
import io
import zipfile
from datetime import date

import pytest

from app.services import accounts_employees as AE
from app.services import business_records as BR
from app.services import lead_filters
from app.services.search_guard import guard

PAGE = """<html><body>
<xbrli:context id="cur"><xbrli:entity/><xbrli:period><xbrli:endDate>2024-03-31</xbrli:endDate></xbrli:period></xbrli:context>
<xbrli:context id="prev"><xbrli:entity/><xbrli:period><xbrli:endDate>2023-03-31</xbrli:endDate></xbrli:period></xbrli:context>
<xbrli:context id="seg"><xbrli:entity><xbrli:segment><xbrldi:explicitMember dimension="x">Group</xbrldi:explicitMember></xbrli:segment></xbrli:entity><xbrli:period><xbrli:endDate>2024-03-31</xbrli:endDate></xbrli:period></xbrli:context>
<ix:nonFraction name="core:AverageNumberEmployeesDuringPeriod" contextRef="prev" scale="0">18</ix:nonFraction>
<ix:nonFraction name="core:AverageNumberEmployeesDuringPeriod" contextRef="cur" scale="0">1,25</ix:nonFraction>
<ix:nonFraction name="core:AverageNumberEmployeesDuringPeriod" contextRef="seg" scale="0">900</ix:nonFraction>
</body></html>""".replace("1,25", "25")


def test_reader_takes_the_current_whole_company_figure():
    assert AE.parse_employees(PAGE) == (25, date(2024, 3, 31))
    assert AE.parse_employees("<html>no tag here</html>") is None


def test_sentences_become_an_employee_filter_not_a_size_band():
    g = guard("companies with 20 employees and over in oxfordshire", {"size_bands": ["medium_large"]})
    assert g.filters["employees_min"] == 20 and "size_bands" not in g.filters and "employees_max" not in g.filters
    g = guard("electricians in Oxford with more than 10 employees", {"sector": ["electrician"], "towns": ["Oxford"]})
    assert g.filters["employees_min"] == 11 and g.filters["sic_codes"] == ["43210"]
    g = guard("firms with under 50 staff", {})
    assert g.filters["employees_max"] == 49
    g = guard("between 10 and 50 employees", {})
    assert (g.filters["employees_min"], g.filters["employees_max"]) == (10, 50)
    g = guard("small companies with 5 employees or fewer", {"size_bands": ["small"]})
    assert g.filters["employees_max"] == 5 and g.filters["size_bands"] == ["small"]  # a band they named is kept


def test_chip_says_filed_accounts():
    assert "Employees: 20 or more (filed accounts)" in lead_filters.describe({"employees_min": 20, "status": "Active"})
    assert "Employees: 10 to 50 (filed accounts)" in lead_filters.describe({"employees_min": 10, "employees_max": 50})


def test_filters_are_normalised():
    f = BR.normalize_filters({"employees_min": "20", "employees_max": "x", "include_no_employees": True})
    assert f["employees_min"] == 20 and "employees_max" not in f and f["include_no_employees"] is True
    assert "include_no_employees" not in BR.normalize_filters({"include_no_employees": True})
    with pytest.raises(ValueError):
        BR.check_filters({"employees_min": 50, "employees_max": 10})


@pytest.mark.db
async def test_loader_filter_and_the_no_figure_count(db, tmp_path):
    from app.models.models import BusinessRecord

    def rec(i, number, **kw):
        return BusinessRecord(id=f"emp{i}", identity_hash=f"eh{i}", name=f"Firm {i} Ltd", registration_number=number, status="Active", postcode="OX1 1AA",
                              sic_codes="|43210|", sic_text="43210 - Electrical installation", industry="", region="Oxford", website="", email="", phone="", **kw)

    db.add_all([rec(1, "00000001"), rec(2, "00000002"), rec(3, "00000003"), rec(4, "00000004")])
    await db.commit()
    zpath = tmp_path / "accounts.zip"
    with zipfile.ZipFile(zpath, "w") as zf:
        zf.writestr("Prod223_0001_00000001_20240331.html", PAGE)
        zf.writestr("Prod223_0002_00000002_20240331.html", PAGE.replace(">25<", ">8<"))
        zf.writestr("Prod223_0003_00000003_20240331.html", "<html>small company, no staff figure</html>")
    done = await AE.load_accounts(str(zpath))
    assert done == {"files": 3, "with_figure": 2, "updated": 2}
    db.expire_all()

    base = {"postcode_prefixes": ["OX"], "sic_codes": ["43210"]}
    names = lambda out: sorted(r.name for r in out["rows"])  # noqa: E731
    out = await BR.search_filtered(db, {**base, "employees_min": 20}, limit=50, stats=False)
    assert names(out) == ["Firm 1 Ltd"]
    out = await BR.search_filtered(db, {**base, "employees_min": 5, "employees_max": 10}, limit=50, stats=False)
    assert names(out) == ["Firm 2 Ltd"]
    assert await AE.no_figure_count(db, {**base, "employees_min": 20}) == 2  # firms 3 and 4 have no figure
    out = await BR.search_filtered(db, {**base, "employees_min": 20, "include_no_employees": True}, limit=50, stats=False)
    assert names(out) == ["Firm 1 Ltd", "Firm 3 Ltd", "Firm 4 Ltd"]
    row = (await BR.search_filtered(db, {**base, "employees_min": 20}, limit=5, stats=False))["rows"][0]
    assert (row.employees, row.employees_on, row.employees_source) == (25, date(2024, 3, 31), "filed")
