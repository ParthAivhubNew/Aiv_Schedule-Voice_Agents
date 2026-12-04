"""The one contact rule behind My territory (services/contact_rules.py): every "Done when" row of the build note, plus the order of the checks
and the cases the note leaves to the type (unknown = sole trader, a partnership, a withdrawal)."""
from app.services import contact_rules as CR
from app.services import territory as T

CLEAR = {"status": "clear", "ctps": False, "fresh": True}
ON_CTPS = {"status": "clear", "ctps": True, "fresh": True}
ON_TPS = {"status": "listed", "ctps": False, "fresh": True}
UNCHECKED = {"status": "unknown", "ctps": False, "fresh": False}


def facts(kind="company", **over):
    t = {"company": CR.business_type("Private Limited Company", "01234567"),
         "sole_trader": CR.business_type("", "ICO-Z1234567"),
         "unknown": CR.business_type("", ""),
         "partnership": CR.business_type("Limited Partnership", "LP012345"),
         "llp": CR.business_type("Limited Liability Partnership", "OC123456")}[kind]
    base = {**t, "address": True, "dnc": set(), "phone": "01273 000000", "google_phone": False, "tps": CLEAR,
            "email": "hello@example.co.uk", "email_blocked": False, "permissions": {}}
    base.update(over)
    return base


def granted(channel, yes=True, at="2026-12-01T10:00:00Z"):
    return {"channel": channel, "granted": yes, "at": at}


# -- the build note's "Done when" ---------------------------------------------------------------------------------------
def test_limited_company_not_on_ctps_can_be_called_and_emailed():
    ch = CR.decide(facts())
    assert ch["call"]["state"] == CR.YES and ch["email"]["state"] == CR.YES


def test_limited_company_on_ctps_cannot_be_called():
    ch = CR.decide(facts(tps=ON_CTPS))
    assert ch["call"] == {"state": CR.NO, "reason": "Number is on CTPS"}


def test_sole_trader_with_email_and_no_permission_is_ask_first():
    ch = CR.decide(facts("sole_trader"))
    assert ch["email"]["state"] == CR.ASK and ch["email"]["reason"] == "Sole trader: ask permission first"
    assert "email" not in CR.tile_of(ch)  # so it is not in "Can email now", and a campaign may not take it


def test_recording_email_permission_turns_email_on():
    perms = CR.latest_permissions([granted("email")])
    assert CR.decide(facts("sole_trader", permissions=perms))["email"]["state"] == CR.YES


def test_sole_trader_on_tps_stays_blocked_after_email_permission():
    perms = CR.latest_permissions([granted("email")])
    ch = CR.decide(facts("sole_trader", tps=ON_TPS, permissions=perms))
    assert ch["call"] == {"state": CR.NO, "reason": "Number is on TPS"}
    assert ch["email"]["state"] == CR.YES


def test_do_not_contact_blocks_all_four_channels_and_the_row_stays():
    ch = CR.decide(facts(dnc={"call", "email", "social", "visit", "post"}))
    assert all(ch[c] == {"state": CR.NO, "reason": "Asked not to be contacted"} for c in CR.CHANNELS)
    assert CR.is_dnc(ch) and CR.tile_of(ch) == ["all"]  # still counted in All businesses, still listed
    assert CR.blocked_line(ch) == "Asked not to be contacted"


# -- order and edges ----------------------------------------------------------------------------------------------------
def test_do_not_contact_is_checked_before_a_missing_number():
    ch = CR.decide(facts(phone="", dnc={"call"}))
    assert ch["call"]["reason"] == CR.DNC


def test_missing_number_and_email():
    ch = CR.decide(facts(phone="", email=""))
    assert ch["call"]["reason"] == "No phone number yet" and ch["email"]["reason"] == "No email address yet"


def test_an_unchecked_number_is_not_offered_to_call():
    ch = CR.decide(facts(tps=UNCHECKED))
    assert ch["call"] == {"state": CR.NO, "reason": "Check TPS/CTPS first", "action": "check_tps"}


def test_a_sole_traders_call_permission_overrides_tps_but_a_company_on_ctps_stays_blocked():
    call_ok = CR.latest_permissions([granted("call")])
    assert CR.decide(facts("sole_trader", tps=ON_TPS, permissions=call_ok))["call"]["state"] == CR.YES
    assert CR.decide(facts(tps=ON_CTPS, permissions=call_ok))["call"]["state"] == CR.NO


def test_a_limited_company_on_tps_only_can_still_be_called():
    assert CR.decide(facts(tps=ON_TPS))["call"]["state"] == CR.YES


def test_unknown_type_gets_the_sole_trader_rules():
    t = CR.business_type("", "")
    assert t == {"kind": "unknown", "label": "Type not known", "corporate": False}
    ch = CR.decide(facts("unknown", tps=ON_TPS))
    assert ch["email"]["state"] == CR.ASK and ch["call"]["reason"] == "Number is on TPS"


def test_business_types():
    assert CR.business_type("Private Limited Company", "01234567")["label"] == "Limited company"
    assert CR.business_type("Limited Liability Partnership", "OC1")["label"] == "LLP"
    assert CR.business_type("Limited Partnership", "LP012345") == {"kind": "partnership", "label": "Partnership", "corporate": False}
    assert CR.business_type("", "ICO-Z2091868")["kind"] == "sole_trader"
    assert CR.business_type("PRI/LTD BY GUAR/NSC (Private, limited by guarantee, no share capital)", "01234567")["corporate"]
    assert not CR.business_type("Registered charity", "")["corporate"]  # trustees may be people: the stricter rules


def test_a_withdrawal_is_a_newer_record_and_wins_even_for_a_company():
    perms = CR.latest_permissions([granted("email", at="2026-12-01T10:00:00Z"), granted("email", False, at="2026-12-02T10:00:00Z")])
    assert CR.decide(facts("sole_trader", permissions=perms))["email"]["reason"] == "Withdrew email permission"
    assert CR.decide(facts(permissions=perms))["email"]["state"] == CR.NO


def test_email_permission_is_not_call_permission():
    perms = CR.latest_permissions([granted("email")])
    assert "call" not in perms


def test_an_unsubscribed_address_is_never_emailed():
    assert CR.decide(facts(email_blocked=True))["email"]["reason"] == "Unsubscribed from email"


def test_a_google_only_number_is_read_live_not_counted_as_callable():
    ch = CR.decide(facts(phone="", google_phone=True))
    assert ch["call"]["state"] == CR.GOOGLE and ch["call"]["action"] == "google"
    assert "call" not in CR.tile_of(ch)


def test_tiles_count_visit_or_post_first_only_when_neither_call_nor_email_is_allowed():
    assert CR.tile_of(CR.decide(facts("sole_trader", tps=ON_TPS))) == ["all", "visit"]
    assert CR.tile_of(CR.decide(facts())) == ["all", "call", "email"]


# -- which number and email we may use ----------------------------------------------------------------------------------
def test_a_google_value_is_never_picked_and_flags_google():
    raw = {"import_bn_leads": {"phone": "01273 111111", "email": "a@shop.co.uk"}}  # this dataset's phones are Google's
    c = T.pick_contacts("01273 111111", "a@shop.co.uk", raw)
    assert c["phone"] == "" and c["google_phone"] is True
    assert c["email"] == "a@shop.co.uk"


def test_the_company_websites_number_is_used_when_the_record_has_none():
    raw = {"contacts_web": {"guardrail": True, "phones": ["01273 222222"], "source": "website"}}
    c = T.pick_contacts("", "", raw)
    assert c["phone"] == "01273 222222" and c["phone_source"] == "website" and not c["google_phone"]


def test_a_stored_place_id_means_google_may_list_a_number():
    c = T.pick_contacts("", "", {"google_places:ChIJabc123": {"place_id": "ChIJabc123"}})
    assert c["google_phone"] is True and c["place_id"] == "ChIJabc123"


# -- plan 17 ------------------------------------------------------------------------------------------------------------
def test_a_soft_opt_in_allows_email_to_a_sole_trader_and_says_why():
    soft = {"channel": "email", "granted": True, "method": "soft_opt_in", "at": "2026-12-01T10:00:00Z"}
    ch = CR.decide(facts("sole_trader", permissions={"email": soft}))
    assert ch["email"] == {"state": "yes", "reason": CR.SOFT_OPT_IN}
    assert CR.decide(facts("sole_trader", permissions={"email": soft}, email_blocked=True))["email"]["state"] == "no"  # an unsubscribe still wins
    assert "soft_opt_in" in CR.METHODS


def test_a_sole_trader_with_no_address_may_give_one_with_their_permission():
    assert CR.decide(facts("sole_trader", email=""))["email"] == {"state": "no", "reason": CR.NO_EMAIL, "action": "record_permission"}
    assert CR.decide(facts("company", email=""))["email"] == {"state": "no", "reason": CR.NO_EMAIL}


def test_row_line_shows_both_call_and_email_reasons():
    ok = {"state": CR.YES, "reason": ""}
    ch = {"call": {"state": CR.NO, "reason": "No phone number yet"}, "email": {"state": CR.NO, "reason": CR.NO_EMAIL}, "visit": ok, "post": ok}
    assert CR.blocked_line(ch) == "Call: No phone number yet · Email: No email address yet"
    ch["call"] = ok
    assert CR.blocked_line(ch) == "Email: No email address yet"
