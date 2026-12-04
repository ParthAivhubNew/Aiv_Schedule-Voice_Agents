"""D2 (plan 17): a regional manager is view only on the server, through the API and not only the screen. Nobody but the advisor who owns a territory writes in it, administrators included."""
import pytest

from app.core.tenancy import org_scope
from app.models.models import BusinessActivity, OperatorDataScope
from app.services import team_activity as TA
from sqlalchemy import select
from tests.conftest import make_user
from tests.test_territory import ORG, client, fresh, world  # noqa: F401  (fresh: the territory test's own setup, used here too)

pytestmark = pytest.mark.db

WRITES = [
    ("/api/territory/business/b2/activities", {"kind": "visit", "outcome": "no_answer", "note": "x"}),
    ("/api/territory/business/b2/permissions", {"channel": "email", "method": "visit", "wording": "Yes to email"}),
    ("/api/territory/business/b2/do-not-contact", {"reason": "x"}),
    ("/api/territory/business/b2/check-tps", {}),
    ("/api/territory/business/b4/google", None),
]


async def test_every_territory_write_from_a_regional_manager_or_an_admin_is_refused(db):
    w = await world(db)
    boss, tb = await make_user(db, "tboss", "Regional manager", org_id=ORG)
    with org_scope(ORG):
        row = (await db.execute(select(OperatorDataScope).where(OperatorDataScope.operator_id == w["u1"].id))).scalars().one()
        row.manager_id = boss.id
        db.add(OperatorDataScope(operator_id=boss.id, org_id=ORG, districts=["BN1"]))  # even with districts of their own
        await db.commit()
    async with client(tb) as c:
        for path, body in WRITES:
            for params in ({}, {"for": w["u1"].id}):
                r = await c.post(path, json=body, params=params)
                assert r.status_code == 403, (path, params, r.text)
        for method in ("put", "patch", "delete"):  # any other way of changing an activity, now or later
            assert (await getattr(c, method)("/api/territory/activities/act_1")).status_code == 403
    async with client(w["adm"]) as c:
        for path, body in WRITES:
            r = await c.post(path, json=body, params={"for": w["u1"].id})
            assert r.status_code == 403 and r.json()["detail"].startswith("View only."), (path, r.text)
        for method in ("patch", "delete"):  # an administrator has no territory of their own, so no entries to change
            kw = {"json": {"note": "x"}} if method == "patch" else {}
            assert (await c.request(method.upper(), "/api/territory/activities/act_1", **kw)).status_code == 403
        assert (await c.get("/api/territory", params={"for": w["u1"].id})).status_code == 200  # looking stays open
    with org_scope(ORG):
        assert (await db.execute(select(BusinessActivity))).scalars().all() == []  # nothing the manager or the admin sent was saved


def test_the_write_guard_allows_your_own_territory_only():
    TA.write_guard({"is_admin": False}, {"own": True})
    for ctx in ({"is_admin": False}, {"is_admin": False, "perms": {"leadgen": "full"}}, {"is_admin": True}, {"is_admin": True, "type": "api_key"}):
        with pytest.raises(TA.ViewOnly) as err:
            TA.write_guard(ctx, {"own": False})
        assert err.value.status == 403 and err.value.detail.startswith("View only.")


async def test_the_territory_routes_refuse_a_write_for_someone_else_even_with_leads_full(db, monkeypatch):
    """The explicit check in api/territory.py, not only the path rule: an advisor (Leads "full") whose request resolves to another advisor's
    territory is refused on every write route, and so are C7's change and delete when they name someone else."""
    from app.services import territory as T

    w = await world(db)
    real = T.resolve

    async def someone_elses(db_, ctx, for_id=""):
        out = await real(db_, ctx, "")
        return {**out, "operator_id": w["u2"].id, "own": False}

    monkeypatch.setattr(T, "resolve", someone_elses)
    async with client(w["t1"]) as c:
        for path, body in WRITES:
            r = await c.post(path, json=body)
            assert r.status_code == 403 and r.json()["detail"].startswith("View only."), (path, r.text)
        assert (await c.get("/api/territory")).status_code == 200  # reading stays open
    monkeypatch.setattr(T, "resolve", real)
    async with client(w["t1"]) as c:
        for method in ("patch", "delete"):
            kw = {"json": {"note": "x"}} if method == "patch" else {}
            r = await c.request(method.upper(), "/api/territory/activities/act_1", params={"for": w["u2"].id}, **kw)
            assert r.status_code == 403 and r.json()["detail"].startswith("View only."), (method, r.text)
    with org_scope(ORG):
        assert (await db.execute(select(BusinessActivity))).scalars().all() == []


async def test_a_regional_manager_reads_their_own_advisors_list_and_each_open_is_recorded(db):
    """D4: `for` an advisor they manage is allowed (read only, with the activity filters); anyone else's is refused; page 1 is audited."""
    from app.models.models import AuditLog

    w = await world(db)
    boss, tb = await make_user(db, "tboss4", "Regional manager", org_id=ORG)
    with org_scope(ORG):
        row = (await db.execute(select(OperatorDataScope).where(OperatorDataScope.operator_id == w["u1"].id))).scalars().one()
        row.manager_id = boss.id
        await db.commit()
    async with client(tb) as c:
        assert [p["id"] for p in (await c.get("/api/territory/people")).json()["people"]] == [w["u1"].id]
        r = await c.get("/api/territory", params={"for": w["u1"].id})
        assert r.status_code == 200, r.text
        out = r.json()
        assert out["person"] == {"id": w["u1"].id, "name": out["person"]["name"], "own": False, "read_only": True}
        assert {"contacted", "visited", "called", "wrote", "permission", "interested", "not_contacted", "flagged"} <= set(out["counts"])
        assert out["counts"]["not_contacted"] == out["counts"]["all"]  # nothing logged yet
        assert (await c.get("/api/territory", params={"for": w["u1"].id, "page": 2})).status_code == 200
        assert (await c.get("/api/territory", params={"for": w["u2"].id})).status_code == 403  # not theirs
    with org_scope(ORG):
        seen = (await db.execute(select(AuditLog).where(AuditLog.action == "territory.viewed"))).scalars().all()
    assert [(a.target, a.actor_id) for a in seen] == [(w["u1"].id, boss.id)]  # page 2 isn't another open
