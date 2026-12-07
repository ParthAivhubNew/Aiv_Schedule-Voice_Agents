"""The directors-and-owners card shows Connected when a Companies House key is set (ours or the company's own), and a company's own
key is used for its look-ups without changing ours."""
from types import SimpleNamespace

from app.api.own_keys import KEY_PROVIDERS
from app.services import company_check as cc
from app.services import connector_catalog as CAT
from app.services.key_validator import identify_provider


def _ds(key="", status="active", run_state=""):
    return SimpleNamespace(id="ds_companies_house", status=status, run_state=run_state, api_key=key)


def test_our_key_on_the_server_shows_connected_even_before_any_people_are_counted():
    e = CAT._people_entry(_ds(key="ch-platform"), [], None, staff=False)
    assert e["status"] == "connected" and e["keySource"] == "platform"
    assert e["statusText"].startswith("Provided by Outreach.")


def test_no_key_anywhere_is_not_connected_and_points_to_the_own_key_form():
    e = CAT._people_entry(_ds(), [], 1200, staff=False)
    assert e["status"] == "not_connected" and e["keySource"] == "none" and "own Companies House key" in e["statusText"]


def test_the_company_own_key_shows_as_its_own():
    e = CAT._people_entry(_ds(), [], None, staff=False, own=True)
    assert e["status"] == "connected" and e["keySource"] == "own" and e["statusText"].startswith("Your own key.")


def test_a_companies_house_key_can_be_saved_and_is_checked_against_the_register():
    assert KEY_PROVIDERS["companies_house"] == "Companies House"
    assert identify_provider("Companies House") == "companies_house"
    assert identify_provider("Google Places") == "google_places"


async def test_the_own_key_replaces_ours_on_a_copy_only(monkeypatch):
    ours = SimpleNamespace(id="ds_companies_house", name="Companies House", kind="api", base_url="https://api.company-information.service.gov.uk",
                           auth_type="basic", api_key="ch-platform", config={}, min_delay_ms=0)
    other = SimpleNamespace(id="ds_fca", api_key="fca")

    async def mine():
        return "ch-own"

    monkeypatch.setattr(cc, "own_register_key", mine)
    out = await cc.with_own_register_key([ours, other])
    assert out[0].api_key == "ch-own" and out[0].base_url == ours.base_url
    assert ours.api_key == "ch-platform" and out[1] is other

    async def none():
        return ""

    monkeypatch.setattr(cc, "own_register_key", none)
    assert (await cc.with_own_register_key([ours]))[0] is ours
