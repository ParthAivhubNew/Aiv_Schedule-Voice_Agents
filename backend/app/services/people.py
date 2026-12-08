"""Who did it, shown with the person's current email.

Rows record the signed-in user's id. The name shown is looked up when the row is read, so an email changed later shows everywhere.
Older rows stored the email as it was that day: those are matched through the audit log (it kept the user's id next to that text).
"""
from __future__ import annotations

from typing import Dict, Iterable

from sqlalchemy import select

from app.models.models import AuditLog, Operator


def shown(op: Operator) -> str:
    return (op.email or op.name or op.username or "").strip()


async def current_labels(db, keys: Iterable[str]) -> Dict[str, str]:
    """{stored value: current email} for every value that is a user id, or old text the audit log can tie to a user id."""
    wanted = {str(k) for k in keys if k and str(k) != "system"}
    if not wanted:
        return {}
    by_id = {o.id: o for o in (await db.execute(select(Operator).where(Operator.id.in_(wanted)))).scalars().all()}
    out = {k: shown(by_id[k]) for k in wanted if k in by_id}
    old = wanted - set(out)
    if old:
        pairs = (await db.execute(select(AuditLog.actor_name, AuditLog.actor_id).where(AuditLog.actor_name.in_(old), AuditLog.actor_id != "")
                                  .order_by(AuditLog.created_at.desc()))).all()
        ids = {}
        for name, aid in pairs:
            ids.setdefault(name, aid)
        ops = {o.id: o for o in (await db.execute(select(Operator).where(Operator.id.in_(set(ids.values()))))).scalars().all()} if ids else {}
        for name, aid in ids.items():
            if aid in ops:
                out[name] = shown(ops[aid])
    return out
