"""Answers people give in forms that are already on an organisation's own website (made with any tool). The visitor snippet sends them when
the organisation switched this on. Each form found becomes an InboundForm of kind "site", so its answers are checked, saved and shown like
those of a form built here. No tick-box of ours was shown, so an answer is never recorded as consent to be contacted."""
from __future__ import annotations

import hashlib
import re
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import InboundForm, InboundSubmission, LeadAccount, SiteTracker, SiteVisit
from app.services import inbound_forms as IF

KIND = "site"
COLLECTING, PAUSED = "collecting", "paused"
MAX_SITE_FORMS = 50

_GUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
_REFUSE = re.compile(r"passw|card (number|no\b|holder)|cardnumber|(credit|debit) ?card|\bcv[vc]2?\b|security code")
_DROP = re.compile(r"\biban\b|sort code|account (number|no\b)|\bssn\b|social security|national insurance|\bnino\b|passport|\bpin\b|date of birth|\bdob\b|birthday")
_FIRST = re.compile(r"^(your )?(first ?name|fname|given ?name|forename)$")
_LAST = re.compile(r"^(your )?(last ?name|lname|surname|family ?name)$")
_MAPS = (
    ("website", re.compile(r"^(your |company )?(website|web site|website url|url)$")),
    ("phone", re.compile(r"\b(phone|telephone|mobile|tel)\b|phonenumber|mobilephone")),
    ("name", re.compile(r"^(your )?(company|organi[sz]ation|business|firm|employer)( ?name)?$")),
    ("contact_title", re.compile(r"^(your )?(job ?title|job ?role|role|position|organization title)$")),
    ("contact_name", re.compile(r"^(your |contact )?(full ?)?name$")),
    ("notes", re.compile(r"^(your |a )?(message|comments?|enquiry|inquiry|notes?|how can we help( you)?)$")),
)


def _words(value: Any) -> str:
    s = re.sub(r"([a-z])([A-Z])", r"\1 \2", str(value or ""))
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def _card_number(value: str) -> bool:
    digits = re.sub(r"[ \-]", "", value)
    if not re.fullmatch(r"\d{13,19}", digits):
        return False
    total = sum(sum(divmod(int(d) * 2, 10)) if i % 2 else int(d) for i, d in enumerate(reversed(digits)))
    return total % 10 == 0


def _target(names: List[str]) -> str:
    for n in names:
        if _FIRST.match(n):
            return "first"
        if _LAST.match(n):
            return "last"
        for target, rx in _MAPS:
            if rx.search(n):
                return target
    return ""


def read_answer(raw: Any) -> Optional[Tuple[str, List[Dict[str, Any]], Dict[str, str]]]:
    """(email, the form's fields, its answers) from what the snippet sent; None when there is no usable email or the form takes a
    password or a card. Checked here as well as in the browser, because anyone can post to this address."""
    if not isinstance(raw, list):
        return None
    email, fields, answers, name = "", [], {}, {}
    for f in raw[:IF.MAX_BODY_KEYS]:
        if not isinstance(f, dict):
            continue
        key, label = IF.clean_text(f.get("k"), 80), IF.clean_text(f.get("l"), 80).rstrip(" *:")
        names = [w for w in (_words(f.get("a")), _words(key), _words(label)) if w]
        if any(_REFUSE.search(n) for n in names) or str(f.get("t")) == "password":
            return None
        value = IF.clean_text(f.get("v"), IF.MAX_VALUE, keep_plus=True)
        fid = IF._KEY.sub("_", key.lower()).strip("_")[:30]
        if not value or not fid or any(_DROP.search(n) for n in names):
            continue
        plain = IF.clean_text(f.get("v"), 254, formula_guard=False).lower()
        if IF._EMAIL.match(plain) and (not email or plain == email):
            if not email:
                email = plain
                fields.append(_field("email", "email", label or "Email", "email"))
                answers["email"] = plain
            continue
        target = _target(names) or ("phone" if str(f.get("t")) == "tel" else "")
        if target == "phone" and not re.fullmatch(r"[+\d][\d ()\-.]{5,24}", value):
            target = ""
        if target != "phone" and _card_number(value):
            continue
        if target in ("first", "last"):
            name.setdefault(target, value)
            continue
        if fid == "email":
            fid = "email_other"
        if fid in answers:
            answers[fid] = f"{answers[fid]}, {value}"[:IF.MAX_VALUE]
            continue
        if len(fields) >= IF.MAX_FIELDS - 1:
            continue
        kind = {"phone": "phone", "contact_name": "name"}.get(target, "text")
        fields.append(_field(fid, kind, label or key.replace("_", " ").replace("-", " ").capitalize(), target or f"custom:{fid}"))
        answers[fid] = value
    if not email:
        return None
    if name and not any(f["maps_to"] == "contact_name" for f in fields):
        fields.insert(0, _field("full_name", "name", "Name", "contact_name"))
        answers["full_name"] = " ".join(name[k] for k in ("first", "last") if k in name)
    return email, fields, answers


def _field(fid: str, ftype: str, label: str, maps_to: str) -> Dict[str, Any]:
    return {"id": fid, "type": ftype, "label": label, "placeholder": "", "required": ftype == "email", "maps_to": maps_to, "options": [], "share_to_company": False}


def form_key(host: str, form: Dict[str, Any], fields: List[Dict[str, Any]]) -> str:
    """The same form gets the same key on every page it sits on. Long numbers in an id are left out: some tools make a new one per visit."""
    ref = str(form.get("id") or form.get("name") or "").lower()[:120]
    guid = _GUID.search(ref)
    ref = guid.group(0) if guid else re.sub(r"\d{5,}", "#", ref)
    ref = ref or "fields:" + ",".join(sorted(f["id"] for f in fields))
    return hashlib.sha256(f"{host}|{ref}".encode()).hexdigest()[:32]


async def _find_or_add(db: AsyncSession, key: str, host: str, page: str, form: Dict[str, Any], fields: List[Dict[str, Any]]) -> Optional[InboundForm]:
    row = (await db.execute(select(InboundForm).where(InboundForm.kind == KIND, InboundForm.external_key == key))).scalars().first()
    if row is None:
        held = (await db.execute(select(func.count()).select_from(InboundForm).where(InboundForm.kind == KIND))).scalar() or 0
        if held >= MAX_SITE_FORMS:
            return None
        path = urlparse(page).path.rstrip("/")
        row = InboundForm(id=f"frm_{uuid.uuid4().hex[:14]}", name=IF.clean_text(form.get("title"), 80) or f"Form on {host}{path}"[:80], kind=KIND, external_key=key,
                          status=COLLECTING, fields=fields, published_fields=fields, settings=IF.clean_settings({"list_name": "Website form leads"}), public_key=IF.new_key())
        db.add(row)
    elif row.status != COLLECTING:
        return None
    else:
        known = {f["id"] for f in row.fields or []}
        merged = ((row.fields or []) + [f for f in fields if f["id"] not in known])[:IF.MAX_FIELDS * 2]
        if len(merged) != len(row.fields or []):
            row.fields = row.published_fields = merged
    row.page_url = page
    await db.flush()
    return row


async def name_visits(db: AsyncSession, visitor_id: str, email: str) -> None:
    """The person's earlier visits get their email, and so does their latest one, which later visits copy. A visit named by a campaign email's signed
    tag is left as it is."""
    if not visitor_id:
        return
    latest = (await db.execute(select(SiteVisit.id).where(SiteVisit.visitor_id == visitor_id).order_by(SiteVisit.at.desc()).limit(1))).scalar()
    lead_id = (await db.execute(select(LeadAccount.id).where(func.lower(LeadAccount.email) == email).limit(1))).scalar() or ""
    await db.execute(update(SiteVisit).where(
        SiteVisit.visitor_id == visitor_id, SiteVisit.enrollment_id == "",
        or_(SiteVisit.id == latest, (SiteVisit.email == "") & (SiteVisit.lead_id == ""))).values(email=email, lead_id=lead_id))


async def _fill_lead(db: AsyncSession, sub: InboundSubmission, form: InboundForm) -> None:
    """A fuller second answer completes the lead that this form's first one made. Nothing already there is changed."""
    lead = await db.get(LeadAccount, sub.lead_id) if sub.lead_id else None
    if lead is None or lead.source_url != f"form:{form.id}":
        return
    cols = IF.lead_fields(form.fields or [], sub.payload or {})
    for col in ("contact_name", "phone", "website", "contact_title", "notes"):
        if cols.get(col) and not (getattr(lead, col, "") or "").strip():
            setattr(lead, col, cols[col])
    if cols.get("custom"):
        lead.custom = {**cols["custom"], **(lead.custom or {})}


async def record(db: AsyncSession, tracker: SiteTracker, data: Dict[str, Any]) -> Optional[InboundSubmission]:
    """One answer from a form on the organisation's own site, or None when it is not taken. Call inside the organisation's scope; the caller commits."""
    from app.services.site_visits import clean_visitor, host_of

    page = str(data.get("url") or "")[:500].split("?")[0].split("#")[0]
    host = host_of(page)
    if not tracker.capture_forms or not re.match(r"https?://", page) or host not in (tracker.domains or []):
        return None
    got = read_answer(data.get("fields"))
    if got is None:
        return None
    email, fields, answers = got
    form = data.get("form") if isinstance(data.get("form"), dict) else {}
    key = form_key(host, form, fields)
    await IF.lock_person(db, tracker.id, "site-forms")  # two first answers at once must not make the form twice
    row = await _find_or_add(db, key, host, page, form, fields)
    if row is None:
        return None
    visitor = clean_visitor(data.get("vid"))
    today = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    sub = (await db.execute(select(InboundSubmission).where(InboundSubmission.form_id == row.id, InboundSubmission.email == email, InboundSubmission.created_at >= today)
                            .order_by(InboundSubmission.created_at.desc()).limit(1))).scalars().first()
    if sub is not None:  # sent again, often because the site's own checks refused the first try
        sub.payload = {**(sub.payload or {}), **answers}
        await _fill_lead(db, sub, row)
    else:
        if await IF.submissions_today(db, row.id) >= int((row.settings or {}).get("daily_limit") or IF.DEFAULT_DAILY_LIMIT):
            return None
        sub = InboundSubmission(id=f"sub_{uuid.uuid4().hex[:16]}", form_id=row.id, schema_version=row.schema_version or 1, payload={**answers, "_meta": {"page": page}}, email=email, status="pending")
        db.add(sub)
    await db.flush()
    await name_visits(db, visitor, email)
    return sub
