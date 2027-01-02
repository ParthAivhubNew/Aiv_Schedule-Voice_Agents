from app.api.lead_assistant import save_proposal


def _found(n, total, asked=0):
    top = [{"id": f"c{i}", "name": f"Co {i}", "website": "", "phone": "", "email": "", "industry": "", "region": "RG2",
            "registration_number": "", "status": "", "sic_text": "", "postcode": "RG2 0AA", "extra": "x"} for i in range(n)]
    return {"top": top, "total": total, "asked": asked, "filters": {"keyword": "accountants"}}


def test_saves_exactly_the_companies_that_were_listed():
    p = save_proposal("p0", "RG2", {"keyword": "accountants"}, _found(20, 312, asked=20))
    assert p["params"]["how_many"] == 20
    assert [c["id"] for c in p["params"]["companies"]] == [f"c{i}" for i in range(20)]
    assert "extra" not in p["params"]["companies"][0]
    assert p["title"].startswith("Save these 20")
    assert "292 more match" in p["detail"]


def test_asking_for_fewer_than_listed_takes_the_first_ones():
    p = save_proposal("p0", "L", {}, _found(20, 312, asked=20), asked_for=5)
    assert [c["id"] for c in p["params"]["companies"]] == [f"c{i}" for i in range(5)]


def test_asking_for_more_than_listed_reruns_the_search_and_says_so():
    p = save_proposal("p0", "L", {"keyword": "accountants"}, _found(20, 312, asked=20), asked_for=100)
    assert "companies" not in p["params"]
    assert p["params"]["how_many"] == 100
    assert p["title"].startswith("Save the top 100")


def test_never_offers_more_than_match():
    p = save_proposal("p0", "L", {}, _found(2, 30), asked_for=500)
    assert p["params"]["how_many"] == 30


def test_no_search_yet_still_gives_a_sensible_default():
    p = save_proposal("p0", "L", {"keyword": "x"}, None)
    assert p["params"]["how_many"] == 25


def test_save_them_after_a_short_preview_saves_the_ones_listed_not_25():
    p = save_proposal("p0", "Leeds Dentists", {"keyword": "dentists"}, _found(8, 46))
    assert p["title"].startswith("Save these 8") and p["params"]["how_many"] == 8 and "38 more match" in p["detail"]


# An assistant search costs credits: only when it lists companies, and not for a question about the search already on screen.
def test_only_a_new_search_that_lists_companies_is_charged():
    from app.api import lead_assistant as LA
    from app.services.credits import DEFAULT_RATES

    assert DEFAULT_RATES[LA.AI_SEARCH] == {"label": "AI assistant search", "unit": "search", "credits": 1, "wallet": "leadgen", "charged": True}
    leeds = {"sic_codes": ["56101"], "towns": ["Leeds"]}
    found = {"total": 12, "top": [{"name": "A"}], "filters": leeds}
    assert LA.search_is_charged(found, {}) is True  # a first search
    assert LA.search_is_charged(found, {"sic_codes": ["56101"], "towns": ["York"]}) is True  # a follow-up that changes it
    assert LA.search_is_charged(found, dict(leeds)) is False  # "why only 12?": the same search, asked about
    assert LA.search_is_charged({"total": 0, "top": [], "filters": leeds}, {}) is False  # nothing listed, nothing paid
    assert LA.search_is_charged({"total": 900, "top": [], "filters": leeds, "sized": True}, {}) is False  # "how many are there?" lists nobody
    assert LA.search_is_charged(None, {}) is False  # "how many credits do I have?"
    assert LA.search_ref(leeds) == LA.search_ref({"towns": ["Leeds"], "sic_codes": ["56101"]}) != LA.search_ref({"towns": ["York"], "sic_codes": ["56101"]})


# An organisation that brings its own AI model pays a small fee for AI searches, posts and images instead of the usual price.
import pytest


class _NoRows:
    def scalars(self):
        return self

    def all(self):
        return []


class _Db:
    async def execute(self, *_a, **_k):
        return _NoRows()


@pytest.mark.asyncio
async def test_own_model_use_costs_the_small_fee_and_nothing_else_changes(monkeypatch):
    from app.services import credits as K

    async def yes():
        return True

    async def no():
        return False

    monkeypatch.setattr(K, "using_own_model", no)
    usual = await K.rates(_Db())
    assert (usual["ai_search"]["credits"], usual["ai_post"]["credits"], usual["ai_image"]["credits"]) == (1, 2, 1)
    assert "own_model" not in usual["ai_post"]

    monkeypatch.setattr(K, "using_own_model", yes)
    own = await K.rates(_Db())
    assert [own[k]["credits"] for k in K.OWN_MODEL_ITEMS] == [0.3, 0.3, 0.3]
    assert own["ai_post"]["built_in"] == 2 and own["ai_post"]["own_model"] is True
    assert own["ai_video"]["credits"] == usual["ai_video"]["credits"]  # a video is not made by their model
    assert own["lead_lookup"]["credits"] == usual["lead_lookup"]["credits"]
    assert K.C(0.3) == 0.3 and K.C(3 * 0.3) == 0.9  # a part credit is taken exactly, never rounded up to a whole one
    from datetime import datetime

    assert (await K.rates(_Db(), datetime(2026, 1, 1)))["ai_post"]["credits"] == 2  # a past price list is left as it was
