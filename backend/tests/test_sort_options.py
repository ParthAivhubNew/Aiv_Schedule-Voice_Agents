"""N-6: results can be sorted by employees, age and distance as well as name and newest."""
from datetime import date

import pytest

from app.services import business_records as BR


def test_the_new_sorts_are_known():
    assert {"employees", "age", "distance"} <= set(BR.SORTS)


@pytest.mark.db
async def test_sort_by_employees_age_and_distance(db):
    from app.models.models import BusinessRecord, PostcodeGeo

    def rec(i, name, pc, emp, born):
        return BusinessRecord(id=f"so{i}", identity_hash=f"soh{i}", name=name, status="Active", postcode=pc, sic_codes="|43220|", employees=emp, incorporated_on=born,
                              sic_text="", industry="", region="Oxford", website="", email="", phone="")

    db.add_all([rec(1, "Small Plumbing Ltd", "OX1 1AA", 3, date(2015, 1, 1)), rec(2, "Big Plumbing Ltd", "OX4 4AA", 80, date(2020, 1, 1)),
                rec(3, "Mid Plumbing Ltd", "OX2 2AA", 25, date(1999, 1, 1)), rec(4, "No Figure Plumbing Ltd", "OX3 3AA", None, date(2005, 1, 1)),
                PostcodeGeo(postcode="OX1 1AA", lat=51.75, lng=-1.26), PostcodeGeo(postcode="OX2 2AA", lat=51.78, lng=-1.28),
                PostcodeGeo(postcode="OX3 3AA", lat=51.76, lng=-1.20), PostcodeGeo(postcode="OX4 4AA", lat=51.72, lng=-1.21)])
    await db.commit()
    names = lambda out: [r.name for r in out["rows"]]  # noqa: E731
    base = {"postcode_prefixes": ["OX"]}

    out = await BR.search_filtered(db, base, limit=50, stats=False, sort="employees")
    assert names(out) == ["Big Plumbing Ltd", "Mid Plumbing Ltd", "Small Plumbing Ltd", "No Figure Plumbing Ltd"]
    out = await BR.search_filtered(db, base, limit=50, stats=False, sort="age")
    assert names(out) == ["Mid Plumbing Ltd", "No Figure Plumbing Ltd", "Small Plumbing Ltd", "Big Plumbing Ltd"]
    out = await BR.search_filtered(db, {**base, "near": {"postcode": "OX1 1AA", "miles": 20, "districts": ["OX1", "OX2", "OX3", "OX4"]}}, limit=50, stats=False, sort="distance")
    assert names(out)[0] == "Small Plumbing Ltd" and names(out)[-1] == "Big Plumbing Ltd"
    out = await BR.search_filtered(db, base, limit=50, stats=False, sort="distance")
    assert out["sort_used"] != "distance"
