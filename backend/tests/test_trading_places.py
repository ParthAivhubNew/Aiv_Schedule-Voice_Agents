"""D-20: a company is searched and shown where it trades, and a registered office that belongs to somebody else says so."""
from types import SimpleNamespace

import pytest

from app.services import business_records as BR
from app.services import lead_filters
from app.services import trading_places as T


def _biz(name="Acme Care Ltd", address="1 High Street, Slough, SL1 1AA", number="12345678", postcode="SL1 1AA", region="SLOUGH", raw=None, trading=None, sources=()):
    return SimpleNamespace(name=name, address=address, registration_number=number, postcode=postcode, region=region, raw_data=raw or {}, trading_postcode=trading,
                           sources=[{"source_id": s} for s in sources])


@pytest.mark.parametrize("name,address,marked", [
    ("Supply Hive Berkshire Ltd", "C/O TaxAssist Accountants, 5 High Street, Slough, SL1 1AA", True),
    ("Azraeesa Ltd", "c/o Abacus, 1 Bath Road, Slough, SL1 3UA", True),
    ("Lychgate House Care Ltd", "Business Ledger Limited, 12 Station Road, Slough, SL1 1AA", True),
    ("Acme Ltd", "Care of J Smith, 4 Mill Lane, Leeds, LS1 4AP", True),
    ("Acme Ltd", "Brown & Co Chartered Accountants, 4 Mill Lane, Leeds, LS1 4AP", True),
    ("Smith & Co Accountants Limited", "Smith & Co Accountants, 4 Mill Lane, Leeds, LS1 4AP", False),
    ("Acme Limited", "Acme Limited, 4 Mill Lane, Leeds, LS1 4AP", False),
    ("Acme Ltd", "Unit 4 Company House Lane, Leeds, LS1 4AP", False),
    ("Acme Ltd", "Coop Street, Accord Road, Leeds, LS1 4AP", False),
])
def test_somebody_elses_address_is_marked(name, address, marked):
    seen = T.view(_biz(name, address))
    assert (seen["address_kind"], seen["address_note"]) == ("Registered office", T.NOTE if marked else "")


def test_the_care_of_line_companies_house_keeps_apart_counts_too():
    for key in ("RegAddress.CareOf", " RegAddress.CareOf"):
        assert T.view(_biz(raw={"ds_companies_house": {key: "ABACUS"}}))["address_note"] == T.NOTE


def test_a_trading_address_brings_its_own_town_and_keeps_the_registered_office():
    held = {"postcode": "RG12 7RX", "address": "Crossfell, Bracknell, RG12 7RX", "town": "Bracknell", "source": "ds_cqc"}
    seen = T.view(_biz(address="C/O Someone, Slough, SL1 1AA", raw={"trading_address": held}, trading="RG12 7RX"))
    assert (seen["region"], seen["postcode"], seen["address_kind"], seen["address_note"]) == ("Bracknell", "RG12 7RX", "Trading address", "")
    assert seen["registered_address"].startswith("C/O Someone") and seen["address_source"] == "the CQC register"


def test_a_register_premises_with_no_company_number_is_a_trading_address():
    assert T.view(_biz(number="", sources=["ds_food_hygiene"]))["address_kind"] == "Trading address"
    assert T.view(_biz(number="", sources=["ds_ico"]))["address_kind"] == ""


@pytest.mark.parametrize("provider,place,company,same", [
    ("Windsar Care Limited", "Heathlands Care Centre", "WINDSAR CARE HEATHLANDS LTD", True),
    ("Windsar Care Limited", "Heathlands Care Centre", "WINDSAR CARE CENTRE LIMITED", False),
    ("Windsar Care Limited", "Heathlands Care Centre", "WINDSAR CARE HOMES EGHAM LTD", False),
    ("Windsar Care Limited", "Heathlands Care Centre", "HEATHLANDS CARE HOME (CHINGFORD) LIMITED", False),
    ("Windsar Care Limited", "Care Home", "WINDSAR CARE HOMES LTD", False),
    ("Oak Group Ltd", "St Mary's Nursing Home", "Oak Group St Marys Ltd", True),
])
def test_a_group_company_named_after_the_place(provider, place, company, same):
    assert T.is_sister(provider, place, company) is same


def test_the_registers_address_is_written_tidily():
    got = T._site("ds_cqc", {"Address": "Crossfell,Bracknell", "Postcode": "RG12 7RX", "Local authority": "Bracknell Forest"})
    assert (got["address"], got["town"]) == ("Crossfell, Bracknell, RG12 7RX", "Bracknell")


def _site(pc, source="ds_cqc"):
    return {"postcode": pc, "address": f"x, {pc}", "town": "", "source": source}


@pytest.mark.parametrize("sites,sic,want", [
    ([_site("RG12 7RX")], "", "RG12 7RX"),
    ([_site("RG12 7RX"), _site("RG12 7RX", "ds_food_hygiene")], "|87300|", "RG12 7RX"),
    ([_site("RG12 7RX"), _site("RG14 1AA")], "", None),
    ([_site("RG12 7RX"), _site("SL1 1AA")], "", "SL1 1AA"),
    ([_site("SN1 1AA", "ds_food_hygiene")], "|64191|", None),
    ([_site("SN1 1AA", "ds_food_hygiene")], "|56101|", "SN1 1AA"),
    ([_site("SN1 1AA", "ds_food_hygiene")], "", None),
])
def test_one_place_is_an_answer_and_several_are_not(sites, sic, want):
    assert (T.choose("SL1 1AA", sites, sic) or {}).get("postcode") == want


@pytest.mark.parametrize("text,want", [
    ("Visit us at 12 Mill Lane, Bracknell, RG12 7RX. Call today", "RG12 7RX"),
    ("Registered office: 1 High Street, Slough, SL1 1AA", None),
    ("Visit us at 12 Mill Lane, Bracknell, RG12 7RX. Registered office 1 High Street, Slough SL1 1AA", "RG12 7RX"),
    ("Bracknell RG12 7RX and Newbury RG14 1AA", None),
    ("Complain to the ICO, Wycliffe House, SK9 5AF. Find us: 12 Mill Lane, Bracknell, RG12 7RX", "RG12 7RX"),
    ("No address here", None),
])
def test_the_companys_own_site(text, want):
    assert (T.from_pages(_biz(), [{"url": "https://a.co.uk", "text": text}]) or {}).get("postcode") == want


def test_a_site_never_replaces_a_register():
    held = {"postcode": "RG12 7RX", "address": "x", "source": "ds_cqc"}
    biz = _biz(raw={"trading_address": held}, trading="RG12 7RX")
    T.keep_from_site(biz, [{"url": "u", "text": "Visit 1 Mill Lane, Leeds, LS1 4AP. Company number 12345678"}])
    assert biz.trading_postcode == "RG12 7RX"


@pytest.mark.parametrize("proof,kept", [
    ("", None), ("Company number 12345678", "LS1 4AP"), ("Registered office: 1 High Street, Slough SL1 1AA", "LS1 4AP"), ("Call 0123456789", None),
])
def test_a_site_counts_only_when_it_names_the_company(proof, kept):
    biz = _biz()
    T.keep_from_site(biz, [{"url": "u", "text": f"Visit 1 Mill Lane, Leeds, LS1 4AP. {proof}"}])
    assert biz.trading_postcode == kept


SIC = "87300 - Residential care activities for the elderly and disabled"


def _company(number, name, town, postcode, address, sic=SIC):
    return {"name": name, "registration_number": number, "sic_text": sic, "industry": sic, "region": town, "postcode": postcode, "address": address, "status": "Active",
            "incorporation_date": "06/06/2022", "company_category": "Private Limited Company", "raw": {"CompanyNumber": number}}


def _care(name, provider, address, postcode, council):
    return {"name": name, "address": f"{address}, {postcode}", "postcode": postcode, "region": council, "industry": "Residential homes", "status": "Active",
            "raw": {"Name": name, "Provider name": provider, "Address": address, "Postcode": postcode, "Local authority": council}}


async def _seed(db):
    from sqlalchemy import text

    await BR.bulk_upsert(db, source_id="ds_companies_house", rows=[
        _company("10000001", "Windsar Care Heathlands Ltd", "SLOUGH", "SL1 1AA", "1 High Street, Slough, SL1 1AA"),
        _company("10000002", "Many Homes Ltd", "SLOUGH", "SL1 1AB", "2 High Street, Slough, SL1 1AB"),
        _company("10000003", "Plain Care Ltd", "SLOUGH", "SL1 1AC", "3 High Street, Slough, SL1 1AC"),
        _company("10000004", "Branches Care Ltd", "SLOUGH", "SL1 1AD", "4 High Street, Slough, SL1 1AD"),
        *[_company(f"2000000{i}", f"Shared {i} Ltd", "READING", "RG1 1AA", "Office 1, 9 King Street, Reading, RG1 1AA") for i in range(10)],
        *[_company(f"3000000{i}", f"Bracknell Care {i} Ltd", "BRACKNELL", "RG12 1AA", f"{i} Broadway, Bracknell, RG12 1AA") for i in range(6)],
    ])
    await BR.bulk_upsert(db, source_id="ds_cqc", match_companies=True, rows=[
        _care("Heathlands", "Windsar Care Heathlands Limited", "Crossfell, Bracknell", "RG12 7RX", "Bracknell Forest"),
        _care("Home One", "Many Homes Limited", "1 A Road, Bracknell", "RG12 7RY", "Bracknell Forest"),
        _care("Home Two", "Many Homes Limited", "1 B Road, Newbury", "RG14 1AA", "West Berkshire"),
        _care("Branches Care Ltd", "Branches Care Limited", "1 C Road, Bracknell", "RG12 7RZ", "Bracknell Forest"),
        _care("Branches Care Ltd", "Branches Care Limited", "1 D Road, Newbury", "RG14 1AB", "West Berkshire"),
    ])
    await db.commit()
    BR._TOWN_DISTRICTS.clear(), BR._DISTRICTS.clear(), T._SHARED.clear()
    BR._TRADING_IX[:] = [0.0, None]
    await db.execute(text("SELECT 1"))


async def _names(db, **f):
    return {r.name for r in (await BR.search_filtered(db, f, limit=50, broaden=False))["rows"] if r.registration_number}


@pytest.mark.db
async def test_a_company_is_found_where_it_trades(db):
    await _seed(db)
    everyone = {"Windsar Care Heathlands Ltd", "Many Homes Ltd", "Plain Care Ltd", "Branches Care Ltd"}
    assert await _names(db, towns=["Slough"]) == everyone
    counts = await T.refresh()
    assert counts["set"] == 1 and counts["several"] == 2
    again = await T.refresh()
    assert again["set"] == 0 and again["cleared"] == 0
    db.expire_all()
    rest = everyone - {"Windsar Care Heathlands Ltd"}
    assert await _names(db, towns=["Slough"]) == rest
    assert await _names(db, postcode_prefixes=["SL1"]) == rest
    assert await _names(db, near={"postcode": "SL1 1AA", "miles": 1, "districts": ["SL1"]}) == rest
    assert "Windsar Care Heathlands Ltd" in await _names(db, towns=["Bracknell"])
    assert await _names(db, postcode_prefixes=["RG12 7"]) == {"Windsar Care Heathlands Ltd"}
    assert "Windsar Care Heathlands Ltd" not in await _names(db, postcode_prefixes=["RG", "SL"], not_towns=["Bracknell"])
    assert "Windsar Care Heathlands Ltd" in await _names(db, postcode_prefixes=["RG", "SL"], not_towns=["Slough"])


@pytest.mark.db
async def test_councils_follow_the_trading_address_and_a_new_register_file_keeps_it(db):
    from app.models.models import PostcodeLookup

    await _seed(db)
    db.add_all([PostcodeLookup(postcode="SL1 1AA", district="SL1", local_authority="Slough"), PostcodeLookup(postcode="SL1 1AC", district="SL1", local_authority="Slough"),
                PostcodeLookup(postcode="RG12 7RX", district="RG12", local_authority="Bracknell Forest")])
    await db.commit()
    await T.refresh()
    await BR.bulk_upsert(db, source_id="ds_companies_house", rows=[_company("10000001", "Windsar Care Heathlands Ltd", "SLOUGH", "SL1 1AA", "1 High Street, Slough, SL1 1AA")])
    await db.commit()
    db.expire_all()
    assert await _names(db, local_authorities=["Slough"], sector=["care"]) == {"Plain Care Ltd"}
    assert await _names(db, local_authorities=["Bracknell Forest"], sector=["care"]) == {"Windsar Care Heathlands Ltd"}


@pytest.mark.db
async def test_nobody_is_lost_while_the_trading_index_is_missing(db, monkeypatch):
    await _seed(db)
    await T.refresh()
    db.expire_all()

    async def no_check(_db):
        return None

    monkeypatch.setattr(BR, "_check_trading_index", no_check)
    monkeypatch.setattr(BR, "_TRADING_IX", [0.0, False])
    assert "Windsar Care Heathlands Ltd" in await _names(db, towns=["Slough"])
    assert "Windsar Care Heathlands Ltd" in await _names(db, postcode_prefixes=["SL1"])


@pytest.mark.db
async def test_an_address_many_companies_share_is_marked(db):
    from sqlalchemy import select

    await _seed(db)
    rows = (await db.execute(select(BR.BusinessRecord).where(BR.BusinessRecord.registration_number.in_(["20000001", "10000003"])))).scalars().all()
    cards = {c["name"]: c for c in await T.mark_shared(db, [lead_filters.card(r) for r in rows])}
    assert cards["Shared 1 Ltd"]["address_note"] == T.NOTE and cards["Plain Care Ltd"]["address_note"] == ""
    assert next(lead_filters.card(r) for r in rows if r.name == "Shared 1 Ltd")["address_note"] == T.NOTE


@pytest.mark.db
async def test_a_company_joined_before_every_branch_was_kept_is_left_alone(db):
    from sqlalchemy import text

    await _seed(db)
    await db.execute(text("UPDATE business_records SET raw_data = CAST(CAST(raw_data AS jsonb) - 'sites' AS JSON) WHERE registration_number = '10000004'"))
    await db.commit()
    await T.refresh()
    assert (await db.execute(text("SELECT trading_postcode FROM business_records WHERE registration_number = '10000004'"))).scalar() is None


@pytest.mark.db
async def test_the_live_windsar_and_lychgate_rows(db):
    await _seed(db)
    await BR.bulk_upsert(db, source_id="ds_companies_house", rows=[
        _company("06850067", "WINDSAR CARE LIMITED", "SLOUGH", "SL1 3SA", "16 BATH ROAD, SLOUGH, SL1 3SA"),
        _company("13958300", "WINDSAR CARE HEATHLANDS LTD", "SLOUGH", "SL1 3SA", "16-20 BATH ROAD, SLOUGH, SL1 3SA"),
        _company("10399038", "WINDSAR CARE CENTRE LIMITED", "SLOUGH", "SL1 3SA", "16 BATH ROAD, SLOUGH, SL1 3SA"),
        _company("12825553", "LYCHGATE HOUSE CARE LIMITED", "SLOUGH", "SL3 6EZ", "BUSINESS LEDGER LIMITED, SLOUGH, SL3 6EZ")])
    await BR.bulk_upsert(db, source_id="ds_cqc", match_companies=True, rows=[
        _care("Heathlands Care Centre", "Windsar Care Limited", "Crossfell,Bracknell", "RG12 7RX", "Bracknell Forest"),
        _care("Queen Elizabeth", "Windsar Care Limited", "White House,Egham", "TW20 0AA", "Runnymede"),
        _care("Lychgate House", "Lychgate House Care Limited", "145 Shrub End Road,Colchester", "CO3 4RE", "Essex")])
    await db.commit()
    await T.refresh()
    db.expire_all()
    slough = {n for n in await _names(db, towns=["Slough"]) if n.isupper()}
    assert slough == {"WINDSAR CARE LIMITED", "WINDSAR CARE CENTRE LIMITED"}
    assert "WINDSAR CARE HEATHLANDS LTD" in await _names(db, postcode_prefixes=["RG12"])
    assert "LYCHGATE HOUSE CARE LIMITED" in await _names(db, postcode_prefixes=["CO3"])


@pytest.mark.db
async def test_an_area_inside_a_town_follows_the_trading_address(db):
    from app.models.models import PostcodeLookup
    from app.services import places

    langley = places.find("Langley, Slough")
    await BR.bulk_upsert(db, source_id="ds_companies_house", rows=[
        _company("10000005", "Left Langley Ltd", "SLOUGH", "SL3 8HA", "1 High Street, Langley, Slough, SL3 8HA"),
        _company("10000006", "Came To Langley Ltd", "LEEDS", "LS1 4AP", "1 Park Row, Leeds, LS1 4AP"),
        _company("10000007", "Stayed In Langley Ltd", "SLOUGH", "SL3 8HA", "2 High Street, Langley, Slough, SL3 8HA")])
    await BR.bulk_upsert(db, source_id="ds_cqc", match_companies=True, rows=[
        _care("Home A", "Left Langley Limited", "1 Broadway, Bracknell", "RG12 7RX", "Bracknell Forest"),
        _care("Home B", "Came To Langley Limited", "9 High Street, Langley", "SL3 8HA", "Slough")])
    db.add(PostcodeLookup(postcode="SL3 8HA", district="SL3", lat=langley.lat, lng=langley.lng, local_authority="Slough"))
    await db.commit()
    BR._TRADING_IX[:] = [0.0, None]
    await T.refresh()
    db.expire_all()
    assert await _names(db, areas=["Langley, Slough"]) == {"Came To Langley Ltd", "Stayed In Langley Ltd"}


@pytest.mark.db
async def test_licensed_addresses_are_kept_and_a_closed_place_is_taken_away(db):
    from sqlalchemy import text

    await _seed(db)
    await T.refresh()
    await db.execute(text("UPDATE business_records SET trading_postcode = 'LS1 4AP' WHERE registration_number = '10000003'"))
    await db.execute(text("DELETE FROM business_records WHERE name = 'Heathlands'"))
    await db.commit()
    assert (await T.refresh())["cleared"] == 1
    got = dict((await db.execute(text("SELECT registration_number, trading_postcode FROM business_records WHERE registration_number IN ('10000001', '10000003')"))).all())
    assert got == {"10000001": None, "10000003": "LS1 4AP"}
