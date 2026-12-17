"""Website visitors and buying insight: the snippet's settings, who visited and what people ask on calls (signed in), and the snippet with
its page-view beacon (public)."""
from __future__ import annotations

import json
from typing import List

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.core.auth_middleware import current
from app.core.tenancy import org_scope, system_scope
from app.database import AsyncSessionLocal, get_db
from app.models.models import SiteTracker
from app.public_api.core import check_rate
from app.services import site_visits as SV

router = APIRouter(prefix="/site", tags=["Website visitors"])
public_router = APIRouter(prefix="/v", tags=["Website visitors (public)"])
MAX_BODY = 4000


class TrackerIn(BaseModel):
    domains: List[str] = Field(default_factory=list, max_length=SV.MAX_DOMAINS)


def _out(row):
    return {"key": row.id, "domains": row.domains or [], "snippet": SV.snippet(row.id)} if row is not None else {"key": "", "domains": [], "snippet": ""}


@router.get("/tracker")
async def get_tracker(request: Request, db: AsyncSession = Depends(get_db)):
    current(request)
    return _out(await SV.tracker(db))


@router.put("/tracker")
async def put_tracker(body: TrackerIn, request: Request, db: AsyncSession = Depends(get_db)):
    current(request)
    row = await SV.set_domains(db, body.domains)
    await db.commit()
    return _out(row)


@router.get("/call-questions")
async def call_questions(request: Request, days: int = 90, db: AsyncSession = Depends(get_db)):
    """What people asked on your calls, grouped across calls, most asked first."""
    from app.services import call_questions as CQ

    current(request)
    return await CQ.asked(db, days)


@router.get("/visitors")
async def get_visitors(request: Request, days: int = 30, db: AsyncSession = Depends(get_db)):
    current(request)
    return await SV.visitors(db, days)


async def _tracker(key: str):
    with system_scope():
        async with AsyncSessionLocal() as db:
            row = (await db.execute(select(SiteTracker).where(SiteTracker.id == key))).scalars().first()
            return (row.id, row.org_id) if row is not None else None


@public_router.get("/{key}/t.js")
async def tracker_js(key: str):
    if not await _tracker(key):
        return Response("", media_type="application/javascript", status_code=404)
    return Response(SV.script(key), media_type="application/javascript", headers={"Cache-Control": "public, max-age=3600"})


@public_router.post("/{key}/hit")
async def hit(key: str, request: Request):
    found = await _tracker(key)
    if not found:
        return JSONResponse({}, status_code=404)
    ip = request.client.host if request.client else ""
    if check_rate(f"site:{key}:{ip}", True):
        return JSONResponse({}, status_code=429)
    raw = (await request.body())[:MAX_BODY]
    try:
        data = json.loads(raw or b"{}")
    except ValueError:
        return JSONResponse({}, status_code=400)
    if not isinstance(data, dict):
        return JSONResponse({}, status_code=400)
    with org_scope(found[1]):
        async with AsyncSessionLocal() as db:
            row = await db.get(SiteTracker, key)
            if row is not None and await SV.record_hit(db, row, data) is not None:
                await db.commit()
    return Response(status_code=204)
