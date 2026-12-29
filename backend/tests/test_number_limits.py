"""A staff limit the AI read correctly must never be turned round by the code that checks it, whatever the wording."""
import pytest

from app.services import business_records as BR
from app.services import lead_filters, number_limits
from app.services.search_guard import guard

STATED = {
    "find business with less then 20 employee in Langley, Slough": (None, 19),
    "less than 20 employees": (None, 19),
    "fewer then 20 staff": (None, 19),
    "smaller than 20 employees": (None, 19),
    "less than 20 full time employees": (None, 19),
    "less employees than 20": (None, 19),
    "employees less than 20": (None, 19),
    "headcount below 20": (None, 19),
    "number of employees under 20": (None, 19),
    "sub-20 employees": (None, 19),
    "<20 employees": (None, 19),
    "employees < 20": (None, 19),
    "<= 20 employees": (None, 20),
    "employees ≤ 20": (None, 20),
    "no more than 20 employees": (None, 20),
    "not more then 20 employees": (None, 20),
    "not over 20 staff": (None, 20),
    "at most 20 employees": (None, 20),
    "maximum 20 employees": (None, 20),
    "a maximum of 20 employees": (None, 20),
    "max 20 staff": (None, 20),
    "20 staff max": (None, 20),
    "upto 20 employees": (None, 20),
    "20 employees tops": (None, 20),
    "up to 20 people in Leeds": (None, 20),
    "20 or fewer employees": (None, 20),
    "20 employees or less": (None, 20),
    "20 employees and under": (None, 20),
    "more then 20 employees": (21, None),
    "over 20 members of staff": (21, None),
    ">20 employees": (21, None),
    ">= 20 employees": (20, None),
    "at least 20 employees": (20, None),
    "minimum 20 employees": (20, None),
    "no less than 20 employees": (20, None),
    "not fewer then 20 staff": (20, None),
    "20+ employees": (20, None),
    "20 employees and over": (20, None),
    "20 or more staff": (20, None),
    "exactly 20 employees": (20, 20),
    "10 to 49 employees": (10, 49),
    "between 10 and 49 staff": (10, 49),
    "more than 10 but less than 50 employees": (11, 49),
    "over 10 employees and under 50": (11, 49),
    "at least 10, no more than 50 employees": (10, 50),
    "more than 1,000 employees": (1001, None),
    "over 10 years old with under 20 staff": (None, 19),
    "under 20 staff and over 10 years old": (None, 19),
    "under 20 staff within 10 miles of Slough": (None, 19),
    "over 20 staff and over 5 directors": (21, None),
}
NOT_UNDERSTOOD = ["exclude companies with less than 20 employees", "companies that don't have more than 20 employees", "nothing over 20 employees",
                  "firms shy of 20 employees", "firms with lesser 20 employees", "firms with less thna 20 employees",
                  "fewer than 20 or more than 50 employees", "a team not reaching 20 employees"]
NO_DIRECTION = ["companies with 20 employees", "20 employees", "around 20 employees in Leeds", "dentists in Leeds, 20 staff"]
NOT_A_FILTER = ["we have 5 employees, find plumbers in Leeds", "our company has 12 staff, find dentists", "find 20 people in Leeds", "call the first 20 people",
                "plumbers over 10 years old in Leeds", "top 20 companies in Leeds", "directors of companies in SL3"]


def _staff(f):
    return f.get("employees_min"), f.get("employees_max")


def _ai(lo, hi):
    return {k: v for k, v in (("employees_min", lo), ("employees_max", hi)) if v is not None}


@pytest.mark.parametrize("message,want", STATED.items())
def test_a_stated_limit_is_right_whatever_the_ai_sent(message, want):
    assert _staff(guard(message, _ai(*want)).filters) == want, "the AI was right"
    assert _staff(guard(message, {}).filters) == want, "the AI sent nothing"
    g = guard(message, {"size_bands": ["medium_large"]})
    assert _staff(g.filters) == want and "size_bands" not in g.filters, "the AI sent a size band"
    assert _staff(guard(message, {"employees_min": 777}).filters) == want, "the AI sent a number nobody typed"


@pytest.mark.parametrize("message", NOT_UNDERSTOOD)
@pytest.mark.parametrize("ai", [(None, 19), (None, 20), (20, None), (21, None), (20, 20)])
def test_wording_the_code_does_not_know_leaves_the_ai_answer_alone(message, ai):
    assert _staff(guard(message, _ai(*ai)).filters) == ai


@pytest.mark.parametrize("message", list(STATED) + NOT_UNDERSTOOD + NO_DIRECTION + NOT_A_FILTER)
def test_a_limit_from_the_sentence_is_never_turned_round(message):
    for n in number_limits.numbers_in(message):
        for key in ("employees_max", "employees_min"):
            g = guard(message, {key: n})
            assert g.clarify or number_limits.answered(message) or g.filters.get(key) is not None


def test_when_the_ai_and_the_sentence_disagree_the_person_is_asked():
    g = guard("companies with less than 20 employees", {"employees_min": 20})
    assert g.clarify["options"] == ["19 or fewer employees", "20 or more employees"] and g.clarify["append"]


@pytest.mark.parametrize("message", NO_DIRECTION)
@pytest.mark.parametrize("ai", [(None, None), (20, None), (None, 20)])
def test_a_number_with_no_direction_is_asked_about(message, ai):
    assert guard(message, _ai(*ai)).clarify["options"] == ["20 or more employees", "20 or fewer employees", "exactly 20 employees"]


@pytest.mark.parametrize("message", NOT_UNDERSTOOD)
def test_unknown_wording_is_asked_about_when_the_ai_gave_no_limit(message):
    assert len(guard(message, {}).clarify["options"]) >= 2


@pytest.mark.parametrize("message", list(STATED) + NOT_UNDERSTOOD + NO_DIRECTION)
@pytest.mark.parametrize("ai", [(None, None), (None, 20), (20, None), (20, 20)])
def test_an_answer_settles_it_and_is_never_asked_twice(message, ai):
    first = guard(message, _ai(*ai))
    for option in (first.clarify or {}).get("options") or []:
        said = f"{message}, {option}"
        for again in (ai, (None, None), (None, 19), (20, None), (777, None)):
            g = guard(said, _ai(*again))
            assert not g.clarify, (said, again)
            assert number_limits.answer(*_staff(g.filters)) == option, (said, again)


@pytest.mark.parametrize("message", NOT_A_FILTER)
def test_a_number_that_is_not_a_staff_limit_adds_no_filter(message):
    assert _staff(guard(message, {}).filters) == (None, None)


def test_a_new_limit_replaces_the_opposite_one_on_screen():
    on_screen = {"towns": ["Slough"], "employees_min": 20}
    g = guard("less than 20 employees", {"employees_max": 19}, on_screen)
    assert _staff(g.filters) == (None, 19) and g.filters["towns"] == ["Slough"]
    BR.check_filters(g.filters)
    assert _staff(guard("under 50 employees", {}, on_screen).filters) == (20, 49)
    assert _staff(guard("under 50 employees", {"employees_min": 20, "employees_max": 49}, on_screen).filters) == (20, 49)
    g = guard("only new ones", {"max_age_years": 2}, {"towns": ["Slough"], "min_age_years": 10})
    assert g.filters["max_age_years"] == 2 and "min_age_years" not in g.filters


@pytest.mark.parametrize("sent", ["19", 19.0, "19.0"])
def test_the_ai_may_send_the_number_as_text(sent):
    assert _staff(guard("firms with less thna 20 employees", {"employees_max": sent}).filters) == (None, 19)


def test_junk_from_the_ai_does_not_break_the_search():
    assert _staff(guard("less then 20 employees", {"employees_max": "lots"}, {"towns": ["Slough"], "employees_min": 20}).filters) == (None, 19)


def test_companies_with_no_figure_are_kept_only_when_asked_for():
    sent = {"employees_max": 19, "include_no_employees": True}
    assert guard("under 20 staff, include companies with no staff figure", sent).filters["include_no_employees"] is True
    assert "include_no_employees" not in guard("under 20 staff", sent).filters


def test_turnover_reads_limits_the_same_way():
    for said in ("less then £1m", "at most £1m", "no more than £1 million", "£1m or less", "under £500k"):
        g = guard(f"firms in Leeds with turnover {said}", {"towns": ["Leeds"]})
        assert not g.refuse and g.filters["size_bands"] == ["micro"], said
    for said in ("no less than £1m", "not under £1m", "more then £1m", "£1m or more", "£1m"):
        assert guard(f"firms in Leeds with turnover {said}", {"towns": ["Leeds"]}).refuse, said


def test_a_contact_the_person_does_not_want_is_not_required():
    f = guard("dentists with an email but no phone", {"has_email": True}).filters
    assert f.get("has_email") and "has_phone" not in f
    f = guard("dentists with a phone but no email", {"has_phone": True}).filters
    assert f.get("has_phone") and "has_email" not in f
    f = guard("dentists with a phone and email", {}).filters
    assert f.get("has_phone") and f.get("has_email")


@pytest.mark.asyncio
async def test_the_search_box_keeps_the_limit_too(monkeypatch):
    async def model(**_kw):
        return {"action": "search", "towns": ["Slough"], "employees_max": 19}

    monkeypatch.setattr(lead_filters.llm_gateway, "extract_structured", model)
    got = await lead_filters.interpret(None, "find business with less then 20 employee in Langley, Slough", force=True)
    assert _staff(got["filters"]) == (None, 19)
    assert "Employees ≤ 19 (filed accounts)" in lead_filters.describe(got["filters"])


@pytest.mark.asyncio
async def test_no_search_runs_until_the_question_is_answered(monkeypatch):
    from types import SimpleNamespace

    from app.api import lead_assistant as LA

    async def never(*_a, **_k):
        raise AssertionError("a search ran")

    monkeypatch.setattr(LA.business_records, "search_filtered", never)
    turn = SimpleNamespace(body=SimpleNamespace(message="companies with less than 20 employees", filters={}), asked=False, said="", choices=[], notes=[], steps=[], changes=[])
    await LA._tool_search(None, turn, {"employees_min": 20})
    assert turn.asked and [c["label"] for c in turn.choices] == ["19 or fewer employees", "20 or more employees"]
    assert turn.choices[0]["prompt"] == "companies with less than 20 employees, 19 or fewer employees"
    await LA._tool_search(None, turn, {"employees_max": 19})
    assert not turn.changes and "answer the question first" in turn.notes[-1]
