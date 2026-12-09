"""F-4: SIC 2007 only in the picker, old codes still found, every row has a town, the row says which address it is."""
import pytest

from app.services import business_records as BR
from app.services import industry_index as II
from app.services import lead_filters


def test_picker_offers_only_sic_2007_codes():
    terms = II.build_terms([("4533 - Plumbing", 40), ("43220 - Plumbing and heating installation", 900), ("9999 - Unknown old class", 5), ("69201 - Accounting", 7)])
    codes = {t["code"]: t["n"] for t in terms if t["k"] == "sic"}
    assert codes == {"43220": 940, "69201": 7}  # 4533 folded into 43220; an unmapped four-digit code is not offered
    stored = [{"k": "sic", "code": "4533", "label": "Plumbing", "n": 3}, {"k": "type", "label": "Charity", "n": 2}]
    assert [t.get("code") for t in II.modernise(stored) if t["k"] == "sic"] == ["43220"]


def test_a_typed_old_code_is_searched_as_the_new_one():
    assert BR.normalize_filters({"sic_codes": ["4533"]})["sic_codes"] == ["43220"]


@pytest.mark.db
async def test_old_codes_are_found_by_the_new_one_and_rows_get_a_town(db):
    from app.models.models import BusinessRecord
    from app.services import town_fill

    def rec(i, name, sic, region, pc="OX4 1GB"):
        return BusinessRecord(id=f"tf{i}", identity_hash=f"tfh{i}", name=name, status="Active", postcode=pc, sic_codes=sic, sic_text="", industry="", region=region,
                              website="", email="", phone="", registration_number=f"0000000{i}")

    db.add_all([rec(1, "New Code Plumbing", "|43220|", "Oxford"), rec(2, "Old Code Plumbing", "|4533|", "Oxford"), rec(3, "No Town Ltd", "|43220|", "", "OX4 2AB")])
    await db.commit()
    out = await BR.search_filtered(db, {"sic_codes": ["43220"], "postcode_prefixes": ["OX"]}, limit=50, stats=False)
    assert sorted(r.name for r in out["rows"]) == ["New Code Plumbing", "No Town Ltd", "Old Code Plumbing"]
    cards = await town_fill.fill(db, [lead_filters.card(r) for r in out["rows"]])
    by = {c["name"]: c for c in cards}
    assert by["No Town Ltd"]["region"] == "Oxford" and by["No Town Ltd"]["region_derived"] is True  # the town most OX4 companies carry
    assert "region_derived" not in by["New Code Plumbing"]
    assert by["New Code Plumbing"]["address_kind"] == "Registered office"


@pytest.mark.db
async def test_postcode_search_also_matches_the_trading_postcode_and_dormant_status_is_left_out(db):
    from app.models.models import BusinessRecord

    def rec(i, name, pc, trading=None, status="Active"):
        return BusinessRecord(id=f"tp{i}", identity_hash=f"tph{i}", name=name, status=status, postcode=pc, trading_postcode=trading, sic_codes="|43220|", sic_text="",
                              industry="", region="X", website="", email="", phone="")

    db.add_all([rec(1, "Registered In OX Ltd", "OX1 1AA"), rec(2, "Trades In OX Ltd", "EC1A 1BB", trading="OX2 3CD"), rec(3, "Elsewhere Ltd", "LS1 4AP"),
                rec(4, "Dormant Status Ltd", "OX1 2AB", status="Dormant")])
    await db.commit()
    out = await BR.search_filtered(db, {"postcode_prefixes": ["OX"], "status": "any"}, limit=50, stats=False)
    assert sorted(r.name for r in out["rows"]) == ["Registered In OX Ltd", "Trades In OX Ltd"]
    row = next(r for r in out["rows"] if r.name == "Trades In OX Ltd")
    card = lead_filters.card(row)
    assert card["postcode"] == "OX2 3CD" and card["address_kind"] == "Trading address"
