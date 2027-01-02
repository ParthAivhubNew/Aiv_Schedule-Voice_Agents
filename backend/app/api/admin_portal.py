"""Admin portal API for Aivhub staff (/api/admin-api/...).

Staff sign in with their own accounts (password + mandatory two-factor code). Client tokens are
never accepted here. Requests run with every organisation visible; changes to one client run
inside that client's organisation. staff_support can look; staff_admin can also change things.
"""
from __future__ import annotations

import logging
import os
import re
import time
import uuid
from collections import defaultdict, deque
from datetime import datetime, timedelta
from typing import Any, Deque, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, text
from sqlalchemy.future import select

from app.config import settings
from app.core import staff as S
from app.core.security import decode_token, hash_password, password_problem, verify_password
from app.database import AsyncSessionLocal

router = APIRouter(prefix="/admin-api", tags=["Admin portal"])
logger = logging.getLogger("admin_portal")

_FAILS: Dict[str, Deque[float]] = defaultdict(deque)


def _who(request: Request) -> Dict[str, Any]:
    staff = getattr(request.state, "staff", None) or (request.scope.get("state") or {}).get("staff")
    if not staff:
        raise HTTPException(status_code=401, detail="Staff sign-in required.")
    return staff


def _admin_only(request: Request) -> Dict[str, Any]:
    s = _who(request)
    if s["role"] != "staff_admin":
        raise HTTPException(status_code=403, detail="Only staff admins can change this.")
    return s


def _limited(key: str) -> bool:
    q = _FAILS[key]
    now = time.time()
    while q and now - q[0] > 900:
        q.popleft()
    return len(q) >= 6


# ── Sign-in with two-factor ─────────────────────────────────────────────────
class LoginBody(BaseModel):
    email: str
    password: str
    code: Optional[str] = None


@router.post("/login")
async def login(body: LoginBody, request: Request):
    from app.models.models import StaffUser
    from app.services.secret_box import open_secret, seal_secret

    key = f"{body.email.lower()}|{request.client.host if request.client else '?'}"
    if _limited(key):
        raise HTTPException(status_code=429, detail="Too many attempts. Try again in 15 minutes.")
    async with AsyncSessionLocal() as db:
        s = (await db.execute(select(StaffUser).where(func.lower(StaffUser.email) == body.email.strip().lower()))).scalars().first()
        ok = verify_password(body.password or "", s.hashed_password)[0] if s else False
        if not s or not ok or not s.is_active:
            _FAILS[key].append(time.time())
            raise HTTPException(status_code=401, detail="Wrong email or password.")
        if not s.totp_enabled:
            secret = S.new_totp_secret()
            s.totp_secret_sealed = seal_secret(secret)
            await db.commit()
            return {"setup": True, "ticket": S.setup_ticket(s.id), "secret": secret, "otpauth": S.otpauth_uri(secret, s.email)}
        if not body.code:
            return {"codeRequired": True}
        if not S.verify_totp(open_secret(s.totp_secret_sealed), body.code):
            _FAILS[key].append(time.time())
            raise HTTPException(status_code=401, detail="That code is not right. Use the current code from your authenticator app.")
        _FAILS.pop(key, None)
        s.last_login_at = datetime.utcnow()
        await db.commit()
        return {"token": S.staff_token(s.id, s.role), "staff": {"email": s.email, "name": s.name, "role": s.role}}


class ConfirmBody(BaseModel):
    ticket: str
    code: str


@router.post("/2fa/confirm")
async def confirm_2fa(body: ConfirmBody):
    from app.models.models import StaffUser
    from app.services.secret_box import open_secret

    claims = decode_token(body.ticket, "staff_setup")
    if not claims:
        raise HTTPException(status_code=401, detail="Setup expired. Sign in again.")
    key = f"setup|{claims['sub']}"
    if _limited(key):
        raise HTTPException(status_code=429, detail="Too many attempts. Try again in 15 minutes.")
    async with AsyncSessionLocal() as db:
        s = (await db.execute(select(StaffUser).where(StaffUser.id == claims["sub"]))).scalars().first()
        if not s or not s.is_active or not S.verify_totp(open_secret(s.totp_secret_sealed), body.code):
            _FAILS[key].append(time.time())
            raise HTTPException(status_code=401, detail="That code is not right. Check the time on your phone and try again.")
        _FAILS.pop(key, None)
        s.totp_enabled = True
        s.last_login_at = datetime.utcnow()
        await db.commit()
        return {"token": S.staff_token(s.id, s.role), "staff": {"email": s.email, "name": s.name, "role": s.role}}


@router.get("/me")
async def me(request: Request):
    return _who(request)


# ── Overview ────────────────────────────────────────────────────────────────
async def _count(db, sql: str, **params):
    value = (await db.execute(text(sql), params)).scalar() or 0
    return int(value) if value == int(value) else round(float(value), 2)


@router.get("/dashboard")
async def dashboard(request: Request, include_aivhub: bool = True):
    _who(request)
    since = datetime.utcnow() - timedelta(days=30)
    async with AsyncSessionLocal() as db:
        if include_aivhub:
            return {
                "clients": await _count(db, "SELECT count(*) FROM organizations WHERE coalesce(status, 'active') <> 'platform'"),
                "suspended": await _count(db, "SELECT count(*) FROM organizations WHERE status = 'suspended'"),
                "users": await _count(db, "SELECT count(*) FROM operators WHERE coalesce(is_active, true)"),
                "numbers": await _count(db, "SELECT count(*) FROM org_phone_numbers WHERE status = 'active'"),
                "liveCalls": await _count(db, "SELECT count(*) FROM live_calls WHERE state NOT IN ('ended', 'completed', 'failed')") if await _has(db, "live_calls", "state") else 0,
                "pendingVerifications": await _count(db, "SELECT count(*) FROM verification_submissions WHERE status IN ('pending-approval', 'unapproved')"),
                "whatsappRequests": await _count(db, "SELECT count(*) FROM org_phone_numbers WHERE capabilities::text LIKE '%whatsapp_requested%'"),
                "callsLast30d": await _count(db, "SELECT count(*) FROM call_logs WHERE created_at >= :s", s=since),
                "creditsUsed30d": -await _count(db, "SELECT coalesce(sum(amount), 0) FROM credit_ledger WHERE kind = 'usage' AND created_at >= :s", s=since),
                "payments30d": await _count(db, "SELECT count(*) FROM stripe_events WHERE type IN ('invoice.paid', 'checkout.session.completed') AND created_at >= :s", s=since),
            }
        else:
            return {
                "clients": await _count(db, "SELECT count(*) FROM organizations WHERE coalesce(status, 'active') <> 'platform' AND id <> 'org_default'"),
                "suspended": await _count(db, "SELECT count(*) FROM organizations WHERE status = 'suspended' AND id <> 'org_default'"),
                "users": await _count(db, "SELECT count(*) FROM operators WHERE coalesce(is_active, true) AND org_id <> 'org_default'"),
                "numbers": await _count(db, "SELECT count(*) FROM org_phone_numbers WHERE status = 'active' AND org_id <> 'org_default'"),
                "liveCalls": await _count(db, "SELECT count(*) FROM live_calls WHERE state NOT IN ('ended', 'completed', 'failed') AND org_id <> 'org_default'") if await _has(db, "live_calls", "state") else 0,
                "pendingVerifications": await _count(db, "SELECT count(*) FROM verification_submissions WHERE status IN ('pending-approval', 'unapproved') AND org_id <> 'org_default'"),
                "whatsappRequests": await _count(db, "SELECT count(*) FROM org_phone_numbers WHERE capabilities::text LIKE '%whatsapp_requested%' AND org_id <> 'org_default'"),
                "callsLast30d": await _count(db, "SELECT count(*) FROM call_logs WHERE created_at >= :s AND org_id <> 'org_default'", s=since),
                "creditsUsed30d": -await _count(db, "SELECT coalesce(sum(amount), 0) FROM credit_ledger WHERE kind = 'usage' AND created_at >= :s AND org_id <> 'org_default'", s=since),
                # stripe_events has no org_id column (real Stripe webhooks only); nothing to
                # exclude here, same as the "include Aivhub" branch above.
                "payments30d": await _count(db, "SELECT count(*) FROM stripe_events WHERE type IN ('invoice.paid', 'checkout.session.completed') AND created_at >= :s", s=since),
            }


async def _has(db, table: str, column: str) -> bool:
    return bool((await db.execute(text(
        "SELECT 1 FROM information_schema.columns WHERE table_name = :t AND column_name = :c"), {"t": table, "c": column})).first())


def platform_status() -> Dict[str, Any]:
    from app.api.signup import signup_allowed
    from app.core import mailer
    from app.services import billing
    from app.services.telnyx_provisioning import account_mode, platform_ready

    return {
        "telnyx": platform_ready(), "telnyxMode": account_mode(),
        "telnyxWebhookKey": bool(os.getenv("TELNYX_ASSISTANT_PUBLIC_KEY")),
        "stripe": billing.configured(), "stripeTestMode": billing.test_mode(), "stripeWebhook": bool(billing.webhook_secret()),
        "mail": mailer.configured(), "google": bool(os.getenv("FIREBASE_API_KEY") and os.getenv("FIREBASE_PROJECT_ID")),
        "signup": signup_allowed(),
    }


@router.get("/platform")
async def platform(request: Request):
    _who(request)
    return platform_status()


# ── Clients ─────────────────────────────────────────────────────────────────
async def _in_org(org_id: str, fn):
    from app.core.tenancy import org_scope

    async with AsyncSessionLocal() as db:
        if not (await db.execute(text("SELECT 1 FROM organizations WHERE id = :i AND coalesce(status, 'active') <> 'platform'"), {"i": org_id})).first():
            raise HTTPException(status_code=404, detail="Client not found.")
    with org_scope(org_id):
        async with AsyncSessionLocal() as db:
            return await fn(db)


async def _partners_by_org(db) -> dict:
    """org id -> the partners it is tied to: connected through a link, or created from a partner's sign-up page."""
    rows = (await db.execute(text(
        "SELECT l.org_id, p.id, p.name, l.status, l.created_account FROM partner_links l JOIN partners p ON p.id = l.partner_id"))).all()
    out: dict = {}
    for org_id, pid, name, status, created in rows:
        out.setdefault(org_id, []).append({"id": pid, "name": name, "status": status, "createdAccount": bool(created)})
    referred = (await db.execute(text(
        "SELECT o.id, p.id, p.name FROM organizations o JOIN partners p ON p.id = o.referred_by_partner_id"))).all()
    for org_id, pid, name in referred:
        if not any(x["id"] == pid for x in out.get(org_id, [])):  # tagged at sign-up but no link row
            out.setdefault(org_id, []).append({"id": pid, "name": name, "status": "none", "createdAccount": True})
    return out


@router.get("/clients")
async def clients(request: Request, include_aivhub: bool = True, include_archived: bool = False):
    from app.services import credits as K
    from app.services.telnyx_provisioning import latest_verification

    _who(request)
    filter_sql = "coalesce(o.status, 'active') <> 'platform'"
    if not include_aivhub:
        filter_sql += " AND o.id <> 'org_default'"
    if not include_archived:
        filter_sql += " AND coalesce(o.status, 'active') <> 'suspended'"
    async with AsyncSessionLocal() as db:
        orgs = (await db.execute(text(
            f"SELECT o.id, o.name, o.status, o.created_at, "
            f"(SELECT count(*) FROM operators u WHERE u.org_id = o.id) AS users, "
            f"(SELECT count(*) FROM org_phone_numbers n WHERE n.org_id = o.id AND n.status = 'active') AS numbers "
            f"FROM organizations o WHERE {filter_sql} ORDER BY o.created_at DESC NULLS LAST"))).all()
        partners = await _partners_by_org(db)
    out = []
    for org_id, name, status, created, users, numbers in orgs:
        async def detail(db):
            ver = await latest_verification(db)
            sub = (await db.execute(text("SELECT status FROM billing_subscriptions WHERE id = :i"), {"i": org_id})).scalar()
            ws = await K.wallets(db)
            return {"wallets": {w["key"]: w["balance"] for w in ws},
                    "lowWallets": [w["label"] for w in ws if w["low"] and not w["empty"]],
                    "emptyWallets": [w["label"] for w in ws if w["empty"]],
                    "enforce": (await K.org_settings(db, org_id))["enforce"],
                    "verification": ver.status if ver else None, "subscription": sub or "none"}
        out.append({"id": org_id, "name": name, "status": status or "active", "createdAt": created.isoformat() if created else None,
                    "users": users, "numbers": numbers, "partners": partners.get(org_id, []), **(await _in_org(org_id, detail))})
    return out


@router.get("/clients/{org_id}")
async def client_detail(org_id: str, request: Request):
    from app.models.models import NumberOrder, Operator, OrgPhoneNumber, OrgTelnyx, VerificationSubmission
    from app.services import credits as K

    _who(request)
    async with AsyncSessionLocal() as db:
        org = (await db.execute(text("SELECT id, name, slug, status, created_at FROM organizations WHERE id = :i AND coalesce(status, 'active') <> 'platform'"), {"i": org_id})).first()
    if not org:
        raise HTTPException(status_code=404, detail="Client not found.")

    async def load(db):
        users = (await db.execute(select(Operator).where(Operator.org_id == org_id))).scalars().all()
        numbers = (await db.execute(select(OrgPhoneNumber))).scalars().all()
        orders = (await db.execute(select(NumberOrder).order_by(NumberOrder.created_at.desc()).limit(20))).scalars().all()
        vers = (await db.execute(select(VerificationSubmission).order_by(VerificationSubmission.created_at.desc()).limit(5))).scalars().all()
        tx = (await db.execute(select(OrgTelnyx).where(OrgTelnyx.id == org_id))).scalars().first()
        sub = (await db.execute(text("SELECT status, plans, current_period_end FROM billing_subscriptions WHERE id = :i"), {"i": org_id})).first()
        return {
            "users": [{"id": u.id, "name": u.name, "email": u.email, "username": u.username, "role": u.role,
                       "active": u.is_active is not False, "lastLoginAt": u.last_login_at.isoformat() if u.last_login_at else None} for u in users],
            "numbers": [{"id": n.id, "e164": n.e164, "status": n.status, "capabilities": n.capabilities or [], "provider": n.provider} for n in numbers],
            "orders": [{"phoneNumber": o.phone_number, "status": o.status, "error": o.error, "monthlyCost": o.monthly_cost,
                        "at": o.created_at.isoformat() if o.created_at else None} for o in orders],
            "verifications": [{"id": v.id, "status": v.status, "reason": v.reason, "entityType": v.entity_type,
                               "documents": [d.get("filename") for d in v.documents or []], "groupId": v.requirement_group_id,
                               "at": v.created_at.isoformat() if v.created_at else None} for v in vers],
            "telnyx": {"mode": tx.mode, "status": tx.status, "error": tx.last_error, "billingGroup": tx.billing_group_id,
                       "managedAccount": tx.managed_account_id} if tx else None,
            "subscription": {"status": sub[0], "plans": sub[1] or {}, "renewsAt": sub[2].isoformat() if sub[2] else None} if sub else None,
            "wallets": await K.wallets(db),
            "enforce": (await K.org_settings(db, org_id))["enforce"],
            "history": await K.history(db, 50),
        }

    async with AsyncSessionLocal() as db:
        partners = (await _partners_by_org(db)).get(org_id, [])
    return {"id": org[0], "name": org[1], "slug": org[2], "status": org[3] or "active", "partners": partners,
            "createdAt": org[4].isoformat() if org[4] else None, **(await _in_org(org_id, load))}


class StatusBody(BaseModel):
    status: str


@router.post("/clients/{org_id}/status")
@router.patch("/clients/{org_id}/status")
async def set_status(org_id: str, body: StatusBody, request: Request):
    from app.core.auth_middleware import forget

    _admin_only(request)
    if body.status not in ("active", "suspended"):
        raise HTTPException(status_code=400, detail="Status is active or suspended.")
    async with AsyncSessionLocal() as db:
        res = await db.execute(text("UPDATE organizations SET status = :s, updated_at = now() "
                                    "WHERE id = :i AND coalesce(status, 'active') <> 'platform'"), {"s": body.status, "i": org_id})
        await db.commit()
    if not res.rowcount:
        raise HTTPException(status_code=404, detail="Client not found.")
    forget()  # everyone's cached access is re-checked at once
    return {"id": org_id, "status": body.status}


@router.delete("/clients/{org_id}")
async def delete_client(org_id: str, request: Request, confirm_name: str = ""):
    from app.core.auth_middleware import forget, platform_org
    from app.core.tenancy import system_scope

    _admin_only(request)
    if org_id in ("org_default", platform_org(), "default", ""):
        raise HTTPException(status_code=400, detail="Cannot delete the platform organisation.")

    async with AsyncSessionLocal() as db:
        org = (await db.execute(text("SELECT id, name, status FROM organizations WHERE id = :i"), {"i": org_id})).first()
        if not org:
            raise HTTPException(status_code=404, detail="Client not found.")
        if (org[2] or "").lower() == "platform":
            raise HTTPException(status_code=400, detail="Cannot delete the platform organisation.")
        if confirm_name.strip() != (org[1] or "").strip():
            raise HTTPException(status_code=400, detail=f"Please type the organisation's exact name ({org[1]}) to confirm deletion.")

        # Safety rail: reject if active paid Stripe subscription
        sub = (await db.execute(text("SELECT status, stripe_subscription_id FROM billing_subscriptions WHERE id = :i"), {"i": org_id})).first()
        if sub and sub[0] == "active" and sub[1]:
            raise HTTPException(status_code=400, detail="Cannot delete organisation with an active paid Stripe subscription. Cancel the subscription first.")

        # Ordered FK deletion across tenant and child tables
        tables_to_delete = [
            "billing_events", "email_enrollments", "email_sequence_steps", "email_send_logs", "email_messages", "mail_messages", "email_campaigns",
            "enrichment_attempts", "prospects", "missions", "contact_registry",
            "call_briefs", "live_calls", "call_logs", "meetings", "meeting_event_types", "calcom_settings",
            "schedule_items", "notifications", "voices",
            "social_post_versions", "social_posts", "social_schedules", "social_gen_jobs", "social_emails",
            "social_oauth_states", "social_accounts", "scheduler_settings", "plan_chat_threads",
            "process_logs", "conversation_variables", "conversation_templates",
            "whatsapp_messages", "whatsapp_threads", "whatsapp_signups",
            "number_orders", "org_phone_numbers", "verification_submissions", "org_telnyx", "voice_assistants",
            "credit_grants", "credit_ledger", "billing_subscriptions", "email_mailboxes",
            "connections", "services", "faqs", "knowledge_chunks", "knowledge_sources", "company_profile",
        ]

        # No per-table try/except here on purpose: this must be all-or-nothing. If any DELETE
        # fails (e.g. an FK ordering mistake), the exception propagates, nothing commits, and the
        # whole operation rolls back cleanly rather than silently leaving some of the org's data
        # behind while reporting success.
        try:
            with system_scope():
                for t in tables_to_delete:
                    await db.execute(text(f"DELETE FROM {t} WHERE org_id = :o"), {"o": org_id})

                await db.execute(text("DELETE FROM auth_sessions WHERE operator_id IN (SELECT id FROM operators WHERE org_id = :o)"), {"o": org_id})

                # Every other table carrying an org_id column, found from the live schema so tables
                # added after the list above are still cleaned. Foreign-key order is unknown here, so
                # sweep in passes (each delete in a savepoint) until none is blocked.
                found = (await db.execute(text(
                    "SELECT c.relname FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid "
                    "WHERE a.attname = 'org_id' AND NOT a.attisdropped AND c.relkind = 'r' "
                    "AND c.relnamespace = current_schema()::regnamespace"
                ))).scalars().all()
                pending = [t for t in found if t not in tables_to_delete and t != "organizations"]
                while pending:
                    blocked, last_err = [], None
                    for t in pending:
                        try:
                            async with db.begin_nested():
                                await db.execute(text(f'DELETE FROM "{t}" WHERE org_id = :o'), {"o": org_id})
                        except Exception as e:
                            blocked.append(t)
                            last_err = e
                    if len(blocked) == len(pending):
                        raise RuntimeError(f"could not clear {blocked}: {last_err}")
                    pending = blocked

                await db.execute(text("DELETE FROM organizations WHERE id = :o"), {"o": org_id})
            await db.commit()
        except Exception as err:
            await db.rollback()
            logger.error(f"[delete_client] deletion of {org_id} failed and was rolled back: {err}")
            raise HTTPException(status_code=500, detail=f"Deletion failed and was fully rolled back (nothing was deleted): {err}")

    forget()
    return {"ok": True, "id": org_id, "deleted": True}


@router.post("/clients/{org_id}/users/{user_id}/reset-password")
async def reset_user_password(org_id: str, user_id: str, request: Request):
    """A temporary password for one of a client's users (shown once). They must choose a new
    one at their next sign-in, and every device they were signed in on is signed out."""
    from app.core.auth_middleware import forget
    from app.core.security import temporary_password
    from app.models.models import AuthSession, Operator

    _admin_only(request)
    temp = temporary_password()

    async def run(db):
        op = (await db.execute(select(Operator).where(Operator.id == user_id, Operator.org_id == org_id))).scalars().first()
        if not op:
            raise HTTPException(status_code=404, detail="User not found.")
        op.hashed_password = hash_password(temp)
        op.must_change_password = True
        now = datetime.utcnow()
        for ses in (await db.execute(select(AuthSession).where(AuthSession.operator_id == op.id, AuthSession.revoked_at.is_(None)))).scalars().all():
            ses.revoked_at = now
        await db.commit()
        return op.username

    username = await _in_org(org_id, run)
    forget()
    return {"username": username, "temporaryPassword": temp}


# Giving credits takes several confirmations (preview → approve → retype) and leaves a
# permanent record; see app.services.credit_awards. There is no instant add.
class AwardBody(BaseModel):
    wallet: str
    amount: int
    label: str
    reason: str = ""
    paymentRef: str = ""
    paidCents: int = 0
    currency: str = ""
    expiresInDays: int = 0


class ApproveBody(BaseModel):
    confirm: str = ""


@router.post("/clients/{org_id}/credit-awards/preview")
async def preview_award(org_id: str, body: AwardBody, request: Request):
    from app.services import credit_awards as A

    staff = _admin_only(request)
    async with AsyncSessionLocal() as db:
        if not (await db.execute(text("SELECT 1 FROM organizations WHERE id = :i AND coalesce(status, 'active') <> 'platform'"), {"i": org_id})).first():
            raise HTTPException(status_code=404, detail="Client not found.")
        try:
            return await A.preview(db, org_id, staff, body.model_dump())
        except A.AwardError as err:
            raise HTTPException(status_code=400, detail=str(err))


@router.post("/credit-awards/{pending_id}/approve")
async def approve_award(pending_id: str, body: ApproveBody, request: Request):
    from app.services import credit_awards as A

    staff = _admin_only(request)
    async with AsyncSessionLocal() as db:
        try:
            return await A.approve(db, pending_id, staff, body.confirm)
        except A.AwardError as err:
            raise HTTPException(status_code=400, detail=str(err))


@router.post("/credit-awards/{pending_id}/cancel")
async def cancel_award(pending_id: str, request: Request):
    from app.services import credit_awards as A

    staff = _admin_only(request)
    async with AsyncSessionLocal() as db:
        return {"cancelled": await A.cancel(db, pending_id, staff)}


@router.get("/credit-awards")
async def list_awards(request: Request, org_id: str = "", month: str = ""):
    """The permanent record of credits staff gave, newest first (one company, or one month)."""
    import re

    from app.services import credit_awards as A

    _who(request)
    if month and not re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", month):
        raise HTTPException(status_code=400, detail="Pick a month like 2026-09.")
    async with AsyncSessionLocal() as db:
        return await A.history(db, org_id, month)


class EnforceBody(BaseModel):
    enforce: bool


@router.put("/clients/{org_id}/enforce")
async def set_enforce(org_id: str, body: EnforceBody, request: Request):
    from app.services import credits as K

    _admin_only(request)

    async def run(db):
        s = await K.set_org_settings(db, {"enforce": body.enforce}, org_id)
        await db.commit()
        return s["enforce"]

    return {"enforce": await _in_org(org_id, run)}


class AttachNumberBody(BaseModel):
    e164: str


@router.get("/telnyx-account-numbers")
async def telnyx_account_numbers(request: Request):
    """List all phone numbers currently present on the main Telnyx account."""
    from app.services.telnyx_client import TelnyxClient, platform_key, refresh_saved_key

    _who(request)
    await refresh_saved_key()
    key = platform_key()
    if not key:
        return {"numbers": []}
    try:
        client = TelnyxClient(key)
        res = await client._req("GET", "/phone_numbers")
        raw = res.get("data") or []
        numbers = []
        for item in raw:
            phone = item.get("phone_number")
            if phone:
                numbers.append({
                    "id": str(item.get("id") or ""),
                    "e164": phone if phone.startswith("+") else f"+{phone}",
                    "status": item.get("status") or "active",
                    "billing_group_id": item.get("billing_group_id") or "",
                })
        return {"numbers": numbers}
    except Exception as err:
        return {"numbers": [], "error": str(err)}


@router.post("/clients/{org_id}/numbers/attach")
async def attach_number(org_id: str, body: AttachNumberBody, request: Request):
    """Give a company a number we already have on our Telnyx account (e.g. Aivhub's own line):
    it appears on its Numbers page, its incoming calls reach that company and, in billing-group
    mode, Telnyx bills it to the company's billing group. The number's call routing is kept."""
    import re
    from app.models.models import OrgPhoneNumber
    from app.services import telnyx_provisioning as TP
    from app.services.numbers import normalize, org_for_numbers
    from app.services.telnyx_client import TelnyxClient, TelnyxError, platform_key, refresh_saved_key

    _admin_only(request)
    e164 = normalize(body.e164 or "")
    if not e164.startswith("+") or len(e164) < 8:
        raise HTTPException(status_code=400, detail="Enter the number with its country code, like +447700900123 or +14302446060.")
    await refresh_saved_key()
    if not platform_key():
        raise HTTPException(status_code=400, detail="Save the Telnyx key in Platform keys first.")
    owner = await org_for_numbers(e164)
    if owner and owner != org_id:
        raise HTTPException(status_code=409, detail=f"{e164} already belongs to another company ({owner}).")
    try:
        found = await TelnyxClient(platform_key()).find_phone_number(e164)
        if not found:
            # Fallback scan in case Telnyx formatting differences
            res = await TelnyxClient(platform_key())._req("GET", "/phone_numbers")
            digits = re.sub(r"\D", "", e164)
            for item in (res.get("data") or []):
                item_digits = re.sub(r"\D", "", item.get("phone_number") or "")
                if item_digits == digits or item.get("phone_number") == e164:
                    found = item
                    item_p = item.get("phone_number") or ""
                    e164 = item_p if item_p.startswith("+") else f"+{item_digits}"
                    break
    except TelnyxError as err:
        raise HTTPException(status_code=502, detail=f"Telnyx: {err}")
    if not found:
        raise HTTPException(status_code=404, detail=f"{e164} was not found on your Telnyx account.")

    async def run(db):
        name = (await db.execute(text("SELECT name FROM organizations WHERE id = :i"), {"i": org_id})).scalar() or ""
        warning = ""
        setup = await TP.ensure_setup(db, name)
        if TP.account_mode() == "billing_group" and setup.billing_group_id and found.get("billing_group_id") != setup.billing_group_id:
            try:
                await TelnyxClient(platform_key()).update_phone_number(str(found.get("id")), billing_group_id=setup.billing_group_id)
            except TelnyxError as err:
                warning = f"Added, but Telnyx did not move it to the company's billing group: {err}"
        if (TP.account_mode() == "billing_group" and setup.messaging_profile_id
                and found.get("messaging_profile_id") != setup.messaging_profile_id):
            try:  # so WhatsApp and its verification text reach us
                await TelnyxClient(platform_key()).set_messaging_profile(str(found.get("id")), setup.messaging_profile_id)
            except TelnyxError as err:
                warning = warning or f"Added, but Telnyx did not link it for messages (WhatsApp): {err}"
        n = (await db.execute(select(OrgPhoneNumber).where(OrgPhoneNumber.e164 == e164))).scalars().first()
        if n is None:
            has_default = (await db.execute(select(OrgPhoneNumber).where(OrgPhoneNumber.is_default.is_(True)))).scalars().first()
            n = OrgPhoneNumber(id=f"num_{uuid.uuid4().hex[:10]}", e164=e164, label="", provider="telnyx",
                               capabilities=["voice"], is_default=not has_default)
            db.add(n)
        n.provider_ref, n.status = str(found.get("id") or ""), "active"
        await db.commit()
        return {"id": n.id, "e164": e164, "warning": warning}

    return await _in_org(org_id, run)


class WhatsappBody(BaseModel):
    enabled: bool


@router.post("/clients/{org_id}/numbers/{number_id}/whatsapp")
async def set_whatsapp(org_id: str, number_id: str, body: WhatsappBody, request: Request):
    """Switch WhatsApp on for a number once its Meta business signup is complete in Telnyx. Off
    also forgets the signup, so the company has to ask again before it can turn it back on."""
    from app.models.models import OrgPhoneNumber

    _admin_only(request)

    async def run(db):
        n = (await db.execute(select(OrgPhoneNumber).where(OrgPhoneNumber.id == number_id))).scalars().first()
        if not n:
            raise HTTPException(status_code=404, detail="Number not found.")
        caps = [c for c in (n.capabilities or []) if c not in ("whatsapp", "whatsapp_requested", "whatsapp_ready")]
        if body.enabled:
            caps += ["whatsapp", "whatsapp_ready"]
        else:
            from app.services.whatsapp_signup import signup_for

            s = await signup_for(db, n.id)
            if s:
                await db.delete(s)
        n.capabilities = caps
        await db.commit()
        return caps

    caps = await _in_org(org_id, run)
    if body.enabled:
        try:
            from app.core.notify import notify
            from app.core.tenancy import org_scope

            with org_scope(org_id):
                await notify("numbers", "WhatsApp is live on your number", ["You can now reply to WhatsApp messages in the Voice plugin."])
        except Exception:
            pass
    return {"capabilities": caps}


@router.get("/verifications")
async def verification_queue(request: Request):
    _who(request)
    async with AsyncSessionLocal() as db:
        rows = (await db.execute(text(
            "SELECT v.id, v.org_id, o.name, v.status, v.reason, v.entity_type, v.requirement_group_id, v.created_at, v.updated_at "
            "FROM verification_submissions v LEFT JOIN organizations o ON o.id = v.org_id ORDER BY v.created_at DESC LIMIT 200"))).all()
        wa = (await db.execute(text(
            "SELECT n.id, n.org_id, o.name, n.e164, s.status, s.telnyx_status, s.error, s.created_at "
            "FROM org_phone_numbers n LEFT JOIN organizations o ON o.id = n.org_id "
            "LEFT JOIN whatsapp_signups s ON s.number_id = n.id "
            "WHERE n.capabilities::text LIKE '%whatsapp_requested%'"))).all()
    from app.services.whatsapp_signup import automatic
    return {
        "verifications": [{"id": r[0], "orgId": r[1], "orgName": r[2], "status": r[3], "reason": r[4], "entityType": r[5],
                           "groupId": r[6], "at": r[7].isoformat() if r[7] else None,
                           "waitingHours": round((datetime.utcnow() - r[7]).total_seconds() / 3600) if r[7] else None} for r in rows],
        "whatsappRequests": [{"numberId": r[0], "orgId": r[1], "orgName": r[2], "e164": r[3], "signupStatus": r[4] or "",
                              "telnyxStatus": r[5] or "", "error": r[6] or "",
                              "since": r[7].isoformat() if r[7] else None} for r in wa],
        "whatsappAutomatic": await automatic(),
    }


# ── Plans and rate card ─────────────────────────────────────────────────────
class PlanBody(BaseModel):
    wallet: str
    kind: str = "plan"
    name: str
    description: str = ""
    priceUsdCents: int
    credits: int
    features: list = []
    active: bool = True
    sort: int = 0
    rules: Optional[Dict[str, Any]] = None  # included providers and fair-use cost cap (services/plan_rules.py); None keeps what it has
    override: bool = False  # save although the margin guard says an activity would sell below the floor
    reason: str = ""  # why, when overriding (kept in the audit log)


async def _margin_gate(db, who: Dict[str, Any], *, rates: Optional[Dict[str, Any]] = None, plans: Optional[list] = None,
                       override: bool = False, reason: str = "", what: str = "") -> None:
    """Refuses a change that would sell an activity below the margin floor (services/margin_guard.py), unless staff override it with a
    reason, which is audited."""
    from app.services import audit, margin_guard as MG

    bad = await MG.problems(db, rates=rates, plans=plans)
    if not bad:
        return
    floor = (await MG.settings(db))["floor_pct"]
    listing = [{"item": r["item"], "label": r["label"], "marginPct": r["marginPct"], "credits": r["credits"],
                "creditsNeeded": MG.needed_credits(r, floor)} for r in bad]
    if not override:
        raise HTTPException(status_code=409, detail={"code": "margin_floor", "floorPct": floor, "items": listing,
                                                     "message": f"This would sell {len(bad)} activit{'y' if len(bad) == 1 else 'ies'} below the {floor}% margin floor: "
                                                                + ", ".join(f"{r['label']} ({r['marginPct']}%)" for r in listing[:5]) + "."})
    if len((reason or "").strip()) < 5:
        raise HTTPException(status_code=400, detail="Say why you are saving below the margin floor.")
    name = who.get("email") or who.get("name") or "staff"
    await audit.record(db, "margin.override", target=what, detail={"reason": reason.strip()[:300], "items": listing}, actor_id=str(who.get("id") or name),
                       actor_name=name)


def _plans_with(current: list, body: "PlanBody", plan_id: str = "") -> list:
    """The plans on sale if this change were saved, in the shape the margin guard reads."""
    mine = {"id": plan_id or "new", "wallet": body.wallet, "kind": body.kind, "name": body.name, "price_cents": body.priceUsdCents,
            "currency": next((p["currency"] for p in current if p["id"] == plan_id), "usd"),  # a plan made here is priced in USD cents (the model default)
            "credits": body.credits, "active": body.active}
    return [p for p in current if p["id"] != plan_id] + [mine]


def _check_plan(body: PlanBody) -> None:
    from app.services import credits as K

    if body.wallet not in K.WALLETS or body.kind not in ("plan", "topup"):
        raise HTTPException(status_code=400, detail="Pick an app and plan or top-up.")
    if body.priceUsdCents < 50 or body.credits <= 0 or not body.name.strip():
        raise HTTPException(status_code=400, detail="Name, a price of at least $0.50 and credits are required.")


@router.get("/billing-events")
async def billing_events(request: Request, org_id: str = "", limit: int = 100):
    """What happened to plans, newest first: started, renewed, cancelled (and why), ended. One company, or all."""
    from app.models.models import BillingEvent

    _who(request)
    async with AsyncSessionLocal() as db:
        q = select(BillingEvent).order_by(BillingEvent.at.desc()).limit(max(1, min(limit, 500)))
        if org_id:
            q = q.where(BillingEvent.org_id == org_id)
        from app.services.billing_events import REASON_LABEL

        return [{"id": e.id, "org_id": e.org_id, "org": e.org_name, "wallet": e.wallet, "plan": e.plan_name, "kind": e.kind,
                 "reason": e.reason, "reasonLabel": REASON_LABEL.get(e.reason, ""), "note": e.note, "by": e.by,
                 "at": e.at.isoformat() if e.at else None} for e in (await db.execute(q)).scalars().all()]


class ReportBody(BaseModel):
    year: int
    month: int


@router.post("/billing-report/send")
async def send_billing_report(body: ReportBody, request: Request):
    """Emails a month's plan report to the staff admins now (it also goes by itself from the 1st of every month)."""
    from app.services.billing_events import send_month_report

    _admin_only(request)
    if not (2020 <= body.year <= 2100 and 1 <= body.month <= 12):
        raise HTTPException(status_code=400, detail="Pick a real month.")
    return {"sent": await send_month_report(body.year, body.month)}


@router.get("/plans")
async def list_plans(request: Request):
    from app.services import billing as B

    _who(request)
    async with AsyncSessionLocal() as db:
        return [B.plan_json(p) for p in await B.plans(db, active_only=False)]


@router.post("/plans")
async def create_plan(body: PlanBody, request: Request):
    from app.models.models import BillingPlan
    from app.services import billing as B

    from app.services import margin_guard as MG
    from app.services.plan_rules import clean_rules, invalidate

    who = _admin_only(request)
    _check_plan(body)
    async with AsyncSessionLocal() as db:
        await _margin_gate(db, who, plans=_plans_with(await MG._plans(db), body), override=body.override, reason=body.reason, what=f"plan:{body.name}")
        p = BillingPlan(id=f"plan_{uuid.uuid4().hex[:10]}", wallet=body.wallet, kind=body.kind, name=body.name.strip()[:80],
                        description=body.description[:300], price_usd_cents=body.priceUsdCents, credits=body.credits,
                        features=body.features[:12], active=body.active, sort=body.sort, rules=clean_rules(body.rules))
        invalidate()
        db.add(p)
        await db.commit()
        return B.plan_json(p)


@router.put("/plans/{plan_id}")
async def update_plan(plan_id: str, body: PlanBody, request: Request):
    from app.models.models import BillingPlan
    from app.services import billing as B

    from app.services import margin_guard as MG
    from app.services.plan_rules import clean_rules, invalidate

    who = _admin_only(request)
    _check_plan(body)
    async with AsyncSessionLocal() as db:
        p = (await db.execute(select(BillingPlan).where(BillingPlan.id == plan_id))).scalars().first()
        if not p:
            raise HTTPException(status_code=404, detail="Plan not found.")
        if (p.price_usd_cents, p.credits, bool(p.active), p.wallet) != (body.priceUsdCents, body.credits, body.active, body.wallet):
            await _margin_gate(db, who, plans=_plans_with(await MG._plans(db), body, plan_id), override=body.override, reason=body.reason,
                               what=f"plan:{plan_id}")
        if body.rules is not None:
            p.rules = clean_rules(body.rules)
        invalidate()
        if (p.price_usd_cents != body.priceUsdCents or p.kind != body.kind) and p.stripe_price_id:
            p.stripe_price_id = ""  # needs a new Stripe price; current subscribers keep theirs
        p.wallet, p.kind, p.name, p.description = body.wallet, body.kind, body.name.strip()[:80], body.description[:300]
        p.price_usd_cents, p.credits, p.features, p.active, p.sort = body.priceUsdCents, body.credits, body.features[:12], body.active, body.sort
        await db.commit()
        return B.plan_json(p)


@router.get("/stripe-prices")
async def stripe_prices(request: Request):
    """Prices made in the Stripe Dashboard that are not on sale here yet. Opening this also
    refreshes the names and descriptions of the ones on sale from Stripe."""
    from app.services import billing as B

    _who(request)
    async with AsyncSessionLocal() as db:
        try:
            prices = await B.unlinked_prices(db)
        except B.StripeError as err:
            raise HTTPException(status_code=502, detail=str(err))
        await db.commit()
        return prices


class StripePriceBody(BaseModel):
    priceId: str = Field(pattern=r"^price_\w+$")
    wallet: str
    credits: int


@router.post("/plans/from-stripe")
async def plan_from_stripe(body: StripePriceBody, request: Request):
    """Put a price that already exists in Stripe on sale: staff say which app it is for and how
    many credits it gives; name, amount, currency and monthly/one-off come from Stripe."""
    from app.models.models import BillingPlan
    from app.services import billing as B
    from app.services import credits as K

    _admin_only(request)
    if body.wallet not in K.WALLETS or body.credits <= 0:
        raise HTTPException(status_code=400, detail="Pick an app and how many credits it gives.")
    async with AsyncSessionLocal() as db:
        if (await db.execute(select(BillingPlan).where(BillingPlan.stripe_price_id == body.priceId))).scalars().first():
            raise HTTPException(status_code=400, detail="That price is already on sale.")
        try:
            p = await B.plan_from_price(body.priceId, body.wallet, body.credits)
        except ValueError as err:
            raise HTTPException(status_code=400, detail=str(err))
        except B.StripeError as err:
            raise HTTPException(status_code=502, detail=str(err))
        db.add(p)
        await db.commit()
        return B.plan_json(p)


@router.get("/telnyx-costs")
async def telnyx_costs(request: Request, month: str = ""):
    """Per organisation on our Telnyx account: Telnyx's cost for its billing group this month,
    the minutes we billed, what it paid us, and the margin."""
    import re

    from app.services import telnyx_usage
    from app.services.telnyx_client import TelnyxError, platform_key

    _who(request)
    month = month or datetime.utcnow().strftime("%Y-%m")
    if not re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", month):
        raise HTTPException(status_code=400, detail="Pick a month like 2026-09.")
    if not platform_key():
        raise HTTPException(status_code=503, detail="Telnyx is not connected on the platform yet.")
    try:
        return await telnyx_usage.margin_report(month)
    except TelnyxError as err:
        raise HTTPException(status_code=502, detail=str(err))


@router.get("/voice-reconciliation")
async def voice_reconciliation(request: Request, month: str = ""):
    """The saved monthly check of minutes charged against minutes Telnyx billed (None: not run)."""
    import re

    from app.services import telnyx_usage

    _who(request)
    month = month or telnyx_usage.previous_month()
    if not re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", month):
        raise HTTPException(status_code=400, detail="Pick a month like 2026-09.")
    async with AsyncSessionLocal() as db:
        return {"month": month, "result": await telnyx_usage.saved_reconciliation(db, month)}


@router.post("/voice-reconciliation/run")
async def run_voice_reconciliation(request: Request, month: str = ""):
    """Check a month now (again), keep the result and alert staff about gaps."""
    import re

    from app.services import telnyx_usage
    from app.services.telnyx_client import TelnyxError, platform_key

    _admin_only(request)
    month = month or telnyx_usage.previous_month()
    if not re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", month):
        raise HTTPException(status_code=400, detail="Pick a month like 2026-09.")
    if not platform_key():
        raise HTTPException(status_code=503, detail="Telnyx is not connected on the platform yet.")
    try:
        return {"month": month, "result": await telnyx_usage.reconcile(month)}
    except TelnyxError as err:
        raise HTTPException(status_code=502, detail=str(err))


@router.post("/plans/{plan_id}/sync-stripe")
async def sync_plan(plan_id: str, request: Request):
    from app.models.models import BillingPlan
    from app.services import billing as B

    _admin_only(request)
    async with AsyncSessionLocal() as db:
        p = (await db.execute(select(BillingPlan).where(BillingPlan.id == plan_id))).scalars().first()
        if not p:
            raise HTTPException(status_code=404, detail="Plan not found.")
        try:
            await B.sync_plan_to_stripe(p)
        except B.StripeError as err:
            raise HTTPException(status_code=502, detail=str(err))
        await db.commit()
        return B.plan_json(p)


@router.get("/rates")
async def get_rates(request: Request):
    from app.services import credits as K

    _who(request)
    async with AsyncSessionLocal() as db:
        return await K.rates(db)


class RatesBody(BaseModel):
    rates: Dict[str, float]  # kept to hundredths (a contact email check is 2.5, the own-model fee 0.3)
    override: bool = False  # save although the margin guard says an activity would sell below the floor
    reason: str = ""


@router.put("/rates")
async def put_rates(body: RatesBody, request: Request):
    from app.services import credits as K

    who = _admin_only(request)
    unknown = [k for k in body.rates if k not in K.DEFAULT_RATES]
    if unknown:
        raise HTTPException(status_code=400, detail=f"Not an activity we price: {', '.join(unknown)}.")
    if any(v < 0 or v > 100000 for v in body.rates.values()):
        raise HTTPException(status_code=400, detail="A price must be between 0 and 100,000 credits.")
    async with AsyncSessionLocal() as db:
        await _margin_gate(db, who, rates=body.rates, override=body.override, reason=body.reason, what="rate card")
        out = await K.set_rates(db, body.rates, by=str(who.get("email") or who.get("id") or "staff"))
        await db.commit()
        return out


@router.get("/margins")
async def get_margins(request: Request):
    """Every activity's margin at the cheapest credit on sale, against its worst-case cost (services/margin_guard.py), worst first."""
    from app.services import margin_guard as MG

    _who(request)
    async with AsyncSessionLocal() as db:
        return await MG.table(db)


class MarginSettingsBody(BaseModel):
    floorPct: Optional[float] = None
    pricesIncludeVat: Optional[bool] = None
    stripePct: Optional[float] = None
    stripeFixedPence: Optional[float] = None


@router.put("/margin-settings")
async def put_margin_settings(body: MarginSettingsBody, request: Request):
    from app.services import margin_guard as MG

    _admin_only(request)
    patch = {k: v for k, v in {"floor_pct": body.floorPct, "prices_include_vat": body.pricesIncludeVat, "stripe_pct": body.stripePct,
                               "stripe_fixed_pence": body.stripeFixedPence}.items() if v is not None}
    async with AsyncSessionLocal() as db:
        out = await MG.set_settings(db, patch)
        await db.commit()
        return out


# ── Platform keys (provider keys every company runs on) ─────────────────────
async def _as_platform(fn, *args):
    """Run a Connections handler inside the platform record, where Outreach's keys live."""
    from app.core.auth_middleware import platform_org
    from app.core.tenancy import org_scope

    with org_scope(platform_org()):
        async with AsyncSessionLocal() as db:
            return await fn(*args, db)


@router.get("/social-oauth-apps")
async def list_social_oauth_apps(request: Request):
    """The one shared developer-app registration per social network (Client ID/Secret/Config
    ID) that every organisation's "Connect LinkedIn/Facebook/..." button relies on -- staff
    only. Secrets are never returned, only a hint and whether one is saved."""
    from app.services.social_oauth import APP_PLATFORMS, default_redirect_uri, get_oauth_app, public_app_dict

    _who(request)
    async with AsyncSessionLocal() as db:
        apps = [public_app_dict(await get_oauth_app(db, plat)) for plat in APP_PLATFORMS]
    return {"apps": apps, "platforms": list(APP_PLATFORMS),
            "defaultCallback": {p: default_redirect_uri(p) for p in APP_PLATFORMS if p != "telegram"}}


class SocialOAuthAppBody(BaseModel):
    clientId: str = ""
    clientSecret: str = ""
    configId: str = ""
    redirectUri: str = ""


@router.put("/social-oauth-apps/{platform}")
async def put_social_oauth_app(platform: str, body: SocialOAuthAppBody, request: Request):
    from app.services.social_oauth import APP_PLATFORMS, normalize_platform, public_app_dict, save_oauth_app

    _admin_only(request)
    plat = normalize_platform(platform)
    if plat not in APP_PLATFORMS:
        raise HTTPException(status_code=400, detail="Unsupported platform.")
    if plat == "telegram":
        from app.services import social_telegram

        try:
            me = await social_telegram.call(body.clientSecret.strip(), "getMe")
        except social_telegram.TelegramError as e:
            raise HTTPException(status_code=400, detail=f"Telegram did not accept this bot token. {e}")
        body.clientId = me.get("username") or body.clientId
    async with AsyncSessionLocal() as db:
        app_row = await save_oauth_app(db, plat, body.clientId, body.clientSecret, body.redirectUri, config_id=body.configId)
    return {"app": public_app_dict(app_row)}


@router.get("/meeting-apps")
async def list_meeting_apps(request: Request):
    """The Google / Microsoft / Zoom developer apps behind every organisation's meeting-room
    "Connect" button -- staff only. Secrets are never returned."""
    from app.services import meeting_rooms

    _who(request)
    await meeting_rooms.load_creds()
    return meeting_rooms.apps_view()


class MeetingAppBody(BaseModel):
    clientId: str = ""
    clientSecret: str = ""


@router.put("/meeting-apps/{provider}")
async def put_meeting_app(provider: str, body: MeetingAppBody, request: Request):
    from app.services import meeting_rooms

    _admin_only(request)
    if provider not in meeting_rooms.PROVIDERS:
        raise HTTPException(status_code=400, detail="Unsupported provider.")
    if not body.clientId.strip():
        raise HTTPException(status_code=400, detail="Client ID is required.")
    await meeting_rooms.save_app(provider, body.clientId, body.clientSecret)
    return meeting_rooms.apps_view()


@router.get("/assistant-feedback")
async def assistant_feedback_report(request: Request, days: int = 30):
    """Thumbs on assistant answers for the last `days`: ratings per assistant, why answers went wrong, and the latest ones (no organisation or
    person is named) -- staff only."""
    from app.database import AsyncSessionLocal
    from app.services import assistant_feedback as AF

    _who(request)
    async with AsyncSessionLocal() as db:
        return await AF.report(db, days)


class FeedbackStatusBody(BaseModel):
    status: str = "fixed"


@router.put("/assistant-feedback/{feedback_id}")
async def assistant_feedback_status(feedback_id: str, body: FeedbackStatusBody, request: Request):
    from app.database import AsyncSessionLocal
    from app.services import assistant_feedback as AF

    _admin_only(request)
    async with AsyncSessionLocal() as db:
        if not await AF.set_status(db, feedback_id, body.status):
            raise HTTPException(status_code=404, detail="Not found.")
    return {"ok": True}


@router.get("/social-connections")
async def social_connections(request: Request):
    """Every organisation's connected social accounts and how long each login lasts, worst first --
    staff only. Accounts that cannot renew themselves (state expiring/expired) need the customer to
    reconnect; staff are emailed about those once the daily pass finds them. No tokens are returned."""
    from app.core.tenancy import system_scope
    from app.services.social_tokens import connection_report

    _who(request)
    with system_scope():
        async with AsyncSessionLocal() as db:
            return {"connections": await connection_report(db)}


@router.get("/apollo")
async def apollo_overview(request: Request, days: int = 30, purpose: str = "", key: str = "", limit: int = 10, offset: int = 0):
    """Apollo keys (never the keys themselves), what each has been used for lately, and the newest calls:
    when Apollo was hit, for which company or person, on which key, and how it went."""
    from datetime import timedelta

    from sqlalchemy import func

    from app.models.models import ApolloCall
    from app.services import apollo_pool as AP

    _who(request)
    since = datetime.utcnow() - timedelta(days=min(max(days, 1), 365))
    async with AsyncSessionLocal() as db:
        stats = {(r[0], r[1]): r[2] for r in (await db.execute(
            select(ApolloCall.key_id, ApolloCall.outcome, func.count()).where(ApolloCall.at >= since).group_by(ApolloCall.key_id, ApolloCall.outcome))).all()}
        last = {r[0]: (r[1], r[2]) for r in (await db.execute(
            select(ApolloCall.key_id, func.max(ApolloCall.at), func.max(ApolloCall.status)).group_by(ApolloCall.key_id))).all()}
        limit = min(max(limit, 1), 100)
        q = select(ApolloCall).where(ApolloCall.at >= since).order_by(ApolloCall.at.desc())
        count_q = select(func.count()).select_from(ApolloCall).where(ApolloCall.at >= since)
        if purpose:
            q, count_q = q.where(ApolloCall.purpose == purpose), count_q.where(ApolloCall.purpose == purpose)
        if key:
            q, count_q = q.where(ApolloCall.key_id == key), count_q.where(ApolloCall.key_id == key)
        total = (await db.execute(count_q)).scalar() or 0
        calls = (await db.execute(q.limit(limit).offset(max(offset, 0)))).scalars().all()
        by_purpose = {r[0]: r[1] for r in (await db.execute(
            select(ApolloCall.purpose, func.count()).where(ApolloCall.at >= since).group_by(ApolloCall.purpose))).all()}
        orgs = {o.id: o.name for o in (await db.execute(text("SELECT id, name FROM organizations"))).all()} if calls else {}
        people = {o.id: o.name or o.username for o in (await db.execute(text("SELECT id, name, username FROM operators WHERE id = ANY(:ids)"),
                                                                        {"ids": list({c.actor for c in calls if c.actor})})).all()} if calls else {}

    pool = await AP.keys()
    rows = []
    for kid, label, secret in pool:
        counts = {o: n for (k, o), n in stats.items() if k == kid}
        rows.append({"id": kid, "label": label, "tail": secret[-4:], "main": kid == "main", "coolingSeconds": AP.cooling_for(kid),
                     "calls": sum(counts.values()), "found": counts.get("found", 0), "none": counts.get("none", 0),
                     "exhausted": counts.get("key_exhausted", 0) + counts.get("rate_limited", 0) + counts.get("refused", 0),
                     "lastUsed": (last[kid][0].isoformat() + "Z") if kid in last and last[kid][0] else None})
    return {
        "keys": rows, "days": days, "byPurpose": by_purpose, "total": total, "limit": limit, "offset": max(offset, 0),
        "calls": [{"at": c.at.isoformat() + "Z", "key": c.key_label, "tail": c.key_tail, "purpose": c.purpose, "lookedFor": c.looked_for,
                   "org": orgs.get(c.for_org) or c.for_org, "user": people.get(c.actor) or ("" if c.actor else "System"),
                   "where": AP.route_label(c.route), "route": c.route, "status": c.status, "outcome": c.outcome,
                   # Apollo's docs: 1 credit per matched company or found email. A name search may also cost 1 per page (one source says so, unconfirmed), counted so spend is never under-reported.
                   "credits": 1 if (c.outcome == "found" and c.purpose in ("company_by_website", "email_lookup")) or (c.status == 200 and c.purpose == "company_by_name") else 0} for c in calls],
    }


@router.post("/apollo/keys")
async def apollo_add_key(body: Dict[str, Any], request: Request):
    """Add a backup Apollo key. It is used when the keys before it are out of credits, rate limited or refused."""
    from app.models.models import AppSetting
    from app.services import apollo_pool as AP
    from app.services.secret_box import is_masked, open_secret, seal_secret

    _admin_only(request)
    secret = str(body.get("key") or "").strip()
    label = str(body.get("label") or "").strip()[:60]
    if not secret or is_masked(secret) or len(secret) < 12:
        raise HTTPException(status_code=400, detail="Paste the full Apollo API key.")
    async with AsyncSessionLocal() as db:
        row = await db.get(AppSetting, AP.BACKUPS_DOC)
        items = list((row.data or {}).get("keys") or []) if row else []
        if len(items) >= 10:
            raise HTTPException(status_code=400, detail="That is enough backup keys: remove one first.")
        if any(open_secret(i.get("sealed") or "") == secret for i in items) or secret in [k[2] for k in await AP.keys() if k[0] == "main"]:
            raise HTTPException(status_code=400, detail="That key is already added.")
        has_main = any(k[0] == "main" for k in await AP.keys())
        existing = len(items) + (1 if has_main else 0)
        label = label or ("Apollo key" if existing == 0 else f"Backup {existing}")
        items.append({"id": f"bk_{uuid.uuid4().hex[:10]}", "label": label, "sealed": seal_secret(secret)})
        if row:
            row.data = {"keys": items}
        else:
            db.add(AppSetting(id=AP.BACKUPS_DOC, data={"keys": items}))
        await db.commit()
    return {"ok": True}


@router.delete("/apollo/keys/{key_id}")
async def apollo_remove_key(key_id: str, request: Request):
    from app.models.models import AppSetting
    from app.services import apollo_pool as AP

    _admin_only(request)
    async with AsyncSessionLocal() as db:
        row = await db.get(AppSetting, AP.BACKUPS_DOC)
        items = list((row.data or {}).get("keys") or []) if row else []
        kept = [i for i in items if i.get("id") != key_id]
        if len(kept) == len(items):
            raise HTTPException(status_code=404, detail="Key not found. The main key is changed in Platform Keys.")
        row.data = {"keys": kept}
        await db.commit()
    AP._COOL.pop(key_id, None)
    return {"ok": True}


@router.get("/tavily")
async def tavily_overview(request: Request, days: int = 30, purpose: str = "", key: str = "", limit: int = 10, offset: int = 0):
    """Tavily keys (never the keys themselves), what each has been used for lately, and the searches page by page:
    when Tavily was hit, for which query, on which key, and how it went."""
    from datetime import timedelta

    from sqlalchemy import func

    from app.models.models import TavilyCall
    from app.services import apollo_pool as AP
    from app.services import tavily_pool as TP

    _who(request)
    since = datetime.utcnow() - timedelta(days=min(max(days, 1), 365))
    limit = min(max(limit, 1), 100)
    async with AsyncSessionLocal() as db:
        stats = {(r[0], r[1]): (r[2], r[3]) for r in (await db.execute(
            select(TavilyCall.key_id, TavilyCall.outcome, func.count(), func.coalesce(func.sum(TavilyCall.credits), 0)).where(TavilyCall.at >= since).group_by(TavilyCall.key_id, TavilyCall.outcome))).all()}
        last = {r[0]: r[1] for r in (await db.execute(select(TavilyCall.key_id, func.max(TavilyCall.at)).group_by(TavilyCall.key_id))).all()}
        cond = [TavilyCall.at >= since]
        if purpose:
            cond.append(TavilyCall.purpose == purpose)
        if key:
            cond.append(TavilyCall.key_id == key)
        total = (await db.execute(select(func.count()).select_from(TavilyCall).where(*cond))).scalar() or 0
        calls = (await db.execute(select(TavilyCall).where(*cond).order_by(TavilyCall.at.desc()).limit(limit).offset(max(offset, 0)))).scalars().all()
        by_purpose = {r[0]: r[1] for r in (await db.execute(
            select(TavilyCall.purpose, func.count()).where(TavilyCall.at >= since).group_by(TavilyCall.purpose))).all()}
        orgs = {o.id: o.name for o in (await db.execute(text("SELECT id, name FROM organizations"))).all()} if calls else {}
        people = {o.id: o.name or o.username for o in (await db.execute(text("SELECT id, name, username FROM operators WHERE id = ANY(:ids)"),
                                                                        {"ids": list({c.actor for c in calls if c.actor})})).all()} if calls else {}

    rows = []
    for kid, label, secret in await TP.keys():
        counts = {o: v for (k, o), v in stats.items() if k == kid}
        rows.append({"id": kid, "label": label, "tail": secret[-4:], "main": kid == "main", "coolingSeconds": TP.cooling_for(kid),
                     "calls": sum(v[0] for v in counts.values()), "found": counts.get("found", (0, 0))[0], "none": counts.get("none", (0, 0))[0],
                     "exhausted": sum(counts.get(o, (0, 0))[0] for o in ("key_exhausted", "rate_limited", "refused")),
                     "credits": sum(v[1] for v in counts.values()),
                     "lastUsed": (last[kid].isoformat() + "Z") if last.get(kid) else None})
    return {
        "keys": rows, "days": days, "byPurpose": by_purpose, "total": total, "limit": limit, "offset": max(offset, 0),
        "calls": [{"at": c.at.isoformat() + "Z", "key": c.key_label, "tail": c.key_tail, "purpose": c.purpose, "lookedFor": c.looked_for,
                   "org": orgs.get(c.for_org) or c.for_org, "user": people.get(c.actor) or ("" if c.actor else "System"),
                   "where": AP.route_label(c.route), "route": c.route, "status": c.status, "outcome": c.outcome, "credits": c.credits or 0} for c in calls],
    }


@router.post("/tavily/keys")
async def tavily_add_key(body: Dict[str, Any], request: Request):
    """Add a backup Tavily key. It is used when the keys before it are over their limit, rate limited or refused."""
    from app.models.models import AppSetting
    from app.services import tavily_pool as TP
    from app.services.secret_box import is_masked, open_secret, seal_secret

    _admin_only(request)
    secret = str(body.get("key") or "").strip()
    label = str(body.get("label") or "").strip()[:60]
    if not secret or is_masked(secret) or len(secret) < 12:
        raise HTTPException(status_code=400, detail="Paste the full Tavily API key.")
    async with AsyncSessionLocal() as db:
        row = await db.get(AppSetting, TP.BACKUPS_DOC)
        items = list((row.data or {}).get("keys") or []) if row else []
        if len(items) >= 10:
            raise HTTPException(status_code=400, detail="That is enough backup keys: remove one first.")
        pool = await TP.keys()
        if any(open_secret(i.get("sealed") or "") == secret for i in items) or secret in [k[2] for k in pool if k[0] == "main"]:
            raise HTTPException(status_code=400, detail="That key is already added.")
        existing = len(items) + (1 if any(k[0] == "main" for k in pool) else 0)
        label = label or ("Tavily key" if existing == 0 else f"Backup {existing}")
        items.append({"id": f"bk_{uuid.uuid4().hex[:10]}", "label": label, "sealed": seal_secret(secret)})
        if row:
            row.data = {"keys": items}
        else:
            db.add(AppSetting(id=TP.BACKUPS_DOC, data={"keys": items}))
        await db.commit()
    return {"ok": True}


@router.delete("/tavily/keys/{key_id}")
async def tavily_remove_key(key_id: str, request: Request):
    from app.models.models import AppSetting
    from app.services import tavily_pool as TP

    _admin_only(request)
    async with AsyncSessionLocal() as db:
        row = await db.get(AppSetting, TP.BACKUPS_DOC)
        items = list((row.data or {}).get("keys") or []) if row else []
        kept = [i for i in items if i.get("id") != key_id]
        if len(kept) == len(items):
            raise HTTPException(status_code=404, detail="Key not found. The main key is changed in Platform Keys.")
        row.data = {"keys": kept}
        await db.commit()
    TP._COOL.pop(key_id, None)
    return {"ok": True}


@router.get("/registry-feeds")
async def registry_feeds_overview(request: Request, limit: int = 10, offset: int = 0, source: str = ""):
    """The free official registers that keep our companies current: which keys are saved, how each feed is doing, and the changes
    found so far, newest first, ten at a time."""
    from sqlalchemy import func

    from app.models.models import PostcodeLookup, RegistryEvent
    from app.services import registry_feeds as RF

    _who(request)
    limit = min(max(limit, 1), 100)
    state = await RF.get_state()
    async with AsyncSessionLocal() as db:
        cond = [RegistryEvent.source == source] if source else []
        total = (await db.execute(select(func.count()).select_from(RegistryEvent).where(*cond))).scalar() or 0
        events = (await db.execute(select(RegistryEvent).where(*cond).order_by(RegistryEvent.event_date.desc().nullslast()).limit(limit).offset(max(offset, 0)))).scalars().all()
        by_source = {r[0]: r[1] for r in (await db.execute(select(RegistryEvent.source, func.count()).group_by(RegistryEvent.source))).all()}
        postcodes = (await db.execute(select(func.count()).select_from(PostcodeLookup))).scalar() or 0
    labels = {"ch_companies": "Companies House: company changes (live)", "ch_officers": "Companies House: directors joining or leaving (live)",
              "gazette": "The Gazette: insolvency notices (daily)", "fca": "FCA register check (run by staff)", "onspd": "ONS Postcode Directory (file load)",
              "accounts": "Companies House accounts: employee figures (twice a day)", "psc": "Companies House owners (PSC file, run by staff)"}
    feeds = [{"id": k, "label": v, **{a: b for a, b in (state.get(k) or {"status": "not started"}).items() if a != "files"}} for k, v in labels.items()]
    return {"keys": await RF.keys_present(), "feeds": feeds, "total": total, "limit": limit, "offset": max(offset, 0), "bySource": by_source, "postcodes": postcodes,
            "events": [{"at": e.event_date.isoformat() + "Z" if e.event_date else None, "source": e.source, "company": e.company_name, "number": e.company_number,
                        "kind": e.kind, "field": e.field, "old": e.old_value, "new": e.new_value, "link": e.link} for e in events]}


@router.get("/registry-health")
async def registry_health(request: Request):
    """Whether the Companies House live feed is delivering: {keyPresent, lastEventAt, hoursSinceLastEvent, healthy}. Unhealthy after 24 hours of silence."""
    from app.services import registry_health as RH

    _who(request)
    return await RH.registry_feed_health()


@router.post("/registry-feeds/keys")
async def registry_feeds_set_key(body: Dict[str, Any], request: Request):
    """Save the Companies House stream key, or the FCA register key and email. Sealed at rest; never shown again."""
    from app.services import registry_feeds as RF
    from app.services.secret_box import is_masked

    _admin_only(request)
    which = str(body.get("which") or "")
    key = str(body.get("key") or "").strip()
    if which == "ch_stream":
        if not key or is_masked(key) or len(key) < 10:
            raise HTTPException(status_code=400, detail="Paste the full Companies House stream key.")
        await RF.set_key("ch_stream", key)
    elif which == "fca":
        email = str(body.get("email") or "").strip()
        if not key or is_masked(key) or "@" not in email:
            raise HTTPException(status_code=400, detail="Paste the FCA key and the email it was registered with.")
        await RF.set_key("fca_key", key)
        await RF.set_key("fca_email", email)
    else:
        raise HTTPException(status_code=400, detail="Unknown key.")
    return {"ok": True}


@router.put("/registry-feeds/postcode-file")
async def registry_postcode_file(request: Request, name: str = "postcodes.zip", prefix: str = "ALL"):
    """The ONS Postcode Directory as the raw request body (streamed to disk, never held in memory). It is loaded in the background; progress
    shows in the feed list. `prefix` ALL loads every live postcode."""
    import asyncio
    import tempfile

    from app.services import registry_feeds as RF

    _admin_only(request)
    prefix = re.sub(r"[^A-Za-z0-9 ]", "", prefix).upper() or "ALL"
    tmp = tempfile.NamedTemporaryFile(suffix=".upload", delete=False)
    written = 0
    try:
        async for chunk in request.stream():
            written += len(chunk)
            if written > MAX_IMPORT_BYTES:
                raise HTTPException(status_code=413, detail=f"That file is over the {MAX_IMPORT_BYTES >> 30} GB upload limit.")
            tmp.write(chunk)
    except BaseException:
        tmp.close()
        os.unlink(tmp.name)
        raise
    tmp.close()
    if not written:
        os.unlink(tmp.name)
        raise HTTPException(status_code=400, detail="The upload was empty.")

    async def _run():
        try:
            await RF.load_onspd(path=tmp.name, prefix=prefix, url=name)
        except Exception as err:
            await RF.patch_state("onspd", status="error", error=str(err)[:200])

    asyncio.create_task(_run())
    return {"ok": True, "started": "onspd", "bytes": written}


@router.post("/registry-feeds/run")
async def registry_feeds_run(body: Dict[str, Any], request: Request):
    """Start a one-off job in the background: the Gazette now, the FCA check, the postcode file load, accounts files or the owners (PSC) snapshot. Progress shows in the feed list."""
    import asyncio

    from app.services import registry_feeds as RF

    _admin_only(request)
    job = str(body.get("job") or "")

    async def _run():
        try:
            if job == "gazette":
                await RF.pull_gazette(days=min(max(int(body.get("days") or 7), 1), 60))
            elif job == "fca":
                await RF.check_fca(limit=min(max(int(body.get("limit") or 200), 1), 2000))
            elif job == "onspd":
                await RF.load_onspd(str(body.get("url") or ""), prefix=str(body.get("prefix") or "ALL"))
            elif job == "accounts":
                from app.services import accounts_employees

                await accounts_employees.load_from_url(str(body.get("url") or ""))
            elif job == "accounts_all":
                from app.services import accounts_employees

                await accounts_employees.load_new_files()
            elif job == "accounts_coverage":
                from app.services import accounts_employees

                await accounts_employees.refresh_coverage()
            elif job == "psc":
                from app.services import psc_snapshot

                await psc_snapshot.run_job()
        except Exception as err:
            await RF.patch_state("accounts" if job.startswith("accounts") else job, status="error", error=str(err)[:200])

    if job not in ("gazette", "fca", "onspd", "accounts", "accounts_all", "accounts_coverage", "psc"):
        raise HTTPException(status_code=400, detail="Unknown job.")
    if job == "onspd" and not str(body.get("url") or "").startswith("http"):
        raise HTTPException(status_code=400, detail="Paste the download link of the ONS Postcode Directory zip.")
    if job == "accounts" and not str(body.get("url") or "").startswith("http"):
        raise HTTPException(status_code=400, detail="Paste the download link of a Companies House accounts zip (Free Accounts Data Product).")
    asyncio.create_task(_run())
    return {"ok": True, "started": job}


@router.get("/platform-keys")
async def platform_keys(request: Request):
    """Provider groups with masked keys (never the keys themselves) and the Telnyx assistant."""
    from app.api import connections as C

    _who(request)
    from app.core.tenancy import SHARED_PROVIDER_GROUPS

    groups = await _as_platform(C.list_connections)
    have = {g["group"] for g in groups}
    groups += [{"group": g, "desc": "", "items": []} for g in SHARED_PROVIDER_GROUPS
               if g not in have and g != "Telnyx AI Assistant"]
    # Email Finder: the providers the waterfall knows, in its order, so staff see what to fill.
    from app.services.enrichment_waterfall import LABELS, PROVIDERS

    for g in groups:
        if g["group"] == "Email Finder":
            g["desc"] = g.get("desc") or "Finds work emails. Tried top to bottom; only providers with a key are used."
            saved = {re.sub(r"[^a-z]", "", (it.get("name") or "").lower()) for it in g["items"]}
            g["items"] += [{"id": f"new:{p}", "name": LABELS[p], "status": "not_set"}
                           for p in PROVIDERS if not any(p in n for n in saved)]
        if g["group"] == "Business Discovery" and not any("tavily" in (it.get("name") or "").lower() for it in g["items"]):
            g["items"].append({"id": "new:tavily", "name": "Tavily", "status": "not_set"})
    assistant = await _as_platform(C.get_telnyx_assistant_settings)
    voice_stack = await _voice_stack_status()
    return {"groups": groups, "assistant": assistant, "voiceStack": voice_stack}


async def _voice_stack_status() -> Dict[str, Any]:
    """What the Voice plugin's Telnyx setup is actually doing right now, read live from the
    running config -- not a description someone has to remember to update by hand. Shows up as
    a status panel on the Voice tab of Platform Keys."""
    from app.core.tenancy import system_scope
    from app.models.models import OrgTelnyx, VoiceAssistant
    from app.services import voice_assistants as VA
    from app.services import telnyx_provisioning as TP
    from sqlalchemy import func

    with system_scope():
        async with AsyncSessionLocal() as db:
            assistants_created = (await db.execute(
                select(func.count()).select_from(VoiceAssistant).where(VoiceAssistant.telnyx_assistant_id.isnot(None))
            )).scalar() or 0
            orgs_provisioned = (await db.execute(
                select(func.count()).select_from(OrgTelnyx).where(OrgTelnyx.status == "ready")
            )).scalar() or 0
            orgs_on_managed_account = (await db.execute(
                select(func.count()).select_from(OrgTelnyx).where(OrgTelnyx.mode == "managed_account")
            )).scalar() or 0
    return {
        "managedAssistants": VA.enabled(),
        "accountMode": TP.account_mode(),
        "platformReady": TP.platform_ready(),
        "assistantsCreated": int(assistants_created),
        "orgsProvisioned": int(orgs_provisioned),
        "orgsOnManagedAccount": int(orgs_on_managed_account),
    }


@router.post("/platform-keys/save")
async def platform_keys_save(body: Dict[str, Any], request: Request):
    from app.api import connections as C

    _admin_only(request)
    # Every connection here is brought by the admin -- provider, model, key, URL -- nothing is
    # guessed, so testing must always hit exactly the URL given. Telnyx is Aivhub's own managed
    # stack, not a bring-your-own connection, so it alone is exempt from needing a URL.
    is_telnyx = "telnyx" in str(body.get("provider") or "").lower()
    if not is_telnyx and not (body.get("base_url") or body.get("baseUrl")):
        raise HTTPException(status_code=400, detail="Base URL is required.")
    body = {**body, "always_custom": True}
    try:
        req = C.TestKeyRequest(**body)
    except Exception:
        raise HTTPException(status_code=400, detail="Check the provider and key.")
    out = await _as_platform(C.test_and_save_connection, req)
    from app.services.telnyx_client import refresh_saved_key

    await refresh_saved_key()
    return out


@router.post("/platform-keys/clear")
async def platform_keys_clear(body: Dict[str, Any], request: Request):
    from app.api import connections as C

    _admin_only(request)
    try:
        req = C.ClearKeyRequest(**body)
    except Exception:
        raise HTTPException(status_code=400, detail="Say which key to remove.")
    out = await _as_platform(C.clear_connection_key, req)
    from app.services.telnyx_client import refresh_saved_key

    await refresh_saved_key()
    return out


# ── TPS/CTPS screening key (Provero) ───────────────────────────────────────
@router.get("/tps-screening")
async def tps_screening_status(request: Request):
    """Whether the screening key is saved (never the key itself), the last test or failure, and this month's checks."""
    from datetime import datetime as _dt

    from app.services import provero as PV
    from app.services.credits import _get_doc

    _who(request)
    async with AsyncSessionLocal() as db:
        doc = await _get_doc(db, PV.SETTING)
        calls = (await _get_doc(db, f"vendor_calls:{_dt.utcnow().strftime('%Y-%m')}")).get("provero_tps", 0)
    key = PV.open_blob(doc.get("key", ""))
    return {"configured": bool(key), "tail": key[-4:] if key else "", "provider": "Provero", "savedAt": doc.get("saved_at", ""),
            "lastTest": doc.get("last_test") or None, "lastError": doc.get("last_error", ""), "lastErrorAt": doc.get("last_error_at", ""),
            "checksThisMonth": int(calls or 0), "priceNote": "About 0.4p a check at low volume, less at volume. Prepaid on the vendor's site."}


@router.post("/tps-screening/save")
async def tps_screening_save(body: Dict[str, Any], request: Request):
    from app.services import provero as PV

    _admin_only(request)
    key = str(body.get("api_key") or "").strip()
    if len(key) < 10 or " " in key:
        raise HTTPException(status_code=400, detail="Paste the API key in full, with no spaces.")
    async with AsyncSessionLocal() as db:
        await PV.save_key(db, key)
        await db.commit()
    return await tps_screening_status(request)


@router.post("/tps-screening/test")
async def tps_screening_test(request: Request):
    """One real check of a number reserved for drama use (it costs one check). Saves the answer for the status panel."""
    from datetime import datetime as _dt

    from app.services import provero as PV

    _admin_only(request)
    key = await PV.get_key()
    if not key:
        raise HTTPException(status_code=400, detail="Save the API key first.")
    result = await PV.test_key(key)
    async with AsyncSessionLocal() as db:
        await PV.note(db, last_test={"ok": result["ok"], "message": result["message"], "at": _dt.utcnow().isoformat() + "Z"},
                      last_error="" if result["ok"] else ("key" if "refused" in result["message"] else "balance" if "balance" in result["message"] else ""))
        await db.commit()
    return result


@router.post("/tps-screening/clear")
async def tps_screening_clear(request: Request):
    from app.services import provero as PV

    _admin_only(request)
    async with AsyncSessionLocal() as db:
        await PV.clear_key(db)
        await db.commit()
    return await tps_screening_status(request)


class CopyKeyBody(BaseModel):
    from_group: str
    to_group: str
    provider_name: str


@router.post("/platform-keys/copy")
async def platform_keys_copy(body: CopyKeyBody, request: Request):
    """Explicit, one-click opt-in: duplicate an already-saved key from one plugin's group into
    another plugin's group, when the admin asks for it -- never automatic. The real secret never
    passes through the browser; it's copied directly between rows on the server."""
    from app.models.models import Connection
    from app.core.auth_middleware import platform_org
    from app.core.tenancy import org_scope

    _admin_only(request)
    if body.from_group == body.to_group:
        raise HTTPException(status_code=400, detail="Pick a different plugin to copy from.")
    with org_scope(platform_org()):
        async with AsyncSessionLocal() as db:
            src = (await db.execute(select(Connection).where(
                Connection.group_name == body.from_group, Connection.name == body.provider_name
            ))).scalars().first()
            if not src or not src.config:
                raise HTTPException(status_code=404, detail=f"No saved {body.provider_name} key found to copy.")
            dest = (await db.execute(select(Connection).where(
                Connection.group_name == body.to_group, Connection.name == body.provider_name
            ))).scalars().first()
            if dest:
                dest.config = dict(src.config)
                dest.status = src.status
                dest.api_key_masked = src.api_key_masked
            else:
                db.add(Connection(id=f"{body.to_group}_{body.provider_name}_{uuid.uuid4().hex[:8]}",
                                  group_name=body.to_group, name=body.provider_name,
                                  status=src.status, api_key_masked=src.api_key_masked,
                                  config=dict(src.config)))
            await db.commit()
    return {"ok": True}


@router.post("/platform-keys/assistant")
async def platform_keys_assistant(body: Dict[str, Any], request: Request):
    from app.api import connections as C

    _admin_only(request)
    try:
        req = C.TelnyxAssistantSettingsRequest(**body)
    except Exception:
        raise HTTPException(status_code=400, detail="Check the assistant ID and public key.")
    return await _as_platform(C.save_telnyx_assistant_settings, req)


# ── Company logos (background job: start, pause, stop; resumes where it left off) ──
@router.get("/logos")
async def logos_status(request: Request):
    from app.core.tenancy import system_scope
    from app.services import logo_job as LJ

    _who(request)
    with system_scope():
        async with AsyncSessionLocal() as db:
            return await LJ.stats(db)


@router.post("/logos")
async def logos_control(body: Dict[str, Any], request: Request):
    """{state: running | paused | stopped, rate: sites a second, night_only: bool, restart_seed: bool}. Only what is sent changes."""
    from app.core.tenancy import system_scope
    from app.services import logo_job as LJ

    _admin_only(request)
    changes = {k: body[k] for k in ("state", "rate", "night_only") if k in (body or {})}
    with system_scope():
        async with AsyncSessionLocal() as db:
            try:
                if (body or {}).get("restart_seed"):
                    await LJ.reset_seed(db)
                await LJ.set_control(db, **changes)
            except (ValueError, TypeError) as err:
                raise HTTPException(status_code=400, detail=str(err))
            await db.commit()
            return await LJ.stats(db)


@router.get("/logos/blocked")
async def logos_blocked(request: Request):
    from app.core.tenancy import system_scope
    from app.services import logo_job as LJ

    _who(request)
    with system_scope():
        async with AsyncSessionLocal() as db:
            return {"blocked": await LJ.blocked_list(db)}


@router.delete("/logos/blocked/{host}")
async def logos_unblock(host: str, request: Request):
    from app.core.tenancy import system_scope
    from app.services import logo_job as LJ

    _admin_only(request)
    with system_scope():
        async with AsyncSessionLocal() as db:
            if not await LJ.unblock(db, host):
                raise HTTPException(status_code=404, detail="That website is not blocked.")
            await db.commit()
            return {"ok": True}


# ── Platform mailbox (system email + warmup partner) ────────────────────────
@router.get("/platform-mailbox")
async def get_platform_mailbox(request: Request):
    from app.core.tenancy import system_scope
    from app.services import platform_mailbox as PM
    from app.services.mail_transport import PRESETS

    _who(request)
    with system_scope():
        async with AsyncSessionLocal() as db:
            saved = await PM.load(db)
    return {**PM.public(saved), "presets": PRESETS}


@router.put("/platform-mailbox")
async def put_platform_mailbox(body: Dict[str, Any], request: Request):
    """Logs in to SMTP and IMAP first; a blank password keeps the saved one."""
    from app.core.tenancy import system_scope
    from app.services import mail_transport as T
    from app.services import platform_mailbox as PM

    _admin_only(request)
    with system_scope():
        async with AsyncSessionLocal() as db:
            try:
                out = await PM.save(db, body or {})
            except T.MailError as err:
                raise HTTPException(status_code=400, detail=str(err))
            await db.commit()
    return out


@router.delete("/platform-mailbox")
async def delete_platform_mailbox(request: Request):
    from app.core.tenancy import system_scope
    from app.services import platform_mailbox as PM

    _admin_only(request)
    with system_scope():
        async with AsyncSessionLocal() as db:
            await PM.clear(db)
            await db.commit()
    return {"configured": False}


@router.post("/platform-mailbox/test")
async def test_platform_mailbox(request: Request):
    """Sends a test email from the platform mailbox to the signed-in staff member."""
    from app.core.mailer import render, send_account_email as send_system_email

    to = _who(request).get("email") or ""
    parts = render("Platform mailbox works", ["This test was sent from Outreach's platform mailbox."])
    res = await send_system_email(to, "Outreach platform mailbox test", parts["html"], parts["text"])
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("error") or "Not sent.")
    return {"ok": True, "to": to}


# ── Staff alerts (AI errors only staff can fix) ─────────────────────────────
@router.get("/alerts")
async def get_alerts(request: Request):
    """Recent AI alerts for the banner: code, company, full detail, reference."""
    from app.core.tenancy import system_scope
    from app.services import ai_errors

    _who(request)
    with system_scope():
        async with AsyncSessionLocal() as db:
            items = await ai_errors.alerts(db)
    return {"items": items, "unseen": sum(1 for a in items if not a.get("seen"))}


@router.post("/alerts/{alert_id}/seen")
async def alert_seen(alert_id: str, request: Request):
    """Dismiss one alert from the banner ("all" for every one)."""
    from app.core.tenancy import system_scope
    from app.services import ai_errors

    _who(request)
    with system_scope():
        async with AsyncSessionLocal() as db:
            n = await ai_errors.dismiss(db, alert_id)
            await db.commit()
    return {"dismissed": n}


# ── Partner programme ───────────────────────────────────────────────────────
class ReviewBody(BaseModel):
    note: str = ""


class PartnerStatusBody(BaseModel):
    status: str


async def _mail_applicant(app_row, subject: str, lines: List[str]) -> None:
    from app.core.mailer import render, send_account_email as send_system_email
    import html as _html

    if not app_row.contact_email:
        return
    msg = render(subject, [_html.escape(l) for l in lines])
    await send_system_email(app_row.contact_email, subject, msg["html"], msg["text"])


@router.get("/partners")
async def partners_overview(request: Request):
    from app.models.models import Partner, PartnerApplication, PartnerLink
    from app.services import partners as PT

    _who(request)
    async with AsyncSessionLocal() as db:
        apps = (await db.execute(select(PartnerApplication).order_by(PartnerApplication.created_at.desc()).limit(200))).scalars().all()
        partners = (await db.execute(select(Partner).where(Partner.client_id != PT.FIRST_PARTY_CLIENT_ID).order_by(Partner.created_at.desc()))).scalars().all()
        counts = {pid: (n or 0) for pid, n in (await db.execute(
            select(PartnerLink.partner_id, func.count()).where(PartnerLink.status == "active").group_by(PartnerLink.partner_id))).all()}
    return {
        "applications": [{"id": a.id, "ownerOrgId": a.owner_org_id, "company": a.company, "product": a.product, "useCase": a.use_case,
                          "expectedUsers": a.expected_users, "contactName": a.contact_name, "contactEmail": a.contact_email,
                          "website": a.website, "status": a.status, "reviewNote": a.review_note or "", "reviewedBy": a.reviewed_by or "",
                          "createdAt": a.created_at.isoformat() if a.created_at else None} for a in apps],
        "partners": [{**PT.partner_json(p, secret=False), "ownerOrgId": p.owner_org_id, "activeUsers": counts.get(p.id, 0)} for p in partners],
        "pending": sum(1 for a in apps if a.status == "pending"),
    }


@router.post("/partners/applications/{app_id}/approve")
async def partner_approve(app_id: str, body: ReviewBody, request: Request):
    from app.models.models import Partner, PartnerApplication
    from app.services import partners as PT

    staff = _admin_only(request)
    async with AsyncSessionLocal() as db:
        a = await db.get(PartnerApplication, app_id)
        if a is None:
            raise HTTPException(status_code=404, detail="Application not found.")
        if a.status != "pending":
            raise HTTPException(status_code=409, detail=f"This application was already {a.status}.")
        if (await db.execute(select(Partner).where(Partner.owner_org_id == a.owner_org_id))).scalars().first() is not None:
            raise HTTPException(status_code=409, detail="This organisation is already a partner.")
        a.status, a.review_note, a.reviewed_by, a.reviewed_at = "approved", body.note.strip(), staff.get("email", ""), datetime.utcnow()
        partner = Partner(owner_org_id=a.owner_org_id, application_id=a.id, client_id=PT.new_client_id(), name=a.company,
                          status="sandbox", webhook_secret=PT.new_webhook_secret())
        db.add(partner)
        await db.flush()
        PT.audit(db, partner.id, f"staff:{staff.get('email', '')}", "application_approved", body.note.strip())
        await db.commit()
    await _mail_applicant(a, "You are approved as an Outreach partner", [
        f"Hi {a.contact_name or 'there'},",
        f"{a.company} is approved to offer Outreach inside its software. Sign in to Outreach, open the Partner page, accept the partner terms and set up your sandbox.",
    ])
    return {"id": app_id, "status": "approved"}


@router.post("/partners/applications/{app_id}/reject")
async def partner_reject(app_id: str, body: ReviewBody, request: Request):
    from app.models.models import PartnerApplication

    staff = _admin_only(request)
    async with AsyncSessionLocal() as db:
        a = await db.get(PartnerApplication, app_id)
        if a is None:
            raise HTTPException(status_code=404, detail="Application not found.")
        if a.status != "pending":
            raise HTTPException(status_code=409, detail=f"This application was already {a.status}.")
        a.status, a.review_note, a.reviewed_by, a.reviewed_at = "rejected", body.note.strip(), staff.get("email", ""), datetime.utcnow()
        await db.commit()
    await _mail_applicant(a, "Your Outreach partner application", [
        f"Hi {a.contact_name or 'there'},",
        f"We could not approve the partner application for {a.company} this time." + (f" {a.review_note}" if a.review_note else ""),
    ])
    return {"id": app_id, "status": "rejected"}


@router.get("/partners/{partner_id}/activity")
async def partner_activity(partner_id: str, request: Request):
    from app.models.models import PartnerAudit
    from app.services import partners as PT

    _who(request)
    async with AsyncSessionLocal() as db:
        rows = (await db.execute(select(PartnerAudit).where(PartnerAudit.partner_id == partner_id)
                                 .order_by(PartnerAudit.created_at.desc()).limit(200))).scalars().all()
    return {"activity": PT.audit_json(rows)}


@router.post("/partners/{partner_id}/status")
async def partner_set_status(partner_id: str, body: PartnerStatusBody, request: Request):
    """sandbox -> live when the integration has been checked; suspended stops every key the partner holds."""
    from app.models.models import Partner
    from app.services import partners as PT

    staff = _admin_only(request)
    if body.status not in ("sandbox", "live", "suspended"):
        raise HTTPException(status_code=400, detail="Status is sandbox, live or suspended.")
    async with AsyncSessionLocal() as db:
        p = await db.get(Partner, partner_id)
        if p is None:
            raise HTTPException(status_code=404, detail="Partner not found.")
        stopped = 0
        PT.audit(db, p.id, f"staff:{staff.get('email', '')}", "status_changed", f"{p.status} -> {body.status}")
        p.status = body.status
        if body.status == "live":
            p.live_requested_at = None
        if body.status == "suspended":
            stopped = await PT.stop_all_keys(db, p.id)
        await db.commit()
    PT.forget_free_cache()
    return {"id": partner_id, "status": body.status, "keysStopped": stopped}


class AdminScreensBody(BaseModel):
    enabled: bool = False


@router.post("/partners/{partner_id}/admin-screens")
async def partner_set_admin_screens(partner_id: str, body: AdminScreensBody, request: Request):
    """Switch the embedded Account screen (users, roles, phone numbers, plans, API keys) on or off for one partner. Off by default: with it on,
    an Outreach admin who connects through the partner's page can change those things from the partner's page."""
    from app.models.models import Partner
    from app.services import embed as EM
    from app.services import partners as PT

    staff = _admin_only(request)
    async with AsyncSessionLocal() as db:
        p = await db.get(Partner, partner_id)
        if p is None:
            raise HTTPException(status_code=404, detail="Partner not found.")
        PT.audit(db, p.id, f"staff:{staff.get('email', '')}", "admin_screens", "on" if body.enabled else "off")
        p.allow_admin_screens = bool(body.enabled)
        await db.commit()
    EM.forget()  # open sessions notice at once
    return {"id": partner_id, "adminScreens": bool(body.enabled)}


# ── Platform AI (Post scheduler, Voice, Leadgen) ───────────────────────────
@router.get("/platform-ai")
@router.get("/platform-ai/{scope}")
async def get_platform_ai(request: Request, scope: str = "scheduler"):
    """The writing and image AI (main and backup) every company uses, which
    providers Outreach has keys for, and how each one did last time."""
    from app.api.scheduler import _saved_ai_keys
    from app.core.auth_middleware import platform_org
    from app.core.tenancy import org_scope
    from app.services import platform_ai

    _who(request)
    async with AsyncSessionLocal() as db:
        chosen = await platform_ai.get(db, scope=scope)
        health = await platform_ai.health(db, scope=scope)
    with org_scope(platform_org()):
        async with AsyncSessionLocal() as db:
            keys = await _saved_ai_keys(db, scope=scope)
    # Main/backup only ever pick from keys actually saved for this plugin -- never a fixed
    # provider list, so there is nothing here that isn't already a stored connection.
    return {"scope": scope, "chosen": chosen, "health": health,
            "textProviders": [k["name"] for k in keys["text"]], "imageProviders": [k["name"] for k in keys["image"]],
            # Video keys first; image and writing keys stay selectable so a setup made before the Video section keeps working.
            "videoProviders": list(dict.fromkeys([k["name"] for k in keys["video"]] + [k["name"] for k in keys["image"]] + [k["name"] for k in keys["text"]])),
            "keys": {"text": [k["provider"] for k in keys["text"]], "image": [k["provider"] for k in keys["image"]]}}


class PlatformAiBody(BaseModel):
    textProvider: Optional[str] = None
    textModel: Optional[str] = None
    imageProvider: Optional[str] = None
    imageModel: Optional[str] = None
    textBackupProvider: Optional[str] = None
    textBackupModel: Optional[str] = None
    imageBackupProvider: Optional[str] = None
    imageBackupModel: Optional[str] = None
    videoProvider: Optional[str] = None
    videoModel: Optional[str] = None
    videoBackupProvider: Optional[str] = None
    videoBackupModel: Optional[str] = None


@router.put("/platform-ai")
@router.put("/platform-ai/{scope}")
async def put_platform_ai(body: PlatformAiBody, request: Request, scope: str = "scheduler"):
    from app.services import platform_ai

    _admin_only(request)
    async with AsyncSessionLocal() as db:
        try:
            out = await platform_ai.put(db, body.model_dump(), scope=scope)
        except ValueError as err:
            raise HTTPException(status_code=400, detail=str(err))
        await db.commit()
    return out


class PlatformAiTestBody(BaseModel):
    kind: str
    slot: str = "main"


@router.post("/platform-ai/test")
@router.post("/platform-ai/{scope}/test")
async def test_platform_ai(body: PlatformAiTestBody, request: Request, scope: str = "scheduler"):
    """A tiny live call with the saved main or backup choice. Staff see the real error."""
    from app.api.scheduler import _resolve_image_prefs, _resolve_text_ai
    from app.core.auth_middleware import platform_org
    from app.core.tenancy import org_scope
    from app.services import platform_ai
    from app.services.llm_gateway import call_open_chat_llm
    from app.services.post_writer import generate_image_with_provider

    _admin_only(request)
    if body.kind not in platform_ai.KINDS or body.slot not in platform_ai.SLOTS:
        raise HTTPException(status_code=400, detail="Say text, image or video, main or backup.")
    if body.kind == "video":
        # A test clip costs real money and takes minutes, so only the setup is checked here.
        from app.services import video_ai

        with org_scope(platform_org()):
            async with AsyncSessionLocal() as db:
                ai = await video_ai.find_key(db, body.slot)
        if not ai:
            return {"ok": False, "error": "Pick a saved key and fill in the video model for this slot."}
        return {"ok": True, "error": None, "provider": ai["provider"], "model": ai["model"],
                "note": "Setup looks right. No test clip was made (each one costs money)."}
    with org_scope(platform_org()):
        async with AsyncSessionLocal() as db:
            provider, model = await platform_ai.choice(db, body.kind, body.slot, scope=scope)
            if body.slot == "backup" and not provider:
                return {"ok": False, "error": "No backup is set."}
            error = None
            try:
                if body.kind == "text":
                    ai = await _resolve_text_ai(db, None, body.slot)
                    if ai["error"]:
                        raise platform_ai.AIUnavailable(f"No key saved for {provider or 'any writing provider'}.")
                    res = await call_open_chat_llm(
                        messages=[{"role": "user", "content": "Reply with the single word OK."}],
                        system_prompt="You are a connectivity check.", api_key=ai["api_key"], provider=ai["provider"],
                        model=ai["model"], base_url=ai["base_url"], max_tokens=5, db=db)
                    if not res.get("success", True) or res.get("error"):
                        raise platform_ai.AIUnavailable(res.get("error") or "No reply.")
                    provider, model = res.get("provider") or ai["provider"], res.get("model") or ai["model"]
                else:
                    p = await _resolve_image_prefs(db, {}, body.slot)
                    img = await generate_image_with_provider(
                        prompt="A small blue circle on a white background", provider=p["provider"], model=p["model"],
                        style=p["style"], aspect_ratio="1:1", width=256, height=256, db=db)
                    if not img.get("imageUrl") or (img.get("status") or "ok") != "ok":
                        raise platform_ai.AIUnavailable(img.get("warning") or "No image returned.")
                    provider, model = img.get("provider") or provider, img.get("model") or model
            except Exception as err:
                error = str(err) or err.__class__.__name__
    await platform_ai.note(body.kind, body.slot, error, scope=scope)
    return {"ok": not error, "error": error, "provider": provider, "model": model}


@router.get("/voice-catalogue")
async def get_voice_catalogue(request: Request):
    """Voices and models clients may pick for their call assistant in Agent Studio."""
    from app.services import platform_ai

    _who(request)
    async with AsyncSessionLocal() as db:
        return await platform_ai.catalogue(db)


class CatalogueBody(BaseModel):
    voices: list = []
    models: list = []


@router.put("/voice-catalogue")
async def put_voice_catalogue(body: CatalogueBody, request: Request):
    from app.services import platform_ai

    _admin_only(request)
    async with AsyncSessionLocal() as db:
        out = await platform_ai.put_catalogue(db, body.voices, body.models)
        await db.commit()
    return out


# ── Revenue and costs ───────────────────────────────────────────────────────
@router.get("/revenue")
async def revenue(request: Request, month: str = "", include_aivhub: bool = False):
    """A month's payments, usage, our estimated cost, margin per client, and subscriptions.
    Aivhub's own house account is excluded by default so its internally-granted credits and
    manually-set-up subscription never skew real revenue/margin numbers."""
    import re

    from app.services import revenue as R

    _who(request)
    month = month or datetime.utcnow().strftime("%Y-%m")
    if not re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", month):
        raise HTTPException(status_code=400, detail="Pick a month like 2026-09.")
    async with AsyncSessionLocal() as db:
        return await R.report(db, month, include_aivhub)


# ── Provider registry (app/providers) ───────────────────────────────────────
async def _saved_provider_key(provider_id: str) -> str:
    """The key staff saved for a provider (each provider file knows where its key lives). "" when none or unreadable."""
    from app.providers import registry

    p = registry.get(provider_id)
    try:
        return (await p.saved_key()) if p is not None else ""
    except Exception:
        return ""


@router.get("/providers")
async def list_providers(request: Request):
    """Every provider file the registry found, with its manifest, whether a key is saved, and any file it had to leave out. Staff only."""
    from app.providers import registry

    _who(request)
    from app.providers.gateway import breakers

    out = []
    paused = breakers()
    for p in registry.all_providers():
        view = registry.manifest_view(p)
        view["keySaved"] = bool(await _saved_provider_key(p.manifest.id))
        view["settingsMade"] = registry.is_settings_made(p.manifest.id)  # set up in the portal, not a file
        if p.manifest.id in paused:
            view["breaker"] = paused[p.manifest.id]  # failures in a row, and whether calls to it are paused just now
        out.append(view)
    return {"providers": out, "problems": registry.problems()}


@router.get("/connectors")
async def company_connectors(request: Request, orgId: str):
    """A company's Leads Connectors screen as staff see it: supplier names, each e-mail finder and the registers' last errors."""
    from app.core.tenancy import org_scope
    from app.services import connector_catalog as CC

    _who(request)
    with org_scope(orgId):
        async with AsyncSessionLocal() as db:
            return await CC.catalogue(db, orgId, staff=True)


class DemoBody(BaseModel):
    company: str
    adminName: str
    adminEmail: str
    days: int = 14
    brandId: str = ""
    standardRules: bool = False
    emailInvite: bool = False
    sampleData: bool = False  # start with a saved list of real companies from the register


@router.get("/demo-orgs")
async def list_demo_orgs(request: Request):
    """Demo organisations (services/demo_orgs.py): each with its end date, days left and status."""
    from app.services import demo_orgs

    _who(request)
    async with AsyncSessionLocal() as db:
        return {"demos": await demo_orgs.listing(db), "maxDays": demo_orgs.MAX_DAYS, "inviteDays": demo_orgs.INVITE_DAYS}


@router.post("/demo-orgs")
async def create_demo_org(body: DemoBody, request: Request):
    """Makes a demo company with an end date. Its admin gets an invite link (shown here once), never a password."""
    from app.services import audit, demo_orgs

    who = _admin_only(request)
    name = who.get("email") or who.get("name") or "staff"
    async with AsyncSessionLocal() as db:
        try:
            out = await demo_orgs.create(db, company=body.company, admin_name=body.adminName, admin_email=body.adminEmail, days=body.days,
                                         brand_id=body.brandId, standard_rules=body.standardRules, email_invite=body.emailInvite, staff=name,
                                         sample_data=body.sampleData)
        except demo_orgs.DemoProblem as err:
            raise HTTPException(status_code=400, detail=str(err))
        await audit.record(db, "demo.created", target=f"org:{out['orgId']}", detail={"company": body.company, "endsOn": out["endsOn"],
                           "brandId": body.brandId, "emailed": out["emailed"], "sampleSaved": out["sampleSaved"]},
                           actor_id=str(who.get("id") or name), actor_name=name)
        await db.commit()
    return out


class DemoExtendBody(BaseModel):
    days: int


@router.post("/demo-orgs/{org_id}/extend")
async def extend_demo_org(org_id: str, body: DemoExtendBody, request: Request):
    from app.services import demo_orgs

    _admin_only(request)
    async with AsyncSessionLocal() as db:
        try:
            return await demo_orgs.extend(db, org_id, body.days)
        except demo_orgs.DemoProblem as err:
            raise HTTPException(status_code=400, detail=str(err))


@router.post("/demo-orgs/{org_id}/invite")
async def reinvite_demo_org(org_id: str, request: Request):
    from app.services import demo_orgs

    _admin_only(request)
    async with AsyncSessionLocal() as db:
        try:
            return await demo_orgs.new_invite(db, org_id)
        except demo_orgs.DemoProblem as err:
            raise HTTPException(status_code=400, detail=str(err))


@router.get("/rule-sets")
async def staff_rule_sets(request: Request):
    """The exclusion rule sets a brand or a company can switch on (services/exclusion_rules.py), for the Brands page's rules editor."""
    from app.services import exclusion_rules as ER

    _who(request)
    return {"sets": ER.catalogue()}


@router.get("/config-check")
async def config_check_list(request: Request):
    """The production config check: each problem with the server's settings, "block" (fix before launch) or "warn". Never shows a value."""
    from app.services import config_check

    _who(request)
    return {"production": config_check.production(), "problems": config_check.problems()}


class ProvenanceFixBody(BaseModel):
    apply: bool = False


@router.post("/maintenance/provenance")
async def fix_provenance(body: ProvenanceFixBody, request: Request):
    """Plan 10, Phase 1: relabel the contact points the old code called "register", and record a source for saved companies' values that
    have none. A dry run (nothing written) unless apply is true; staff run the dry run first and read the numbers."""
    from app.services import audit
    from app.services import provenance_fix as PF

    who = _who(request)
    out = {"contactPoints": await PF.relabel_contact_points(apply=body.apply), "savedCompanies": await PF.backfill_field_sources(apply=body.apply),
           "googleValues": await PF.strip_google_values(apply=body.apply)}
    if body.apply:
        name = who.get("email") or who.get("name") or "staff"
        async with AsyncSessionLocal() as db:
            await audit.record(db, "provenance.fixed", target="platform", detail={"contactPoints": out["contactPoints"]["rows"],
                               "savedCompanies": out["savedCompanies"]["values"], "googleValues": out["googleValues"]["values"]}, actor_id=str(who.get("id") or name), actor_name=name)
            await db.commit()
    return out


# ── How long personal data and supplier logs are kept (services/data_retention.py) ──
class RetentionBody(BaseModel):
    on: bool = False
    days: Dict[str, int] = {}


@router.get("/retention")
async def retention_overview(request: Request):
    """Whether retention is on, each rule's period and what it would remove now (a dry run)."""
    from app.core.tenancy import system_scope
    from app.services import data_retention as DR

    _who(request)
    with system_scope():
        async with AsyncSessionLocal() as db:
            return await DR.overview(db)


@router.put("/retention")
async def save_retention(body: RetentionBody, request: Request):
    """Switches retention on or off and sets the periods. Staff admins only; audited."""
    from app.core.tenancy import system_scope
    from app.services import audit
    from app.services import data_retention as DR

    who = _admin_only(request)
    with system_scope():
        async with AsyncSessionLocal() as db:
            try:
                await DR.save(db, on=body.on, days=body.days)
            except ValueError as err:
                raise HTTPException(status_code=400, detail=str(err))
            name = who.get("email") or who.get("name") or "staff"
            await audit.record(db, "retention.saved", target="data_retention", detail={"on": body.on, "days": body.days},
                               actor_id=str(who.get("id") or name), actor_name=name)
            await db.commit()
            return await DR.overview(db)


@router.post("/retention/run")
async def run_retention(request: Request):
    """Applies the rules now. Only while retention is switched on: it deletes. Staff admins only; audited."""
    from app.core.tenancy import system_scope
    from app.services import audit
    from app.services import data_retention as DR

    who = _admin_only(request)
    with system_scope():
        async with AsyncSessionLocal() as db:
            out = await DR.run(db)
            if not out.get("ran"):
                raise HTTPException(status_code=409, detail="Switch retention on first: running it deletes data.")
            name = who.get("email") or who.get("name") or "staff"
            await audit.record(db, "retention.run", target="data_retention", detail=out.get("done") or {},
                               actor_id=str(who.get("id") or name), actor_name=name)
            await db.commit()
            return out


# ── A monthly budget per supplier (services/provider_budgets.py) ───────────────
class BudgetBody(BaseModel):
    usd: Optional[float] = None  # none or 0 removes the budget
    pause: bool = False  # stop calling the supplier once it has spent its budget this month


@router.get("/provider-budgets")
async def provider_budgets_overview(request: Request):
    """Every supplier with a budget or a cost this month: what it has cost, its budget and how far through it is."""
    from app.core.tenancy import system_scope
    from app.services import provider_budgets as PB

    _who(request)
    with system_scope():
        async with AsyncSessionLocal() as db:
            return await PB.overview(db)


@router.put("/provider-budgets/{provider_id}")
async def save_provider_budget(provider_id: str, body: BudgetBody, request: Request):
    from app.core.tenancy import system_scope
    from app.services import audit
    from app.services import provider_budgets as PB

    who = _admin_only(request)
    with system_scope():
        async with AsyncSessionLocal() as db:
            try:
                saved = await PB.save(db, provider_id, body.usd, body.pause)
            except ValueError as err:
                raise HTTPException(status_code=400, detail=str(err))
            name = who.get("email") or who.get("name") or "staff"
            await audit.record(db, "provider.budget_saved", target=provider_id, detail={"usd": body.usd, "pause": body.pause},
                               actor_id=str(who.get("id") or name), actor_name=name)
            await db.commit()
            return {"ok": True, "budget": saved}


# ── E-mail finders set up in the portal, with no code (providers/generic_http.py) ──
class CustomProviderBody(BaseModel):
    config: Dict[str, Any]
    key: str = ""  # empty keeps the key saved before


@router.get("/providers/custom")
async def list_custom_providers(request: Request):
    """The e-mail finders staff described in the portal: their settings, never their keys."""
    from app.core.tenancy import system_scope
    from app.providers import generic_http as GH

    _who(request)
    with system_scope():
        async with AsyncSessionLocal() as db:
            return {"providers": [GH.view(c) for c in await GH.configs(db)], "fields": list(GH.FIELDS)}


@router.put("/providers/custom")
async def save_custom_provider(body: CustomProviderBody, request: Request):
    """Adds or changes one; it joins the e-mail finder waterfall straight away. Staff admins only."""
    from app.core.tenancy import system_scope
    from app.providers import generic_http as GH
    from app.services import audit

    who = _admin_only(request)
    with system_scope():
        async with AsyncSessionLocal() as db:
            cfg, bad = await GH.save(db, body.config, key=body.key)
            if bad:
                raise HTTPException(status_code=400, detail=" ".join(bad))
            name = who.get("email") or who.get("name") or "staff"
            await audit.record(db, "provider.custom_saved", target=cfg["id"], detail={"name": cfg["name"], "url": cfg["url"],
                               "keyChanged": bool(body.key.strip())}, actor_id=str(who.get("id") or name), actor_name=name)
            await db.commit()
            return GH.view(cfg)


@router.delete("/providers/custom/{provider_id}")
async def remove_custom_provider(provider_id: str, request: Request):
    from app.core.tenancy import system_scope
    from app.providers import generic_http as GH
    from app.services import audit

    who = _admin_only(request)
    with system_scope():
        async with AsyncSessionLocal() as db:
            if not await GH.remove(db, provider_id):
                raise HTTPException(status_code=404, detail="No such provider.")
            name = who.get("email") or who.get("name") or "staff"
            await audit.record(db, "provider.custom_removed", target=provider_id, actor_id=str(who.get("id") or name), actor_name=name)
            await db.commit()
            return {"ok": True}


@router.post("/providers/{provider_id}/test")
async def test_provider(provider_id: str, request: Request):
    """Runs a provider's real test with the key staff saved for it: ok, detail and the balance when the vendor reports one."""
    from app.providers import registry

    _who(request)
    if registry.get(provider_id) is None:
        raise HTTPException(status_code=404, detail="No such provider.")
    key = await _saved_provider_key(provider_id)
    if not key:
        return {"ok": False, "detail": "No key is saved for this provider yet."}
    return await registry.test_key(provider_id, key)


# ── Fixed costs and break-even (services/fixed_costs.py) ─────────────────────
@router.get("/fixed-costs")
async def list_fixed_costs(request: Request, month: str = ""):
    from app.services import fixed_costs as FC
    from app.models.models import FixedCost

    _who(request)
    async with AsyncSessionLocal() as db:
        rows = (await db.execute(select(FixedCost).order_by(FixedCost.starts_on.desc()))).scalars().all()
        return {"items": [FC.view(r) for r in rows], "month": await FC.monthly(db, month or datetime.utcnow().strftime("%Y-%m"))}


@router.post("/fixed-costs")
async def add_fixed_cost(body: Dict[str, Any], request: Request):
    from app.models.models import FixedCost
    from app.services import audit, fixed_costs as FC

    who = _admin_only(request)
    try:
        fields = FC.clean(body)
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err))
    async with AsyncSessionLocal() as db:
        fc = FixedCost(**fields, created_by=who.get("email") or "")
        db.add(fc)
        await db.flush()
        await audit.record(db, "fixed_cost.added", target=fc.id, detail=FC.view(fc), actor_id=str(who.get("id") or ""), actor_name=who.get("email") or "")
        await db.commit()
        return FC.view(fc)


@router.put("/fixed-costs/{cost_id}")
async def update_fixed_cost(cost_id: str, body: Dict[str, Any], request: Request):
    from app.models.models import FixedCost
    from app.services import audit, fixed_costs as FC

    who = _admin_only(request)
    try:
        fields = FC.clean(body)
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err))
    async with AsyncSessionLocal() as db:
        fc = await db.get(FixedCost, cost_id)
        if not fc:
            raise HTTPException(status_code=404, detail="Not found.")
        before = FC.view(fc)
        for k, v in fields.items():
            setattr(fc, k, v)
        await audit.record(db, "fixed_cost.changed", target=fc.id, detail={"before": before, "after": FC.view(fc)},
                           actor_id=str(who.get("id") or ""), actor_name=who.get("email") or "")
        await db.commit()
        return FC.view(fc)


@router.delete("/fixed-costs/{cost_id}")
async def delete_fixed_cost(cost_id: str, request: Request):
    from app.models.models import FixedCost
    from app.services import audit, fixed_costs as FC

    who = _admin_only(request)
    async with AsyncSessionLocal() as db:
        fc = await db.get(FixedCost, cost_id)
        if not fc:
            raise HTTPException(status_code=404, detail="Not found.")
        await audit.record(db, "fixed_cost.removed", target=fc.id, detail=FC.view(fc), actor_id=str(who.get("id") or ""), actor_name=who.get("email") or "")
        await db.delete(fc)
        await db.commit()
        return {"ok": True}


@router.get("/break-even")
async def get_break_even(request: Request, month: str = ""):
    """Per plan on sale: subscribers, what one leaves us a month, and how many would pay the fixed costs (services/fixed_costs.py)."""
    import re

    from app.core.tenancy import system_scope
    from app.services import fixed_costs as FC

    _who(request)
    if month and not re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", month):
        raise HTTPException(status_code=400, detail="Pick a month like 2026-09.")
    with system_scope():
        async with AsyncSessionLocal() as db:
            return await FC.break_even(db, month or None)


@router.get("/revenue/clients")
async def revenue_clients(request: Request, month: str = "", include_internal: bool = False):
    """Profit and loss per client for a month, in pounds: paid, our recorded and estimated cost, margin and flags, worst first
    (services/revenue.client_pnl). The platform's own accounts are left out unless include_internal."""
    import re

    from app.core.tenancy import system_scope
    from app.services import revenue as R

    _who(request)
    month = month or datetime.utcnow().strftime("%Y-%m")
    if not re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", month):
        raise HTTPException(status_code=400, detail="Pick a month like 2026-09.")
    with system_scope():
        async with AsyncSessionLocal() as db:
            return await R.client_pnl(db, month, include_internal)


@router.get("/vendor-costs")
async def vendor_costs(request: Request, month: str = ""):
    """Real/estimated spend this month at the data-provider vendors behind Leadgen (Icypeas,
    Hunter, Findymail, LeadMagic, BetterContact, Tavily, Telnyx number lookup) — so staff know
    roughly how much to keep funded in each vendor's own account. No auto top-up."""
    import re

    from app.services import revenue as R

    _who(request)
    month = month or datetime.utcnow().strftime("%Y-%m")
    if not re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", month):
        raise HTTPException(status_code=400, detail="Pick a month like 2026-09.")
    async with AsyncSessionLocal() as db:
        return await R.vendor_spend(db, month)


@router.get("/provider-usage")
async def provider_usage(request: Request, provider: str = "google_places", month: str = ""):
    """How much one outside provider (Google Places by default) was used in a month, from the provider wrapper's call log: calls, cost at
    each day's price, outcomes, and the split by day, call type, app feature, client and person. Cached answers are not calls, so they are not here."""
    import re

    from app.services import revenue as R

    _who(request)
    month = month or datetime.utcnow().strftime("%Y-%m")
    if not re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", month) or not re.fullmatch(r"[a-z0-9_]{2,40}", provider):
        raise HTTPException(status_code=400, detail="Pick a month like 2026-09 and a provider id.")
    start, end = R.month_range(month)
    prev_start, _ = R.month_range((start - timedelta(days=1)).strftime("%Y-%m"))
    window = {"p": provider, "s": start, "e": end}
    async with AsyncSessionLocal() as db:
        async def rows(sql: str, **extra):
            return (await db.execute(text(sql), {**window, **extra})).all()

        total = (await rows("SELECT count(*), coalesce(sum(cost_usd), 0), count(*) FILTER (WHERE outcome = 'found'), count(*) FILTER (WHERE outcome = 'none'), "
                            "count(*) FILTER (WHERE outcome = 'error'), coalesce(avg(ms), 0), max(at), count(*) FILTER (WHERE NOT priced) "
                            "FROM provider_call_log WHERE provider = :p AND at >= :s AND at < :e"))[0]
        before = (await rows("SELECT count(*), coalesce(sum(cost_usd), 0) FROM provider_call_log WHERE provider = :p AND at >= :s AND at < :e", s=prev_start, e=start))[0]
        by_day = await rows("SELECT date_trunc('day', at)::date, count(*), coalesce(sum(cost_usd), 0) FROM provider_call_log "
                            "WHERE provider = :p AND at >= :s AND at < :e GROUP BY 1 ORDER BY 1")
        by_op = await rows("SELECT op, count(*), coalesce(sum(cost_usd), 0) FROM provider_call_log WHERE provider = :p AND at >= :s AND at < :e GROUP BY 1 ORDER BY 2 DESC")
        by_feature = await rows("SELECT feature, count(*), coalesce(sum(cost_usd), 0) FROM provider_call_log WHERE provider = :p AND at >= :s AND at < :e GROUP BY 1 ORDER BY 2 DESC")
        by_org = await rows("SELECT for_org, count(*), coalesce(sum(cost_usd), 0) FROM provider_call_log WHERE provider = :p AND at >= :s AND at < :e "
                            "GROUP BY 1 ORDER BY 2 DESC LIMIT 20")
        by_actor = await rows("SELECT actor, count(*), coalesce(sum(cost_usd), 0) FROM provider_call_log WHERE provider = :p AND at >= :s AND at < :e AND actor <> '' "
                              "GROUP BY 1 ORDER BY 2 DESC LIMIT 20")
        others = await rows("SELECT provider, count(*), coalesce(sum(cost_usd), 0) FROM provider_call_log WHERE at >= :s AND at < :e GROUP BY 1 ORDER BY 3 DESC")
        org_names = dict((await db.execute(text("SELECT id, name FROM organizations"))).all())
        actor_names = dict((await db.execute(text("SELECT id, name FROM operators"))).all())
    from app.providers import registry

    p = registry.get(provider)
    m = p.manifest if p else None
    pack = lambda key, name, items: [{key: (name(k) if name else k) or "(none)", "calls": int(n or 0), "costUsd": round(float(c or 0), 4)} for k, n, c in items]  # noqa: E731
    calls, cost = int(total[0] or 0), float(total[1] or 0)
    return {"provider": provider, "name": m.name if m else provider, "month": month,
            "unitUsd": m.pricing.usd if m else None, "unit": m.pricing.unit if m else "",
            "calls": calls, "costUsd": round(cost, 4), "found": int(total[2] or 0), "none": int(total[3] or 0), "errors": int(total[4] or 0),
            "avgMs": int(total[5] or 0), "lastAt": total[6].isoformat() + "Z" if total[6] else None, "unpriced": int(total[7] or 0),
            "previous": {"calls": int(before[0] or 0), "costUsd": round(float(before[1] or 0), 4)},
            "byDay": [{"day": d.isoformat(), "calls": int(n or 0), "costUsd": round(float(c or 0), 4)} for d, n, c in by_day],
            "byOp": pack("op", None, by_op), "byFeature": pack("feature", None, by_feature),
            "byOrg": pack("org", lambda k: org_names.get(k, k), by_org), "byPerson": pack("person", lambda k: actor_names.get(k, k), by_actor),
            "providers": pack("provider", None, others)}


@router.get("/email-finder-report")
async def email_finder_report(request: Request, days: int = 7):
    """How each email-finder provider is performing (hit rate, spend, bounces, cost per good email)
    and the order they could be tried in. Staff only."""
    from app.services import vendor_report as V

    _who(request)
    async with AsyncSessionLocal() as db:
        return await V.report(db, days)


class FinderOrderBody(BaseModel):
    order: List[str]


@router.put("/email-finder-order")
async def put_email_finder_order(body: FinderOrderBody, request: Request):
    """The order email-finder providers are tried in (the waterfall). Admin only."""
    from app.services import vendor_report as V

    _admin_only(request)
    async with AsyncSessionLocal() as db:
        try:
            order = await V.save_order(db, body.order)
        except ValueError as err:
            raise HTTPException(status_code=400, detail=str(err))
        await db.commit()
    return {"order": order}


class SessionPolicyBody(BaseModel):
    idle_minutes: int
    max_hours: int


@router.get("/session-policy")
async def get_session_policy(request: Request):
    from app.services import session_policy

    _who(request)
    async with AsyncSessionLocal() as db:
        return await session_policy.get_policy(db)


@router.put("/session-policy")
async def put_session_policy(body: SessionPolicyBody, request: Request):
    """How long a client may sit idle, and how long one sign-in may last. Admin only."""
    from app.services import session_policy

    _admin_only(request)
    async with AsyncSessionLocal() as db:
        policy = await session_policy.save_policy(db, body.idle_minutes, body.max_hours)
        await db.commit()
    return policy


class WebSearchBody(BaseModel):
    deepseek: bool = False


@router.get("/web-search")
async def get_web_search(request: Request):
    """Which extra web-search engines are switched on."""
    from app.services.credits import _get_doc

    _who(request)
    async with AsyncSessionLocal() as db:
        return {"deepseek": bool((await _get_doc(db, "web_search_settings")).get("deepseek"))}


@router.put("/web-search")
async def put_web_search(body: WebSearchBody, request: Request):
    """Tick or untick DeepSeek as a web-search engine (uses the DeepSeek key already saved). Admin only."""
    from app.services.credits import _get_doc, _put_doc

    _admin_only(request)
    async with AsyncSessionLocal() as db:
        doc = await _get_doc(db, "web_search_settings")
        doc["deepseek"] = bool(body.deepseek)
        await _put_doc(db, "web_search_settings", doc)
        await db.commit()
    return {"deepseek": doc["deepseek"]}


@router.get("/model-pricing")
async def get_model_pricing(request: Request):
    """Every provider/model that has actually been used, with its $ price if staff have set one
    yet. Nothing here is a fixed list: a new model just shows up the first time it's called."""
    from app.services.ai_pricing import list_prices

    _who(request)
    async with AsyncSessionLocal() as db:
        return {"items": await list_prices(db)}


class ModelPriceBody(BaseModel):
    priceIn: float
    priceOut: float = 0.0
    billing: str = ""  # lookups only: per_find | per_search; left out, it stays as it was
    priceCachedIn: Optional[float] = None  # llm only: per 1K input tokens read from the provider's prompt cache; left out, it stays as it was


@router.get("/ai-usage/people")
async def get_ai_usage_people(request: Request, days: int = 7):
    """Who is using the AI and what it costs: model calls, tokens (and the share served from the prompt cache) and $ per company and person."""
    from app.core.tenancy import system_scope
    from app.services.ai_pricing import usage_by_person

    _who(request)
    with system_scope():
        async with AsyncSessionLocal() as db:
            return await usage_by_person(db, days)


@router.put("/model-pricing/{price_id}")
async def put_model_pricing(price_id: str, body: ModelPriceBody, request: Request):
    from app.services.ai_pricing import set_price

    who = _admin_only(request)
    async with AsyncSessionLocal() as db:
        try:
            out = await set_price(db, price_id, body.priceIn, body.priceOut, who.get("name") or who.get("email") or "", body.billing,
                                  body.priceCachedIn)
        except ValueError as err:
            raise HTTPException(status_code=404, detail=str(err))
        await db.commit()
    return out


@router.get("/model-pricing/monthly-cost")
async def get_model_pricing_monthly_cost(request: Request, month: str = ""):
    """Real $ this month cost us across every AI call, by provider/model -- from recorded
    usage, not a guess. Compare against the rate-card credits actually charged for the margin."""
    import re

    from app.services.ai_pricing import monthly_cost

    _who(request)
    month = month or datetime.utcnow().strftime("%Y-%m")
    if not re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", month):
        raise HTTPException(status_code=400, detail="Pick a month like 2026-09.")
    async with AsyncSessionLocal() as db:
        return await monthly_cost(db, month)


@router.get("/unit-costs")
async def get_unit_costs(request: Request):
    from app.services import revenue as R
    from app.services.credits import DEFAULT_RATES

    _who(request)
    async with AsyncSessionLocal() as db:
        out = await R.unit_costs(db)
    return {**out, "items": [{"key": k, "label": v["label"], "unit": v["unit"]} for k, v in DEFAULT_RATES.items()]}


class UnitCostsBody(BaseModel):
    currency: str = "gbp"
    costs: Dict[str, Any] = {}


@router.put("/unit-costs")
async def put_unit_costs(body: UnitCostsBody, request: Request):
    """Our own cost per unit (e.g. a call minute, an AI post), in pence/cents, for the margins."""
    from app.services import revenue as R

    _admin_only(request)
    async with AsyncSessionLocal() as db:
        try:
            out = await R.set_unit_costs(db, body.currency.lower(), body.costs)
        except ValueError as err:
            raise HTTPException(status_code=400, detail=str(err))
        await db.commit()
    return out


# ── Compliance for the shared business data (staff only) ────────────────────
class NoticeBody(BaseModel):
    controller: str = ""
    address: str = ""
    contact_email: str = ""
    ico_number: str = ""
    retention: str = ""


class OptOutBody(BaseModel):
    email: str = ""
    phone: str = ""


@router.get("/compliance/notice")
async def get_data_notice(request: Request):
    """What the public notice at /api/legal/business-data says about who is responsible, and what is still missing."""
    from app.services import optouts as OO

    _who(request)
    async with AsyncSessionLocal() as db:
        notice = await OO.load_notice(db)
    return {"notice": notice, "missing": OO.notice_gaps(notice), "noticeUrl": f"{settings.PUBLIC_BASE_URL.rstrip('/')}/api/legal/business-data",
            "optOutUrl": f"{settings.PUBLIC_BASE_URL.rstrip('/')}/api/legal/opt-out"}


@router.put("/compliance/notice")
async def put_data_notice(body: NoticeBody, request: Request):
    from app.services import optouts as OO

    _admin_only(request)
    if body.contact_email.strip() and not OO.clean_email(body.contact_email):
        raise HTTPException(status_code=400, detail="Enter a valid contact email.")
    async with AsyncSessionLocal() as db:
        notice = await OO.save_notice(db, body.model_dump())
        await db.commit()
    return {"notice": notice, "missing": OO.notice_gaps(notice)}


@router.get("/compliance/opt-outs")
async def list_opt_outs(request: Request, q: str = ""):
    from app.models.models import PlatformOptOut

    _who(request)
    async with AsyncSessionLocal() as db:
        stmt = select(PlatformOptOut).order_by(PlatformOptOut.created_at.desc()).limit(200)
        term = q.strip().lower()
        digits = re.sub(r"\D", "", term)
        if term:
            match = PlatformOptOut.email.ilike(f"%{term}%")
            stmt = stmt.where(match | PlatformOptOut.phone_key.like(f"%{digits}%")) if digits else stmt.where(match)
        rows = (await db.execute(stmt)).scalars().all()
        total = (await db.execute(select(func.count(PlatformOptOut.id)))).scalar() or 0
    return {"total": total, "optOuts": [{"id": r.id, "email": r.email, "phoneEnding": r.phone_key[-4:] if r.phone_key else "", "source": r.source,
                                         "createdAt": r.created_at.isoformat() + "Z" if r.created_at else None} for r in rows]}


@router.post("/compliance/opt-outs")
async def add_opt_out(body: OptOutBody, request: Request):
    """Staff add someone who asked by phone or email. Same effect as the public page, without the confirmation step."""
    from app.services import data_sources as DS
    from app.services import optouts as OO

    _admin_only(request)
    if not (OO.clean_email(body.email) or OO.phone_key(body.phone)):
        raise HTTPException(status_code=400, detail="Enter an email address or a phone number.")
    async with AsyncSessionLocal() as db:
        entry = await OO.record(db, body.email, body.phone, source="staff")
        await db.commit()
        out = {"id": entry.id}

    async def clean() -> None:
        try:
            async with AsyncSessionLocal() as db:
                await OO.scrub(db, body.email, body.phone)
        except Exception as err:
            logger.error(f"[compliance] could not clear details for an opt-out: {err}")

    DS.spawn(clean())
    return {**out, "ok": True}


@router.delete("/compliance/opt-outs/{entry_id}")
async def remove_opt_out(entry_id: str, request: Request):
    """Only for a person who asked to be added back. Their details are not restored; a later import may bring them in again."""
    from app.models.models import EmailSuppression, PlatformOptOut

    _admin_only(request)
    async with AsyncSessionLocal() as db:
        row = await db.get(PlatformOptOut, entry_id)
        if row is None:
            raise HTTPException(status_code=404, detail="Not found.")
        if row.email:
            for s in (await db.execute(select(EmailSuppression).where(EmailSuppression.org_id.is_(None), EmailSuppression.email == row.email,
                                                                      EmailSuppression.reason == "objection"))).scalars().all():
                await db.delete(s)
        await db.delete(row)
        await db.commit()
    return {"ok": True}


# ── Data Sources (shared business-data scraping/lookup, staff only) ─────────
LOOKUP_KEY = "lookup_api_key"


def _config_with_lookup_key(config: Dict[str, Any], current: Dict[str, Any], new_key: str, clear: bool) -> Dict[str, Any]:
    """The config the screen sent never carries the sealed look-up key, so it is put back from what is stored, replaced, or removed."""
    from app.services.secret_box import seal_secret

    out = {k: v for k, v in (config or {}).items() if k != LOOKUP_KEY}
    sealed = "" if clear else (seal_secret(new_key) if new_key.strip() else (current or {}).get(LOOKUP_KEY, ""))
    if sealed:
        out[LOOKUP_KEY] = sealed
    return out


def _data_source_out(row) -> Dict[str, Any]:
    return {
        "id": row.id, "name": row.name, "kind": row.kind, "baseUrl": row.base_url,
        "authType": row.auth_type, "hasKey": bool(row.api_key), "hasLookupKey": bool((row.config or {}).get("lookup_api_key")),
        "config": {k: v for k, v in (row.config or {}).items() if k != LOOKUP_KEY},
        "providesFields": row.provides_fields or [], "maxConcurrentRequests": row.max_concurrent_requests,
        "minDelayMs": row.min_delay_ms, "runState": row.run_state, "status": row.status,
        "lastError": row.last_error or "", "lastSyncedAt": row.last_synced_at.isoformat() + "Z" if row.last_synced_at else None,
        "updatedAt": row.updated_at.isoformat() + "Z" if row.updated_at else None,
    }


@router.get("/data-sources")
async def list_data_sources(request: Request):
    """Every website/API the platform can pull public business data from -- staff only. Keys are
    never returned, only whether one is saved (same convention as Social OAuth Apps/Platform Keys)."""
    from app.models.models import DataSource

    _who(request)
    async with AsyncSessionLocal() as db:
        rows = (await db.execute(select(DataSource).order_by(DataSource.created_at))).scalars().all()
    return {"sources": [_data_source_out(r) for r in rows]}


class DataSourceBody(BaseModel):
    name: str
    kind: str  # api | scrape
    baseUrl: str = ""
    authType: str = "none"
    apiKey: str = ""  # blank on an edit keeps the existing key
    lookupApiKey: str = ""  # a second key for users' register look-ups; blank keeps the saved one
    clearLookupKey: bool = False
    config: Dict[str, Any] = {}
    providesFields: List[str] = []
    maxConcurrentRequests: int = 2
    minDelayMs: int = 1000
    status: str = "active"


@router.post("/data-sources")
async def create_data_source(body: DataSourceBody, request: Request):
    from app.models.models import DataSource

    who = _admin_only(request)
    if body.kind not in ("api", "scrape"):
        raise HTTPException(status_code=400, detail="kind must be 'api' or 'scrape'.")
    async with AsyncSessionLocal() as db:
        row = DataSource(
            id=f"ds_{uuid.uuid4().hex[:16]}", name=body.name.strip(), kind=body.kind, base_url=body.baseUrl.strip(),
            auth_type=body.authType, api_key=body.apiKey.strip(), config=_config_with_lookup_key(body.config, {}, body.lookupApiKey, False),
            provides_fields=body.providesFields,
            max_concurrent_requests=max(1, body.maxConcurrentRequests), min_delay_ms=max(0, body.minDelayMs),
            run_state="idle", status=body.status, updated_by=who.get("name") or who.get("email") or "",
        )
        db.add(row)
        await db.commit()
        return _data_source_out(row)


async def _get_data_source(db, source_id: str):
    from app.models.models import DataSource

    row = (await db.execute(select(DataSource).where(DataSource.id == source_id))).scalars().first()
    if not row:
        raise HTTPException(status_code=404, detail="That data source doesn't exist.")
    return row


@router.put("/data-sources/{source_id}")
async def update_data_source(source_id: str, body: DataSourceBody, request: Request):
    who = _admin_only(request)
    async with AsyncSessionLocal() as db:
        row = await _get_data_source(db, source_id)
        row.name, row.kind, row.base_url = body.name.strip(), body.kind, body.baseUrl.strip()
        row.auth_type, row.config = body.authType, _config_with_lookup_key(body.config, row.config, body.lookupApiKey, body.clearLookupKey)
        row.provides_fields, row.status = body.providesFields, body.status
        row.max_concurrent_requests, row.min_delay_ms = max(1, body.maxConcurrentRequests), max(0, body.minDelayMs)
        if body.apiKey.strip():
            row.api_key = body.apiKey.strip()
        row.updated_by = who.get("name") or who.get("email") or ""
        await db.commit()
        return _data_source_out(row)


@router.delete("/data-sources/{source_id}")
async def delete_data_source(source_id: str, request: Request):
    _admin_only(request)
    async with AsyncSessionLocal() as db:
        row = await _get_data_source(db, source_id)
        await db.delete(row)
        await db.commit()
    return {"ok": True}


MAX_IMPORT_BYTES = int(float(os.getenv("DATA_IMPORT_MAX_GB", "20")) * (1 << 30))


def _import_file_name(name: str) -> str:
    from pathlib import Path

    from app.services.data_source_connector import FILE_EXTENSIONS

    safe = re.sub(r"[^A-Za-z0-9._-]", "_", Path(name or "").name)[:120].lstrip(".")
    if not safe or not safe.lower().endswith(FILE_EXTENSIONS):
        raise HTTPException(status_code=400, detail=f"Upload one of: {', '.join(FILE_EXTENSIONS)}.")
    return safe


def _file_out(path) -> Dict[str, Any]:
    stat = path.stat()
    return {"name": path.name, "size": stat.st_size, "modifiedAt": datetime.utcfromtimestamp(stat.st_mtime).isoformat() + "Z"}


@router.put("/data-sources/{source_id}/files")
async def upload_data_source_file(source_id: str, request: Request, name: str):
    """Receives one file as the raw request body (streamed straight to disk, never held in memory, so
    a multi-gigabyte register file is fine) into this source's uploads folder. The first upload on a
    source that has no bulk setup yet switches it to 'folder' mode, so Start imports what was uploaded."""
    from app.services import data_source_connector as connector

    _admin_only(request)
    safe = _import_file_name(name)
    async with AsyncSessionLocal() as db:
        source = await _get_data_source(db, source_id)
        if not connector.is_bulk(source):
            source.config = {**(source.config or {}), "bulk_mode": "folder"}
            await db.commit()
    folder = connector.upload_dir(source_id)
    folder.mkdir(parents=True, exist_ok=True)
    part, final, written = folder / f".{safe}.part", folder / safe, 0
    try:
        with open(part, "wb") as out:
            async for chunk in request.stream():
                written += len(chunk)
                if written > MAX_IMPORT_BYTES:
                    raise HTTPException(status_code=413, detail=f"That file is over the {MAX_IMPORT_BYTES >> 30} GB upload limit. Put it in the server's imports folder instead.")
                out.write(chunk)
        if not written:
            raise HTTPException(status_code=400, detail="The upload was empty.")
        part.replace(final)
    finally:
        if part.exists():
            part.unlink()
    async with AsyncSessionLocal() as db:
        source = await _get_data_source(db, source_id)
        if source.last_error:
            source.last_error = ""  # a new file is the fix for a refused download; the next run reports afresh
            await db.commit()
    return _file_out(final)


@router.get("/data-sources/{source_id}/files")
async def list_data_source_files(source_id: str, request: Request):
    from app.services import data_source_connector as connector

    _who(request)
    async with AsyncSessionLocal() as db:
        source = await _get_data_source(db, source_id)
    return {"files": [_file_out(f) for f in connector.local_files(source)], "uploadFolder": str(connector.upload_dir(source_id)),
            "importRoot": str(connector.IMPORT_ROOT)}


@router.delete("/data-sources/{source_id}/files/{file_name}")
async def delete_data_source_file(source_id: str, file_name: str, request: Request):
    from app.services import data_source_connector as connector

    _admin_only(request)
    target = connector.upload_dir(source_id) / _import_file_name(file_name)
    if not target.is_file():
        raise HTTPException(status_code=404, detail="That file isn't uploaded.")
    target.unlink()
    return {"ok": True}


@router.post("/data-sources/{source_id}/preview")
async def preview_data_source(source_id: str, request: Request):
    """Reads the first few rows the way an import would and shows what each would become -- the
    columns the file really has, which mapped columns were NOT found, and each row's mapped fields
    plus the derived search fields (SIC codes, postcode, size, date). Writes nothing."""
    from app.services import business_records
    from app.services import data_source_connector as connector

    _who(request)
    async with AsyncSessionLocal() as db:
        source = await _get_data_source(db, source_id)
    if not connector.is_bulk(source):
        raise HTTPException(status_code=400, detail="Preview is for bulk sources. Upload a file or set a file link, folder or paged API in the config first.")
    cfg = source.config or {}
    columns: List[str] = []
    files = connector.local_files(source) if connector.bulk_mode(source) == "folder" else []
    if files:
        try:
            columns = connector.file_columns(files[0])
        except Exception:
            columns = []
    try:
        rows = [row async for row in connector.stream_bulk_rows(source, preview_rows=5)]
    except connector.ConnectorError as err:
        return {"ok": False, "error": str(err), "columns": columns}
    except Exception as err:
        return {"ok": False, "error": f"Couldn't read it: {err}", "columns": columns}
    alias_map = cfg.get("bulk_field_map") or connector.DEFAULT_ALIAS_MAP
    have = {connector._normalize_header(c) for c in columns}
    unmatched = {}
    if columns:
        for field, aliases in alias_map.items():
            missing = [a for a in (aliases if isinstance(aliases, list) else [aliases]) if connector._normalize_header(a) not in have]
            if missing:
                unmatched[field] = missing
    out_rows = []
    for row in rows:
        mapped = {k: v for k, v in row.items() if k != "raw"}
        out_rows.append({"mapped": mapped, "derived": {k: str(v) for k, v in business_records.derive_search_fields(mapped).items()}})
    note = "" if rows else "The file was read but no row had a company name. Check the mapping below against these columns."
    return {"ok": True, "columns": columns, "unmatched": unmatched, "rows": out_rows, "note": note,
            "mode": connector.bulk_mode(source)}


class StartRunBody(BaseModel):
    queries: List[str] = []  # one search term per item -- empty/unused for a bulk-file source
    job: str = ""  # "people": read directors (and owners) from the registry for the best-ranked companies, instead of importing or searching
    limit: int = 0  # people job: how many companies to read
    share: int = 75  # people job: the share of the registry's rate limit it may use
    owners: bool = False  # people job: also read each company's owners (doubles the calls)
    extras: bool = False  # people job: also read profile, filing history, charges and insolvency, and keep every full reply
    priority: str = ""  # people job: postcode districts to read first, e.g. "BN1, BN3"; the job then carries on with everyone else
    shard_index: Optional[int] = None  # optional 0-based slice when splitting across multiple machines (e.g. 0 for server)
    shard_total: Optional[int] = None  # optional total slices (e.g. 4 for server + 3 PCs)


@router.post("/data-sources/{source_id}/start")
async def start_data_source_run(source_id: str, body: StartRunBody, request: Request):
    """Actually begins fetching. A source with bulk_index_url configured needs no `queries` at
    all -- key + URL set once is the whole setup -- and streams its provider's full published
    dataset in the background (see data_sources.run_bulk). Any other source works through
    `queries` one at a time (data_sources.run_batch). Refuses to start a second run while one is
    already active."""
    from app.services import data_sources as DS
    from app.services.data_source_connector import is_bulk

    _admin_only(request)
    async with AsyncSessionLocal() as db:
        source = await _get_data_source(db, source_id)
        bulk = is_bulk(source)
        try:
            if body.job == "people":
                run = await DS.start_people_run(db, source, limit=body.limit, share=body.share, owners=body.owners, priority=body.priority, extras=body.extras,
                                                shard_index=body.shard_index, shard_total=body.shard_total)
            else:
                run = await DS.start_run(db, source, body.queries)
        except ValueError as err:
            raise HTTPException(status_code=400, detail=str(err))
        await db.commit()
        run_id = run.id
    DS.spawn(DS.run_people(run_id) if body.job == "people" else DS.run_bulk(run_id) if bulk else DS.run_batch(run_id))
    async with AsyncSessionLocal() as db:
        return _data_source_out(await _get_data_source(db, source_id))


@router.get("/data-sources/{source_id}/people-status")
async def data_source_people_status(source_id: str, request: Request):
    """How far the people job has got across the whole register: companies read so far, and how many eligible ones are still waiting."""
    from sqlalchemy import func

    from app.core.tenancy import system_scope
    from app.models.models import BusinessRecord as B
    from app.services import data_sources as DS

    _who(request)
    async with AsyncSessionLocal() as db:
        await _get_data_source(db, source_id)
        with system_scope():
            read = (await db.execute(select(func.count()).select_from(B).where(B.people_checked_at.isnot(None)))).scalar() or 0
            with_people = (await db.execute(select(func.count()).select_from(B).where(B.people_checked_at.isnot(None), B.officers.isnot(None),
                                                                                    func.json_array_length(B.officers) > 0))).scalar() or 0
            waiting = (await db.execute(select(func.count()).select_from(DS._people_todo(set()).order_by(None).subquery()))).scalar() or 0
            full_read = (await db.execute(select(func.count()).select_from(B).where(B.registry_read_at.isnot(None)))).scalar() or 0
        from app.services.connector_catalog import STATS_KEY
        from app.services.credits import _get_doc, _put_doc

        doc = await _get_doc(db, STATS_KEY)
        if doc:
            await _put_doc(db, STATS_KEY, {**doc, "people": int(read)})
            await db.commit()
    return {"read": read, "withPeople": with_people, "waiting": waiting, "fullRead": full_read}


@router.post("/data-sources/{source_id}/{action}")
async def control_data_source(source_id: str, action: str, request: Request):
    """pause/resume/stop drive the run started above (see data_sources.py); test does a live
    one-off search right now, so staff can confirm a key/config actually works without starting
    a full run."""
    _admin_only(request)
    if action not in ("pause", "resume", "stop", "test"):
        raise HTTPException(status_code=404, detail="Unknown action.")
    async with AsyncSessionLocal() as db:
        row = await _get_data_source(db, source_id)
        if action == "test":
            from app.services import data_source_connector as connector

            return await connector.test_connection(row)
        from app.services import data_sources as DS

        fn = {"pause": DS.pause_run, "resume": DS.resume_run, "stop": DS.stop_run}[action]
        run = await fn(db, row)
        if not run:
            raise HTTPException(status_code=400, detail=f"No run to {action} for this source.")
        if action != "resume":
            row.last_error = ""
        await db.commit()
        return _data_source_out(row)


@router.get("/business-records")
async def list_business_records(request: Request, q: str = "", limit: int = 100, offset: int = 0):
    """The shared store's own table view -- search by name, domain, registration number,
    industry, region, email or phone, to check whether a company is actually in there (and from
    which source/confidence tier) when a user says they didn't get an answer for it. `total` is
    how many match the current search (not the whole table), for paging through it."""
    from app.services import business_records

    _who(request)
    async with AsyncSessionLocal() as db:
        limit = max(1, min(limit, 500))
        rows = await business_records.admin_search(db, q, limit=limit, offset=max(0, offset))
        total = await business_records.admin_count(db, q)
    return {"records": [business_records.as_dict(r) for r in rows], "total": total, "limit": limit, "offset": max(0, offset)}


@router.get("/data-sources/{source_id}/runs")
async def list_data_source_runs(source_id: str, request: Request, limit: int = 20):
    from app.models.models import DataSourceRun

    _who(request)
    async with AsyncSessionLocal() as db:
        await _get_data_source(db, source_id)
        rows = (await db.execute(
            select(DataSourceRun).where(DataSourceRun.source_id == source_id)
            .order_by(DataSourceRun.started_at.desc()).limit(max(1, min(limit, 100)))
        )).scalars().all()
    return {"runs": [{
        "id": r.id, "status": r.status, "recordsFound": r.records_found, "recordsNew": r.records_new,
        "recordsUpdated": r.records_updated, "errorMessage": r.error_message or "",
        "total": (r.cursor or {}).get("total") or 0, "currentQuery": (r.cursor or {}).get("current") or "",
        "job": (r.cursor or {}).get("job") or "", "failed": (r.cursor or {}).get("failed") or 0, "waiting": (r.cursor or {}).get("waiting") or "", "note": (r.cursor or {}).get("note") or "",
        "owners": bool((r.cursor or {}).get("owners")),
        "startedAt": r.started_at.isoformat() + "Z" if r.started_at else None,
        "finishedAt": r.finished_at.isoformat() + "Z" if r.finished_at else None,
    } for r in rows]}


# ── Logs ────────────────────────────────────────────────────────────────────
@router.get("/logs")
async def logs(request: Request, org_id: str = "", limit: int = 200):
    _who(request)
    limit = max(1, min(limit, 500))
    async with AsyncSessionLocal() as db:
        cols = "id, org_id, subsystem, process_name, level, message, created_at"
        if not await _has(db, "process_logs", "created_at"):
            return []
        q = f"SELECT {cols} FROM process_logs " + ("WHERE org_id = :o " if org_id else "") + "ORDER BY created_at DESC LIMIT :l"
        rows = (await db.execute(text(q), {"o": org_id, "l": limit})).all()
    return [{"id": r[0], "orgId": r[1], "subsystem": r[2], "process": r[3], "level": r[4], "message": r[5],
             "at": r[6].isoformat() if r[6] else None} for r in rows]


# ── Staff users ─────────────────────────────────────────────────────────────
class StaffBody(BaseModel):
    email: str
    name: str = ""
    role: str = "staff_support"
    password: str = ""


INVITE_TTL_S = 7 * 24 * 3600


def _fingerprint(s) -> str:
    import hashlib

    return hashlib.sha256((s.hashed_password or "").encode()).hexdigest()[:16]


async def _send_invite(s, inviter: str) -> Dict[str, Any]:
    from app.core.mailer import configured, render, send_account_email
    from app.core.security import _encode

    if not configured():
        return {"emailSent": False, "emailError": "The system mailbox is not set up yet (Platform > Mailbox)."}
    import html

    link = f"{(settings.PUBLIC_BASE_URL or '').rstrip('/')}/admin/set-password?t={_encode({'typ': 'staff_invite', 'sub': s.id, 'fp': _fingerprint(s)}, INVITE_TTL_S)}"
    role = "an admin" if s.role == "staff_admin" else "support staff (view only)"
    subject = "You have been added to the Outreach by Aivhub owner portal"
    msg = render(subject, [
        f"Hi {html.escape(s.name)}," if s.name else "Hi,",
        f"{html.escape(inviter or 'A colleague')} added you as {role} in the Outreach by Aivhub owner portal.",
        f"Choose your password with the button below, then sign in with <strong>{html.escape(s.email)}</strong>. "
        "The first time you sign in you will set up a code from an authenticator app.",
    ], {"label": "Choose your password", "url": link},
        note="The link works for 7 days and only once. If you were not expecting this, ignore this email.",
        reason="You are getting this because a staff admin added you to the Outreach owner portal.")
    out = await send_account_email(s.email, subject, msg["html"], msg["text"])
    return {"emailSent": bool(out.get("ok")), "emailError": "" if out.get("ok") else out.get("error", "")}


class InviteAccept(BaseModel):
    token: str
    password: str


@router.post("/invite/accept")
async def accept_invite(body: InviteAccept, request: Request):
    from app.models.models import StaffUser

    key = f"invite|{request.client.host if request.client else '?'}"
    if _limited(key):
        raise HTTPException(status_code=429, detail="Too many attempts. Try again in 15 minutes.")
    claims = decode_token(body.token, "staff_invite")
    problem = password_problem(body.password)
    if problem:
        raise HTTPException(status_code=400, detail=problem)
    async with AsyncSessionLocal() as db:
        s = (await db.execute(select(StaffUser).where(StaffUser.id == claims["sub"]))).scalars().first() if claims else None
        if not s or not s.is_active or claims.get("fp") != _fingerprint(s):
            _FAILS[key].append(time.time())
            raise HTTPException(status_code=400, detail="This link has expired or was already used. Ask a staff admin to send a new one.")
        s.hashed_password = hash_password(body.password)
        await db.commit()
        return {"ok": True, "email": s.email}


@router.get("/staff")
async def list_staff(request: Request):
    from app.models.models import StaffUser

    _who(request)
    async with AsyncSessionLocal() as db:
        rows = (await db.execute(select(StaffUser).order_by(StaffUser.created_at))).scalars().all()
    return [{"id": s.id, "email": s.email, "name": s.name, "role": s.role, "active": bool(s.is_active),
             "twoFactor": bool(s.totp_enabled), "lastLoginAt": s.last_login_at.isoformat() if s.last_login_at else None} for s in rows]


@router.post("/staff")
async def add_staff(body: StaffBody, request: Request):
    from app.models.models import StaffUser

    me_ = _admin_only(request)
    email = body.email.strip().lower()
    if "@" not in email or body.role not in ("staff_admin", "staff_support"):
        raise HTTPException(status_code=400, detail="Enter an email and a role.")
    if body.password:
        problem = password_problem(body.password)
        if problem:
            raise HTTPException(status_code=400, detail=problem)
    async with AsyncSessionLocal() as db:
        if (await db.execute(select(StaffUser).where(func.lower(StaffUser.email) == email))).scalars().first():
            raise HTTPException(status_code=400, detail="That email is already staff.")
        s = StaffUser(id=f"stf_{uuid.uuid4().hex[:10]}", email=email, name=body.name.strip()[:80], role=body.role,
                      hashed_password=hash_password(body.password or uuid.uuid4().hex))
        db.add(s)
        await db.commit()
        sent = await _send_invite(s, me_.get("name") or me_.get("email") or "")
    return {"id": s.id, "email": s.email, "role": s.role, **sent}


@router.delete("/staff/{staff_id}")
async def remove_staff(staff_id: str, request: Request):
    from app.models.models import StaffUser

    me_ = _admin_only(request)
    if staff_id == me_["staff_id"]:
        raise HTTPException(status_code=400, detail="You cannot remove your own account.")
    async with AsyncSessionLocal() as db:
        s = (await db.execute(select(StaffUser).where(StaffUser.id == staff_id))).scalars().first()
        if not s:
            raise HTTPException(status_code=404, detail="Staff user not found.")
        await db.delete(s)
        await db.commit()
    logger.info("Staff %s removed %s", me_["email"], s.email)
    return {"ok": True}


@router.post("/staff/{staff_id}/invite")
async def resend_invite(staff_id: str, request: Request):
    from app.models.models import StaffUser

    me_ = _admin_only(request)
    async with AsyncSessionLocal() as db:
        s = (await db.execute(select(StaffUser).where(StaffUser.id == staff_id))).scalars().first()
        if not s:
            raise HTTPException(status_code=404, detail="Staff user not found.")
        return await _send_invite(s, me_.get("name") or me_.get("email") or "")


class StaffPatch(BaseModel):
    active: Optional[bool] = None
    role: Optional[str] = None
    reset2fa: bool = False


@router.patch("/staff/{staff_id}")
async def patch_staff(staff_id: str, body: StaffPatch, request: Request):
    from app.models.models import StaffUser

    me_ = _admin_only(request)
    async with AsyncSessionLocal() as db:
        s = (await db.execute(select(StaffUser).where(StaffUser.id == staff_id))).scalars().first()
        if not s:
            raise HTTPException(status_code=404, detail="Staff user not found.")
        if s.id == me_["staff_id"] and (body.active is False or (body.role and body.role != "staff_admin")):
            raise HTTPException(status_code=400, detail="You cannot remove your own admin access.")
        if body.active is not None:
            s.is_active = body.active
        if body.role in ("staff_admin", "staff_support"):
            s.role = body.role
        if body.reset2fa:
            s.totp_enabled, s.totp_secret_sealed = False, ""
        await db.commit()
    return {"ok": True}


# ── Platform Balances ───────────────────────────────────────────────────────
class ChecklistItem(BaseModel):
    id: str
    name: str
    alert_configured: bool = False
    threshold: str = ""
    notes: str = ""


class ChecklistBody(BaseModel):
    checklist: List[ChecklistItem]


@router.get("/platform-balances")
async def get_platform_balances(request: Request):
    """Live provider balances (Telnyx, DeepSeek) and manual spend-alert status."""
    from app.services.platform_balances import get_platform_balances_overview

    _who(request)
    async with AsyncSessionLocal() as db:
        return await get_platform_balances_overview(db)


@router.post("/platform-balances/checklist")
async def update_balance_checklist(body: ChecklistBody, request: Request):
    """Save staff updates to non-pollable spend alerts checklist."""
    from app.services.platform_balances import save_checklist_state

    _admin_only(request)
    async with AsyncSessionLocal() as db:
        return await save_checklist_state(db, [item.model_dump() for item in body.checklist])



# ── Customers' API keys and webhooks (staff can look and switch off; secrets are never shown) ──
@router.get("/developer-access")
async def developer_access(request: Request, org_id: str = ""):
    """Every customer API key and webhook, or one customer's. Never includes a secret."""
    _who(request)
    where = "WHERE k.org_id = :o" if org_id else ""
    params = {"o": org_id} if org_id else {}
    async with AsyncSessionLocal() as db:
        keys = (await db.execute(text(
            "SELECT k.id, k.org_id, o.name, k.name, k.prefix, k.scopes, k.is_active, k.last_used_at, k.created_at, k.expires_at "
            f"FROM api_keys k LEFT JOIN organizations o ON o.id = k.org_id {where} ORDER BY k.created_at DESC NULLS LAST LIMIT 500"), params)).all()
        hooks = (await db.execute(text(
            "SELECT w.id, w.org_id, o.name, w.url, w.description, w.events, w.is_active, w.last_delivery_at, w.last_delivery_status "
            f"FROM webhook_endpoints w LEFT JOIN organizations o ON o.id = w.org_id {where.replace('k.', 'w.')} "
            "ORDER BY w.created_at DESC NULLS LAST LIMIT 500"), params)).all()
    iso = lambda d: d.isoformat() if d else None  # noqa: E731
    return {
        "keys": [{"id": r[0], "orgId": r[1], "orgName": r[2], "name": r[3], "prefix": r[4], "scopes": r[5] or [],
                  "active": bool(r[6]), "lastUsedAt": iso(r[7]), "createdAt": iso(r[8]), "expiresAt": iso(r[9])} for r in keys],
        "webhooks": [{"id": r[0], "orgId": r[1], "orgName": r[2], "url": r[3], "description": r[4] or "", "events": r[5] or [],
                      "active": bool(r[6]), "lastDeliveryAt": iso(r[7]), "lastDeliveryStatus": r[8]} for r in hooks],
    }


@router.post("/developer-access/keys/{key_id}/revoke")
async def revoke_customer_key(key_id: str, request: Request):
    """Switch a customer's API key off at once (the customer can see it is off; the record stays)."""
    from app.core.auth_middleware import forget_api_keys

    staff = _admin_only(request)
    async with AsyncSessionLocal() as db:
        res = await db.execute(text("UPDATE api_keys SET is_active = FALSE WHERE id = :i"), {"i": key_id})
        await db.commit()
    if not res.rowcount:
        raise HTTPException(status_code=404, detail="Key not found.")
    forget_api_keys()
    logger.info(f"[admin] staff {staff.get('email')} revoked api key {key_id}")
    return {"id": key_id, "active": False}


@router.post("/developer-access/webhooks/{webhook_id}/disable")
async def disable_customer_webhook(webhook_id: str, request: Request):
    staff = _admin_only(request)
    async with AsyncSessionLocal() as db:
        res = await db.execute(text("UPDATE webhook_endpoints SET is_active = FALSE WHERE id = :i"), {"i": webhook_id})
        await db.commit()
    if not res.rowcount:
        raise HTTPException(status_code=404, detail="Webhook not found.")
    logger.info(f"[admin] staff {staff.get('email')} disabled webhook {webhook_id}")
    return {"id": webhook_id, "active": False}
