"""One answer to "may this source be used, and with whose key?" (services/source_access.py). No database: the rules and the saved key are faked."""
import pytest

from app.services import data_policy as DP
from app.services import enrichment_service as E
from app.services import source_access as SA
from app.services import tenant_policy as TP


def _world(monkeypatch, *, restricted, own=()):
    async def allowed(org, source, db=None):
        return source not in restricted

    async def own_key(word):
        return "k-" + word if word in own else ""

    monkeypatch.setattr(TP, "source_allowed", allowed)
    monkeypatch.setattr(E, "own_key", own_key)


@pytest.mark.asyncio
async def test_the_platforms_key_obeys_the_rules_and_is_charged(monkeypatch):
    _world(monkeypatch, restricted={"google"})
    off = await SA.access("google")
    assert (off.allowed, off.key_source, off.charge, off.words) == (False, "none", False, SA.OFF)
    on = await SA.access("apollo")
    assert (on.allowed, on.key_source, on.charge, on.words) == (True, "platform", True, "Provided by Outreach")


@pytest.mark.asyncio
async def test_a_key_the_company_saved_itself_works_despite_the_rules_and_costs_nothing(monkeypatch):
    _world(monkeypatch, restricted={"google", "apollo", "search_engines"}, own={"google places", "apollo", "tavily"})
    for source in ("google", "apollo", "search_engines"):
        a = await SA.access(source)
        assert (a.allowed, a.key_source, a.charge, a.words) == (True, "own", False, "Your own key")


@pytest.mark.asyncio
async def test_no_platform_key_and_no_own_key_is_not_usable(monkeypatch):
    _world(monkeypatch, restricted=set())
    a = await SA.access("apollo", platform_has_key=False)
    assert (a.allowed, a.key_source, a.words) == (False, "none", SA.NO_KEY)


@pytest.mark.asyncio
async def test_rules_that_cannot_be_read_never_allow_a_source(monkeypatch):
    async def broken(org, source, db=None):
        raise RuntimeError("policy unreadable")

    monkeypatch.setattr(TP, "source_allowed", broken)
    monkeypatch.setattr(E, "own_key", lambda word: _none())
    assert (await SA.access("google")).allowed is False


async def _none():
    return ""


def test_apollo_and_google_data_may_not_be_downloaded_others_may():
    assert DP.exportable("apollo") is False  # until its terms are confirmed (providers/company/apollo.EXPORT_TERMS_CONFIRMED)
    assert DP.exportable("google_places") is False
    assert DP.exportable("tavily") is True
    assert DP.tooltip("apollo") and DP.tooltip("google_places")


@pytest.mark.asyncio
async def test_a_key_pool_gives_the_own_key_even_when_the_rules_switch_the_source_off(monkeypatch):
    from app.providers.keypool import KeyPool

    async def main():
        return "platform-key"

    pool = KeyPool(name="apollo", backups_doc="none", main_key=main, main_label="Apollo key", log_row=lambda *a, **k: None, source="apollo", own="apollo")
    _world(monkeypatch, restricted={"apollo"}, own={"apollo"})
    assert [k[0] for k in await pool.keys()] == ["own"]
    _world(monkeypatch, restricted={"apollo"})
    assert await pool.keys() == []  # the platform's key obeys the rules
    _world(monkeypatch, restricted=set())
    assert [k[0] for k in await pool.keys()][:1] == ["main"]
