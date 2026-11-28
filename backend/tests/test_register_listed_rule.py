"""The "sole traders on an official register" keep rule (org_rules register_listed): a business with no company number gets past "Companies House
companies only" when a register that lists non-company businesses has it. Unit tests need no database; the ones marked db run on TEST_DATABASE_URL."""
import json
from types import SimpleNamespace

import pytest
from sqlalchemy import and_, func, select, text
from sqlalchemy.dialects import postgresql

from app.core.tenancy import org_scope
from app.models.models import BusinessRecord as B
from app.services import org_rules as OR
from app.services import tenant_policy as TP


def sql(conds):
    return str(select(B.id).where(and_(*conds)).compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}))


def rule(kind, value="", mode="exclude"):
    return {"kind": kind, "value": value, "mode": mode}


@pytest.fixture(autouse=True)
def fresh_policy_cache():
    TP.invalidate()
    yield
    TP.invalidate()


def test_typed_with_or_without_keep_it_is_always_a_keep_rule():
    for typed in ("keep: sole traders on an official register", "Sole traders on an official register", "keep: sole traders", "registered sole traders"):
        rules, rejected = OR.parse_items([typed])
        assert rules == [rule("register_listed", "", "keep")] and rejected == []
    assert OR.parse_items(["keep: driving school"])[0] == [rule("name_word", "driving school", "keep")]


def test_it_can_only_keep():
    assert OR.clean_value("register_listed", "", "keep") == ""
    with pytest.raises(ValueError):
        OR.clean_value("register_listed", "", "exclude")
    with pytest.raises(ValueError):
        OR.clean_value("sic", "85200", "keep")


def test_it_has_a_plain_sentence_and_names_no_supplier():
    words = OR.meaning("register_listed", "", "keep")
    assert "no company number" in words and "official register" in words
    assert OR.KIND_LABELS["register_listed"] == "Register check"


def test_it_widens_only_the_companies_house_rule():
    ch_only = sql(OR.conditions([rule("ch_number_only")]))
    widened = sql(OR.conditions([rule("ch_number_only"), rule("register_listed", "", "keep")]))
    assert "ds_ico" not in ch_only
    for sid in OR.LISTING_REGISTERS:
        assert f'"{sid}"' in widened
    assert "ds_charity_commission" not in widened  # charities stay the charity rule's business
    # Alone it changes nothing, and it never rescues names.
    assert OR.conditions([rule("register_listed", "", "keep")]) == []
    words = sql(OR.conditions([rule("name_word", "church"), rule("register_listed", "", "keep")]))
    assert words == sql(OR.conditions([rule("name_word", "church")]))


def test_the_hash_changes_when_it_is_added():
    base = [rule("ch_number_only")]
    assert OR.signature(base) != OR.signature(base + [rule("register_listed", "", "keep")])


# ---- on the database -----------------------------------------------------------------------------
db_only = pytest.mark.db


def req(org="org_s"):
    return SimpleNamespace(state=SimpleNamespace(auth={"org_id": org, "is_admin": True, "type": "session", "email": "boss@fsb.example", "operator_id": "op1"}),
                           headers={})


def _src(*ids):
    return [{"source_id": i, "source_type": "bulk_csv"} for i in ids]


@db_only
async def test_an_admin_adds_it_and_registered_sole_traders_come_back(db):
    from app.api import org_exclusions as OE

    await db.execute(text("INSERT INTO organizations (id, name, slug, status) VALUES ('org_s', 'org_s', 'org_s', 'active')"))
    rows = [("r_ltd", "Acme Ltd", "01234567", _src("ds_companies_house")),
            ("r_ico", "Jo Bloggs Plumbing", "ICO-ZA774219", _src("ds_ico")),
            ("r_cafe", "Corner Cafe", "", _src("ds_food_hygiene")),
            ("r_web", "Unknown Trader", "", _src("llm_web_search")),
            ("r_charity", "Hope Trust", "CC-1234567", _src("ds_charity_commission")),
            ("r_ghost", "Ghost Trading Ltd", "ICO-ZA999999", _src("ds_ico"))]  # a company we cannot find on Companies House
    for rid, name, number, sources in rows:
        db.add(B(id=rid, identity_hash=rid, name=name, registration_number=number, status="Active", sources=json.loads(json.dumps(sources))))
    await db.commit()

    async def kept():
        conds = OR.conditions((await TP.org_effective(None, "org_s")).org_rules)
        return {r[0] for r in (await db.execute(select(B.id).where(func.coalesce(and_(*conds), False)) if conds else select(B.id))).all()}

    with org_scope("org_s"):
        await OE.add_rules(OE.AddIn(items=["Companies House only"]), req(), db)
        assert await kept() == {"r_ltd"}
        out = await OE.add_rules(OE.AddIn(items=["keep: sole traders on an official register"]), req(), db)
        assert out["added"] == 1
        saved = next(r for r in out["rules"] if r["kind"] == "register_listed")
        assert saved["mode"] == "keep" and saved["enabled"] is True
        TP.invalidate()
        assert await kept() == {"r_ltd", "r_ico", "r_cafe"}  # not the unlisted trader, the charity or a company missing from Companies House
        off = await OE.change_rule(saved["id"], OE.PatchIn(enabled=False, updated_at=saved["updatedAt"]), req(), db)
        assert off["enabled"] is False
        TP.invalidate()
        assert await kept() == {"r_ltd"}


@db_only
async def test_the_startup_step_lets_an_older_table_hold_the_rule(db):
    from app.core import migrations as M
    from app.database import engine

    async with engine.begin() as conn:
        await conn.execute(text("ALTER TABLE org_exclusion_rules DROP CONSTRAINT IF EXISTS ck_org_exclusion_keep_kind"))
        await conn.execute(text("ALTER TABLE org_exclusion_rules ADD CONSTRAINT ck_org_exclusion_keep_kind CHECK (mode = 'exclude' OR kind = 'name_word')"))
        await M._register_listed_rule(conn)
        await M._register_listed_rule(conn)  # runs twice without harm
        await conn.execute(text("INSERT INTO org_exclusion_rules (id, org_id, kind, value, mode, enabled) "
                                "VALUES ('x1', 'org_default', 'register_listed', '', 'keep', true)"))
        with pytest.raises(Exception):
            async with conn.begin_nested():
                await conn.execute(text("INSERT INTO org_exclusion_rules (id, org_id, kind, value, mode, enabled) "
                                        "VALUES ('x2', 'org_default', 'sic', '85200', 'keep', true)"))


def test_find_leads_can_pick_the_ico_and_nhs_registers():
    from app.services import business_records as BR
    from app.services import lead_filters

    f = BR.normalize_filters({"legal_form": "sole", "record_sources": ["ico", "nhs", "bogus"]})
    assert f["record_sources"] == ["ico", "nhs"]
    where = str(BR._record_source(["ico"]).compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}))
    assert '"ds_ico"' in where
    other = str(BR._record_source(["other"]).compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}))
    assert '"ds_ico"' in other and '"ds_nhs_ods"' in other  # "imported or web-found" is none of the named registers
    words = " ".join(str(c) for c in lead_filters.describe(f))
    assert "Data protection register (ICO)" in words and "NHS practices" in words


def test_a_register_load_can_keep_one_region():
    from app.services import data_source_connector as DSC

    cfg = {"bulk_postcode_areas": ["bn"], "bulk_registration": [{"field": "ico_number", "prefix": "ICO-"}], "bulk_defaults": {"status": "Active"}}
    kept = DSC._finish_row({"name": "Jo Bloggs Plumbing", "postcode": "bn1 4ap", "ico_number": "ZA774219"}, {"a": 1}, cfg)
    assert kept["registration_number"] == "ICO-ZA774219" and kept["status"] == "Active"
    assert DSC._finish_row({"name": "Far Away Ltd", "postcode": "B1 1AA", "ico_number": "ZA1"}, {}, cfg) is None  # Birmingham, not Brighton
    assert DSC._finish_row({"name": "No Postcode", "ico_number": "ZA2"}, {}, cfg) is None
    assert DSC._finish_row({"name": "Anywhere", "postcode": "B1 1AA"}, {}, {}) is not None  # no areas set: every row


def test_company_names_match_across_registers():
    from app.services.business_records import company_match_key as key
    from app.services.business_records import has_company_ending as BR_has

    assert key("Acme Limited") == key("ACME LTD") == key("The Acme Ltd") == "acme"
    assert key("Jo Bloggs") == "jobloggs"
    assert key("Ltd") == "ltd"  # never an empty key
    assert BR_has("Acme Ltd.") and BR_has("ACME LIMITED") and BR_has("Acme Plc") and not BR_has("Ltd Bloggs Plumbing")


@db_only
async def test_an_ico_row_joins_its_companies_house_company_and_a_sole_trader_stays_its_own(db):
    from app.services import business_records as BR

    await BR.bulk_upsert(db, source_id="ds_companies_house", rows=[
        {"name": "ACME LTD", "registration_number": "01234567", "status": "Active", "address": "1 High St, Brighton, BN1 1AA", "postcode": "BN1 1AA"},
        {"name": "TWIN LTD", "registration_number": "07654321", "status": "Active", "postcode": "BN2 2BB"},
        {"name": "TWIN LIMITED", "registration_number": "07654322", "status": "Active", "postcode": "BN2 2BB"},
        {"name": "ACME HOLDINGS LTD", "registration_number": "01111111", "status": "Active", "postcode": "EC1A 1BB"},  # office at the accountant's
        {"name": "JO BLOGGS LTD", "registration_number": "02222222", "status": "Active", "postcode": "BN1 1AA"}])
    await db.commit()
    await BR.bulk_upsert(db, source_id="ds_ico", match_companies=True, rows=[
        {"name": "Acme Limited", "registration_number": "ICO-ZA000001", "status": "Active", "postcode": "BN1 1AA", "phone": "01273 000000"},
        {"name": "Jo Bloggs Plumbing", "registration_number": "ICO-ZA000002", "status": "Active", "postcode": "BN1 1AA"},
        {"name": "Twin Ltd", "registration_number": "ICO-ZA000003", "status": "Active", "postcode": "BN2 2BB"},
        {"name": "Acme Holdings Limited", "registration_number": "ICO-ZA000004", "status": "Active", "postcode": "BN3 3CC"},
        {"name": "Jo Bloggs", "registration_number": "ICO-ZA000005", "status": "Active", "postcode": "BN9 9ZZ"}])
    await db.commit()
    rows = {r.name: r for r in (await db.execute(select(B))).scalars().all()}
    acme = rows["ACME LTD"]
    assert "Acme Limited" not in rows and acme.registration_number == "01234567"  # one record, the register's number kept
    assert {s["source_id"] for s in acme.sources} == {"ds_companies_house", "ds_ico"} and acme.phone == "01273 000000"
    assert rows["Jo Bloggs Plumbing"].registration_number == "ICO-ZA000002"
    assert rows["Twin Ltd"].registration_number == "ICO-ZA000003"  # two companies share that name and postcode: no guess
    assert "Acme Holdings Limited" not in rows and {s["source_id"] for s in rows["ACME HOLDINGS LTD"].sources} == {"ds_companies_house", "ds_ico"}
    assert rows["Jo Bloggs"].registration_number == "ICO-ZA000005"  # no company ending: a name alone elsewhere is not enough
    # A second run of the same file changes nothing.
    again = await BR.bulk_upsert(db, source_id="ds_ico", match_companies=True, rows=[
        {"name": "Acme Limited", "registration_number": "ICO-ZA000001", "status": "Active", "postcode": "BN1 1AA"}])
    assert again == 0
