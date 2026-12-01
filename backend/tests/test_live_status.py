"""A company number is asked of the register itself, so a company dissolved after our copy was loaded is still caught (services/company_check.live_status)."""
import asyncio
from types import SimpleNamespace

from app.services import company_check as CC
from app.services import data_source_connector as connector


def test_which_statuses_mean_the_company_has_ended():
    for s in ("Dissolved", "dissolved", "Liquidation", "In Administration", "Removed", "converted-closed", "RECEIVERSHIP"):
        assert CC.is_ended(s), s
    for s in ("Active", "active", "Active - Proposal to Strike off", "Registered", "Open", "", None):
        assert not CC.is_ended(s), s


def test_live_status_reports_the_registers_own_answer(monkeypatch):
    src = SimpleNamespace(id="ds_ch", name="Companies House", config={"profile_endpoint": "/company/{id}"}, min_delay_ms=0)

    async def sources():
        return [src]

    async def fetch(source, number):
        return {"found": True, "name": "SALVIA CARE LTD", "status": "dissolved"} if number == "12257157" else {"found": False}

    monkeypatch.setattr(CC, "live_sources", sources)
    monkeypatch.setattr(connector, "fetch_by_number", fetch)
    monkeypatch.setattr(CC, "REGISTRY_MIN_GAP_S", 0)
    got = asyncio.run(CC.live_status(["12257157", "00000001", "", "12257157"]))
    assert got == {"12257157": {"name": "SALVIA CARE LTD", "status": "dissolved"}}
    assert CC.is_ended(got["12257157"]["status"])


def test_no_live_register_means_no_answers_and_no_error(monkeypatch):
    async def none():
        return []

    monkeypatch.setattr(CC, "live_sources", none)
    assert asyncio.run(CC.live_status(["12257157"])) == {}
