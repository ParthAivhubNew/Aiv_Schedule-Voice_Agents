"""D-19: a place inside a town is searched as that place, for every place, not only the one that was reported."""
import random

import pytest

from app.services import business_records as BR
from app.services import lead_filters, place_reader, places
from app.services.data_source_connector import DEFAULT_ALIAS_MAP
from app.services.search_guard import answers, guard, why_matched


def _read(message, towns=(), current=None, **more):
    return guard(message, {**({"towns": list(towns)} if towns else {}), **more}, current)


@pytest.mark.parametrize("sent", [["Langley", "Slough"], ["Slough"], ["Langley"], [], ["Langley, Slough"]])
def test_an_area_is_never_the_whole_town_whatever_the_ai_sent(sent):
    f = _read("businesses with less than 20 employees in Langley, Slough", sent).filters
    assert f["areas"] == ["Langley, Slough"] and "towns" not in f and f["employees_max"] == 19
    assert [c for c in lead_filters.describe(f) if "Slough" in c] == ["Area: Langley, Slough"]


@pytest.mark.parametrize("message,towns,areas,left", [
    ("plumbers in Headingley, Leeds", ["Headingley", "Leeds"], ["Headingley, Leeds"], None),
    ("salons in Clifton, Bristol", ["Bristol"], ["Clifton, Bristol"], None),
    ("businesses in Slough (Langley)", ["Slough", "Langley"], ["Langley, Slough"], None),
    ("shops in Camden, London", ["Camden", "London"], ["Camden, London"], None),
    ("companies in Datchet, Slough", ["Datchet", "Slough"], ["Datchet, Windsor and Maidenhead"], None),
    ("dentists in Langley, Berkshire", ["Langley"], ["Langley, Slough"], None),
    ("businesses in Langley and Colnbrook, Slough", ["Langley", "Colnbrook", "Slough"], ["Langley, Slough", "Colnbrook, Slough"], None),
    ("cafes in Leeds, Bradford and Didsbury", ["Leeds", "Bradford", "Didsbury"], ["Didsbury, Manchester"], ["Leeds", "Bradford"]),
    ("companies in Slough", ["Slough"], None, ["Slough"]),
    ("cafes in Leeds and Bradford", ["Leeds", "Bradford"], None, ["Leeds", "Bradford"]),
    ("dentists in Reading, Berkshire", ["Reading"], None, ["Reading"]),
    ("shops in Brighton", ["Brighton"], None, ["Brighton"]),
    ("shops in Brighton, Sussex", ["Brighton"], None, ["Brighton"]),
    ("shops in Preston, Brighton and Hove", ["Preston", "Brighton and Hove"], ["Preston, Brighton and Hove"], None),
    ("shops in Belfast", ["Belfast"], None, ["Belfast"]),
    ("shops in Kenton, London", ["Kenton", "London"], ["Kenton, London"], None),
    ("shops in Ilford", ["Ilford"], ["Ilford, London"], None),
])
def test_what_each_place_means(message, towns, areas, left):
    f = _read(message, towns).filters
    assert (f.get("areas"), f.get("towns")) == (areas, left)


@pytest.mark.parametrize("message,sent,towns,areas", [
    ("shops in Reading, Berkshire", [], ["Reading"], None), ("shops in Reading, Berkshire", ["Berkshire"], ["Reading"], None),
    ("shops in Ealing, London", ["London"], None, ["Ealing, London"]), ("shops in Croydon, London", ["Croydon", "London"], None, ["Croydon, London"]),
])
def test_a_place_is_never_lost(message, sent, towns, areas):
    f = _read(message, sent).filters
    assert (f.get("towns"), f.get("areas")) == (towns, areas)


def test_a_place_from_an_earlier_message_is_still_one_area():
    f = _read("plumbers", ["Langley", "Slough"], sector=["plumber"]).filters
    assert f["areas"] == ["Langley, Slough"] and "towns" not in f
    assert _read("plumbers", ["Leeds", "Bradford"], sector=["plumber"]).filters["towns"] == ["Leeds", "Bradford"]


def test_around_an_area():
    assert _read("firms around Langley, Slough", ["Langley", "Slough"]).filters["areas"] == ["Langley, Slough"]


def test_a_postcode_the_ai_added_for_an_area_is_dropped_and_a_typed_one_kept():
    assert "postcode_prefixes" not in _read("firms in Langley, Slough", ["Slough"], postcode_prefixes=["SL3"]).filters
    assert _read("firms in SL3 8", postcode_prefixes=["SL3 8"]).filters == {"postcode_prefixes": ["SL3 8"]}


def test_the_other_place_settles_a_shared_name():
    assert set(_read("businesses in Langley and Colnbrook under 20 staff", ["Langley", "Colnbrook"]).filters["areas"]) == {"Langley, Slough", "Colnbrook, Slough"}


def test_a_shared_name_alone_is_asked_about():
    ask = _read("small businesses in Langley", ["Langley"]).clarify
    assert ask["question"].startswith("Which Langley?") and answers(ask, "")[0] == ("Langley, Slough", "small businesses in Langley, Slough")
    assert "Newport, Wales" in _read("firms in Newport", ["Newport"]).clarify["options"]


def test_an_unknown_area_is_asked_about_before_the_whole_town():
    ask = _read("firms in Zzyx, Slough", ["Slough"]).clarify
    assert "Zzyx" in ask["question"] and answers(ask, "") == [("All of Slough", "firms in Slough")]
    assert _read("firms in Langly, Slough", ["Langly", "Slough"]).clarify["options"] == ["Langley, Slough", "All of Slough"]
    assert _read("firms in Malone, Belfast", ["Malone", "Belfast"]).clarify["options"] == ["All of Belfast"]


def test_a_trade_is_not_taken_for_a_place():
    f = _read("companies in construction, Leeds", ["Leeds"], sector=["construction"]).filters
    assert f["towns"] == ["Leeds"] and "areas" not in f


def test_a_follow_up_keeps_the_area_and_a_new_place_replaces_it():
    on = {"areas": ["Langley, Slough"], "sic_codes": ["45200"]}
    for sent in ([], ["Langley", "Slough"]):
        f = _read("only ones with a phone", sent, on).filters
        assert f["areas"] == ["Langley, Slough"] and "towns" not in f
    assert "areas" not in _read("now in Leeds", ["Leeds"], on).filters
    assert _read("also include Upton, Slough", ["Upton", "Slough"], on).filters["areas"] == ["Langley, Slough", "Upton, Slough"]


def test_every_area_in_every_town_is_read_as_that_area():
    pool = [p for p in places._all()[0] if p.kind in ("area", "village") and places.town_of(p) and places.key(places.town_of(p).name) != places.key(p.name)]
    for p in random.Random(3).sample(pool, 120):
        town = places.town_of(p).name
        for sent in ([p.name, town], [town]):
            g = _read(f"plumbers in {p.name}, {town}", sent)
            assert g.clarify or ("towns" not in g.filters and len(g.filters["areas"]) == 1), (p.name, town)


def test_a_button_always_settles_the_question():
    shared = [n for n in places._all()[1] if len(places.choices(n)) > 1 and not place_reader._one_town(n)]
    for n in random.Random(3).sample(shared, 40):
        for option, sentence in answers(_read(f"plumbers in {n}", [n]).clarify, ""):
            assert not _read(sentence, [x.strip() for x in option.split(",")]).clarify, (n, sentence)


def test_the_edge_between_two_areas():
    langley, upton = places.find("Langley, Slough"), places.find("Upton, Slough")
    assert places.holds(langley, 51.509069, -0.554069) and places.holds(langley, 51.502633, -0.541882)  # SL3 7EW, SL3 8HA
    assert not places.holds(langley, 51.501753, -0.587599) and places.holds(upton, 51.501753, -0.587599)  # SL3 7LU
    assert not places.holds(langley, 51.475251, -0.516102)  # Colnbrook


def test_filters_keep_the_area_and_an_unknown_one_matches_nothing():
    f = BR.normalize_filters({"areas": ["Langley, Slough"]})
    assert f["areas"] == ["Langley, Slough"] and BR.has_narrowing(f)
    BR.check_filters(f)
    assert "false" in str(BR._area_match("Nowhere, Atall", ())).lower()


def test_a_row_says_which_area_it_matched():
    card = {"postcode": "SL3 8HA", "address": "1 HIGH STREET, LANGLEY, SLOUGH, SL3 8HA", "region": "Slough", "registration_number": "04781010"}
    assert "Area: Langley, Slough" in why_matched(card, {"areas": ["Colnbrook, Slough", "Langley, Slough"]})


def test_the_import_keeps_the_second_address_line():
    assert "RegAddress.AddressLine2" in DEFAULT_ALIAS_MAP["address"]
