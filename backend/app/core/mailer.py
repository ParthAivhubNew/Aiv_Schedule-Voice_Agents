"""System email: messages sent by Outreach by Aivhub itself (invites, password resets, alerts).

One mailbox for the whole platform: the one staff set in the owner portal (Platform mailbox),
or else the environment:
    SYSTEM_MAIL_HOST, SYSTEM_MAIL_PORT (587), SYSTEM_MAIL_USER, SYSTEM_MAIL_PASSWORD,
    SYSTEM_MAIL_FROM (defaults to the user), SYSTEM_MAIL_FROM_NAME, SYSTEM_MAIL_TLS
    ("starttls" default, "ssl" for port 465, "none").
Organisations' own outreach email (campaigns, prospect invites) keeps using their own
connected mailbox; this is only for platform notifications.

Sending never raises: a mail problem is logged and returned, never breaks the action that
triggered it. When the mailbox is not configured yet, messages are logged as skipped.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import html as _html
import logging
import os
import smtplib
import ssl
from contextvars import ContextVar
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from typing import Any, Dict, Optional

logger = logging.getLogger("mailer")

BRAND = "Outreach by Aivhub"
LOGO_SRC = "cid:brand-logo"  # the logo is attached to each message, so it shows even when remote images are blocked
LOGO_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "static", "brand-logo.png")


def _saved() -> Dict[str, Any]:
    """The platform mailbox staff set in the owner portal (wins over the environment)."""
    from app.services.platform_mailbox import cached

    return cached()


def _noreply() -> bool:
    """True when a no-reply sending service is set (NOREPLY_MAIL_HOST, _USER, _PASSWORD, _FROM). All system mail then goes
    out through it, so bounces of one-time codes and other notices never land in the staff mailbox (hello@...)."""
    return bool(os.getenv("NOREPLY_MAIL_HOST") and os.getenv("NOREPLY_MAIL_USER") and os.getenv("NOREPLY_MAIL_PASSWORD")
                and os.getenv("NOREPLY_MAIL_FROM"))


def configured() -> bool:
    if _noreply() or _saved():
        return True
    return bool(os.getenv("SYSTEM_MAIL_HOST") and os.getenv("SYSTEM_MAIL_USER") and os.getenv("SYSTEM_MAIL_PASSWORD"))


def _sender() -> tuple:
    if _noreply():
        return os.getenv("NOREPLY_MAIL_FROM_NAME", BRAND), os.getenv("NOREPLY_MAIL_FROM", "")
    saved = _saved()
    if saved:
        return saved.get("from_name") or BRAND, saved["email"]
    return os.getenv("SYSTEM_MAIL_FROM_NAME", BRAND), os.getenv("SYSTEM_MAIL_FROM") or os.getenv("SYSTEM_MAIL_USER", "")


def _send_sync(msg: EmailMessage) -> None:
    prefix = "NOREPLY_MAIL" if _noreply() else "SYSTEM_MAIL"
    saved = {} if prefix == "NOREPLY_MAIL" else _saved()
    if saved:
        from app.services.mail_transport import _send_sync as send_with

        send_with(saved["settings"], msg)
        return
    host = os.getenv(f"{prefix}_HOST", "")
    port_env = os.getenv(f"{prefix}_PORT", "").strip()
    # Port 465 means SSL from the first byte (e.g. one.com send.one.com:465); 587 means STARTTLS.
    mode = (os.getenv(f"{prefix}_TLS") or ("ssl" if port_env == "465" else "starttls")).lower()
    port = int(port_env or ("465" if mode == "ssl" else "587"))
    user = os.getenv(f"{prefix}_USER", "")
    pw = os.getenv(f"{prefix}_PASSWORD", "")
    ctx = ssl.create_default_context()
    if mode == "ssl":
        with smtplib.SMTP_SSL(host, port, timeout=20, context=ctx) as s:
            s.login(user, pw)
            s.send_message(msg)
        return
    with smtplib.SMTP(host, port, timeout=20) as s:
        s.ehlo()
        if mode != "none":
            s.starttls(context=ctx)
            s.ehlo()
        s.login(user, pw)
        s.send_message(msg)


_FONT = "-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif"


def render(title: str, paragraphs: list, button: Optional[Dict[str, str]] = None, footer: str = "",
           highlights: Optional[list] = None, note: str = "", preheader: str = "", reason: str = "", extra_html: str = "") -> Dict[str, str]:
    """Branded HTML + text versions of a notification, in the platform's one email design.

    paragraphs are HTML (the caller escapes anything user-supplied); title is plain text.
    highlights: optional [(heading, text), ...] shown as a short "what you get" list under the
    button. note: a small line under the button (e.g. when a link expires). preheader: the grey
    preview line some inboxes show beside the subject. Tables and inline styles only, so it
    renders the same in Gmail, Outlook and phone apps; no images to block. reason: the last footer line, why the
    reader is getting it (the default suits a company's own users). extra_html: a ready block (a list or table the caller
    escaped) shown between the paragraphs and the button."""
    e = _html.escape
    body_html = "".join(f'<p style="font-size:15px;line-height:1.65;margin:0 0 16px;color:#3B4252">{p}</p>' for p in paragraphs)
    btn = ""
    link_help = ""
    if button:
        url, label = e(button["url"], quote=True), e(button["label"])
        btn = (
            '<table role="presentation" cellspacing="0" cellpadding="0" border="0" style="margin:26px 0 8px"><tr>'
            f'<td align="center" bgcolor="#3457D5" style="border-radius:12px;background:linear-gradient(135deg,#3457D5,#5B3FD9)">'
            f'<a href="{url}" style="display:inline-block;padding:15px 34px;font-family:{_FONT};font-size:15px;font-weight:700;'
            f'color:#FFFFFF;text-decoration:none;border-radius:12px">{label} &rarr;</a></td></tr></table>'
        )
        link_help = (f'<p style="font-size:12px;line-height:1.6;color:#8A8F9C;margin:14px 0 0">Button not working? Paste this link '
                     f'into your browser:<br><a href="{url}" style="color:#3457D5;word-break:break-all;text-decoration:none">{url}</a></p>')
    note_html = f'<p style="font-size:13px;line-height:1.6;color:#6B7280;margin:6px 0 0">{note}</p>' if note else ""
    tiles = ""
    if highlights:
        cells = "".join(
            f'<td valign="top" width="33%" bgcolor="#F4F6FB" style="background:#F4F6FB;border-radius:12px;padding:14px 12px">'
            f'<div style="font-size:13px;font-weight:700;color:#12141C;margin-bottom:4px">{e(h)}</div>'
            f'<div style="font-size:12px;line-height:1.5;color:#6B7280">{e(t)}</div></td>' for h, t in highlights)
        # Cells in one row share a height, so the tiles line up; the spacing is the gap between them.
        tiles = (f'<table role="presentation" width="100%" cellspacing="8" cellpadding="0" border="0" style="margin:22px -8px 0;'
                 f'width:calc(100% + 16px)"><tr>{cells}</tr></table>')
    pre = (f'<div style="display:none;max-height:0;overflow:hidden;opacity:0;color:transparent">{e(preheader)}</div>' if preheader else "")
    html_doc = (
        '<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<title>{e(title)}</title></head>'
        f'<body style="margin:0;padding:0;background:#EEF1F8">{pre}'
        '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" bgcolor="#EEF1F8" style="background:#EEF1F8">'
        '<tr><td align="center" style="padding:28px 14px">'
        '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="max-width:560px">'
        # header band
        f'<tr><td align="center" bgcolor="#3457D5" style="background:linear-gradient(135deg,#3457D5 0%,#5B3FD9 100%);'
        f'border-radius:20px 20px 0 0;padding:34px 24px 58px">'
        # The software's own logo (attached inline by send_system_email), then its two-line name.
        f'<table role="presentation" cellspacing="0" cellpadding="0" border="0"><tr>'
        f'<td valign="middle" bgcolor="#FFFFFF" style="background:#FFFFFF;border-radius:14px;padding:3px">'
        f'<img src="{LOGO_SRC}" width="40" height="40" alt="Outreach" style="display:block;width:40px;height:40px;border:0;border-radius:11px"></td>'
        f'<td valign="middle" style="padding-left:12px;font-family:{_FONT};text-align:left;line-height:1.15">'
        f'<div style="font-size:20px;font-weight:700;color:#FFFFFF;letter-spacing:-0.2px">Outreach</div>'
        f'<div style="font-size:10.5px;font-weight:600;color:#C9D3FF;letter-spacing:0.14em">BY AIVHUB</div></td>'
        '</tr></table></td></tr>'
        # card, pulled up over the band
        f'<tr><td style="padding:0 18px"><table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" '
        f'style="margin-top:-34px;background:#FFFFFF;border-radius:18px;box-shadow:0 10px 30px rgba(38,64,158,0.14)">'
        f'<tr><td style="padding:36px 34px 34px;font-family:{_FONT}">'
        f'<h1 style="font-size:24px;line-height:1.3;margin:0 0 18px;color:#12141C;letter-spacing:-0.4px">{e(title)}</h1>'
        f'{body_html}{extra_html}{btn}{note_html}{link_help}{tiles}'
        '</td></tr></table></td></tr>'
        # footer
        f'<tr><td align="center" style="padding:26px 24px 8px;font-family:{_FONT};font-size:12px;line-height:1.7;color:#8A8F9C">'
        f'{footer or "Sent by Outreach."}<br>{reason or "You are getting this because of activity on your Outreach account."}<!--UNSUB--></td></tr>'
        '</table></td></tr></table></body></html>'
    )
    import re as _re

    def plain(fragment: str) -> str:
        return _html.unescape(_re.sub(r"<[^>]+>", "", fragment))

    gap = "\n\n"
    text = title + gap + gap.join(plain(p) for p in paragraphs)
    if button:
        text += f"{gap}{button['label']}: {button['url']}"
    if note:
        text += gap + plain(note)
    if highlights:
        text += gap + "\n".join(f"- {h}: {t}" for h, t in highlights)
    return {"html": html_doc, "text": text}


def render_owner(title: str, paragraphs: list, page: str = "dashboard", button_label: str = "Open the owner portal",
                 note: str = "") -> Dict[str, str]:
    """The same email design, for the software owner: it says it comes from the owner portal, links to it, and says why they get it.
    Use for anything meant for staff admins (alerts, the month-end report, credits given), never for a company's own users."""
    from app.config import settings

    badge = ('<span style="display:inline-block;background:#EEF2FF;color:#3457D5;font-size:11px;font-weight:700;'
             'letter-spacing:0.08em;padding:4px 11px;border-radius:999px">OWNER PORTAL &middot; FOR THE SOFTWARE OWNER</span>')
    base = (settings.PUBLIC_BASE_URL or "").rstrip("/")
    button = {"label": button_label, "url": f"{base}/admin/{page}"} if base else None
    return render(title, [badge, *paragraphs], button, footer="Sent from the Outreach owner portal.",
                  note=note or "Sign in with your staff account. This email is for the software owner and staff admins only; companies never receive it.",
                  reason="You are getting this because you are a staff admin of the Outreach owner portal.")


# ── Unsubscribe: every system email carries a link, and the List-Unsubscribe header mail apps show as their own button ──
_essential: ContextVar[bool] = ContextVar("mail_essential", default=False)


def _unsub_secret() -> bytes:
    from app.config import settings

    return hashlib.sha256(("system-mail-unsubscribe:" + (settings.SECRET_KEY or "")).encode()).digest()


def unsubscribe_token(email: str) -> str:
    body = base64.urlsafe_b64encode(email.strip().lower().encode()).decode().rstrip("=")
    return f"{body}.{hmac.new(_unsub_secret(), body.encode(), hashlib.sha256).hexdigest()[:32]}"


def read_unsubscribe_token(token: str) -> Optional[str]:
    try:
        body, mac = str(token or "").rsplit(".", 1)
        if not hmac.compare_digest(mac, hmac.new(_unsub_secret(), body.encode(), hashlib.sha256).hexdigest()[:32]):
            return None
        addr = base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)).decode()
        return addr if "@" in addr else None
    except Exception:
        return None


def unsubscribe_url(email: str) -> str:
    from app.config import settings

    base = (settings.PUBLIC_BASE_URL or "").rstrip("/")
    return f"{base}/api/mail/u/{unsubscribe_token(email)}" if base else ""


async def _opted_out(email: str) -> bool:
    try:
        from app.database import AsyncSessionLocal
        from app.models.models import SystemMailOptOut

        async with AsyncSessionLocal() as db:
            return (await db.get(SystemMailOptOut, email.strip().lower())) is not None
    except Exception as err:  # a failed check never stops a mail that should go
        logger.warning(f"[mailer] Could not check the unsubscribe list: {err}")
        return False


async def _hard_bounced(email: str) -> bool:
    """True when mail to this address already bounced for good (a permanent 5.x.x failure): nothing more is sent to it."""
    try:
        from sqlalchemy import func, select

        from app.core.tenancy import system_scope
        from app.database import AsyncSessionLocal
        from app.models.models import EmailSuppression

        with system_scope():
            async with AsyncSessionLocal() as db:
                return (await db.execute(select(EmailSuppression.id).where(
                    func.lower(EmailSuppression.email) == email.strip().lower(), EmailSuppression.org_id.is_(None),
                    EmailSuppression.reason == "hard_bounce").limit(1))).first() is not None
    except Exception as err:  # a failed check never stops a mail that should go
        logger.warning(f"[mailer] Could not check the bounce list: {err}")
        return False


def _under_resend_limit(to: str, subject: str) -> bool:
    """At most 3 of the same email to one address in an hour (counted here, so every path that sends it shares one limit)."""
    from app.services import signup_guard as G

    return G.allow("system_mail", f"{to.lower()}|{subject}")


def _with_unsubscribe(html_body: str, text_body: str, url: str) -> tuple:
    link = f'<a href="{_html.escape(url, quote=True)}" style="color:#8A8F9C;text-decoration:underline">Unsubscribe</a>'
    if "<!--UNSUB-->" in html_body:
        html_body = html_body.replace("<!--UNSUB-->", f"<br>{link}")
    elif "</body>" in html_body:
        html_body = html_body.replace("</body>", f'<p style="text-align:center;font-family:{_FONT};font-size:12px;color:#8A8F9C;margin:12px 0">{link}</p></body>', 1)
    else:
        html_body += f'<p style="text-align:center;font-size:12px;color:#8A8F9C">{link}</p>'
    return html_body, text_body + "\n\nUnsubscribe: " + url


async def send_account_email(*args: Any, **kwargs: Any) -> Dict[str, Any]:
    """An email the person asked for or needs to keep their account working (a password reset, a confirmation, a booking): it is sent even to an
    address that unsubscribed from our notifications. It still carries the unsubscribe link."""
    token = _essential.set(True)
    try:
        return await send_system_email(*args, **kwargs)
    finally:
        _essential.reset(token)


async def send_system_email(to: str, subject: str, html_body: str, text_body: str, reply_to: Optional[str] = None) -> Dict[str, Any]:
    to = (to or "").strip()
    if not to or "@" not in to:
        return {"ok": False, "error": "No email address."}
    if not _essential.get() and await _opted_out(to):
        logger.info(f"[mailer] {to} unsubscribed; skipped '{subject}'.")
        return {"ok": False, "skipped": True, "error": "This address unsubscribed from these emails."}
    if not configured():
        logger.info(f"[mailer] System mailbox not configured; skipped '{subject}' to {to}.")
        return {"ok": False, "skipped": True, "error": "System mailbox is not configured yet."}
    if await _hard_bounced(to):
        logger.info(f"[mailer] {to} hard-bounced before; skipped '{subject}'.")
        return {"ok": False, "skipped": True, "error": "This address bounced earlier, so nothing more is sent to it."}
    if not _under_resend_limit(to, subject):
        logger.info(f"[mailer] '{subject}' to {to} already sent 3 times this hour; skipped.")
        return {"ok": False, "skipped": True, "error": "Too many of this email to this address in the last hour."}
    from_name, sender = _sender()
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = formataddr((from_name, sender))
    msg["To"] = to
    msg["Message-ID"] = make_msgid(domain=sender.split("@")[-1] if "@" in sender else None)
    if reply_to:
        msg["Reply-To"] = reply_to
    url = unsubscribe_url(to)
    if url:
        html_body, text_body = _with_unsubscribe(html_body, text_body, url)
        msg["List-Unsubscribe"] = f"<{url}>"
        msg["List-Unsubscribe-Post"] = "List-Unsubscribe=One-Click"
    msg.set_content(text_body)
    msg.add_alternative(html_body, subtype="html")
    if LOGO_SRC in html_body:
        try:
            with open(LOGO_FILE, "rb") as fh:
                msg.get_payload()[1].add_related(fh.read(), "image", "png", cid="<brand-logo>", filename="outreach.png")
        except OSError as err:  # no logo file: the mail still goes, with the alt text in its place
            logger.warning(f"[mailer] Logo not attached: {err}")
    last = ""
    for attempt in range(2):
        try:
            await asyncio.to_thread(_send_sync, msg)
            logger.info(f"[mailer] Sent '{subject}' to {to}.")
            return {"ok": True}
        except Exception as err:  # retry once, then give up quietly
            last = str(err)[:300]
            await asyncio.sleep(1.5)
    logger.warning(f"[mailer] Could not send '{subject}' to {to}: {last}")
    return {"ok": False, "error": last}
