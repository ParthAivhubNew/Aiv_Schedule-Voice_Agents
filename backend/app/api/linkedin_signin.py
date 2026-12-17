"""Sign in with LinkedIn (OpenID Connect). Only for people who already have an Outreach account: LinkedIn's verified email must match it.
No company is created here. The signed state plus a nonce cookie stop anyone else's LinkedIn sign-in from landing in this browser."""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import time
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.models.models import Operator

router = APIRouter(prefix="/auth/linkedin", tags=["Auth"])
NONCE_COOKIE = "li_signin"
STATE_TTL = 600


def _keys():
    return os.getenv("LINKEDIN_OAUTH_CLIENT_ID", ""), os.getenv("LINKEDIN_OAUTH_CLIENT_SECRET", "")


def ready() -> bool:
    return all(_keys())


def redirect_uri() -> str:
    return f"{settings.PUBLIC_BASE_URL.rstrip('/')}/api/auth/linkedin/callback"


def _sign(body: str) -> str:
    key = hashlib.sha256(("linkedin-signin:" + (settings.SECRET_KEY or "")).encode()).digest()
    return hmac.new(key, body.encode(), hashlib.sha256).hexdigest()[:32]


def make_state(nonce: str, now: float = 0) -> str:
    body = f"{nonce}.{int(now or time.time())}"
    return f"{body}.{_sign(body)}"


def state_ok(state: str, nonce: str, now: float = 0) -> bool:
    parts = str(state or "").split(".")
    if len(parts) != 3 or not nonce or not hmac.compare_digest(parts[0], nonce):
        return False
    body = f"{parts[0]}.{parts[1]}"
    return hmac.compare_digest(parts[2], _sign(body)) and (now or time.time()) - int(parts[1]) <= STATE_TTL


def _back(reason: str = "") -> RedirectResponse:
    r = RedirectResponse(settings.PUBLIC_BASE_URL.rstrip("/") + ("/?signin=" + reason if reason else "/"))
    r.delete_cookie(NONCE_COOKIE, path="/api/auth/linkedin")
    return r


async def _branded_off(request: Request) -> bool:
    from app.api.signup import brand_signin

    branded = await brand_signin(request)
    return branded is not None and not branded.get("linkedin", branded.get("google", False))


@router.get("/start")
async def start(request: Request):
    if not ready() or await _branded_off(request):
        return _back("linkedin_off")
    nonce = secrets.token_urlsafe(16).replace(".", "")
    url = "https://www.linkedin.com/oauth/v2/authorization?" + urlencode(
        {"response_type": "code", "client_id": _keys()[0], "redirect_uri": redirect_uri(), "scope": "openid profile email", "state": make_state(nonce)})
    r = RedirectResponse(url)
    r.set_cookie(NONCE_COOKIE, nonce, max_age=STATE_TTL, httponly=True, secure=settings.PUBLIC_BASE_URL.startswith("https"), samesite="lax",
                 path="/api/auth/linkedin")
    return r


async def _linkedin_identity(code: str) -> dict:
    cid, secret = _keys()
    async with httpx.AsyncClient(timeout=15) as c:
        tok = await c.post("https://www.linkedin.com/oauth/v2/accessToken", data={
            "grant_type": "authorization_code", "code": code, "client_id": cid, "client_secret": secret, "redirect_uri": redirect_uri()})
        if tok.status_code >= 400:
            return {}
        me = await c.get("https://api.linkedin.com/v2/userinfo", headers={"Authorization": f"Bearer {tok.json().get('access_token', '')}"})
    return me.json() if me.status_code < 400 else {}


@router.get("/callback")
async def callback(request: Request, code: str = "", state: str = "", error: str = "", db: AsyncSession = Depends(get_db)):
    from fastapi import HTTPException

    from app.api.auth import set_refresh_cookie, sign_in_as

    if error or not code or not state_ok(state, request.cookies.get(NONCE_COOKIE, "")):
        return _back("linkedin_failed")
    if await _branded_off(request):
        return _back("linkedin_off")
    me = await _linkedin_identity(code)
    addr = str(me.get("email") or "").strip().lower()
    if not addr or me.get("email_verified") not in (True, "true"):
        return _back("linkedin_unverified")
    op = (await db.execute(select(Operator).where(func.lower(Operator.email) == addr))).scalars().first()
    if op is None:
        return _back("linkedin_no_account")
    try:
        out = await sign_in_as(db, op, request, method="linkedin")
    except HTTPException:
        return _back("linkedin_refused")
    r = _back()
    set_refresh_cookie(r, out["refresh_token"])
    return r
