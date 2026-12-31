"""The Leads Connectors screen, served by the backend (plan 10, Phase 3; plan 11, step 6). GET /leadgen/connectors.

One list, built from what the platform really has. Nothing shows as connected unless something real stands behind it:
- **Official registers**: the DataSource rows. Paused or failing updates show as such; the records already loaded stay searchable.
- **Business data**: the bulk datasets loaded into the shared company records (source_catalog.DATASETS), and the data we don't have
  yet (Experian, Market Location) as "coming soon".
- **Look-ups we run for you**: the providers in app/providers (e-mail finders, phone number check, TPS / CTPS screening), the company
  websites we read, and postcode locations.
- **Provider keys**: ChatGPT, DeepSeek, web search, enrichment data and Google: the company's own key, the platform's, or none.
  A company's rules can switch Google, enrichment data and search engines off; a plan can leave a provider out.
- **Your own systems**: file import, web forms and the Salesforce update file, which are built in; CRMs and warehouses are "coming soon".

Counts: records each source holds in the shared company records (refresh_stats, once a day in the background, because it reads every
record), the company's saved companies that use each source, and the look-ups made for it in the last 30 days.
Clients see categories; the platform's own staff also see supplier names, each e-mail finder and the last error a register gave.
"""
from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import select, text

from app.services import source_catalog as SC

logger = logging.getLogger("connector_catalog")

STATS_KEY = "connector_stats"
STATS_EVERY = timedelta(hours=24)
TEST_GAP_SECONDS = 30
_LAST_TEST: Dict[str, float] = {}

GROUPS = [
    ("registers", "Official registers"),
    ("data", "Business data"),
    ("services", "Look-ups we run for you"),
    ("keys", "Provider keys"),
    ("yours", "Your own systems"),
]

# The kinds of data a connector gives, for the "Data they provide" filter.
KINDS = [
    ("company", "Company details"), ("people", "Directors & people"), ("address", "Addresses & places"), ("phone", "Phone numbers"),
    ("email", "Emails"), ("website", "Websites"), ("sole", "Sole traders"), ("credit", "Financial & credit"),
    ("screening", "Phone screening"), ("yours", "Your own files & records"),
]
_FIELD_KIND = {"name": "company", "registration_number": "company", "industry": "company", "status": "company", "address": "address",
               "postcode": "address", "region": "address", "phone": "phone", "email": "email", "website": "website"}

REGISTER_TEXT: Dict[str, Dict[str, Any]] = {
    "ds_companies_house": {"desc": "Every UK registered company, from the register's bulk file: its number, status, address, industry codes and filed accounts. Directors and owners are the next card.",
                           "provides": ["company", "address", "credit"], "logo": "companies_house"},
    "ds_charity_commission": {"desc": "Registered charities in England and Wales, with their contact details.",
                              "provides": ["company", "address", "phone", "email", "website"], "logo": "charity"},
    "ds_food_hygiene": {"desc": "Food businesses the councils have inspected, including sole traders, with their hygiene rating.",
                        "provides": ["company", "sole", "address"], "logo": "fsa"},
    "ds_cqc": {"desc": "Care services the Care Quality Commission registers in England, with their ratings and contact details.",
               "provides": ["company", "sole", "address", "phone", "people"], "logo": "cqc"},
    "ds_gender_pay_gap": {"desc": "Employers with 250 or more staff, from their gender pay gap reports: a sign of size.",
                          "provides": ["company", "address"], "logo": "gpg"},
    "ds_ico": {"desc": "Every organisation and sole trader that pays the data protection fee: names, trading names and addresses. "
                       "Over a million small firms the company register doesn't list.",
               "provides": ["company", "sole", "address"], "logo": "ico"},
    "ds_oscr": {"desc": "Registered charities in Scotland, with their address, website and what they do.",
                "provides": ["company", "address", "website"], "logo": "oscr"},
    "ds_nhs_ods": {"desc": "GP practices, dental practices and pharmacies in England, with their addresses and phone numbers.",
                   "provides": ["company", "sole", "address", "phone"], "logo": "nhs"},
    "ds_bcorp": {"desc": "Companies B Lab lists as certified B Corps, from its public impact dataset: name, website, industry and certification status.",
                 "provides": ["company", "website"], "logo": "b_lab"},
}

# How long after its last full load a register counts as late, in days (its refresh schedule plus a margin; data_sources.REFRESH_EVERY_DAYS).
# A late register shows the date it was loaded, never "Out of date"; the owner portal gets the `late` flag. Others use STALE_DEFAULT_DAYS.
STALE_AFTER_DAYS = {"ds_companies_house": 45, "ds_charity_commission": 33, "ds_food_hygiene": 10, "ds_cqc": 45, "ds_gender_pay_gap": 400,
                   "ds_ico": 10, "ds_oscr": 45, "ds_nhs_ods": 45, "ds_bcorp": 10}
STALE_DEFAULT_DAYS = 60
# A stored platform balance this old or newer counts when deciding "Out of credit" (platform_balances polls every few hours).
BALANCE_FRESH = timedelta(days=3)

COMING_SOON: List[Dict[str, Any]] = [
    {"id": "experian", "name": "Experian", "group": "data", "logo": "experian", "pricing": "experian",
     "desc": "Company credit and business data.", "provides": ["credit", "company", "sole", "people", "address"]},
    {"id": "dun_bradstreet", "name": "Dun & Bradstreet", "group": "data", "logo": "dun_bradstreet", "pricing": "dun_bradstreet",
     "desc": "Master data: company size, employees, turnover and D-U-N-S number, matched on company number.",
     "provides": ["company", "credit", "people"]},
    {"id": "market_location", "name": "Market Location", "group": "data", "logo": "market_location", "pricing": "market_location",
     "desc": "UK business data.", "provides": ["company", "sole", "people", "address", "phone", "email", "website"]},
    {"id": "salesforce_sync", "name": "Salesforce (live sync)", "group": "yours", "logo": "salesforce", "pricing": "salesforce",
     "desc": "Keep companies and contacts in step with Salesforce.", "provides": ["yours"]},
    {"id": "hubspot", "name": "HubSpot", "group": "yours", "logo": "hubspot", "pricing": "hubspot", "desc": "Sync companies and contacts with HubSpot.", "provides": ["yours"]},
    {"id": "dynamics365", "name": "Microsoft Dynamics 365", "group": "yours", "logo": "dynamics365", "pricing": "dynamics365",
     "desc": "Sync accounts and contacts with Dynamics 365.", "provides": ["yours"]},
    {"id": "zoho_crm", "name": "Zoho CRM", "group": "yours", "logo": "zoho_crm", "pricing": "zoho_crm", "desc": "Sync accounts and contacts with Zoho CRM.", "provides": ["yours"]},
    {"id": "pipedrive", "name": "Pipedrive", "group": "yours", "logo": "pipedrive", "pricing": "pipedrive", "desc": "Sync organisations and people with Pipedrive.", "provides": ["yours"]},
    {"id": "bigquery", "name": "Google BigQuery", "group": "yours", "logo": "bigquery", "pricing": "bigquery", "desc": "Read your own company lists from BigQuery.", "provides": ["yours"]},
    {"id": "postgres", "name": "PostgreSQL", "group": "yours", "logo": "postgres", "pricing": "postgres", "desc": "Read your own company lists from a PostgreSQL database.", "provides": ["yours"]},
    {"id": "snowflake", "name": "Snowflake", "group": "yours", "logo": "snowflake", "pricing": "snowflake", "desc": "Read your own company lists from Snowflake.", "provides": ["yours"]},
    {"id": "s3_lake", "name": "Amazon S3", "group": "yours", "logo": "s3_lake", "pricing": "s3_lake", "desc": "Read company files from an S3 bucket.", "provides": ["yours"]},
    {"id": "airtable", "name": "Airtable", "group": "yours", "logo": "airtable", "pricing": "airtable", "desc": "Read company lists from an Airtable base.", "provides": ["yours"]},
]

# Outside data we plan to plug in. Nothing calls them and nothing is charged until a key or file is added by an admin; each says "Not connected" until then.
NOT_CONNECTED: List[Dict[str, Any]] = [
]

# The provider keys a company can see. word: what connections.platform_provided() calls it; provider: its app/providers id, when it has
# one; rule: the company-rules source that can switch it off.
KEYS: List[Dict[str, Any]] = [
    {"id": "key_openai", "word": "openai", "name": "ChatGPT (OpenAI key)", "logo": "openai", "desc": "The AI that writes, scores and researches.", "provides": []},
    {"id": "key_deepseek", "word": "deepseek", "name": "DeepSeek (API key)", "logo": "deepseek", "desc": "A second AI model, used for some research steps.", "provides": []},
    {"id": "key_tavily", "word": "tavily", "provider": "tavily", "rule": "search_engines", "name": "Tavily search API", "logo": "tavily",
     "desc": "Searches the web for a company's site, phone and e-mail.", "provides": ["website", "phone", "email"]},
    {"id": "key_apollo", "word": "apollo", "provider": "apollo", "rule": "apollo", "name": "Apollo (key)", "logo": "apollo",
     "desc": "Enrichment data: people and company details. You can use it in Outreach, but it can't be downloaded.", "provides": ["people", "company", "email"]},
    {"id": "key_google_places", "word": "google_places", "provider": "google_places", "rule": "google", "name": "Google Places API",
     "logo": "google", "desc": "Google's business listings: phone, website and opening status. You can use them in Outreach, but they can't be downloaded.",
     "provides": ["phone", "website", "address"]},
]

STATUS_TEXT = {
    "connected": "Connected",
    "paused": "Updates paused",
    "stale": "Out of date",
    "error": "Last update failed",
    "no_credit": "Out of credit",
    "off": "Switched off",
    "not_in_plan": "Not in your plan",
    "not_connected": "Not connected",
    "coming_soon": "Not connected",
}


def _entry(id_: str, name: str, group: str, status: str, desc: str, **kw: Any) -> Dict[str, Any]:
    out = {"id": id_, "name": name, "group": group, "status": status, "statusLabel": STATUS_TEXT[status], "statusText": "", "updatedText": "", "desc": desc,
           "provides": [], "logo": "", "pricing": "", "records": None, "leads": None, "uses30d": None, "lastSyncedAt": None,
           "testable": False, "askable": status in ("coming_soon", "not_connected", "not_in_plan")}
    out.update({k: v for k, v in kw.items() if v is not None})
    return out


def _iso(d: Optional[datetime]) -> Optional[str]:
    return d.isoformat() if d else None


def _when(d: datetime) -> str:
    return f"{d.day} {d:%b %Y}"


async def _empty_balances(db) -> set:
    """The platform providers whose last stored balance (platform_balances) is zero or less and recent: their look-ups fail until topped up."""
    out = set()
    try:
        async with db.begin_nested():
            rows = (await db.execute(text("SELECT id, data FROM app_settings WHERE id LIKE 'balance_history:%'"))).all()
    except Exception as err:
        logger.info(f"[connectors] no balances: {err}")
        return out
    now = datetime.utcnow()
    for id_, data in rows:
        try:
            last = ((data or {}).get("points") or [])[-1]
            at = datetime.fromisoformat(last["t"]).replace(tzinfo=None)
            if float(last["remaining"]) <= 0 and now - at <= BALANCE_FRESH:
                out.add(id_.split(":", 1)[1])
        except (IndexError, KeyError, TypeError, ValueError, AttributeError):
            continue
    return out


# -- counts ---------------------------------------------------------------------------------------------------------------------
async def refresh_stats() -> Dict[str, Any]:
    """Counts each raw_data source over every shared company record, and the postcodes held. Slow on a full register (it reads every
    record), so it runs once a day in the background and the screen shows the last result."""
    from app.core.tenancy import system_scope
    from app.database import AsyncSessionLocal
    from app.services.credits import _put_doc

    started = time.monotonic()
    with system_scope():
        async with AsyncSessionLocal() as s:
            rows = (await s.execute(text(
                "SELECT k, count(*) FROM business_records, LATERAL jsonb_object_keys(CASE WHEN json_typeof(raw_data) = 'object' "
                "THEN raw_data::jsonb ELSE '{}'::jsonb END) k GROUP BY k"))).all()
            postcodes = (await s.execute(text("SELECT count(*) FROM postcode_geo WHERE lat IS NOT NULL"))).scalar() or 0
            # Companies the Companies House API has been read for; the admin "read so far" figure counts the same thing.
            people = (await s.execute(text("SELECT count(*) FROM business_records WHERE people_checked_at IS NOT NULL"))).scalar() or 0
            doc = {"at": datetime.utcnow().isoformat(), "records": {k: int(n) for k, n in rows}, "postcodes": int(postcodes), "people": int(people),
                   "seconds": round(time.monotonic() - started, 1)}
            await _put_doc(s, STATS_KEY, doc)
            await s.commit()
    _LIVE_PEOPLE.update(at=time.monotonic(), n=int(people))
    return doc


async def stats_due() -> bool:
    from app.core.tenancy import system_scope
    from app.database import AsyncSessionLocal
    from app.services.credits import _get_doc

    with system_scope():
        async with AsyncSessionLocal() as s:
            doc = await _get_doc(s, STATS_KEY)
    try:
        return datetime.utcnow() - datetime.fromisoformat(doc["at"]) >= STATS_EVERY
    except (KeyError, TypeError, ValueError):
        return True


async def _stats(db) -> Dict[str, Any]:
    from app.services.credits import _get_doc

    return await _get_doc(db, STATS_KEY)


async def _leads_by_raw_key(db) -> Dict[str, int]:
    """This company's saved companies, per source their shared company record holds (filtered to the company, as row-level security does too)."""
    from app.core.tenancy import current_org

    rows = (await db.execute(text(
        "SELECT k, count(DISTINCT la.id) FROM lead_accounts la JOIN business_records br ON br.id = la.business_record_id, "
        "LATERAL jsonb_object_keys(CASE WHEN json_typeof(br.raw_data) = 'object' THEN br.raw_data::jsonb ELSE '{}'::jsonb END) k "
        "WHERE la.org_id = :o AND la.business_record_id IS NOT NULL GROUP BY k"), {"o": current_org()})).all()
    return {k: int(n) for k, n in rows}


async def _leads_by_origin(db) -> Dict[str, int]:
    from app.core.tenancy import current_org

    rows = (await db.execute(text("SELECT coalesce(source, 'manual'), count(*) FROM lead_accounts WHERE org_id = :o GROUP BY 1"), {"o": current_org()})).all()
    out: Dict[str, int] = {}
    for k, n in rows:
        key = SC.origin_key(k)
        out[key] = out.get(key, 0) + int(n)
    return out


async def _saved(db) -> Dict[str, int]:
    """This company's saved companies: how many in all (so a card says "268 of your 1,109"), how many are matched to no register entry,
    and how many of those came from a file import."""
    from app.core.tenancy import current_org

    row = (await db.execute(text("SELECT count(*), count(*) FILTER (WHERE business_record_id IS NULL), "
                                 "count(*) FILTER (WHERE business_record_id IS NULL AND coalesce(source, '') LIKE 'import%') "
                                 "FROM lead_accounts WHERE org_id = :o"), {"o": current_org()})).one()
    return {"total": int(row[0] or 0), "unmatched": int(row[1] or 0), "unmatchedImported": int(row[2] or 0)}


async def _uses_30d(db, org_id: str) -> Dict[str, int]:
    """{provider id or ledger source: look-ups} for the company in the last 30 days, from the cost ledger. {} when it can't be read."""
    try:
        async with db.begin_nested():
            rows = (await db.execute(text("SELECT source, provider, count(*) FROM provider_calls WHERE org_id = :o AND at >= :s GROUP BY 1, 2"),
                                     {"o": org_id, "s": datetime.utcnow() - timedelta(days=30)})).all()
    except Exception as err:
        logger.info(f"[connectors] no usage counts: {err}")
        return {}
    out: Dict[str, int] = {}
    for source, provider, n in rows:
        for k in {source, provider} - {""}:
            out[k] = out.get(k, 0) + int(n)
    return out


# -- the catalogue ----------------------------------------------------------------------------------------------------------------
async def _own_ch(org_id: str) -> bool:
    """Whether this company saved its own Companies House key."""
    from app.core.tenancy import org_scope
    from app.services.company_check import own_register_key

    try:
        with org_scope(org_id):
            return bool(await own_register_key())
    except Exception as err:
        logger.warning(f"[connectors] own Companies House key unread for {org_id}: {err}")
        return False


async def _registers(db, records: Dict[str, int], leads: Dict[str, int], staff: bool, people: Optional[int] = None,
                     own_ch: bool = False, people_pending: bool = False) -> List[Dict[str, Any]]:
    from app.models.models import DataSource

    runs: Dict[str, List[Any]] = {}
    for r in (await db.execute(text("SELECT source_id, status, error_message, started_at, finished_at, cursor FROM data_source_runs "
                                    "ORDER BY started_at DESC"))).all():
        runs.setdefault(r[0], []).append(r)
    out = []
    for ds in (await db.execute(select(DataSource).order_by(DataSource.name))).scalars().all():
        mine = runs.get(ds.id, [])
        done = [r[4] for r in mine if r[1] == "done" and r[4]]
        synced = max([d for d in [ds.last_synced_at, *done] if d], default=None)
        latest = mine[0] if mine else None
        late = False  # past its refresh schedule: shown to everyone as the load date, flagged to the owner portal
        failed = (ds.run_state in ("error", "stuck")) or (latest is not None and latest[1] in ("error", "stuck") and ds.run_state != "paused")
        if ds.status == "disabled":
            status, why = "off", "Switched off by Aivhub. Its records already loaded stay searchable."
        elif ds.run_state == "paused":
            cur = latest[5] if latest is not None and isinstance(latest[5], dict) else {}
            if cur.get("job") == "people":
                status, why = "paused", "Its company records are searchable. Updates of directors and owners are paused."
            else:
                status, why = "paused", "Its records are searchable. New updates are paused."
            if synced:  # a register that was loaded shows when, not that a refresh is waiting (the owner portal still sees the run state)
                status, late, why = "connected", True, f"Its records are searchable, as loaded on {_when(synced)}."
        elif failed:
            status, why = "error", "Its records are searchable. The last update didn't finish, so recent changes may be missing."
        elif not synced and not records.get(ds.id):
            status, why = "not_connected", "Not loaded yet. Aivhub loads it; its records show here once they're in."
        elif synced and datetime.utcnow() - synced > timedelta(days=STALE_AFTER_DAYS.get(ds.id, STALE_DEFAULT_DAYS)):
            status, late, why = "connected", True, f"Its records are searchable, as loaded on {_when(synced)}."
        else:
            status, why = "connected", "Its records are searchable."
        info = REGISTER_TEXT.get(ds.id, {})
        provides = info.get("provides") or sorted({_FIELD_KIND[f] for f in (ds.provides_fields or []) if f in _FIELD_KIND})
        shown = {"statusLabel": f"Updated {_when(synced)}"} if status == "connected" and synced else {}
        e = _entry(ds.id, ds.name, "registers", status, info.get("desc") or f"Records from {ds.name}.", statusText=why, provides=provides,
                   logo=info.get("logo") or "register", records=records.get(ds.id), leads=leads.get(ds.id, 0),
                   lastSyncedAt=_iso(synced), updatedText=(f"Last data {_when(synced)}" if synced else None), **shown)
        if staff:
            e["late"] = late
            e["lastError"] = (latest[2] if latest is not None and latest[1] in ("error", "stuck") else "") or ds.last_error or ""
            e["runState"] = ds.run_state
        out.append(e)
        if ds.id == PEOPLE_PARENT:
            out.append(_people_entry(ds, mine, people, staff, own_ch, pending=people_pending))
    return out


PEOPLE_PARENT = "ds_companies_house"
PEOPLE_ID = "ds_companies_house_people"


def _people_entry(ds: Any, runs: List[Any], people: Optional[int], staff: bool, own: bool = False, pending: bool = False) -> Dict[str, Any]:
    """The Companies House API as its own card: the company register above is the bulk file; this one is the per-company download of directors
    and owners, read through the API a few hundred thousand companies at a time (data_sources.py, the "people" job). Its count is the companies
    whose people are loaded so far, which is why it is smaller than the register's."""
    mine = [r for r in runs if isinstance(r[5], dict) and r[5].get("job") == "people"]
    latest = mine[0] if mine else None
    done = [r[4] for r in mine if r[1] == "done" and r[4]]
    synced = max(done, default=None)
    paused = ds.run_state == "paused" and latest is not None
    failed = latest is not None and latest[1] in ("error", "stuck") and ds.run_state != "paused"
    # Connected means a key is set: ours on the server (the "people" job and live look-ups use it) or the company's own.
    key_source = "own" if own else ("platform" if ds.api_key else "none")
    loaded = (" Downloaded so far: best-ranked companies first, still growing. A company not read yet is looked up when you open it."
              if people or pending else " A company's directors and owners are looked up when you open it.")
    if own:
        status, why = "connected", "Your own key. Your look-ups of directors and owners use it." + loaded
    elif ds.status == "disabled":
        status, why = "off", "Switched off by Aivhub. The directors and owners already loaded stay searchable."
    elif paused:
        status, why = "paused", "The directors and owners already loaded are searchable. New downloads are paused."
    elif failed:
        status, why = "error", "The directors and owners already loaded are searchable. The last download didn't finish."
    elif key_source == "none":
        status, why = "not_connected", "No key yet. Add your own Companies House key below, or ask Aivhub to switch it on."
    else:
        status, why = "connected", "Provided by Outreach." + loaded
    e = _entry(PEOPLE_ID, "Companies House (UK): directors and owners", "registers", status,
               "Each company's directors and owners, downloaded through the Companies House API. The count is companies read so far, out of every registered company.",
               statusText=why, provides=["people"], logo="companies_house", records=people, lastSyncedAt=_iso(synced), updatedText=(f"Last data {_when(synced)}" if synced else None), keySource=key_source,
               recordsPending=pending or None)
    if staff and latest is not None:
        e["lastError"] = (latest[2] if latest[1] in ("error", "stuck") else "") or ""
        e["runState"] = ds.run_state
    return e


def _datasets(records: Dict[str, int], leads: Dict[str, int], staff: bool) -> List[Dict[str, Any]]:
    out = []
    for key, ds in SC.DATASETS.items():
        n = records.get(key, 0)
        if not n:
            continue  # not loaded on this platform, or not counted yet
        view_only = list(ds.get("google_fields") or ())
        note = ""
        if view_only:
            words = " and ".join({"phone": "phone numbers", "website": "websites", "email": "e-mails"}[f] for f in view_only)
            note = f"Its {words} came from Google: you can use them in Outreach, but they can't be downloaded."
        desc = {"licensed": "Business data we licensed and loaded into the company records: phones, e-mails and websites.",
                "scrape": "Phones, e-mails and websites read from company websites in bulk and loaded into the company records.",
                "research": "Phones, e-mails and websites our research found for a sample of companies."}[ds["kind"]]
        e = _entry(key, f"{ds['label']} ({ds['supplier']})" if staff else ds["label"], "data", "connected", desc,
                   statusText=" ".join(x for x in ("Loaded. Its values show in Find Leads and on company pages.", note) if x),
                   provides=list(ds.get("provides") or ()), logo=ds["kind"], records=n, leads=leads.get(key, 0), viewOnly=view_only)
        out.append(e)
    return out


async def _services(org_id: str, records: Dict[str, int], stats: Dict[str, Any], uses: Dict[str, int], staff: bool,
                    empty: Optional[set] = None) -> List[Dict[str, Any]]:
    from app.providers import registry
    from app.services import plan_rules

    out = []
    parts = []
    for p in registry.email_finders():
        if p.manifest.id == "apollo":
            continue  # Apollo is under Provider keys
        has_key = bool(await p.saved_key())
        allowed = await plan_rules.provider_allowed(p.manifest.id, org_id)
        parts.append({"id": p.manifest.id, "name": p.label(), "connected": has_key, "inPlan": allowed, "outOfCredit": p.manifest.id in (empty or ())})
    live = [x for x in parts if x["connected"] and x["inPlan"] and not x["outOfCredit"]]
    if live:
        status, why = "connected", f"{len(live)} verified e-mail finder{'s' if len(live) != 1 else ''} ready. Each is asked in turn until one finds the address."
    elif any(x["connected"] and x["inPlan"] for x in parts):
        status, why = "no_credit", "Every e-mail finder has used up its credit, so no e-mails can be found until Aivhub tops them up."
    elif any(x["connected"] for x in parts):
        status, why = "not_in_plan", "Your plan doesn't include the e-mail finders."
    else:
        status, why = "not_connected", "No e-mail finder is set up yet."
    e = _entry("email_finders", "E-mail finder (verified)", "services", status,
               "Finds a named person's work e-mail and checks it can receive mail. You pay only when it finds one.",
               statusText=why, provides=["email"], logo="email", uses30d=uses.get("email_finder", 0), testable=bool(live),
               via=[{"id": x["id"], "name": x["name"]} for x in live])  # the finders we run for them, named (owner request 2026-12-01); logos are drawn by the screen
    if staff:
        e["parts"] = parts
    out.append(e)

    # The service behind each check is named to clients, with its logo (owner request 2026-12-07): Telnyx for the number check, Provero for TPS.
    for pid, name, desc, kind, logo, pricing, via in (
            ("telnyx_lookup", "Phone number check", "Checks a number is live and whether it's a mobile or a landline.", "phone", "telnyx", "",
             {"id": "telnyx", "name": "Telnyx"}),
            ("provero_tps", "TPS & CTPS screening", "Checks numbers against the Telephone Preference Service and Corporate TPS registers before you call.",
             "screening", "provero", "", {"id": "provero", "name": "Provero"})):
        p = registry.get(pid)
        if p is None:
            continue
        has_key = bool(await p.saved_key())
        allowed = await plan_rules.provider_allowed(pid, org_id)
        status = "connected" if has_key and allowed else ("not_in_plan" if has_key else "not_connected")
        if status == "connected" and pid.split("_")[0] in (empty or ()):
            status = "no_credit"
        why = {"connected": "Ready.", "not_in_plan": "Your plan doesn't include it.", "not_connected": "Not set up yet.",
               "no_credit": "It has used up its credit, so checks fail until Aivhub tops it up."}[status]
        out.append(_entry(pid, (f"{name} ({p.label()})" if staff else name), "services", status, desc, statusText=why, provides=[kind], logo=logo,
                          pricing=pricing, uses30d=uses.get(pid, 0) if pid == "telnyx_lookup" else None,  # TPS checks aren't in the cost ledger yet
                          via=[via],
                          testable=has_key and allowed and (staff or not p.manifest.test_spends)))

    sites = (records.get("contacts_web") or 0) + (records.get("contacts_web_all") or 0) if records else None
    out.append(_entry("company_websites", "Company websites", "services", "connected",
                      "We read each company's own website for its phone numbers, e-mails and social pages, and check the site works.",
                      statusText="Built in.", provides=["website", "phone", "email"], logo="web", records=sites))
    out.append(_entry("postcodes", "UK postcode locations", "services", "connected",
                      "Postcode centre points from the national postcode directory, for the map and drawn-area search.",
                      statusText="Built in.", provides=["address"], logo="postcode", records=stats.get("postcodes")))
    return out


async def _keys(org_id: str, uses: Dict[str, int], staff: bool, empty: Optional[set] = None) -> List[Dict[str, Any]]:
    from app.api.connections import platform_provided
    from app.services import plan_rules
    from app.services import tenant_policy as TP

    try:
        where = await platform_provided()
    except Exception as err:
        logger.warning(f"[connectors] provider keys unread: {err}")
        where = {}
    try:
        pol = await TP.effective(None, org_id)
    except Exception as err:
        logger.warning(f"[connectors] company rules unread for {org_id}: {err}")
        pol = None  # unknown: a source the rules could switch off is shown as off, as using it would be refused too (source_allowed)
    out = []
    for k in KEYS:
        source = where.get(k["word"], "none")
        if pol is None and k.get("rule") and source != "own":
            status, why = "off", "Your company's rules couldn't be read just now. Try again in a minute."
        elif pol is not None and k.get("rule") and pol.restricted(k["rule"]) and source != "own":
            status, why = "off", "Switched off in your company's rules."  # the platform's key obeys the rules; a key the company saved itself does not
        elif source == "none":
            status, why = "not_connected", "No key yet."
        elif k.get("provider") and not await plan_rules.provider_allowed(k["provider"], org_id):
            status, why = "not_in_plan", "Your plan doesn't include it."
        elif source == "platform" and k["word"] in (empty or ()):
            status, why = "no_credit", "Outreach's key has used up its credit for now, so look-ups with it fail until it's topped up."
        else:
            status, why = "connected", "Your own key." if source == "own" else "Provided by Outreach."
        out.append(_entry(k["id"], k["name"], "keys", status, k["desc"], statusText=why, provides=list(k["provides"]), logo=k["logo"],
                          pricing=k["id"], keySource=source, uses30d=uses.get(k["provider"]) if k.get("provider") else None,
                          testable=status in ("connected", "no_credit") and (bool(k.get("provider")) or k["word"] in AI_CHECKS)))
    from app.core.tenancy import org_scope
    from app.services import own_ai as OA

    try:
        with org_scope(org_id):
            mine = [m for m in await OA.models() if not m["owner"]]  # the company's models; a person's own are theirs alone
    except Exception as err:
        logger.warning(f"[connectors] own AI models unread for {org_id}: {err}")
        mine = []
    own_default = next((m["label"] for m in mine if m["is_default"] and m["usable"]), "")
    out.append(_entry("own_ai", "Your own AI models", "keys", "connected" if mine else "not_connected",
                      "Add AI models your company runs or pays for: a model at OpenAI, Anthropic, Google and others with your key, or any OpenAI-style "
                      "endpoint. Everyone in your company can pick them on any AI screen, and you choose which one is the default.",
                      statusText=(f"{len(mine)} added. The default is {own_default}." if own_default else f"{len(mine)} added. The default is the built-in model.") if mine
                      else "None added. Your AI calls use the built-in model.", provides=[], logo="custom_ai",
                      askable=False))
    return out


async def _yours(by_origin: Dict[str, int]) -> List[Dict[str, Any]]:
    return [
        _entry("file_import", "File import (CSV / Excel)", "yours", "connected",
               "Bring your own company lists. Columns are matched for you, duplicates are found and companies are matched to the register.",
               statusText="Built in.", provides=["yours"], logo="csv", leads=by_origin.get("import", 0) + by_origin.get("import_match", 0)),
        _entry("web_forms", "Web forms", "yours", "connected", "Forms on your own website that turn visitors into leads.",
               statusText="Built in.", provides=["yours"], logo="form", leads=by_origin.get("inbound_form", 0)),
        _entry("salesforce_file", "Salesforce update file", "yours", "connected",
               "From Import & match: a file of the new phones, websites and e-mails found for your records, ready to load into Salesforce.",
               statusText="Built in. Values from Google are left out of the file.", provides=["yours"], logo="salesforce"),
    ]


# The directors-and-owners count reads every shared company record: 15 to 45 s on the full register (7M records, 2026-12-12). The list never
# waits for it. A count under PEOPLE_EVERY seconds old is in the list; an older one is left out and marked recordsPending, a fresh count starts
# in the background, and the screen shows a spinner in its place until GET /leadgen/connectors/counts (live_counts) gives the number.
PEOPLE_EVERY = 600
PEOPLE_WAIT = 25  # seconds one counts request waits for the running count before it says "ask again" (the proxy allows 180)
_LIVE_PEOPLE: Dict[str, Any] = {"at": None, "n": None, "task": None}


async def _count_people() -> None:
    from app.core.tenancy import system_scope
    from app.database import AsyncSessionLocal

    try:
        with system_scope():
            async with AsyncSessionLocal() as s:
                n = int((await s.execute(text("SELECT count(*) FROM business_records WHERE people_checked_at IS NOT NULL"))).scalar() or 0)
        _LIVE_PEOPLE.update(at=time.monotonic(), n=n)
    except Exception as err:
        _LIVE_PEOPLE["at"] = time.monotonic()  # not tried again on every visit: the last count (or the daily one) stays shown
        logger.info(f"[connectors] people count not refreshed: {err}")


def _people_due() -> bool:
    at = _LIVE_PEOPLE["at"]
    return at is None or time.monotonic() - at >= PEOPLE_EVERY


def _people_task() -> "asyncio.Task":
    """The running count, started if none is. One count at a time, however many screens ask."""
    task = _LIVE_PEOPLE["task"]
    if task is None or task.done():
        task = _LIVE_PEOPLE["task"] = asyncio.get_running_loop().create_task(_count_people())  # kept in _LIVE_PEOPLE, so it isn't collected mid-run
    return task


def _live_people(fallback: Optional[int]) -> Tuple[Optional[int], bool]:
    """(count, pending) for the list. Pending: the count is out of date and a fresh one is running, so the list leaves the number off."""
    if _people_due():
        _people_task()
        return None, True
    return (_LIVE_PEOPLE["n"] if _LIVE_PEOPLE["n"] is not None else fallback), False


async def live_counts(db) -> Dict[str, Any]:
    """The counts the list marked recordsPending: {"counts": {connector id: n}, "pending": False}, or {"counts": {}, "pending": True} when
    the count is still running after PEOPLE_WAIT seconds, so the screen asks again. A count that failed gives the daily one."""
    if _people_due():
        try:
            await asyncio.wait_for(asyncio.shield(_people_task()), PEOPLE_WAIT)  # shield: a closed page doesn't stop the count for the next one
        except asyncio.TimeoutError:
            return {"counts": {}, "pending": True}
    n = _LIVE_PEOPLE["n"]
    if n is None:
        n = (await _stats(db)).get("people")
    return {"counts": {PEOPLE_ID: n}, "pending": False}


async def catalogue(db, org_id: str, staff: bool = False) -> Dict[str, Any]:
    """Every connector the company can see, with its real status and counts."""
    stats = await _stats(db)
    records = stats.get("records") or {}
    leads = await _leads_by_raw_key(db)
    by_origin = await _leads_by_origin(db)
    saved = await _saved(db)
    uses = await _uses_30d(db, org_id)
    empty = await _empty_balances(db)
    items: List[Dict[str, Any]] = []
    people, people_pending = _live_people(stats.get("people"))
    items += await _registers(db, records, leads, staff, people, own_ch=await _own_ch(org_id), people_pending=people_pending)
    items += _datasets(records, leads, staff)
    items += await _services(org_id, records, stats, uses, staff, empty)
    items += await _keys(org_id, uses, staff, empty)
    items += await _yours(by_origin)
    for c in COMING_SOON:
        items.append(_entry(c["id"], c["name"], c["group"], "coming_soon", c["desc"], statusText="Not connected. We haven't built this link yet. Ask for it and we'll let you know.",
                            provides=list(c["provides"]), logo=c["logo"], pricing=c.get("pricing") or ""))
    for c in NOT_CONNECTED:
        items.append(_entry(c["id"], c["name"], c["group"], "not_connected", c["desc"], statusText="Not connected. Nothing is called and nothing is charged.",
                            provides=list(c["provides"]), logo=c["logo"], askable=False))
    return {"connectors": items, "groups": [{"id": g, "label": l} for g, l in GROUPS], "kinds": [{"id": k, "label": l} for k, l in KINDS],
            "countsAt": stats.get("at"), "staff": staff, "saved": saved}


async def enrich_sources(db, org_id: str) -> Dict[str, Any]:
    """The data sources behind each step of Enrich contact, with whether each can be used right now: {step: [{id, name, status, why, logo}]}.
    Steps: records, register, web, research, email, phone, screening. Built from the same statuses and names as the Data sources screen, so
    the two agree: a source is called here exactly what that screen calls it (plan 17, A1). The e-mail finders have one card there, but are
    listed here one by one by their provider's name (the owner asked for them to be shown, 2026-12-01)."""
    from app.providers import registry
    from app.services import plan_rules

    cat = await catalogue(db, org_id)
    by_id = {c["id"]: c for c in cat["connectors"]}

    def row(c, name=None):  # name: only for a finder with no card of its own on Data sources
        return {"id": c["id"], "name": name or c["name"], "status": c["status"], "why": c.get("statusText") or "", "logo": c.get("logo") or ""}

    empty = await _empty_balances(db)
    finders = []
    for p in registry.email_finders():
        has_key = bool(await p.saved_key())
        allowed = await plan_rules.provider_allowed(p.manifest.id, org_id)
        if p.manifest.id == "apollo":
            apollo = by_id.get("key_apollo")  # Apollo's own entry carries its real status (key, plan, company rules)
            if apollo:
                finders.append(row(apollo))
            continue
        status = "connected" if has_key and allowed and p.manifest.id not in (empty or ()) else ("no_credit" if has_key and allowed else ("not_in_plan" if has_key else "not_connected"))
        why = {"connected": "Ready.", "no_credit": "Out of credit for now.", "not_in_plan": "Your plan doesn't include it.", "not_connected": "No key yet."}[status]
        finders.append({"id": p.manifest.id, "name": p.label(), "status": status, "why": why, "logo": "email"})
    return {
        "records": [row(c) for c in cat["connectors"] if c["group"] == "registers" and c["status"] == "connected"],
        "register": [row(by_id["ds_companies_house"])] if "ds_companies_house" in by_id else [],
        "web": [row(by_id["key_google_places"])] if "key_google_places" in by_id else [],
        "research": [row(by_id["key_tavily"])] if "key_tavily" in by_id else [],
        "email": finders,
        "phone": [row(by_id["telnyx_lookup"])] if "telnyx_lookup" in by_id else [],
        "screening": [row(by_id["provero_tps"])] if "provero_tps" in by_id else [],
    }


# The AI keys have no provider in app/providers: their check lists the models, which is free.
AI_CHECKS = {"openai": "https://api.openai.com/v1/models", "deepseek": "https://api.deepseek.com/models"}


async def _ai_key(word: str, org_id: str) -> str:
    """The key the company's AI calls use: its own, else the platform's. "" when none."""
    import os

    from app.api.connections import provider_key
    from app.config import settings
    from app.core.platform import platform_org_id
    from app.core.tenancy import org_scope
    from app.services import enrichment_service as E

    with org_scope(org_id):
        key = await provider_key(word)
    if not key:
        with org_scope(platform_org_id()):
            key = await provider_key(word)
    if not key and word == "openai":
        key = getattr(settings, "OPENAI_API_KEY", None) or os.getenv("OPENAI_API_KEY") or ""
    if not key and word == "deepseek":
        key = await E.deepseek_key()
    return key or ""


async def _ai_check(word: str, key: str) -> Dict[str, Any]:
    import httpx

    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(15.0, connect=6.0)) as client:
            res = await client.get(AI_CHECKS[word], headers={"Authorization": f"Bearer {key}"})
    except Exception as err:
        return {"ok": False, "detail": f"It could not be reached: {type(err).__name__}."}
    if res.status_code == 200:
        return {"ok": True, "detail": "Key works."}
    if res.status_code in (401, 403):
        return {"ok": False, "detail": f"The key was rejected ({res.status_code})."}
    if res.status_code == 402:
        return {"ok": False, "detail": "The account has no credit left (402)."}
    return {"ok": False, "detail": f"It answered {res.status_code}."}


# -- the test button ---------------------------------------------------------------------------------------------------------------
async def test(org_id: str, connector_id: str, staff: bool = False) -> Dict[str, Any]:
    """Runs the connector's real check: {"ok", "detail", "checkedAt", maybe "parts"}. A refusal (too soon, not testable) is ok: False with
    the reason. Never raises."""
    from app.providers import registry
    from app.services import plan_rules

    now = time.monotonic()
    gate = f"{org_id}:{connector_id}"
    if now - _LAST_TEST.get(gate, -1e9) < TEST_GAP_SECONDS:
        return {"ok": False, "detail": "This was checked a moment ago. Try again in half a minute.", "checkedAt": None, "refused": True}
    at = datetime.utcnow().isoformat()

    async def one(pid: str, key: str) -> Dict[str, Any]:
        res = await registry.test_key(pid, key)
        return {"ok": bool(res.get("ok")), "detail": str(res.get("detail") or "")}

    if connector_id == "email_finders":
        _LAST_TEST[gate] = now
        parts = []
        for p in registry.email_finders():
            if p.manifest.id == "apollo" or not await plan_rules.provider_allowed(p.manifest.id, org_id):
                continue
            key = await p.saved_key()
            if key:
                r = await one(p.manifest.id, key)
                parts.append({"name": p.label(), **r})
        if not parts:
            return {"ok": False, "detail": "No e-mail finder is set up to check.", "checkedAt": at}
        good = sum(1 for x in parts if x["ok"])
        out: Dict[str, Any] = {"ok": good > 0, "checkedAt": at,
                               "detail": f"{good} of {len(parts)} e-mail finders answered." + ("" if good else " None of them is working, so no e-mails can be found.")}
        if staff:
            out["parts"] = parts
        return out

    key_entry = next((k for k in KEYS if k["id"] == connector_id), None)
    if key_entry and key_entry["word"] in AI_CHECKS:
        key = await _ai_key(key_entry["word"], org_id)
        if not key:
            return {"ok": False, "detail": "There's no key to check.", "checkedAt": at}
        _LAST_TEST[gate] = now
        r = await _ai_check(key_entry["word"], key)
        if not r["ok"] and not staff:
            from app.services.ai_errors import alert_staff

            await alert_staff("CON-01", f"{connector_id} failed its check for {org_id}: {r['detail']}", org_id=org_id)
            r["detail"] = "It didn't answer properly, so it isn't working right now. Aivhub has been told."
        elif not staff:
            r["detail"] = "It answered: it's working."
        return {**r, "checkedAt": at}
    pid = key_entry.get("provider") if key_entry else connector_id
    p = registry.get(pid or "")
    if p is None:
        return {"ok": False, "detail": "This connector has nothing to check: its status comes from the server.", "checkedAt": None, "refused": True}
    if p.manifest.test_spends and not staff:
        return {"ok": False, "detail": "Checking this uses a paid look-up, so Aivhub runs it for you. Ask us if it isn't working.", "checkedAt": None, "refused": True}
    if not await plan_rules.provider_allowed(p.manifest.id, org_id):
        return {"ok": False, "detail": "Your plan doesn't include it.", "checkedAt": at}
    key = ""
    if key_entry:
        from app.api.connections import provider_key
        from app.core.platform import platform_org_id

        if org_id != platform_org_id():
            key = await provider_key(key_entry["word"])
    key = key or await p.saved_key()
    if not key:
        return {"ok": False, "detail": "There's no key to check.", "checkedAt": at}
    _LAST_TEST[gate] = now
    r = await one(p.manifest.id, key)
    if not r["ok"] and not staff:
        from app.services.ai_errors import alert_staff

        await alert_staff("CON-01", f"{connector_id} failed its check for {org_id}: {r['detail']}", org_id=org_id)  # never raises
    if not staff:  # balances and the vendor's own wording are for staff
        r["detail"] = "It answered: it's working." if r["ok"] else "It didn't answer properly, so it isn't working right now. Aivhub has been told."
    return {**r, "checkedAt": at}
