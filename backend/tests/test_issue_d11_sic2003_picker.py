import pytest

from app.services import icp


def _rec(i, sic, text):
    from app.models.models import BusinessRecord

    return BusinessRecord(id=f"d11{i}", identity_hash=f"d11h{i}", name=f"D11 Co {i}", status="Active", postcode="OX4 1GB", sic_codes=sic, sic_text=text,
                          industry="", region="Oxford", website="", email="", phone="", registration_number=f"D110000{i}")


@pytest.mark.db
async def test_plumb_offers_sic_2007_codes_only(db):
    db.add_all([
        _rec(1, "|4533|", "4533 - Plumbing"),
        _rec(2, "|4521|4533|", "4521 - Gen construction & civil engineer | 4533 - Plumbing"),
        _rec(3, "|43220|", "43220 - Plumbing, heat and air-conditioning installation"),
        _rec(4, "|46740|", "46740 - Wholesale of hardware, plumbing and heating equipment and supplies"),
    ])
    await db.commit()
    icp._SIC_CACHE.clear()
    got = await icp.sic_search(db, "plumb")
    assert [c["code"] for c in got] == ["43220", "46740"]
    assert got[0]["text"] == "Plumbing, heat and air-conditioning installation"
    icp._SIC_CACHE.clear()
    assert [c["code"] for c in await icp.sic_search(db, "4533")] == ["43220"]


@pytest.mark.db
async def test_old_code_alone_shows_its_2007_code(db):
    db.add(_rec(5, "|4533|", "4533 - Plumbing"))
    await db.commit()
    icp._SIC_CACHE.clear()
    assert await icp.sic_search(db, "plumb") == [{"code": "43220", "text": "Plumbing"}]


@pytest.mark.db
async def test_typed_old_code_still_offers_its_2007_code_when_the_lookup_fails_and_is_not_cached(db, monkeypatch):
    from sqlalchemy.ext.asyncio import AsyncSession

    real = AsyncSession.execute
    calls = {"n": 0}

    async def boom(self, stmt, *a, **k):
        calls["n"] += 1
        if "LIMIT" in str(stmt).upper() and calls["n"] < 3:
            raise RuntimeError("statement timeout")
        return await real(self, stmt, *a, **k)

    icp._SIC_CACHE.clear()
    monkeypatch.setattr(AsyncSession, "execute", boom)
    got = await icp.sic_search(db, "4533")
    assert [c["code"] for c in got] == ["43220"]
    assert "4533" not in icp._SIC_CACHE
