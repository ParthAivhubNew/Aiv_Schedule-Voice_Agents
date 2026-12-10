"""N-3: companies already contacted, or in a campaign, are left out of a search unless the person asks for them."""
from datetime import datetime, timedelta

import pytest

from app.services import business_records as BR
from app.services import lead_filters


def test_the_chip_and_the_ways_to_ask():
    assert "Excluding companies contacted in the last 90 days or in a campaign" in lead_filters.describe({"status": "Active"})
    assert "Excluding companies contacted in the last 30 days or in a campaign" in lead_filters.describe({"contacted_days": 30})
    assert not any("contacted in the last" in c for c in lead_filters.describe({"include_contacted": True}))
    assert BR.normalize_filters({"include_contacted": True})["include_contacted"] is True
    assert BR.normalize_filters({"contacted_days": "30"})["contacted_days"] == 30
    assert "contacted_days" not in BR.normalize_filters({"contacted_days": 90})
    assert "contacted_days" not in BR.normalize_filters({"contacted_days": "soon"})


@pytest.mark.db
async def test_contacted_and_campaign_companies_are_left_out_and_come_back_when_asked(db):
    from app.models.models import BusinessRecord, ContactStatus, EmailCampaign, EmailEnrollment, LeadAccount
    from app.core import tenancy

    def rec(i, name):
        return BusinessRecord(id=f"cx{i}", identity_hash=f"cxh{i}", name=name, status="Active", postcode="OX1 1AA", sic_codes="|43210|", size_band=None,
                              sic_text="", industry="", region="Oxford", website="", email="", phone="")

    db.add_all([rec(1, "Fresh Electrics Ltd"), rec(2, "Called Last Week Ltd"), rec(3, "Called Long Ago Ltd"), rec(4, "In A Campaign Ltd"), rec(5, "Asked Not To Ltd")])
    await db.commit()
    org = tenancy.current_org()
    now = datetime.utcnow()
    db.add_all([
        ContactStatus(org_id=org, business_id="cx2", contacted=True, last_activity_at=now - timedelta(days=5)),
        ContactStatus(org_id=org, business_id="cx3", contacted=True, last_activity_at=now - timedelta(days=200)),
        ContactStatus(org_id=org, business_id="cx5", dnc=True),
        LeadAccount(id="cxl4", name="In A Campaign Ltd", business_record_id="cx4"),
    ])
    await db.commit()
    db.add(EmailCampaign(id="cxc", name="Test campaign"))
    await db.commit()
    db.add(EmailEnrollment(id="cxe4", campaign_id="cxc", lead_id="cxl4", email="a@b.co", status="active"))
    await db.commit()

    names = lambda out: sorted(r.name for r in out["rows"])  # noqa: E731
    base = {"postcode_prefixes": ["OX"]}
    out = await BR.search_filtered(db, base, limit=50, stats=False)
    assert names(out) == ["Called Long Ago Ltd", "Fresh Electrics Ltd"]
    out = await BR.search_filtered(db, {**base, "contacted_days": 365}, limit=50, stats=False)
    assert names(out) == ["Fresh Electrics Ltd"]
    out = await BR.search_filtered(db, {**base, "include_contacted": True}, limit=50, stats=False)
    assert names(out) == ["Called Last Week Ltd", "Called Long Ago Ltd", "Fresh Electrics Ltd", "In A Campaign Ltd"]

