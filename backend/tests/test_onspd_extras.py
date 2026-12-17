"""The ONS Postcode Directory: deprivation and urban/rural per postcode, map points and drawn areas read from our own table."""
import io
import zipfile

import pytest
from sqlalchemy import select

from app.models.models import BusinessRecord, PostcodeLookup
from app.services import business_records as BR
from app.services import geocoding
from app.services import registry_feeds as RF

HEADER = "pcds,doterm,cty26cd,lad26cd,wd26cd,rgn26cd,ctry26cd,lat,long,imd20ind,imd25ind,ruc01ind,ruc11ind,ruc21ind\n"
ROWS = [
    "BN1 1AA,,E99999999,E06000043,E05000001,E12000008,E92000001,50.8225,-0.1372,100,1,5,C1,UN1",
    "BN9 9ZZ,,E10000011,E07000063,E05000002,E12000008,E92000001,50.7900,0.0500,30000,33755,7,E1,RSN1",
    "CF10 1AA,,W99999999,W06000015,W05000001,W99999999,W92000004,51.4800,-3.1800,900,960,5,C1,UF1",
    "EH1 1AA,,S99999999,S12000036,S13000001,S99999999,S92000003,55.9500,-3.1900,698,0,1,1,5",
    "BT1 1AA,,N99999999,N09000003,N08000001,N99999999,N92000002,54.6000,-5.9300,89,0,A,,",
    "BT99 9ZZ,,N99999999,N09000003,N08000001,N99999999,N92000002,99.999999,0.000000,0,0,,,",
    "BN1 9XX,201001,E99999999,E06000043,E05000001,E12000008,E92000001,50.8,-0.1,1,1,5,C1,UN1",
]


def _zip(tmp_path):
    path = tmp_path / "onspd.zip"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("Data/ONSPD_NOV_2026_UK.csv", HEADER + "\n".join(ROWS) + "\n")
        z.writestr("Documents/LAD Local Authority District names and codes UK as at 04_25.csv",
                   "LAD25CD,LAD25NM,LAD25NMW\nE06000043,Brighton and Hove,\nE07000063,Lewes,\nW06000015,Cardiff,Caerdydd\n")
    return str(path)


def test_decile_is_ranked_within_its_own_country():
    assert RF.imd_decile("E92000001", "1", "") == 1
    assert RF.imd_decile("E92000001", "33755", "") == 10
    assert RF.imd_decile("W92000004", "960", "") == 6
    assert RF.imd_decile("S92000003", "0", "698") == 2  # Scotland has no 2025 rank: its 2020 index is used
    assert RF.imd_decile("N92000002", "", "89") == 1
    assert RF.imd_decile("L93000001", "0", "0") is None
    assert RF.imd_decile("E92000001", "99999", "") is None


def test_urban_or_rural_per_country():
    assert RF.area_kind("E92000001", "UN1", "", "") == "urban"
    assert RF.area_kind("W92000004", "RLF1", "", "") == "rural"
    assert RF.area_kind("E92000001", "", "D1", "") == "rural"
    assert RF.area_kind("S92000003", "4", "", "") == "urban"
    assert RF.area_kind("S92000003", "5", "", "") == "rural"
    assert RF.area_kind("N92000002", "", "", "E") == "urban"
    assert RF.area_kind("N92000002", "", "", "G") == "rural"
    assert RF.area_kind("M83000003", "ZZZ9", "", "") == ""


def test_council_names_file_of_the_2026_release_is_read():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("Documents/LAD Local Authority District names and codes UK as at 04_25.csv", "LAD25CD,LAD25NM,LAD25NMW\nE06000043,Brighton and Hove,\n")
        z.writestr("Documents/ITL125_ITL225_ITL325_LAU125_LAD24_UK_LU.csv", "LAD24CD,LAD24NM\nE06000043,Wrong\n")
    buf.seek(0)
    assert RF._la_names(zipfile.ZipFile(buf)) == {"E06000043": "Brighton and Hove"}


def test_area_filters_are_cleaned():
    out = BR.normalize_filters({"area_kind": "Rural", "imd_deciles": [1, "2", 11, "x"]})
    assert out["area_kind"] == "rural" and out["imd_deciles"] == [1, 2]
    assert "imd_deciles" not in BR.normalize_filters({"imd_deciles": list(range(1, 11))})  # all ten is no filter
    assert "area_kind" not in BR.normalize_filters({"area_kind": "suburban"})


@pytest.mark.db
async def test_the_2026_file_loads_names_deciles_and_rural(db, tmp_path):
    await RF.load_onspd(path=_zip(tmp_path), prefix="ALL")
    rows = {r.postcode: r for r in (await db.execute(select(PostcodeLookup))).scalars().all()}
    assert set(rows) == {"BN1 1AA", "BN9 9ZZ", "CF10 1AA", "EH1 1AA", "BT1 1AA", "BT99 9ZZ"}  # the closed postcode is left out
    bn = rows["BN1 1AA"]
    assert (bn.local_authority, bn.region, bn.country, bn.imd_decile, bn.area_kind) == ("Brighton and Hove", "E12000008", "E92000001", 1, "urban")
    assert rows["BN9 9ZZ"].county == "E10000011" and rows["BN9 9ZZ"].area_kind == "rural" and rows["BN9 9ZZ"].imd_decile == 10
    assert rows["EH1 1AA"].imd_decile == 2 and rows["EH1 1AA"].area_kind == "rural"
    assert rows["BT1 1AA"].area_kind == "urban"
    assert rows["BT99 9ZZ"].lat is None and rows["BT99 9ZZ"].lng is None  # the file's 99.999999 means "no grid reference"


@pytest.mark.db
async def test_points_come_from_the_postcode_table_before_postcodes_io(db, tmp_path, monkeypatch):
    await RF.load_onspd(path=_zip(tmp_path), prefix="ALL")
    asked = []

    async def fake_post(path, payload):
        asked.extend(payload.get("postcodes") or [])
        return {"result": [{"query": "RG1 1AA", "result": {"latitude": 51.45, "longitude": -0.97}}]}

    monkeypatch.setattr(geocoding, "_post", fake_post)
    out = await geocoding.geocode(db, ["bn11aa", "RG1 1AA", "BT99 9ZZ"])
    assert out["BN1 1AA"] == (50.8225, -0.1372)
    assert out["RG1 1AA"] == (51.45, -0.97)
    assert "BN1 1AA" not in asked and "RG1 1AA" in asked and "BT99 9ZZ" in asked  # no point in the file: still asked outside


@pytest.mark.db
async def test_a_drawn_area_reads_districts_locally_once_the_whole_file_is_in(db, tmp_path, monkeypatch):
    await RF.load_onspd(path=_zip(tmp_path), prefix="ALL")
    geocoding._OUTCODE_CACHE.clear()

    async def ready():
        return True

    async def no_remote(*a, **k):
        raise AssertionError("postcodes.io must not be asked")

    monkeypatch.setattr(geocoding, "local_postcodes_ready", ready)
    monkeypatch.setattr(geocoding, "_post", no_remote)
    monkeypatch.setattr(geocoding, "_get", no_remote)
    brighton = geocoding.clean_polygon([[50.80, -0.16], [50.80, -0.11], [50.84, -0.11], [50.84, -0.16]])
    assert await geocoding.outcodes_for_area(brighton) == ["BN1"]


@pytest.mark.db
async def test_an_area_the_table_does_not_cover_falls_back_to_postcodes_io(db, monkeypatch):
    geocoding._OUTCODE_CACHE.clear()

    async def ready():
        return True

    async def fake_post(path, payload):
        return {"result": [{"result": [{"outcode": "RG1"}]}]}

    async def fake_get(path, params):
        return {"result": []}

    monkeypatch.setattr(geocoding, "local_postcodes_ready", ready)
    monkeypatch.setattr(geocoding, "_post", fake_post)
    monkeypatch.setattr(geocoding, "_get", fake_get)
    reading = geocoding.clean_polygon([[51.40, -1.05], [51.40, -0.90], [51.50, -0.90], [51.50, -1.05]])
    assert await geocoding.outcodes_for_area(reading) == ["RG1"]


@pytest.mark.db
async def test_search_by_urban_rural_and_deprivation(db, tmp_path):
    await RF.load_onspd(path=_zip(tmp_path), prefix="ALL")
    for i, (name, pc) in enumerate([("City Ltd", "BN1 1AA"), ("Village Ltd", "BN9 9ZZ"), ("Cardiff Ltd", "CF10 1AA")]):
        db.add(BusinessRecord(id=f"biz_{i}", identity_hash=f"h{i}", name=name, postcode=pc, status="Active", confidence_tier="verified_registry"))
    await db.commit()

    async def names(filters):
        out = await BR.search_filtered(db, {"postcode_prefixes": ["BN", "CF"], **filters}, limit=10)
        return sorted(r.name for r in (out["rows"] if isinstance(out, dict) else out[0]))

    assert await names({"area_kind": "rural"}) == ["Village Ltd"]
    assert await names({"area_kind": "urban"}) == ["Cardiff Ltd", "City Ltd"]
    assert await names({"imd_deciles": [1, 2]}) == ["City Ltd"]
    assert await names({"area_kind": "urban", "imd_deciles": [5, 6]}) == ["Cardiff Ltd"]
