"""One-way sync to the organisation's own CRM (Salesforce first, then HubSpot). Only what the organisation owns goes: its saved companies,
the contact on each, its deals and its activity timeline. The shared people store never goes, and a value whose source may not leave the
app (data_policy) is left out. A record sent once is updated, never added twice (crm_links)."""
from __future__ import annotations

import hashlib
import hmac
import logging
import os
import time
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlencode

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.models import ContactEvent, CrmLink, Deal, LeadAccount
from app.services import data_policy as DP
from app.services.secret_box import open_secret, seal_secret

logger = logging.getLogger(__name__)

PROVIDERS = ("salesforce", "hubspot")
NAMES = {"salesforce": "Salesforce", "hubspot": "HubSpot"}
BATCH = 200
EVENTS_PER_COMPANY = 20
SF_VERSION = "v60.0"
SF_STAGES = {"interested": "Qualification", "meeting": "Needs Analysis", "won": "Closed Won", "lost": "Closed Lost"}
HS_STAGES = {"interested": "qualifiedtobuy", "meeting": "appointmentscheduled", "won": "closedwon", "lost": "closedlost"}


class CrmError(ValueError):
    pass


def _env(provider: str) -> Tuple[str, str]:
    p = provider.upper()
    return os.getenv(f"{p}_CLIENT_ID", ""), os.getenv(f"{p}_CLIENT_SECRET", "")


def configured(provider: str) -> bool:
    return all(_env(provider))


def redirect_uri(provider: str) -> str:
    return f"{settings.PUBLIC_BASE_URL.rstrip('/')}/api/crm/{provider}/callback"


def _doc_key(org_id: str, provider: str) -> str:
    return f"crm:{org_id}:{provider}"


def _secret() -> bytes:
    return hashlib.sha256(("crm-state:" + (settings.SECRET_KEY or "")).encode()).digest()


def make_state(org_id: str, provider: str, now: Optional[float] = None) -> str:
    body = f"{org_id}|{provider}|{int(now or time.time())}"
    return f"{body}|{hmac.new(_secret(), body.encode(), hashlib.sha256).hexdigest()[:24]}"


def read_state(state: str, now: Optional[float] = None) -> Tuple[str, str]:
    parts = str(state or "").split("|")
    if len(parts) != 4:
        return "", ""
    body = "|".join(parts[:3])
    if not hmac.compare_digest(parts[3], hmac.new(_secret(), body.encode(), hashlib.sha256).hexdigest()[:24]):
        return "", ""
    if (now or time.time()) - int(parts[2]) > 900:
        return "", ""
    return parts[0], parts[1]


def auth_url(org_id: str, provider: str) -> str:
    if provider not in PROVIDERS:
        raise CrmError("That CRM isn't one we connect to.")
    cid, _ = _env(provider)
    if not cid:
        raise CrmError(f"{NAMES[provider]} isn't set up on this server yet.")
    state = make_state(org_id, provider)
    if provider == "salesforce":
        return "https://login.salesforce.com/services/oauth2/authorize?" + urlencode(
            {"response_type": "code", "client_id": cid, "redirect_uri": redirect_uri(provider), "scope": "api refresh_token", "state": state})
    return "https://app.hubspot.com/oauth/authorize?" + urlencode(
        {"client_id": cid, "redirect_uri": redirect_uri(provider), "state": state,
         "scope": "crm.objects.companies.write crm.objects.contacts.write crm.objects.deals.write"})


async def _token_call(provider: str, data: Dict[str, str]) -> Dict[str, Any]:
    cid, secret = _env(provider)
    url = "https://login.salesforce.com/services/oauth2/token" if provider == "salesforce" else "https://api.hubapi.com/oauth/v1/token"
    async with httpx.AsyncClient(timeout=20) as c:
        r = await c.post(url, data={**data, "client_id": cid, "client_secret": secret, "redirect_uri": redirect_uri(provider)})
    if r.status_code >= 400:
        raise CrmError(f"{NAMES[provider]} said no ({r.status_code}). Try connecting again.")
    return r.json()


async def connect(db: AsyncSession, org_id: str, provider: str, code: str) -> None:
    from app.services import credits as K

    tok = await _token_call(provider, {"grant_type": "authorization_code", "code": code})
    doc = {"access": seal_secret(tok.get("access_token", "")), "refresh": seal_secret(tok.get("refresh_token", "")),
           "instance_url": tok.get("instance_url", ""), "expires_at": time.time() + int(tok.get("expires_in") or 3600) - 60,
           "connected_at": datetime.utcnow().isoformat() + "Z"}
    await K._put_doc(db, _doc_key(org_id, provider), doc)


async def disconnect(db: AsyncSession, org_id: str, provider: str) -> None:
    from app.services import credits as K

    await K._put_doc(db, _doc_key(org_id, provider), {})


async def status(db: AsyncSession, org_id: str) -> List[Dict[str, Any]]:
    from app.services import credits as K

    out = []
    for p in PROVIDERS:
        doc = await K._get_doc(db, _doc_key(org_id, p))
        out.append({"provider": p, "name": NAMES[p], "configured": configured(p), "connected": bool(doc.get("refresh") or doc.get("access")),
                    "connected_at": doc.get("connected_at"), "last_sync": doc.get("last_sync")})
    return out


async def _access(db: AsyncSession, org_id: str, provider: str) -> Dict[str, Any]:
    from app.services import credits as K

    doc = await K._get_doc(db, _doc_key(org_id, provider))
    if not doc.get("access"):
        raise CrmError(f"Connect {NAMES[provider]} first.")
    if time.time() >= float(doc.get("expires_at") or 0) and doc.get("refresh"):
        tok = await _token_call(provider, {"grant_type": "refresh_token", "refresh_token": open_secret(doc["refresh"])})
        doc["access"] = seal_secret(tok.get("access_token", ""))
        doc["expires_at"] = time.time() + int(tok.get("expires_in") or 3600) - 60
        if tok.get("refresh_token"):
            doc["refresh"] = seal_secret(tok["refresh_token"])
        if tok.get("instance_url"):
            doc["instance_url"] = tok["instance_url"]
        await K._put_doc(db, _doc_key(org_id, provider), doc)
    return {"token": open_secret(doc["access"]), "instance_url": doc.get("instance_url", ""), "doc": doc}


def _ok(lead: LeadAccount, field: str) -> str:
    value = str(getattr(lead, field, "") or "")
    return value if value and DP.exportable(DP.source_of_value(lead.field_sources, field)) else ""


def _split(name: str) -> Tuple[str, str]:
    words = (name or "").split()
    return (" ".join(words[:-1]), words[-1]) if len(words) > 1 else ("", words[0] if words else "")


def company_fields(provider: str, lead: LeadAccount) -> Dict[str, Any]:
    if provider == "salesforce":
        f = {"Name": lead.name, "Website": _ok(lead, "website"), "Phone": _ok(lead, "phone"), "Industry": lead.industry or "",
             "BillingStreet": lead.address or "", "BillingPostalCode": lead.postcode or ""}
    else:
        f = {"name": lead.name, "domain": lead.domain or "", "website": _ok(lead, "website"), "phone": _ok(lead, "phone"),
             "industry": "", "address": lead.address or "", "zip": lead.postcode or ""}
    return {k: v for k, v in f.items() if v}


def contact_fields(provider: str, lead: LeadAccount, company_remote: str) -> Optional[Dict[str, Any]]:
    if not (lead.contact_name or "").strip():
        return None
    first, last = _split(lead.contact_name)
    mail = _ok(lead, "email")
    if provider == "salesforce":
        f = {"FirstName": first, "LastName": last, "Title": lead.contact_title or "", "Email": mail, "Phone": _ok(lead, "phone"), "AccountId": company_remote}
    else:
        f = {"firstname": first, "lastname": last, "jobtitle": lead.contact_title or "", "email": mail, "company": lead.name}
    return {k: v for k, v in f.items() if v}


def deal_fields(provider: str, d: Deal, company_remote: str) -> Dict[str, Any]:
    close = (d.close_date or (d.closed_at or d.created_at or datetime.utcnow()).date()).isoformat()
    if provider == "salesforce":
        return {"Name": d.name, "Amount": d.value or 0, "StageName": SF_STAGES[d.stage], "CloseDate": close, "AccountId": company_remote}
    return {"dealname": d.name, "amount": str(d.value or 0), "dealstage": HS_STAGES[d.stage], "pipeline": "default", "closedate": close + "T00:00:00Z"}


def activity_fields(provider: str, e: ContactEvent, company_remote: str) -> Dict[str, Any]:
    at = e.at or datetime.utcnow()
    if provider == "salesforce":
        return {"Subject": f"{(e.kind or 'note').title()}: {(e.summary or '')[:200]}", "Description": e.summary or "", "Status": "Completed",
                "ActivityDate": at.date().isoformat(), "WhatId": company_remote}
    return {"hs_note_body": f"{(e.kind or 'note').title()}: {e.summary or ''}", "hs_timestamp": at.strftime("%Y-%m-%dT%H:%M:%SZ")}


class _Client:
    """Create or update one record in the CRM. Returns the CRM's id."""

    def __init__(self, provider: str, token: str, instance_url: str, http: httpx.AsyncClient):
        self.provider, self.token, self.base, self.http = provider, token, instance_url.rstrip("/"), http

    def _path(self, kind: str) -> str:
        if self.provider == "salesforce":
            obj = {"company": "Account", "contact": "Contact", "deal": "Opportunity", "activity": "Task"}[kind]
            return f"{self.base}/services/data/{SF_VERSION}/sobjects/{obj}"
        obj = {"company": "companies", "contact": "contacts", "deal": "deals", "activity": "notes"}[kind]
        return f"https://api.hubapi.com/crm/v3/objects/{obj}"

    async def upsert(self, kind: str, fields: Dict[str, Any], remote_id: str = "") -> str:
        h = {"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"}
        body = fields if self.provider == "salesforce" else {"properties": fields}
        if remote_id:
            r = await self.http.patch(f"{self._path(kind)}/{remote_id}", json=body, headers=h)
            if r.status_code < 300:
                return remote_id
            if r.status_code != 404:
                raise CrmError(f"{r.status_code}: {r.text[:200]}")
        r = await self.http.post(self._path(kind), json=body, headers=h)
        if r.status_code >= 300:
            raise CrmError(f"{r.status_code}: {r.text[:200]}")
        return str(r.json().get("id") or "")


async def _links(db: AsyncSession, provider: str) -> Dict[Tuple[str, str], CrmLink]:
    rows = (await db.execute(select(CrmLink).where(CrmLink.provider == provider))).scalars().all()
    return {(r.kind, r.local_id): r for r in rows}


async def _send(db: AsyncSession, client: _Client, links: Dict[Tuple[str, str], CrmLink], kind: str, local_id: str, fields: Dict[str, Any],
                counts: Dict[str, int]) -> str:
    link = links.get((kind, local_id))
    if link is None:
        link = CrmLink(id=f"crm_{uuid.uuid4().hex[:14]}", provider=client.provider, kind=kind, local_id=local_id)
        db.add(link)
        links[(kind, local_id)] = link
    try:
        link.remote_id = await client.upsert(kind, fields, link.remote_id or "")
        link.status, link.error = "synced", ""
        counts[kind] = counts.get(kind, 0) + 1
    except (CrmError, httpx.HTTPError) as err:
        link.status, link.error = "failed", str(err)[:300]
        counts["failed"] = counts.get("failed", 0) + 1
    link.synced_at = datetime.utcnow()
    return link.remote_id if link.status == "synced" else ""


async def sync(db: AsyncSession, org_id: str, provider: str, http: Optional[httpx.AsyncClient] = None,
               lead_ids: Optional[List[str]] = None) -> Dict[str, int]:
    """Send the organisation's saved companies (newest first, up to BATCH a run, or only lead_ids), each one's contact, deals and recent activity."""
    from app.services import credits as K

    if provider not in PROVIDERS:
        raise CrmError("That CRM isn't one we connect to.")
    auth = await _access(db, org_id, provider)
    links = await _links(db, provider)
    counts: Dict[str, int] = {}
    own = http is None
    http = http or httpx.AsyncClient(timeout=20)
    try:
        client = _Client(provider, auth["token"], auth["instance_url"], http)
        q = select(LeadAccount).where(LeadAccount.id.in_(lead_ids)) if lead_ids else select(LeadAccount)
        leads = (await db.execute(q.order_by(LeadAccount.created_at.desc()).limit(BATCH))).scalars().all()
        for lead in leads:
            company = await _send(db, client, links, "company", lead.id, company_fields(provider, lead), counts)
            if not company:
                continue
            person = contact_fields(provider, lead, company)
            if person:
                await _send(db, client, links, "contact", lead.id, person, counts)
            for d in (await db.execute(select(Deal).where(Deal.lead_id == lead.id))).scalars().all():
                await _send(db, client, links, "deal", d.id, deal_fields(provider, d, company), counts)
            events = (await db.execute(select(ContactEvent).where(ContactEvent.lead_id == lead.id).order_by(ContactEvent.at.desc()).limit(EVENTS_PER_COMPANY))).scalars().all()
            for e in events:
                if ("activity", e.id) not in links:
                    await _send(db, client, links, "activity", e.id, activity_fields(provider, e, company), counts)
    finally:
        if own:
            await http.aclose()
    doc = auth["doc"]
    doc["last_sync"] = {"at": datetime.utcnow().isoformat() + "Z", **counts}
    await K._put_doc(db, _doc_key(org_id, provider), doc)
    await db.flush()
    return counts
