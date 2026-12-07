import pytest

from app.services import journeys as J


def test_test_emails_are_recognised():
    assert J.looks_like_test("TEST — AIVHub outreach platform check (internal only)", "")
    assert J.looks_like_test("[TEST] hello", "")
    assert J.looks_like_test("Hello", "this is internal only")
    assert not J.looks_like_test("A quick question about your boiler servicing", "Hi Sam, I help with contests and testimonials")
    assert not J.looks_like_test("Latest results", "We run a protest-free office")


def test_an_instruction_typed_as_the_name_becomes_a_short_title():
    n = J.tidy_name("Draft a concise, polite B2B introduction email to these pros")
    assert n == "B2B introduction email to these pros"
    assert len(J.tidy_name("x " * 80)) <= 60


def test_an_introduce_myself_prompt_becomes_a_short_title():
    full = "introduce myself as Hemant Mehta who is Membership advisor for FSB and wants to meet local members"
    assert J.tidy_name(full) == "Introduction · Hemant Mehta"
    assert J.tidy_name("introduce myself as Hemant Mehta who is Membership advisor f") == "Introduction · Hemant Mehta"
    assert J.tidy_name("Follow up") == "Follow up"  # a short name someone chose is left alone


def test_a_name_someone_chose_is_left_alone():
    assert J.tidy_name("Brighton electricians - December") == "Brighton electricians - December"


def test_an_empty_name_uses_the_goal():
    assert J.tidy_name("", "Write an email to local plumbers") == "Email to local plumbers"


def test_preflight_uses_real_step_columns():
    import inspect

    src = inspect.getsource(J.preflight)
    assert "st.subject," in src or "st.subject)" in src
    assert "subject_template" not in src


def test_sender_warnings_name_what_is_missing_and_skips_stay_skipped():
    from types import SimpleNamespace as NS

    box = NS(email="a@x.com", spf_verified=True, dkim_verified=False, dkim_override=True, dmarc_verified=False, dns_check_details={})
    out = J.sender_warnings(box)
    assert [w["kind"] for w in out] == ["dkim", "dmarc"] and "skipped" in out[0]["text"]
    box.dns_check_details = {"skipped_warnings": ["dkim", "dmarc"]}
    assert J.sender_warnings(box) == []
    ok = NS(email="a@x.com", spf_verified=True, dkim_verified=True, dkim_override=False, dmarc_verified=True, dns_check_details=None)
    assert J.sender_warnings(ok) == []
