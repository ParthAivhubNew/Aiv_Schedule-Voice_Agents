"""Website visitors and buying insight: the snippet's settings, who visited and what people ask on calls (signed in), and the snippet with
its page-view beacon and the answers from the site's own forms (public)."""
from __future__ import annotations

import json
from typing import List, Optional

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
    domains: Optional[List[str]] = Field(default=None, max_length=SV.MAX_DOMAINS)
    capture_forms: Optional[bool] = None


def _out(row):
    return {"key": row.id, "domains": row.domains or [], "snippet": SV.snippet(row.id), "capture_forms": bool(row.capture_forms)} if row is not None else {"key": "", "domains": [], "snippet": "", "capture_forms": False}


@router.get("/tracker")
async def get_tracker(request: Request, db: AsyncSession = Depends(get_db)):
    current(request)
    return _out(await SV.tracker(db))


@router.put("/tracker")
async def put_tracker(body: TrackerIn, request: Request, db: AsyncSession = Depends(get_db)):
    current(request)
    row = await SV.save_tracker(db, body.domains, body.capture_forms)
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
            return (row.id, row.org_id, bool(row.capture_forms)) if row is not None else None


@public_router.get("/{key}/t.js")
async def tracker_js(key: str):
    found = await _tracker(key)
    if not found:
        return Response("", media_type="application/javascript", status_code=404)
    return Response(SV.script(key, found[2]), media_type="application/javascript", headers={"Cache-Control": "public, max-age=3600"})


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


@public_router.post("/{key}/form")
async def form_answer(key: str, request: Request):
    """An answer to a form on the organisation's own site. The reply is the same whether or not it was taken."""
    from app.api.inbound_forms import SHARED_RATE_PER_MIN, _read_body
    from app.services import inbound_forms as IF
    from app.services import site_forms as SF

    found = await _tracker(key)
    if not found:
        return JSONResponse({}, status_code=404)
    if not found[2]:
        return Response(status_code=204)
    ip = request.client.host if request.client else ""
    if check_rate(f"siteform:{key}:{ip}", True) or check_rate(f"siteform:{key}", True, rate=SHARED_RATE_PER_MIN, write_rate=SHARED_RATE_PER_MIN):
        return JSONResponse({}, status_code=429)
    raw = await _read_body(request)
    if raw is None:
        return JSONResponse({}, status_code=413)
    try:
        data = json.loads(raw or b"{}")
    except ValueError:
        return JSONResponse({}, status_code=400)
    if not isinstance(data, dict):
        return JSONResponse({}, status_code=400)
    waiting = ""
    with org_scope(found[1]):
        async with AsyncSessionLocal() as db:
            row = await db.get(SiteTracker, key)
            sub = await SF.record(db, row, data) if row is not None else None
            if sub is not None:
                waiting = sub.id if sub.status == "pending" else ""
                await db.commit()
    if waiting:
        IF.start_review(found[1], waiting)
    IF.maybe_sweep()
    return Response(status_code=204)
