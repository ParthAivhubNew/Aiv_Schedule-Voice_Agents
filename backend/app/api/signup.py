"""New companies registering themselves, email verification, "Sign in with Google" and the
first-steps checklist.

Signup is on unless ALLOW_SIGNUP=false. It creates an organisation, its starter roles and the
owner (an admin). When the platform mailbox is set up, the organisation stays "pending" and
nobody can sign in until the owner clicks the link in the verification email.

Google sign-in runs through Firebase Authentication and appears once FIREBASE_API_KEY and
FIREBASE_PROJECT_ID are set. The browser signs in with Google in a Firebase popup and posts the
Firebase ID token here; we verify it ourselves (no Firebase admin key needed). It signs in an
existing user by their Google account or verified email; with signup on, an unknown Google
account gets a new organisation.
"""
from __future__ import annotations

import hashlib
import html
import os
import re
import secrets
import time
import uuid
from datetime import datetime
from typing import Any, Dict, Optional

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from jose import JWTError, jwt
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.core.accounts import assign_roles, ensure_system_roles
from app.core.auth_middleware import current
from app.core.security import ALGORITHM, hash_password, password_problem, signing_key
from app.database import get_db
from app.models.models import Operator, Organization
from app.services import signup_guard as G

router = APIRouter(prefix="/auth", tags=["Signup"])

VERIFY_TTL_S = 3 * 24 * 3600
PENDING = "pending_verification"

# Firebase signs its ID tokens with these keys (JWK form of the documented securetoken certs).
FIREBASE_KEYS = "https://www.googleapis.com/service_accounts/v1/jwk/securetoken@system.gserviceaccount.com"


def signup_allowed() -> bool:
    val = os.getenv("ALLOW_SIGNUP", "true").strip().lower()
    return val in ("1", "true", "yes")


def firebase_config() -> Dict[str, str]:
    """The Firebase web app settings (from the Firebase console's web app config). They are
    public by design: the sign-in page needs them in the browser."""
    project = os.getenv("FIREBASE_PROJECT_ID", "").strip()
    return {
        "apiKey": os.getenv("FIREBASE_API_KEY", "").strip(),
        "authDomain": os.getenv("FIREBASE_AUTH_DOMAIN", "").strip() or (f"{project}.firebaseapp.com" if project else ""),
        "projectId": project,
        "appId": os.getenv("FIREBASE_APP_ID", "").strip(),
    }


def firebase_ready() -> bool:
    c = firebase_config()
    return bool(c["apiKey"] and c["projectId"])


def _base_url() -> str:
    from app.config import settings

    return (settings.PUBLIC_BASE_URL or "").rstrip("/")


# ── Abuse limits and bot checks (services/signup_guard.py) ──────────────────
_HITS = G.HITS  # tests clear it between runs


def _ip(request: Request) -> str:
    """The visitor's address. main.py's ProxyHeadersMiddleware puts it in request.client, but only from trusted proxies."""
    return request.client.host if request.client else "?"


def _limit(kind: str, request: Request) -> None:
    if not G.allow(kind, _ip(request)):
        raise HTTPException(status_code=429, detail="Too many attempts from this network. Try again later.")


async def _new_company_allowed(request: Request, partner: Any = None, by_partner: bool = False) -> None:
    """Every way a new company is made passes here: the visitor (or the partner's server) and the platform are under their limits."""
    if by_partner and partner is not None:
        if not G.allow("signup_partner", str(partner.id)):
            raise HTTPException(status_code=429, detail="Too many new accounts from this partner in the last hour. Try again later.")
    else:
        _limit("signup", request)
    if not await G.platform_ok():
        raise HTTPException(status_code=503, detail={"message": "We're getting a lot of sign-ups right now. Try again in a few minutes.", "code": "signup_busy"})


# ── Small signed tokens for links and one-time codes ────────────────────────
_USED_JTI: Dict[str, float] = {}


def _sign(claims: Dict[str, Any], ttl_s: int) -> str:
    now = int(time.time())
    return jwt.encode({**claims, "iat": now, "exp": now + ttl_s, "jti": uuid.uuid4().hex}, signing_key(), algorithm=ALGORITHM)


def _read(token: str, typ: str, once: bool = False) -> Optional[Dict[str, Any]]:
    try:
        claims = jwt.decode(token or "", signing_key(), algorithms=[ALGORITHM])
    except JWTError:
        return None
    if claims.get("typ") != typ:
        return None
    if once:
        now = time.time()
        for k, exp in list(_USED_JTI.items()):
            if exp < now:
                _USED_JTI.pop(k, None)
        if claims.get("jti") in _USED_JTI:
            return None
        _USED_JTI[claims.get("jti")] = float(claims.get("exp") or now)
    return claims


# ── Creating an organisation ────────────────────────────────────────────────
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")[:40]
    return s or "company"


async def _email_taken(db: AsyncSession, email: str) -> bool:
    e = email.lower()
    q = select(Operator).where((func.lower(Operator.username) == e) | (func.lower(Operator.email) == e))
    return (await db.execute(q)).scalars().first() is not None


FREE_MAIL_DOMAINS = ("gmail.com", "googlemail.com", "outlook.com", "hotmail.com", "live.com", "yahoo.com", "icloud.com", "me.com", "proton.me", "protonmail.com")


def default_company_name(name: str, domain: str) -> str:
    """The company a Google sign-up starts with, short enough for a phone line (see telnyx_provisioning.MAX_COMPANY_NAME).
    A work address gives the company name from its domain. A personal address gives the person's own name: the full name when it
    fits, else first and last, else the first name, else its first characters. Nothing the person typed is changed."""
    from app.services.telnyx_provisioning import MAX_COMPANY_NAME

    limit = MAX_COMPANY_NAME
    if (domain or "").lower() not in FREE_MAIL_DOMAINS:
        return ((domain or "").split(".")[0].title() or name)[:limit].strip()
    words = (name or "").split()
    for candidate in (" ".join(words), " ".join(words[:1] + words[-1:]), words[0] if words else ""):
        if candidate and len(candidate) <= limit:
            return candidate
    return ((words[0] if words else name or "My company")[:limit]).strip()


async def _create_org(db: AsyncSession, company: str, name: str, email: str, password: Optional[str],
                      status: str, google_sub: Optional[str] = None) -> Operator:
    org_id = f"org_{uuid.uuid4().hex[:12]}"
    slug = _slug(company)
    if (await db.execute(select(Organization).where(Organization.slug == slug))).scalars().first():
        slug = f"{slug}-{uuid.uuid4().hex[:5]}"
    db.add(Organization(id=org_id, name=company, slug=slug, status=status))
    await db.flush()
    roles = await ensure_system_roles(db, org_id)
    op = Operator(
        id=f"op_{uuid.uuid4().hex[:10]}",
        org_id=org_id,
        username=email.lower(),
        name=name,
        email=email,
        role="Admin",
        # Google-only owners get an unusable random password until they set one.
        hashed_password=hash_password(password or secrets.token_urlsafe(32)),
        must_change_password=False,
        is_active=True,
        email_verified=status == "active",
        google_sub=google_sub,
    )
    db.add(op)
    await db.flush()
    await assign_roles(db, op, [roles["Admin"].id])
    await db.commit()
    await _seed_company(org_id, company)
    await _starter_credits(org_id)
    return op


async def _starter_credits(org_id: str) -> None:
    """New organisations pay as they go: credits are enforced, starting with 0 credits."""
    from app.core.tenancy import org_scope
    from app.database import AsyncSessionLocal
    from app.services import credits as K

    try:
        with org_scope(org_id):
            async with AsyncSessionLocal() as s:
                await K.set_org_settings(s, {"enforce": True}, org_id)
                doc = await K._get_doc(s, K._settings_id(org_id))
                doc["tracking_since"] = datetime.utcnow().isoformat()
                await K._put_doc(s, K._settings_id(org_id), doc)
                await s.commit()
    except Exception as err:
        import logging

        logging.getLogger("signup").warning(f"[signup] init org settings for {org_id} failed: {err}")


async def _seed_company(org_id: str, company: str) -> None:
    """The organisation's company profile starts with its own name, not the sample one."""
    from app.core.tenancy import org_scope
    from app.database import AsyncSessionLocal
    from app.models.models import CompanyProfile

    try:
        with org_scope(org_id):
            async with AsyncSessionLocal() as s:
                s.add(CompanyProfile(id="default", name=company, website="", social="", pitch="", industry="", send_approval=True))
                await s.commit()
    except Exception as err:
        import logging

        logging.getLogger("signup").warning(f"[signup] starter credits for {org_id} failed: {err}")  # created lazily on first use otherwise


async def _send_verification(op: Operator, ret: str = "", partner_name: str = "") -> bool:
    from app.core.mailer import render, send_account_email as send_system_email

    if not G.allow("resend_to", (op.email or "").strip().lower()):
        return False  # every path that sends this e-mail (sign-up, resend, partner API) shares one limit per address per hour
    claims = {"typ": "verify_email", "sub": op.id, "email": (op.email or "").lower()}
    if ret:
        claims["ret"] = ret  # the partner address to send the user back to; it was checked when the sign-up came in
    token = _sign(claims, VERIFY_TTL_S)
    link = f"{_base_url()}/api/auth/verify-email?t={token}"
    first = html.escape((op.name or "").split(" ")[0] or "there")
    if partner_name:
        who = html.escape(partner_name)
        subject = f"Confirm your email for {partner_name}"
        msg = render(f"Confirm your email for {partner_name}", [
            f"Hi {first} &#128075;",
            f"You created an Outreach account from {who}. Confirm your email address and you can start using it.",
        ], {"label": "Confirm my email", "url": link},
            note="This link works for 3 days. If you didn't sign up, you can safely ignore this email.",
            preheader=f"Confirm your email to start using Outreach in {partner_name}.",
            footer=f"Sent for {who}.")
    else:
        subject = "Confirm your email for Outreach by Aivhub"
        msg = render("Welcome aboard! One last step", [
            f"Hi {first} &#128075;",
            "Thanks for creating your Outreach by Aivhub account. Confirm your email address and your workspace is ready to go.",
        ], {"label": "Confirm my email", "url": link},
            note="This link works for 3 days. If you didn't sign up, you can safely ignore this email.",
            highlights=[("AI calling", "Let an AI assistant make and answer calls for you."),
                        ("Lead finding", "Find and check the companies worth contacting."),
                        ("Post scheduling", "Plan and publish your social posts.")],
            preheader="Confirm your email to start using your Outreach by Aivhub workspace.")
    res = await send_system_email(op.email or "", subject, msg["html"], msg["text"])
    return bool(res.get("ok"))


# ── Public: what the sign-in page offers ────────────────────────────────────
async def brand_signin(request: Request) -> Optional[Dict[str, bool]]:
    """The sign-in methods of the active brand this request's host belongs to, or None for an ordinary host (nothing changes there)."""
    from app.database import AsyncSessionLocal
    from app.services import tenant_policy as TP

    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or ""
    async with AsyncSessionLocal() as bdb:
        brand, _dom = await TP.brand_for_host(bdb, host.split(",")[0])
    return TP.clean_policy(brand.policy)["signin"] if brand else None


@router.get("/signup-config")
async def signup_config(request: Request):
    ready = firebase_ready()
    branded = await brand_signin(request)
    if branded is not None:  # a brand's people join by invitation only
        ready = ready and bool(branded.get("google"))
        return {"allowSignup": False, "google": ready, **({"firebase": firebase_config()} if ready else {})}
    allowed = signup_allowed()
    from app.api.linkedin_signin import ready as linkedin_ready

    return {"allowSignup": allowed, "google": ready, "linkedin": linkedin_ready(), **({"firebase": firebase_config()} if ready else {}),
            **({"formToken": _sign({"typ": "signup_form"}, G.FORM_TTL_S)} if allowed else {})}


# ── The public price list (/pricing) ────────────────────────────────────────
def _public_plan(p) -> Dict[str, Any]:
    """A plan or top-up as anyone may see it: no Stripe ids, no supplier names, no cost cap."""
    from app.services.plan_rules import LIMITS, clean_rules

    limits = (clean_rules(getattr(p, "rules", None)) or {}).get("limits") or {}
    words = [f"Up to {int(n):,} {LIMITS[k]}" for k, n in limits.items() if k in LIMITS and isinstance(n, (int, float))]
    return {"id": p.id, "name": p.name, "description": p.description or "", "priceCents": int(p.price_usd_cents or 0),
            "currency": (p.currency or "usd").upper(), "credits": int(p.credits or 0),
            "features": [str(f) for f in (p.features or []) if str(f).strip()][:12], "limits": words}


@router.get("/pricing")
async def public_pricing(request: Request, db: AsyncSession = Depends(get_db)):
    """Each app's plans and top-ups, and what each paid action costs in credits at the standard rate, for the public pricing page.
    A brand's own address sells at the brand's prices, so nothing is shown there."""
    if await brand_signin(request) is not None:
        return {"available": False}
    from app.services import billing as B
    from app.services import credits as K

    rows = await B.plans(db)
    rates = await K.rates(db)
    apps = []
    for wallet, name in K.WALLETS.items():
        plans = [_public_plan(p) for p in rows if p.wallet == wallet and p.kind == "plan"]
        topups = [_public_plan(p) for p in rows if p.wallet == wallet and p.kind == "topup"]
        actions = [{"item": k, "label": r["label"], "unit": r.get("unit") or "", "credits": r["credits"]}
                   for k, r in rates.items() if r.get("wallet") == wallet and r.get("charged")]
        if plans or topups:
            apps.append({"id": wallet, "name": name, "plans": plans, "topups": topups, "actions": actions})
    return {"available": True, "apps": apps, "vatAdded": B.automatic_tax(), "signupOpen": signup_allowed()}


class SignupBody(BaseModel):
    company: str
    name: str
    email: str
    password: str
    website: Optional[str] = ""  # honeypot: people never fill it
    formToken: Optional[str] = ""  # from GET /auth/signup-config, so a bot can't post the form without loading the page


async def register(db: AsyncSession, request: Request, *, company: str, name: str, email: str, password: str,
                   website: str = "", partner: Any = None, return_url: str = "", by_partner: bool = False) -> Dict[str, Any]:
    """Create a company and its owner. Used by the sign-up page, the partner embed and, with `by_partner` (the partner's own
    server calls), POST /v1/run auth.signup."""
    if not signup_allowed() or await brand_signin(request) is not None:
        raise HTTPException(status_code=404, detail="Not found")
    await _new_company_allowed(request, partner, by_partner)
    if (website or "").strip():
        # Browser autofill can fill the hidden trap field; the person did nothing wrong, so say what to try.
        raise HTTPException(status_code=400, detail={"message": "We couldn't check this form. Reload the page and fill it in by hand, without the browser's saved-details suggestions. If it still fails, contact support.", "code": "spam_check"})
    company, name, email = company.strip()[:120], name.strip()[:120], email.strip()
    if not company or not name:
        raise HTTPException(status_code=400, detail="Company and your name are required.")
    from app.services.telnyx_provisioning import company_name_problem

    if company_name_problem(company):
        raise HTTPException(status_code=400, detail=company_name_problem(company).replace("Your company name is", "That company name is"))
    if not _EMAIL_RE.match(email) or len(email) > 254:
        raise HTTPException(status_code=400, detail="That email address does not look right.")
    if G.disposable(email):
        raise HTTPException(status_code=400, detail={"message": "Use an email address you keep. Accounts can't be made with throwaway inbox services.", "code": "disposable_email"})
    problem = password_problem(password)
    if problem:
        raise HTTPException(status_code=400, detail=problem)
    if await _email_taken(db, email):
        raise HTTPException(status_code=400, detail={"message": "You already have an account with this email. Sign in instead.", "code": "account_exists"})

    from app.core.mailer import configured

    verify = configured()
    G.counted()
    op = await _create_org(db, company, name, email, password, PENDING if verify else "active")
    if partner is not None:
        from app.services import partners as PT

        await PT.attach_new_account(db, partner, op)
    sent = await _send_verification(op, ret=return_url, partner_name=partner.name if partner is not None else "") if verify else False
    return {"ok": True, "username": op.username, "verifyEmail": verify, "emailed": sent, "operator": op}


@router.post("/signup")
async def signup(body: SignupBody, request: Request, db: AsyncSession = Depends(get_db)):
    why = G.form_problem(_read(body.formToken or "", "signup_form"))
    if why and signup_allowed():
        raise HTTPException(status_code=400, detail={"message": G.FORM_MESSAGES[why], "code": why})
    out = await register(db, request, company=body.company, name=body.name, email=body.email, password=body.password,
                         website=body.website or "")
    return {k: v for k, v in out.items() if k != "operator"}


@router.get("/verify-email")
async def verify_email(t: str = "", db: AsyncSession = Depends(get_db)):
    claims = _read(t, "verify_email")
    ret = str((claims or {}).get("ret") or "")
    home = ret or f"{_base_url()}/"
    joiner = "&" if "?" in home else "?"
    if not claims:
        return RedirectResponse(f"{_base_url()}/?verified=expired", status_code=303)
    op = (await db.execute(select(Operator).where(Operator.id == claims["sub"]))).scalars().first()
    if not op or (op.email or "").lower() != claims.get("email"):
        return RedirectResponse(f"{home}{joiner}verified=expired", status_code=303)
    op.email_verified = True
    org = (await db.execute(select(Organization).where(Organization.id == op.org_id))).scalars().first()
    if org and org.status == PENDING:
        org.status = "active"
    await db.commit()
    return RedirectResponse(f"{home}{joiner}verified=1", status_code=303)


class ResendBody(BaseModel):
    email: str


@router.post("/resend-verification")
async def resend_verification(body: ResendBody, request: Request, db: AsyncSession = Depends(get_db)):
    _limit("resend", request)
    e = body.email.strip().lower()
    op = (await db.execute(select(Operator).where(func.lower(Operator.email) == e))).scalars().first()
    if op and not op.email_verified:
        org = (await db.execute(select(Organization).where(Organization.id == op.org_id))).scalars().first()
        if org and org.status == PENDING:
            await _send_verification(op)
    return {"ok": True}  # same answer either way: does not reveal who has an account


# ── Forgotten password (by email) ───────────────────────────────────────────
RESET_TTL_S = 60 * 60


def _pw_fingerprint(op: Operator) -> str:
    # Ties a reset link to the current password: once used (or the password changes) it stops working.
    return hashlib.sha256((op.hashed_password or "").encode()).hexdigest()[:16]


class ForgotBody(BaseModel):
    email: str


@router.post("/forgot-password")
async def forgot_password(body: ForgotBody, request: Request, db: AsyncSession = Depends(get_db)):
    from app.core.mailer import configured, render, send_account_email as send_system_email

    _limit("forgot", request)
    if not configured():
        return {"ok": True, "mailboxReady": False}
    e = body.email.strip().lower()
    if not G.allow("forgot_to", e):
        return {"ok": True, "mailboxReady": True}  # same answer: no more reset e-mails to one address this hour
    op = (await db.execute(select(Operator).where(
        (func.lower(Operator.email) == e) | (func.lower(Operator.username) == e)))).scalars().first()
    if op and op.is_active is not False and op.email:
        token = _sign({"typ": "pw_reset", "sub": op.id, "fp": _pw_fingerprint(op)}, RESET_TTL_S)
        link = f"{_base_url()}/reset-password?t={token}"
        subject = "Reset your Outreach by Aivhub password"
        msg = render(subject, [
            f"Hi {html.escape(op.name or '')},",
            "Someone asked to reset the password for your Outreach by Aivhub account.",
            "The link works for 1 hour and only once. If this was not you, ignore this email: your password stays the same.",
        ], {"label": "Choose a new password", "url": link})
        await send_system_email(op.email, subject, msg["html"], msg["text"])
    return {"ok": True, "mailboxReady": True}  # same answer either way


class ResetBody(BaseModel):
    token: str
    password: str


@router.post("/reset-password")
async def reset_password_with_link(body: ResetBody, db: AsyncSession = Depends(get_db)):
    from app.core.auth_middleware import forget
    from app.models.models import AuthSession

    claims = _read(body.token, "pw_reset")
    op = None
    if claims:
        op = (await db.execute(select(Operator).where(Operator.id == claims["sub"]))).scalars().first()
    if not op or op.is_active is False or claims.get("fp") != _pw_fingerprint(op):
        raise HTTPException(status_code=400, detail={"message": "This reset link has expired or was already used. Ask for a new one.", "code": "reset_expired"})
    problem = password_problem(body.password)
    if problem:
        raise HTTPException(status_code=400, detail=problem)
    op.hashed_password = hash_password(body.password)
    op.must_change_password = False
    op.password_changed_at = datetime.utcnow()
    for ses in (await db.execute(select(AuthSession).where(AuthSession.operator_id == op.id, AuthSession.revoked_at.is_(None)))).scalars().all():
        ses.revoked_at = datetime.utcnow()
    await db.commit()
    forget(op.id)
    return {"ok": True, "username": op.username}


# ── Sign in with Google (Firebase Authentication) ───────────────────────────
async def _firebase_keys() -> Dict[str, Any]:
    async with httpx.AsyncClient(timeout=10.0) as client:
        return (await client.get(FIREBASE_KEYS)).json()


async def _firebase_claims(id_token: str) -> Dict[str, Any]:
    """Check a Firebase ID token the way Firebase documents it: Google's signature, our project
    as audience and issuer, a user id, and not expired. Raises ValueError when it is not valid."""
    project = firebase_config()["projectId"]
    keys = await _firebase_keys()
    try:
        claims = jwt.decode(id_token, keys, algorithms=["RS256"], audience=project,
                            issuer=f"https://securetoken.google.com/{project}", options={"verify_at_hash": False})
    except JWTError as err:
        raise ValueError(str(err))
    if not str(claims.get("sub") or "") or int(claims.get("auth_time") or 0) > time.time() + 300:
        raise ValueError("bad subject or sign-in time")
    return claims


def _google_sub(claims: Dict[str, Any]) -> str:
    """The Google account id (same as plain Google sign-in gave, so linked users stay linked)."""
    ids = ((claims.get("firebase") or {}).get("identities") or {}).get("google.com") or []
    return str(ids[0]) if ids else ""


GOOGLE_ERRORS = {
    "failed": "Google sign-in did not work. Try again.",
    "no_account": "No Outreach account uses this Google email. Create one, or ask your admin to add you.",
    "disabled": "This account is switched off. Ask your admin.",
}


class FirebaseBody(BaseModel):
    idToken: str


@router.post("/firebase")
async def firebase_sign_in(body: FirebaseBody, request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    """The sign-in page signs in with Google through Firebase and sends us the ID token; we check
    it and sign the user in to Outreach (or create their company when signup is on)."""
    from app.api.auth import sign_in_as

    if not firebase_ready():
        raise HTTPException(status_code=404, detail="Google sign-in is not set up.")
    branded = await brand_signin(request)
    if branded is not None and not branded.get("google"):
        raise HTTPException(status_code=404, detail="Google sign-in is not set up.")
    try:
        g = await _firebase_claims(body.idToken or "")
    except Exception:
        raise HTTPException(status_code=401, detail=GOOGLE_ERRORS["failed"])
    if (g.get("firebase") or {}).get("sign_in_provider") != "google.com":
        raise HTTPException(status_code=401, detail=GOOGLE_ERRORS["failed"])
    sub, email = _google_sub(g), str(g.get("email") or "").strip()
    verified = g.get("email_verified") in (True, "true")
    if not sub:
        raise HTTPException(status_code=401, detail=GOOGLE_ERRORS["failed"])

    op = (await db.execute(select(Operator).where(Operator.google_sub == sub))).scalars().first()
    if not op and email and verified:
        op = (await db.execute(select(Operator).where(func.lower(Operator.email) == email.lower()))).scalars().first()
        if op:
            op.google_sub = sub
            op.email_verified = True
    if not op:
        if not (signup_allowed() and email and verified):
            raise HTTPException(status_code=403, detail=GOOGLE_ERRORS["no_account"])
        await _new_company_allowed(request)
        name = str(g.get("name") or email.split("@")[0])
        domain = email.split("@")[1]
        company = default_company_name(name, domain)
        G.counted()
        op = await _create_org(db, company, name, email, None, "active", google_sub=sub)
    if op.is_active is False:
        raise HTTPException(status_code=403, detail=GOOGLE_ERRORS["disabled"])
    org = (await db.execute(select(Organization).where(Organization.id == op.org_id))).scalars().first()
    if org and org.status == PENDING and verified and (op.email or "").lower() == email.lower():
        org.status = "active"  # Google already confirmed this email
    await db.commit()
    out = await sign_in_as(db, op, request, method="google")
    from app.api.auth import set_refresh_cookie

    set_refresh_cookie(response, out["refresh_token"])
    return out


# ── First steps checklist (signed in) ───────────────────────────────────────
# The search Find Leads opens on from "Get started" when the company hasn't said who it sells to: accountants and bookkeepers by trade
# code, which finds companies wherever the register data covers (no town is assumed).
SAMPLE_SEARCH = {"sic_codes": ["69201", "69202", "69203"]}


async def _sample_search(db: AsyncSession) -> Dict[str, Any]:
    """{filters, label} for the "Find and save your first companies" step: the company's own ideal customers when it has set them
    (About your business), else the sample above. Never raises."""
    try:
        from app.services import fit_score as FS
        from app.services import icp as ICP

        mine = await ICP.load(db)
        if FS.icp_is_set(mine):
            filters = FS.search_filters(mine)
            if filters:
                return {"filters": filters, "label": "Opens on a search for the customers you described", "own": True}
    except Exception:
        pass
    return {"filters": dict(SAMPLE_SEARCH), "label": "Opens on a sample search: accountants and bookkeepers", "own": False}
@router.get("/onboarding")
async def onboarding(request: Request, db: AsyncSession = Depends(get_db)):
    """First steps for a new company (plan 11, C.6), for the home screen: the same three for everyone (describe your business, choose a plan
    or top up, invite your team), then the steps of each app the company has (Leads: a first search, a mailbox; Voice: working hours, a
    number, a first call). A company with no app yet gets the Leads steps, so a self-sign-up has somewhere to start. Each step is done
    from what the account really holds, never from a click on the list."""
    from app.models.models import CallLog, CompanyProfile, LeadAccount, OrgPhoneNumber
    from app.services.calendar_service import calendar_service
    from app.services.compliance import load_rules
    from app.services.entitlement import get_org_entitlements

    ctx = current(request)
    try:
        ent = await get_org_entitlements(db, ctx["org_id"])
    except Exception:
        ent = {}
    has_any = any(ent.values()) if ent else False
    leads = bool(ent.get("leads")) or not has_any
    voice = bool(ent.get("voice"))
    profile = (await db.execute(select(CompanyProfile))).scalars().first()
    team = (await db.execute(select(func.count()).select_from(Operator).where(Operator.org_id == ctx["org_id"]))).scalar() or 0
    steps = [
        {"key": "company", "label": "Describe your business", "done": bool(profile and (profile.pitch or "").strip() and profile.name not in ("", "Your company")),
         "go": "#/leadgen/business" if leads else "#/voice/company"},
        {"key": "plan", "label": "Choose a plan or top up", "done": has_any, "go": "#/leadgen/subscription" if leads else "#/voice/subscription"},
        {"key": "team", "label": "Invite your team", "done": team > 1, "go": "team:users"},
    ]
    if leads:
        saved = (await db.execute(select(func.count()).select_from(LeadAccount))).scalar() or 0
        try:
            mailbox = bool(await calendar_service._mail_accounts_ready(db))
        except Exception:
            mailbox = False
        steps += [
            {"key": "search", "label": "Find and save your first companies", "done": saved > 0, "go": "#/leadgen/find_leads",
             "sample": await _sample_search(db)},
            {"key": "mailbox", "label": "Connect a mailbox", "done": mailbox, "go": "#/leadgen/mailboxes"},
        ]
    if voice:
        rules = await load_rules(db)
        numbers = (await db.execute(select(func.count()).select_from(OrgPhoneNumber))).scalar() or 0
        calls = (await db.execute(select(func.count()).select_from(CallLog))).scalar() or 0
        steps += [
            {"key": "hours", "label": "Set your working hours", "done": bool(rules.get("schedule") or rules.get("policy")), "go": "#/voice/hours"},
            {"key": "number", "label": "Add a phone number", "done": numbers > 0, "go": "team:numbers"},
            {"key": "call", "label": "Make your first call", "done": calls > 0, "go": "#/voice/list"},
        ]
    return {"steps": steps, "done": sum(s["done"] for s in steps), "total": len(steps),
            "credits": "Each app has its own credits. Running out in one app pauses only that app; the others keep working.",
            "creditsHelp": "/help/account#plans-and-credits"}
