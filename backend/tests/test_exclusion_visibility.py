"""A hand-added company must not vanish from its list after Enrich (the AIVHUB LTd case, 2 Dec 2026).

Three register records held the same company: the real Companies House one (Active, a number) and two web-search finds with no status and no
number. Enrich linked the saved company to a web-search find, FSB's rules ("Active only", "Companies House only") left that record out, and the
Lists view hid the company with no message. These tests keep that from coming back: the link goes to the register record, a saved company is
never hidden, the reason is written beside it, and a company with several separate signs it is operating counts as Live."""
import pytest

from app.core.tenancy import org_scope
from app.models.models import BusinessRecord, LeadAccount
from app.services import business_records as BR
from app.services import company_check as CC
from app.services import org_rules as OR
from app.services import tenant_policy as TP

ORG = "org_exclvis"


@pytest.fixture(autouse=True)
def fresh_policy_cache():
    TP.invalidate()
    yield
    TP.invalidate()


def rec(i, name, status="", number="", category="", sic="", sources=None, live=None, postcode=""):
    return BusinessRecord(id=f"biz_{i}", identity_hash=f"ih_exclvis_{i}", name=name, status=status, registration_number=number or None,
                          company_category=category or None, sic_codes=sic or None, sources=sources or [], live_state=live, postcode=postcode or None)


async def world(db, with_rules=True):
    from sqlalchemy import text

    await db.execute(text("INSERT INTO organizations (id, name, slug, status) VALUES (:i, :i, :i, 'active') ON CONFLICT DO NOTHING"), {"i": ORG})
    real = rec("real", "AIVHUB LTD", "Active", "09941441", "Private Limited Company", "|62012|62020|", [{"source_id": "ds_companies_house"}])
    web1 = rec("web1", "AIVHUB LTD", sources=[{"source_id": "llm_web_search", "source_type": "llm_fallback"}])
    web2 = rec("web2", "AIVHUB LTd", sources=[{"source_id": "llm_web_search", "source_type": "llm_fallback"}])
    db.add_all([real, web1, web2])
    await db.commit()  # a new transaction then starts inside the organisation, which is what row-level security reads
    with org_scope(ORG):
        db.add_all([LeadAccount(id="acc_web", org_id=ORG, name="AIVHUB LTd", business_record_id="biz_web2"),
                    LeadAccount(id="acc_real", org_id=ORG, name="AIVHUB LTD", business_record_id="biz_real")])
        if with_rules:
            from app.models.models import OrgExclusionRule

            db.add_all([OrgExclusionRule(org_id=ORG, kind="status_only", value="", mode="exclude", enabled=True),
                        OrgExclusionRule(org_id=ORG, kind="ch_number_only", value="", mode="exclude", enabled=True)])
        await db.commit()  # inside the organisation: the row-level security fills in whose rows these are as they are written
    TP.invalidate()


@pytest.mark.db
async def test_the_register_record_is_preferred_to_a_web_duplicate_of_the_same_name(db):
    await world(db)
    found = await BR.prefer_register(db, "AIVHUB LTd", await db.get(BusinessRecord, "biz_web2"))
    assert found.id == "biz_real"  # same name in any capitals: the Active Companies House company
    assert (await BR.prefer_register(db, "AIVHUB LTd", await db.get(BusinessRecord, "biz_real"))).id == "biz_real"  # already the register's: untouched
    assert (await BR.prefer_register(db, "Some Other Name", await db.get(BusinessRecord, "biz_web1"))).id == "biz_web1"  # nothing to prefer


@pytest.mark.db
async def test_two_real_companies_of_one_name_are_never_guessed_between(db):
    await world(db)
    db.add(rec("real2", "AIVHUB LTD", "Active", "12345678", "Private Limited Company", postcode="SW1A 1AA"))
    db.add(rec("real3", "AIVHUB LTD", "Active", "87654321", "Private Limited Company", postcode="M1 1AA"))
    await db.commit()
    web = await db.get(BusinessRecord, "biz_web2")
    # three Active companies now carry the name: with no postcode nothing changes, with one the postcode decides
    assert (await BR.prefer_register(db, "AIVHUB LTd", web)).id == "biz_web2"
    assert (await BR.prefer_register(db, "AIVHUB LTd", web, postcode="sw1a1aa")).id == "biz_real2"


@pytest.mark.db
async def test_the_rules_leave_out_the_web_duplicate_and_keep_the_register_record(db):
    await world(db)
    with org_scope(ORG):
        left = await OR.excluded_record_ids(db, ["biz_real", "biz_web1", "biz_web2"])
    assert left == {"biz_web1", "biz_web2"}


@pytest.mark.db
async def test_a_record_with_enough_separate_signs_counts_as_live_for_the_rules(db):
    await world(db)
    (await db.get(BusinessRecord, "biz_web2")).live_state = "live"
    await db.commit()
    TP.invalidate()
    with org_scope(ORG):
        left = await OR.excluded_record_ids(db, ["biz_real", "biz_web1", "biz_web2"])
    assert left == {"biz_web1"}  # the Live one passes both "Active only" and "Companies House only"; the other duplicate is still out


@pytest.mark.db
async def test_a_saved_company_on_an_excluded_record_gets_the_reason_in_words_and_the_register_one_none(db):
    await world(db)
    with org_scope(ORG):
        accounts = [await db.get(LeadAccount, "acc_web"), await db.get(LeadAccount, "acc_real")]
        why = await OR.excluded_reasons(db, accounts)
    assert set(why) == {"acc_web"}
    assert why["acc_web"].startswith(OR.EXCLUDED_PREFIX)
    assert "no Active status" in why["acc_web"] and "no Companies House number" in why["acc_web"]


@pytest.mark.db
async def test_a_list_keeps_a_company_the_rules_leave_out(db):
    from app.api import lead_lists

    await world(db)
    lists = [{"id": "lst_1", "name": "Internal", "ids": ["acc_web", "acc_real"]}]
    with org_scope(ORG):
        shown = await lead_lists._without_excluded(db, lists)
    assert shown == lists  # nothing is taken out of a list because a rule leaves its record out


def test_a_company_is_live_with_two_separate_signs_and_one_alone_is_unconfirmed():
    site = {"website": {"state": "live", "name_seen": True}}
    mail = {"email": {"state": "ok", "note": "Format and mail server look right"}}
    assert CC.live_evidence({**site, **mail}, {})["state"] == "live"
    assert CC.live_evidence({**site, **mail}, {})["signals"] == ["its own website", "a working company email"]
    assert CC.live_evidence(site, {})["state"] == "unconfirmed"
    assert CC.live_evidence({"website": {"state": "live", "name_seen": False}}, {})["signals"] == []  # a site that is not this company's name
    assert CC.live_evidence({"email": {"state": "ok", "note": "Personal address"}}, {})["signals"] == []  # a webmail address says nothing about the company
    assert CC.live_evidence(site, {"deep": {"found": True, "business_status": "OPERATIONAL"}})["state"] == "live"
    assert CC.live_evidence(site, {"deep": {"found": True, "business_status": "CLOSED_PERMANENTLY"}})["state"] == "unconfirmed"


def test_the_web_search_adds_a_sign_and_can_make_it_live():
    result = {"live": {"state": "unconfirmed", "signals": ["its own website"]}}
    CC.add_live_signal(result, "web research")
    assert result["live"] == {"state": "live", "signals": ["its own website", "web research"]}
    CC.add_live_signal(result, "web research")
    assert result["live"]["signals"] == ["its own website", "web research"]  # not counted twice
    alone = {}
    CC.add_live_signal(alone, "web research")
    assert alone["live"] == {"state": "unconfirmed", "signals": ["web research"]}


def test_the_reasons_read_in_plain_words():
    rules = [{"kind": "status_only", "value": "", "mode": "exclude"}, {"kind": "ch_number_only", "value": "", "mode": "exclude"},
             {"kind": "name_word", "value": "school", "mode": "exclude"}, {"kind": "name_word", "value": "driving school", "mode": "keep"}]
    web = rec("x", "Bright Primary School Ltd")
    texts = dict(OR.record_reasons(web, rules))
    assert set(texts) == {"status_only", "ch_number_only", "name_word"}
    assert texts["status_only"] == "its register record has no Active status"
    assert OR.record_reasons(rec("y", "Safe Driving School Ltd", "Active", "01234567"), rules) == []  # the keep rule rescues the name
    assert OR.record_reasons(rec("z", "Plain Ltd", "Active", "01234567"), rules) == []
    assert dict(OR.record_reasons(rec("w", "Plain Ltd", "Dissolved", "01234567"), rules)) == {"status_only": "its register status is Dissolved, not Active"}


def test_the_listed_only_rule_reads_a_name_without_breaking():
    # Python has no \m (Postgres's start-of-word), so the explanation read the ending with a pattern that did not compile and the Lists page returned 500.
    rules = [{"kind": "ch_number_only", "value": "", "mode": "exclude"}, {"kind": "register_listed", "value": "", "mode": "keep"}]
    cqc = rec("c", "Sunny Care Home", sources=[{"source_id": "ds_cqc"}])
    assert OR.record_reasons(cqc, rules) == []  # a listed register keeps a name that is not a company
    assert dict(OR.record_reasons(rec("d", "Sunny Care Ltd", sources=[{"source_id": "ds_cqc"}]), rules)) == {"ch_number_only": "it has no Companies House number"}
