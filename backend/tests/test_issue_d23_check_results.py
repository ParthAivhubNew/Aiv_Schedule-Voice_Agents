"""D-23: no row breaks a chip above the list, and a condition that was not used is said."""
import pytest
from sqlalchemy import select, update

from app.models.models import AuditLog
from app.models.models import BusinessRecord as B
from app.services import business_records as BR
from app.services import llm_gateway
from app.services import search_check as SC
from app.services.search_guard import guard
from tests.test_issue_d22_local_small_businesses import FIVE, SENTENCE, _load, _registers


@pytest.fixture(autouse=True)
def fresh_log():
    SC._LOGGED.clear()


@pytest.fixture
def broken_query(monkeypatch):
    """Drops one condition from the query, as a bug would: the check behind it must still hold."""
    real = BR._filter_conditions

    def without(*names):
        def conditions(f, *a, **k):
            f = {**f, **({"status": "any"} if "status" in names else {})}
            return real({key: v for key, v in f.items() if key not in names or key == "status"}, *a, **k)

        monkeypatch.setattr(BR, "_filter_conditions", conditions)

    return without


async def _search(db, filters):
    return await BR.search_filtered(db, filters, apply_policy=False, stats=False, limit=50)


async def _bugs(db):
    await db.rollback()
    return (await db.execute(select(AuditLog).where(AuditLog.action == SC.ACTION))).scalars().all()


@pytest.mark.db
@pytest.mark.parametrize("dropped,number,why", [(("employees_min", "employees_max"), "02222222", "staff"), (("areas",), "01111111", "place"), (("status",), "03333333", "status")])
async def test_a_row_that_breaks_the_search_is_taken_out_and_logged(db, broken_query, dropped, number, why):
    await _load(db)
    await BR.bulk_upsert(db, source_id="ds_companies_house", rows=[{"name": "GONE LANGLEY LIMITED", "registration_number": "03333333", "address": "9 HIGH STREET, LANGLEY, SL3 8HA",
                                                                    "region": "SLOUGH", "postcode": "SL3 8HA", "industry": "25620 - Machining", "status": "Dissolved"}])
    await db.execute(update(B).where(B.registration_number == "03333333").values(employees=3))
    await db.commit()
    filters = guard(SENTENCE, {"towns": ["Slough"]}).filters
    broken_query(*dropped)
    out = await _search(db, filters)
    assert {r.registration_number for r in out["rows"]} == set(FIVE) and out["total"] == len(FIVE)
    logged = await _bugs(db)
    assert len(logged) == 1
    assert [(r["number"], r["broke"]) for r in logged[0].detail["rows"]] == [(number, [why])] and logged[0].detail["filters"]["areas"] == ["Langley, Slough"]


@pytest.mark.db
async def test_a_right_list_loses_nothing_and_logs_nothing(db):
    await _load(db)
    await _registers(db)
    small = guard(SENTENCE, {"towns": ["Slough"]}).filters
    for f, n in ((small, 5), ({**small, "include_no_employees": True}, 8), ({"towns": ["Slough"]}, None), ({"postcode_prefixes": ["SL3 8"]}, None), ({"postcode_prefixes": ["SL"]}, None)):
        out = await _search(db, f)
        assert out["rows"] and out["total"] == len(out["rows"]) and n in (None, out["total"])
    assert await _bugs(db) == []


@pytest.mark.db
async def test_a_company_closed_since_the_list_was_kept_is_taken_out(db):
    await _load(db)
    rows = (await db.execute(select(B).where(B.registration_number.in_(list(FIVE))))).scalars().all()
    rows[0].status = "Dissolved"
    await db.flush()
    assert len(await SC.right_rows(db, BR.normalize_filters({"towns": ["Slough"], "status": "any"}) | {"towns": []}, rows)) == 5
    assert len(await SC.right_rows(db, BR.normalize_filters({"employees_max": 19}), rows)) == 4


def test_a_postcode_district_is_not_a_longer_one():
    assert SC._in_prefix("SL1 1AA", "SL1") and SC._in_prefix("SL1", "sl1") and SC._in_prefix("SL3 8HA", "SL3 8") and SC._in_prefix("EC1A 1BB", "EC1")
    assert not SC._in_prefix("SL10 1AA", "SL1") and not SC._in_prefix("", "SL1") and not SC._in_prefix("SL3 7EW", "SL3 8")


def _left(message, model, said=()):
    return SC.unused(message, BR.normalize_filters(guard(message, dict(model)).filters), said)


@pytest.mark.parametrize("message,model,left", [
    ("plumbers in Langley", {"sector": ["plumber"]}, ["Langley"]),
    ("plumbers in langley", {"sector": ["plumber"]}, ["langley"]),
    ("dentists Leeds", {"sector": ["dentist"]}, ["Leeds"]),
    ("plumbers in Oxford and Berkshire", {"sector": ["plumber"], "towns": ["Oxford"]}, ["Berkshire"]),
    ("plumbers in LS1 and LS2", {"sector": ["plumber"], "postcode_prefixes": ["LS1"]}, ["LS2"]),
    ("accountants in Scotland", {"sector": ["accountants"], "towns": ["Scotland"]}, ["Scotland"]),
    ("cafes in Leeds not in Headingley", {"sector": ["cafe"], "towns": ["Leeds"]}, ["not in Headingley"]),
    ("garages within 10 miles of Banbury", {"sector": ["garage"]}, ["within 10 miles of Banbury"]),
    ("garages in Leeds with a phone number", {"sector": ["garage"], "towns": ["Leeds"]}, ["with a phone number"]),
    ("companies without a website in Bath", {"towns": ["Bath"]}, ["no website"]),
    ("plumbers in Bath", {"towns": ["Bath"]}, ["plumbers"]),
    ("small businesses in Slough", {"towns": ["Slough"]}, ["small"]),
    ("companies in Slough over 5 years old", {"towns": ["Slough"]}, ["over 5 years old"]),
    ("dissolved companies in Bath", {"towns": ["Bath"]}, ["dissolved"]),
])
def test_a_condition_no_filter_was_made_from_is_said(message, model, left):
    assert _left(message, model) == left


@pytest.mark.parametrize("message,model", [
    ("plumbers in Reading, Berkshire", {"sector": ["plumber"], "towns": ["Reading"]}),
    ("accountants in the North West", {"sector": ["accountants"], "towns": ["Manchester", "Liverpool"]}),
    ("accountants in Scotland", {"sector": ["accountants"], "towns": ["Glasgow", "Edinburgh"]}),
    ("accountants in the UK", {"sector": ["accountants"]}),
    ("care homes in Kent with more than 10 staff", {"sector": ["care home"], "towns": ["kent"]}),
    ("give me 20 dentists in Hull with an email address please", {"sector": ["dentist"], "towns": ["Hull"], "has_email": True}),
    ("companies in construction, Leeds", {"sector": ["construction"], "towns": ["Leeds"]}),
    ("accountants in Leeds, leave out churches and charities", {"sector": ["accountants"], "towns": ["Leeds"], "not_keyword": ["church"], "exclude_charities": True}),
    ("who should I call first in Leeds", {"towns": ["Leeds"]}),
    ("software companies in Shoreditch, London", {"sector": ["software company"], "towns": ["London"]}),
    ("independent financial advisers in Leeds", {"sector": ["independent financial advisers"], "towns": ["Leeds"]}),
    ("garages in Leeds with or without a phone", {"sector": ["garage"], "towns": ["Leeds"]}),
    ("garages near Witney", {"sector": ["garage"], "near": {"postcode": "Witney", "miles": 10, "districts": ["OX28"]}}),
])
def test_a_condition_that_was_used_is_not_called_unused(message, model):
    assert _left(message, model) == []


def test_what_the_ai_says_it_left_out_is_checked_against_the_sentence():
    model = {"sector": ["garage"], "towns": ["Slough"]}
    said = ["with parking", "garages", "in Langley, Slough", "open on Sundays", "find me"]
    assert _left("find me garages in Langley, Slough with parking", model, said) == ["with parking"]


def test_a_county_is_never_the_hamlet_of_the_same_name():
    f = guard("accountants in Kent", {"sector": ["accountants"], "towns": ["kent"]}).filters
    assert not f.get("areas") and not f.get("towns") and "ME" in f["postcode_prefixes"]
    assert guard("plumbers in Wales, Rotherham", {"sector": ["plumber"], "towns": ["Wales", "Rotherham"]}).filters["areas"] == ["Wales, Rotherham"]


async def _ai(monkeypatch, answer):
    async def fields(**_):
        return dict(answer)

    monkeypatch.setattr(llm_gateway, "extract_structured", fields)


@pytest.mark.db
async def test_the_search_box_says_what_it_could_not_use(client, monkeypatch):
    await _ai(monkeypatch, {"action": "search", "sector": ["garage"], "towns": ["Slough"], "not_used": ["with parking"]})
    r = (await client.post("/api/leads/understand", json={"text": "garages in Langley, Slough with parking"})).json()
    assert r["understood"] and r["filters"]["areas"] == ["Langley, Slough"] and r["unused"] == ["with parking"]


@pytest.mark.db
async def test_the_search_box_uses_a_distance(client, monkeypatch):
    from app.services import icp

    async def near(place, miles):
        return {"label": place, "miles": float(miles), "districts": ["OX16", "OX15"]}

    monkeypatch.setattr(icp, "districts_near", near)
    await _ai(monkeypatch, {"action": "search", "sector": ["garage"], "near_place": {"place": "Banbury", "miles": 10}})
    r = (await client.post("/api/leads/understand", json={"text": "garages within 10 miles of Banbury"})).json()
    assert r["filters"]["near"]["districts"] == ["OX16", "OX15"] and r["unused"] == []
    await _ai(monkeypatch, {"action": "search", "sector": ["garage"], "has_phone": True})
    phone = (await client.post("/api/leads/understand", json={"text": "only ones with a phone", "filters": r["filters"]})).json()
    assert phone["filters"]["near"] and phone["filters"]["has_phone"]
    await _ai(monkeypatch, {"action": "search", "sector": ["garage"], "towns": ["Leeds"]})
    leeds = (await client.post("/api/leads/understand", json={"text": "garages in Leeds", "filters": r["filters"]})).json()
    assert leeds["filters"]["towns"] == ["Leeds"] and not leeds["filters"].get("near")


@pytest.mark.db
@pytest.mark.parametrize("count_only", [False, True])
async def test_the_chat_reply_says_what_it_could_not_use(client, db, monkeypatch, count_only):
    import json

    from app.api import lead_assistant as LA

    await _load(db)
    args = {"sector": ["garage"], "towns": ["Slough"], "not_used": ["with parking"], **({"count_only": True} if count_only else {})}

    async def plan(**_):
        return {"success": True, "reply": "", "tool_calls": [{"id": "c1", "function": {"name": "search_companies", "arguments": json.dumps(args)}}]}

    async def answer(**_):
        return {"success": True, "reply": "Here is what I found."}

    monkeypatch.setattr(LA.llm_gateway, "call_open_chat_llm_with_tools", plan)
    monkeypatch.setattr(LA.llm_gateway, "call_open_chat_llm", answer)
    r = (await client.post("/api/leads/assistant/ask", json={"message": "garages in Langley, Slough with parking"})).json()
    assert r["reply"].startswith("I could not use: with parking. "), r["reply"]


@pytest.mark.db
async def test_two_counts_in_one_question_leave_nothing_out(client, monkeypatch):
    import json

    from app.api import lead_assistant as LA

    calls = [{"id": f"c{i}", "function": {"name": "search_companies", "arguments": json.dumps({"sector": ["plumber"], "towns": [t], "count_only": True})}} for i, t in enumerate(("Leeds", "York"))]

    async def plan(**_):
        return {"success": True, "reply": "", "tool_calls": calls}

    async def answer(**_):
        return {"success": True, "reply": "There are none in either."}

    monkeypatch.setattr(LA.llm_gateway, "call_open_chat_llm_with_tools", plan)
    monkeypatch.setattr(LA.llm_gateway, "call_open_chat_llm", answer)
    r = (await client.post("/api/leads/assistant/ask", json={"message": "How many plumbers in Leeds and how many in York?"})).json()
    assert r["found"] and "could not use" not in r["reply"], r["reply"]
