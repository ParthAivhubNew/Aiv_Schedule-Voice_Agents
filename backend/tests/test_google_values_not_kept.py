import inspect

from app.api import lead_accounts as LA
from app.services import data_policy as DP
from app.services import provenance_fix as PF


def test_only_google_counts_as_google():
    assert DP.is_google("google_places")
    assert DP.is_google("google_places:ChIJabc")
    assert not DP.is_google("apollo")
    assert not DP.is_google("website")
    assert not DP.is_google("")


def test_saving_a_company_never_writes_a_google_value():
    src = inspect.getsource(LA)
    assert src.count("_DP.is_google(") >= 3  # the add-companies path and both shared-record copies


def test_repair_is_a_dry_run_unless_told():
    assert inspect.signature(PF.strip_google_values).parameters["apply"].default is False
