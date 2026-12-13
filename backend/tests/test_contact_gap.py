"""AI-7: "phone and email" is AND, the chip says so, and an empty answer says what is held and what could be looked up."""
import pytest

from app.services import contact_gap as CG
from app.services import lead_filters
from app.services.search_guard import guard


def test_and_or_and_the_chip():
    g = guard("plumbers in Reading for which phone number and email is held", {"sector": ["plumber"], "has_email_or_phone": True})
    assert g.filters["has_phone"] and g.filters["has_email"] and "has_email_or_phone" not in g.filters
    chips = lead_filters.describe(g.filters)
    assert "Has phone AND email" in chips and "Has phone" not in chips and "Has email" not in chips
    g = guard("plumbers with a phone or an email", {"sector": ["plumber"], "has_phone": True, "has_email": True})
    assert g.filters["has_email_or_phone"] and "has_phone" not in g.filters


@pytest.mark.db
async def test_an_empty_answer_says_what_is_held_and_offers_a_list(db):
    from app.models.models import BusinessRecord

    def rec(i, phone="", email=""):
        return BusinessRecord(id=f"cg{i}", identity_hash=f"cgh{i}", name=f"Reading Plumbing {i} Ltd", status="Active", postcode="RG1 1AA", sic_codes="|43220|",
                              sic_text="43220 - Plumbing", industry="", region="Reading", website="", email=email, phone=phone)

    db.add_all([rec(1, phone="0118 000"), rec(2, phone="0118 001"), rec(3), rec(4), rec(5)])
    await db.commit()
    f = {"sic_codes": ["43220"], "postcode_prefixes": ["RG"], "has_phone": True, "has_email": True}
    gap = await CG.contact_gap(db, f)
    assert (gap["base"], gap["both"], gap["phone"], gap["email"]) == (5, 0, 2, 0)
    assert gap["text"].startswith("None of the 5 companies that match the rest of your search has both a phone and an email on file: 2 have a phone, 0 have an email.")
    assert gap["remove"] == ["has_email"] and gap["offer"] == "Show the 2 with a phone"
    assert await CG.contact_gap(db, {"sic_codes": ["43220"]}) is None


@pytest.mark.db
async def test_email_or_phone_offers_the_same_number_the_list_then_shows_and_no_bill(db):
    """Tester, 13 Dec: "402 could be looked up for about 2,010 credits" read as a bill, and "Show the 402 without that filter" showed 0: the 402 was
    counted without the organisation's rules, and the button didn't drop "email or phone" at all (fixed in the page)."""
    from app.models.models import BusinessRecord
    from app.services import business_records as BR

    db.add_all([BusinessRecord(id=f"cgo{i}", identity_hash=f"cgoh{i}", name=f"Oxford Sparks {i} Ltd", status="Active", postcode="OX1 1AA",
                               sic_codes="|43210|", sic_text="43210 - Electrical installation", industry="", region="Oxford", website="", email="", phone="")
                for i in range(3)])
    await db.commit()
    f = {"sic_codes": ["43210"], "postcode_prefixes": ["OX"], "has_email_or_phone": True}
    gap = await CG.contact_gap(db, f)
    listed = await BR.search_filtered(db, {"sic_codes": ["43210"], "postcode_prefixes": ["OX"]}, limit=25, exclude_ids=[])
    assert gap["base"] == listed["total"] == 3
    assert gap["text"] == "None of the 3 companies that match the rest of your search has a phone or an email on file yet. Get contacts can look up the ones you pick (5 credits a company)."
    assert gap["remove"] == ["has_email_or_phone"] and gap["offer"] == "Show the 3 without “Has phone or email”"
    assert "credits." not in gap["text"].split("(")[0]  # no total price anywhere before the per-company one
    assert await CG.contact_gap(db, {"sic_codes": ["43210"], "postcode_prefixes": ["ZZ"], "has_email_or_phone": True}) is None  # nobody at all: no banner


def test_the_assistant_offers_the_same_free_change_as_a_button():
    from app.api.lead_assistant import gap_choices

    either = {"offer": "Show the 120 without “Has phone or email”", "remove": ["has_email_or_phone"], "asked": "either"}
    [c] = gap_choices(either)
    assert c["label"] == either["offer"] and c["prompt"] == "Show them all, without the email or phone filter" and c["recommended"]
    assert gap_choices({"offer": "Show the 2 with a phone", "remove": ["has_email"], "asked": "both"})[0]["prompt"] == "Only the ones with a phone"
    assert gap_choices({"offer": "Show all 5", "remove": ["has_email", "has_phone"], "asked": "both"})[0]["prompt"] == "Show them all, without the phone and email filters"
    assert gap_choices(None) == [] and gap_choices({"offer": ""}) == []


def test_without_the_contact_filter_takes_it_off():
    """The assistant's offer "Show them all, without the email or phone filter" put the filter back on: the guard saw "email or phone" and read it
    as asked for."""
    g = guard("Show them all, without the email or phone filter", {"sic_codes": ["43220"], "towns": ["High Wycombe"], "has_email_or_phone": True})
    assert "has_email_or_phone" not in g.filters and any("Took off the phone or email filter" in c for c in g.changes)
    g = guard("remove the phone filter", {"sic_codes": ["43220"], "has_phone": True, "has_email": True})
    assert "has_phone" not in g.filters and g.filters["has_email"]
    assert guard("plumbers with a phone or an email", {"sector": ["plumber"]}).filters["has_email_or_phone"]
    assert guard("plumbers without a website but with a phone or an email", {"sector": ["plumber"]}).filters["has_email_or_phone"]
    assert "has_email" not in guard("whether or not they have an email", {"sector": ["plumber"], "has_email": True}).filters
