"""My territory: the businesses in an advisor's postcode districts, and what they may do about each one.

GET  /territory                                   tile counts and one page of businesses (?tile=all|call|email|visit|follow_up|flagged &q= &page= &for=)
GET  /territory/people                            admins: the advisors who have a territory
GET  /territory/today                             the advisor's Today list: ten businesses to contact first, made each morning
GET  /territory/today/report                      how many of the Today lists' businesses were contacted (?days=7), per advisor
GET  /territory/business/{id}                     the side panel: channels with reasons, contact details only for allowed channels
POST /territory/business/{id}/google              read Google's number live (never stored) and decide the call on it
POST /territory/business/{id}/check-tps           screen the business's number against TPS/CTPS (paid, like every TPS check)
POST /territory/business/{id}/permissions         "They said yes: record it" (or a withdrawal, as a new record)
POST /territory/business/{id}/activities          log a visit, call, letter or note with its outcome, who they spoke to and a follow-up
POST /territory/business/{id}/do-not-contact      mark the whole business do not contact
GET    /territory/activities.csv                  your own logged activity for a period (?from=&to=), when your export switch is on
PATCH  /territory/activities/{id}                 change your own entry within 24 hours (the old version is kept)
DELETE /territory/activities/{id}                 delete your own entry within 24 hours (hidden, never removed)

The path follows the Leads section (core/permissions.py): reading needs View, every POST needs Full. `for` lets an admin work in one advisor's
territory; everyone else always gets their own. Every decision comes from services/contact_rules.py on the server.
"""
from __future__ import annotations

from datetime import timedelta
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth_middleware import current
from app.database import get_db
from app.services import audit
from app.services import contact_rules as CR
from app.services import team_activity as TA
from app.services import territory as T

router = APIRouter(prefix="/territory", tags=["My territory"])

NO_GOOGLE_NUMBER = "Google has no phone number for this business."


def _ctx(request: Request) -> Dict[str, Any]:
    ctx = current(request)
    if ctx.get("type") == "api_key" or not ctx.get("operator_id"):
        raise HTTPException(status_code=403, detail="My territory is for signed-in people.")
    return ctx


def _who(ctx: Dict[str, Any]) -> Dict[str, str]:
    return {"by_id": str(ctx.get("operator_id") or ""), "by_name": str(ctx.get("name") or ctx.get("username") or "")}


async def _territory(db, ctx, for_id: str) -> Dict[str, Any]:
    try:
        return await T.resolve(db, ctx, for_id)
    except T.TerritoryProblem as err:
        raise HTTPException(status_code=err.status, detail=err.detail)
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err))


def _write_guard(ctx, terr: Dict[str, Any]) -> None:
    """Only the advisor who owns a territory writes in it, whatever the role says (an administrator, a regional manager, or a custom role
    with Leads "full"). Others see it read-only (this replaces plan 17's decision D1, which let administrators write)."""
    try:
        TA.write_guard(ctx, terr)
    except TA.ViewOnly as err:
        raise HTTPException(status_code=err.status, detail=err.detail)


async def _business(db, ctx, for_id: str, business_id: str):
    """The territory and the business, for a write route: refused unless it is the caller's own territory or the caller is an administrator."""
    terr = await _territory(db, ctx, for_id)
    _write_guard(ctx, terr)
    try:
        return terr, await T.guard_business(db, ctx["org_id"], terr["districts"], business_id)
    except T.TerritoryProblem as err:
        raise HTTPException(status_code=err.status, detail=err.detail)


async def _detail(db, ctx, terr, business_id: str, biz=None) -> Dict[str, Any]:
    out = await T.detail(db, ctx["org_id"], terr["districts"], business_id, viewer=str(ctx.get("operator_id") or ""), biz=biz)
    out["wording"] = {c: CR.default_wording(c, await _org_name(db, ctx["org_id"])) for c in ("email", "call")}
    return out


async def _org_name(db, org: str) -> str:
    from sqlalchemy import select

    from app.models.models import Brand, Organization

    row = (await db.execute(select(Organization.name, Organization.brand_id).where(Organization.id == org))).first()
    if not row:
        return ""
    if row[1]:
        brand = (await db.execute(select(Brand.display_name, Brand.name).where(Brand.id == row[1]))).first()
        if brand and (brand[0] or brand[1]):
            return brand[0] or brand[1]
    return row[0] or ""


@router.get("/people")
async def people(request: Request, db: AsyncSession = Depends(get_db)):
    ctx = _ctx(request)
    if ctx.get("is_admin"):
        return {"people": await T.people(db, ctx["org_id"])}
    me = str(ctx.get("operator_id") or "")
    if await T._manages(db, me):  # plan 17, D4: a regional manager picks from the advisors they manage
        return {"people": await T.people(db, ctx["org_id"], manager=me)}
    raise HTTPException(status_code=403, detail="Only administrators can look at other advisors' territories.")


@router.get("/today")
async def today(request: Request, db: AsyncSession = Depends(get_db)):
    """The advisor's Today list: ten businesses to contact first, made each morning (UK time) and the same all day."""
    from app.services import today_list as TL

    ctx = _ctx(request)
    terr = await _territory(db, ctx, request.query_params.get("for", ""))
    return {**await TL.today_view(db, ctx["org_id"], terr, viewer=str(ctx.get("operator_id") or "")),
            "person": {"id": terr["operator_id"], "name": terr["name"], "own": terr["own"], "read_only": terr.get("read_only", False)}}


@router.get("/today/report")
async def today_report(request: Request, days: int = 7, db: AsyncSession = Depends(get_db)):
    """How many of the businesses on the Today lists were contacted, per advisor, for the last `days` days (an administrator sees everyone, a
    regional manager the advisors they manage, an advisor only themselves)."""
    from app.services import today_list as TL

    ctx = _ctx(request)
    me = str(ctx.get("operator_id") or "")
    if ctx.get("is_admin"):
        scope = None
    elif await T._manages(db, me):
        scope = [p["id"] for p in await T.people(db, ctx["org_id"], manager=me)]
    else:
        scope = [me]
    end = TL.uk_today()
    return await TL.report(db, ctx["org_id"], end - timedelta(days=max(1, min(int(days), 90)) - 1), end, scope)


@router.get("/new")
async def new_in_area_page(request: Request, page: int = 1, size: int = T.NEW_PAGE, db: AsyncSession = Depends(get_db)):
    ctx = _ctx(request)
    terr = await _territory(db, ctx, request.query_params.get("for", ""))
    return await T.new_page(db, ctx["org_id"], terr["districts"], page=max(1, min(int(page), 500)), size=max(1, min(int(size), T.NEW_MAX)))


@router.get("")
async def listing(request: Request, tile: str = "all", q: str = "", page: int = 1, size: int = T.PAGE, db: AsyncSession = Depends(get_db)):
    ctx = _ctx(request)
    terr = await _territory(db, ctx, request.query_params.get("for", ""))
    out = await T.listing(db, ctx["org_id"], terr["districts"], tile=tile, q=q[:100], page=page, size=size, owner=terr["operator_id"],
                          viewer=str(ctx.get("operator_id") or ""), checks=bool(ctx.get("is_admin") or terr.get("read_only")))  # D4: a manager sees calls to check
    out["wording"] = {"email": CR.default_wording("email", await _org_name(db, ctx["org_id"]))}  # the sheet's "They said yes to email"
    if not terr["own"] and page <= 1 and not q and tile == "all" and not out.get("building"):  # not each poll while it is worked out
        # Plan 17, D4: each open of someone else's list is recorded (the first page only, not every page turn or filter).
        await audit.record(db, "territory.viewed", target=terr["operator_id"], detail={"name": terr["name"], "read_only": terr.get("read_only", False)},
                           actor_id=str(ctx.get("operator_id") or ""), actor_name=str(ctx.get("name") or ctx.get("username") or ""))
        await db.commit()
    return {**out, "person": {"id": terr["operator_id"], "name": terr["name"], "own": terr["own"], "read_only": terr.get("read_only", False)}}


@router.get("/business/{business_id}")
async def business(business_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    ctx = _ctx(request)
    terr = await _territory(db, ctx, request.query_params.get("for", ""))
    try:
        return await _detail(db, ctx, terr, business_id)
    except T.TerritoryProblem as err:
        raise HTTPException(status_code=err.status, detail=err.detail)


async def _google_number(db, biz) -> Dict[str, Any]:
    """Google's live answer for the business, through the same route the company page's Google block uses (place ID only kept, a credit once a
    day, the person's Google switch and the organisation's sources respected)."""
    from app.api.lead_accounts import company_google_view

    return await company_google_view(biz.id, Response(), db)


async def _google_call(db, biz, number: str) -> Dict[str, Any]:
    """The call answer on a number read live from Google: do not contact first, then TPS/CTPS, type and permission, like any number."""
    from app.services import call_permission as CP
    from app.services import connections as CONN
    from app.services.optouts import blocked as optout_blocked

    f, o = await T.facts_for(db, biz)
    if "call" in o["dnc"] or "all" in o["dnc"] or await CONN.block_for(db, phone=number, channel="call"):
        return {"state": CR.NO, "reason": CR.DNC}
    _e, phones = await optout_blocked(db, [], [number])
    if phones:
        return {"state": CR.NO, "reason": CR.DNC}
    st = await CP.status(db, number)
    tps = {"status": st["tps_status"], "ctps": st["ctps"], "fresh": st["fresh"]}
    return CR.call_with_number({**f, "permissions": o["permissions"]}, tps)


@router.post("/business/{business_id}/google")
async def google(business_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    ctx = _ctx(request)
    _terr, biz = await _business(db, ctx, request.query_params.get("for", ""), business_id)
    res = await _google_number(db, biz)
    number = ((res.get("details") or {}).get("phone") or "") if res.get("found") else ""
    base = {"found": bool(res.get("found")), "attribution": "Google", "note": res.get("note") or "", "credits_charged": res.get("credits_charged") or 0}
    if not number:
        return {**base, "number": "", "call": {"state": CR.NO, "reason": NO_GOOGLE_NUMBER}}
    call = await _google_call(db, biz, number)
    # The number is only handed over when it may be called now: never stored, and never shown to dial when the rules say no.
    return {**base, "number": number if call["state"] == CR.YES else "", "call": call}


class TpsBody(BaseModel):
    google: bool = False  # screen Google's live number instead of the one we hold


@router.post("/business/{business_id}/check-tps")
async def check_tps(business_id: str, body: TpsBody, request: Request, db: AsyncSession = Depends(get_db)):
    from app.api import tps_check

    ctx = _ctx(request)
    terr, biz = await _business(db, ctx, request.query_params.get("for", ""), business_id)
    if body.google:
        res = await _google_number(db, biz)
        number = ((res.get("details") or {}).get("phone") or "") if res.get("found") else ""
    else:
        number = T.facts_of(biz)["phone"]
    if not number:
        raise HTTPException(status_code=404, detail=NO_GOOGLE_NUMBER if body.google else CR.NO_PHONE)
    out = await tps_check.run(tps_check.CheckBody(numbers=[number], wallet="leadgen"), db)
    await T.patch(db, ctx["org_id"], [business_id])
    result = {"credits_charged": out.get("credits_charged") or 0, "note": out.get("note") or ""}
    if body.google:
        call = await _google_call(db, biz, number)
        return {**result, "google": {"found": True, "attribution": "Google", "number": number if call["state"] == CR.YES else "", "call": call}}
    return {**result, "business": await _detail(db, ctx, terr, business_id)}


async def _own_territory(request: Request, db):
    ctx = _ctx(request)
    terr = await _territory(db, ctx, request.query_params.get("for", ""))
    _write_guard(ctx, terr)
    return ctx, terr


@router.post("/check-tps-all/estimate")
async def check_tps_all_estimate(request: Request, db: AsyncSession = Depends(get_db)):
    from app.api import tps_check
    from app.services import call_permission as CP
    from app.services import credits as K

    ctx, terr = await _own_territory(request, db)
    _, left = await T.tps_due_batch(db, ctx["org_id"], terr["districts"], limit=0)
    item = "lead_tps_check"
    rate = (await K.rates(db)).get(item, {}).get("credits", 2)
    return {"to_check": left, "credits": tps_check.credits_for(left, rate), "balance": await K.wallet_balance(db, K.wallet_of(item)),
            "batch": T.TPS_BATCH, "ready": (await CP.provider()).configured()}


class TpsAllBody(BaseModel):
    after: str = ""  # the last business id of the batch before; "" to start


@router.post("/check-tps-all")
async def check_tps_all(body: TpsAllBody, request: Request, db: AsyncSession = Depends(get_db)):
    """One batch of "Recheck all": screens up to TPS_BATCH numbers (each charged like any TPS check) and works their rows out again. The page
    calls again with `next` until `left` is 0."""
    from app.api import tps_check

    ctx, terr = await _own_territory(request, db)
    batch, left = await T.tps_due_batch(db, ctx["org_id"], terr["districts"], after=body.after)
    if not batch:
        return {"checked": 0, "left": 0, "next": "", "credits_charged": 0, "note": "", "summary": {}}
    out = await tps_check.run(tps_check.CheckBody(numbers=[p for _, p in batch], wallet="leadgen"), db)
    await T.patch(db, ctx["org_id"], [i for i, _ in batch])
    return {"checked": len(batch), "left": max(0, left - len(batch)), "next": batch[-1][0], "credits_charged": out.get("credits_charged") or 0,
            "note": out.get("note") or "", "summary": out.get("summary") or {}}


class PermissionBody(BaseModel):
    channel: str  # email | call
    granted: bool = True
    method: str = "visit"  # visit | call | form
    wording: str = ""
    person_name: str = ""
    email: str = ""  # the address an email permission covers; required when granted
    basis: str = ""  # method soft_opt_in only: existing_customer | lapsed_customer | similar_enquiry
    basis_on: str = ""  # method soft_opt_in only: YYYY-MM-DD


@router.post("/business/{business_id}/permissions")
async def permissions(business_id: str, body: PermissionBody, request: Request, db: AsyncSession = Depends(get_db)):
    ctx = _ctx(request)
    terr, biz = await _business(db, ctx, request.query_params.get("for", ""), business_id)
    try:
        await T.record_permission(db, biz, channel=body.channel, granted=body.granted, method=body.method, wording=body.wording,
                                  person_name=body.person_name, email=body.email, basis=body.basis, basis_on=body.basis_on, **_who(ctx))
    except T.TerritoryProblem as err:
        raise HTTPException(status_code=err.status, detail=err.detail)
    await db.commit()
    await T.patch(db, ctx["org_id"], [business_id])  # the list and tile counts follow at once
    return await _detail(db, ctx, terr, business_id)


class ActivityBody(BaseModel):
    kind: str  # visit | call | letter | note
    outcome: str = ""  # territory.OUTCOMES; required for a visit or a call, none for a letter or a note
    spoke_to: str = ""  # owner | manager | staff | no_one
    occurred_at: str = ""  # ISO time it happened; now when empty; not in the future, at most 30 days back
    note: str = ""
    follow_up: str = "none"  # none | 3d | 1w | 2w | YYYY-MM-DD
    client_id: str = ""  # made on the phone: a replay of the same entry is saved once
    created_offline: bool = False
    email_permission: Optional[Dict[str, Any]] = None  # {granted: true, wording, email}: "They said yes to email" on the sheet


@router.post("/business/{business_id}/activities")
async def activities(business_id: str, body: ActivityBody, request: Request, db: AsyncSession = Depends(get_db)):
    from sqlalchemy.exc import IntegrityError

    ctx = _ctx(request)
    terr, biz = await _business(db, ctx, request.query_params.get("for", ""), business_id)
    try:
        row = await T.log_activity(db, biz, kind=body.kind, outcome=body.outcome, spoke_to=body.spoke_to, occurred_at=body.occurred_at,
                                   note=body.note, follow_up=body.follow_up, client_id=body.client_id, created_offline=body.created_offline,
                                   email_permission=body.email_permission,
                                   default_wording=CR.default_wording("email", await _org_name(db, ctx["org_id"])), **_who(ctx))
        saved = T.activity_dict(row)
        await db.commit()
    except T.TerritoryProblem as err:
        raise HTTPException(status_code=err.status, detail=err.detail)
    except IntegrityError:  # the same entry, replayed at the same moment, landed first: that one stands
        await db.rollback()
        saved = None
        saved = await T.saved_by_client_id(db, body.client_id)
    await T.patch(db, ctx["org_id"], [business_id])  # the list and tile counts follow at once
    if saved:  # workflows that start from a territory entry; a replay has the same id, so it starts nothing twice
        from app.services import connections as CONN

        CONN.emit(ctx["org_id"], "territory.logged", {"id": saved["id"], "activity_id": saved["id"], "business_id": business_id, "business_name": biz.name or "",
                                                      "kind": body.kind, "outcome": saved.get("outcome") or "", **_who(ctx)}, event_id=saved["id"])
    out = await _detail(db, ctx, terr, business_id, biz)
    return {**out, "saved": saved, "message": T.saved_message(saved)}


class DncBody(BaseModel):
    reason: str = ""


@router.post("/business/{business_id}/do-not-contact")
async def do_not_contact(business_id: str, body: DncBody, request: Request, db: AsyncSession = Depends(get_db)):
    ctx = _ctx(request)
    terr, biz = await _business(db, ctx, request.query_params.get("for", ""), business_id)
    await T.mark_dnc(db, biz, reason=body.reason, **_who(ctx))
    await db.commit()
    await T.patch(db, ctx["org_id"], [business_id])  # the list and tile counts follow at once
    return await _detail(db, ctx, terr, business_id, biz)


@router.get("/activities.csv")
async def activities_csv(request: Request, db: AsyncSession = Depends(get_db)):
    """Plan 17, C9: the advisor's own activity only (never anyone else's, whoever asks), and only when their export switch is on."""
    from app.services import audit
    from app.services import data_access as DA

    ctx = _ctx(request)
    await DA.require_export(db)
    who = _who(ctx)
    try:
        body = await T.activities_csv(db, who["by_id"], request.query_params.get("from", ""), request.query_params.get("to", ""))
    except T.TerritoryProblem as err:
        raise HTTPException(status_code=err.status, detail=err.detail)
    await audit.record(db, "activity.exported", detail={"from": request.query_params.get("from", ""), "to": request.query_params.get("to", "")},
                       actor_id=who["by_id"], actor_name=who["by_name"])
    await db.commit()
    return Response(body, media_type="text/csv; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="my-activity.csv"'})


class ActivityEdit(BaseModel):
    outcome: Optional[str] = None
    spoke_to: Optional[str] = None
    occurred_at: Optional[str] = None
    note: Optional[str] = None
    follow_up: Optional[str] = None


async def _after_change(db, ctx, business_id: str) -> Dict[str, Any]:
    """The business as it now stands, when it is in the person's own territory; else only the business id."""
    try:
        terr = await T.resolve(db, ctx, "")
        return await _detail(db, ctx, terr, business_id)
    except (T.TerritoryProblem, ValueError):
        return {"id": business_id}


def _own_entry_guard(request: Request, ctx) -> None:
    """C7's routes change only the caller's own entries, and never take `for`: asking for someone else's is refused like any write there."""
    for_id = request.query_params.get("for", "")
    # An administrator has no territory of their own, so they have no entries to change either.
    _write_guard(ctx, {"own": not ctx.get("is_admin") and (not for_id or for_id == str(ctx.get("operator_id") or ""))})


@router.patch("/activities/{activity_id}")
async def edit_activity(activity_id: str, body: ActivityEdit, request: Request, db: AsyncSession = Depends(get_db)):
    ctx = _ctx(request)
    _own_entry_guard(request, ctx)
    who = _who(ctx)
    given = {k: v for k, v in body.model_dump().items() if v is not None}
    try:
        row = await T.edit_activity(db, activity_id, me=who["by_id"], by_name=who["by_name"], **given)
        saved = T.activity_dict(row)
        business_id = row.business_id
        await db.commit()
    except T.TerritoryProblem as err:
        raise HTTPException(status_code=err.status, detail=err.detail)
    await T.patch(db, ctx["org_id"], [business_id])
    return {**await _after_change(db, ctx, business_id), "saved": saved, "message": "Changed."}


@router.delete("/activities/{activity_id}")
async def delete_activity(activity_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    ctx = _ctx(request)
    _own_entry_guard(request, ctx)
    who = _who(ctx)
    try:
        row = await T.delete_activity(db, activity_id, me=who["by_id"], by_name=who["by_name"])
        business_id = row.business_id
        await db.commit()
    except T.TerritoryProblem as err:
        raise HTTPException(status_code=err.status, detail=err.detail)
    await T.patch(db, ctx["org_id"], [business_id])
    return {**await _after_change(db, ctx, business_id), "message": "Deleted."}
