"""Sign-in check for every HTTP request and WebSocket.

Every path needs a valid access token except the public list below: carrier and provider
webhooks (each checks its own signature), signed email links, the OAuth return page, images
that social networks fetch, and the public legal pages. On top of being signed in, a path
that belongs to a section needs the right level in it (see app.core.permissions).

The token comes from "Authorization: Bearer ...". Browsers cannot set that header on
<audio src>, file downloads or WebSockets, so for GET requests and WebSockets it may also come
from the "access_token" query parameter.
"""
from __future__ import annotations

import json
import logging
import os
import re
import time
from typing import Any, Dict, Optional, Tuple
from urllib.parse import parse_qs

from app.core import permissions as P
from app.core.security import decode_token

logger = logging.getLogger("auth")

_OPT_API = r"^/(?:api/)?"
PUBLIC_HTTP = [re.compile(p) for p in (
    r"^/$",
    r"^/health$",
    r"^/(privacy|privacy-policy|terms|terms-of-service|data-deletion|build-with-outreach)$",
    _OPT_API + r"auth/(login|refresh|signup|signup-config|pricing|verify-email|resend-verification|forgot-password|reset-password)$",
    _OPT_API + r"auth/firebase$",  # Google sign-in through Firebase
    _OPT_API + r"auth/linkedin/(start|callback)$",  # Sign in with LinkedIn (existing accounts only)
    _OPT_API + r"brand$",  # the look of a white-label sign-in page, by host name (never returns policy)
    # Carrier / provider webhooks (verified by their own signatures inside the handlers)
    _OPT_API + r"sip-webhook/?$",
    _OPT_API + r"sip-webhook/(test|health)$",
    _OPT_API + r"sip/webhook$",
    _OPT_API + r"telnyx-assistant/(call-control|call-event|tools?/[^/]+)$",
    _OPT_API + r"calls/(telnyx|twilio)/[^/]+$",
    _OPT_API + r"human-calls/events$",  # Telnyx's call events for browser calls (signature checked in the handler)
    _OPT_API + r"twilio/(voice|inbound)$",
    _OPT_API + r"(vapi|retell|custom-voice|livekit)/webhook$",
    _OPT_API + r"telnyx/(webhook|messaging-webhook)$",
    _OPT_API + r"webhooks/ticketing$",  # AIV Support help desk; HMAC checked in the handler
    _OPT_API + r"billing/webhook$",  # Stripe-signed; checked in the handler  # Ed25519-signed; checked in the handlers
    # Signed links in emails and the social OAuth return page
    _OPT_API + r"scheduler/(review|schedule-extend|report-view|post-results-view)$",
    _OPT_API + r"l/[A-Za-z0-9]{4,12}$",  # tracked short links in published posts
    _OPT_API + r"f/[A-Za-z0-9_-]{16,64}(/(page|config|submit))?$",  # a published web form: its page, and posting an answer
    _OPT_API + r"v/st_[A-Za-z0-9]{8,32}/(t\.js|hit|form)$",  # the website visitor snippet, its page-view beacon and the answers from the site's own forms
    _OPT_API + r"crm/(salesforce|hubspot)/callback$",  # the CRM's sign-in page sends the person back here (the signed state names the organisation)
    _OPT_API + r"email/u/[A-Za-z0-9_.-]+$",  # unsubscribe links in cold emails (signed)
    _OPT_API + r"email/o/[A-Za-z0-9_.-]+$",  # the open marker in a cold email (signed)
    _OPT_API + r"hooks/person-phone/[A-Za-z0-9_.-]+$",  # the licensed data's answer to a phone request (signed token)
    _OPT_API + r"mail/[us]/[A-Za-z0-9_.-]+$",  # unsubscribe links in our own system emails (signed)
    _OPT_API + r"legal/(business-data|opt-out|opt-out/confirm/[A-Za-z0-9_.-]+)$",  # notice and opt-out for people in the business data
    _OPT_API + r"docs/partners(/(start|embed|api|snippets))?$",  # the partner guides, readable without an account
    _OPT_API + r"scheduler/oauth/[^/]+/callback$",
    _OPT_API + r"scheduler/oauth/[^/]+/(deauthorize|data-deletion|deletion-status)$",  # Meta's callbacks; signature checked in the handler
    _OPT_API + r"meeting-links/[^/]+/callback$",  # return page; the signed state names the organisation
    _OPT_API + r"p/[A-Za-z0-9_.\-]+$",  # preview pages: the signed link is the sign-in
    _OPT_API + r"embed/sessions$",  # a partner's server, with its secret key (checked in the handler)
    _OPT_API + r"embed/connect-sessions$",  # the same, to start linking one of its users
    _OPT_API + r"embed/links/[^/]+(/key)?$",  # the same, to look up the account linked to one of its users, or get its API key
    _OPT_API + r"embed/connect/(info|login|signup|resume|forget)$",  # the connect screen; a connect token from the partner's server is the sign-in
    _OPT_API + r"embed/frame-policy$",  # asked by our web server, which sets the embed page's frame rule
    # Images social networks and email clients fetch
    _OPT_API + r"scheduler/media/[^/]+$",
    r"^/media/generated/",
    r"^/media/avatars/[0-9a-f]{32}\.jpg$",  # profile photos: the name is a random token
)]
if os.getenv("EXPOSE_API_DOCS", "true").lower() in ("1", "true", "yes"):
    PUBLIC_HTTP += [re.compile(_OPT_API + r"(docs|redoc)(/|$)"), re.compile(_OPT_API + r"openapi\.json$")]

PUBLIC_WS = [re.compile(r"^/ws/media-stream$")]  # carrier audio stream

# Query-string tokens (?access_token=) are permitted ONLY for browser contexts that cannot
# attach custom Authorization headers (<audio src>, file downloads, and WebSockets).
QUERY_TOKEN_ALLOWED = re.compile(
    _OPT_API + r"(?:calls/[^/]+/recording(?:/download)?|human-calls/call_[a-f0-9]+/audio|calcom/bookings/[^/]+/ics|scheduler/media/[^/]+|media/.*)"
)

# Developer API keys reach the public /v1 API only, never the app's own endpoints (team,
# billing, key management ...). Set API_KEY_V1_ONLY=false to lift this while investigating.
API_KEY_V1_ONLY = os.getenv("API_KEY_V1_ONLY", "true").lower() in ("1", "true", "yes")
_V1_PATH = re.compile(r"^/v1(/|$)")


def key_may_use(rel_path: str, websocket: bool = False) -> bool:
    """Whether a developer API key may call this path."""
    if not API_KEY_V1_ONLY:
        return True
    return not websocket and bool(_V1_PATH.match(rel_path))

STAFF_API = re.compile(_OPT_API + r"admin-api(/|$)")


def platform_org() -> str:
    """The platform record holding Outreach's provider keys (not a company; see core/platform)."""
    from app.core.platform import platform_org_id

    return platform_org_id()


# Carrier webhooks: the organisation is found from the phone numbers in the request.
CARRIER_WEBHOOK = re.compile(_OPT_API + r"(sip-webhook|sip/webhook|telnyx-assistant/|telnyx/messaging-webhook|calls/(telnyx|twilio)/|twilio/)")
_PHONE_RE = re.compile(r"\+\d{8,15}")


async def _carrier_webhook_in_org(app, scope, receive, send):
    """Read the body once, find which organisation owns a number in it, and run the handler
    inside that organisation. Unknown numbers keep the default organisation."""
    from urllib.parse import unquote

    from app.core.tenancy import org_scope

    chunks = []
    more = True
    while more:
        msg = await receive()
        if msg["type"] != "http.request":
            break
        chunks.append(msg.get("body", b""))
        more = msg.get("more_body", False)
    body = b"".join(chunks)
    org = None
    try:
        text_body = unquote(body[:20000].decode("utf-8", errors="ignore"))
        numbers = list(dict.fromkeys(_PHONE_RE.findall(text_body)))[:6]
        if numbers:
            from app.services.numbers import org_for_numbers

            org = await org_for_numbers(*numbers)
    except Exception as err:
        logger.debug(f"[auth] webhook org lookup skipped: {err}")

    sent = False

    async def replay():
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": body, "more_body": False}
        return await receive()

    if org:
        with org_scope(org):
            return await app(scope, replay, send)
    return await app(scope, replay, send)

# POST /v1/run needs a key, except the few `auth` actions a partner's sign-up and login pages call (see public_api/partner_auth.py).
_V1_RUN = re.compile(r"^/v1/run$")
_ANON_RUN_MAX = 64 * 1024


async def _anonymous_run(app, scope, receive, send):
    """A /v1/run call without a key: let it through only when it is one of the public `auth` actions; read the body once and replay it."""
    from app.public_api.partner_auth import PUBLIC_ACTIONS

    chunks, size, more = [], 0, True
    while more:
        msg = await receive()
        if msg["type"] != "http.request":
            break
        chunks.append(msg.get("body", b""))
        size += len(chunks[-1])
        more = msg.get("more_body", False)
        if size > _ANON_RUN_MAX:
            return await _deny(scope, receive, send, 413, "That request is too large.", code="too_large")
    body = b"".join(chunks)
    try:
        doc = json.loads(body or b"{}")
    except ValueError:
        doc = None
    if not (isinstance(doc, dict) and doc.get("plugin") == "auth" and doc.get("action") in PUBLIC_ACTIONS):
        return await _deny(scope, receive, send, 401, "Sign in required.")
    sent = False

    async def replay():
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": body, "more_body": False}
        return await receive()

    return await app(scope, replay, send)


# operator id -> (expires_at, context). Short cache so role changes apply within seconds.
_CTX_CACHE: Dict[str, Tuple[float, Optional[Dict[str, Any]]]] = {}
_CTX_TTL_S = 20.0


def forget(operator_id: Optional[str] = None) -> None:
    """Drop cached access so a change (role, disable, logout) applies at once."""
    if operator_id is None:
        _CTX_CACHE.clear()
    else:
        _CTX_CACHE.pop(operator_id, None)


def is_public(path: str, websocket: bool = False) -> bool:
    rules = PUBLIC_WS if websocket else PUBLIC_HTTP
    return any(r.search(path) for r in rules)


def api_path(path: str) -> str:
    return path[4:] if path.startswith("/api/") else path


async def load_context(operator_id: str, session_id: str) -> Optional[Dict[str, Any]]:
    now = time.time()
    hit = _CTX_CACHE.get(operator_id)
    if hit and hit[0] > now and hit[1] and session_id in hit[1].get("_sessions", ()):
        return hit[1]
    from datetime import datetime

    from sqlalchemy.future import select

    from app.core.accounts import access_detail, org_of
    from app.database import AsyncSessionLocal
    from app.models.models import AuthSession, Operator

    async with AsyncSessionLocal() as db:
        op = (await db.execute(select(Operator).where(Operator.id == operator_id))).scalars().first()
        if not op or op.is_active is False:
            _CTX_CACHE[operator_id] = (now + _CTX_TTL_S, None)
            return None
        from sqlalchemy import text as _text

        org_status = (await db.execute(_text("SELECT status FROM organizations WHERE id = :i"), {"i": org_of(op)})).scalar()
        if org_status == "suspended":  # staff suspended the organisation: everyone is signed out
            _CTX_CACHE[operator_id] = (now + _CTX_TTL_S, None)
            return None
        live = (await db.execute(
            select(AuthSession.id).where(
                AuthSession.operator_id == operator_id,
                AuthSession.revoked_at.is_(None),
                AuthSession.expires_at > datetime.utcnow(),
            )
        )).scalars().all()
        if session_id not in live:
            return None
        is_admin, perms, roles, access_off = await access_detail(db, op)
        ctx = {
            "access_off": access_off,
            "operator_id": op.id,
            "username": op.username,
            "name": op.name,
            "email": op.email or "",
            "org_id": org_of(op),
            "is_admin": is_admin,
            "perms": perms,
            "roles": [r.name for r in roles],
            "must_change_password": bool(op.must_change_password),
            "_sessions": set(live),
        }
    _CTX_CACHE[operator_id] = (now + _CTX_TTL_S, ctx)
    return ctx


def _token_from(scope) -> str:
    for name, value in scope.get("headers") or []:
        if name == b"authorization":
            v = value.decode("latin-1")
            if v.lower().startswith("bearer "):
                return v[7:].strip()
            return v.strip()
        if name in (b"x-api-key", b"api-key"):
            return value.decode("latin-1").strip()
    qs = parse_qs((scope.get("query_string") or b"").decode("latin-1"))
    return (qs.get("access_token") or [""])[0]


class AuthMiddleware:
    def __init__(self, app):
        self.app = app

    async def _staff(self, scope, receive, send, path: str, method: str):
        """The admin portal API: staff tokens only (never client tokens), all organisations visible."""
        from app.core.tenancy import system_scope

        rel = api_path(path)
        if method == "OPTIONS" or re.match(r"^/admin-api/(login|2fa/confirm|invite/accept)$", rel):
            with system_scope():
                return await self.app(scope, receive, send)
        headers = dict(scope.get("headers") or [])
        auth = headers.get(b"authorization", b"").decode()
        token = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
        staff = await _staff_ctx(token)
        if not staff:
            return await _deny(scope, receive, send, 401, "Staff sign-in required.")
        scope.setdefault("state", {})["staff"] = staff
        with system_scope():
            return await self.app(scope, receive, send)

    async def __call__(self, scope, receive, send):
        kind = scope.get("type")
        if kind not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        path = scope.get("path") or "/"
        websocket = kind == "websocket"
        method = "GET" if websocket else scope.get("method", "GET")
        if not websocket and STAFF_API.match(path):
            return await self._staff(scope, receive, send, path, method)
        if method == "OPTIONS" or is_public(path, websocket):
            if not websocket and method == "POST" and CARRIER_WEBHOOK.search(path):
                return await _carrier_webhook_in_org(self.app, scope, receive, send)
            return await self.app(scope, receive, send)

        if not websocket and method == "POST" and _V1_RUN.match(api_path(path)) and not _has_bearer(scope):
            return await _anonymous_run(self.app, scope, receive, send)

        has_auth_header = _has_bearer(scope)
        token = _token_from(scope)
        if not has_auth_header:
            # Query-string tokens are accepted ONLY for WebSockets and specific media/download endpoints
            if not websocket and not QUERY_TOKEN_ALLOWED.match(path):
                token = ""

        # Developer API Key Authentication (sk_live_... or sk_test_...)
        if token and (token.startswith("sk_live_") or token.startswith("sk_test_")):
            key_ctx = await _api_key_ctx(token)
            if not key_ctx:
                return await _deny(scope, receive, send, 401, "Invalid, revoked, or expired API key.", code="invalid_api_key")
            if not key_may_use(api_path(path), websocket):
                return await _deny(scope, receive, send, 403, "API keys can only be used with the /v1 API.", code="key_not_allowed")
            scope.setdefault("state", {})["auth"] = key_ctx
            scope.setdefault("state", {})["api_key"] = key_ctx
            from app.core.tenancy import actor_scope, org_scope, route_scope
            with org_scope(key_ctx["org_id"]), actor_scope(key_ctx.get("operator_id") or ""), route_scope(method, path):
                return await self.app(scope, receive, send)

        if token and not websocket:
            from app.services import embed as EM

            emb = await EM.context(token)
            if emb and _V1_PATH.match(api_path(path)):
                # A connected person's page calling the one public endpoint: it is treated like that account's API key for this
                # partner, limited to the actions of its own screen and to the partner's listed web addresses.
                origin = next((v.decode("latin-1") for n, v in (scope.get("headers") or []) if n == b"origin"), "")
                v1 = await EM.v1_context(emb, origin, method)
                if isinstance(v1, str):
                    return await _deny(scope, receive, send, 403, v1, code="embed_run_refused")
                scope.setdefault("state", {})["auth"] = v1
                scope.setdefault("state", {})["api_key"] = v1
                from app.core.tenancy import actor_scope, org_scope

                with org_scope(v1["org_id"]), EM.partner_scope(None if v1.get("first_party") else v1["partner_id"]), actor_scope(v1.get("operator_id") or ""):
                    return await self.app(scope, receive, send)
            if emb:
                rel = api_path(path)
                if not EM.may_use(emb, rel, method):
                    return await _deny(scope, receive, send, 403, "This embedded page cannot use that.", code="embed_scope")
                need = P.required(rel, method)
                if need and not P.allows(emb["perms"], need[0], need[1]):
                    return await _deny(scope, receive, send, 403, "You do not have access to this.", code="forbidden", section=need[0])
                scope.setdefault("state", {})["auth"] = emb
                from app.core.tenancy import actor_scope, org_scope, scope_actor

                with org_scope(emb["org_id"]), EM.partner_scope(None if emb.get("first_party") else emb["partner_id"]), actor_scope(emb.get("operator_id") or ""), scope_actor(emb.get("operator_id") or ""):
                    return await self.app(scope, receive, send)

        claims = decode_token(token, "access") if token else None
        ctx = await load_context(claims["sub"], claims.get("sid", "")) if claims else None
        if not ctx:
            return await _deny(scope, receive, send, 401, "Sign in required.")

        rel = api_path(path)
        if ctx.get("access_off") and rel != "/auth/logout":  # every role of this person is switched off
            return await _deny(scope, receive, send, 403, "Your access has been switched off. Ask your administrator.", code="access_off")
        if ctx["must_change_password"] and not re.search(r"^/auth/(me|me/notifications|change-password|logout)$", rel):
            return await _deny(scope, receive, send, 403, "Choose a new password first.", code="password_change_required")

        if websocket:
            need = _ws_need(path)
        else:
            need = P.required(rel, method)
        if need and not P.allows(ctx["perms"], need[0], need[1]):
            return await _deny(scope, receive, send, 403, "You do not have access to this.", code="forbidden", section=need[0])

        # /scheduler/oauth/apps (POST only): the LinkedIn/Facebook/etc. developer-app Client
        # ID+Secret is one shared row per platform (social_oauth_apps has no org_id column at
        # all), so a non-platform-org write would overwrite every customer's social posting
        # setup at once. GET stays open (a masked hint only, never the secret) so any operator
        # can see whether it's already configured.
        managed = (
            (rel.startswith("/connections") and (method != "GET" or rel.startswith("/connections/telephony-hub/")))
            or (rel.startswith("/scheduler/ai-settings") and method != "GET")
            or (rel.startswith("/scheduler/oauth/apps") and method != "GET")
            or re.match(r"^/logs(/|$)", rel) is not None  # system logs: staff read them in the admin portal
        )
        if managed and ctx["org_id"] != platform_org():
            # Provider keys, AI models, engines and system logs are run by Outreach for client organisations.
            return await _deny(scope, receive, send, 403, "This is managed by the Outreach team.", code="managed_by_outreach")

        scope.setdefault("state", {})["auth"] = ctx
        # Every database session in this request runs inside the user's organisation.
        from app.core.tenancy import actor_scope, org_scope, route_scope, scope_actor

        from app.services.own_ai import choice_scope

        # The AI model this person picked on the screen (one of their organisation's own, or the built-in one); none means the default.
        picked = dict(scope.get("headers") or []).get(b"x-ai-model", b"").decode("latin-1")
        with org_scope(ctx["org_id"]), actor_scope(ctx["operator_id"]), scope_actor(ctx["operator_id"]), route_scope(method, path), choice_scope(picked):
            return await self.app(scope, receive, send)


async def _staff_ctx(token: str) -> Optional[Dict[str, Any]]:
    from sqlalchemy.future import select

    from app.core.tenancy import system_scope
    from app.database import AsyncSessionLocal
    from app.models.models import StaffUser

    claims = decode_token(token, "staff") if token else None
    if not claims:
        return None
    with system_scope():
        async with AsyncSessionLocal() as db:
            s = (await db.execute(select(StaffUser).where(StaffUser.id == claims["sub"]))).scalars().first()
    if not s or not s.is_active or not s.totp_enabled:
        return None
    return {"staff_id": s.id, "email": s.email, "name": s.name, "role": s.role}


_API_KEY_CACHE: Dict[str, Tuple[float, Dict[str, Any]]] = {}

async def _api_key_ctx(raw_key: str) -> Optional[Dict[str, Any]]:
    from datetime import datetime
    from sqlalchemy.future import select
    from app.core.security import hash_api_key
    from app.core.tenancy import system_scope
    from app.database import AsyncSessionLocal
    from app.models.models import ApiKey

    hashed = hash_api_key(raw_key)
    now = time.time()
    cached = _API_KEY_CACHE.get(hashed)
    if cached and cached[0] > now:
        return cached[1]

    with system_scope():
        async with AsyncSessionLocal() as db:
            row = (await db.execute(select(ApiKey).where(ApiKey.hashed_key == hashed))).scalars().first()
            if not row or not row.is_active:
                return None
            if row.expires_at and row.expires_at < datetime.utcnow():
                return None

            try:
                row.last_used_at = datetime.utcnow()
                await db.commit()
            except Exception:
                pass

            ctx = {
                "type": "api_key",
                "key_id": row.id,
                "org_id": row.org_id,
                "name": row.name,
                "scopes": row.scopes or ["full_access"],
                "mailbox_ids": row.mailbox_ids,
                "test": raw_key.startswith("sk_test_"),
                "operator_id": row.created_by_id or "api_client",
                "username": f"key:{row.prefix}",
                "is_admin": "full_access" in (row.scopes or []),
                "perms": {
                    "team": "none",
                    "calling": "full" if any(s in ("full_access", "voice:calls") for s in (row.scopes or [])) else "none",
                    "scheduler": "full" if any(s in ("full_access", "social:publish") for s in (row.scopes or [])) else "none",
                    "leadgen": "full" if any(s in ("full_access", "leads:search") for s in (row.scopes or [])) else "none",
                },
                "must_change_password": False,
            }
            _API_KEY_CACHE[hashed] = (now + 30.0, ctx)
            return ctx


def forget_api_keys() -> None:
    _API_KEY_CACHE.clear()


def _has_bearer(scope) -> bool:
    for n, v in (scope.get("headers") or []):
        if n in (b"authorization", b"x-api-key", b"api-key") and v.strip():
            return True
    return False


def _ws_need(path: str) -> Optional[Tuple[str, str]]:
    if path.startswith("/ws/listen/"):
        return ("calling", P.FULL)
    if path.startswith("/ws/live"):
        return ("calling", P.VIEW)
    return None


async def _deny(scope, receive, send, status: int, detail: str, code: str = "", section: str = ""):
    if scope["type"] == "websocket":
        msg = await receive()
        if msg.get("type") == "websocket.connect":
            await send({"type": "websocket.close", "code": 4401 if status == 401 else 4403})
        return
    body = json.dumps({"detail": detail, "code": code or ("unauthorized" if status == 401 else "forbidden"), "section": section}).encode()
    await send({
        "type": "http.response.start",
        "status": status,
        "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())],
    })
    await send({"type": "http.response.body", "body": body})


def current(request) -> Dict[str, Any]:
    """The signed-in user's context inside a route (set by the middleware)."""
    ctx = getattr(request.state, "auth", None) if hasattr(request, "state") else None
    if not ctx:
        from fastapi import HTTPException

        raise HTTPException(status_code=401, detail="Sign in required.")
    return ctx


class _RedactTokens:
    """Keeps access tokens from query strings (audio, downloads, WebSockets) out of the logs."""

    _re = re.compile(r"(access_token=)[^&\s\"']+")

    def filter(self, record) -> bool:
        try:
            if record.args:
                record.args = tuple(self._re.sub(r"\1[hidden]", a) if isinstance(a, str) else a for a in record.args)
            if isinstance(record.msg, str):
                record.msg = self._re.sub(r"\1[hidden]", record.msg)
        except Exception:
            pass
        return True


def install_log_redaction() -> None:
    for name in ("uvicorn.access", "uvicorn.error", "uvicorn"):
        logging.getLogger(name).addFilter(_RedactTokens())
