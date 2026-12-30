"""Website visitors: a snippet on the organisation's own site counts page views. A visitor is known when they arrived from one of the
organisation's campaign emails (links to its own site carry a signed tag) or gave their email in a form on the site (services/site_forms);
everyone else stays an anonymous visitor id. No IP address is kept and nobody is matched by IP."""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import re
import secrets
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.models import EmailEnrollment, LeadAccount, SiteTracker, SiteVisit

logger = logging.getLogger(__name__)

TAG = "aiv"
MAX_DOMAINS = 10
_SNIPPET = (Path(__file__).parent / "site_snippet.js").read_text(encoding="utf-8")
_URL = re.compile(r"https?://[^\s<>\"')\]]+", re.I)


class SiteError(ValueError):
    pass


def _secret() -> bytes:
    return hashlib.sha256(("site-visit:" + (settings.SECRET_KEY or "")).encode()).digest()


def visit_tag(enrollment_id: str) -> str:
    return f"{enrollment_id}.{hmac.new(_secret(), enrollment_id.encode(), hashlib.sha256).hexdigest()[:16]}"


def read_tag(tag: str) -> str:
    eid, _, mac = str(tag or "").rpartition(".")
    if not eid or not hmac.compare_digest(mac, hmac.new(_secret(), eid.encode(), hashlib.sha256).hexdigest()[:16]):
        return ""
    return eid


def host_of(value: str) -> str:
    v = str(value or "").strip().lower()
    host = urlparse(v if "://" in v else "https://" + v).hostname or ""
    return host[4:] if host.startswith("www.") else host


def clean_domains(raw: List[str]) -> List[str]:
    out: List[str] = []
    for d in raw or []:
        h = host_of(d)
        if h and "." in h and h not in out:
            out.append(h)
    return out[:MAX_DOMAINS]


async def tracker(db: AsyncSession) -> Optional[SiteTracker]:
    return (await db.execute(select(SiteTracker).limit(1))).scalars().first()


async def save_tracker(db: AsyncSession, domains: Optional[List[str]] = None, capture_forms: Optional[bool] = None) -> SiteTracker:
    """Change only what was given."""
    row = await tracker(db)
    if row is None:
        row = SiteTracker(id="st_" + secrets.token_urlsafe(12).replace("-", "").replace("_", "")[:16], domains=[])
        db.add(row)
    if domains is not None:
        row.domains = clean_domains(domains)
    if capture_forms is not None:
        row.capture_forms = capture_forms
    await db.flush()
    return row


def snippet(key: str) -> str:
    return f'<script async src="{settings.PUBLIC_BASE_URL.rstrip("/")}/api/v/{key}/t.js"></script>'


def script(key: str, capture_forms: bool = False) -> str:
    """The tracking script: a first-party visitor id in localStorage, the email tag when the page was opened from a campaign email, one beacon
    per page view and, when switched on, one per answered form. No cookies, no fingerprinting."""
    base = f"{settings.PUBLIC_BASE_URL.rstrip('/')}/api/v/{key}"
    values = {"HIT": f"{base}/hit", "FORM": f"{base}/form" if capture_forms else "", "TAG": TAG}
    return re.sub(r"__(HIT|FORM|TAG)__", lambda m: json.dumps(values[m.group(1)]), _SNIPPET)


def tag_text(text: str, enrollment_id: str, domains: List[str]) -> str:
    """Links in an email that point at the organisation's own site get the signed visitor tag, so a visit from it is known."""
    if not domains or not enrollment_id:
        return text
    tag = visit_tag(enrollment_id)

    def sub(m: "re.Match[str]") -> str:
        url = m.group(0)
        trail = ""
        while url and url[-1] in ".,;:!?":
            trail, url = url[-1] + trail, url[:-1]
        if host_of(url) not in domains:
            return url + trail
        p = urlparse(url)
        q = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True) if k != TAG] + [(TAG, tag)]
        return urlunparse(p._replace(query=urlencode(q))) + trail
    return _URL.sub(sub, text or "")


async def tag_links(db: AsyncSession, enr: EmailEnrollment, text: str) -> str:
    try:
        async with db.begin_nested():  # a failed read must not abort the send's transaction
            row = await tracker(db)
        return tag_text(text, enr.id, list(row.domains or [])) if row is not None else text
    except Exception as err:
        logger.debug("visit tags skipped: %s", err)
        return text


def clean_visitor(value: Any) -> str:
    return re.sub(r"[^a-z0-9]", "", str(value or "").lower())[:40]


async def record_hit(db: AsyncSession, row: SiteTracker, data: Dict[str, Any]) -> Optional[SiteVisit]:
    """One page view. Pages on sites the organisation didn't list are ignored. Call inside the organisation's scope."""
    url = str(data.get("url") or "")[:500]
    if host_of(url) not in (row.domains or []):
        return None
    vid = clean_visitor(data.get("vid"))
    if not vid:
        return None
    visit = SiteVisit(id=f"sv_{uuid.uuid4().hex[:16]}", visitor_id=vid, url=url, title=str(data.get("title") or "")[:200],
                      referrer=str(data.get("ref") or "")[:300], at=datetime.utcnow())
    eid = read_tag(str(data.get("tag") or "")[:120])
    enr = await db.get(EmailEnrollment, eid) if eid else None
    if enr is None:
        known = (await db.execute(select(SiteVisit).where(SiteVisit.visitor_id == vid, or_(SiteVisit.email != "", SiteVisit.lead_id != ""))
                                  .order_by(SiteVisit.at.desc()).limit(1))).scalars().first()
        if known is not None:
            visit.enrollment_id, visit.lead_id, visit.email = known.enrollment_id, known.lead_id, known.email
    else:
        visit.enrollment_id, visit.lead_id, visit.email = enr.id, enr.lead_id or "", enr.email or ""
    db.add(visit)
    await db.flush()
    if visit.lead_id and visit.enrollment_id:  # the workflow trigger promises someone from your emails
        from app.services import connections as C

        C.emit(row.org_id, "site.visited", {"id": visit.lead_id, "lead_id": visit.lead_id, "url": visit.url}, f"{visit.lead_id}:{visit.url}:{visit.at:%Y%m%d}")
    return visit


async def visitors(db: AsyncSession, days: int = 30, limit: int = 100) -> Dict[str, Any]:
    """Who visited in the last `days`: known people first (with their company and pages), then how many anonymous visitors."""
    since = datetime.utcnow() - timedelta(days=max(1, min(days, 365)))
    rows = (await db.execute(select(SiteVisit).where(SiteVisit.at >= since).order_by(SiteVisit.at.desc()).limit(5000))).scalars().all()
    known: Dict[str, Dict[str, Any]] = {}
    anon = set()
    for v in rows:
        if not (v.email or v.lead_id):
            anon.add(v.visitor_id)
            continue
        k = v.lead_id or v.email
        item = known.setdefault(k, {"lead_id": v.lead_id, "email": v.email, "company": "", "views": 0, "pages": [], "last_at": v.at.isoformat() + "Z"})
        item["views"] += 1
        if v.url not in item["pages"] and len(item["pages"]) < 5:
            item["pages"].append(v.url)
    ids = [x["lead_id"] for x in known.values() if x["lead_id"]]
    names = {a.id: a.name for a in (await db.execute(select(LeadAccount).where(LeadAccount.id.in_(ids)))).scalars().all()} if ids else {}
    for x in known.values():
        x["company"] = names.get(x["lead_id"], "")
    views = (await db.execute(select(func.count(SiteVisit.id)).where(SiteVisit.at >= since))).scalar() or 0
    return {"known": list(known.values())[:limit], "anonymous_visitors": len(anon), "page_views": views, "days": days}
