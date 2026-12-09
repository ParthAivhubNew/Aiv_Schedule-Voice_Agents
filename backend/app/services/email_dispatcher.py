"""Sends one outreach or warmup email from a connected mailbox, and records it.

Before a campaign email goes out: the address must not be on the company's or the platform's
do-not-email list, and (UK PECR) it must belong to a company, not a person's own mailbox.
Every campaign email carries a one-click unsubscribe (RFC 8058 List-Unsubscribe headers plus a
link in the text); warmup emails carry the warmup header instead and are never cold email.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import uuid
from datetime import datetime
from email.message import EmailMessage as MimeMessage
from email.utils import formataddr, formatdate, make_msgid
from typing import Any, Dict, Optional, Tuple

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.config import settings
from app.models.models import EmailMailbox, EmailMessage, EmailSendLog, EmailSuppression
from app.services import mail_transport as T
from app.services.secret_box import open_blob

logger = logging.getLogger("email_dispatcher")


# ── Mailbox settings ────────────────────────────────────────────────────────
def mailbox_settings(mb: EmailMailbox) -> Dict[str, Any]:
    try:
        raw = json.loads(open_blob(mb.credentials_encrypted or "") or "{}")
    except Exception:
        raw = {}
    return T.clean_settings(raw, mb.email)


# ── Unsubscribe links ───────────────────────────────────────────────────────
def _key() -> bytes:
    if not settings.SECRET_KEY:  # an empty secret would make every token forgeable
        raise RuntimeError("SECRET_KEY is not set; unsubscribe and open links cannot be signed")
    return hashlib.sha256(("email-unsubscribe:" + (settings.SECRET_KEY or "")).encode("utf-8")).digest()


def unsubscribe_token(org_id: str, email_addr: str) -> str:
    body = base64.urlsafe_b64encode(json.dumps([org_id, email_addr.lower()], separators=(",", ":")).encode()).decode().rstrip("=")
    mac = hmac.new(_key(), body.encode(), hashlib.sha256).hexdigest()[:24]
    return f"{body}.{mac}"


def read_unsubscribe_token(token: str) -> Optional[Tuple[str, str]]:
    try:
        body, mac = str(token or "").rsplit(".", 1)
        if not hmac.compare_digest(mac, hmac.new(_key(), body.encode(), hashlib.sha256).hexdigest()[:24]):
            return None
        org_id, addr = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        return str(org_id), str(addr)
    except Exception:
        return None


def open_token(org_id: str, message_id: str) -> str:
    body = base64.urlsafe_b64encode(json.dumps([org_id, message_id], separators=(",", ":")).encode()).decode().rstrip("=")
    mac = hmac.new(_key(), ("open:" + body).encode(), hashlib.sha256).hexdigest()[:24]
    return f"{body}.{mac}"


def read_open_token(token: str) -> Optional[Tuple[str, str]]:
    try:
        body, mac = str(token or "").rsplit(".", 1)
        if not hmac.compare_digest(mac, hmac.new(_key(), ("open:" + body).encode(), hashlib.sha256).hexdigest()[:24]):
            return None
        org_id, message_id = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        return str(org_id), str(message_id)
    except Exception:
        return None


def open_url(org_id: str, message_id: str) -> str:
    return f"{settings.PUBLIC_BASE_URL.rstrip('/')}/api/email/o/{open_token(org_id, message_id)}"


def unsubscribe_url(org_id: str, email_addr: str) -> str:
    return f"{settings.PUBLIC_BASE_URL.rstrip('/')}/api/email/u/{unsubscribe_token(org_id, email_addr)}"


# ── Do-not-email list ───────────────────────────────────────────────────────
async def is_email_suppressed(db: AsyncSession, email_addr: str, org_id: str) -> Tuple[bool, str]:
    """On this company's or the platform-wide list: the exact address, or its whole domain
    (a domain entry has no address)."""
    addr = (email_addr or "").strip().lower()
    domain = addr.split("@")[-1] if "@" in addr else ""
    from app.services.connections import block_for

    shared = await block_for(db, email=addr, channel="email")  # the one do-not-contact list
    if shared:
        return True, shared.reason or "do_not_contact"
    q = select(EmailSuppression).where(
        (EmailSuppression.email == addr) | ((EmailSuppression.email == "") & (EmailSuppression.domain == domain))
    ).where((EmailSuppression.org_id == org_id) | (EmailSuppression.org_id.is_(None)))
    entry = (await db.execute(q)).scalars().first()
    return (True, entry.reason) if entry else (False, "")


async def suppress(db: AsyncSession, org_id: Optional[str], email_addr: str, reason: str, source: str) -> None:
    addr = (email_addr or "").strip().lower()
    if not addr:
        return
    q = select(EmailSuppression.id).where(EmailSuppression.email == addr)
    q = q.where(EmailSuppression.org_id == org_id) if org_id else q.where(EmailSuppression.org_id.is_(None))
    if (await db.execute(q)).first():
        return
    db.add(EmailSuppression(id=str(uuid.uuid4()), org_id=org_id, email=addr,
                            domain=addr.split("@")[-1] if "@" in addr else "", reason=reason, source=source))


# ── Daily counts ────────────────────────────────────────────────────────────
async def day_log(db: AsyncSession, mailbox_id: str, day: Optional[str] = None) -> EmailSendLog:
    if not day:
        from app.services.org_settings import org_timezone
        from app.services.email_worker import local_now

        day = local_now(await org_timezone(db)).date().isoformat()  # the company's day, the same one the daily plan uses
    row = (await db.execute(select(EmailSendLog).where(EmailSendLog.mailbox_id == mailbox_id, EmailSendLog.date == day))).scalars().first()
    if not row:
        row = EmailSendLog(id=str(uuid.uuid4()), mailbox_id=mailbox_id, date=day, sent_count=0, warmup_sent_count=0,
                           campaign_sent_count=0, bounced_count=0, complaint_count=0, reply_count=0)
        db.add(row)
        await db.flush()
    return row


def _html_of(text: str) -> str:
    import html

    paras = [p for p in (text or "").split("\n\n")]
    return "".join(f"<p>{html.escape(p).replace(chr(10), '<br>')}</p>" for p in paras)


def alias_for(mb: EmailMailbox, address: str) -> Optional[Dict[str, Any]]:
    """The saved alias of this mailbox with that address, or None (an alias that was removed is never used)."""
    want = (address or "").strip().lower()
    return next((a for a in (mb.aliases or []) if str(a.get("address", "")).lower() == want), None) if want else None


async def _sender_line(db) -> str:
    """Who is sending and where to reach them, printed in every cold email: the legal name and the postal address."""
    from app.models.models import CompanyProfile

    try:
        prof = (await db.execute(select(CompanyProfile).limit(1))).scalars().first()
    except Exception:
        return ""
    if not prof:
        return ""
    name = (prof.legal_name or prof.name or "").strip()
    address = " ".join((getattr(prof, "postal_address", "") or "").split())
    return ", ".join(x for x in (name, address) if x)


def build(mb: EmailMailbox, to: str, subject: str, text: str, *, org_id: str, warmup_id: str = "",
          in_reply_to: str = "", references: str = "", from_alias: str = "", open_marker: str = "",
          brand: Optional[Dict[str, Any]] = None, unsubscribe_override: str = "", sender_line: str = "", source_line: str = "") -> MimeMessage:
    """The message. A plain email when `brand` is empty (exactly as before). With a brand, the HTML part is the designed layout and the
    plain-text part carries the same words; warm-up mail is never designed. `unsubscribe_override` is for a test send, where the
    footer link must not be a real token for anyone. `source_line` is where we found the person's details: it is always printed in the footer
    (UK GDPR Article 14), unless the writer already merged the same sentence into the text with {{source_line}}."""
    msg = MimeMessage()
    alias = alias_for(mb, from_alias)
    msg["From"] = formataddr(((alias.get("name") if alias else "") or mb.display_name or "", alias["address"] if alias else mb.email))
    msg["To"] = to
    msg["Subject"] = subject
    msg["Date"] = formatdate(localtime=False, usegmt=True)
    msg["Message-ID"] = make_msgid(domain=mb.email.split("@")[-1])
    if in_reply_to:
        msg["In-Reply-To"] = in_reply_to
        msg["References"] = (references + " " + in_reply_to).strip()
    core = text.rstrip()
    body = core
    if mb.signature:
        body += "\n\n" + mb.signature.strip()
    link = why = ""
    source_line = " ".join((source_line or "").split())
    if source_line and source_line in " ".join(text.split()):
        source_line = ""
    note = ""  # the footer's words, for the HTML copy where the links are short
    if warmup_id:
        msg[T.WARMUP_HEADER] = warmup_id
    else:
        link = unsubscribe_override or unsubscribe_url(org_id, to)
        why = f"{settings.PUBLIC_BASE_URL.rstrip('/')}/api/legal/business-data"
        if not unsubscribe_override:
            msg["List-Unsubscribe"] = f"<{link}>, <mailto:{mb.email}?subject=unsubscribe>"
            msg["List-Unsubscribe-Post"] = "List-Unsubscribe=One-Click"
        import html as _h

        text_only = body
        rule = "<hr style='border:0;border-top:1px solid #ddd;margin:20px 0 12px'>"
        note = rule + (f"<p style='font-size:12px;color:#666;margin:0 0 6px'>{_h.escape(source_line)}</p>" if source_line else "")
        note += (f"<p style='font-size:12px;color:#666;margin:0 0 6px'>{_h.escape(sender_line)}</p>" if sender_line else "")
        note += (f"<p style='font-size:12px;color:#666;margin:0'>Not interested? <a href=\"{_h.escape(link, quote=True)}\">Unsubscribe</a>"
                 f" &middot; <a href=\"{_h.escape(why, quote=True)}\">Why you got this</a></p>")
        if source_line:
            body += f"\n\n--\n{source_line}"
        if sender_line:
            body += f"\n{sender_line}" if source_line else f"\n\n--\n{sender_line}"
        body += (f"\n\n--\nNot interested? Unsubscribe: {link}"
                 f"\nWhy you got this, and where we found your details: {why}")
    designed = ""
    if brand and not warmup_id:
        try:
            from app.services import email_design as D

            designed = D.render(core, brand, subject=subject, signature=mb.signature or "", unsubscribe_link=link, why_link=why,
                                open_marker=open_marker, source_line=source_line)
        except Exception as err:  # a design problem must never stop an email: it goes out plain instead
            logger.warning(f"[Email] designed layout skipped, sending plain: {err}")
            designed = ""
    if designed:
        from app.services import email_design as D

        msg.set_content(D.plain_of(body))
        msg.add_alternative(designed, subtype="html")
        return msg
    msg.set_content(body)
    page = _html_of(text_only) + note if note else _html_of(body)  # the HTML copy shows short footer links; the plain copy keeps the full addresses
    if open_marker and not warmup_id:  # lets Lead Gen see who is reading (Settings -> Connections can switch it off)
        page += f'<img src="{open_marker}" width="1" height="1" alt="" style="display:none">'
    msg.add_alternative(page, subtype="html")
    return msg


async def send_cold_email(
    db: AsyncSession,
    org_id: str,
    mailbox: EmailMailbox,
    recipient_email: str,
    subject: str,
    body_text: str,
    *,
    campaign_id: str = "",
    sequence_step_id: str = "",
    enrollment_id: str = "",
    prospect_id: str = "",
    entity_type: str,
    is_warmup: bool = False,
    warmup_id: str = "",
    in_reply_to: str = "",
    from_alias: str = "",
    brand: Optional[Dict[str, Any]] = None,
    source_line: str = "",
) -> Dict[str, Any]:
    """Checks, sends and records one email. Returns {status: sent|suppressed|blocked_pecr|failed, ...}.
    The caller commits."""
    to = (recipient_email or "").strip().lower()
    if not is_warmup:
        from app.services.credits import can_start

        suppressed, reason = await is_email_suppressed(db, to, org_id)
        if suppressed:
            return {"status": "suppressed", "reason": reason}
        try:  # the organisation's exclusion list holds for every cold send, journey or not
            from app.services import org_rules

            if await org_rules.emails_excluded(db, [to]):
                return {"status": "suppressed", "reason": "This company is left out by your organisation's exclusion list."}
        except Exception as err:  # a failed lookup must not stop mail that is otherwise allowed
            logger.warning("exclusion check before sending failed: %s", err)
        if entity_type == "individual":  # the journey engine reaches them another way instead
            return {"status": "blocked_pecr", "reason": "UK PECR: a person's own mailbox needs their consent first."}
        ok, why = await can_start(db, "email_send")
        if not ok:
            return {"status": "insufficient_credits", "reason": why}

    row_id = str(uuid.uuid4())
    marker = ""
    if not is_warmup:
        try:
            from app.services.connections import get_rules

            if (await get_rules(db)).get("warm_lead_prompt"):
                marker = open_url(org_id, row_id)
        except Exception:
            marker = ""
    sender_line = "" if is_warmup else await _sender_line(db)
    msg = build(mailbox, to, subject, body_text, org_id=org_id, warmup_id=warmup_id if is_warmup else "",
                in_reply_to=in_reply_to, from_alias=from_alias, open_marker=marker, brand=brand if not is_warmup else None, sender_line=sender_line,
                source_line="" if is_warmup else source_line)
    try:
        await T.send(mailbox_settings(mailbox), msg)
    except T.MailError as err:
        if not mailbox.last_error:
            from app.services.reconnect_events import reconnect_needed

            reconnect_needed("email.mailbox.needs_reauth", org_id, {"mailbox_id": mailbox.id, "email": mailbox.email, "error": str(err)[:200]})
        mailbox.last_error = str(err)
        logger.warning(f"[Email] {mailbox.email} -> {to} failed: {err}")
        return {"status": "failed", "reason": str(err)}

    now = datetime.utcnow()
    mailbox.last_error = ""
    mailbox.last_sent_at = now
    row = EmailMessage(id=row_id, mailbox_id=mailbox.id, campaign_id=campaign_id or "",
                       sequence_step_id=sequence_step_id or "", enrollment_id=enrollment_id or "",
                       prospect_id=prospect_id or "", message_id=msg["Message-ID"], thread_id=in_reply_to or msg["Message-ID"],
                       recipient_email=to, subject=subject, body_text=body_text, is_warmup=is_warmup,
                       status="sent", sent_at=now)
    db.add(row)
    log = await day_log(db, mailbox.id)
    log.sent_count = (log.sent_count or 0) + 1
    if is_warmup:
        log.warmup_sent_count = (log.warmup_sent_count or 0) + 1
    else:
        log.campaign_sent_count = (log.campaign_sent_count or 0) + 1
    if not is_warmup:
        from app.services.credits import charge

        await charge(db, "email_send", 1, f"email:{row.id[:16]}", f"Email to {to}", idem=f"email:{row.id}")
    return {"status": "sent", "message_id": msg["Message-ID"], "id": row.id}
