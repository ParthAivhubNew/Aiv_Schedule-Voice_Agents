"""Team activity (plan 17, D3): what each advisor logged in a period, for their regional manager or an administrator.

GET /team/activity?period=this_week|last_week|this_month|custom&from=&to=      team totals and one row per advisor
GET /team/activity.csv  (same parameters)                                       the same counts as a file, for someone allowed to export

Reading only. The path follows the Leads section (core/permissions.py); services/team_activity.py decides who is on the page: an
administrator sees everyone with a territory, a regional manager the advisors they manage, anyone else is refused.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth_middleware import current
from app.database import get_db
from app.services import audit
from app.services import data_access as DA
from app.services import team_activity as TA

router = APIRouter(prefix="/team", tags=["Team activity"])


async def _report(request: Request, db: AsyncSession, period: str, start: str, end: str):
    ctx = current(request)
    try:
        return ctx, await TA.report(db, ctx, period=period, start=start, end=end)
    except TA.TeamProblem as err:
        raise HTTPException(status_code=err.status, detail=err.detail)


@router.get("/activity")
async def activity(request: Request, period: str = "this_week", db: AsyncSession = Depends(get_db)):
    q = request.query_params
    ctx, out = await _report(request, db, period, q.get("from", ""), q.get("to", ""))
    out["can_export"] = bool(ctx.get("is_admin")) or (await DA.resolve(db, ctx["org_id"], ctx["operator_id"])).allow_export
    return out


@router.get("/activity/items")
async def activity_items(request: Request, card: str = "", period: str = "this_week", db: AsyncSession = Depends(get_db)):
    """The visits, calls, letters, permissions or follow-ups behind one card, for the people the page shows (an advisor: their own)."""
    q = request.query_params
    try:
        return await TA.items(db, current(request), card, period=period, start=q.get("from", ""), end=q.get("to", ""), advisor=q.get("advisor", ""))
    except TA.TeamProblem as err:
        raise HTTPException(status_code=err.status, detail=err.detail)


@router.get("/activity.csv")
async def activity_csv(request: Request, period: str = "this_week", db: AsyncSession = Depends(get_db)):
    q = request.query_params
    ctx, out = await _report(request, db, period, q.get("from", ""), q.get("to", ""))
    if not ctx.get("is_admin") and not (await DA.resolve(db, ctx["org_id"], ctx["operator_id"])).allow_export:
        raise HTTPException(status_code=403, detail=DA.EXPORT_OFF)
    p = out["period"]
    await audit.record(db, "team.activity_exported", target=f"{p['from']}..{p['to']}", detail={"period": p["key"], "advisors": out["advisors"]},
                       actor_id=str(ctx.get("operator_id") or ""), actor_name=str(ctx.get("name") or ctx.get("username") or ""))
    await db.commit()
    name = f"team-activity-{p['from']}-to-{p['to']}.csv"
    return Response(TA.report_csv(out), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/stage-changes")
async def stage_changes(request: Request, period: str = "this_week", stage: str = "", db: AsyncSession = Depends(get_db)):
    """Every stage change in the period: which company, from what to what, and who (or what) moved it. Same audience as Team activity."""
    from sqlalchemy import select

    from app.models.models import ContactEvent, LeadAccount

    q = request.query_params
    ctx = current(request)
    try:
        await TA.audience(db, ctx)
        p = TA.period_bounds(period, q.get("from", ""), q.get("to", ""))
    except TA.TeamProblem as err:
        raise HTTPException(status_code=err.status, detail=err.detail)
    rows = (await db.execute(select(ContactEvent).where(ContactEvent.kind == "status", ContactEvent.at >= p["start"], ContactEvent.at < p["end"])
                             .order_by(ContactEvent.at.desc()).limit(2000))).scalars().all()
    rows = [r for r in rows if (r.detail or {}).get("stage_to") and (not stage or r.detail["stage_to"] == stage)][:500]
    names = {a.id: a.name for a in (await db.execute(select(LeadAccount).where(LeadAccount.id.in_({r.lead_id for r in rows if r.lead_id})))).scalars().all()} if rows else {}
    return {"period": {k: p[k] for k in ("key", "words", "from", "to")},
            "changes": [{"id": r.id, "at": r.at.isoformat() + "Z", "lead_id": r.lead_id, "company": names.get(r.lead_id, ""), "from": r.detail.get("stage_from", ""),
                         "to": r.detail["stage_to"], "by": r.detail.get("by") or "", "via": r.detail.get("via") or "", "note": r.detail.get("note") or ""} for r in rows]}
