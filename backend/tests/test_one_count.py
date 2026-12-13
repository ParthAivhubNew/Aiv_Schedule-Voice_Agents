"""The assistant and Find Leads count one search the same way (tester, 13 Dec): its phone count is what the rows show, a count that ran
out of time is said as still counting, and its answer says each change once."""
import pytest

from app.services import search_guard as G
from app.services.assistant_engine import make_view

SIC = 'Searched "{w}" by its SIC codes ({c}), the company\'s main activity'


def test_the_same_sic_sentence_from_several_searches_in_one_answer_is_said_once():
    changes = [SIC.format(w="plumber", c="43220"), "Within 5 miles of OX1 1AA", SIC.format(w="plumber", c="43220"), SIC.format(w="plumber", c="43220")]
    assert G.tidy_changes(changes) == [SIC.format(w="plumber", c="43220"), "Within 5 miles of OX1 1AA"]


def test_several_trades_by_sic_code_are_one_sentence():
    out = G.tidy_changes([SIC.format(w="plumber", c="43220"), SIC.format(w="heating engineer", c="43220, 35300")])
    assert out == ['Searched "plumber", "heating engineer" by their SIC codes, the company\'s main activity']


def test_a_count_still_running_gives_no_number():
    line = G.summary_line({"sector": ["plumbers"]}, 10000, True, 12, pending=True)
    assert "10,000" not in line and "still being counted" in line and "with a phone" not in line
    assert G.count_words(10000, True, True) == "still being counted"
    assert G.count_words(10000, True) == "10,000+" and G.count_words(415) == "415"
    assert make_view("companies", "Companies view", "", total=10000, capped=True, pending=True)["pending"] is True
    assert "pending" not in make_view("companies", "Companies view", "", total=3)


def test_the_open_list_button_names_no_count_while_counting():
    from app.api.lead_assistant import found_choices

    note = found_choices({"total": 10000, "capped": True, "pending": True, "filters": {"sector": ["plumbers"]}})[0]["note"]
    assert not any(ch.isdigit() for ch in note)


@pytest.mark.db
async def test_has_phone_counts_a_phone_saved_on_your_copy_like_the_row_shows(db):
    import httpx
    from sqlalchemy import select

    from app.main import app
    from app.models.models import BusinessRecord
    from app.services import business_records as BR
    from tests.conftest import make_user

    await BR.bulk_upsert(db, source_id="ds_companies_house", rows=[
        {"name": "SHIMMIN ELECTRICAL LTD", "postcode": "OX4 1AA", "status": "Active", "registration_number": "01000001"},
        {"name": "SHIMMIN PLUMBING LTD", "postcode": "OX4 1AB", "status": "Active", "registration_number": "01000002"},
        {"name": "SHIMMIN JOINERY LTD", "postcode": "OX4 1AC", "status": "Active", "registration_number": "01000003", "phone": "01865 000003"}])
    await db.commit()
    recs = {r.name: r for r in (await db.execute(select(BusinessRecord).where(BusinessRecord.name.like("SHIMMIN%")))).scalars()}
    _, token = await make_user(db, "oc1", "Admin", org_id="org_acme")
    _, other = await make_user(db, "oc2", "Admin", org_id="org_other")
    find = {"filters": {"name_contains": "shimmin", "has_phone": True}}

    def client(t):
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", headers={"Authorization": f"Bearer {t}"})

    async with client(token) as c, client(other) as o:
        saved = await c.post("/api/leads/accounts", json={"accounts": [{"name": "Shimmin Electrical", "phone": "01865 000001",
                                                                        "business_record_id": recs["SHIMMIN ELECTRICAL LTD"].id}]})
        assert saved.status_code == 200
        BR._COUNTS.clear()
        mine = (await c.post("/api/leads/search", json=find)).json()
        theirs = (await o.post("/api/leads/search", json=find)).json()
    assert sorted(x["name"] for x in mine["companies"]) == ["SHIMMIN ELECTRICAL LTD", "SHIMMIN JOINERY LTD"]
    assert [x["name"] for x in theirs["companies"]] == ["SHIMMIN JOINERY LTD"]  # your saved phone is yours: another organisation's search doesn't count it


@pytest.mark.db
async def test_a_council_search_looks_in_the_councils_towns(db):
    """No record holds its council, so "plumbers in the Cherwell council area" said 0 (13 Dec). It searches the council's towns instead."""
    from app.api import lead_assistant as LA
    from app.models.models import BusinessRecord

    db.add_all([BusinessRecord(id=f"cw_{i}", identity_hash=f"cw_{i}", name=f"Banbury Plumbing {i} Ltd", status="Active", postcode="OX16 1AA",
                               sic_codes="|43220|", sic_text="43220 - Plumbing, heat and air-conditioning installation", industry="", region="Banbury",
                               website="", email="", phone="") for i in range(3)])
    await db.commit()

    turn = LA._Turn(LA.AskIn(message="plumbers in the Cherwell council area", web_search=False), [])
    await LA._tool_search(db, turn, {"sector": ["plumbers"], "local_authorities": ["Cherwell"]})
    assert turn.found is None and any("main towns of Cherwell" in n for n in turn.notes)  # no towns: no search, asked for them

    await LA._tool_search(db, turn, {"sector": ["plumbers"], "local_authorities": ["Cherwell"], "towns": ["banbury", "bicester"]})
    assert turn.found["total"] == 3
    assert "local_authorities" not in turn.found["filters"]  # Find Leads gets the towns, which it can search
    assert any(c.startswith("Searched the towns in Cherwell council: Banbury, Bicester") for c in turn.changes)
