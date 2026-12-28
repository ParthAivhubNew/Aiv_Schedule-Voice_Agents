"""OAuth 2.0 connect-flow for X, LinkedIn, Facebook, Instagram, Threads and Reddit."""
from __future__ import annotations

from app.core.schema_guard import add_column
import base64
import hashlib
import json
import logging
import os
import secrets
import time
import urllib.parse
from datetime import datetime, timedelta
from typing import Any, Dict, Optional, Tuple

import httpx
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.config import settings
from app.models.models import SocialAccount, SocialOAuthApp, SocialOAuthState
from app.services import linkedin_pages
from app.services.social_publisher import normalize_platform, test_account

logger = logging.getLogger("social_oauth")

PLATFORMS = ("linkedin", "x", "facebook", "instagram", "threads", "reddit")
# Networks with a shared app saved in the owner portal. Telegram is a bot (username + token), not a sign-in.
APP_PLATFORMS = PLATFORMS + (linkedin_pages.APP, "telegram")
PAGE_CHOICE = "linkedin_page_choice"  # a finished sign-in waiting for the user to tick which pages to connect

# Meta only accepts scopes added to your app's Use Case(s) with status "Ready for testing".
# See: https://developers.facebook.com/docs/permissions/
# Results (insights) and first comments need the *_insights / *_comments / read_insights scopes;
# accounts connected before they were added keep working and gain results after a reconnect.
SCOPES = {
    "x": "tweet.read tweet.write users.read media.write offline.access",
    "linkedin": "openid profile email w_member_social",
    "facebook": "pages_show_list,pages_read_engagement,pages_manage_posts,pages_manage_engagement,read_insights",
    "instagram": "pages_show_list,pages_read_engagement,instagram_basic,instagram_content_publish,"
                 "instagram_manage_insights,instagram_manage_comments",
    "threads": "threads_basic,threads_content_publish,threads_manage_replies,threads_manage_insights,threads_read_replies",
    # identity: who connected; submit: post and comment; read: post results and Listening searches.
    "reddit": "identity submit read",
}


def _oauth_scope(platform: str) -> str:
    """Allow env override; comma-separated scope list."""
    plat = normalize_platform(platform)
    env_key = {
        "facebook": "FACEBOOK_OAUTH_SCOPES",
        "instagram": "INSTAGRAM_OAUTH_SCOPES",
    }.get(plat)
    if env_key:
        override = (os.getenv(env_key) or "").strip()
        if override:
            return override.replace(" ", "")
    return SCOPES.get(plat, "")


def _threads_scope() -> str:
    """Listening on Threads needs threads_keyword_search, which Meta grants only after App Review.
    Asking for a permission the app lacks fails the whole login, so it is added only once
    THREADS_KEYWORD_SEARCH=true says the app has it."""
    extra = ",threads_keyword_search" if (os.getenv("THREADS_KEYWORD_SEARCH") or "").lower() in ("1", "true", "yes") else ""
    return SCOPES["threads"] + extra


def _oauth_config_id(platform: str, row_config: str = "") -> str:
    plat = normalize_platform(platform)
    saved = (row_config or "").strip()
    if saved:
        return saved
    if plat == "instagram":
        return (settings.INSTAGRAM_OAUTH_CONFIG_ID or settings.FACEBOOK_OAUTH_CONFIG_ID or "").strip()
    if plat in ("facebook", "instagram"):
        return (settings.FACEBOOK_OAUTH_CONFIG_ID or "").strip()
    return ""


async def _ensure_oauth_app_schema(db: AsyncSession) -> None:
    try:
        from sqlalchemy import text
        await add_column(db, ("ALTER TABLE social_oauth_apps ADD COLUMN IF NOT EXISTS config_id VARCHAR DEFAULT ''"))
        await db.commit()
    except Exception:
        await db.rollback()
        try:
            from sqlalchemy import text
            await db.execute(text("ALTER TABLE social_oauth_apps ADD COLUMN config_id VARCHAR DEFAULT ''"))
            await db.commit()
        except Exception:
            await db.rollback()


ENV_KEYS = {
    "x": ("X_OAUTH_CLIENT_ID", "X_OAUTH_CLIENT_SECRET"),
    "linkedin": ("LINKEDIN_OAUTH_CLIENT_ID", "LINKEDIN_OAUTH_CLIENT_SECRET"),
    linkedin_pages.APP: ("LINKEDIN_PAGE_OAUTH_CLIENT_ID", "LINKEDIN_PAGE_OAUTH_CLIENT_SECRET"),
    "facebook": ("FACEBOOK_OAUTH_CLIENT_ID", "FACEBOOK_OAUTH_CLIENT_SECRET"),
    "instagram": ("FACEBOOK_OAUTH_CLIENT_ID", "FACEBOOK_OAUTH_CLIENT_SECRET"),
    "threads": ("THREADS_OAUTH_CLIENT_ID", "THREADS_OAUTH_CLIENT_SECRET"),
    "reddit": ("REDDIT_OAUTH_CLIENT_ID", "REDDIT_OAUTH_CLIENT_SECRET"),
    "telegram": ("TELEGRAM_BOT_USERNAME", "TELEGRAM_BOT_TOKEN"),
}


def default_redirect_uri(platform: str) -> str:
    base = (settings.PUBLIC_BASE_URL or "http://127.0.0.1:8000").rstrip("/")
    return f"{base}{settings.API_PREFIX}/scheduler/oauth/{platform}/callback"


def _safe_frontend(url: str) -> str:
    u = (url or "").strip().split("#")[0].split("?")[0].rstrip("/")
    if u.startswith("http://") or u.startswith("https://"):
        return u
    return (settings.FRONTEND_URL or "http://localhost:5173").rstrip("/")


def _pkce_pair() -> Tuple[str, str]:
    verifier = secrets.token_urlsafe(48)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")
    return verifier, challenge


async def get_oauth_app(db: AsyncSession, platform: str) -> Dict[str, Any]:
    plat = normalize_platform(platform)
    lookup = plat if plat != "instagram" else "facebook"
    row = None
    res = await db.execute(select(SocialOAuthApp).where(SocialOAuthApp.platform.in_([plat, lookup])))
    rows = res.scalars().all()
    for r in rows:
        if r.platform == plat:
            row = r
            break
    if not row and plat == "instagram":
        row = next((r for r in rows if r.platform == "facebook"), None)

    client_id = (row.client_id if row else "") or ""
    client_secret = (row.client_secret if row else "") or ""
    try:
        from app.services.secret_box import open_secret
        client_secret = open_secret(client_secret)
    except Exception:
        pass
    redirect_uri = (row.redirect_uri if row else "") or ""
    row_config = ""
    if row:
        row_config = getattr(row, "config_id", None) or ""

    env_id_key, env_secret_key = ENV_KEYS.get(plat, ("", ""))
    if not client_id and env_id_key:
        client_id = getattr(settings, env_id_key, None) or os.getenv(env_id_key) or ""
    if not client_secret and env_secret_key:
        client_secret = getattr(settings, env_secret_key, None) or os.getenv(env_secret_key) or ""
    if plat == "instagram" and not client_id:
        client_id = settings.FACEBOOK_OAUTH_CLIENT_ID or ""
        client_secret = client_secret or settings.FACEBOOK_OAUTH_CLIENT_SECRET or ""
    if plat == "threads" and not client_id:
        client_id = settings.THREADS_OAUTH_CLIENT_ID or settings.FACEBOOK_OAUTH_CLIENT_ID or ""
        client_secret = client_secret or settings.THREADS_OAUTH_CLIENT_SECRET or settings.FACEBOOK_OAUTH_CLIENT_SECRET or ""

    if not redirect_uri:
        redirect_uri = default_redirect_uri(plat)
    redirect_uri = redirect_uri.strip()

    config_id = _oauth_config_id(plat, row_config)
    return {
        "platform": plat,
        "clientId": client_id.strip(),
        "clientSecret": client_secret.strip(),
        "redirectUri": redirect_uri,
        "configId": config_id,
        "configured": bool(client_id.strip() and client_secret.strip()),
        # Prefer saved redirect (set from Accounts UI) over env PUBLIC_BASE_URL
        "callbackUrl": redirect_uri or default_redirect_uri(plat),
    }


def public_app_dict(app: Dict[str, Any]) -> Dict[str, Any]:
    cid = app.get("clientId") or ""
    hint = ""
    if cid:
        hint = cid[:6] + "…" + cid[-4:] if len(cid) > 12 else cid[:4] + "…"
    callback = (app.get("redirectUri") or app.get("callbackUrl") or default_redirect_uri(app["platform"])).strip()
    return {
        "platform": app["platform"],
        "configured": app.get("configured", False),
        "clientIdHint": hint,
        "hasSecret": bool(app.get("clientSecret")),
        "redirectUri": callback,
        "callbackUrl": callback,
        "hasConfigId": bool((app.get("configId") or "").strip()),
    }


async def save_oauth_app(
    db: AsyncSession,
    platform: str,
    client_id: str,
    client_secret: str,
    redirect_uri: str = "",
    config_id: str = "",
) -> Dict[str, Any]:
    plat = normalize_platform(platform)
    await _ensure_oauth_app_schema(db)
    res = await db.execute(select(SocialOAuthApp).where(SocialOAuthApp.platform == plat))
    row = res.scalars().first()
    if not row:
        row = SocialOAuthApp(platform=plat)
        db.add(row)
    if client_id is not None:
        row.client_id = client_id.strip()
    if client_secret and not str(client_secret).startswith("••"):
        try:
            from app.services.secret_box import seal_secret, is_masked
            if not is_masked(client_secret):
                row.client_secret = seal_secret(client_secret.strip())
        except Exception:
            row.client_secret = client_secret.strip()
    if redirect_uri is not None:
        row.redirect_uri = (redirect_uri or "").strip()
    if config_id is not None and hasattr(row, "config_id"):
        row.config_id = (config_id or "").strip()
    row.updated_at = datetime.utcnow()
    await db.commit()
    return await get_oauth_app(db, plat)


async def start_oauth(db: AsyncSession, platform: str, frontend_url: str = "", partner_return: str = "") -> Dict[str, Any]:
    plat = normalize_platform(platform)
    if plat not in PLATFORMS and not (plat == linkedin_pages.APP and not partner_return):
        return {"ok": False, "error": f"Unsupported platform {plat}"}
    app = await get_oauth_app(db, plat)
    if not app["configured"]:
        return {
            "ok": False,
            "error": f"Outreach by Aivhub {plat} app is not configured. Paste Client ID + Secret once, then users can click Connect.",
            "callbackUrl": app["callbackUrl"],
        }

    verifier, challenge = _pkce_pair() if plat == "x" else ("", "")
    state_id = secrets.token_urlsafe(24)
    st = SocialOAuthState(
        id=state_id,
        platform=plat,
        code_verifier=verifier,
        # A partner's own page gets the user back at its registered return address (kept whole, with its path).
        frontend_url=(PARTNER_PREFIX + partner_return) if partner_return else _safe_frontend(frontend_url or settings.FRONTEND_URL or "http://localhost:5173"),
    )
    db.add(st)
    cutoff = datetime.utcnow() - timedelta(minutes=30)
    old = await db.execute(select(SocialOAuthState).where(SocialOAuthState.created_at < cutoff))
    for row in old.scalars().all():
        await db.delete(row)
    await db.commit()

    redirect = app["redirectUri"] or app["callbackUrl"]
    cid = app["clientId"]
    if plat == "x":
        q = {
            "response_type": "code",
            "client_id": cid,
            "redirect_uri": redirect,
            "scope": SCOPES["x"],
            "state": state_id,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
        url = "https://x.com/i/oauth2/authorize?" + urllib.parse.urlencode(q)
    elif plat in ("linkedin", linkedin_pages.APP):
        q = {
            "response_type": "code",
            "client_id": cid,
            "redirect_uri": redirect,
            "state": state_id,
            "scope": SCOPES["linkedin"] if plat == "linkedin" else linkedin_pages.SCOPES,
        }
        url = "https://www.linkedin.com/oauth/v2/authorization?" + urllib.parse.urlencode(q)
    elif plat == "threads":
        q = {
            "client_id": cid,
            "redirect_uri": redirect,
            "scope": _threads_scope(),
            "response_type": "code",
            "state": state_id,
        }
        url = "https://threads.net/oauth/authorize?" + urllib.parse.urlencode(q)
    elif plat == "reddit":
        q = {
            "client_id": cid,
            "response_type": "code",
            "state": state_id,
            "redirect_uri": redirect,
            "duration": "permanent",  # a refresh token, so the 1-hour login renews itself
            "scope": SCOPES["reddit"],
        }
        url = "https://www.reddit.com/api/v1/authorize?" + urllib.parse.urlencode(q)
    else:
        # Facebook Login for Business apps should use config_id (not scope). See Meta docs.
        config_id = app.get("configId") or _oauth_config_id(plat)
        q = {
            "client_id": cid,
            "redirect_uri": redirect,
            "state": state_id,
            "response_type": "code",
        }
        if config_id:
            q["config_id"] = config_id
        else:
            q["scope"] = _oauth_scope(plat)
        url = "https://www.facebook.com/v21.0/dialog/oauth?" + urllib.parse.urlencode(q)

    return {
        "ok": True,
        "authUrl": url,
        "state": state_id,
        "callbackUrl": redirect,
        "usesConfigId": bool((app.get("configId") or _oauth_config_id(plat))),
    }


async def _exchange_x(app, code, verifier) -> Dict[str, Any]:
    token_url = "https://api.twitter.com/2/oauth2/token"
    basic = base64.b64encode(f"{app['clientId']}:{app['clientSecret']}".encode()).decode()
    data = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": app["redirectUri"] or app["callbackUrl"],
        "code_verifier": verifier,
        "client_id": app["clientId"],
    }
    async with httpx.AsyncClient(timeout=25.0) as client:
        res = await client.post(
            token_url,
            data=data,
            headers={
                "Authorization": f"Basic {basic}",
                "Content-Type": "application/x-www-form-urlencoded",
            },
        )
        if res.status_code not in (200, 201):
            return {"ok": False, "error": f"X token {res.status_code}: {res.text[:300]}"}
        tok = res.json()
        access = tok.get("access_token") or ""
        refresh = tok.get("refresh_token") or ""
        me = await client.get(
            "https://api.twitter.com/2/users/me",
            headers={"Authorization": f"Bearer {access}"},
        )
        handle = "X"
        xid = ""
        if me.status_code == 200:
            d = (me.json() or {}).get("data") or {}
            handle = d.get("username") or d.get("name") or "X"
            xid = d.get("id") or ""
        return {
            "ok": True,
            "platform": "x",
            "access_token": access,
            "refresh_token": refresh,
            "expires_in": tok.get("expires_in"),
            "account_id": xid,
            "handle": f"@{handle}" if handle and not str(handle).startswith("@") else handle,
            "label": f"X · @{handle.lstrip('@')}",
            "extra": {"authType": "oauth2", "tokenType": tok.get("token_type")},
        }


async def _exchange_linkedin(app, code) -> Dict[str, Any]:
    async with httpx.AsyncClient(timeout=25.0) as client:
        res = await client.post(
            "https://www.linkedin.com/oauth/v2/accessToken",
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": app["redirectUri"] or app["callbackUrl"],
                "client_id": app["clientId"],
                "client_secret": app["clientSecret"],
            },
        )
        if res.status_code not in (200, 201):
            return {"ok": False, "error": f"LinkedIn token {res.status_code}: {res.text[:300]}"}
        tok = res.json()
        access = tok.get("access_token") or ""
        refresh = tok.get("refresh_token") or ""
        info = await client.get(
            "https://api.linkedin.com/v2/userinfo",
            headers={"Authorization": f"Bearer {access}"},
        )
        sub = ""
        name = "LinkedIn"
        if info.status_code == 200:
            d = info.json() or {}
            sub = d.get("sub") or ""
            name = d.get("name") or d.get("given_name") or "LinkedIn"
        return {
            "ok": True,
            "platform": "linkedin",
            "access_token": access,
            "refresh_token": refresh,
            "expires_in": tok.get("expires_in"),
            "account_id": sub,
            "handle": name,
            "label": f"LinkedIn · {name}",
            "extra": {"authType": "oauth2", "authorType": "person"},
        }


async def _begin_page_choice(db: AsyncSession, app, code: str) -> Dict[str, Any]:
    """Finish the page sign-in and keep it, sealed, until the user picks pages. start_oauth clears old ones after 30 minutes."""
    from app.services.secret_box import seal_secret

    async with httpx.AsyncClient(timeout=25.0) as client:
        res = await client.post("https://www.linkedin.com/oauth/v2/accessToken", data={
            "grant_type": "authorization_code", "code": code, "redirect_uri": app["redirectUri"] or app["callbackUrl"],
            "client_id": app["clientId"], "client_secret": app["clientSecret"]})
    if res.status_code not in (200, 201):
        return {"ok": False, "error": f"LinkedIn token {res.status_code}: {res.text[:300]}"}
    tok = res.json()
    pages, why = await linkedin_pages.list_pages(tok.get("access_token") or "")
    if why:
        return {"ok": False, "error": why}
    choice = secrets.token_urlsafe(24)
    db.add(SocialOAuthState(id=choice, platform=PAGE_CHOICE, code_verifier=seal_secret(json.dumps({
        "access": tok.get("access_token"), "refresh": tok.get("refresh_token") or "", "at": int(time.time()),
        "expires_in": tok.get("expires_in"), "pages": pages}))))
    await db.commit()
    return {"ok": True, "platform": linkedin_pages.APP, "choose": choice}


async def page_choice(db: AsyncSession, choice: str) -> Optional[Dict[str, Any]]:
    from app.services.secret_box import open_secret

    row = (await db.execute(select(SocialOAuthState).where(
        SocialOAuthState.id == choice, SocialOAuthState.platform == PAGE_CHOICE,
        SocialOAuthState.created_at >= datetime.utcnow() - timedelta(minutes=30)))).scalars().first()
    try:
        return json.loads(open_secret(row.code_verifier)) if row else None
    except ValueError:
        return None


async def connect_pages(db: AsyncSession, choice: str, data: Dict[str, Any], page_ids) -> Dict[str, SocialAccount]:
    """Save the ticked pages as LinkedIn accounts: {page id: account}. The caller commits."""
    from sqlalchemy import delete

    out = {}
    for page in data["pages"]:
        if page["id"] in page_ids:
            left = int(data["expires_in"]) - (int(time.time()) - data["at"]) if data.get("expires_in") else None
            out[page["id"]] = await upsert_oauth_account(db, {
                "ok": True, "platform": "linkedin", "access_token": data["access"], "refresh_token": data["refresh"], "expires_in": left,
                "account_id": page["id"], "handle": page["name"], "label": f"LinkedIn · {page['name']}",
                "extra": {"authType": "oauth2", "authorType": "organization", "orgId": page["id"]}})
            await db.flush()
    await db.execute(delete(SocialOAuthState).where(SocialOAuthState.id == choice))
    return out


async def _facebook_long_lived(app, short_token: str) -> str:
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            res = await client.get(
                "https://graph.facebook.com/v21.0/oauth/access_token",
                params={
                    "grant_type": "fb_exchange_token",
                    "client_id": app["clientId"],
                    "client_secret": app["clientSecret"],
                    "fb_exchange_token": short_token,
                },
            )
            if res.status_code == 200:
                return (res.json() or {}).get("access_token") or short_token
    except Exception as e:
        logger.warning(f"FB long-lived exchange failed: {e}")
    return short_token


async def _exchange_facebook(app, code, want_instagram: bool = False) -> Dict[str, Any]:
    redirect = app["redirectUri"] or app["callbackUrl"]
    async with httpx.AsyncClient(timeout=30.0) as client:
        res = await client.get(
            "https://graph.facebook.com/v21.0/oauth/access_token",
            params={
                "client_id": app["clientId"],
                "redirect_uri": redirect,
                "client_secret": app["clientSecret"],
                "code": code,
            },
        )
        if res.status_code not in (200, 201):
            return {"ok": False, "error": f"Facebook token {res.status_code}: {res.text[:300]}"}
        short = (res.json() or {}).get("access_token") or ""
        user_token = await _facebook_long_lived(app, short)
        pages = await client.get(
            "https://graph.facebook.com/v21.0/me/accounts",
            params={"fields": "id,name,access_token,instagram_business_account", "access_token": user_token},
        )
        page_list = ((pages.json() or {}).get("data") or []) if pages.status_code == 200 else []
        extras = []
        if want_instagram:
            for page in page_list:
                ig = page.get("instagram_business_account") or {}
                ig_id = ig.get("id") if isinstance(ig, dict) else None
                if not ig_id:
                    continue
                ig_tok = page.get("access_token") or user_token
                ig_info = await client.get(
                    f"https://graph.facebook.com/v21.0/{ig_id}",
                    params={"fields": "id,username,name", "access_token": ig_tok},
                )
                uname = ig_id
                if ig_info.status_code == 200:
                    uname = (ig_info.json() or {}).get("username") or (ig_info.json() or {}).get("name") or ig_id
                extras.append({
                    "ok": True,
                    "platform": "instagram",
                    "access_token": ig_tok,
                    "refresh_token": "",
                    "account_id": ig_id,
                    "handle": f"@{uname}" if uname and not str(uname).startswith("@") else uname,
                    "label": f"Instagram · @{str(uname).lstrip('@')}",
                    "extra": {"authType": "oauth2", "pageId": page.get("id")},
                })
            if extras:
                return extras[0] | {"also": extras[1:]}
            return {"ok": False, "error": "No Instagram professional account linked to a Facebook Page. Link IG to a Page, then Connect again."}

        if not page_list:
            return {
                "ok": False,
                "error": "Facebook login worked but no Page was returned. Create a Page and grant pages_manage_posts, then Connect again.",
            }
        page = page_list[0]
        extras = []
        for p in page_list[1:]:
            extras.append({
                "ok": True,
                "platform": "facebook",
                "access_token": p.get("access_token") or user_token,
                "refresh_token": "",
                "account_id": p.get("id") or "",
                "handle": p.get("name") or "",
                "label": f"Facebook · {p.get('name') or p.get('id')}",
                "extra": {"authType": "oauth2", "pageId": p.get("id")},
            })
        return {
            "ok": True,
            "platform": "facebook",
            "access_token": page.get("access_token") or user_token,
            "refresh_token": "",
            "account_id": page.get("id") or "",
            "handle": page.get("name") or "",
            "label": f"Facebook · {page.get('name') or page.get('id')}",
            "extra": {"authType": "oauth2", "pageId": page.get("id")},
            "also": extras,
        }


async def _exchange_threads(app, code) -> Dict[str, Any]:
    async with httpx.AsyncClient(timeout=25.0) as client:
        res = await client.post(
            "https://graph.threads.net/oauth/access_token",
            data={
                "client_id": app["clientId"],
                "client_secret": app["clientSecret"],
                "grant_type": "authorization_code",
                "redirect_uri": app["redirectUri"] or app["callbackUrl"],
                "code": code,
            },
        )
        if res.status_code not in (200, 201):
            return {"ok": False, "error": f"Threads token {res.status_code}: {res.text[:300]}"}
        tok = res.json() or {}
        access = tok.get("access_token") or ""
        uid = str(tok.get("user_id") or "")
        expires_in = tok.get("expires_in")
        # long-lived
        try:
            ll = await client.get(
                "https://graph.threads.net/access_token",
                params={
                    "grant_type": "th_exchange_token",
                    "client_secret": app["clientSecret"],
                    "access_token": access,
                },
            )
            if ll.status_code == 200:
                access = (ll.json() or {}).get("access_token") or access
                expires_in = (ll.json() or {}).get("expires_in") or expires_in
        except Exception:
            pass
        uname = uid
        me = await client.get(
            f"https://graph.threads.net/v1.0/{uid or 'me'}",
            params={"fields": "id,username,name", "access_token": access},
        )
        if me.status_code == 200:
            d = me.json() or {}
            uname = d.get("username") or d.get("name") or uid
            uid = d.get("id") or uid
        return {
            "ok": True,
            "platform": "threads",
            "access_token": access,
            "refresh_token": "",
            "expires_in": expires_in,
            "account_id": uid,
            "handle": f"@{uname}" if uname and not str(uname).startswith("@") else uname,
            "label": f"Threads · @{str(uname).lstrip('@')}",
            "extra": {"authType": "oauth2"},
        }


async def _exchange_reddit(app, code) -> Dict[str, Any]:
    from app.services.social_publisher import REDDIT_API, reddit_user_agent

    basic = base64.b64encode(f"{app['clientId']}:{app['clientSecret']}".encode()).decode()
    async with httpx.AsyncClient(timeout=25.0) as client:
        res = await client.post(
            "https://www.reddit.com/api/v1/access_token",
            data={"grant_type": "authorization_code", "code": code, "redirect_uri": app["redirectUri"] or app["callbackUrl"]},
            headers={"Authorization": f"Basic {basic}", "User-Agent": reddit_user_agent()},
        )
        tok = res.json() if res.status_code == 200 else {}
        access = tok.get("access_token") or ""
        if not access:
            return {"ok": False, "error": f"Reddit token {res.status_code}: {(tok.get('error') if tok else res.text[:300])}"}
        me = await client.get(f"{REDDIT_API}/api/v1/me", headers={"Authorization": f"bearer {access}", "User-Agent": reddit_user_agent()})
        name = (me.json() or {}).get("name") if me.status_code == 200 else ""
        return {
            "ok": True,
            "platform": "reddit",
            "access_token": access,
            "refresh_token": tok.get("refresh_token") or "",
            "expires_in": tok.get("expires_in"),
            "account_id": (me.json() or {}).get("id") if me.status_code == 200 else "",
            "handle": f"u/{name}" if name else "Reddit",
            "label": f"Reddit · u/{name}" if name else "Reddit",
            "extra": {"authType": "oauth2", "scope": tok.get("scope") or SCOPES["reddit"]},
        }


def _expiry_from(expires_in: Any) -> Optional[datetime]:
    """UTC moment a token stops working, from the provider's expires_in seconds; None if unknown."""
    try:
        secs = int(expires_in)
    except (TypeError, ValueError):
        return None
    return datetime.utcnow() + timedelta(seconds=secs) if secs > 0 else None


async def upsert_oauth_account(db: AsyncSession, payload: Dict[str, Any]) -> Optional[SocialAccount]:
    if not payload or not payload.get("ok"):
        return None
    plat = payload["platform"]
    account_id = payload.get("account_id") or ""
    handle = (payload.get("handle") or "").strip()
    existing = None
    if account_id:
        res = await db.execute(
            select(SocialAccount).where(SocialAccount.platform == plat, SocialAccount.account_id == account_id)
        )
        existing = res.scalars().first()
    if not existing and handle:
        res = await db.execute(
            select(SocialAccount).where(SocialAccount.platform == plat, SocialAccount.handle == handle)
        )
        # Two people or pages can share a name: a row with a different network id is another account.
        existing = next((a for a in res.scalars().all() if not account_id or not (a.account_id or "").strip()), None)
    created = False
    if not existing:
        existing = SocialAccount(id=f"soc_{plat}_{secrets.token_hex(4)}", platform=plat, extra={})
        db.add(existing)
        created = True
    existing.access_token = payload.get("access_token") or existing.access_token
    existing.refresh_token = payload.get("refresh_token") or existing.refresh_token or ""
    try:
        from app.services.social_publisher import seal_account_secrets
        seal_account_secrets(existing)
    except Exception:
        pass
    existing.expires_at = _expiry_from(payload.get("expires_in"))
    existing.account_id = account_id or existing.account_id
    existing.handle = handle or existing.handle
    existing.label = payload.get("label") or existing.label
    extra = dict(existing.extra) if isinstance(existing.extra, dict) else {}
    extra.update(payload.get("extra") or {})
    extra["connectedAt"] = int(time.time())
    extra["authType"] = extra.get("authType") or "oauth2"
    existing.extra = extra
    others = await db.execute(
        select(SocialAccount).where(SocialAccount.platform == plat, SocialAccount.id != existing.id)
    )
    other_rows = others.scalars().all()
    if created:
        existing.is_default = not other_rows
        if len(other_rows) == 1:
            other_rows[0].is_default = True
    elif not other_rows:
        existing.is_default = True
    test = await test_account(existing)
    existing.last_tested_at = datetime.utcnow().isoformat()
    if test.get("ok") or existing.access_token:
        existing.status = "connected" if test.get("ok") else "connected"
        existing.last_error = "" if test.get("ok") else (test.get("error") or "")
        if test.get("handle"):
            existing.handle = test["handle"]
        if test.get("accountId") and not existing.account_id:
            existing.account_id = test["accountId"]
    else:
        existing.status = "error"
        existing.last_error = test.get("error") or "Connected but profile test failed."
    return existing


async def state_owner(state: str) -> Tuple[str, str]:
    """(organisation, return address) behind an unguessable state value. The network's redirect carries no sign-in,
    so the state is the only thing that says whose connection this is."""
    from app.core.tenancy import system_scope
    from app.database import AsyncSessionLocal

    if not state:
        return "", ""
    with system_scope():
        async with AsyncSessionLocal() as sdb:
            row = (await sdb.execute(select(SocialOAuthState).where(SocialOAuthState.id == state))).scalars().first()
            return (row.org_id or "", row.frontend_url or "") if row else ("", "")


async def finish_oauth(db: AsyncSession, platform: str, code: str, state: str) -> Dict[str, Any]:
    from app.core.tenancy import current_org, org_scope

    plat = normalize_platform(platform)
    res = await db.execute(select(SocialOAuthState).where(SocialOAuthState.id == state))
    st = res.scalars().first()
    if not st:
        # Not visible from this session: the return from the network has no sign-in, so find the organisation from the state and finish there.
        org, _ = await state_owner(state)
        if org and org != current_org():
            from app.database import AsyncSessionLocal

            with org_scope(org):
                async with AsyncSessionLocal() as odb:
                    return await finish_oauth(odb, platform, code, state)
    # Instagram reuses the Facebook app, so its login returns on the Facebook callback URL.
    if st and plat == "facebook" and st.platform == "instagram":
        plat = "instagram"
    if not st or st.platform != plat:
        return {"ok": False, "error": "OAuth state expired. Click Connect again."}
    frontend = st.frontend_url or settings.FRONTEND_URL
    verifier = st.code_verifier or ""
    await db.delete(st)
    await db.commit()

    app = await get_oauth_app(db, plat)
    if plat == "x":
        payload = await _exchange_x(app, code, verifier)
    elif plat == "linkedin":
        payload = await _exchange_linkedin(app, code)
    elif plat == linkedin_pages.APP:
        payload = await _begin_page_choice(db, app, code)
        return {**payload, "frontend": frontend}
    elif plat == "threads":
        payload = await _exchange_threads(app, code)
    elif plat == "reddit":
        payload = await _exchange_reddit(app, code)
    elif plat == "instagram":
        payload = await _exchange_facebook(app, code, want_instagram=True)
    else:
        payload = await _exchange_facebook(app, code, want_instagram=False)

    if not payload.get("ok"):
        return {**payload, "frontend": frontend}

    acc = await upsert_oauth_account(db, payload)
    also = payload.get("also") or []
    extras = []
    for extra in also:
        extras.append(await upsert_oauth_account(db, extra))
    await db.commit()
    if acc:
        await db.refresh(acc)
    return {
        "ok": True,
        "platform": plat,
        "handle": acc.handle if acc else "",
        "accountId": acc.id if acc else "",
        "orgId": current_org(),
        "frontend": frontend,
        "extraCount": len([e for e in extras if e]),
    }


PARTNER_PREFIX = "partner|"


def partner_callback_html(ok: bool, platform: str, return_url: str, channel_id: str = "", error: str = "", kind: str = "channel", id_name: str = "channel_id") -> str:
    """The page a partner's popup lands on: tells the opener (only at the return address's own origin) and goes to the return address."""
    parts = urllib.parse.urlparse(return_url)
    origin = f"{parts.scheme}://{parts.netloc}"
    status = "connected" if ok else "error"
    safe_err = (error or "").replace("<", "").replace(">", "")[:120]
    q = {"status": status, "provider": platform or "", id_name: channel_id or ""}
    if not ok:
        q["error"] = safe_err
    dest = return_url + ("&" if parts.query else "?") + urllib.parse.urlencode(q)
    msg = json.dumps({"type": f"outreach.{kind}", "status": status, "provider": platform or "", id_name: channel_id or "", "error": safe_err}).replace("</", "<\\/")
    return f"""<!doctype html>
<html><head><meta charset="utf-8"><title>{'Connected' if ok else 'Could not connect'}</title></head>
<body style="font-family:Inter,system-ui,sans-serif;padding:40px;background:#F6F5F2;color:#12141C">
  <h2>{'Connected' if ok else 'Could not connect'} {platform}</h2>
  <p>{'You can close this window.' if ok else (safe_err or 'Please try again.')}</p>
  <script>
    try {{ if (window.opener) window.opener.postMessage({msg}, {json.dumps(origin)}); }} catch (e) {{}}
    setTimeout(function () {{ window.location.replace({json.dumps(dest)}); }}, 400);
  </script>
</body></html>"""


def callback_html(ok: bool, platform: str, handle: str = "", error: str = "", frontend: str = "", choose: str = "") -> str:
    front = (frontend or settings.FRONTEND_URL or "http://localhost:5173").rstrip("/")
    safe_err = (error or "").replace("<", "").replace(">", "")[:280]
    q = urllib.parse.urlencode(
        {
            "oauth": "ok" if ok else "err",
            "platform": platform or "",
            "handle": handle or "",
            "error": safe_err[:120],
            **({"choose": choose} if choose else {}),
        }
    )
    dest = f"{front}/scheduler/accounts?{q}"
    payload = json.dumps({
        "type": "aivhub-social-oauth",
        "ok": bool(ok),
        "platform": platform or "",
        "handle": handle or "",
        "error": safe_err,
        "choose": choose,
    })
    platform = "LinkedIn company pages" if platform == linkedin_pages.APP else platform
    title = "Now choose your" if choose else "Connected" if ok else "Could not connect"
    safe_handle = (handle or "").replace("<", "").replace(">", "")
    body = ("@" + safe_handle.lstrip("@")) if ok and safe_handle else (safe_err or "You can close this window.")
    dest_js = json.dumps(dest)
    return f"""<!doctype html>
<html><head><meta charset="utf-8"><title>Outreach by Aivhub social connect</title></head>
<body style="font-family:Inter,system-ui,sans-serif;padding:40px;background:#F6F5F2;color:#12141C">
  <h2>{title} {platform}</h2>
  <p>{body}</p>
  <p><a href="{dest}">Back to Social</a></p>
  <script>
    var payload = {payload};
    try {{
      localStorage.setItem("aivhub_scheduler_view", "channels");
      localStorage.setItem("aivhub_oauth_result", JSON.stringify(payload));
    }} catch (e) {{}}
    try {{
      if (window.opener) {{
        window.opener.postMessage(payload, "*");
      }}
    }} catch (e) {{}}
    setTimeout(function () {{
      if (window.opener) {{
        try {{ window.close(); }} catch (e) {{}}
      }}
      window.location.replace({dest_js});
    }}, 500);
  </script>
</body></html>"""
