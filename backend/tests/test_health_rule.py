"""Health is left out even for register rows with no SIC code (org_rules.health_condition); care stays. No database: the SQL is compiled only."""
import re

from sqlalchemy.dialects import postgresql

from app.services import org_rules as O

SIC86 = {"mode": "exclude", "kind": "sic", "value": "86102"}


def _rx():
    return re.compile(r"(^|\|)\s*(" + "|".join(O.HEALTH_TYPES).replace(r"\y", r"\b") + ")", re.I)


def test_health_is_on_only_when_a_86xxx_sic_rule_is_on():
    assert O.health_on([SIC86])
    assert not O.health_on([{"mode": "exclude", "kind": "sic", "value": "85200"}])
    assert not O.health_on([{"mode": "keep", "kind": "name_word", "value": "86"}])
    assert not O.health_on([])


def test_what_the_86xxx_codes_describe_is_left_out():
    for t in ("Clinic", "Doctors/GPs|Doctors/GPs", "GP practice", "Dentist", "Hospitals", "Dental practice activities", "Medical nursing home activities",
              "Nursing homes|Residential homes", "Mobile doctors", "Physiotherapists"):
        assert _rx().search(t), t


def test_only_what_the_list_names_is_touched():
    # care homes, homecare, pharmacies, opticians and look-alikes are not in the organisation's list, so they stay
    for t in ("Residential homes", "Homecare agencies", "Homecare agencies|Supported living", "Pharmacy", "Opticians", "Residential nursing care facilities",
              "Manufacture of medical and dental instruments", "Veterinary activities", "GPS tracking", "Health and fitness clubs"):
        assert not _rx().search(t), t


def test_the_condition_compiles_and_keeps_pharmacies_on_the_nhs_register():
    sql = str(O.health_condition().compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}))
    assert "ds_nhs_ods" in sql and "industry" in sql and "pharmac" in sql
    assert O.signature([SIC86]) != O.signature([{**SIC86, "value": "86101"}])
    assert len(O.conditions([SIC86])) >= 2  # the SIC rule and the health rule
