"""D-1: sole traders by town and postcode. Register rows carry a council name ("Brighton and Hove") or no town, so a town search also reads
the town's postcode districts for rows with no company number; a postcode search skips trading_postcode while its index is missing."""
import json

import pytest
from sqlalchemy import and_, select
from sqlalchemy.dialects import postgresql

from app.models.models import BusinessRecord as B
from app.services import business_records as BR
from app.services import lead_filters as LF
from app.services import search_guard as SG


def sql(f):
    conds = BR._filter_conditions(BR.normalize_filters(f) | {k: v for k, v in f.items() if k.startswith("_")})
    return str(select(B.id).where(and_(*conds)).compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}))


def test_a_town_reaches_register_rows_through_its_districts():
    plain = sql({"towns": ["Brighton"], "legal_form": "sole"})
    assert "BN1 %" not in plain
    wide = sql({"towns": ["Brighton"], "legal_form": "sole", "_town_districts": ["BN1", "BN2"]})
    assert "BN1 %" in wide and "BN2 %" in wide and "ILIKE 'Brighton'" in wide


def test_a_postcode_search_skips_trading_postcode_only_while_its_index_is_missing(monkeypatch):
    monkeypatch.setattr(BR, "_TRADING_IX", [0.0, None])
    assert "trading_postcode" in sql({"postcode_prefixes": ["BN1"]})
    monkeypatch.setattr(BR, "_TRADING_IX", [0.0, False])
    assert "trading_postcode" not in sql({"postcode_prefixes": ["BN1"]})
    monkeypatch.setattr(BR, "_TRADING_IX", [0.0, True])
    assert "trading_postcode" in sql({"postcode_prefixes": ["BN1"]})


def test_sole_traders_with_no_place_ask_where():
    out = SG.guard("sole traders only", {"legal_form": "sole", "status": "Active"})
    assert out.clarify and "town or a postcode" in out.clarify["question"]
    assert not SG.guard("sole traders in Brighton", {"legal_form": "sole", "towns": ["Brighton"]}).clarify
    assert not SG.guard("sole traders in BN1", {"legal_form": "sole", "postcode_prefixes": ["BN1"]}).clarify


def _biz(**kw):
    return B(**{"identity_hash": kw["id"], "status": "Active", **kw})


def test_each_row_names_its_register():
    src = lambda *ids: [{"source_id": i} for i in ids]  # noqa: E731
    assert LF.register_of(_biz(id="a", name="Corner Cafe", registration_number="", sources=src("ds_food_hygiene"))) == "Food hygiene register"
    assert LF.register_of(_biz(id="b", name="Jo Bloggs", registration_number="ICO-ZA1", sources=src("ds_ico"))) == "ICO register"
    assert LF.register_of(_biz(id="c", name="Acme Ltd", registration_number="01234567", sources=src("ds_companies_house", "ds_ico"))) == ""
    assert LF.register_of(_biz(id="d", name="Web Find", registration_number="", sources=src("llm_web_search"))) == ""


@pytest.mark.db
async def test_sole_traders_in_brighton_are_found(db):
    BR._TOWN_DISTRICTS.clear()
    food = json.loads(json.dumps([{"source_id": "ds_food_hygiene", "source_type": "bulk_csv"}]))
    ch = json.loads(json.dumps([{"source_id": "ds_companies_house", "source_type": "bulk_csv"}]))
    rows = [_biz(id=f"ch{i}", name=f"Brighton Co {i} Ltd", registration_number=f"0000000{i}", postcode=f"BN1 {i}AA", region="BRIGHTON", sources=ch)
            for i in range(6)]
    rows += [_biz(id=f"hv{i}", name=f"Hove Co {i} Ltd", registration_number=f"1000000{i}", postcode=f"BN3 {i}AA", region="HOVE", sources=ch) for i in range(6)]
    rows += [_biz(id="cafe", name="Corner Cafe", registration_number="", postcode="BN1 9JQ", region="Brighton and Hove", sources=food),
             _biz(id="hovecafe", name="Hove Cafe", registration_number="", postcode="BN3 1AB", region="Brighton and Hove", sources=food),
             _biz(id="far", name="Leeds Cafe", registration_number="", postcode="LS1 1AA", region="Leeds", sources=food)]
    db.add_all(rows)
    await db.commit()
    assert await BR.town_districts(db, "Brighton") == ["BN1"]
    out = await BR.search_filtered(db, {"towns": ["Brighton"], "legal_form": "sole"}, apply_policy=False, stats=False)
    assert [r.id for r in out["rows"]] == ["cafe"] and out["total"] == 1
    companies = await BR.search_filtered(db, {"towns": ["Brighton"], "legal_form": "company"}, apply_policy=False, stats=False)
    assert {r.id for r in companies["rows"]} == {f"ch{i}" for i in range(6)}  # companies still match by their own filed town only
