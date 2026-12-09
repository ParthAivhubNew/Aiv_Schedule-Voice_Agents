"""AI-8: head offices, holding, dormant and residents' management companies are left out unless asked for."""
import pytest

from app.services import business_records as BR
from app.services import lead_filters


def test_the_chip_and_the_ways_to_ask():
    assert "Excluding head offices, holding & dormant" in lead_filters.describe({"status": "Active"})
    assert "Excluding head offices, holding & dormant" not in lead_filters.describe({"include_holding": True, "status": "Active"})
    assert BR.wants_holding({"sic_codes": ["70100"]}) and BR.wants_holding({"keyword": ["holding companies"]}) and BR.wants_holding({"size_bands": ["dormant"]})
    assert not BR.wants_holding({"sic_codes": ["43210"], "postcode_prefixes": ["OX"]})
    assert BR.normalize_filters({"include_holding": True})["include_holding"] is True


@pytest.mark.db
async def test_they_are_left_out_by_default_and_come_back_when_asked(db):
    from app.models.models import BusinessRecord

    def rec(i, name, sic, band=None):
        return BusinessRecord(id=f"dx{i}", identity_hash=f"dxh{i}", name=name, status="Active", postcode="OX1 1AA", sic_codes=sic, size_band=band,
                              sic_text="", industry="", region="Oxford", website="", email="", phone="")

    db.add_all([rec(1, "Oxford Electrics Ltd", "|43210|"), rec(2, "Oxford Group Head Office Ltd", "|70100|"), rec(3, "Oxford Holdings Ltd", "|64209|"),
                rec(4, "Oxford Residents Management Ltd", "|98000|"), rec(5, "Oxford Dormant Ltd", "|99999|", "dormant"),
                rec(6, "Oxford Mixed Ltd", "|43210|70100|")])
    await db.commit()
    names = lambda out: sorted(r.name for r in out["rows"])  # noqa: E731
    base = {"postcode_prefixes": ["OX"]}
    out = await BR.search_filtered(db, base, limit=50, stats=False)
    assert names(out) == ["Oxford Electrics Ltd", "Oxford Mixed Ltd"]  # a side activity of head office does not leave a company out
    out = await BR.search_filtered(db, {**base, "include_holding": True}, limit=50, stats=False)
    assert len(names(out)) == 6
