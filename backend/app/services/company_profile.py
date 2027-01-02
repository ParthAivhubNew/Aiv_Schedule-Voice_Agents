"""One company, everything we hold about it, in the shape the company page shows.

Nothing here is guessed. Facts come from the stored record (the register's own file, the people read from the registry, a lookup that passed
the guardrail), and every contact detail says where it came from. "Why now" signals are worked out from those facts only, so the page can say
"accounts are overdue" or "a director left this year" and point at the field it came from.
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional

from sqlalchemy import case, func, or_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.models.models import BusinessRecord, ContactEvent, EmailCampaign, EmailEnrollment, LeadAccount
from app.services import business_records
from app.services import fit_score as FS
from app.services import company_contacts as CC
from app.services import contact_names, lead_filters, next_action

logger = logging.getLogger("company_profile")

SIZE_WORDS = {"micro": "Micro", "small": "Small", "medium_large": "Medium or large", "dormant": "Dormant"}
ACCOUNTS_WORDS = {
    "MICRO ENTITY": "Micro-entity accounts", "SMALL": "Small company accounts", "FULL": "Full accounts", "GROUP": "Group accounts", "DORMANT": "Dormant accounts",
    "TOTAL EXEMPTION SMALL": "Small company accounts", "TOTAL EXEMPTION FULL": "Exempt accounts", "UNAUDITED ABRIDGED": "Abridged accounts",
}
CLOSED_WORDS = ("liquidation", "administration", "receiver", "dissolved", "removed", "voluntary arrangement")
_NUMBER = re.compile(r"^[A-Z0-9]{8}$")


def is_registry_company(biz: BusinessRecord) -> bool:
    """A company with a real Companies House number, so the registry can be asked about its officers (charities and food outlets cannot)."""
    return bool(_NUMBER.match((biz.registration_number or "").strip().upper()))


def register_fields(biz: BusinessRecord) -> Dict[str, str]:
    """The register's own bulk-file fields for this company, with the stray spaces in some of its field names removed."""
    for source in (biz.raw_data or {}).values():
        if isinstance(source, dict) and any(k.strip() == "CompanyNumber" for k in source):
            return {str(k).strip(): ("" if v is None else str(v).strip()) for k, v in source.items()}
    return {}


def _date(value: Any) -> Optional[date]:
    return business_records.parse_date(value) if value else None


def _human(d: Optional[date]) -> str:
    return d.strftime("%d %b %Y").lstrip("0") if d else ""


def _num(value: Any) -> int:
    try:
        return int(str(value).strip() or 0)
    except ValueError:
        return 0


def status_tone(status: str) -> str:
    s = (status or "").lower()
    if any(w in s for w in CLOSED_WORDS):
        return "red"
    if "strike off" in s:
        return "amber"
    return "green" if s.startswith("active") or not s else "slate"


def age_words(born: Optional[date], today: date) -> str:
    if not born:
        return ""
    days = (today - born).days
    if days < 0:
        return ""
    if days < 60:
        return "set up in the last two months"
    if days < 730:
        return f"{days // 30} months old"
    return f"{days // 365} years old"


# ── Signals: reasons to get in touch now, or to leave alone, each from a stored field ──────────────────────
def signals(biz: BusinessRecord, ch: Dict[str, str], officers: List[Dict[str, Any]], leavers: List[Dict[str, Any]], today: date) -> List[Dict[str, str]]:
    out: List[Dict[str, str]] = []
    status = (biz.status or "").strip()
    closed = status_tone(status) == "red"
    born = biz.incorporated_on or _date(biz.incorporation_date)
    if closed:
        out.append({"key": "closed", "tone": "caution", "label": f"Register status: {status}", "detail": "This company is closing down or closed, so it is not a prospect."})
    elif "strike off" in status.lower():
        out.append({"key": "strike_off", "tone": "caution", "label": "Proposal to strike off", "detail": "The register has proposed removing this company. It may stop trading soon."})
    if closed:
        return out
    if born and 0 <= (today - born).days <= 180:
        out.append({"key": "new_company", "tone": "opportunity", "label": "Newly registered", "detail": f"Set up on {_human(born)}. New companies often need suppliers early."})
    due = _date(ch.get("Accounts.NextDueDate"))
    no_risk = not FS.risk_badges_apply(biz) or (ch.get("Accounts.AccountCategory") or "").upper() in ("GROUP", "FULL", "DORMANT")
    if due and not no_risk:
        if (today - due).days > FS.OVERDUE_GRACE_DAYS:
            out.append({"key": "accounts_overdue", "tone": "opportunity", "label": "Accounts overdue", "detail": f"They were due on {_human(due)}. A good moment to offer help with year-end."})
        elif 0 <= (due - today).days <= 60:
            out.append({"key": "accounts_due", "tone": "opportunity", "label": "Accounts due soon", "detail": f"Next accounts are due on {_human(due)}."})
    cs_due = _date(ch.get("ConfStmtNextDueDate"))
    if cs_due and cs_due < today and not no_risk:
        out.append({"key": "confirmation_overdue", "tone": "caution", "label": "Confirmation statement overdue", "detail": f"It was due on {_human(cs_due)}."})
    renamed = _date(ch.get("PreviousName_1.CONDATE"))
    if renamed and 0 <= (today - renamed).days <= 365:
        out.append({"key": "renamed", "tone": "opportunity", "label": "Changed its name this year", "detail": f"Previously {ch.get('PreviousName_1.CompanyName') or 'another name'} until {_human(renamed)}."})
    new_people = [o for o in officers if o.get("years_in_role") == 0]
    if new_people:
        out.append({"key": "director_new", "tone": "opportunity", "label": f"{len(new_people)} new in role this year", "detail": ", ".join(CC_name(o) for o in new_people[:3]) + " joined recently."})
    if leavers:
        out.append({"key": "director_left", "tone": "opportunity", "label": f"{len(leavers)} left in the last year", "detail": "A change at the top is a reason to get in touch."})
    outstanding = _num(ch.get("Mortgages.NumMortOutstanding"))
    if outstanding:
        out.append({"key": "charges", "tone": "info", "label": f"{outstanding} outstanding charge{'s' if outstanding != 1 else ''}", "detail": "Loans or other debts secured on the company."})
    if (biz.size_band or "") == "dormant" or (ch.get("Accounts.AccountCategory") or "").upper() == "DORMANT":
        out.append({"key": "dormant", "tone": "caution", "label": "Dormant", "detail": "It files dormant accounts, so it is probably not trading."})
    from urllib.parse import quote

    from app.services.company_check import record_sources

    directory = "https://www.bcorporation.net/en-us/find-a-b-corp/?query=" + quote(biz.name or "")
    on_blab = business_records.RECORD_SOURCES["bcorp"] in record_sources(biz.sources)
    if on_blab:
        certified = (biz.status or "").strip().lower() in ("", "active", "certified")
        out.append({"key": "bcorp_blab", "tone": "info" if certified else "caution",
                    "label": "Certified B Corp (B Lab)" if certified else "Decertified B Corp (B Lab)",
                    "detail": "On B Lab's public list of B Corps" + ("." if certified else ", marked as no longer certified.")
                              + (f" First certified {_human(born)}." if born and certified else ""),
                    "href": directory, "href_label": "See it in B Lab's directory"})
    site = (biz.raw_data or {}).get("site_signals") if isinstance(biz.raw_data, dict) else None
    if isinstance(site, dict) and site.get("bcorp"):
        read = _date(str(site.get("read_at") or "")[:10])
        out.append({"key": "bcorp", "tone": "info", "label": "Says it's a B Corp (own website)",
                    "detail": f"Found on {site.get('bcorp_url') or 'its website'}" + (f" when we read it on {_human(read)}" if read else "")
                              + (". This record is also on B Lab's list." if on_blab else ". Not matched to a record from B Lab's list."),
                    "href": directory, "href_label": "Check it in B Lab's directory"})
    return out


def CC_name(o: Dict[str, Any]) -> str:
    return f"{o.get('first_name', '')} {o.get('last_name', '')}".strip() or o.get("name", "")


def person_reason(o: Dict[str, Any]) -> str:
    """Why this person is worth a look, from the register only."""
    years = o.get("years_in_role")
    role = (o.get("role") or "").lower()
    bits = []
    if years == 0:
        bits.append("New in role")
    elif years is not None and years >= 8:
        bits.append("Long-standing")
    if "secretary" in role:
        bits.append("Company secretary")
    elif "director" in role and not bits:
        bits.append("Director")
    return " · ".join(bits)


# ── The plain-words summary: only what is stored ────────────────────────────────────────────────────────
def summary(biz: BusinessRecord, ch: Dict[str, str], today: date) -> str:
    kind = (biz.company_category or "company").strip().lower() or "company"
    where = (biz.region or "").strip().title()
    born = biz.incorporated_on or _date(biz.incorporation_date)
    parts = [f"{biz.name.title() if biz.name.isupper() else biz.name} is a {kind}" + (f" in {where}" if where else "") + (f", registered on {_human(born)}" if born else "") + "."]
    sic = (biz.sic_text or biz.industry or "").split(" | ")[0].strip()
    industry = re.sub(r"^\d+\s*-\s*", "", sic).lower()
    if sic:
        parts.append(f"Its industry on the register is {industry}.")
    if biz.status:
        parts.append(f"Register status: {biz.status.lower()}.")
    cat = ACCOUNTS_WORDS.get((ch.get("Accounts.AccountCategory") or "").upper())
    due = _date(ch.get("Accounts.NextDueDate"))
    if cat:
        parts.append(f"It files {cat.lower()}" + (f", next due {_human(due)}." if due else "."))
    n = len(CC.active_officers(biz.officers))
    if n:
        parts.append(f"The register lists {n} current director{'s' if n != 1 else ''} or officer{'s' if n != 1 else ''}.")
    return " ".join(parts)


# What the company page says about where the record's own website, phone or email came from (data_policy.value_source).
OWN_WORDS = {"register": "On the register", "website": "From the company's website", "licensed": "From business data we licensed",
             "scrape": "From a web scrape", "research": "From our research", "web": "Found on the web", "google_places": "From Google",
             "apollo": "From our enrichment data", "record": "On our company record"}


def _contact(card: Dict[str, Any], biz: Any = None) -> Dict[str, Any]:
    """Website, phone and email, each with where it came from: the source that lists the record's own value (a register, the company's
    site, a dataset, a web search...), a web lookup that passed the checks, or missing. Only a register's value says "On the register"."""
    from app.services import data_policy as DP

    closed = card.get("closed") or {}

    def one(own: str, web: str, kind: str = "") -> Dict[str, str]:
        if kind and closed.get(kind):  # held by our registry and not opened yet: shown as held, never as missing
            return {"value": "", "source": "register", "label": "We hold this. Open it to see it", "closed": True}
        if own:
            src = DP.public_source(DP.value_source(biz, kind, own)) if biz is not None else "register"
            src = src if src in OWN_WORDS else "record"
            return {"value": own, "source": src, "label": OWN_WORDS[src]}
        if web:
            return {"value": web, "source": "web", "label": "Found on the web"}
        return {"value": "", "source": "missing", "label": "Not known yet"}
    out = {"website": one(card.get("website") or "", card.get("web_website") or "", kind="website"), "phone": one(card.get("phone") or "", card.get("web_phone") or "", kind="phone"),
           "email": one(card.get("email") or "", card.get("web_email") or "", kind="email")}
    for kind, when in (card.get("missed") or {}).items():
        if kind in out and not out[kind]["value"]:
            out[kind]["missed"] = when
    return out


def _registers_of(raw_data: Any) -> List[str]:
    from app.services.source_catalog import registers_of

    return registers_of(raw_data)


def _origin_detail(source_url: Any) -> Dict[str, str]:
    from app.services.source_catalog import origin_detail

    return origin_detail(source_url)


async def _saved(db: AsyncSession, biz: BusinessRecord) -> Dict[str, Any]:
    from app.services.reveals import searched_of

    from app.services import check_picks, contact_view

    lead = contact_view.best_copy((await db.execute(select(LeadAccount).where(LeadAccount.business_record_id == biz.id))).scalars().all())
    searched = searched_of({"missed": dict((biz.raw_data or {}).get("lookups_missed") or {})}, lead)
    if not lead:
        return {"saved": False, "lead_id": "", "stage": "", "lists": [], "journeys": [], "activity": [], "mine": None, "searched": searched}
    lists: List[str] = []
    try:
        from app.api import lead_lists as LL

        lists = [x["name"] for x in await LL._load(db) if lead.id in (x.get("ids") or [])]
    except Exception as err:
        logger.debug("lists not read for the company page: %s", err)
    rows = (await db.execute(select(EmailEnrollment, EmailCampaign).join(EmailCampaign, EmailCampaign.id == EmailEnrollment.campaign_id).where(
        or_(EmailEnrollment.lead_id == lead.id, func.lower(EmailEnrollment.email) == (lead.email or "~").lower())))).all()
    journeys = [{"id": c.id, "name": c.name, "status": c.status, "person_status": e.status, "step": e.current_step} for e, c in rows]
    events = (await db.execute(select(ContactEvent).where(ContactEvent.lead_id == lead.id).order_by(ContactEvent.at.desc()).limit(25))).scalars().all()
    activity = [{"kind": ev.kind, "summary": ev.summary, "at": ev.at.isoformat() + "Z" if ev.at else None} for ev in events]
    verdict = lead.verification or {}
    picks = {k: v for k, v in check_picks.options_for(lead).items() if not (getattr(lead, k, "") or "").strip()}
    mine = {
        "name": lead.name or "", "source": lead.source or "", "source_detail": _origin_detail(lead.source_url), "field_sources": lead.field_sources or {},
        "contact_name": lead.contact_name or "", "contact_title": lead.contact_title or "",
        "contact_check": contact_names.check(lead.contact_name, lead.email, biz.officers, lead.name),
        "phone": lead.phone or "", "email": lead.email or "", "website": lead.website or "", "notes": lead.notes or "",
        "registration_number": getattr(lead, "registration_number", "") or "", "postcode": getattr(lead, "postcode", "") or "",
        "checks": {"email": ((verdict.get("email") or {}).get("state") or ""), "phone_ok": (verdict.get("phone") or {}).get("verified"),
                   "checked_at": verdict.get("checked_at", "")},
        "open_picks": len(picks),
        "custom": lead.custom or {}, "import_flags": getattr(lead, "import_flags", None) or [],
        "check": {"verdict": verdict.get("verdict", ""), "reasons": verdict.get("reasons") or [], "checked_at": verdict.get("checked_at", "")} if verdict else None,
        "added": lead.created_at.isoformat() + "Z" if lead.created_at else None,
    }
    return {"saved": True, "lead_id": lead.id, "stage": lead.stage or "new", "lists": lists, "journeys": journeys, "activity": activity, "mine": mine, "searched": searched, "picks": picks}


async def build(db: AsyncSession, biz: BusinessRecord, today: Optional[date] = None) -> Dict[str, Any]:
    today = today or datetime.utcnow().date()
    ch = register_fields(biz)
    officers = CC.active_officers(biz.officers)
    for o in officers:
        o["reason"] = person_reason(o)
    leavers = CC.recent_leavers(biz.officers)
    controllers = CC.controllers(biz.significant_control)
    from app.services import reveals as RV
    from app.services.social_lookup import links_of

    card = await RV.mask_one(db, lead_filters.card(biz))
    contact = _contact(card, biz)
    linked = (biz.raw_data or {}).get("linkedin") or {}
    for o in officers:
        li = (linked.get("people") or {}).get(f"{o.get('first_name', '')} {o.get('last_name', '')}".strip()) or {}
        o["linkedin"], o["linkedin_title"], o["linkedin_note"] = li.get("url", ""), li.get("title", ""), li.get("note", "")
    from app.services import person_emails as PE

    PE.attach(officers, await PE.kept_for(db, biz.id))
    born = biz.incorporated_on or _date(biz.incorporation_date)
    previous = [{"name": ch.get(f"PreviousName_{i}.CompanyName"), "until": _human(_date(ch.get(f"PreviousName_{i}.CONDATE")))} for i in range(1, 11) if ch.get(f"PreviousName_{i}.CompanyName")]
    sic = []
    for part in (biz.sic_text or biz.industry or "").split(" | "):
        m = re.match(r"^\s*(\d{4,5})\s*-\s*(.+)$", part)
        if m:
            sic.append({"code": m.group(1), "text": m.group(2).strip()})
    cat = (ch.get("Accounts.AccountCategory") or "").upper()
    accounts = {"category": ACCOUNTS_WORDS.get(cat, cat.title()), "last_made": _human(_date(ch.get("Accounts.LastMadeUpDate"))), "next_due": _human(_date(ch.get("Accounts.NextDueDate"))),
                "overdue": bool(_date(ch.get("Accounts.NextDueDate")) and (today - _date(ch.get("Accounts.NextDueDate"))).days > FS.OVERDUE_GRACE_DAYS and status_tone(biz.status or "") == "green"
                                and FS.risk_badges_apply(biz) and (ch.get("Accounts.AccountCategory") or "").upper() not in ("GROUP", "FULL", "DORMANT"))}
    from app.services import town_fill, trading_places

    where = (await trading_places.mark_shared(db, await town_fill.fill(db, [trading_places.view(biz)])))[0]
    out = {
        "id": biz.id, "name": biz.name, "registration_number": biz.registration_number or "", "status": biz.status or "", "status_tone": status_tone(biz.status or ""),
        "type": biz.company_category or "", "incorporated": _human(born), "age": age_words(born, today), "size": SIZE_WORDS.get(biz.size_band or "", ""),
        **where, "sic": sic,
        "profile": business_records.profile_of(biz.rank_score), "contact": contact, "linkedin": (linked.get("company") or {}).get("url", ""),
        "registers": _registers_of(biz.raw_data),
        "links": links_of(biz.raw_data),
        "listing_page": {k: v for k, v in ((biz.raw_data or {}).get("listing_page") or {}).items() if k in ("url", "site", "kind", "confirmed", "how", "why", "at", "also_seen")},
        "missing": [k for k in ("website", "phone", "email") if contact[k]["source"] == "missing"],
        # Matches a lookup found but nobody has chosen from yet. They are shown with a "Use this" button, never reported as "not found".
        "pending": {k: [{"value": o.get("value"), "label": o.get("label") or "", "score": o.get("score") or 0} for o in v if o.get("value")][:3]
                    for k, v in (((biz.raw_data or {}).get("lookup_options")) or {}).items() if k in ("email", "phone", "website") and v},
        "accounts": accounts, "confirmation": {"last": _human(_date(ch.get("ConfStmtLastMadeUpDate"))), "next_due": _human(_date(ch.get("ConfStmtNextDueDate")))},
        "charges": {"outstanding": _num(ch.get("Mortgages.NumMortOutstanding")), "satisfied": _num(ch.get("Mortgages.NumMortSatisfied")), "total": _num(ch.get("Mortgages.NumMortCharges"))},
        "previous_names": previous, "country": ch.get("CountryOfOrigin", ""),
        "signals": signals(biz, ch, officers, leavers, today), "summary": summary(biz, ch, today),
        "people": {"officers": officers, "leavers": leavers, "controllers": controllers, "read": biz.people_checked_at is not None,
                   "from_registry": is_registry_company(biz)},
        "description": (biz.description or "")[:600],
    }
    held = await _saved(db, biz)
    out["pending"] = {**out["pending"], **held.pop("picks", {})}  # what Enrich found on your saved copy comes before an older lookup's matches
    out.update(held)
    from app.services import icp as ICP

    ctx = await ICP.context(db)
    out["fit"] = FS.fit(biz, ctx[0], FS.signals(biz, today), FS.contacts_of(biz), ctx[1]) if ctx else None
    out["icp_set"] = bool(ctx)
    first = officers[0] if officers else None
    out["best_contact"] = {"name": CC_name(first), "role": first.get("role") or "", "email": first.get("work_email") or "", "source": "register"} if first else None
    mine = out.get("mine") or {}
    verdict = (mine.get("check") or {})
    out["next_action"] = next_action.decide({
        "status": biz.status or "", "closed": status_tone(biz.status or "") == "red", "verdict": verdict.get("verdict", ""), "stage": out.get("stage", ""),
        "open_picks": mine.get("open_picks", 0), "last_contact_at": (out["activity"][0]["at"] if out.get("activity") else None),
        "email_ok": bool(mine.get("email") or contact["email"]["value"]) and (mine.get("checks") or {}).get("email") != "invalid",
        "has_email": bool(mine.get("email") or contact["email"]["value"]), "has_phone": bool(mine.get("phone") or contact["phone"]["value"]),
        "director": (mine.get("contact_name") or (out["best_contact"] or {}).get("name") or "")})
    return out


# ── For the chat: a company in a few plain sentences ──────────────────────────────────────────────────────
async def find(db: AsyncSession, query: str) -> Optional[BusinessRecord]:
    q = (query or "").strip()
    if not q:
        return None
    hit = await db.get(BusinessRecord, q)
    if hit:
        return hit
    esc = re.sub(r"([\\%_])", r"\\\1", q)
    starts = case((BusinessRecord.name.ilike(f"{esc}%", escape="\\"), 0), else_=1)
    trading = case((func.lower(BusinessRecord.status) == "active", 0), else_=1)
    rows = (await db.execute(select(BusinessRecord).where(BusinessRecord.name.ilike(f"%{esc}%", escape="\\")).order_by(
        starts, trading, BusinessRecord.rank_score.desc().nullslast()).limit(10))).scalars().all()
    return best_named(rows, q)


def best_named(rows: List[Any], typed: str) -> Optional[Any]:
    """The company a typed name means. A trading company whose name is the typed name, or starts with it, wins over a
    dissolved one with the same name ("Screwfix" is Screwfix Direct Limited, not an older dissolved Screwfix Limited);
    otherwise the closest name. A dissolved company is still found when it is the only match."""
    from app.services.company_check import name_key, status_class

    want = name_key(typed)

    def rank(r: Any) -> tuple:
        key = name_key(r.name)
        exact = key == want
        starts = bool(want) and (exact or key.startswith(want + " "))
        active = status_class(r.status or "") == "active"
        return (not (active and starts), not exact, not starts, not active)

    return min(rows, key=rank) if rows else None


def brief_text(p: Dict[str, Any]) -> str:
    people = p["people"]
    bits = [p["summary"]]
    if p["signals"]:
        bits.append("Signals: " + "; ".join(f"{s['label']} ({s['tone']})" for s in p["signals"]) + ".")
    known = [k for k in ("website", "phone", "email") if p["contact"][k]["value"]]
    bits.append("Contact details we hold: " + (", ".join(f"{k} {p['contact'][k]['value']} ({p['contact'][k]['label'].lower()})" for k in known) or "none yet") + ".")
    if people["officers"]:
        bits.append("People on the register: " + "; ".join(f"{CC_name(o)}, {o['role'] or 'officer'}" + (f" ({o['reason']})" if o.get("reason") else "") for o in people["officers"][:6]) + ".")
    elif people["from_registry"]:
        bits.append("No officers have been read from the registry for this company yet.")
    if people["controllers"]:
        bits.append("Owners: " + "; ".join(f"{c['name']} ({', '.join(c['controls']) or 'significant control'})" for c in people["controllers"][:4]) + ".")
    if p["saved"]:
        bits.append(f"The person has saved it (stage {p['stage']})" + (f", in lists {', '.join(p['lists'])}" if p["lists"] else "") + (f", and it is in email campaigns {', '.join(j['name'] for j in p['journeys'])}" if p["journeys"] else "") + ".")
    return " ".join(bits)
