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
async def test_an_empty_answer_says_held_versus_could_be_looked_up(db):
    from app.models.models import BusinessRecord

    def rec(i, phone="", email=""):
        return BusinessRecord(id=f"cg{i}", identity_hash=f"cgh{i}", name=f"Reading Plumbing {i} Ltd", status="Active", postcode="RG1 1AA", sic_codes="|43220|",
                              sic_text="43220 - Plumbing", industry="", region="Reading", website="", email=email, phone=phone)

    db.add_all([rec(1, phone="0118 000"), rec(2, phone="0118 001"), rec(3), rec(4), rec(5)])
    await db.commit()
    f = {"sic_codes": ["43220"], "postcode_prefixes": ["RG"], "has_phone": True, "has_email": True}
    gap = await CG.contact_gap(db, f)
    assert (gap["base"], gap["both"], gap["phone"], gap["email"], gap["missing"]) == (5, 0, 2, 0, 5)
    assert gap["text"].startswith("Nobody has everything asked for: 0 have both · 2 have a phone we hold")
    assert "5 could be looked up for about 25 credits" in gap["text"]
    assert gap["remove"] == ["has_email"] and gap["offer"] == "Show the 2 with a phone"
    assert await CG.contact_gap(db, {"sic_codes": ["43220"]}) is None
