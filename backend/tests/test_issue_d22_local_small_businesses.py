"""D-22: small local businesses are on the list for their own area, whatever the AI made of the sentence."""
import pytest

from app.models.models import BusinessRecord as B
from app.models.models import PostcodeLookup
from app.services import business_records as BR
from app.services import places
from app.services.search_guard import guard

SENTENCE = "businesses with less than 20 employees in Langley, Slough"
# The five companies of the report, with the postcodes it gives. Each postcode's position is from the ONS file.
FIVE = {
    "05087115": ("RELIANT PRECISION ENGINEERING LIMITED", 17, "UNIT G DESERONTO TRADING ESTATE,, LANGLEY,", "LANGLEY,", "SL3 7EW", "25620 - Machining"),
    "10630602": ("ADVANCED AUTO TECHNIK LIMITED", 10, "UNIT 7 CHANCERY GATE BUSINESS PARK, ST. MARYS ROAD, LANGLEY, BERKSHIRE", "LANGLEY", "SL3 7FL",
                 "45200 - Maintenance and repair of motor vehicles"),
    "08485690": ("LANGLEY PLUMBING & ELECTRICAL LIMITED", 4, "HIGH STREET, SLOUGH", "SLOUGH", "SL3 8HA", "43220 - Plumbing, heat and air-conditioning installation"),
    "03538382": ("NATIONWIDE COATINGS (UK) LTD", 0, "UNIT 5 CANAL INDUSTRIAL EST, LANGLEY", "LANGLEY", "SL3 6EG", "43341 - Painting"),
    "04781010": ("CK CARPETS  LIMITED", 2, "254 HIGH STREET, LANGLEY, SLOUGH", "SLOUGH", "SL3 8HA", "47530 - Retail sale of carpets"),
}
POINTS = {"SL3 7EW": (51.509069, -0.554069), "SL3 7FL": (51.509124, -0.557771), "SL3 8HA": (51.502633, -0.541882), "SL3 6EG": (51.509278, -0.540474),
          "SL3 7LU": (51.501753, -0.587599), "SL1 1AA": (51.511, -0.595)}


async def _load(db, postcode_file=True):
    from datetime import date

    from sqlalchemy import update

    rows = [{"name": n, "registration_number": num, "address": f"{a}, {pc}", "region": town, "postcode": pc, "industry": sic, "sic_text": sic, "status": "Active",
             "company_category": "Private Limited Company"} for num, (n, _, a, town, pc, sic) in FIVE.items()]
    rows += [{"name": "UPTON FOODS LIMITED", "registration_number": "01111111", "address": "1 UPTON COURT ROAD, SLOUGH, SL3 7LU", "region": "SLOUGH", "postcode": "SL3 7LU",
              "industry": "46390 - Wholesale of food", "status": "Active"},
             {"name": "BIG LANGLEY LIMITED", "registration_number": "02222222", "address": "2 HIGH STREET, LANGLEY, SLOUGH, SL3 8HA", "region": "SLOUGH", "postcode": "SL3 8HA",
              "industry": "25620 - Machining", "status": "Active"}]
    await BR.bulk_upsert(db, source_id="ds_companies_house", rows=rows)
    staff = {num: v[1] for num, v in FIVE.items()} | {"01111111": 5, "02222222": 46}
    for num, n in staff.items():
        await db.execute(update(B).where(B.registration_number == num).values(employees=n, employees_on=date(2026, 3, 31), employees_source="filed"))
    if postcode_file:
        db.add_all([PostcodeLookup(postcode=pc, district=pc.split()[0], lat=lat, lng=lng) for pc, (lat, lng) in POINTS.items()])
    await db.commit()
    places._POSTCODES.clear()
    BR._TOWN_DISTRICTS.clear()


async def _numbers(db, filters):
    out = await BR.search_filtered(db, filters, apply_policy=False, stats=False, limit=50)
    return {r.registration_number for r in out["rows"]}


@pytest.mark.db
@pytest.mark.parametrize("postcode_file", [True, False])
@pytest.mark.parametrize("sent", [{"towns": ["Langley", "Slough"], "employees_max": 19}, {"towns": ["Slough"], "employees_min": 20}, {}])
async def test_the_five_small_companies_are_in_the_langley_list(db, sent, postcode_file):
    await _load(db, postcode_file)
    g = guard(SENTENCE, dict(sent))
    assert not g.clarify and not g.refuse
    got = await _numbers(db, g.filters)
    assert set(FIVE) <= got and "02222222" not in got, got
    if postcode_file:
        assert got == set(FIVE)


@pytest.mark.db
async def test_garages_in_langley_find_the_garage(db):
    await _load(db)
    g = guard("garages in Langley, Slough", {"sector": ["garage"], "towns": ["Langley", "Slough"]})
    assert await _numbers(db, g.filters) == {"10630602"}


ICO = [{"name": "Jane Smith", "registration_number": "ICO-ZA000001", "address": "3 High Street, Langley, Slough, SL3 8HA", "postcode": "SL3 8HA", "status": "Active",
        "trading_names": "Langley Garage|Jane Smith|"},
       {"name": "Village Garage", "registration_number": "ICO-ZA000002", "address": "4 High Street, Langley, SL3 8HA", "postcode": "SL3 8HA", "status": "Active"},
       {"name": "Far Garage", "registration_number": "ICO-ZA000003", "address": "1 The Road, Slough, SL1 1AA", "postcode": "SL1 1AA", "status": "Active"},
       {"name": "CK CARPETS LIMITED", "registration_number": "ICO-ZA000004", "address": "254 High Street, SL3 8HA", "postcode": "SL3 8HA", "status": "Active",
        "trading_names": "T/A Floor Kings\nRug Palace|"}]
CAFE = {"name": "Corner Cafe", "registration_number": "", "address": "5 High Street, SL3 8HA", "postcode": "SL3 8HA", "region": "Slough", "industry": "Restaurant/Cafe/Canteen", "status": "Active"}


async def _registers(db, ico=ICO):
    await BR.bulk_upsert(db, source_id="ds_ico", rows=[dict(r) for r in ico], match_companies=True)
    await BR.bulk_upsert(db, source_id="ds_food_hygiene", rows=[dict(CAFE)])
    await db.commit()


@pytest.mark.db
async def test_sole_traders_on_a_register_are_in_the_same_list_with_their_register(db):
    from app.services import accounts_employees, lead_filters

    await _load(db)
    await _registers(db)
    everyone = guard("businesses in Langley, Slough", {"towns": ["Slough"]}).filters
    out = await BR.search_filtered(db, everyone, apply_policy=False, stats=False, limit=50)
    registers = {r.name: lead_filters.register_of(r) for r in out["rows"]}
    assert registers["Jane Smith"] == registers["Village Garage"] == "ICO register" and registers["Corner Cafe"] == "Food hygiene register"
    assert registers["CK CARPETS LIMITED"] == "" and "Far Garage" not in registers
    small = guard(SENTENCE, {"towns": ["Slough"]}).filters
    assert await _numbers(db, small) == set(FIVE)
    assert (await accounts_employees.no_figure(db, small))["count"] == 3
    assert len(await _numbers(db, {**small, "include_no_employees": True})) == len(FIVE) + 3


@pytest.mark.db
async def test_a_trade_search_finds_the_sole_traders_of_that_trade(db):
    await _load(db)
    await _registers(db)
    garages = guard("garages in Langley, Slough", {"sector": ["garage"], "towns": ["Slough"]}).filters
    assert garages["sic_codes"] == ["45200"]
    assert await _numbers(db, garages) == {"10630602", "ICO-ZA000001", "ICO-ZA000002"}
    cafes = guard("cafes in Langley, Slough", {"sector": ["cafe"], "towns": ["Slough"]}).filters
    out = await BR.search_filtered(db, cafes, apply_policy=False, stats=False)
    assert [r.name for r in out["rows"]] == ["Corner Cafe"]
    assert "ICO-ZA000001" not in await _numbers(db, {**garages, "legal_form": "company"})


@pytest.mark.db
@pytest.mark.parametrize("f", [{"name_contains": "Floor Kings"}, {"name_contains": "rug pal"}, {"keyword": ["floor kings"]}, {"sector": ["rug palace"]}])
async def test_a_company_is_found_by_its_trading_name(db, f):
    from app.services import lead_filters, trading_names
    from app.services.search_guard import why_matched

    await _load(db)
    await _registers(db)
    out = await BR.search_filtered(db, f, apply_policy=False, stats=False)
    assert [r.registration_number for r in out["rows"]] == ["04781010"]
    card = (await trading_names.attach(db, [lead_filters.card(out["rows"][0])]))[0]
    assert card["trading_names"] == ["Floor Kings", "Rug Palace"] and "Trades as" in why_matched(card, f)


@pytest.mark.db
async def test_a_trading_name_the_register_drops_is_dropped(db):
    await _load(db)
    await _registers(db)
    await _registers(db, [{**ICO[3], "trading_names": "Rug Palace|"}])
    assert await _numbers(db, {"name_contains": "Floor Kings"}) == set()
    assert await _numbers(db, {"name_contains": "Rug Palace"}) == {"04781010"}


def test_trading_names_are_split_and_the_registered_name_is_left_out():
    from app.services.trading_names import split

    assert split("Finlux|Servis|", "Vestel UK Limited") == ["Finlux", "Servis"]
    assert split("The Academy\nThe Academy Primary\nPark|", "Trust") == ["The Academy", "The Academy Primary", "Park"]
    assert split("T/A Additions Plus|Additions Plus Limited|me@x.com|", "Additions Plus Ltd") == []
    assert split(None) == []
