from datetime import date
from types import SimpleNamespace

from app.services import fit_score as FS

TODAY = date(2026, 12, 4)


def biz(**kw):
    base = dict(status="Active", size_band="small", company_category="Private limited company", accounts_due_on=date(2026, 6, 30),
                confstmt_due_on=None, incorporated_on=None, incorporation_date=None, officers=None, raw_data=None)
    base.update(kw)
    return SimpleNamespace(**base)


def keys(b):
    return [s["key"] for s in FS.signals(b, TODAY)]


def test_a_small_company_past_its_accounts_date_is_overdue():
    assert "filed_late" in keys(biz())


def test_a_group_or_large_filer_never_shows_it():
    assert "filed_late" not in keys(biz(size_band="medium_large"))


def test_dormant_and_plc_never_show_it():
    assert "filed_late" not in keys(biz(size_band="dormant"))
    assert "filed_late" not in keys(biz(company_category="Public limited company"))


def test_a_few_days_past_the_date_is_the_register_catching_up():
    assert "filed_late" not in keys(biz(accounts_due_on=date(2026, 11, 20)))


def test_a_late_confirmation_statement_is_not_late_accounts():
    assert "filed_late" not in keys(biz(accounts_due_on=date(2027, 3, 1), confstmt_due_on=date(2026, 5, 1)))


def test_a_closed_company_shows_nothing():
    assert "filed_late" not in keys(biz(status="Liquidation"))
