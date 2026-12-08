"""The consent ledger: proof that someone agreed to be contacted, or stopped agreeing.

Every consent anywhere in the app ends up as a line in consent_ledger (models.ConsentLedger), never edited, so any consent can be traced to its
source with the exact wording, the privacy link, the time and, for a web form, the IP address. A withdrawal, an unsubscribe and a
"do not contact" are new lines too.

Writers:
  add(db, ...)         explicit: the web form (with IP and wording), anything that knows its own context.
  the session hook     implicit: a saved company given a consent basis (declaration, advisor's record, any other code), a recorded permission, a
                       do-not-contact entry, an unsubscribe. So no writer has to remember to log, and nothing can grant consent without a line.
Readers:
  ledger_ok(...)       the send gate: a campaign emails a sole trader or partnership only when the newest ledger line for them is a grant.
  history(...)         the admin's consent history for one business, company or address (also as CSV).
"""
from __future__ import annotations

import csv
import io
import logging
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional, Sequence

from sqlalchemy import or_, select

from app.models.models import ConsentLedger

logger = logging.getLogger("consent_ledger")

GRANTED = "granted"
STOPS = ("withdrawn", "unsubscribed", "dnc")
CSV_HEAD = ["when", "event", "channel", "basis", "source", "source_ref", "form_id", "company_id", "business_id", "address", "phone", "wording",
            "wording_version", "privacy_url", "ip", "recorded_by"]


def _addr(value: Any) -> str:
    return str(value or "").strip().lower()


def line(*, event: str, channel: str = "email", lead_id: str = "", business_id: str = "", address: str = "", phone: str = "", basis: str = "",
         source: str = "", source_ref: str = "", form_id: str = "", wording: str = "", wording_version: str = "", privacy_url: str = "", ip: str = "",
         user_agent: str = "", by_id: str = "", by_name: str = "", at: Optional[datetime] = None) -> ConsentLedger:
    """A new ledger line (not yet added to a session)."""
    return ConsentLedger(event=event, channel=channel, lead_id=lead_id or "", business_id=business_id or "", address=_addr(address), phone=phone or "",
                         basis=basis or "", source=source or "", source_ref=source_ref or "", form_id=form_id or "", wording=wording or "",
                         wording_version=wording_version or "", privacy_url=privacy_url or "", ip=ip or "", user_agent=(user_agent or "")[:300],
                         by_id=by_id or "", by_name=by_name or "", at=at or datetime.utcnow())


async def add(db, **fields: Any) -> ConsentLedger:
    """Add a line and mark the company as covered by an explicit write, so the session hook does not log the same act again. The caller commits."""
    row = line(**fields)
    db.add(row)
    if row.lead_id:
        db.sync_session.info.setdefault("cl_explicit", set()).add(row.lead_id)
    await db.flush()
    return row


# -- reading -------------------------------------------------------------------------------------------------------------
async def newest_by_company(db, accounts: Iterable[Any], channel: str = "email") -> Dict[str, Optional[ConsentLedger]]:
    """{lead id: the newest ledger line for that company (matched by its id or its address), or None}. One query per 500 companies."""
    accs = [a for a in accounts if a is not None]
    out: Dict[str, Optional[ConsentLedger]] = {a.id: None for a in accs}
    for i in range(0, len(accs), 500):
        part = accs[i:i + 500]
        ids = [a.id for a in part]
        addrs = sorted({_addr(a.email) for a in part if _addr(a.email)})
        cond = [ConsentLedger.lead_id.in_(ids)]
        if addrs:
            cond.append(ConsentLedger.address.in_(addrs))
        rows = (await db.execute(select(ConsentLedger).where(ConsentLedger.channel == channel, or_(*cond)).order_by(ConsentLedger.at.asc()))).scalars().all()
        by_id: Dict[str, ConsentLedger] = {}
        by_addr: Dict[str, ConsentLedger] = {}
        for r in rows:  # oldest first, so the last one kept is the newest
            if r.lead_id:
                by_id[r.lead_id] = r
            if r.address:
                by_addr[r.address] = r
        for a in part:
            mine = [x for x in (by_id.get(a.id), by_addr.get(_addr(a.email))) if x is not None]
            out[a.id] = max(mine, key=lambda x: x.at) if mine else None
    return out


async def ledger_ok(db, accounts: Iterable[Any]) -> Dict[str, bool]:
    """{lead id: True} when the newest email line for the company is a grant. No line, or a newest line that withdraws, unsubscribes or says do
    not contact, is False."""
    got = await newest_by_company(db, accounts)
    return {i: bool(r is not None and r.event == GRANTED) for i, r in got.items()}


def view(r: ConsentLedger) -> Dict[str, Any]:
    return {"id": r.id, "at": r.at.isoformat() + "Z" if r.at else "", "event": r.event, "channel": r.channel, "basis": r.basis, "source": r.source,
            "source_ref": r.source_ref, "form_id": r.form_id, "company_id": r.lead_id, "business_id": r.business_id, "address": r.address, "phone": r.phone,
            "wording": r.wording, "wording_version": r.wording_version, "privacy_url": r.privacy_url, "ip": r.ip, "recorded_by": r.by_name or r.by_id}


async def history(db, *, lead_id: str = "", business_id: str = "", address: str = "") -> List[Dict[str, Any]]:
    """Every line for a company, a register business or an address, oldest first. A company is matched by its id and its address, so the lines
    written before it was saved are included."""
    cond = []
    if lead_id:
        cond.append(ConsentLedger.lead_id == lead_id)
        from app.models.models import LeadAccount

        acc = (await db.execute(select(LeadAccount).where(LeadAccount.id == lead_id))).scalars().first()
        if acc is not None:
            if acc.business_record_id:
                business_id = business_id or acc.business_record_id
            address = address or acc.email or ""
    if business_id:
        cond.append(ConsentLedger.business_id == business_id)
    if _addr(address):
        cond.append(ConsentLedger.address == _addr(address))
    if not cond:
        return []
    rows = (await db.execute(select(ConsentLedger).where(or_(*cond)).order_by(ConsentLedger.at.asc(), ConsentLedger.id.asc()))).scalars().all()
    return [view(r) for r in rows]


def to_csv(rows: Sequence[Dict[str, Any]]) -> str:
    """The history as CSV. A cell starting with = + - or @ is prefixed so a spreadsheet never runs it as a formula."""
    def safe(v: Any) -> str:
        s = str(v if v is not None else "")
        return "'" + s if s[:1] in ("=", "+", "-", "@") else s

    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(CSV_HEAD)
    for r in rows:
        w.writerow([safe(x) for x in (r["at"], r["event"], r["channel"], r["basis"], r["source"], r["source_ref"], r["form_id"], r["company_id"], r["business_id"],
                                      r["address"], r["phone"], r["wording"], r["wording_version"], r["privacy_url"], r["ip"], r["recorded_by"])])
    return out.getvalue()


# -- the hook: any consent written anywhere leaves a line ------------------------------------------------------------------------------
_GRANT_BASES = ("opted_in", "existing_customer", "enquiry")


def _gather(session, ctx) -> None:
    from sqlalchemy.orm import attributes

    from app.models.models import ContactPermission, DoNotContact, EmailSuppression, LeadAccount

    seen = session.info.setdefault("cl", [])
    for obj in list(session.new) + list(session.dirty):
        if isinstance(obj, LeadAccount):
            hist = attributes.get_history(obj, "consent_basis", passive=attributes.PASSIVE_NO_INITIALIZE)
            if not hist.has_changes():
                continue
            new = (hist.added or [""])[0] or ""
            old = (hist.deleted or [""])[0] or ""
            if new and new != "not_sure":
                seen.append(("account_grant", obj.id, obj.business_record_id or "", _addr(obj.email), new, getattr(obj, "consent_id", "") or ""))
            elif not new and old and old != "not_sure":
                seen.append(("account_withdraw", obj.id, obj.business_record_id or "", _addr(obj.email), old, ""))
        elif isinstance(obj, ContactPermission) and obj in session.new:
            seen.append(("permission", obj.business_id, obj.channel, bool(obj.granted), _addr(obj.email), obj.id, obj.method or "", obj.wording or "",
                         obj.wording_version or "", obj.basis or "", obj.by_id or "", obj.by_name or "", obj.at))
        elif isinstance(obj, DoNotContact) and obj in session.new:
            seen.append(("dnc", obj.business_id or "", _addr(obj.email), obj.phone or "", list(obj.channels or ["call", "email", "social"]), obj.id,
                         obj.reason or "", obj.name or ""))
        elif isinstance(obj, EmailSuppression) and obj in session.new and obj.org_id:
            seen.append(("suppression", _addr(obj.email), obj.id, obj.reason or "", obj.source or ""))


def _write(session) -> None:
    """Runs in before_commit, after the pending changes are flushed: turn what was gathered into ledger lines."""
    session.flush()
    seen = session.info.pop("cl", None)
    explicit = session.info.pop("cl_explicit", set())
    if not seen:
        return
    from app.models.models import ConsentDeclaration
    permitted = {x[4] for x in seen if x[0] == "permission" and x[3] and x[2] == "email"}  # an address a recorded permission already logged
    for ev in seen:
        kind = ev[0]
        if kind in ("account_grant", "account_withdraw"):
            _k, lead_id, biz, addr, basis, decl_id = ev
            if lead_id in explicit or (kind == "account_grant" and addr in permitted):
                continue
            if kind == "account_withdraw":
                session.add(line(event="withdrawn", lead_id=lead_id, business_id=biz, address=addr, basis=basis, source="account"))
                continue
            decl = session.get(ConsentDeclaration, decl_id) if decl_id else None
            if decl is not None:
                session.add(line(event=GRANTED, lead_id=lead_id, business_id=biz, address=addr, basis=basis, source="declaration", source_ref=decl.id,
                                 wording=decl.wording or "", wording_version=decl.wording_version or "", by_id=decl.declared_by or "",
                                 by_name=decl.declared_by_name or "", at=decl.declared_at))
            else:
                session.add(line(event=GRANTED, lead_id=lead_id, business_id=biz, address=addr, basis=basis, source="account"))
        elif kind == "permission":
            _k, biz, channel, granted, addr, pid, method, wording, version, basis, by_id, by_name, at = ev
            session.add(line(event=GRANTED if granted else "withdrawn", channel=channel, business_id=biz, address=addr, basis=basis or method, source="territory",
                             source_ref=pid, wording=wording, wording_version=version, by_id=by_id, by_name=by_name, at=at))
        elif kind == "dnc":
            _k, biz, addr, phone, channels, did, reason, name = ev
            for ch in ("email", "call"):
                if ch in channels or "all" in channels:
                    session.add(line(event="dnc", channel=ch, business_id=biz, address=addr, phone=phone, source="dnc", source_ref=did, wording=reason, by_name=name))
        elif kind == "suppression":
            _k, addr, sid, reason, source = ev
            if addr:
                session.add(line(event="unsubscribed" if reason == "unsubscribe" else "dnc", address=addr, source="unsubscribe" if reason == "unsubscribe" else "dnc",
                                 source_ref=sid, wording=f"{reason} ({source})".strip()))
    session.flush()


def install_hooks() -> None:
    from sqlalchemy import event
    from sqlalchemy.orm import Session

    if getattr(install_hooks, "done", False):
        return
    install_hooks.done = True
    event.listen(Session, "after_flush", _gather)
    event.listen(Session, "before_commit", _write)
    event.listen(Session, "after_rollback", lambda session: (session.info.pop("cl", None), session.info.pop("cl_explicit", None)))


install_hooks()
