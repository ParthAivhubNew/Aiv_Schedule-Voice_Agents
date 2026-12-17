"""Deals, the pipeline report, and the one-way CRM sync (Salesforce, HubSpot)."""
from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.auth_middleware import current
from app.core.tenancy import org_scope
from app.database import AsyncSessionLocal, get_db
from app.services import crm_sync as CRM
from app.services import deals as D

router = APIRouter(tags=["Deals"])
D.register()  # a booked meeting opens a deal from the moment the app starts


class DealIn(BaseModel):
    lead_id: str = Field(..., max_length=80)
    name: str = Field("", max_length=160)
    value: float = 0
    stage: str = "interested"
    close_date: Optional[str] = None


class DealEdit(BaseModel):
    name: Optional[str] = Field(None, max_length=160)
    value: Optional[float] = None
    stage: Optional[str] = None
    close_date: Optional[str] = None


def _fail(err: Exception) -> HTTPException:
    return HTTPException(status_code=422, detail=str(err))


@router.get("/deals")
async def deals(request: Request, stage: str = "", db: AsyncSession = Depends(get_db)):
    current(request)
    return {"deals": await D.listing(db, stage), "stages": [{"id": s, "label": label} for s, label in D.STAGES]}


@router.post("/deals")
async def deal_add(body: DealIn, request: Request, db: AsyncSession = Depends(get_db)):
    ctx = current(request)
    try:
        d = await D.create(db, lead_id=body.lead_id, name=body.name, value=body.value, stage=body.stage, close_date=body.close_date,
                           owner_id=ctx.get("operator_id", "") or "")
    except D.DealError as err:
        raise _fail(err)
    await db.commit()
    return {"deal": D.out(d)}


@router.patch("/deals/{deal_id}")
async def deal_edit(deal_id: str, body: DealEdit, request: Request, db: AsyncSession = Depends(get_db)):
    current(request)
    try:
        d = await D.update(db, deal_id, body.model_dump(exclude_unset=True))
    except D.DealError as err:
        raise _fail(err)
    await db.commit()
    return {"deal": D.out(d)}


@router.get("/deals/report")
async def deal_report(request: Request, days: int = 90, db: AsyncSession = Depends(get_db)):
    current(request)
    return await D.report(db, days)


@router.get("/crm")
async def crm_status(request: Request, db: AsyncSession = Depends(get_db)):
    ctx = current(request)
    return {"providers": await CRM.status(db, ctx["org_id"])}


@router.get("/crm/{provider}/connect")
async def crm_connect(provider: str, request: Request):
    ctx = current(request)
    try:
        return {"url": CRM.auth_url(ctx["org_id"], provider)}
    except CRM.CrmError as err:
        raise _fail(err)


@router.get("/crm/{provider}/callback")
async def crm_callback(provider: str, code: str = "", state: str = "", error: str = ""):
    org_id, said = CRM.read_state(state)
    back = settings.PUBLIC_BASE_URL.rstrip("/") + "/?crm={}#/leadgen/deals"
    if error or not code or not org_id or said != provider:
        return RedirectResponse(back.format("failed"))
    try:
        with org_scope(org_id):
            async with AsyncSessionLocal() as db:
                await CRM.connect(db, org_id, provider, code)
                await db.commit()
    except CRM.CrmError:
        return RedirectResponse(back.format("failed"))
    return RedirectResponse(back.format("connected"))


@router.post("/crm/{provider}/sync")
async def crm_sync(provider: str, request: Request, db: AsyncSession = Depends(get_db)) -> Any:
    ctx = current(request)
    try:
        counts = await CRM.sync(db, ctx["org_id"], provider)
    except CRM.CrmError as err:
        raise _fail(err)
    await db.commit()
    return {"sent": counts}


@router.delete("/crm/{provider}")
async def crm_disconnect(provider: str, request: Request, db: AsyncSession = Depends(get_db)):
    ctx = current(request)
    if provider not in CRM.PROVIDERS:
        raise HTTPException(status_code=404, detail="That CRM isn't one we connect to.")
    await CRM.disconnect(db, ctx["org_id"], provider)
    await db.commit()
    return {"ok": True}
