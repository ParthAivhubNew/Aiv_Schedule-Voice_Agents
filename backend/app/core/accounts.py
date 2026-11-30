"""Users, roles and effective permissions (database side)."""
from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.core.permissions import DEFAULT_ROLE, LEGACY_ROLE_NAMES, SYSTEM_ROLES, merge
from app.models.models import Operator, OperatorGrant, OperatorRole, Role

DEFAULT_ORG = "org_default"


def org_of(op: Operator) -> str:
    org = (op.org_id or "").strip()
    return DEFAULT_ORG if org in ("", "default") else org


async def ensure_system_roles(db: AsyncSession, org_id: str = DEFAULT_ORG) -> Dict[str, Role]:
    """The starter roles of an organisation. A new organisation (no roles yet) gets all of them. After that only the Admin role is kept
    in place: an admin may delete any other starter role (Manager, Membership advisor, Viewer), and a deleted one must stay deleted instead of
    coming back the next time the roles are read. Returns name -> Role."""
    rows = (await db.execute(select(Role).where(Role.org_id == org_id))).scalars().all()
    by_name = {r.name: r for r in rows}
    fresh = not rows
    changed = False
    for name, spec in SYSTEM_ROLES.items():
        if name in by_name:
            continue
        if not fresh and not spec["is_admin"]:
            continue
        suffix = "default" if org_id == DEFAULT_ORG else org_id
        role = Role(
            id=f"role_{suffix}_{name.lower().replace(' ', '_')}",
            org_id=org_id,
            name=name,
            description=spec["description"],
            is_admin=spec["is_admin"],
            is_system=True,
            levels=dict(spec["levels"]),
        )
        db.add(role)
        by_name[name] = role
        changed = True
    if changed:
        await db.flush()
    return by_name


async def roles_of(db: AsyncSession, operator_id: str) -> List[Role]:
    q = select(Role).join(OperatorRole, OperatorRole.role_id == Role.id).where(OperatorRole.operator_id == operator_id)
    return list((await db.execute(q)).scalars().all())


async def grants_of(db: AsyncSession, operator_id: str) -> Dict[str, str]:
    rows = (await db.execute(select(OperatorGrant).where(OperatorGrant.operator_id == operator_id))).scalars().all()
    return {g.section: g.level for g in rows}


async def assign_roles(db: AsyncSession, operator: Operator, role_ids: List[str]) -> None:
    await db.execute(delete(OperatorRole).where(OperatorRole.operator_id == operator.id))
    for rid in dict.fromkeys(role_ids):
        db.add(OperatorRole(operator_id=operator.id, role_id=rid))
    await db.flush()


async def ensure_role_for(db: AsyncSession, operator: Operator) -> None:
    """Give a user with no role the starter role matching their old role label."""
    if await roles_of(db, operator.id):
        return
    roles = await ensure_system_roles(db, org_of(operator))
    want = (operator.role or "").strip().lower()
    want = LEGACY_ROLE_NAMES.get(want, want).lower()
    # The role the person's label names (any of the organisation's roles, ignoring capitals), else the Membership advisor starter role if it still exists,
    # else any role that is not an admin one. A custom role is never replaced by "Membership advisor" just because its name is not a starter name.
    role = next((r for r in roles.values() if r.name.lower() == want), None) or roles.get(DEFAULT_ROLE)         or next((r for r in roles.values() if not r.is_admin and r.is_active is not False), None)
    if role is None:
        return
    db.add(OperatorRole(operator_id=operator.id, role_id=role.id))
    await db.flush()


ACCESS_OFF_MESSAGE = "Your access has been switched off. Ask your administrator."


def role_on(role: Role) -> bool:
    return role.is_active is not False


async def access_detail(db: AsyncSession, operator: Operator) -> Tuple[bool, Dict[str, str], List[Role], bool]:
    """(is_admin, section levels, active roles, switched_off). Switched off = has roles and every one is inactive.
    An inactive role counts for nothing: not its levels, not its admin flag."""
    roles = await roles_of(db, operator.id)
    active = [r for r in roles if role_on(r)]
    off = bool(roles) and not active
    is_admin = any(r.is_admin for r in active)
    grants = await grants_of(db, operator.id)
    perms = merge([r.levels or {} for r in active] + [grants], is_admin=is_admin)
    return is_admin, perms, active, off


async def effective_access(db: AsyncSession, operator: Operator) -> Tuple[bool, Dict[str, str], List[Role]]:
    """(is_admin, section levels, active roles) for this user."""
    is_admin, perms, active, _ = await access_detail(db, operator)
    return is_admin, perms, active


async def is_switched_off(db: AsyncSession, operator: Operator) -> bool:
    roles = await roles_of(db, operator.id)
    return bool(roles) and not any(role_on(r) for r in roles)


async def admins_in(db: AsyncSession, org_id: str, exclude: Optional[str] = None) -> List[Operator]:
    """Active users holding an admin role in the organisation."""
    q = (
        select(Operator)
        .join(OperatorRole, OperatorRole.operator_id == Operator.id)
        .join(Role, Role.id == OperatorRole.role_id)
        .where(Role.is_admin.is_(True), Role.is_active.is_(True), Role.org_id == org_id)
    )
    ops = (await db.execute(q)).scalars().unique().all()
    return [o for o in ops if o.is_active is not False and o.id != exclude]
