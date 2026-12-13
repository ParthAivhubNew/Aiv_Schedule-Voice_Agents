"""Enriched / Not enriched yet: the companies your organisation has enriched, the same date the row's "Enriched" mark shows (tester, 13 Dec)."""
from datetime import datetime

import httpx
import pytest


@pytest.mark.db
async def test_the_enriched_filter_finds_what_your_team_enriched_and_only_for_your_team(db):
    from sqlalchemy import select

    from app.core.tenancy import org_scope
    from app.main import app
    from app.models.models import BusinessRecord, LeadAccount
    from app.services import business_records as BR
    from tests.conftest import make_user

    await BR.bulk_upsert(db, source_id="ds_companies_house", rows=[
        {"name": f"ENRICHTEST {n} LTD", "postcode": f"OX4 2A{n}", "status": "Active", "registration_number": f"0200000{n}"} for n in (1, 2, 3)])
    await db.commit()
    recs = {r.name: r.id for r in (await db.execute(select(BusinessRecord).where(BusinessRecord.name.like("ENRICHTEST%")))).scalars()}
    _, token = await make_user(db, "en1", "Admin", org_id="org_acme")
    _, other = await make_user(db, "en2", "Admin", org_id="org_other")

    def client(t):
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", headers={"Authorization": f"Bearer {t}"})

    async with client(token) as c, client(other) as o:
        for n in (1, 2):
            r = await c.post("/api/leads/accounts", json={"accounts": [{"name": f"Enrichtest {n}", "business_record_id": recs[f"ENRICHTEST {n} LTD"]}]})
            assert r.status_code == 200
        with org_scope("org_acme"):  # 1 researched, 2 checked by Enrich contact; 3 is not saved at all
            await db.execute(LeadAccount.__table__.update().where(LeadAccount.business_record_id == recs["ENRICHTEST 1 LTD"]).values(researched_at=datetime(2026, 12, 13)))
            await db.execute(LeadAccount.__table__.update().where(LeadAccount.business_record_id == recs["ENRICHTEST 2 LTD"]).values(verification={"checked_at": "2026-12-13T10:00:00Z"}))
            await db.commit()

        async def names(cl, enriched):
            BR._COUNTS.clear()
            got = (await cl.post("/api/leads/search", json={"filters": {"name_contains": "enrichtest", "enriched": enriched}})).json()
            return sorted(x["name"] for x in got["companies"])

        assert await names(c, "only") == ["ENRICHTEST 1 LTD", "ENRICHTEST 2 LTD"]
        assert await names(c, "not") == ["ENRICHTEST 3 LTD"]
        assert await names(o, "only") == []  # another organisation's enrichment is theirs
    assert BR.normalize_filters({"name_contains": "x", "enriched": "only"})["enriched"] == "only"
    assert "enriched" not in BR.normalize_filters({"name_contains": "x", "enriched": "maybe"})


def test_enriched_alone_is_a_short_list_not_the_whole_register():
    """Chosen alone, it ran the whole register's opening list and timed out (13 Dec): like "In my lists", it is already small."""
    from app.services import business_records as BR

    assert BR.with_default_browse({"enriched": "only"}) == ({"enriched": "only"}, False)
    assert BR.with_default_browse({"enriched": "not"})[1] is True  # "not enriched yet" alone is most of the register
