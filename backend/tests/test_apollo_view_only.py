"""Apollo's people data: view-only like Google until its terms are confirmed for the customer, and an Apollo email on a company that is not
confirmed on the register needs consent, like a sole trader's. No database."""
from types import SimpleNamespace

from app.providers.company import apollo as A
from app.services import data_policy as DP
from app.services import send_readiness as SR


def acc(**kw):
    return SimpleNamespace(**{"name": "Smith Plumbing", "email": "j@smithplumbing.co.uk", "verification": {}, "eligibility": "", "eligibility_note": {},
                              "consent_basis": "", "field_sources": {}, **kw})


def test_apollo_values_are_view_only_while_its_terms_are_unconfirmed():
    assert A.EXPORT_TERMS_CONFIRMED is False
    assert DP.is_restricted("apollo") and not DP.exportable("apollo:abc")
    assert DP.restricted_fields(acc(field_sources={"email": "apollo"})) == {"email"}
    assert DP.restricted_fields(acc(field_sources={"email": "register"})) == set()


def test_an_apollo_email_without_a_register_match_needs_consent_but_a_confirmed_company_does_not():
    plain = SR.eligibility(acc(), address="j@smithplumbing.co.uk")
    assert plain["group"] == SR.READY and plain["email"] is True  # a work email found elsewhere is emailed as before

    via_apollo = SR.eligibility(acc(field_sources={"email": "apollo"}), address="j@smithplumbing.co.uk")
    assert via_apollo["group"] == SR.QUICK and via_apollo["email"] is False and "Apollo" in via_apollo["reason"]  # one click settles it; never a hard block
    assert via_apollo["ok"] is True

    consented = SR.eligibility(acc(field_sources={"email": "apollo"}, consent_basis="opted_in"), address="j@smithplumbing.co.uk")
    assert consented["email"] is True

    confirmed = SR.eligibility(acc(field_sources={"email": "apollo"}, verification={"verdict": "verified", "reasons": ["Company register: active"]}))
    assert confirmed["group"] == SR.READY and confirmed["email"] is True

    chosen = SR.eligibility(acc(field_sources={"email": "apollo"}, eligibility="ready", eligibility_note={"by": "user", "reason": "Picked the company"}))
    assert chosen["group"] == SR.READY  # the person's own choice still wins


def test_an_old_ready_that_rested_on_the_work_email_rule_is_judged_again_for_apollo_emails():
    old = acc(field_sources={"email": "apollo"}, eligibility="ready", eligibility_note={"by": "system", "reason": "A work email"})
    assert SR.group_of(old)[0] == SR.QUICK
