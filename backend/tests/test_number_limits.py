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
def test_wording_the_code_does_not_know_is_asked_about_whatever_the_ai_sent(message, ai):
    assert len(guard(message, _ai(*ai)).clarify["options"]) >= 2


@pytest.mark.parametrize("message", list(STATED) + NOT_UNDERSTOOD + NO_DIRECTION + NOT_A_FILTER)
def test_a_limit_from_the_sentence_is_never_turned_round(message):
    for n in number_limits.numbers_in(message):
        for key in ("employees_max", "employees_min"):
            g = guard(message, {key: n})
            assert g.clarify or message in NOT_A_FILTER or _staff(g.filters) == STATED[message]


def test_when_the_ai_and_a_clear_sentence_disagree_the_sentence_wins():
    g = guard("companies with less than 20 employees", {"employees_min": 20})
    assert not g.clarify and _staff(g.filters) == (None, 19) and "19 or fewer" in g.changes[0]


@pytest.mark.parametrize("said,want", {
    "fewer than twenty employees": (None, 19), "twenty-five or more staff": (25, None), "between ten and twenty employees": (10, 20),
    "up to a hundred staff": (None, 100), "over one hundred and fifty employees": (151, None), "at least two thousand five hundred staff": (2500, None),
    "in excess of 20 employees": (21, None), "not in London with under 20 staff": (None, 19), "no website and under 20 staff": (None, 19)}.items())
@pytest.mark.parametrize("ai", [(None, None), (20, None), (None, 20)])
def test_spelt_numbers_and_unrelated_nots_are_read(said, want, ai):
    g = guard(f"companies {said}", _ai(*ai))
    assert not g.clarify and _staff(g.filters) == want


@pytest.mark.asyncio
async def test_the_search_box_offers_the_answers_as_buttons(monkeypatch):
    from app.api import lead_accounts as API

    async def model(**_kw):
        return {"action": "search", "employees_min": 20}

    monkeypatch.setattr(lead_filters.llm_gateway, "extract_structured", model)
    got = await API.understand_filters(API.UnderstandIn(text="companies with 20 employees"), None)
    assert not got["understood"] and got["options"][1] == {"label": "20 or fewer employees", "text": "companies with 20 employees, 20 or fewer employees"}
    again = await API.understand_filters(API.UnderstandIn(text=got["options"][1]["text"]), None)
    assert again["understood"] and "Employees: 20 or fewer (filed accounts)" in again["chips"]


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
    assert _staff(guard("under 20 staff", {"employees_min": "10", "employees_max": sent}, {"employees_min": 10}).filters) == (10, 19)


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
    assert "Employees: 19 or fewer (filed accounts)" in lead_filters.describe(got["filters"])


@pytest.mark.asyncio
async def test_no_search_runs_until_the_question_is_answered(monkeypatch):
    from types import SimpleNamespace

    from app.api import lead_assistant as LA

    async def never(*_a, **_k):
        raise AssertionError("a search ran")

    monkeypatch.setattr(LA.business_records, "search_filtered", never)
    turn = SimpleNamespace(body=SimpleNamespace(message="companies with 20 employees", filters={}), asked=False, said="", choices=[], notes=[], steps=[], changes=[])
    await LA._tool_search(None, turn, {"employees_min": 20})
    assert turn.asked and [c["label"] for c in turn.choices] == ["20 or more employees", "20 or fewer employees", "exactly 20 employees"]
    assert turn.choices[0]["prompt"] == "companies with 20 employees, 20 or more employees"
    await LA._tool_search(None, turn, {"employees_max": 19})
    assert not turn.changes and "answer the question first" in turn.notes[-1]


@pytest.mark.parametrize("said,want", {
    "over 20+ employees": (21, None), "up to 20 max employees": (None, 20), "headcount must be under 20": (None, 19), "employees should be less than 20": (None, 19),
    "fewer than 20 personnel": (None, 19), "under 20 FTE": (None, 19), "less than 20 employes": (None, 19), "a workforce of under 20": (None, 19),
    "smaller than 20 in Slough": (None, 19), "over 5 thousand employees": (5001, None), "over 2 hundred staff": (201, None), "at least 5k staff": (5000, None),
    "more than 20 thousand five hundred staff": (20501, None)}.items())
def test_a_reversed_ai_limit_never_gets_through(said, want):
    n = want[0] if want[0] is not None else want[1]
    for ai in ((n, None), (None, n)):
        g = guard(f"firms {said}", _ai(*ai))
        assert not g.clarify and _staff(g.filters) == want, ai


def test_a_range_with_a_plus_is_asked_about():
    assert guard("10-20+ staff", {"employees_max": 20}).clarify["options"] == ["10 to 20 employees", "20 or more employees"]


def test_a_number_of_years_is_not_a_staff_limit():
    assert _staff(guard("plumbers over 10 years old in Leeds", {"employees_min": 10}).filters) == (None, None)


def test_an_impossible_range_from_the_ai_is_not_kept():
    g = guard("less than 20 employees in Slough", {"towns": ["Slough"], "employees_min": 20, "employees_max": 19}, {"towns": ["Slough"], "employees_min": 20})
    assert _staff(g.filters) == (None, 19)


def test_turnover_is_read_without_a_pound_sign():
    for said in ("under 1 million", "under 1m", "under one million", "less than 500 thousand", "under 500k"):
        g = guard(f"firms in Leeds with turnover {said}", {"towns": ["Leeds"]})
        assert not g.refuse and g.filters["size_bands"] == ["micro"], said
    assert guard("firms in Leeds with turnover over 5 million", {"towns": ["Leeds"]}).refuse
