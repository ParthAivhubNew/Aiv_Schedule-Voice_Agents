"""D-24: a contact keeps their surname, wherever the name was read from, and is never greeted by a name their address contradicts."""
import json
from types import SimpleNamespace

import pytest

from app.services import contact_names as CN
from app.services import enrichment_service as ES

NORSK = "Norsk European Wholesale Limited"
OFFICERS = [{"name": "MEEKING, Nigel David", "role": "director"}, {"name": "HOLM, Anna", "role": "secretary"}]


def read(text, company=NORSK):
    return CN.named_with_role(text, ES._EXEC_TITLES, company, ES._LABEL_WORDS | ES._ROLE_WORDS | ES._NON_NAME_WORDS)


@pytest.mark.parametrize("text, name", [
    ("Nigel David Meeking, Managing Director", "Nigel David Meeking"),
    ("MEEKING, Nigel David - Managing Director since 2004", "Nigel Meeking"),
    ("Norsk European Wholesale Limited. MEEKING, Nigel David. Managing Director", "Nigel Meeking"),
    ("NORSK EUROPEAN WHOLESALE LIMITED, Nigel Meeking, Managing Director", "Nigel Meeking"),
    ("Contact Nigel Meeking, Managing Director", "Nigel Meeking"),
    ("Nigel Meeking, Norsk European Wholesale Managing Director", "Nigel Meeking"),
    ("Mary-Ann O'Brien is the Founder", "Mary-Ann O'Brien"),
    ("Ludwig van Beethoven, CEO", "Ludwig van Beethoven"),
    ("Alice J. McDonald (CEO)", "Alice J. McDonald"),
    ("Zoë Müller, Founder", "Zoë Müller"),
])
def test_the_whole_name_is_read_beside_a_job_title(text, name):
    assert read(text)[0] == name


@pytest.mark.parametrize("text", ["Norsk European Wholesale Managing Director", "Contact Sales, Managing Director", "Our Founder", "UK, Managing Director", ""])
def test_a_company_or_a_label_is_never_a_person(text):
    assert read(text) is None


def test_a_surname_shared_with_the_company_is_kept():
    assert read("Nigel David Meeking, Managing Director", "Meeking Ltd")[0] == "Nigel David Meeking"
    assert read("MEEKING, Nigel David, Managing Director", "Meeking Ltd")[0] == "Nigel Meeking"


@pytest.mark.parametrize("raw, shown, parts", [
    ("MEEKING, Nigel David", "Nigel Meeking", ("Nigel David", "Meeking")),
    ("Meeking, Nigel", "Nigel Meeking", ("Nigel", "Meeking")),
    ("VAN DER BERG, Jan", "Jan Van der Berg", ("Jan", "Van der Berg")),
    ("SMITH, John, Dr", "John Smith", ("John", "Smith")),
    ("Mary Ann Smith", "Mary Ann Smith", ("Mary Ann", "Smith")),
    ("John Smith, MBA", "John Smith, MBA", ("John", "Smith")),
    ("Dr Jane Doe", "Dr Jane Doe", ("Jane", "Doe")),
    ("Nigel", "Nigel", ("Nigel", "")),
    ("", "", ("", "")),
    (None, "", ("", "")),
])
def test_a_name_is_turned_round_and_split(raw, shown, parts):
    assert CN.clean(raw) == shown and CN.split(raw) == parts


@pytest.mark.parametrize("name, email, fits", [
    ("Nigel David", "nigel.meeking@norsk.co.uk", False),
    ("Nigel Meeking", "nigel.meeking@norsk.co.uk", True),
    ("Nigel Meeking", "n.meeking@norsk.co.uk", True),
    ("Nigel Meeking", "nmeeking@norsk.co.uk", True),
    ("Nigel Meeking", "meeking.nigel@norsk.co.uk", True),
    ("Nigel David Meeking", "david.meeking@norsk.co.uk", True),
    ("Nigel", "nigel.meeking@norsk.co.uk", True),
    ("Robert Hall", "bob.hall@x.co.uk", True),
    ("Anthony Hall", "tony.hall@x.co.uk", True),
    ("Anne Smith-Jones", "anne.jones@x.co.uk", True),
    ("Zoë Müller", "zoe.muller@x.co.uk", True),
    ("Nigel Meeking", "sarah.meeking@norsk.co.uk", False),
    ("Nigel Meeking", "sarah.jones@norsk.co.uk", False),
    ("Nigel David", "info@norsk.co.uk", None),
    ("Nigel David", "accounts.payable@norsk.co.uk", None),
    ("Nigel David", "customer-services@norsk.co.uk", None),
    ("Nigel David", "norsk.leeds@norsk.co.uk", None),
    ("Nigel David", "xk42@norsk.co.uk", None),
    ("Nigel David", "", None),
    ("", "nigel.meeking@norsk.co.uk", None),
])
def test_a_name_is_held_against_the_address(name, email, fits):
    assert CN.fits_email(name, email, NORSK) is fits


def test_the_register_completes_a_name_only_when_it_settles_it():
    assert CN.completed("Nigel David", OFFICERS) == "Nigel Meeking"
    assert CN.completed("Nigel David", OFFICERS, "nigel.meeking@norsk.co.uk") == "Nigel Meeking"
    assert CN.completed("Nigel Meeking", OFFICERS) == ""
    assert CN.completed("Nigel David Meeking", OFFICERS) == ""
    assert CN.completed("Nigel David", OFFICERS + [{"name": "SMITH, Nigel David", "role": "director"}]) == ""  # two people it could be
    assert CN.completed("Nigel David", OFFICERS + [{"name": "DAVID, Nigel", "role": "director", "resigned_on": "2020-01-01"}]) == ""  # really his name
    assert CN.completed("Nigel David", [{**OFFICERS[0], "resigned_on": "2020-01-01"}]) == ""
    assert CN.completed("Nigel David", OFFICERS, "nigel.david@norsk.co.uk") == ""  # the address says David is the surname
    assert CN.completed("Nigel", OFFICERS) == "" and CN.completed("Nigel", OFFICERS, "nigel.meeking@norsk.co.uk") == "Nigel Meeking"
    assert CN.completed("Nigel David", None) == ""


@pytest.mark.parametrize("box", ["front.desk", "trade.counter", "property.management", "guest.relations", "lettings.leeds", "head-office", "credit.control"])
def test_a_shared_inbox_of_two_words_is_never_a_mismatch(box):
    assert CN.fits_email("Nigel Meeking", f"{box}@norsk.co.uk") is None


def test_a_surname_that_is_also_a_department_still_counts():
    assert CN.fits_email("Anna West", "anna.west@x.co.uk") is True and CN.fits_email("Nigel David", "nigel.west@x.co.uk") is False


def test_what_the_screens_are_told():
    assert CN.check("Nigel David", "nigel.meeking@norsk.co.uk", OFFICERS)["suggest"] == "Nigel Meeking"
    assert CN.check("Nigel David", "nigel.meeking@norsk.co.uk")["code"] == "email_mismatch"
    assert CN.check("Nigel", "info@norsk.co.uk")["code"] == "no_surname"
    assert CN.check("Nigel Meeking", "info@norsk.co.uk", OFFICERS) is None and CN.check("", "a.b@x.uk") is None


def test_an_email_never_greets_by_a_name_its_address_contradicts():
    from app.services.email_worker import render

    def mail(first, last, email, text="Hi {{first_name}},\n\nHello"):
        return render(text, SimpleNamespace(first_name=first, last_name=last, email=email, company=NORSK, vars=None))

    assert mail("Nigel", "David", "nigel.meeking@norsk.co.uk") == "Hi,\n\nHello"
    assert mail("Nigel", "Meeking", "nigel.meeking@norsk.co.uk") == "Hi Nigel,\n\nHello"
    assert mail("Nigel", "David Meeking", "nigel.meeking@norsk.co.uk") == "Hi Nigel,\n\nHello"
    assert mail("Nigel", "David", "info@norsk.co.uk") == "Hi Nigel,\n\nHello"
    assert mail("Nigel", "David", "nigel.meeking@norsk.co.uk", "{{first_name}}, a question") == "A question"


def test_every_way_of_saving_a_contact_keeps_both_parts():
    from app.models.models import LeadAccount

    a = LeadAccount(name="Norsk", contact_name="MEEKING, Nigel David")
    assert (a.contact_name, a.contact_forenames, a.contact_surname) == ("Nigel Meeking", "Nigel David", "Meeking")
    a.contact_name = "Anna Holm"
    assert (a.contact_name, a.contact_forenames, a.contact_surname) == ("Anna Holm", "Anna", "Holm")


@pytest.mark.db
async def test_the_correction_previews_then_applies_once_and_can_be_undone(db, tmp_path, monkeypatch, capsys):
    from app.models.models import BusinessRecord, EmailCampaign, EmailEnrollment, LeadAccount
    from scripts import fix_contact_names as F

    db.add(BusinessRecord(id="br_n", identity_hash="h_n", raw_data={}, name=NORSK, registration_number="01234567", officers=OFFICERS))
    await db.flush()
    db.add_all([
        LeadAccount(id="acc_1", name=NORSK, contact_name="Nigel David", email="nigel.meeking@norsk.co.uk", business_record_id="br_n",
                    research={"people": [{"name": "Nigel David", "role": "Managing Director"}], "proven": True}),
        LeadAccount(id="acc_2", name="Other Ltd", contact_name="Nigel David", email="info@other.co.uk"),
        EmailCampaign(id="cp_1", name="c")])
    await db.flush()
    db.add(EmailEnrollment(id="en_1", campaign_id="cp_1", lead_id="acc_1", email="nigel.meeking@norsk.co.uk", first_name="Nigel", last_name="David"))
    await db.commit()
    before = json.dumps(OFFICERS)
    path = str(tmp_path / "old.jsonl")

    async def stored():
        db.expire_all()
        a, e = await db.get(LeadAccount, "acc_1"), await db.get(EmailEnrollment, "en_1")
        await db.refresh(a), await db.refresh(e)
        got = a.contact_name, a.contact_surname, a.research["people"][0]["name"], e.last_name
        await db.rollback()
        return got

    with F.system_scope():
        await F.run(False, "", path)
        assert '"Nigel David" -> "Nigel Meeking"' in capsys.readouterr().out
        assert await stored() == ("Nigel David", "David", "Nigel David", "David")
        await F.run(True, "", path)
        assert await stored() == ("Nigel Meeking", "Meeking", "Nigel Meeking", "Meeking")
        capsys.readouterr()
        await F.run(True, "", path)
        assert "0 contact names corrected" in capsys.readouterr().out
        await F.undo(path)
        assert await stored() == ("Nigel David", "David", "Nigel David", "David")
    other, biz = await db.get(LeadAccount, "acc_2"), await db.get(BusinessRecord, "br_n")
    assert other.contact_name == "Nigel David" and json.dumps(biz.officers) == before and biz.people_checked_at is None
