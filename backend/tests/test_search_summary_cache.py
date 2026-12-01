"""The figures beside a Find Leads list (total, Full/Partial/Basic, saved) are counted once per search and remembered for a few
minutes: counting a wide list took 10-15 s on live, and the screen asked again on every page."""
import pytest

from app.services import business_records as BR


def _rec(i, **kw):
    from app.models.models import BusinessRecord

    base = dict(id=f"zz{i}", identity_hash=f"zzh{i}", name=f"Zed Firm {i}", status="Active", postcode="ZZ1 1AA", sic_codes="|69201|")
    base.update(kw)
    return BusinessRecord(**base)


@pytest.mark.db
async def test_the_figures_are_counted_once_per_search_and_again_after_a_save(db):
    from app.models.models import LeadAccount

    db.add_all([_rec(i) for i in range(3)])
    await db.commit()
    filters = {"postcode_prefixes": ["ZZ1"]}

    assert (await BR.search_summary(db, filters))["total"] == 3
    db.add(_rec(9))  # a company arrives while the figures are remembered
    await db.commit()
    assert (await BR.search_summary(db, filters))["total"] == 3  # the same search: answered from memory, nothing counted
    assert len(BR._SUMMARIES) == 1

    # Hiding a company is another search, so it is counted.
    assert (await BR.search_summary(db, filters, ["zz0"]))["total"] == 3  # 4 now, one hidden
    # Saving a company changes "Saved", so the same filters are counted again.
    db.add(LeadAccount(id="la_zz1", name="Zed Firm 1", business_record_id="zz1"))
    await db.commit()
    again = await BR.search_summary(db, filters)
    assert again["total"] == 4
    assert len(BR._SUMMARIES) == 3


@pytest.mark.db
async def test_figures_that_ran_out_of_time_are_tried_again_sooner(db, monkeypatch):
    db.add(_rec(1))
    await db.commit()

    async def slow(*a, **k):
        return {"total": 1, "total_capped": False, "tiers": None, "saved_total": None, "total_all": None, "broadened": False}

    monkeypatch.setattr(BR, "_count_summary", slow)
    await BR.search_summary(db, {"postcode_prefixes": ["ZZ1"]})
    (when, figures, ttl), = BR._SUMMARIES.values()
    assert ttl == BR._SUMMARY_MISS_TTL < BR._SUMMARY_TTL
