import pytest

from app.api.lead_accounts import research_level
from app.services import credits as K
from app.services import research_extras as RX


def test_a_summary_only_run_is_the_lower_price():
    assert research_level({"overview": "Runs a dental practice.", "filled": []}) == "summary"
    assert research_level({"filled": [{"field": "region", "value": "Leeds"}]}) == "summary"
    assert research_level({"filled": [{"field": "phone", "value": "0113 496 0000"}]}) == "filled"
    assert K.DEFAULT_RATES["lead_summary"]["credits"] < K.DEFAULT_RATES["lead_lookup"]["credits"]
    assert K.DEFAULT_RATES["lead_summary"]["wallet"] == "leadgen"


def test_website_signals_read_as_plain_words():
    words = RX.site_words({"software": ["Xero", "Dext"], "mtd": True, "hiring": True, "bcorp": False, "team_size": 12})
    assert words == ["Uses Xero, Dext", "Mentions Making Tax Digital", "Hiring", "Team of about 12"]


@pytest.mark.asyncio
async def test_no_talking_points_without_anything_real(monkeypatch):
    async def boom(**kw):
        raise AssertionError("the AI is not asked when there is nothing to go on")

    monkeypatch.setattr("app.services.llm_gateway.extract_structured", boom)
    assert await RX.talking_points(None, name="Acme", overview="", site={}) == {}


@pytest.mark.asyncio
async def test_talking_points_are_trimmed_to_three(monkeypatch):
    async def fake(**kw):
        assert "Uses Xero" in kw["user_text"]
        return {"points": ["a", "b", "c", "d"], "opener": "Hello there"}

    async def no_seller(db):
        return ""

    monkeypatch.setattr("app.services.llm_gateway.extract_structured", fake)
    monkeypatch.setattr(RX, "seller_line", no_seller)
    got = await RX.talking_points(None, name="Acme", overview="Bookkeeping firm.", site={"software": ["Xero"]})
    assert got == {"points": ["a", "b", "c"], "opener": "Hello there"}
