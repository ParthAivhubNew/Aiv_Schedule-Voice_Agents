import pytest

from app.services import post_ideas as PI


@pytest.mark.parametrize("raw,people", [
    ("69201 - Accounting and auditing activities", "accountants"),
    ("69202", "accountants"),
    ("Accounting and auditing activities", "accountants"),
    ("86900", "health services"),
    ("Other human health activities", "health services"),
    ("Construction of domestic buildings", "builders"),
    ("Hairdressing and other beauty treatment", "hair and beauty salons"),
    ("Other sporting activities", "sports businesses"),
    ("62020 - Information technology consultancy activities", "IT consultants"),
    ("Growing of cereals (except rice), leguminous crops and oil seeds", "growers of cereals"),
])
def test_an_industry_reads_the_way_people_say_it(raw, people):
    assert PI.plain_industry(raw)[1] == people


@pytest.mark.parametrize("raw", ["82990", "82990 - Other business support service activities n.e.c.", "Other service activities", "12345", ""])
def test_an_industry_that_says_nothing_gives_no_headline(raw):
    assert PI.plain_industry(raw) is None


def test_no_headline_ever_shows_a_code():
    for raw in ("69201 - Accounting and auditing activities", "4520 - Maintenance and repair of motor vehicles", "10710 - Manufacture of bread; manufacture of fresh pastry goods"):
        label, people = PI.plain_industry(raw)
        assert not any(c.isdigit() for c in label + "".join(t.format(s=people, where="") for t in PI.SECTOR_IDEAS if not t.startswith("3")))


def test_a_shop_is_not_taken_for_the_trade_it_sells_to():
    assert PI.plain_industry("Wholesale of hairdressing supplies")[1] == "wholesalers of hairdressing supplies"


def test_only_an_unknown_bare_code_needs_the_register():
    assert PI.needs_text("10710") and not PI.needs_text("69201") and not PI.needs_text("10710 - Manufacture of bread")
