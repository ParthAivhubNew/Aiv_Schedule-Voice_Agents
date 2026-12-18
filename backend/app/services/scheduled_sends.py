"""One-off emails written now and sent later (the browser extension's "Send later"). Each waits as a PublicObject of kind
scheduled_email until its time; a background loop sends it then, with the same checks as sending now (do-not-email, consent,
mailbox limits, credits). Nothing is sent twice: a row is marked before it is sent."""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Any, Dict, List

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import EmailMailbox, PublicObject

logger = logging.getLogger(__name__)

KIND = "scheduled_email"
MAX_AHEAD = timedelta(days=30)
LATE_LIMIT = timedelta(hours=24)  # a send missed by more than this (the server was down) is not sent late


def view(o: PublicObject) -> Dict[str, Any]:
    d = o.data or {}
    return {"id": o.id, "to": d.get("to", ""), "subject": d.get("subject", ""), "send_at": d.get("send_at"), "status": d.get("status", ""),
            "reason": d.get("reason", ""), "mailbox_id": d.get("mailbox_id", "")}


async def schedule(db: AsyncSession, *, to: str, subject: str, body: str, first_name: str, last_name: str, company: str,
                   mailbox_id: str, entity: str, send_at: datetime, by: str) -> PublicObject:
    row = PublicObject(id=f"sch_{uuid.uuid4().hex[:14]}", kind=KIND, data={
        "to": to, "subject": subject, "body": body, "first_name": first_name, "last_name": last_name, "company": company,
        "mailbox_id": mailbox_id, "entity": entity, "send_at": send_at.isoformat() + "Z", "status": "waiting", "by": by})
    db.add(row)
    await db.flush()
    return row


async def waiting(db: AsyncSession, limit: int = 50) -> List[PublicObject]:
    rows = (await db.execute(select(PublicObject).where(PublicObject.kind == KIND).order_by(PublicObject.created_at.desc()).limit(500))).scalars().all()
    return [r for r in rows if (r.data or {}).get("status") == "waiting"][:limit]


def _set(row: PublicObject, **fields: Any) -> None:
    row.data = {**(row.data or {}), **fields}


async def send_due(db: AsyncSession, now: datetime | None = None) -> int:
    """Sends every waiting email whose time has come. Returns how many were sent."""
    from app.public_api.email import log_sent, mailbox_block, sent_today_by_mailbox
    from app.services.email_dispatcher import send_cold_email
    from app.services.email_worker import render

    now = now or datetime.utcnow()
    sent = 0
    for row in await waiting(db, limit=500):
        d = row.data or {}
        try:
            when = datetime.fromisoformat(str(d.get("send_at", "")).rstrip("Z"))
        except ValueError:
            _set(row, status="failed", reason="Its send time could not be read.")
            continue
        if when > now:
            continue
        if now - when > LATE_LIMIT:
            _set(row, status="failed", reason="It was not sent on time (the service was unavailable), so it was not sent late.")
            continue
        box = await db.get(EmailMailbox, d.get("mailbox_id") or "")
        if box is None:
            _set(row, status="failed", reason="The mailbox it was to be sent from is not connected any more.")
            continue
        block = mailbox_block(box, (await sent_today_by_mailbox(db, [box])).get(box.id, 0))
        if block:
            _set(row, status="failed", reason=f"{box.email} could not send at that time.")
            continue
        await db.commit()
        claimed = (await db.execute(text(
            "UPDATE public_objects SET data = CAST(jsonb_set(CAST(data AS jsonb), '{status}', '\"sending\"') AS json) "
            "WHERE id = :id AND data->>'status' = 'waiting' RETURNING id"), {"id": row.id})).first()
        await db.commit()
        if not claimed:  # another worker took it
            continue
        await db.refresh(row)
        who = SimpleNamespace(first_name=d.get("first_name", ""), last_name=d.get("last_name", ""), company=d.get("company", ""), email=d.get("to", ""), vars=None)
        try:
            result = await send_cold_email(db, row.org_id, box, d["to"], render(d.get("subject", ""), who), render(d.get("body", ""), who), entity_type=d.get("entity") or "individual")
        except Exception as err:
            logger.warning("scheduled send %s failed: %s", row.id, err)
            result = {"status": "failed", "reason": "The mailbox could not send it."}
        if result.get("status") == "sent":
            _set(row, status="sent", sent_at=datetime.utcnow().isoformat() + "Z", message_id=result.get("id", ""))
            sent += 1
            await log_sent(db, d["to"], render(d.get("subject", ""), who), result.get("id", ""))
        else:
            _set(row, status="failed", reason=str(result.get("reason") or result.get("status") or "Not sent.")[:200])
        await db.commit()
    await db.commit()
    return sent
