"""A file re-imported over companies already saved can correct where they are (services: api/lead_accounts.apply_place_from_file)."""
from types import SimpleNamespace

from app.api.lead_accounts import apply_place_from_file


def row(**kw):
    base = dict(postcode="", address="", country="", linkedin_url="", registration_number="")
    base.update(kw)
    return SimpleNamespace(**base)


def item(**kw):
    return row(**kw)


def test_update_from_the_file_moves_a_company_to_the_corrected_postcode():
    r = row(postcode="BN14 9AA", address="1 Old Road")
    changed = apply_place_from_file(r, item(postcode="ha0 1aa", address="2 New Road"), overwrite=True)
    assert r.postcode == "HA0 1AA" and r.address == "2 New Road"
    assert set(changed) == {"postcode", "address"}


def test_filling_blanks_never_overwrites_a_postcode_that_is_already_there():
    r = row(postcode="BN14 9AA")
    assert apply_place_from_file(r, item(postcode="HA0 1AA"), overwrite=False) == []
    assert r.postcode == "BN14 9AA"
    blank = row()
    assert apply_place_from_file(blank, item(postcode="HA0 1AA"), overwrite=False) == ["postcode"]
    assert blank.postcode == "HA0 1AA"


def test_the_company_number_is_only_ever_filled_when_blank():
    r = row(registration_number="01234567")
    assert apply_place_from_file(r, item(registration_number="07654321"), overwrite=True) == []
    assert r.registration_number == "01234567"
    blank = row()
    apply_place_from_file(blank, item(registration_number="07654321"), overwrite=True)
    assert blank.registration_number == "07654321"


def test_an_empty_file_cell_changes_nothing():
    r = row(postcode="BN14 9AA", address="1 Old Road")
    assert apply_place_from_file(r, item(), overwrite=True) == []
    assert r.postcode == "BN14 9AA" and r.address == "1 Old Road"
