"""Find Leads' opening list (no search) is in the order of the fit score printed on each row (error 5)."""
import pytest

from app.models.models import BusinessRecord as B
from app.services import business_records as BR
from app.services import fit_score as FS

pytestmark = pytest.mark.db


def _rec(n, name, raw=None):
    return B(id=f"o{n}", identity_hash=f"oh{n}", name=name, registration_number=f"0999999{n}", postcode="LS1 1AA", status="Active",
             company_category="Private Limited Company", sic_codes="|56102|", sic_text="x", sources=[{"source_id": "ds_companies_house"}],
             rank_score=0, region="LEEDS", raw_data=raw or {}, address=f"{n} High St")


async def test_companies_the_sql_order_cannot_tell_apart_open_in_shown_score_order(db):
    db.add_all([_rec(1, "Aaa Cafe Ltd"), _rec(2, "Bbb Cafe Ltd", raw={"site_signals": {"hiring": True}})])
    await db.commit()
    icp = {"sic_codes": ["56102"]}
    ids = await BR._exact_fit_order(db, ["o1", "o2"], icp, FS.DEFAULT_WEIGHTS)
    assert ids == ["o2", "o1"]  # the company showing the higher score leads, though its name sorts later
