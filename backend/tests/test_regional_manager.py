"""The Regional manager (plan 17, workstream D): the starter role, the migration that gives it to organisations that already exist, and who
manages whom (Administration -> Data access, operator_data_scope.manager_id)."""
import httpx
import pytest
from sqlalchemy import select, text

from app.core import migrations as M
from app.core import permissions as P
from app.core.tenancy import org_scope
from app.main import app
from app.models.models import AuditLog, OperatorDataScope, Role
from tests.conftest import make_user

pytestmark = pytest.mark.db

ORG = "org_rm"


def client(token):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", headers={"Authorization": f"Bearer {token}"})


async def world(db):
    await db.execute(text("INSERT INTO organizations (id, name, slug, status) VALUES (:i, 'RM Org', :i, 'active')"), {"i": ORG})
    await db.commit()
    adm, ta = await make_user(db, "rmadm", "Admin", org_id=ORG)
    boss, tb = await make_user(db, "rmboss", P.REGIONAL_MANAGER, org_id=ORG)
    adv, tadv = await make_user(db, "rmadv", "Operator", org_id=ORG)
    other, tother = await make_user(db, "rmother", "Operator", org_id=ORG)
    return {"adm": ta, "boss": boss, "tb": tb, "adv": adv, "tadv": tadv, "other": other}


def test_the_role_is_view_only_on_leads_and_nothing_else():
    spec = P.SYSTEM_ROLES[P.REGIONAL_MANAGER]
    assert spec["is_admin"] is False
    assert spec["description"] == "Sees their advisors' activity and lists. View only."
    assert spec["levels"]["leadgen"] == P.VIEW
    assert {k: v for k, v in spec["levels"].items() if k != "leadgen"} == {k: P.NONE for k in P.SECTION_KEYS if k != "leadgen"}
    perms = P.merge([spec["levels"]])
    assert P.allows(perms, "leadgen", P.VIEW) and not P.allows(perms, "leadgen", P.FULL)
    for method in ("GET", "POST", "PUT", "PATCH", "DELETE"):  # My territory is open to any signed-in person; its handlers keep each to their own
        assert P.required("/territory/business/b1/activities", method) is None
    assert P.required("/team/activity", "GET") is None


def test_only_regional_manager():
    assert P.only_regional_manager(["Regional manager"])
    assert P.only_regional_manager(["regional manager ", "Regional manager"])
    assert not P.only_regional_manager(["Regional manager", "Membership advisor"])
    assert not P.only_regional_manager(["Regional manager"], is_admin=True)
    assert not P.only_regional_manager([])


async def test_a_new_organisation_gets_the_role(db):
    w = await world(db)
    with org_scope(ORG):
        role = (await db.execute(select(Role).where(Role.org_id == ORG, Role.name == P.REGIONAL_MANAGER))).scalars().one()
    assert role.is_system and not role.is_admin and role.levels["leadgen"] == "view"
    async with client(w["tb"]) as c:
        me = (await c.get("/api/auth/me")).json()
        assert [r["name"] for r in me["roles"]] == [P.REGIONAL_MANAGER] and me["is_admin"] is False
        assert me["permissions"]["leadgen"] == "view" and me["permissions"]["calling"] == "none"


async def test_the_migration_adds_the_role_once_to_existing_organisations_and_never_brings_a_deleted_one_back(db):
    from app.database import engine

    await world(db)
    await db.execute(text("DELETE FROM operator_roles WHERE role_id IN (SELECT id FROM roles WHERE name = :n)"), {"n": P.REGIONAL_MANAGER})
    await db.execute(text("DELETE FROM roles WHERE name = :n"), {"n": P.REGIONAL_MANAGER})  # an organisation from before the role
    await db.execute(text("INSERT INTO roles (id, org_id, name, description, is_admin, is_system, levels) "
                          "VALUES ('role_own_rm', 'org_two', 'regional MANAGER', 'their own', FALSE, FALSE, '{}')"))
    await db.commit()
    async with engine.begin() as conn:
        await M._regional_manager(conn)
        await M._regional_manager(conn)  # safe to run again
    rows = (await db.execute(text("SELECT id, org_id, levels->>'leadgen' FROM roles WHERE lower(name) = 'regional manager' ORDER BY org_id"))).all()
    assert [(r[0], r[1]) for r in rows] == [(f"role_{ORG}_regional_manager", ORG), ("role_own_rm", "org_two")]  # their own role is left alone
    assert rows[0][2] == "view"
    cols = {r[0] for r in (await db.execute(text("SELECT column_name FROM information_schema.columns WHERE table_name = 'operator_data_scope'"))).all()}
    assert "manager_id" in cols


async def test_an_admin_sets_and_clears_an_advisors_regional_manager(db):
    w = await world(db)
    async with client(w["adm"]) as c:
        out = (await c.get("/api/org/data-access")).json()
        assert out["managers"] == [{"id": w["boss"].id, "name": "Rmboss"}]  # only people with the Regional manager role
        r = await c.put(f"/api/org/data-access/{w['adv'].id}", json={"manager_id": w["boss"].id})
        assert r.status_code == 200, r.text
        assert r.json()["manager_id"] == w["boss"].id
        assert r.json()["districts"] == [] and r.json()["allow_export"] is True  # nothing else changed
        users = {u["id"]: u for u in (await c.get("/api/org/data-access")).json()["users"]}
        assert users[w["adv"].id]["manager_id"] == w["boss"].id and users[w["other"].id]["manager_id"] == ""
        r = await c.put(f"/api/org/data-access/{w['adv'].id}", json={"manager_id": ""})
        assert r.status_code == 200 and r.json()["manager_id"] == ""
    with org_scope(ORG):
        row = (await db.execute(select(OperatorDataScope).where(OperatorDataScope.operator_id == w["adv"].id))).scalars().one()
        assert row.manager_id is None
        details = [a.detail for a in (await db.execute(select(AuditLog).where(AuditLog.action == "access.updated"))).scalars().all()]
    assert [(d["old"]["manager_id"], d["new"]["manager_id"]) for d in details] == [("", w["boss"].id), (w["boss"].id, "")]


async def test_a_regional_manager_must_hold_the_role_be_someone_else_and_be_in_the_organisation(db):
    w = await world(db)
    _x, _tx = await make_user(db, "elsewhere", P.REGIONAL_MANAGER, org_id="org_else")
    async with client(w["adm"]) as c:
        r = await c.put(f"/api/org/data-access/{w['adv'].id}", json={"manager_id": w["other"].id})
        assert r.status_code == 400 and r.json()["detail"] == "Choose someone with the Regional manager role."
        r = await c.put(f"/api/org/data-access/{w['boss'].id}", json={"manager_id": w["boss"].id})
        assert r.status_code == 400 and "own regional manager" in r.json()["detail"]
        assert (await c.put(f"/api/org/data-access/{w['adv'].id}", json={"manager_id": "op_elsewhere"})).status_code == 404
    async with client(w["tb"]) as c:  # a regional manager can't set it themselves
        assert (await c.put(f"/api/org/data-access/{w['adv'].id}", json={"manager_id": w["boss"].id})).status_code == 403
