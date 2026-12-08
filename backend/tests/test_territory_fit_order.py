"""My territory opens in the order of the fit score people see (error 29), not in name order among companies the database cannot tell apart."""
import pytest

from app.core.tenancy import org_scope
from app.services import icp as ICP
from tests.test_territory import ORG, B, client, fresh, page, rec, world  # noqa: F401

pytestmark = pytest.mark.db


async def test_a_closed_company_with_an_early_name_does_not_lead_the_list(db):
    w = await world(db)
    closed = rec(9, "AAA Closed Ltd", "BN1 9AA", category="Charitable Incorporated Organisation")
    db.add(closed)
    await db.commit()
    with org_scope(ORG):
        await ICP.save(db, {"sic_codes": ["43220"], "exclude_charities": True})
        await db.commit()
    async with client(w["t1"]) as c:
        out = await page(c)
    names = [r["name"] for r in out["rows"]]
    assert out["fit_on"] and "AAA Closed Ltd" in names and names[0] != "AAA Closed Ltd"
    scores = [r["fit"] for r in out["rows"] if r["fit"] is not None]
    assert scores == sorted(scores, reverse=True)
