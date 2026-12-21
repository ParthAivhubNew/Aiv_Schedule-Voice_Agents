"""Logo removal by email: a company writes to the platform mailbox asking us to stop showing its logo, and the logo is taken down.

The request is trusted when it comes from an address at the company's own website (legal@acme.co.uk for acme.co.uk) and the
receiving server did not mark it as forged. Then that site, and any of its sub-sites named in the email, are blocked and the sender
gets a confirmation. Anyone else (a free mailbox, a law firm, another domain) gets a reply asking them to write from the company's
own address. Nobody on our side has to act."""
from __future__ import annotations

import logging
import re
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid
from typing import Any, Dict, List, Tuple

from app.services import logos

logger = logging.getLogger("logo_takedown")

_ASK = re.compile(r"\b(remov\w*|take\w*\s+(?:\w+\s+)?down|takedown|delet\w*|withdraw\w*|stop\s+(?:using|showing|displaying))\b", re.I)
_DOMAIN = re.compile(r"\b((?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24})\b", re.I)
_SECOND_LEVEL = {"co.uk", "org.uk", "ac.uk", "gov.uk", "ltd.uk", "plc.uk", "me.uk", "net.uk", "nhs.uk", "sch.uk",
                 "com.au", "net.au", "org.au", "co.nz", "org.nz", "co.za", "co.in", "com.br", "co.jp", "com.sg", "com.hk", "co.ie"}
_FILES = {"png", "jpg", "jpeg", "gif", "svg", "webp", "pdf", "doc", "docx", "htm", "html", "php", "aspx", "zip", "txt", "eml"}
_FREE_MAIL = {"gmail.com", "googlemail.com", "outlook.com", "hotmail.com", "hotmail.co.uk", "live.com", "live.co.uk", "msn.com",
              "yahoo.com", "yahoo.co.uk", "icloud.com", "me.com", "mac.com", "aol.com", "proton.me", "protonmail.com", "gmx.com",
              "gmx.co.uk", "mail.com", "zoho.com", "yandex.com", "btinternet.com", "sky.com", "virginmedia.com", "talktalk.net"}


def is_request(m) -> bool:
    """A person's email that asks for a logo to be removed. Bounces, receipts, auto-replies and warm-up mail never are."""
    if m.is_bounce or m.is_receipt or m.auto_submitted or m.warmup_id:
        return False
    words = f"{m.subject}\n{(m.text or '')[:3000]}"
    return "logo" in words.lower() and bool(_ASK.search(words))


def site_of_domain(host: str) -> str:
    """The company's own site for a mail or web host: mail.acme.co.uk -> acme.co.uk, eu.acme.com -> acme.com."""
    parts = [p for p in (host or "").lower().strip(".").split(".") if p]
    if len(parts) < 2:
        return ""
    keep = 3 if ".".join(parts[-2:]) in _SECOND_LEVEL else 2
    return ".".join(parts[-keep:]) if len(parts) >= keep else ""


def sender_site(addr: str) -> str:
    domain = (addr or "").rsplit("@", 1)[-1].lower() if "@" in (addr or "") else ""
    return "" if not domain or domain in _FREE_MAIL else site_of_domain(domain)


def forged(auth: str) -> bool:
    """True when our receiving server says the sender's domain did not send it. No verdict at all is not counted as forged."""
    return "dmarc=fail" in auth or ("spf=fail" in auth and "dkim=pass" not in auth)


def decide(m, own_site: str = "") -> Tuple[str, List[str], List[str]]:
    """(action, sites to block, other sites named that this sender cannot ask for). action: block | unverified."""
    site = sender_site(m.from_addr)
    if not site or forged(m.auth_results or ""):
        return "unverified", [], []
    named = []
    for raw in _DOMAIN.findall(f"{m.subject}\n{(m.text or '')[:3000]}"):
        host = logos.host_of(raw)
        if host and host.rsplit(".", 1)[-1] not in _FILES and site_of_domain(host) not in ("", own_site) and host not in named:
            named.append(host)
    mine = [site] + [h for h in named if h != site and h.endswith("." + site)]
    others = [h for h in named if h != site and not h.endswith("." + site) and site_of_domain(h) and site_of_domain(h) != site]
    return "block", mine, list(dict.fromkeys(others))


def _reply(m, own: Dict[str, Any], body: str) -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = formataddr((own.get("from_name") or "Outreach", own["email"]))
    msg["To"] = m.from_addr
    msg["Subject"] = m.subject if m.subject.lower().startswith("re:") else f"Re: {m.subject or 'Logo removal'}"
    msg["Date"] = formatdate(usegmt=True)
    msg["Message-ID"] = make_msgid(domain=own["email"].split("@")[-1])
    msg["Auto-Submitted"] = "auto-replied"  # so an auto-responder on their side never answers back
    if m.message_id:
        msg["In-Reply-To"] = m.message_id
        msg["References"] = m.message_id
    msg.set_content(body)
    return msg


def done_text(sites: List[str], others: List[str]) -> str:
    lines = ["Thank you. We have stopped showing the logo for " + ", ".join(sites) + " in our software.",
             "",
             "The copy we held has been deleted and we will not fetch it again. Screens that already loaded it may keep showing it "
             "for up to 24 hours. The company's name and initials are still shown in its place."]
    if others:
        lines += ["", "You also named " + ", ".join(others) + ". To remove those, please email us from an address at that website."]
    return "\n".join(lines)


def unverified_text() -> str:
    return ("Thank you for your request to remove a logo.\n\n"
            "To make sure the request comes from the company itself, please send it from an email address at the company's own website. "
            "For example, write from name@acme.co.uk to remove the logo for acme.co.uk. Your logo is removed automatically as soon as "
            "that email arrives.")


async def process(messages: list, saved: Dict[str, Any]) -> int:
    """Act on every logo-removal email among the platform mailbox's new messages. Returns how many sites were blocked."""
    from app.core.tenancy import system_scope
    from app.database import AsyncSessionLocal
    from app.services import logo_job as LJ
    from app.services import mail_transport as T

    own = (saved.get("email") or "").lower()
    asks = [m for m in messages if m.from_addr and m.from_addr != own and is_request(m)]
    blocked = 0
    for m in asks:
        action, sites, others = decide(m, site_of_domain(own.rsplit("@", 1)[-1]))
        if action == "block":
            with system_scope():
                async with AsyncSessionLocal() as db:
                    for host in sites:
                        await LJ.block(db, host, f"Email: {m.subject or '(no subject)'}", m.from_addr)
                    await db.commit()
            blocked += len(sites)
            logger.info(f"[logo_takedown] blocked {sites} at the request of {m.from_addr}")
            body = done_text(sites, others)
        else:
            body = unverified_text()
        try:
            await T.send(saved["settings"], _reply(m, saved, body))
        except T.MailError as err:
            logger.warning(f"[logo_takedown] reply to {m.from_addr} failed: {err}")
    return blocked
