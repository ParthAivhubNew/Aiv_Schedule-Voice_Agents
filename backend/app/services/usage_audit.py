"""What each person did in Find Leads over the last few days, for an account admin: searches, reveals, exports and credits.

Read from the audit log and the credit history, both already limited to the admin's organisation by row-level security. Only a person's id is
stored with a search; the name shown here is looked up now.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Dict, List

from sqlalchemy import func, select

from app.models.models import AuditLog, CreditEntry, Operator

SEARCH_ACTIONS = ("search.find", "search.ai")


async def summary(db, days: int = 30) -> Dict[str, Any]:
    days = max(1, min(int(days or 30), 365))
    since = datetime.utcnow() - timedelta(days=days)
    today = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    rows = (await db.execute(select(AuditLog.actor_id, AuditLog.action, AuditLog.detail, AuditLog.created_at).where(
        AuditLog.created_at >= since, AuditLog.action.in_((*SEARCH_ACTIONS, "reveal", "export.created"))))).all()
    people: Dict[str, Dict[str, Any]] = {}
    for actor, action, detail, at in rows:
        p = people.setdefault(actor or "", {"userId": actor or "", "searches": 0, "reveals": 0, "exports": 0, "exportedRows": 0, "lastAt": None})
        if action in SEARCH_ACTIONS:
            p["searches"] += 1
        elif action == "reveal":
            p["reveals"] += int((detail or {}).get("companies") or 0)
        else:
            p["exports"] += 1
            p["exportedRows"] += int((detail or {}).get("rows") or 0)
        if at and (p["lastAt"] is None or at.isoformat() > p["lastAt"]):
            p["lastAt"] = at.isoformat() + "Z"
    used = {u or "": int(-(n or 0)) for u, n in (await db.execute(select(CreditEntry.user_id, func.sum(CreditEntry.amount)).where(
        CreditEntry.kind == "usage", CreditEntry.created_at >= since).group_by(CreditEntry.user_id))).all()}
    today_used = {u or "": int(-(n or 0)) for u, n in (await db.execute(select(CreditEntry.user_id, func.sum(CreditEntry.amount)).where(
        CreditEntry.kind == "usage", CreditEntry.created_at >= today).group_by(CreditEntry.user_id))).all()}
    ops = {o.id: o for o in (await db.execute(select(Operator))).scalars().all()}
    for uid in set(used) | set(today_used):
        people.setdefault(uid, {"userId": uid, "searches": 0, "reveals": 0, "exports": 0, "exportedRows": 0, "lastAt": None})
    out: List[Dict[str, Any]] = []
    for uid, p in people.items():
        op = ops.get(uid)
        out.append({**p, "name": (op.name or op.username) if op else ("Automatic or integration" if not uid or uid in ("api_client", "embed_client") else "Removed user"),
                    "credits": used.get(uid, 0), "creditsToday": today_used.get(uid, 0),
                    "monthlyCap": getattr(op, "monthly_cap", None), "dailyCap": getattr(op, "daily_cap", None)})
    out.sort(key=lambda r: (r["searches"] + r["reveals"] + r["exports"], r["credits"]), reverse=True)
    return {"days": days, "people": out}
