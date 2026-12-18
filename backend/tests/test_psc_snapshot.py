import json
import zipfile
from datetime import date

import pytest

from app.services import company_contacts as CC
from app.services import psc_snapshot as PS


def line(num, **data):
    return json.dumps({"company_number": num, "data": data})


OWNER_A = dict(kind="individual-person-with-significant-control", name="Mrs Jane Doe", notified_on="2016-04-06", nationality="British",
               country_of_residence="England", date_of_birth={"month": 2, "year": 1977},
               natures_of_control=["ownership-of-shares-75-to-100-percent", "voting-rights-75-to-100-percent"])
OWNER_B = dict(kind="corporate-entity-person-with-significant-control", name="Holdco Ltd", notified_on="2019-01-01",
               natures_of_control=["ownership-of-shares-25-to-50-percent"])
STATEMENT = dict(kind="persons-with-significant-control-statement", statement="no-individual-or-entity-with-signficant-control")
TOTALS = json.dumps({"data": {"kind": "totals#persons-of-significant-control-snapshot", "persons_of_significant_control_count": 3}})


def test_owner_lines_map_like_the_api_and_others_are_skipped(tmp_path):
    p = tmp_path / "part.txt"
    p.write_text("\n".join([line("00000001", **OWNER_A), line("00000002", **STATEMENT), "not json", TOTALS, ""]), encoding="utf-8")
    stats = {}
    got = list(PS.owners_in(str(p), stats))
    assert stats == {"lines": 3, "bad_lines": 1}
    assert got == [("00000001", {"name": "Mrs Jane Doe", "kind": "individual-person-with-significant-control", "notified_on": "2016-04-06",
                                 "nature_of_control": "ownership-of-shares-75-to-100-percent, voting-rights-75-to-100-percent",
                                 "nationality": "British", "country_of_residence": "England", "born_year": "1977"})]
    ctl = CC.controllers([got[0][1]])
    assert ctl[0]["name"] == "Mrs Jane Doe" and len(ctl[0]["controls"]) == 2


def test_grouper_holds_the_last_company_until_it_ends():
    g = PS.Grouper()
    assert g.feed([("A", {"n": 1}), ("A", {"n": 2}), ("B", {"n": 3})]) == {"A": [{"n": 1}, {"n": 2}]}
    assert g.feed([("B", {"n": 4}), ("C", {"n": 5})]) == {"B": [{"n": 3}, {"n": 4}]}
    assert g.flush() == {"C": [{"n": 5}]}
    assert g.out_of_order == 0
    g.feed([("D", {}), ("B", {})])
    assert g.out_of_order == 1


def test_part_links_take_the_newest_snapshot_in_part_order():
    page = ('<a href="psc-snapshot-2026-12-17_2of3.zip">2</a><a href="psc-snapshot-2026-12-17_10of3.zip">10</a>'
            '<a href="psc-snapshot-2026-12-17_1of3.zip">1</a><a href="psc-snapshot-2026-12-16_1of3.zip">old</a>')
    day, urls = PS.part_links(page)
    assert day == "2026-12-17"
    assert [u.rsplit("/", 1)[-1] for u in urls] == ["psc-snapshot-2026-12-17_1of3.zip", "psc-snapshot-2026-12-17_2of3.zip", "psc-snapshot-2026-12-17_10of3.zip"]
    assert urls[0] == "https://download.companieshouse.gov.uk/psc-snapshot-2026-12-17_1of3.zip"


@pytest.mark.db
async def test_loader_writes_whole_companies_across_parts_and_skips_unchanged(db, tmp_path):
    from app.models.models import BusinessRecord

    def rec(i, number):
        return BusinessRecord(id=f"psc{i}", identity_hash=f"ph{i}", name=f"Firm {i} Ltd", registration_number=number, status="Active",
                              postcode="OX1 1AA", website="", email="", phone="")

    db.add_all([rec(1, "00000001"), rec(2, "00000002"), rec(3, "00000003")])
    await db.commit()

    def part(name, lines):
        path = tmp_path / name
        with zipfile.ZipFile(path, "w") as zf:
            zf.writestr(name.replace(".zip", ".txt"), "\n".join(lines))
        return str(path)

    p1 = part("p1.zip", [line("00000001", **OWNER_A), line("00000002", **OWNER_A)])
    p2 = part("p2.zip", [line("00000002", **OWNER_B), line("00000003", **STATEMENT), line("99999999", **OWNER_A), TOTALS])
    day = date(2026, 12, 17)
    g = PS.Grouper()
    first = await PS.load_file(p1, day, g, last=False)
    second = await PS.load_file(p2, day, g, last=True)
    assert first["updated"] == 1 and second["updated"] == 1  # company 2 spans both parts and is written once, with both owners
    db.expire_all()
    rows = {r.registration_number: r for r in (await db.execute(BusinessRecord.__table__.select())).all()}
    assert [o["name"] for o in rows["00000002"].significant_control] == ["Mrs Jane Doe", "Holdco Ltd"]
    assert rows["00000001"].owners_snapshot_on == day
    assert rows["00000003"].significant_control is None and rows["00000003"].owners_snapshot_on is None

    again = await PS.load_file(part("p3.zip", [line("00000001", **OWNER_A)]), date(2026, 12, 18), PS.Grouper(), last=True)
    assert again["updated"] == 0
    db.expire_all()
    assert (await db.get(BusinessRecord, "psc1")).owners_snapshot_on == day
