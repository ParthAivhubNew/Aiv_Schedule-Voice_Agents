from app.services.search_guard import guard, summary_line


def test_certification_is_refused_not_excluded():
    g = guard("Bcorp companies in high wycombe", {"not_keyword": ["b corp"], "towns": ["High Wycombe"]})
    assert g.refuse and "B Corp" in g.refuse


def test_misspelt_certification_asks():
    g = guard("bcrop companies", {"keyword": ["crop"]})
    assert g.clarify and not g.refuse


def test_staff_count_is_not_a_size_band():
    g = guard("companies with 20 and over staff in Reading", {"size_bands": ["Medium"], "towns": ["Reading"]})
    assert g.refuse


def test_unasked_exclusion_dropped_and_asked_one_kept():
    assert "not_keyword" not in guard("plumbers in Leeds", {"sector": ["plumber"], "not_keyword": ["church"]}).filters
    assert guard("plumbers in Leeds not churches", {"sector": ["plumber"], "not_keyword": ["church"]}).filters["not_keyword"] == ["church"]


def test_trade_becomes_sic_codes():
    g = guard("electricians in Oxford", {"sector": ["electrician"], "towns": ["Oxford"]})
    assert g.filters["sic_codes"] == ["43210"] and "sector" not in g.filters


def test_phone_and_email_means_both_and_or_means_either():
    both = guard("plumbers with phone and email", {"sector": ["plumber"], "has_email_or_phone": True}).filters
    assert both["has_phone"] and both["has_email"] and "has_email_or_phone" not in both
    either = guard("plumbers with phone or email", {"sector": ["plumber"], "has_phone": True, "has_email": True}).filters
    assert either["has_email_or_phone"] and "has_phone" not in either


def test_same_input_same_output():
    f = {"sector": ["plumber"], "towns": ["Reading"]}
    assert guard("plumbers in Reading", f).filters == guard("plumbers in Reading", f).filters


def test_summary_line_counts():
    assert "415 companies" in summary_line({"towns": ["Reading"]}, 415)


def test_county_uses_postcode_areas_not_town_list():
    g = guard("cafes in Oxfordshire", {"keyword": ["cafe"], "towns": ["Oxford", "Banbury", "Witney", "Bicester"]})
    assert g.filters["postcode_prefixes"] == ["OX"] and "towns" not in g.filters


def test_one_named_town_is_kept():
    g = guard("cafes in Oxford", {"keyword": ["cafe"], "towns": ["Oxford"]})
    assert g.filters["towns"] == ["Oxford"] and "postcode_prefixes" not in g.filters


def test_reply_is_built_from_the_count_and_drops_model_numbers():
    from app.services.search_guard import reply_text
    out = reply_text("Plumbers · 415 companies", ["Read \"phone and email\" as both"], [], "I found 9,205 of them. Here is the list.")
    assert "415 companies" in out and "9,205" not in out and "Here is the list." in out


def test_why_matched_names_trade_place_and_contact():
    from app.services.search_guard import why_matched
    card = {"industry": "Plumbing", "postcode": "OX1 2AB", "phone": "01865 000000", "region": "Oxford"}
    out = why_matched(card, {"sic_codes": ["43220"], "postcode_prefixes": ["OX"], "has_phone": True})
    assert "Plumbing" in out and "OX1 2AB" in out and "has a phone" in out
