"""Many people running the same search count it once, and a re-import of an unchanged row leaves it alone."""
import asyncio
import time

from sqlalchemy import select

from app.models.models import BusinessRecord
from app.services import business_records as BR


async def test_identical_counts_run_once_even_when_they_run_out(monkeypatch):
    calls = []

    async def slow_count(db, where):
        calls.append(1)
        await asyncio.sleep(0.5)
        return BR._Uncounted(BR.COUNT_CAP + 1)

    monkeypatch.setattr(BR, "_count_now", slow_count)
    monkeypatch.setattr(BR, "_count_key", lambda where: "same-search")
    BR._COUNTS.clear()
    started = time.monotonic()
    got = await asyncio.gather(*[BR._remember_count(None, None) for _ in range(3)])
    assert len(calls) == 1
    assert time.monotonic() - started < 1.2
    assert all(isinstance(n, BR._Uncounted) for n in got)
    BR._COUNTS.clear()


def _row(**extra):
    return {"name": "Same Rows Ltd", "registration_number": "SR000001", "region": "LEEDS", "postcode": "LS1 4AP", "status": "Active",
            "company_category": "Private Limited Company", "raw": {"CompanyNumber": "SR000001"}, **extra}


async def _record(db):
    db.expire_all()
    return (await db.execute(select(BusinessRecord).where(BusinessRecord.registration_number == "SR000001"))).scalar_one()


async def test_an_unchanged_reimport_is_skipped_but_a_change_or_new_source_still_lands(db):
    await BR.bulk_upsert(db, source_id="ds_ch", rows=[_row()])
    await db.commit()
    first = (await _record(db)).updated_at

    await BR.bulk_upsert(db, source_id="ds_ch", rows=[_row()])
    await db.commit()
    assert (await _record(db)).updated_at == first

    await BR.bulk_upsert(db, source_id="ds_ch", rows=[_row(status="Dissolved")])
    await db.commit()
    rec = await _record(db)
    assert rec.status == "Dissolved" and rec.updated_at > first

    await BR.bulk_upsert(db, source_id="ds_other", rows=[_row(status="Dissolved")])
    await db.commit()
    assert {s["source_id"] for s in (await _record(db)).sources} == {"ds_ch", "ds_other"}
