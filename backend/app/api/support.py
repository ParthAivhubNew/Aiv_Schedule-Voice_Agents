from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth_middleware import current
from app.database import get_db
from app.services import support_desk as SD

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/support", tags=["Support"])
webhook_router = APIRouter(prefix="/webhooks", tags=["Support (webhook)"])


def _fail(err: SD.SupportError) -> HTTPException:
    return HTTPException(status_code=err.status, detail=err.message)


async def _read(files: Optional[List[UploadFile]]) -> List[SD.File]:
    out: List[SD.File] = []
    for f in files or []:
        if not f or not f.filename:
            continue
        data = await f.read(SD.MAX_FILE_BYTES + 1)
        out.append((f.filename, data, f.content_type or "application/octet-stream"))
    return out


@router.get("/tickets")
async def list_tickets(request: Request, db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    return {"tickets": await SD.list_tickets(db, current(request))}


@router.post("/tickets")
async def create_ticket(request: Request, subject: str = Form(...), description: str = Form(...),
                        priority: str = Form("MEDIUM"), where: str = Form(""),
                        files: Optional[List[UploadFile]] = File(None), db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    try:
        return await SD.create_ticket(db, current(request), subject, description, priority, await _read(files), where)
    except SD.SupportError as err:
        raise _fail(err)


@router.post("/embed")
async def embed(request: Request, db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    try:
        return await SD.embed_link(db, current(request))
    except SD.SupportError as err:
        raise _fail(err)


@router.get("/tickets/{number}")
async def get_ticket(number: str, request: Request, db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    try:
        return await SD.get_ticket(db, current(request), number)
    except SD.SupportError as err:
        raise _fail(err)


@router.post("/tickets/{number}/messages")
async def reply(number: str, request: Request, message: str = Form(""), files: Optional[List[UploadFile]] = File(None),
                db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    try:
        return await SD.reply(db, current(request), number, message, await _read(files))
    except SD.SupportError as err:
        raise _fail(err)


@webhook_router.post("/ticketing")
async def ticketing_webhook(request: Request, db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    raw = await request.body()
    if not SD.signature_ok(raw, request.headers.get("x-webhook-signature", ""), request.headers.get("x-webhook-timestamp", "")):
        raise HTTPException(status_code=401, detail="Bad signature.")
    event_id = request.headers.get("x-webhook-id", "").strip()[:200]
    if not SD.first_delivery(event_id):
        return {"received": True, "result": "already handled"}
    try:
        payload = SD.parse(raw)
    except SD.SupportError as err:
        raise _fail(err)
    try:
        result = await SD.handle_event(db, payload)
    except Exception:
        logger.exception("support webhook failed for %s", payload.get("event"))
        raise HTTPException(status_code=500, detail="Could not record the event.")
    SD.done(event_id)
    return {"received": True, "result": result}
