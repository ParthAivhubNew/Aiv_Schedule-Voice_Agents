"""AIV Support help desk: tickets go through our server and only their raiser (or an org admin) may read them."""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import os
import time
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.tenancy import org_scope, system_scope
from app.models.models import Notification, Operator, Organization, SupportTicket

logger = logging.getLogger(__name__)

PRIORITIES = ("LOW", "MEDIUM", "HIGH", "CRITICAL")
MAX_FILES = 5
MAX_FILE_BYTES = 10 * 1024 * 1024
FILE_TYPES = (".log", ".txt", ".zip", ".pdf", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".csv", ".json")
TIMEOUT = httpx.Timeout(25.0, connect=8.0)
UNREACHABLE = "Support isn't reachable right now. Try again in a few minutes, or email support@aivhub.com."

File = Tuple[str, bytes, str]


class SupportError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.message = message
        self.status = status


def _base() -> str:
    return (settings.SUPPORT_API_URL or "https://support.aivhub.com").rstrip("/")


def _headers() -> Dict[str, str]:
    h = {"Accept": "application/json"}
    if settings.SUPPORT_API_KEY:
        h["X-API-Key"] = settings.SUPPORT_API_KEY
    return h


def check_files(files: List[File]) -> None:
    if len(files) > MAX_FILES:
        raise SupportError(f"Attach at most {MAX_FILES} files.")
    for name, data, _ in files:
        if not name.lower().endswith(FILE_TYPES):
            raise SupportError(f"{name}: attach logs, text, zip, PDF or pictures only.")
        if len(data) > MAX_FILE_BYTES:
            raise SupportError(f"{name} is over 10 MB.")


async def _send(method: str, path: str, **kw) -> Dict[str, Any]:
    try:
        async with httpx.AsyncClient(base_url=_base(), timeout=TIMEOUT, headers=_headers()) as client:
            res = await client.request(method, path, **kw)
    except httpx.HTTPError as err:
        logger.warning("support server unreachable: %s %s: %s", method, path, err)
        raise SupportError(UNREACHABLE, 502)
    try:
        body = res.json()
    except ValueError:
        body = {}
    if res.status_code == 404:
        raise SupportError("That ticket was not found on the support desk.", 404)
    if 400 <= res.status_code < 500:
        raise SupportError(str((body or {}).get("error") or "Support could not take that request."), 400)
    if res.status_code >= 500 or not isinstance(body, dict):
        logger.warning("support server error %s on %s %s", res.status_code, method, path)
        raise SupportError(UNREACHABLE, 502)
    return body


def _who(ctx: Dict[str, Any]) -> Tuple[str, str]:
    email = (ctx.get("email") or "").strip()
    if "@" not in email:
        raise SupportError("Add an email address to your profile first, so the support team can reply to you.")
    return (ctx.get("name") or ctx.get("username") or email).strip(), email


async def _company(db: AsyncSession, org_id: str) -> str:
    org = await db.get(Organization, org_id) if org_id else None
    return (org.name if org else "") or ""


def _multipart(files: List[File]) -> List[Tuple[str, Tuple[str, bytes, str]]]:
    return [("files", (os.path.basename(n) or "file", d, t or "application/octet-stream")) for n, d, t in files]


def _row_out(t: SupportTicket) -> Dict[str, Any]:
    return {"ticket_number": t.ticket_number, "subject": t.subject, "status": t.status, "priority": t.priority,
            "agent_name": t.agent_name or "", "unread": bool(t.unread),
            "created_at": t.created_at.isoformat() if t.created_at else None,
            "updated_at": t.updated_at.isoformat() if t.updated_at else None}


async def create_ticket(db: AsyncSession, ctx: Dict[str, Any], subject: str, description: str, priority: str = "MEDIUM",
                        files: Optional[List[File]] = None, where: str = "") -> Dict[str, Any]:
    subject, description = (subject or "").strip(), (description or "").strip()
    if not subject or not description:
        raise SupportError("Give the issue a subject and say what happened.")
    priority = (priority or "MEDIUM").upper()
    if priority not in PRIORITIES:
        priority = "MEDIUM"
    files = files or []
    check_files(files)
    name, email = _who(ctx)
    if where:
        description = f"{description}\n\n(Sent from Outreach: {where[:200]})"
    data = {"name": name, "email": email, "company": await _company(db, ctx.get("org_id") or ""),
            "subject": subject[:200], "description": description[:10000], "priority": priority}
    body = await _send("POST", "/api/external/tickets", data=data, files=_multipart(files) or None)
    number = str(body.get("ticket_number") or "").strip()
    if not number:
        raise SupportError(UNREACHABLE, 502)
    now = datetime.utcnow()
    row = SupportTicket(id=uuid.uuid4().hex, operator_id=ctx["operator_id"], ticket_number=number,
                        remote_id=str(body.get("ticket_id") or ""), subject=subject[:200], priority=priority,
                        status=str(body.get("status") or "OPEN"), created_at=now, updated_at=now)
    db.add(row)
    await db.commit()
    return {**_row_out(row), "files": [f.get("name") for f in body.get("files") or [] if isinstance(f, dict)]}


async def _mine(db: AsyncSession, ctx: Dict[str, Any], number: str) -> SupportTicket:
    row = (await db.execute(select(SupportTicket).where(SupportTicket.ticket_number == (number or "").strip()))).scalar_one_or_none()
    if not row or (row.operator_id != ctx.get("operator_id") and not ctx.get("is_admin")):
        raise SupportError("That ticket was not found.", 404)
    return row


async def list_tickets(db: AsyncSession, ctx: Dict[str, Any]) -> List[Dict[str, Any]]:
    q = select(SupportTicket).order_by(SupportTicket.updated_at.desc()).limit(200)
    if not ctx.get("is_admin"):
        q = q.where(SupportTicket.operator_id == ctx.get("operator_id"))
    return [_row_out(t) for t in (await db.execute(q)).scalars().all()]


async def get_ticket(db: AsyncSession, ctx: Dict[str, Any], number: str) -> Dict[str, Any]:
    row = await _mine(db, ctx, number)
    body = await _send("GET", f"/api/external/tickets/{row.ticket_number}")
    t = body.get("ticket") or {}
    agent = body.get("agent") or t.get("assigned_agent") or {}
    row.status = str(t.get("status") or row.status)
    row.agent_name = str(agent.get("name") or "") if isinstance(agent, dict) else ""
    row.unread = False
    await db.commit()
    messages = [{"author_name": str(m.get("sender_name") or m.get("author_name") or ""),
                 "body": str(m.get("content") or m.get("body") or ""),
                 "from_support": str(m.get("sender_type") or "").lower() == "agent",
                 "created_at": m.get("created_at")}
                for m in body.get("messages") or [] if isinstance(m, dict)]
    return {**_row_out(row), "messages": messages}


async def reply(db: AsyncSession, ctx: Dict[str, Any], number: str, message: str, files: Optional[List[File]] = None) -> Dict[str, Any]:
    row = await _mine(db, ctx, number)
    message = (message or "").strip()
    files = files or []
    if not message and not files:
        raise SupportError("Write a message or attach a file.")
    check_files(files)
    name, email = _who(ctx)
    data = {"ticket_id": row.ticket_number, "message": message[:10000] or "Attached files.", "sender_name": name, "sender_email": email}
    if files:
        await _send("POST", "/api/external/tickets/messages", data=data, files=_multipart(files))
    else:
        await _send("POST", "/api/external/tickets/messages", json=data)
    row.updated_at = datetime.utcnow()
    await db.commit()
    return _row_out(row)


EMBED_SECONDS = 1800
SYNC_AGAIN_S = 6 * 3600
_synced: Dict[str, float] = {}


def _tenant() -> str:
    return (settings.SUPPORT_TENANT or "outreach").strip()


async def _sync_user(name: str, email: str, ctx: Dict[str, Any]) -> None:
    key = f"{_tenant()}:{email.lower()}"
    if time.time() - _synced.get(key, 0) < SYNC_AGAIN_S:
        return
    first, _, last = name.partition(" ")
    await _send("POST", "/api/external/users/sync", json={
        "tenantSlug": _tenant(),
        "users": [{"email": email, "firstName": first or name, "lastName": last, "user_type": "customer_user",
                   "externalId": str(ctx.get("operator_id") or "")}]})
    _synced[key] = time.time()


def _customer(op: Operator) -> Dict[str, Any]:
    name = (op.name or op.username or "").strip()
    first, _, last = name.partition(" ")
    return {"email": op.email.strip(), "firstName": first or name, "lastName": last, "user_type": "customer_user", "externalId": op.id}


async def provision(db: AsyncSession, admin_address: str, admin_first: str = "", admin_last: str = "", batch: int = 100) -> int:
    """One-time setup: their server creates the tenant and mails the admin a login; every active user with an address is synced silently."""
    if "@" not in (admin_address or ""):
        raise SupportError("Give the support admin's address.")
    with system_scope():
        ops = (await db.execute(select(Operator).where(Operator.is_active.is_(True)))).scalars().all()
        users = [_customer(o) for o in ops if "@" in (o.email or "")]
        await db.rollback()
    admin = {"adminEmail": admin_address.strip(), "adminFirstName": admin_first, "adminLastName": admin_last}
    for i in range(0, max(len(users), 1), batch):
        await _send("POST", "/api/external/users/sync", json={"tenantSlug": _tenant(), **(admin if i == 0 else {}),
                                                              "users": users[i:i + batch]})
    return len(users)


async def embed_link(db: AsyncSession, ctx: Dict[str, Any]) -> Dict[str, Any]:
    """A short-lived link to the support desk's own screen, signed for the signed-in person only; the API key stays on our server."""
    if not settings.SUPPORT_API_KEY:
        raise SupportError("The support screen is not set up here.", 503)
    name, email = _who(ctx)
    company = await _company(db, ctx.get("org_id") or "")
    # The token does not need the person registered yet (only raising a ticket does), so both calls run together.
    _, body = await asyncio.gather(_sync_user(name, email, ctx), _send("POST", "/api/external/embed-token", json={
        "email": email, "name": name, "company": company, "externalId": str(ctx.get("operator_id") or ""),
        "tenantSlug": _tenant(), "expiresInSeconds": EMBED_SECONDS}))
    token = str(body.get("token") or "").strip()
    if not token:
        raise SupportError(UNREACHABLE, 502)
    return {"url": f"{_base()}/embed?token={quote(token, safe='')}", "expires_in": int(body.get("expires_in") or EMBED_SECONDS)}


MAX_AGE_S = 300


def signature_ok(raw: bytes, header: str, timestamp: str, secret: Optional[str] = None, now: Optional[float] = None) -> bool:
    """The agreed format: X-Webhook-Signature: sha256=<hex of HMAC-SHA256(secret, timestamp + "." + raw body)>, sent within 5 minutes."""
    secret = secret if secret is not None else settings.SUPPORT_WEBHOOK_SECRET
    sig, ts = (header or "").strip(), (timestamp or "").strip()
    if not secret or not sig.lower().startswith("sha256=") or not ts.isdigit():
        return False
    if abs((time.time() if now is None else now) - int(ts)) > MAX_AGE_S:
        return False
    mac = hmac.new(secret.encode(), ts.encode() + b"." + raw, hashlib.sha256).hexdigest()
    return hmac.compare_digest(sig[7:].strip().lower(), mac)


_seen: Dict[str, float] = {}


def first_delivery(event_id: str) -> bool:
    """False for an X-Webhook-Id already handled in the last 10 minutes (a retry after our answer was lost). Call done() once handled."""
    now = time.time()
    for k in [k for k, t in _seen.items() if now - t > 2 * MAX_AGE_S]:
        del _seen[k]
    return not event_id or event_id not in _seen


def done(event_id: str) -> None:
    if event_id:
        _seen[event_id] = time.time()


async def _adopt(db: AsyncSession, number: str, data: Dict[str, Any]) -> Optional[SupportTicket]:
    """A ticket raised inside their own screen: data.requester.external_id is our operator id, so file it under that person."""
    req = data.get("requester") if isinstance(data.get("requester"), dict) else {}
    op_id = str(req.get("external_id") or req.get("externalId") or "").strip()
    if not op_id:
        return None
    with system_scope():
        op = await db.get(Operator, op_id)
        org_id = op.org_id if op else ""
        await db.rollback()
    if not org_id:
        return None
    now = datetime.utcnow()
    priority = str(data.get("priority") or "MEDIUM").upper()
    row = SupportTicket(id=uuid.uuid4().hex, org_id=org_id, operator_id=op_id, ticket_number=number,
                        remote_id=str(data.get("ticket_id") or ""), subject=str(data.get("subject") or "")[:200],
                        priority=priority if priority in PRIORITIES else "MEDIUM",
                        status=str(data.get("status") or "OPEN"), created_at=now, updated_at=now)
    with org_scope(org_id):
        db.add(row)
        await db.commit()
    return row


_STATUS_WORDS = {"RESOLVED": "was resolved", "CLOSED": "was closed", "IN_PROGRESS": "is being worked on", "OPEN": "was reopened"}


async def handle_event(db: AsyncSession, payload: Dict[str, Any]) -> str:
    event = str(payload.get("event") or "")
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    number = str(data.get("ticket_number") or "").strip()
    if not number:
        return "ignored"
    with system_scope():
        row = (await db.execute(select(SupportTicket).where(SupportTicket.ticket_number == number))).scalar_one_or_none()
        org_id = row.org_id if row else ""
        await db.rollback()  # the next transaction starts under the ticket's own organisation
    if not row:
        row = await _adopt(db, number, data)
        if not row:
            return "unknown ticket"
        org_id = row.org_id
    with org_scope(org_id):
        row = (await db.execute(select(SupportTicket).where(SupportTicket.ticket_number == number))).scalar_one()
        text = ""
        if event == "ticket.assigned":
            agent = data.get("agent") if isinstance(data.get("agent"), dict) else {}
            row.agent_name = str(agent.get("name") or "")
            text = f"{row.agent_name or 'A support agent'} is now looking after your ticket {number}."
        elif event == "message.created":
            if not (data.get("is_agent") or str(data.get("sender_type") or "").lower() == "agent"):
                return "own message"
            row.unread = True
            snippet = " ".join(str(data.get("content") or data.get("body") or "").split())[:140]
            text = f"Support replied on {number}: {snippet}" if snippet else f"Support replied on {number}."
        elif event == "ticket.status_changed":
            row.status = str(data.get("status") or data.get("new_status") or row.status)
            text = f"Your support ticket {number} {_STATUS_WORDS.get(row.status, 'changed to ' + row.status.lower())}."
        elif event == "analysis.completed":
            row.unread = True
            text = f"The log check on {number} has finished."
        else:
            return "ignored"
        row.updated_at = datetime.utcnow()
        db.add(Notification(id=uuid.uuid4().hex, text=text, type="info", operator_id=row.operator_id,
                            link={"app": "support", "ticket": number}))
        await db.commit()
    return "ok"


def parse(raw: bytes) -> Dict[str, Any]:
    try:
        payload = json.loads(raw.decode("utf-8") or "{}")
    except (ValueError, UnicodeDecodeError):
        raise SupportError("Not JSON.")
    if not isinstance(payload, dict):
        raise SupportError("Not JSON.")
    return payload
