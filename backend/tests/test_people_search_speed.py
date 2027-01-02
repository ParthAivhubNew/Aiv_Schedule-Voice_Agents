"""The People tab reads its companies once: the page, the totals and which companies to read next all come from that one read."""
import pytest
from sqlalchemy import text

from app.services import business_records as BR

pytestmark = pytest.mark.db

DIRECTOR = [{"name": "SMITH, Jane", "role": "director", "appointed_on": "2020-01-01"}]
SECRETARY = [{"name": "BROWN, Tom", "role": "secretary", "appointed_on": "2020-01-01"}]
LEFT = DIRECTOR + [{**SECRETARY[0], "resigned_on": "2022-01-01"}]
FIRM = DIRECTOR + [{"name": "ACME SECRETARIES LIMITED", "role": "corporate-secretary"}]


@pytest.fixture(autouse=True)
def _fresh():
    BR._PEOPLE_HEADS.clear()
    BR._SLOW_ORDERS.clear()
    BR._RANKING[0] = 0.0
    yield
    BR._PEOPLE_HEADS.clear()
    BR._SLOW_ORDERS.clear()


async def _seed(db, officers, town="LEEDS"):
    from app.models.models import BusinessRecord

    db.add_all([BusinessRecord(id=f"b{i:03d}", identity_hash=f"h{i:03d}", name=f"Firm {i} Ltd", registration_number=f"{i:08d}", region=town, status="Active", rank_score=1000 - i,
                               company_category="Private Limited Company", officers=o) for i, o in enumerate(officers)])
    await db.flush()
    await db.execute(text("UPDATE business_records SET officers = NULL WHERE officers::text = 'null'"))  # never read: no value at all, as in the bulk load
    await db.commit()


async def _every_page(db, filters, limit, **kw):
    out, offset = [], 0
    while True:
        r = await BR.search_people(db, filters, limit=limit, offset=offset, **kw)
        ids = list(dict.fromkeys(p["company"].id for p in r["people"]))
        out += ids
        offset += limit
        if len(ids) < limit:
            return out, r


@pytest.mark.parametrize("filters", [{"towns": ["Leeds"]}, {}])
async def test_pages_follow_on_with_no_repeats_or_gaps_while_the_read_grows(db, monkeypatch, filters):
    monkeypatch.setattr(BR, "PEOPLE_HEAD", 3)
    monkeypatch.setattr(BR, "PEOPLE_HEAD_WHOLE", 3)
    await _seed(db, [DIRECTOR if i % 3 == 0 else None for i in range(40)])
    first = await BR.search_people(db, filters, limit=4)
    assert first["total_capped"] is True and first["fill_ids"]
    ids, last = await _every_page(db, filters, 4)
    assert ids == [f"b{i:03d}" for i in range(0, 40, 3)]
    assert last["companies_total"] == 14 and last["total_capped"] is False


async def test_empty_and_missing_officer_lists_are_not_companies_with_people(db):
    await _seed(db, [DIRECTOR, [], None, DIRECTOR])
    out = await BR.search_people(db, {"towns": ["Leeds"]})
    assert out["companies_total"] == 2 and out["fill_ids"] == ["b002"]


async def test_a_job_title_counts_only_companies_with_someone_in_that_job_now(db):
    await _seed(db, [SECRETARY, LEFT, FIRM, DIRECTOR, SECRETARY])
    out = await BR.search_people(db, {"towns": ["Leeds"]}, title="secretary")
    assert [p["company"].id for p in out["people"]] == ["b000", "b004"]
    assert out["companies_total"] == 2 and out["total_capped"] is False


async def test_people_just_read_from_the_register_show_at_once(db):
    await _seed(db, [DIRECTOR, None])
    assert (await BR.search_people(db, {"towns": ["Leeds"]}))["companies_total"] == 1
    (await db.get(BR.BusinessRecord, "b001")).officers = SECRETARY
    await db.commit()
    assert (await BR.search_people(db, {"towns": ["Leeds"]}))["companies_total"] == 2


async def test_a_title_on_a_list_too_long_to_check_says_so(db, monkeypatch):
    for name, value in (("PEOPLE_HEAD", 5), ("PEOPLE_TITLE_MAX", 5)):
        monkeypatch.setattr(BR, name, value)
    await _seed(db, [DIRECTOR] * 30)
    out = await BR.search_people(db, {"towns": ["Leeds"]}, title="zookeeper")
    assert out["people"] == [] and out["total_capped"] is True and "Only the first" in out["slow_note"]


async def test_one_organisations_kept_read_is_never_used_for_another(db):
    from app.core.tenancy import org_scope

    await _seed(db, [DIRECTOR] * 2)
    for org in ("org_acme", "org_other"):
        with org_scope(org):
            await BR.search_people(db, {"towns": ["Leeds"]})
    assert len(BR._PEOPLE_HEADS) == 2


async def test_companies_whose_people_have_all_left_neither_count_nor_end_the_paging(db):
    gone = [{**DIRECTOR[0], "resigned_on": "2024-01-01"}]
    await _seed(db, [gone, DIRECTOR, DIRECTOR, DIRECTOR])
    assert (await BR.search_people(db, {"towns": ["Leeds"]}))["companies_total"] == 3
    first = await BR.search_people(db, {"towns": ["Leeds"]}, limit=2)
    last = await BR.search_people(db, {"towns": ["Leeds"]}, limit=2, offset=2)
    assert [p["company"].id for p in first["people"]] == ["b001"] and first["more"] is True  # a short page is not the last one
    assert [p["company"].id for p in last["people"]] == ["b002", "b003"] and last["more"] is False


async def test_the_people_tab_opens_with_no_filters_without_checking_the_whole_register_first(db, monkeypatch):
    import httpx

    from app.main import app
    from app.services import search_resolve
    from tests.conftest import make_user

    async def never(*a, **k):
        raise AssertionError("nothing was asked, so there is nothing to check")

    monkeypatch.setattr(search_resolve, "resolve", never)
    await _seed(db, [DIRECTOR, None])
    _, token = await make_user(db, "ps1", "Admin", org_id="org_acme")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", headers={"Authorization": f"Bearer {token}"}) as c:
        r = await c.post("/api/leads/people/search", json={"filters": {}})
    assert r.status_code == 200 and [p["name"] for p in r.json()["people"]] == ["SMITH, Jane"] and r.json()["more"] is False


async def test_a_thin_trade_takes_in_side_activities_on_the_people_tab_too(db):
    await _seed(db, [DIRECTOR, DIRECTOR, DIRECTOR])
    await db.execute(text("UPDATE business_records SET sic_codes = CASE id WHEN 'b002' THEN '|69201|' WHEN 'b001' THEN '|45112|69201|' ELSE '|56102|' END"))
    await db.commit()
    out = await BR.search_people(db, {"towns": ["Leeds"], "sic_codes": ["69201"]})
    assert out["broadened"] is True and [p["company"].id for p in out["people"]] == ["b002", "b001"]  # the main trade first


async def test_the_index_walk_does_not_leak_into_the_next_query(db):
    await _seed(db, [DIRECTOR])
    await BR.search_people(db, {})
    for name in ("enable_seqscan", "enable_bitmapscan", "enable_sort"):
        assert (await db.execute(text(f"SHOW {name}"))).scalar() == "on"
