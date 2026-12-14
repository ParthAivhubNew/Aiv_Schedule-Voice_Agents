"""My territory: every business in one advisor's postcode districts, with what they may do about each one (services/contact_rules.py decides).

A territory is the advisor's own districts (Administration > Data access). An admin has no districts of their own, so an admin looks at one
advisor's territory at a time. The businesses are the register companies inside those districts that the organisation's rules keep (the same
search path Find Leads takes), minus the organisation's existing members: its member list (suppressed_companies) and the companies its FSB
Salesforce import matched (fsb_import_rows, auto or accepted).

Two layers, so a busy page stays quick:
  facts     what the shared company records say (type, the phone and email we may use, whether only Google lists a number, the fit order).
            Reading them means visiting some 30,000 scattered rows of a very large table (20 seconds or more), so they are worked out in the
            background and stored as a snapshot per territory (territory_snapshots, territory_facts). A snapshot is rebuilt when the districts,
            the organisation's rules, its member lists or its ideal customer change, and once a day; the old one is served until the new one is
            ready, and only the very first open of a territory waits for it.
  overlays  this organisation's own state, read fresh on every request: TPS/CTPS results, do-not-contact entries, unsubscribes, recorded
            permissions and the last logged visit, call or letter. A permission or a do-not-contact shows at once.

Google: a phone or email that only Google gave is never used or shown from our copy. The advisor opens the business and the number is read live
from Google (api/lead_accounts.company_google_view: the place ID is the only thing kept), shown with Google's name, and decided like any other.
"""
from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import logging
import re
import time
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any, Dict, List, Optional, Sequence, Tuple

from sqlalchemy import and_, case, collate, delete, exists, func, insert, literal_column, or_, select, text, update

from app.models.models import (BusinessActivity, BusinessActivityVersion, BusinessRecord, ContactPermission, DoNotContact, EmailSuppression, FsbImportRow,
                               Operator, OperatorDataScope, PhoneScreening, PlatformOptOut, SuppressedCompany, TerritoryFact,
                               TerritorySnapshot, ContactStatus)
from app.services import contact_rules as CR
from app.services import data_policy as DP

logger = logging.getLogger("territory")

CAP = 150_000  # businesses kept for one territory (a whole postcode area such as BN is about 80,000); a bigger one is cut here and says so
PAGE = 50
CHUNK = 500
BATCH = 2000  # facts written per insert while a snapshot is built
FRESH_HOURS = 20  # a snapshot older than this is rebuilt (the old one is served meanwhile)
BUILD_DEAD_S = 900  # a build still "building" after this is taken as lost (a restart) and started again
UNUSED_DAYS = 3  # a snapshot nobody's territory has needed for this long is deleted
SNAPSHOT_VERSION = 3  # raise when facts_of changes, so every snapshot is rebuilt (2: registration and newest director dates; 3: fit order counts new directors and late accounts)
BUILD_INLINE = False  # tests: build in the request instead of in the background
_TASKS: set = set()

NEW_DAYS = 30  # "New in your areas": registered, or a new director appointed, in this many days (plan 16, step 1.3)
NEW_PAGE = 5  # New in your areas is read this many at a time (5, so the tiles and list below show without scrolling, unless the person chose 10, 25, 50 or their own number up to NEW_MAX), newest first
NEW_MAX = 50
NEW_READ = 2000  # at most this many are read to sort
# Property-holding companies (freeholds, residents' and right-to-manage companies) are registered in their hundreds and nobody sells to them,
# so "New in your areas" leaves them out: SIC 98000 (residents property management) or one of these in the name.
PROPERTY_NAME_WORDS = ("freehold", "residents", "management company")
PROPERTY_SIC = "98000"
_RTM = re.compile(r'\bRTM\b', re.I)  # a whole word: "RTM" inside another word is not this

NO_TERRITORY = "No territory is set for you yet. Ask your administrator to add your postcode districts in Administration."
PICK_PERSON = "Choose an advisor to see their territory."
NOT_IN_TERRITORY = "This business is not in this territory."
TOO_BIG = "This territory has more businesses than one page can work through. The first {n:,} are shown. Ask your administrator to split it."

# -- what came of a contact (plan 17, C1; the owner's list, D2) ------------------------------------------------------------
KINDS = ("visit", "call", "letter", "note")
OUTCOMES: Dict[str, Tuple[str, Tuple[str, ...]]] = {  # code: (the words shown, the kinds it may follow). A letter or a note has none.
    "no_answer": ("No answer or not in", ("visit", "call")),
    "voicemail": ("Left voicemail", ("call",)),
    "interested": ("Spoke: interested", ("visit", "call")),
    "not_now": ("Spoke: not now", ("visit", "call")),
    "wrong_number": ("Wrong number", ("call",)),
    "ceased_trading": ("Ceased trading", ("visit", "call")),
    "joined": ("Joined FSB", ("visit", "call")),
    "do_not_contact": ("Asked not to be contacted", ("visit", "call")),
}
SPOKE_TO = {"owner": "The owner", "manager": "A manager", "staff": "Staff", "no_one": "No one"}
# The lead status, worked out from the newest activity whose outcome says one; any other logged contact is "Contacted"; none is "New".
STATUS_OF = {"interested": "Interested", "not_now": "Not now", "joined": "Joined FSB", "do_not_contact": "Do not contact", "ceased_trading": "Ended"}
STATUS_CODE = {"interested": "interested", "not_now": "not_now", "joined": "joined", "do_not_contact": "do_not_contact", "ceased_trading": "ended"}
NEW_STATUS = {"code": "new", "label": "New"}
CONTACTED = {"code": "contacted", "label": "Contacted"}
TILES = CR.TILES + ("follow_up", "flagged", "tps_due")  # tps_due: a number we hold whose TPS/CTPS check is missing or older than 14 days
TPS_BATCH = 200  # numbers rechecked per request by "Recheck all", so each request ends well inside the proxy's time limit
ACTIVITY_TILES = ("contacted", "visited", "called", "wrote", "noted", "follow_up_set", "dnc", "permission", "interested", "not_contacted")  # D4's filters on an advisor's list  # plan 17: "Follow-ups due" (C3); "Calls to check" (C6, administrators only)
RECENT_DAYS = 30  # plan 17, C4: "Another advisor called 3 days ago" shows for this long
FOLLOW_UPS = {"3d": 3, "1w": 7, "2w": 14}
BACKDATE_DAYS = 30
NOTE_MAX = 1000
CLOCK_SLACK = timedelta(minutes=5)  # a phone's clock a little ahead is not "in the future"
WRONG_NUMBER = "Wrong number"
CEASED = "Ceased trading"

ASK_KIND = "Log a visit, a call, a letter or a note."
ASK_OUTCOME = "Choose what happened."
BAD_OUTCOME = "That outcome doesn't fit a {kind}."
NO_OUTCOME = "A {kind} has no outcome."
BAD_SPOKE = "Choose who they spoke to."
LONG_NOTE = "Keep the note under 1,000 characters."
BAD_WHEN = "Give the date and time it happened."
FUTURE = "That time is in the future."
TOO_OLD = "You can log something up to 30 days back."
BAD_FOLLOW_UP = "Choose a follow-up: none, 3 days, 1 week, 2 weeks or a date."
PAST_FOLLOW_UP = "Choose a follow-up date from today on."
BAD_CLIENT_ID = "The entry's id isn't valid."


class TerritoryProblem(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status, self.detail = status, detail


# -- whose territory ----------------------------------------------------------------------------------------------------
async def resolve(db, ctx: Dict[str, Any], for_id: str = "") -> Dict[str, Any]:
    """{operator_id, name, districts, own, read_only} for the territory to show. An advisor sees their own; an admin names whose (for_id);
    a regional manager names one of the advisors they manage (plan 17, D4), and only reads it (read_only)."""
    from app.services import data_access as DA

    me = str(ctx.get("operator_id") or "")
    org = str(ctx.get("org_id") or "")
    admin = bool(ctx.get("is_admin"))
    if for_id and for_id != me:
        op = (await db.execute(select(Operator).where(Operator.id == for_id, Operator.org_id == org))).scalars().first()
        row = (await db.execute(select(OperatorDataScope.districts, OperatorDataScope.manager_id)
                                .where(OperatorDataScope.operator_id == for_id, OperatorDataScope.org_id == org))).first() if op else None
        managed = bool(row and me and row[1] == me)
        if not admin and not (managed and await _manages(db, me)):
            raise TerritoryProblem(403, "Only administrators, or the advisor's regional manager, can look at another advisor's territory.")
        if not op:
            raise TerritoryProblem(404, "That person isn't in your organisation.")
        districts = DA.clean_districts(row[0] if row else [])
        return {"operator_id": op.id, "name": op.name or op.username or "", "districts": districts, "own": False, "read_only": True}
    scope = await DA.current_scope(db)
    if scope.admin:
        raise TerritoryProblem(409, PICK_PERSON)
    if not scope.limited:
        raise TerritoryProblem(409, NO_TERRITORY)
    return {"operator_id": me, "name": str(ctx.get("name") or ctx.get("username") or ""), "districts": list(scope.districts), "own": True,
            "read_only": False}


async def _manages(db, me: str) -> bool:
    """Whether this person holds the Regional manager role (team_activity's rule, so the two pages agree)."""
    from app.services import team_activity as TA

    return await TA._holds_manager_role(db, me)


async def people(db, org: str, manager: str = "") -> List[Dict[str, Any]]:
    """Everyone in the organisation who has districts, for an admin's picker; with manager, only the advisors that person manages (D4)."""
    q = (select(Operator.id, Operator.name, Operator.username, OperatorDataScope.districts)
         .join(OperatorDataScope, OperatorDataScope.operator_id == Operator.id)
         .where(Operator.org_id == org, Operator.is_active.isnot(False)))
    if manager:
        q = q.where(OperatorDataScope.manager_id == manager, Operator.id != manager)
    rows = (await db.execute(q)).all()
    out = []
    for op_id, name, username, districts in rows:
        ds = [str(d).upper() for d in (districts or []) if str(d).strip()]
        if ds:
            out.append({"id": op_id, "name": name or username or "", "districts": sorted(ds)})
    return sorted(out, key=lambda p: p["name"].lower())


# -- which businesses ---------------------------------------------------------------------------------------------------
def member_conditions(org: str) -> list:
    """Leave out the organisation's existing members: its member list and the companies its Salesforce import matched."""
    B = BusinessRecord
    listed = select(SuppressedCompany.company_number).where(SuppressedCompany.org_id == org, SuppressedCompany.company_number.isnot(None))
    matched = select(FsbImportRow.match_company_number).where(FsbImportRow.org_id == org, FsbImportRow.match_status.in_(("auto", "accepted")),
                                                              FsbImportRow.match_company_number.isnot(None), FsbImportRow.match_company_number != "")
    number = func.coalesce(B.registration_number, "")
    return [number.notin_(listed), number.notin_(matched)]


async def _no_count(db, where) -> int:
    return 0


async def territory_where(db, org: str, districts: Sequence[str]):
    """(SQL condition, policy cache key) for the businesses of these districts: Find Leads' own search path (active companies, the organisation's
    exclusion rules and area lock) with the districts as the person's own areas, minus the members."""
    from app.services import business_records as BR
    from app.services import tenant_policy as TP

    pol = (await TP.org_effective(db, org)).for_user(list(districts), lift_geo=True)
    where, _n, _b = await BR.matching(db, BR.normalize_filters({}), pol.conditions(org) + member_conditions(org), count=_no_count, broaden=False,
                                      apply_policy=False)
    return where, pol.cache_key()


# -- facts from the shared records --------------------------------------------------------------------------------------
def _src(raw: Dict[str, Any], field: str, value: str) -> str:
    return DP.record_source(SimpleNamespace(raw_data=raw), field, value, default="register")


def _is_google(src: str) -> bool:
    return str(src or "").split(":")[0] == "google_places"


def pick_contacts(phone: str, email: str, raw: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """{phone, phone_source, email, email_source, google_phone, place_id}: the number and address we may use, never a Google one. The record's own
    value first, then one the company's website gave (passed by the guardrail), then one the business confirmed on a form."""
    raw = raw if isinstance(raw, dict) else {}
    cw = raw.get("contacts_web") if isinstance(raw.get("contacts_web"), dict) else {}
    confirmed = raw.get("business_confirmed") if isinstance(raw.get("business_confirmed"), dict) else {}
    web_src = str(cw.get("source") or "website")
    first = lambda items: (lambda v: str(v.get("value") if isinstance(v, dict) else v or ""))(next(iter(items or []), ""))  # noqa: E731
    phones: List[Tuple[str, str]] = []
    if str(phone or "").strip():
        phones.append((str(phone).strip(), _src(raw, "phone", phone)))
    if cw.get("guardrail") and first(cw.get("phones")):
        phones.append((first(cw.get("phones")), web_src if DP.is_restricted(web_src) else "website"))
    if str(confirmed.get("phone") or "").strip():
        phones.append((str(confirmed["phone"]).strip(), "business"))
    emails: List[Tuple[str, str]] = []
    if str(email or "").strip():
        emails.append((str(email).strip(), _src(raw, "email", email)))
    if cw.get("guardrail") and first(cw.get("emails")):
        emails.append((first(cw.get("emails")), web_src if DP.is_restricted(web_src) else "website"))
    place_id = next((str(k).split(":", 1)[1] for k in raw if str(k).startswith("google_places:")), "")
    out = {"phone": "", "phone_source": "", "email": "", "email_source": "", "google_phone": False, "place_id": place_id}
    for value, src in phones:
        if _is_google(src):
            out["google_phone"] = True
            continue
        if not out["phone"]:
            out["phone"], out["phone_source"] = value, src
    for value, src in emails:
        if _is_google(src):
            continue
        if not out["email"]:
            out["email"], out["email_source"] = value, src
    if out["phone"]:
        out["google_phone"] = False
    elif place_id:
        out["google_phone"] = True  # Google holds this business; whether it lists a number is only known live
    return out


def facts_of(row: Any) -> Dict[str, Any]:
    """The org-independent facts for one business (a BusinessRecord, or a row with the same attributes)."""
    t = CR.business_type(getattr(row, "company_category", ""), getattr(row, "registration_number", ""))
    c = pick_contacts(getattr(row, "phone", "") or "", getattr(row, "email", "") or "", getattr(row, "raw_data", None))
    postcode = str(getattr(row, "postcode", "") or "").strip().upper()
    region = str(getattr(row, "region", "") or "")
    if region.isupper() and len(region) > 3:
        region = region.title()
    return {"id": row.id, "name": row.name or "", "registration_number": getattr(row, "registration_number", "") or "", **t, **c,
            "postcode": postcode, "district": postcode.split(" ")[0] if postcode else "", "region": region,
            "address": bool(postcode or str(getattr(row, "address", "") or "").strip()), "fit_raw": float(getattr(row, "fit_raw", 0) or 0),
            "incorporated_on": getattr(row, "incorporated_on", None), "new_director_on": str(getattr(row, "new_director_on", "") or "")[:10]}


def _fact_row(org: str, snap_id: str, f: Dict[str, Any]) -> Dict[str, Any]:
    from app.services.identity import normalize_phone_digits
    from app.services.optouts import clean_email, phone_key
    from app.services.timezone_service import normalize_phone

    em = clean_email(f["email"]) if f["email"] else ""
    return {"org_id": org, "snapshot_id": snap_id, "business_id": f["id"], "name": f["name"][:500], "registration_number": f["registration_number"],
            "kind": f["kind"], "label": f["label"], "corporate": bool(f["corporate"]), "postcode": f["postcode"], "district": f["district"],
            "region": f["region"], "has_address": bool(f["address"]), "phone": f["phone"],
            "phone_norm": normalize_phone(f["phone"]) if f["phone"] else "", "phone_digits": normalize_phone_digits(f["phone"]) if f["phone"] else "",
            "phone_key": phone_key(f["phone"]) if f["phone"] else "", "phone_source": f["phone_source"], "email": f["email"], "email_norm": em,
            "email_domain": em.split("@")[-1] if "@" in em else "", "email_source": f["email_source"], "google_phone": bool(f["google_phone"]),
            "fit_raw": float(f["fit_raw"] or 0), "incorporated_on": f.get("incorporated_on"), "new_director_on": f.get("new_director_on") or ""}


# The newest appointment date of a current (not resigned) officer, worked out in the database while a snapshot is built. Officers are a JSON
# list filled per company, so only companies whose directors were read have one; the dates are ISO text, so max() is the newest.
NEWEST_DIRECTOR = literal_column(
    "(SELECT max(o->>'appointed_on') FROM json_array_elements(CASE WHEN json_typeof(business_records.officers) = 'array' "
    "THEN business_records.officers ELSE '[]'::json END) o WHERE o->>'resigned_on' IS NULL)")


def districts_key(districts: Sequence[str]) -> str:
    return ",".join(sorted({str(d).upper() for d in districts}))


async def snapshot_key(db, org: str, districts: Sequence[str]) -> str:
    """What the snapshot depends on, as a short hash: the districts, the organisation's rules (without the policy's in-process change counter,
    so every server process agrees), its member lists and its ideal customer."""
    from app.services import icp as ICP
    from app.services import tenant_policy as TP

    pol = copy.copy((await TP.org_effective(db, org)).for_user(list(districts), lift_geo=True))
    pol.gen = (0, 0)
    ctx = await ICP.context(db)
    listed = (await db.execute(select(func.count(), func.max(SuppressedCompany.created_at)).where(SuppressedCompany.org_id == org))).first()
    matched = (await db.execute(select(func.count()).select_from(FsbImportRow).where(
        FsbImportRow.org_id == org, FsbImportRow.match_status.in_(("auto", "accepted"))))).scalar()
    basis = {"v": SNAPSHOT_VERSION, "d": districts_key(districts), "p": pol.hash(), "icp": json.dumps(ctx, sort_keys=True, default=str) if ctx else "",
             "m": [int(listed[0] or 0) if listed else 0, str(listed[1]) if listed else "", int(matched or 0)]}
    return hashlib.sha1(json.dumps(basis, sort_keys=True).encode()).hexdigest()[:24]


async def _claim(db, org: str, key: str, dk: str) -> Optional[str]:
    """A new "building" snapshot for this key, or None when one is already being built (by this process or another)."""
    got = (await db.execute(text("SELECT pg_try_advisory_xact_lock(hashtext(:k))"), {"k": f"territory:{org}:{key}"})).scalar()
    if not got:
        return None
    since = datetime.utcnow() - timedelta(seconds=BUILD_DEAD_S)
    running = (await db.execute(select(TerritorySnapshot.id).where(TerritorySnapshot.key == key, TerritorySnapshot.status == "building",
                                                                   TerritorySnapshot.started_at > since).limit(1))).first()
    if running:
        await db.commit()
        return None
    import uuid

    snap_id = f"tsn_{uuid.uuid4().hex[:16]}"
    db.add(TerritorySnapshot(id=snap_id, org_id=org, key=key, districts_key=dk, status="building", started_at=datetime.utcnow()))
    await db.commit()
    return snap_id


EXACT_FIT_TOP = 5000  # the best of the SQL order get the exact score the list shows, so the first page is in true fit order


async def _exact_fit_for_best(rd, wr, snap_id: str, ctx: tuple) -> None:
    """The SQL fit order cannot see everything the shown score counts (a checked email, signals read from a website, a closed company), so
    companies tied at the top could open in name order while their shown scores differ. The best EXACT_FIT_TOP get the shown score itself."""
    from app.services import icp as ICP

    ids = list((await wr.execute(select(TerritoryFact.business_id).where(TerritoryFact.snapshot_id == snap_id)
                                 .order_by(TerritoryFact.fit_raw.desc()).limit(EXACT_FIT_TOP))).scalars().all())
    for i in range(0, len(ids), 500):
        chunk = ids[i:i + 500]
        scored = await ICP.attach_to_cards(rd, [{"id": b} for b in chunk], ctx)
        for c in scored:
            score = (c.get("fit") or {}).get("score")
            if score is not None:
                await wr.execute(update(TerritoryFact).where(TerritoryFact.snapshot_id == snap_id, TerritoryFact.business_id == c["id"])
                                 .values(fit_raw=float(score)))
        await wr.commit()
        await rd.rollback()
        await asyncio.sleep(0)


async def build_snapshot(org: str, snap_id: str, districts: Sequence[str]) -> None:
    """Read the territory's businesses once (streamed, so memory stays small), store their facts, then mark the snapshot ready and drop the
    older ones of the same area. A failure marks it failed; the next request tries again."""
    from app.core.tenancy import org_scope
    from app.database import AsyncSessionLocal
    from app.services import business_records as BR
    from app.services import icp as ICP

    t0 = time.monotonic()
    with org_scope(org):
        async with AsyncSessionLocal() as rd, AsyncSessionLocal() as wr:
            try:
                where, _ = await territory_where(rd, org, districts)
                ctx = await ICP.context(rd)
                B = BusinessRecord
                cols = [B.id, B.name, B.company_category, B.registration_number, B.postcode, B.address, B.region, B.phone, B.email, B.raw_data,
                        B.incorporated_on, NEWEST_DIRECTOR.label("new_director_on")]
                if ctx:
                    cols.append(BR.fit_order(ctx[0], ctx[1]).label("fit_raw"))
                await rd.execute(text("SET LOCAL statement_timeout = '600s'"))
                stream = await rd.stream(select(*cols).where(where).limit(CAP + 1).execution_options(yield_per=BATCH))
                n, capped, batch = 0, False, []
                from app.services import fit_score as FS

                scale = 100.0 / (FS.max_points(ctx[0], ctx[1]) or 1.0) if ctx else 1.0  # points -> the 0-100 score people see
                async for row in stream:
                    if n >= CAP:
                        capped = True
                        break
                    n += 1
                    facts = facts_of(row)
                    facts["fit_raw"] = facts["fit_raw"] * scale
                    batch.append(_fact_row(org, snap_id, facts))
                    if len(batch) >= BATCH:
                        await wr.execute(insert(TerritoryFact), batch)
                        await wr.commit()
                        batch = []
                await stream.close()
                await rd.rollback()
                if batch:
                    await wr.execute(insert(TerritoryFact), batch)
                if ctx:
                    await wr.commit()
                    await _exact_fit_for_best(rd, wr, snap_id, ctx)
                snap = await wr.get(TerritorySnapshot, snap_id)
                snap.status, snap.row_count, snap.capped, snap.built_at = "ready", n, capped, datetime.utcnow()
                old = select(TerritorySnapshot.id).where(TerritorySnapshot.districts_key == snap.districts_key, TerritorySnapshot.id != snap_id,
                                                         TerritorySnapshot.status != "building")
                old_ids = list((await wr.execute(old)).scalars().all())
                if old_ids:
                    await wr.execute(delete(TerritoryFact).where(TerritoryFact.snapshot_id.in_(old_ids)))
                    await wr.execute(delete(TerritorySnapshot).where(TerritorySnapshot.id.in_(old_ids)))
                await wr.commit()
                logger.info(f"[territory] {org} {snap.districts_key}: {n} businesses in {time.monotonic() - t0:.1f}s")
                try:  # the contact-status table gets this territory's rows (services/contact_status.py)
                    from app.services import contact_status as CS

                    await CS.fill_snapshot(rd, org, snap_id)
                except Exception as err:  # the snapshot is usable without it; the next rebuild or a change fills the rows
                    logger.warning(f"[territory] contact status fill failed: {type(err).__name__}: {err}")
            except Exception as err:
                logger.warning(f"[territory] build {snap_id} failed: {type(err).__name__}: {err}")
                await rd.rollback()
                await wr.rollback()
                try:
                    await wr.execute(delete(TerritoryFact).where(TerritoryFact.snapshot_id == snap_id))
                    await wr.execute(update(TerritorySnapshot).where(TerritorySnapshot.id == snap_id).values(status="failed", error=str(err)[:500],
                                                                                                          built_at=datetime.utcnow()))
                    await wr.commit()
                except Exception:
                    await wr.rollback()


def _start(org: str, snap_id: str, districts: Sequence[str]):
    task = asyncio.create_task(build_snapshot(org, snap_id, list(districts)))
    _TASKS.add(task)
    task.add_done_callback(_TASKS.discard)
    return task


async def snapshot_for(db, org: str, districts: Sequence[str]) -> Dict[str, Any]:
    """{snapshot, building, stale}: the snapshot to read now. A fresh one for the current key when there is one; otherwise the build is started
    and the last ready snapshot of the same area (if any) is served meanwhile."""
    key = await snapshot_key(db, org, districts)
    dk = districts_key(districts)
    ready = lambda cond: select(TerritorySnapshot).where(cond, TerritorySnapshot.status == "ready").order_by(TerritorySnapshot.built_at.desc()).limit(1)  # noqa: E731
    exact = (await db.execute(ready(TerritorySnapshot.key == key))).scalars().first()
    if exact and exact.built_at and exact.built_at > datetime.utcnow() - timedelta(hours=FRESH_HOURS):
        return {"snapshot": exact, "building": False, "stale": False}
    snap_id = await _claim(db, org, key, dk)
    if snap_id and BUILD_INLINE:
        await build_snapshot(org, snap_id, districts)
        return await snapshot_for(db, org, districts)
    if snap_id:
        _start(org, snap_id, districts)
    fallback = exact or (await db.execute(ready(TerritorySnapshot.districts_key == dk))).scalars().first()
    return {"snapshot": fallback, "building": True, "stale": fallback is not None}


async def refresh_all() -> int:
    """Keep every advisor's territory ready: build the missing or day-old snapshots one after another (never many at once), and delete the
    ones no territory has needed for a few days. Returns how many were built."""
    from app.core.tenancy import org_scope, system_scope
    from app.database import AsyncSessionLocal
    from app.services import data_access as DA

    with system_scope():
        async with AsyncSessionLocal() as db:
            rows = (await db.execute(select(OperatorDataScope.org_id, OperatorDataScope.districts).join(Operator, Operator.id == OperatorDataScope.operator_id)
                                     .where(Operator.is_active.isnot(False)))).all()
            cutoff = datetime.utcnow() - timedelta(days=UNUSED_DAYS)
            gone = list((await db.execute(select(TerritorySnapshot.id).where(TerritorySnapshot.built_at < cutoff))).scalars().all())
            if gone:
                await db.execute(delete(TerritoryFact).where(TerritoryFact.snapshot_id.in_(gone)))
                await db.execute(delete(TerritorySnapshot).where(TerritorySnapshot.id.in_(gone)))
                await db.commit()
    wanted = set()
    for org, districts in rows:
        try:
            ds = tuple(DA.clean_districts(districts or []))
        except ValueError:
            continue
        if org and ds:
            wanted.add((org, ds))
    built = 0
    for org, ds in sorted(wanted):
        with org_scope(org):
            async with AsyncSessionLocal() as db:
                key = await snapshot_key(db, org, ds)
                fresh = (await db.execute(select(TerritorySnapshot.id).where(
                    TerritorySnapshot.key == key, TerritorySnapshot.status == "ready",
                    TerritorySnapshot.built_at > datetime.utcnow() - timedelta(hours=FRESH_HOURS)).limit(1))).first()
                snap_id = None if fresh else await _claim(db, org, key, districts_key(ds))
        if snap_id:
            await build_snapshot(org, snap_id, ds)
            built += 1
    return built


async def refresh_loop() -> None:
    """Started with the app (main.py): soon after start-up, then every hour, every territory is checked and the stale ones rebuilt."""
    await asyncio.sleep(90)
    while True:
        try:
            n = await refresh_all()
            if n:
                logger.info(f"[territory] rebuilt {n} territories")
        except asyncio.CancelledError:
            raise
        except Exception as err:
            logger.warning(f"[territory] refresh failed: {type(err).__name__}: {err}")
        await asyncio.sleep(3600)


# -- this organisation's own state --------------------------------------------------------------------------------------
async def overlays(db, facts: List[Dict[str, Any]]) -> Dict[str, Any]:
    """TPS/CTPS results, do-not-contact entries, unsubscribes, permissions and last touches for these businesses, in a few queries."""
    from app.services import call_permission as CP
    from app.services.identity import normalize_phone_digits
    from app.services.optouts import blocked as optout_blocked
    from app.services.optouts import clean_email, phone_key
    from app.services.timezone_service import normalize_phone

    ids = [f["id"] for f in facts]
    id_set = set(ids)
    phones = [f["phone"] for f in facts if f["phone"]]
    emails = sorted({clean_email(f["email"]) for f in facts if f["email"]} - {""})

    tps: Dict[str, Dict[str, Any]] = {}
    screened = await CP.screening_map(db, phones)
    now = datetime.utcnow()
    for number, st in screened.items():
        at = st.get("checked_at")
        try:
            when = datetime.fromisoformat(str(at).rstrip("Z")) if at else None
        except ValueError:
            when = None
        fresh = bool(when and now - when < timedelta(days=CP.RESCREEN_DAYS))
        tps[number] = {"status": st.get("status") or "unknown", "ctps": bool(st.get("ctps")), "fresh": fresh, "checked_at": at}

    dnc_rows = (await db.execute(select(DoNotContact.business_id, DoNotContact.phone, DoNotContact.email, DoNotContact.domain,
                                        DoNotContact.channels))).all()
    by_biz: Dict[str, set] = {}
    by_phone: Dict[str, set] = {}
    by_email: Dict[str, set] = {}
    by_domain: Dict[str, set] = {}
    for biz_id, ph, em, dom, chans in dnc_rows:
        chans = set(chans or ["call", "email", "social"])
        if biz_id:
            by_biz.setdefault(biz_id, set()).update(chans)
        if ph:
            by_phone.setdefault(ph, set()).update(chans)
        if em:
            by_email.setdefault(em.lower(), set()).update(chans)
        elif dom:
            by_domain.setdefault(dom.lower(), set()).update(chans)

    from app.core.tenancy import current_org
    from sqlalchemy import or_

    org = current_org()
    suppressed: set = set()
    for i in range(0, len(emails), CHUNK):
        part = emails[i:i + CHUNK]
        # The suppression list is not row-level secured: this organisation's entries and the platform-wide ones (org_id NULL) only.
        rows = (await db.execute(select(EmailSuppression.email).where(func.lower(EmailSuppression.email).in_(part),
                                                                      or_(EmailSuppression.org_id == org, EmailSuppression.org_id.is_(None))))).scalars().all()
        suppressed.update(str(e).lower() for e in rows)
    opt_emails, opt_phones = await optout_blocked(db, emails, phones)

    perms: Dict[str, List[Dict[str, Any]]] = {}
    for i in range(0, len(ids), CHUNK):
        rows = (await db.execute(select(ContactPermission).where(ContactPermission.business_id.in_(ids[i:i + CHUNK])))).scalars().all()
        for r in rows:
            perms.setdefault(r.business_id, []).append(permission_dict(r))

    acts: List[BusinessActivity] = []
    for i in range(0, len(ids), CHUNK):
        acts += [r for r in (await db.execute(select(BusinessActivity).where(BusinessActivity.business_id.in_(ids[i:i + CHUNK]),
                                                                             BusinessActivity.deleted_at.is_(None)))).scalars().all()
                 if r.business_id in id_set]
    folded = fold_activities(acts)
    given = {i: permission_email(CR.latest_permissions(p)) for i, p in perms.items()}
    given = {i: e for i, e in given.items() if e}
    given_blocked = await blocked_emails(db, org, given.values())

    out: Dict[str, Dict[str, Any]] = {}
    for f in facts:
        dnc = set(by_biz.get(f["id"], set()))
        tps_row: Dict[str, Any] = {"status": "unknown", "ctps": False, "fresh": False, "checked_at": None}
        if f["phone"]:
            digits = normalize_phone_digits(f["phone"])
            dnc |= by_phone.get(digits, set()) & {"call"}
            tps_row = tps.get(normalize_phone(f["phone"]), tps_row)
            if phone_key(f["phone"]) in opt_phones:
                dnc |= {"call"}
        email_blocked = False
        if f["email"]:
            em = clean_email(f["email"])
            dom = em.split("@")[-1] if "@" in em else ""
            dnc |= (by_email.get(em, set()) | by_domain.get(dom, set())) & {"email"}
            email_blocked = em in suppressed or em in opt_emails
        pe = given.get(f["id"], "")
        if pe:  # C5: the address the business gave with its permission is its email in this organisation
            dnc |= (by_email.get(pe, set()) | by_domain.get(pe.split("@")[-1], set())) & {"email"}
            email_blocked = pe in given_blocked
        out[f["id"]] = {"dnc": dnc, "tps": tps_row, "email_blocked": email_blocked, "given_email": pe,
                        "permissions": CR.latest_permissions(perms.get(f["id"], [])), "history": perms.get(f["id"], []),
                        **folded.get(f["id"], no_activity())}
    return out


def permission_email(latest: Dict[str, Dict[str, Any]]) -> str:
    """The address the newest email permission covers, when it is a grant (plan 17, C5); "" otherwise."""
    from app.services.optouts import clean_email

    p = (latest or {}).get("email")
    return clean_email(p.get("email") or "") if p and p.get("granted") else ""


async def blocked_emails(db, org: str, emails) -> set:
    """Which of these addresses unsubscribed, are on this organisation's (or the platform's) suppression list, or opted out everywhere."""
    from app.services.optouts import blocked as optout_blocked

    es = sorted({e for e in emails if e})
    if not es:
        return set()
    out: set = set()
    for i in range(0, len(es), CHUNK):
        rows = (await db.execute(select(EmailSuppression.email).where(func.lower(EmailSuppression.email).in_(es[i:i + CHUNK]),
                                                                      or_(EmailSuppression.org_id == org, EmailSuppression.org_id.is_(None))))).scalars().all()
        out.update(str(e).lower() for e in rows)
    opted, _ = await optout_blocked(db, es, [])
    return out | set(opted)


def with_given_email(f: Dict[str, Any], o: Dict[str, Any]) -> Dict[str, Any]:
    """The facts with the address the business gave in place of the one on the record, marked "From the business itself"."""
    if not o.get("given_email"):
        return f
    return {**f, "email": o["given_email"], "email_source": "business"}


def permission_dict(r: ContactPermission) -> Dict[str, Any]:
    return {"id": r.id, "channel": r.channel, "granted": bool(r.granted), "method": r.method or "", "wording": r.wording or "", "email": r.email or "",
            "basis": r.basis or "", "basis_on": r.basis_on.isoformat() if r.basis_on else "",
            "wording_version": r.wording_version or "", "person_name": r.person_name or "", "by_name": r.by_name or "",
            "at": r.at.isoformat() + "Z" if r.at else ""}


def _iso(d: Any) -> str:
    return d.isoformat() + "Z" if d else ""


def when_of(r: BusinessActivity) -> datetime:
    """When it happened: the time the advisor gave, or (older rows) when it was saved."""
    return r.occurred_at or r.at or datetime.min


def activity_dict(r: BusinessActivity) -> Dict[str, Any]:
    outcome = r.outcome or ""
    return {"id": r.id, "kind": r.kind, "note": r.note or "", "by_id": r.by_id or "", "by_name": r.by_name or "", "at": _iso(when_of(r)),
            "saved_at": _iso(r.at), "outcome": outcome, "outcome_label": OUTCOMES[outcome][0] if outcome in OUTCOMES else "",
            "spoke_to": r.spoke_to or "", "follow_up_due": r.follow_up_due.isoformat() if r.follow_up_due else "",
            "follow_up_done": bool(r.follow_up_done_at), "flag": r.flag or "", "edited": bool(r.edited_at)}


# The business's one status. My territory works it out from the logged activities (lead_status); the saved company (LeadAccount.stage), which Lists,
# the assistant and Home read, is moved to match by every logged activity, so the two never disagree. The stage only moves forward, as after a call.
STAGE_OF_STATUS = {"new": "new", "contacted": "contacted", "not_now": "contacted", "interested": "interested", "joined": "won",
                   "do_not_contact": "do_not_contact", "ended": "lost"}


def stage_after(current: str, status_code: str) -> str:
    """The saved company's stage once its activities say `status_code` (a lead_status code): never backwards; do-not-contact always applies."""
    from app.services import connections as CN

    target = STAGE_OF_STATUS.get(status_code, "new")
    current = current or "new"
    if target == "new" or target == current:
        return current
    if target == "do_not_contact":
        return target
    if target == "lost":
        return current if current in ("won", "meeting", "do_not_contact") else target
    if current in CN.FINAL_STAGES:
        return current
    if current in CN.STAGE_ORDER and CN.STAGE_ORDER.index(target) < CN.STAGE_ORDER.index(current):
        return current
    return target


async def sync_stage(db, business_id: str, status_code: str, when: Optional[datetime] = None) -> int:
    """Moves every saved company of this organisation that points at the business to the stage its logged activity gives. Returns how many moved."""
    from app.models.models import LeadAccount

    moved = 0
    for acct in (await db.execute(select(LeadAccount).where(LeadAccount.business_record_id == business_id))).scalars().all():
        new = stage_after(acct.stage or "new", status_code)
        if new != (acct.stage or "new"):
            from app.services import connections as C

            await C.change_stage(db, acct, new, via="territory")
            moved += 1
        if status_code != "new" and when and (acct.last_contact_at is None or acct.last_contact_at < when):
            acct.last_contact_at = when
    return moved


async def backfill_stages(db) -> int:
    """One pass over every saved company that points at a business with logged activity (all organisations): their stage is brought into line.
    Safe to run again; it only moves stages forward. The caller commits."""
    from app.models.models import LeadAccount

    rows = (await db.execute(
        select(BusinessActivity.business_id, BusinessActivity.kind, BusinessActivity.outcome, BusinessActivity.at, BusinessActivity.occurred_at)
        .where(BusinessActivity.deleted_at.is_(None), BusinessActivity.business_id.in_(
            select(LeadAccount.business_record_id).where(LeadAccount.business_record_id.isnot(None))))
        .order_by(func.coalesce(BusinessActivity.occurred_at, BusinessActivity.at).desc()))).all()
    by_biz: Dict[str, List[Any]] = {}
    for r in rows:
        by_biz.setdefault(r[0], []).append(SimpleNamespace(kind=r[1], outcome=r[2], when=r[4] or r[3]))
    moved = 0
    for biz_id, acts in by_biz.items():
        moved += await sync_stage(db, biz_id, lead_status(acts)["code"], acts[0].when)
    return moved


def lead_status(acts: Sequence[BusinessActivity]) -> Dict[str, str]:
    """The business's lead status from its activities (newest first, none deleted): the newest outcome that says one (interested, not now,
    joined, do not contact, ceased trading); otherwise Contacted when a visit, call or letter was logged (a note isn't a contact); else New.
    A later "No answer" doesn't undo an earlier "Interested"."""
    contacted = False
    for a in acts:
        if a.kind == "note":
            continue
        if (a.outcome or "") in STATUS_OF:
            return {"code": STATUS_CODE[a.outcome], "label": STATUS_OF[a.outcome]}
        contacted = True
    return dict(CONTACTED) if contacted else dict(NEW_STATUS)


def no_activity() -> Dict[str, Any]:
    return {"last": None, "status": dict(NEW_STATUS), "follow_ups": {}, "recent": {}, "flagged_by": set(), "kinds": set(), "noted": False, "interested": False}


def fold_activities(rows: Sequence[BusinessActivity]) -> Dict[str, Dict[str, Any]]:
    """{business_id: {last, status, follow_ups}} from one organisation's activities (deleted ones already left out). `last` is the newest visit,
    call or letter, for "Visited 3 days ago by Sam"; follow_ups is {advisor id: the day their newest open follow-up is due}; recent is
    {advisor id: their newest visit, call or letter in the last 30 days}, so another advisor sees it (recent_other)."""
    since = datetime.utcnow() - timedelta(days=RECENT_DAYS)
    by_biz: Dict[str, List[BusinessActivity]] = {}
    for r in sorted(rows, key=when_of, reverse=True):
        by_biz.setdefault(r.business_id, []).append(r)
    out: Dict[str, Dict[str, Any]] = {}
    for biz_id, acts in by_biz.items():
        last = next((a for a in acts if a.kind != "note"), None)
        follow_ups: Dict[str, date] = {}
        for a in acts:
            if a.follow_up_due and not a.follow_up_done_at and (a.by_id or "") not in follow_ups:
                follow_ups[a.by_id or ""] = a.follow_up_due
        recent: Dict[str, Dict[str, Any]] = {}
        for a in acts:
            if a.kind != "note" and when_of(a) >= since and (a.by_id or "") not in recent:
                recent[a.by_id or ""] = {"by_name": a.by_name or "", "kind": a.kind, "at": _iso(when_of(a))}
        flagged_by = {a.by_id or "" for a in acts if a.kind == "call" and a.flag}
        out[biz_id] = {"last": activity_dict(last) if last else None, "status": lead_status(acts), "follow_ups": follow_ups, "recent": recent,
                       "flagged_by": flagged_by, "kinds": {a.kind for a in acts if a.kind != "note"}, "noted": any(a.kind == "note" or (a.note or "").strip() for a in acts),
                       "interested": any((a.outcome or "") == "interested" for a in acts)}
    return out


def decide_one(f: Dict[str, Any], o: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    return CR.decide({**with_given_email(f, o), "dnc": o["dnc"], "tps": o["tps"], "email_blocked": o["email_blocked"], "permissions": o["permissions"]})


# -- the list ------------------------------------------------------------------------------------------------------------
def _like(q: str) -> str:
    return q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


async def _org_state(db, ids: Optional[Sequence[str]] = None, phones: Sequence[str] = (), emails: Sequence[str] = (), domains: Sequence[str] = ()) -> Dict[str, Any]:
    """This organisation's do-not-contact entries, permissions and last touches (they are row-level secured). Read whole, or - with `ids` - only
    what can matter to those businesses: their own entries, permissions and activities, and the do-not-contact entries naming their number,
    address or domain (phones as digits, emails lowercased)."""
    D = DoNotContact
    dnc_q = select(D.business_id, D.phone, D.email, D.domain, D.channels)
    perm_q = select(ContactPermission)
    act_q = select(BusinessActivity).where(BusinessActivity.deleted_at.is_(None))
    if ids is not None:
        keys = list(ids) or [""]
        match = [D.business_id.in_(keys)]
        if phones:
            match.append(D.phone.in_(list(phones)))
        if emails:
            match.append(func.lower(D.email).in_(list(emails)))
        if domains:
            match.append(func.lower(D.domain).in_(list(domains)))
        dnc_q = dnc_q.where(or_(*match))
        perm_q = perm_q.where(ContactPermission.business_id.in_(keys))
        act_q = act_q.where(BusinessActivity.business_id.in_(keys))
    by_biz: Dict[str, set] = {}
    by_phone: Dict[str, set] = {}
    by_email: Dict[str, set] = {}
    by_domain: Dict[str, set] = {}
    for biz_id, ph, em, dom, chans in (await db.execute(dnc_q)).all():
        chans = set(chans or ["call", "email", "social"])
        if biz_id:
            by_biz.setdefault(biz_id, set()).update(chans)
        if ph:
            by_phone.setdefault(ph, set()).update(chans)
        if em:
            by_email.setdefault(em.lower(), set()).update(chans)
        elif dom:
            by_domain.setdefault(dom.lower(), set()).update(chans)
    perms: Dict[str, List[Dict[str, Any]]] = {}
    for r in (await db.execute(perm_q)).scalars().all():
        perms.setdefault(r.business_id, []).append(permission_dict(r))
    folded = fold_activities((await db.execute(act_q)).scalars().all())
    given = {i: permission_email(CR.latest_permissions(p)) for i, p in perms.items()}
    given = {i: e for i, e in given.items() if e}
    from app.core.tenancy import current_org

    return {"biz": by_biz, "phone": by_phone, "email": by_email, "domain": by_domain, "perms": perms, "acts": folded, "given": given,
            "given_blocked": await blocked_emails(db, current_org(), given.values())}


async def google_offered(db, org: str, person: bool = False) -> bool:
    """False when this organisation's rules restrict Google (or, with person=True, the signed-in person's Google switch is off): the screen must
    not then offer "Google lists a number" or a Show Google's number button, because pressing it is refused."""
    from app.services import data_access as DA
    from app.services import source_access as SA

    if not (await SA.access("google", org_id=org)).allowed:
        return False
    if person:
        try:
            return bool((await DA.current_scope(db)).allow_google)
        except Exception:
            return False
    return True


async def snapshot_rows(db, org: str, snap_id: str, q: str = "", ids: Optional[List[str]] = None) -> List[Tuple[Dict[str, Any], Dict[str, Any]]]:
    """[(facts, overlay)] for every business of a snapshot (or only `ids`), with the TPS result, unsubscribes and opt-outs joined in the same
    query."""
    F, PS = TerritoryFact, PhoneScreening
    suppressed = exists().where(F.email_norm != "", EmailSuppression.email == F.email_norm,
                                or_(EmailSuppression.org_id == org, EmailSuppression.org_id.is_(None)))
    opt_email = exists().where(F.email_norm != "", PlatformOptOut.email == F.email_norm)
    opt_phone = exists().where(F.phone_key != "", PlatformOptOut.phone_key == F.phone_key)
    query = (select(F.business_id, F.name, F.registration_number, F.kind, F.label, F.corporate, F.postcode, F.district, F.region, F.has_address,
                    F.phone, F.phone_digits, F.email, F.email_norm, F.email_domain, F.google_phone, F.fit_raw, F.incorporated_on, F.new_director_on,
                    PS.tps_status, PS.ctps, PS.screened_at, suppressed.label("suppressed"), opt_email.label("opt_email"), opt_phone.label("opt_phone"))
             .outerjoin(PS, and_(F.phone_norm != "", PS.number == F.phone_norm)).where(F.snapshot_id == snap_id))
    if ids is not None:
        query = query.where(F.business_id.in_(ids or [""]))
    q = (q or "").strip()
    if q:
        like = _like(q)
        query = query.where(or_(F.name.ilike(f"%{like}%", escape="\\"), F.postcode.ilike(f"{like}%", escape="\\"), F.region.ilike(f"%{like}%", escape="\\")))
    rows = (await db.execute(query)).all()
    if ids is not None:  # a page: only what matters to these businesses (the whole organisation's state is read only to build every row)
        given = {x for x in (r.email_norm for r in rows) if x}
        state = await _org_state(db, ids=[r.business_id for r in rows], phones=[r.phone_digits for r in rows if r.phone_digits], emails=sorted(given),
                                 domains=sorted({r.email_domain for r in rows if r.email_domain}))
    else:
        state = await _org_state(db)
    google_ok = await google_offered(db, org)
    from app.services import call_permission as CP

    fresh_since = datetime.utcnow() - timedelta(days=CP.RESCREEN_DAYS)
    out = []
    for r in rows:
        f = {"id": r.business_id, "name": r.name or "", "registration_number": r.registration_number or "", "kind": r.kind, "label": r.label,
             "corporate": bool(r.corporate), "postcode": r.postcode or "", "district": r.district or "", "region": r.region or "",
             "address": bool(r.has_address), "phone": r.phone or "", "email": r.email or "", "google_phone": bool(r.google_phone) and google_ok,
             "fit_raw": float(r.fit_raw or 0), "incorporated_on": r.incorporated_on, "new_director_on": r.new_director_on or ""}
        dnc = set(state["biz"].get(r.business_id, set()))
        tps = {"status": "unknown", "ctps": False, "fresh": False, "checked_at": None}
        if f["phone"]:
            dnc |= state["phone"].get(r.phone_digits or "", set()) & {"call"}
            if r.opt_phone:
                dnc |= {"call"}
            if r.screened_at is not None and (r.tps_status in ("clear", "listed") or r.ctps):
                tps = {"status": r.tps_status if r.tps_status in ("clear", "listed") else "unknown", "ctps": bool(r.ctps),
                       "fresh": r.screened_at > fresh_since, "checked_at": r.screened_at.isoformat() + "Z"}
        if r.email_norm:
            dnc |= (state["email"].get(r.email_norm, set()) | state["domain"].get(r.email_domain or "", set())) & {"email"}
        history = state["perms"].get(r.business_id, [])
        email_blocked = bool(r.suppressed or r.opt_email)
        pe = state["given"].get(r.business_id, "")
        if pe:  # C5: the address the business gave with its permission
            dnc |= (state["email"].get(pe, set()) | state["domain"].get(pe.split("@")[-1], set())) & {"email"}
            email_blocked = pe in state["given_blocked"]
        out.append((f, {"dnc": dnc, "tps": tps, "email_blocked": email_blocked, "given_email": pe, "permissions": CR.latest_permissions(history),
                        "history": history, **state["acts"].get(r.business_id, no_activity())}))
    return out


def name_key(name: str) -> str:
    """A name to sort by: without leading punctuation or spaces, so "& HALT" files under H and "'THE GEORGE" under T."""
    return re.sub(r"^[^0-9A-Za-z]+", "", name or "").lower() or (name or "").lower()


def reason_rank(f: Dict[str, Any], today: date) -> int:
    """Among businesses with the same fit: 0 a director appointed in the last 90 days, 1 a company under a year old, 2 neither."""
    from app.services import fit_score as FS

    try:
        if f.get("new_director_on") and 0 <= (today - date.fromisoformat(str(f["new_director_on"])[:10])).days <= FS.NEW_DIRECTOR_DAYS:
            return 0
    except ValueError:
        pass
    inc = f.get("incorporated_on")
    if inc and 0 <= (today - inc).days < FS.NEW_COMPANY_DAYS:
        return 1
    return 2


async def _open_follow_ups(db, owner: str, today: date) -> Dict[str, date]:
    """{business id: day due} for the owner's open follow-ups that are due today or earlier (any day when today is None): per business the newest
    open follow-up the owner left."""
    A = BusinessActivity
    rows = (await db.execute(
        select(A.business_id, A.follow_up_due).where(A.by_id == owner, A.deleted_at.is_(None), A.follow_up_due.isnot(None), A.follow_up_done_at.is_(None))
        .distinct(A.business_id).order_by(A.business_id, func.coalesce(A.occurred_at, A.at).desc()))).all()
    return {b: d for b, d in rows if today is None or d <= today}


async def _flagged_calls(db, owner: str) -> set:
    """The businesses where the owner logged a call that was against the rules when it was made."""
    A = BusinessActivity
    return set((await db.execute(select(A.business_id).where(A.by_id == owner, A.kind == "call", A.flag != "", A.deleted_at.is_(None)).distinct())).scalars().all())


def _order_by(today: date):
    """The list's order in SQL: those you can act on first (do-not-contact last), best fit first, then a director appointed in the last 90 days,
    a company under a year old, then by name (leading punctuation ignored) - the same order the page always had."""
    from app.services import fit_score as FS

    F = TerritoryFact
    recent_dir = and_(F.new_director_on != "", func.substr(F.new_director_on, 1, 10) >= (today - timedelta(days=FS.NEW_DIRECTOR_DAYS)).isoformat(),
                      func.substr(F.new_director_on, 1, 10) <= today.isoformat())
    young = and_(F.incorporated_on.isnot(None), F.incorporated_on <= today, F.incorporated_on > today - timedelta(days=FS.NEW_COMPANY_DAYS))
    rank = case((recent_dir, 0), (young, 1), else_=2)
    name = func.lower(func.coalesce(func.nullif(func.regexp_replace(F.name, r"^[^0-9A-Za-z]+", ""), ""), F.name, ""))
    return [ContactStatus.dnc.asc(), F.fit_raw.desc(), rank.asc(), collate(name, "C"), F.business_id.asc()]


def _snapshot_filter(snap_id: str, org: str, q: str) -> list:
    F = TerritoryFact
    cond = [F.snapshot_id == snap_id, ContactStatus.org_id == org]
    q = (q or "").strip()
    if q:
        like = _like(q)
        cond.append(or_(F.name.ilike(f"%{like}%", escape="\\"), F.postcode.ilike(f"{like}%", escape="\\"), F.region.ilike(f"%{like}%", escape="\\")))
    return cond


def _joined(*cols):
    """territory_facts joined to the organisation's contact_status rows: the territory's businesses and what may be done about each."""
    return select(*cols).select_from(TerritoryFact.__table__.join(ContactStatus.__table__, and_(ContactStatus.business_id == TerritoryFact.business_id,
                                                                                               ContactStatus.org_id == TerritoryFact.org_id)))


async def _table_list(db, org: str, snap, q: str, tile: str, owner: str, today: date, checks: bool, page: int, size: int) -> Optional[Dict[str, Any]]:
    """The tile counts and one page of ids, read from contact_status (services/contact_status.py) joined to the snapshot: counts and filters are
    plain queries, so a territory of 70,000 opens in well under two seconds, and every page reads the same rows."""
    from app.services import contact_status as CS

    F, C = TerritoryFact, ContactStatus
    where = _snapshot_filter(snap.id, org, q)
    row = (await db.execute(_joined(*CS.count_columns()).where(*where))).one()
    counts = {k: int(v or 0) for k, v in row._mapping.items()}
    if not q and counts["all"] < (snap.row_count or 0):  # a snapshot whose rows were not stored yet (built before the table, or a failed fill)
        CS.fill_in_background(org, snap.id)  # never in the request: it takes minutes on a big territory
        return None
    open_all = await _open_follow_ups(db, owner, None) if owner else {}
    due = {b: d for b, d in open_all.items() if d <= today}
    flagged = await _flagged_calls(db, owner) if owner and checks else set()
    due_ids: List[str] = []
    if due:
        have = set((await db.execute(_joined(F.business_id).where(*where, F.business_id.in_(list(due))))).scalars().all())
        due_ids = [i for i in due if i in have]
    counts["follow_up"] = len(due_ids)
    set_ids: List[str] = []
    if open_all:
        have = set((await db.execute(_joined(F.business_id).where(*where, F.business_id.in_(list(open_all))))).scalars().all())
        set_ids = [i for i in open_all if i in have]
    counts["follow_up_set"] = len(set_ids)
    flag_ids: List[str] = []
    if flagged:
        flag_ids = list((await db.execute(_joined(F.business_id).where(*where, F.business_id.in_(list(flagged))))).scalars().all())
    if checks:
        counts["flagged"] = len(flag_ids)
    order = _order_by(today)
    if tile in ("follow_up", "follow_up_set", "flagged"):
        ids = {"follow_up": due_ids, "follow_up_set": set_ids, "flagged": flag_ids}[tile]
        rows = (await db.execute(_joined(F.business_id).where(*where, F.business_id.in_(ids or [""])).order_by(*order))).scalars().all() if ids else []
        if tile != "flagged":  # soonest due first, then the usual order
            place = {i: n for n, i in enumerate(rows)}
            rows = sorted(rows, key=lambda i: (open_all[i], place[i]))
        total, page_ids = len(rows), list(rows)[(page - 1) * size: page * size]
    else:
        cond = CS.tile_condition(tile)
        total = counts.get(tile, counts["all"]) if tile in counts else counts["all"]
        if tile == "call":  # numbers that can be called today come before those waiting for a recheck
            order = [(C.can_call == "yes").desc(), *order]
        q_ids = _joined(F.business_id).where(*where, *([cond] if cond is not None else [])).order_by(*order).limit(size).offset((page - 1) * size)
        page_ids = list((await db.execute(q_ids)).scalars().all())
    return {"counts": counts, "total": total, "page_ids": page_ids, "follow_ups": due}


async def patch(db, org: str, business_ids: Sequence[str]) -> None:
    """After an action on these businesses, work their contact_status rows out again now (so the counts and the list show it at once) and save.
    Every change also queues itself through the session hook (services/contact_status.py), so a change made anywhere else is caught too."""
    from app.services import contact_status as CS

    await CS.recalc(db, org, [i for i in business_ids if i])
    await db.commit()


def activity_tiles(o: Dict[str, Any]) -> set:
    """The activity filters a business counts in (plan 17, D4): from everything logged against it in the organisation, notes left out."""
    kinds = o.get("kinds") or set()
    out = set()
    if kinds:
        out.add("contacted")
    else:
        out.add("not_contacted")
    for kind, tile in (("visit", "visited"), ("call", "called"), ("letter", "wrote")):
        if kind in kinds:
            out.add(tile)
    if ((o.get("permissions") or {}).get("email") or {}).get("granted"):
        out.add("permission")
    if o.get("interested"):
        out.add("interested")
    if o.get("noted"):
        out.add("noted")
    return out


def logged_kinds(o: Dict[str, Any]) -> List[str]:
    """What was ever logged on the business in the organisation (visit, call, letter, note), so the page lights those buttons."""
    return sorted(set(o.get("kinds") or ()) | ({"note"} if o.get("noted") else set()))


def _day(d: Any) -> str:
    return f"{d.day} {d.strftime('%b %Y')}"


def _iso_day(value: Any) -> Any:
    try:
        return datetime.strptime(str(value or "")[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


async def new_in_area(db, snap_id: str, *, days: int = NEW_DAYS, today: Any = None, page: int = 1, size: int = NEW_PAGE) -> Dict[str, Any]:
    """"New in your areas" (plan 16, step 1.3): the territory's businesses registered in the last `days` days, or with a director appointed in
    them, newest first. Read from the snapshot (rebuilt daily), so it opens as fast as the list, and it holds only what the list holds."""
    today = today or datetime.utcnow().date()
    since = today - timedelta(days=days)
    F = TerritoryFact
    property_sic = exists().where(BusinessRecord.id == F.business_id, BusinessRecord.sic_codes.like(f"%|{PROPERTY_SIC}|%"))
    rows = (await db.execute(
        select(F.business_id, F.name, F.label, F.postcode, F.district, F.incorporated_on, F.new_director_on)
        .where(F.snapshot_id == snap_id, or_(F.incorporated_on >= since, F.new_director_on >= since.isoformat()), ~property_sic,
               *[~F.name.ilike(f"%{w}%") for w in PROPERTY_NAME_WORDS]).limit(NEW_READ))).all()
    items = []
    for r in rows:
        if _RTM.search(r.name or ""):
            continue
        why, on = [], None
        if r.incorporated_on and since <= r.incorporated_on <= today:
            why.append(f"Registered {_day(r.incorporated_on)}")
            on = r.incorporated_on
        appointed = _iso_day(r.new_director_on)
        if appointed and since <= appointed <= today:
            why.append(f"New director {_day(appointed)}")
            on = max(on, appointed) if on else appointed
        if on:
            items.append({"id": r.business_id, "name": r.name or "", "type": r.label or "", "postcode": r.postcode or r.district or "",
                          "on": on.isoformat(), "why": " · ".join(why)})
    items.sort(key=lambda x: (x["on"], x["name"]), reverse=True)
    page = max(1, int(page or 1))
    size = max(1, min(int(size or NEW_PAGE), NEW_MAX))
    return {"days": days, "total": len(items), "page": page, "size": size, "rows": items[(page - 1) * size: page * size]}


async def new_page(db, org: str, districts: Sequence[str], page: int = 1, size: int = NEW_PAGE) -> Dict[str, Any]:
    """One page of "New in your areas" for the territory's current snapshot (the first page also comes with the list)."""
    snap = (await snapshot_for(db, org, districts))["snapshot"]
    if snap is None:
        return {"days": NEW_DAYS, "total": 0, "page": 1, "size": NEW_PAGE, "rows": []}
    return await new_in_area(db, snap.id, page=page, size=size)


async def listing(db, org: str, districts: Sequence[str], *, tile: str = "all", q: str = "", page: int = 1, size: int = PAGE,
                  owner: str = "", viewer: str = "", checks: bool = False) -> Dict[str, Any]:
    """The territory page: tile counts (they always match the list behind them), one page of rows, and whether the territory was cut. While a
    territory's first snapshot is built, `building` is true and there are no rows yet; the page asks again."""
    from app.services import icp as ICP

    tile = tile if tile in TILES + ACTIVITY_TILES and (checks or tile != "flagged") else "all"
    size = max(1, min(int(size or PAGE), 200))
    page = max(1, int(page or 1))
    s = await snapshot_for(db, org, districts)
    snap = s["snapshot"]
    base = {"districts": list(districts), "tile": tile, "q": q, "page": page, "size": size, "building": s["building"], "stale": s["stale"],
            **choices()}
    if snap is None:
        return {**base, "counts": None, "total": 0, "capped": False, "notice": "", "fit_on": False, "rows": [], "built_at": None, "new_in_area": None}
    today = datetime.utcnow().date()
    got = await _table_list(db, org, snap, q, tile, owner, today, checks, page, size)
    if got is None:  # the stored rows are being filled in the background: the page asks again, as while a snapshot is built
        return {**base, "building": True, "counts": None, "total": 0, "capped": False, "notice": "", "fit_on": False, "rows": [],
                "built_at": None, "new_in_area": None}
    page_ids = got["page_ids"]
    # The page itself is read fresh, so what is shown is always exact.
    fresh = {f["id"]: (f, o) for f, o in await snapshot_rows(db, org, snap.id, ids=page_ids)} if page_ids else {}
    chunk = []
    for i in page_ids:
        if i in fresh:
            f, o = fresh[i]
            chunk.append((f, decide_one(f, o), o))
    counts = got["counts"]
    ctx = await ICP.context(db)
    fits: Dict[str, Any] = {}
    if ctx and chunk:
        scored = await ICP.attach_to_cards(db, [{"id": f["id"]} for f, _, _ in chunk], ctx)
        fits = {c["id"]: (c.get("fit") or {}).get("score") for c in scored}
    return {**base, "counts": counts, "total": got["total"], "capped": bool(snap.capped), "notice": TOO_BIG.format(n=CAP) if snap.capped else "",
            "fit_on": bool(ctx), "built_at": snap.built_at.isoformat() + "Z" if snap.built_at else None,
            "new_in_area": await new_in_area(db, snap.id) if page == 1 else None,
            "rows": [row_view(f, ch, o, fits.get(f["id"]), owner=owner, viewer=viewer) for f, ch, o in chunk]}


def row_view(f: Dict[str, Any], ch: Dict[str, Dict[str, Any]], o: Dict[str, Any], fit: Optional[float] = None, owner: str = "",
             viewer: str = "") -> Dict[str, Any]:
    """One row of the list. No phone or email here: the side panel shows them, and only for a channel that is allowed."""
    return {"id": f["id"], "name": f["name"], "kind": f["kind"], "type": f["label"], "postcode": f["postcode"], "district": f["district"],
            "area": f["region"], "fit": fit, "channels": ch, "reason": CR.blocked_line(ch), "dnc": CR.is_dnc(ch), "last": o.get("last"),
            "status": o.get("status") or NEW_STATUS, "follow_up_due": _due_of(o, owner), "recent_other": recent_other(o, viewer), "logged": logged_kinds(o),
            "tps": {"checked_at": (o.get("tps") or {}).get("checked_at"), "due": (ch.get("call") or {}).get("action") == "check_tps"} if f.get("phone") else None}


async def tps_due_batch(db, org: str, districts: Sequence[str], after: str = "", limit: int = TPS_BATCH) -> Tuple[List[Tuple[str, str]], int]:
    """([(business id, phone)], how many are left from `after` on): the territory's numbers waiting for a TPS/CTPS check, in id order so a
    number that could not be checked is passed over rather than picked again."""
    snap = (await snapshot_for(db, org, districts))["snapshot"]
    if snap is None:
        return [], 0
    F, C = TerritoryFact, ContactStatus
    where = _snapshot_filter(snap.id, org, "") + [C.call_reason == "check_tps", F.phone != "", F.business_id > (after or "")]
    left = int((await db.execute(_joined(func.count()).where(*where))).scalar() or 0)
    if not limit or not left:
        return [], left
    rows = (await db.execute(_joined(F.business_id, F.phone).where(*where).order_by(F.business_id).limit(limit))).all()
    return [(r[0], r[1]) for r in rows], left


def recent_other(o: Dict[str, Any], viewer: str) -> Optional[Dict[str, Any]]:
    """The newest visit, call or letter in the last 30 days by someone other than the person looking, as {by_name, kind, at}, or None."""
    others = [v for k, v in (o.get("recent") or {}).items() if k != viewer]
    return max(others, key=lambda v: v["at"]) if others else None


def _due_of(o: Dict[str, Any], owner: str) -> str:
    due = (o.get("follow_ups") or {}).get(owner) if owner else None
    return due.isoformat() if due else ""


# -- one business -------------------------------------------------------------------------------------------------------
async def guard_business(db, org: str, districts: Sequence[str], business_id: str) -> BusinessRecord:
    """The business, when it is in this territory (inside the districts, kept by the rules, not a member); else 404."""
    where, _ = await territory_where(db, org, districts)
    biz = (await db.execute(select(BusinessRecord).where(and_(where, BusinessRecord.id == business_id)))).scalars().first()
    if biz is None:
        raise TerritoryProblem(404, NOT_IN_TERRITORY)
    return biz


def _label(source: str) -> str:
    from app.services import source_catalog as SC

    if source == "business":  # given by the business itself (a form, or with its permission at the door): the catalogue doesn't know it
        return "From the business itself"
    return SC.provenance_label(source) or ""


async def detail(db, org: str, districts: Sequence[str], business_id: str, viewer: str = "", biz: Optional[BusinessRecord] = None) -> Dict[str, Any]:
    """The side panel: the four channels with their reasons, the phone or email only when that channel is allowed, the permissions and
    activities on record, and where each value came from."""
    from app.services import icp as ICP
    from app.services import source_catalog as SC

    if biz is None or biz.id != business_id:
        biz = await guard_business(db, org, districts, business_id)
    f = facts_of(biz)
    if f["google_phone"] and not await google_offered(db, org, person=True):
        f["google_phone"] = False  # Google is off for this organisation or person: no "Google lists a number", no button that would be refused
    o = (await overlays(db, [f]))[f["id"]]
    f = with_given_email(f, o)
    ch = decide_one(f, o)
    ctx = await ICP.context(db)
    fit = None
    if ctx:
        fit = ((await ICP.attach_to_cards(db, [{"id": f["id"]}], ctx))[0].get("fit"))
    acts = (await db.execute(select(BusinessActivity).where(BusinessActivity.business_id == f["id"], BusinessActivity.deleted_at.is_(None))
                             .order_by(func.coalesce(BusinessActivity.occurred_at, BusinessActivity.at).desc()).limit(30))).scalars().all()
    dnc_row = (await db.execute(select(DoNotContact).where(DoNotContact.business_id == f["id"]).order_by(DoNotContact.at.desc()).limit(1))).scalars().first()
    register = [s.get("source_id") for s in (biz.sources or []) if isinstance(s, dict)]
    where_from = []
    for sid in dict.fromkeys(register[:6]):
        where_from.append({"what": "Business details", "from": SC.provenance_label(sid) or sid})
    if f["phone"]:
        where_from.append({"what": "Phone", "from": _label(f["phone_source"])})
    if f["email"]:
        where_from.append({"what": "Email", "from": _label(f["email_source"])})
    if o["tps"].get("checked_at"):
        where_from.append({"what": "TPS/CTPS check", "from": f"Checked {o['tps']['checked_at'][:10]}"})
    return {
        "id": f["id"], "name": f["name"], "type": f["label"], "kind": f["kind"], "registration_number": f["registration_number"],
        "postcode": f["postcode"], "address": biz.address or "", "area": f["region"], "fit": fit,
        "channels": ch, "dnc": CR.is_dnc(ch), "status": o.get("status") or NEW_STATUS, "recent_other": recent_other(o, viewer),
        "dnc_entry": {"reason": dnc_row.reason or "", "by": dnc_row.name or "", "at": dnc_row.at.isoformat() + "Z" if dnc_row.at else ""} if dnc_row else None,
        # Only for a channel that is allowed now (the build note): no number to dial, no address to write to, otherwise.
        "phone": f["phone"] if ch["call"]["state"] == CR.YES else "",
        "phone_source": _label(f["phone_source"]) if ch["call"]["state"] == CR.YES else "",
        "email": f["email"] if ch["email"]["state"] == CR.YES else "",
        "email_source": _label(f["email_source"]) if ch["email"]["state"] == CR.YES else "",
        "google": {"available": bool(f["google_phone"]) and ch["call"]["state"] == CR.GOOGLE},
        "tps": {k: o["tps"].get(k) for k in ("status", "ctps", "fresh", "checked_at")} if f["phone"] else None,
        "permissions": sorted(o["history"], key=lambda p: p["at"], reverse=True),
        "activities": [{**activity_dict(a), "can_edit": can_edit(a, viewer)} for a in acts], "logged": logged_kinds(o),
        "where_from": where_from,
        "wording": {c: CR.default_wording(c) for c in ("email", "call")}, "wording_version": CR.WORDING_VERSION,
        **choices(),
    }


# -- actions ------------------------------------------------------------------------------------------------------------
NEED_EMAIL = "Give the email address they said yes for."


def clean_given_email(value: Any) -> str:
    from app.services.optouts import clean_email

    em = clean_email(str(value or "").strip())
    return em if re.match(r"^[^\s@]+@[^\s@]+\.[^\s@]+$", em) else ""


async def record_permission(db, biz: BusinessRecord, *, channel: str, granted: bool, method: str, wording: str, person_name: str,
                            by_id: str, by_name: str, email: str = "", basis: str = "", basis_on: Any = None) -> ContactPermission:
    """A new permission row (a withdrawal is a new row too). An email permission that is granted names the address it covers (plan 17, C5):
    that address becomes the business's email in this organisation, "From the business itself", and may be exported or sent to Salesforce
    (it is the business's own data). It is mirrored where email campaigns already look: a saved company for this business gets the consent
    basis and the address, and a withdrawn email address goes on the suppression list."""
    import uuid

    from app.models.models import LeadAccount
    from app.services import audit

    if channel not in ("email", "call"):
        raise TerritoryProblem(400, "Permission is for email or phone.")
    if method not in CR.METHODS:
        raise TerritoryProblem(400, "Say how they gave it: on a visit, on a call or on a form.")
    soft_on = None
    if method == "soft_opt_in":  # C8: email only, with its basis and date; the basis is the words kept
        if channel != "email" or not granted:
            raise TerritoryProblem(400, "The soft opt-in is for email only.")
        if basis not in CR.SOFT_BASES:
            raise TerritoryProblem(400, "Say why the soft opt-in applies: an existing or past customer, or an enquiry about a similar service.")
        soft_on = _iso_day(basis_on)
        if soft_on is None or soft_on > datetime.utcnow().date():
            raise TerritoryProblem(400, "Give the date they became a customer, lapsed or enquired.")
        wording = wording or f"{CR.SOFT_BASES[basis]} since {soft_on.isoformat()}. Every email offers an opt-out."
    words = CR.clean_wording(wording)
    if granted and not words:
        raise TerritoryProblem(400, "Write down the words they agreed to.")
    address = clean_given_email(email) if channel == "email" else ""
    if channel == "email" and granted and not address:
        raise TerritoryProblem(400, NEED_EMAIL)
    earlier = ""
    if channel == "email" and not granted:  # the address the last grant covered stops being emailed too
        last = (await db.execute(select(ContactPermission.email).where(ContactPermission.business_id == biz.id, ContactPermission.channel == "email",
                                                                       ContactPermission.granted.is_(True), ContactPermission.email != "")
                                 .order_by(ContactPermission.at.desc()).limit(1))).scalar()
        earlier = last or ""
    row = ContactPermission(id=f"perm_{uuid.uuid4().hex[:16]}", business_id=biz.id, channel=channel, granted=bool(granted), method=method,
                            wording=words, wording_version=CR.WORDING_VERSION if granted else "", person_name=CR.clean_wording(person_name, 200),
                            by_id=by_id, by_name=by_name, at=datetime.utcnow(), email=address if granted else "",
                            basis=basis if soft_on else "", basis_on=soft_on)
    db.add(row)
    if channel == "email":
        accounts = (await db.execute(select(LeadAccount).where(LeadAccount.business_record_id == biz.id))).scalars().all()
        for acc in accounts:
            if granted:
                acc.consent_basis = "opted_in"
                acc.email = address
                acc.field_sources = {**(acc.field_sources if isinstance(acc.field_sources, dict) else {}), "email": "business"}
            elif acc.consent_basis == "opted_in":
                acc.consent_basis = ""
        if not granted:
            for addr in dict.fromkeys(a for a in (facts_of(biz)["email"], earlier) if a):
                try:
                    from app.core.tenancy import current_org
                    from app.services.email_dispatcher import suppress

                    await suppress(db, current_org(), addr, "unsubscribe", "territory_withdrawal")
                except Exception as err:  # the withdrawal itself is saved; the mirror is a convenience
                    logger.warning(f"[territory] suppression mirror failed: {type(err).__name__}")
    await audit.record(db, "permission.recorded" if granted else "permission.withdrawn", target=biz.id,
                       detail={"channel": channel, "method": method, "business": biz.name, "version": row.wording_version, "basis": row.basis or ""},
                       actor_id=by_id, actor_name=by_name)
    await db.flush()
    return row


def outcome_options() -> Dict[str, List[Dict[str, str]]]:
    """The outcomes the sheet offers for each kind, in the owner's order: the screen never keeps its own copy."""
    return {k: [{"code": c, "label": lab} for c, (lab, kinds) in OUTCOMES.items() if k in kinds] for k in KINDS}


def choices() -> Dict[str, Any]:
    """What the outcome sheet offers, sent with the list and the panel."""
    return {"outcomes": outcome_options(), "spoke_to_options": [{"code": k, "label": v} for k, v in SPOKE_TO.items()]}


def _naive_utc(d: datetime) -> datetime:
    return d.astimezone(timezone.utc).replace(tzinfo=None) if d.tzinfo else d


def parse_when(value: Any, now: datetime) -> datetime:
    """When it happened: now when not given; otherwise an ISO time, not in the future, at most 30 days back."""
    if value in (None, ""):
        return now
    if isinstance(value, datetime):
        when = value
    else:
        try:
            when = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
        except ValueError:
            raise TerritoryProblem(400, BAD_WHEN)
    when = _naive_utc(when)
    if when > now + CLOCK_SLACK:
        raise TerritoryProblem(400, FUTURE)
    if when < now - timedelta(days=BACKDATE_DAYS):
        raise TerritoryProblem(400, TOO_OLD)
    return min(when, now)


def follow_up_date(value: Any, today: date) -> Optional[date]:
    """none | 3d | 1w | 2w | YYYY-MM-DD -> the day it is due (None for none). A date must be today or later, within a year."""
    v = str(value or "").strip().lower()
    if v in ("", "none"):
        return None
    if v in FOLLOW_UPS:
        return today + timedelta(days=FOLLOW_UPS[v])
    try:
        due = datetime.strptime(v, "%Y-%m-%d").date()
    except ValueError:
        raise TerritoryProblem(400, BAD_FOLLOW_UP)
    if due < today or due > today + timedelta(days=366):
        raise TerritoryProblem(400, PAST_FOLLOW_UP)
    return due


def check_entry(kind: str, outcome: str, spoke_to: str, note: str) -> None:
    """The sheet's rules, on the server: a visit or a call needs an outcome that fits it; a letter or a note has none."""
    if kind not in KINDS:
        raise TerritoryProblem(400, ASK_KIND)
    if kind in ("visit", "call"):
        if not outcome:
            raise TerritoryProblem(400, ASK_OUTCOME)
        if outcome not in OUTCOMES or kind not in OUTCOMES[outcome][1]:
            raise TerritoryProblem(400, BAD_OUTCOME.format(kind=kind))
        if spoke_to and spoke_to not in SPOKE_TO:
            raise TerritoryProblem(400, BAD_SPOKE)
    elif outcome:
        raise TerritoryProblem(400, NO_OUTCOME.format(kind=kind))
    if len(str(note or "").strip()) > NOTE_MAX:
        raise TerritoryProblem(400, LONG_NOTE)


_CLIENT_ID = re.compile(r"^[A-Za-z0-9_-]{8,64}$")


async def log_activity(db, biz: BusinessRecord, *, kind: str, note: str, by_id: str, by_name: str, outcome: str = "", spoke_to: str = "",
                       occurred_at: Any = None, follow_up: Any = "", client_id: str = "", created_offline: bool = False,
                       now: Optional[datetime] = None, email_permission: Optional[Dict[str, Any]] = None,
                       default_wording: str = "") -> BusinessActivity:
    """Log a visit, call, letter or note with what came of it. A replay of an entry already saved (same client_id in this organisation)
    returns the saved row and changes nothing. "Asked not to be contacted" and "Ceased trading" put the business on do-not-contact on every
    channel; "Wrong number" blocks that number for calls only."""
    import uuid

    from app.services import audit

    outcome, spoke_to, client_id = str(outcome or "").strip(), str(spoke_to or "").strip(), str(client_id or "").strip()
    check_entry(kind, outcome, spoke_to, note)
    said_yes = bool(email_permission and email_permission.get("granted", True))
    if said_yes and not clean_given_email(email_permission.get("email")):
        raise TerritoryProblem(400, NEED_EMAIL)
    if client_id:
        if not _CLIENT_ID.match(client_id):
            raise TerritoryProblem(400, BAD_CLIENT_ID)
        same = (await db.execute(select(BusinessActivity).where(BusinessActivity.client_id == client_id))).scalars().first()
        if same is not None:
            return same
    now = now or datetime.utcnow()
    # The same person saving the same entry on the same business within DUPLICATE_SECONDS is one tap counted twice (a double tap, a slow
    # connection, a button pressed again): the entry already saved is returned and nothing new is written.
    # Two taps that arrive at the same moment would both find no twin: one lock per person, business and kind makes the second wait for the first to commit.
    await db.execute(text("select pg_advisory_xact_lock(hashtext(:k))"), {"k": f"activity:{biz.id}:{by_id}:{kind}"})
    twin = (await db.execute(select(BusinessActivity).where(
        BusinessActivity.business_id == biz.id, BusinessActivity.by_id == by_id, BusinessActivity.kind == kind,
        BusinessActivity.outcome == outcome, BusinessActivity.note == CR.clean_wording(note, NOTE_MAX),
        BusinessActivity.spoke_to == (spoke_to if kind in ("visit", "call") else ""), BusinessActivity.deleted_at.is_(None),
        BusinessActivity.at > now - timedelta(seconds=DUPLICATE_SECONDS)).limit(1))).scalars().first()
    if twin is not None:
        return twin
    when = parse_when(occurred_at, now)
    flag = await call_flag(db, biz) if kind == "call" else ""
    # C3: anything new this advisor logs on the business closes their open follow-ups on it (the new entry's own follow-up stays open).
    await db.execute(update(BusinessActivity).where(BusinessActivity.business_id == biz.id, BusinessActivity.by_id == by_id,
                                                    BusinessActivity.follow_up_due.isnot(None), BusinessActivity.follow_up_done_at.is_(None))
                     .values(follow_up_done_at=now))
    row = BusinessActivity(id=f"act_{uuid.uuid4().hex[:16]}", business_id=biz.id, kind=kind, note=CR.clean_wording(note, NOTE_MAX),
                           by_id=by_id, by_name=by_name, at=now, occurred_at=when, outcome=outcome,
                           spoke_to=spoke_to if kind in ("visit", "call") else "", follow_up_due=follow_up_date(follow_up, now.date()),
                           client_id=client_id or None, created_offline=bool(created_offline), flag=flag)
    db.add(row)
    if flag:  # D3: a call that happened is never refused; it is kept and the administrators see it
        await audit.record(db, "activity.flagged", target=biz.id, detail={"kind": kind, "why": flag, "business": biz.name}, actor_id=by_id,
                           actor_name=by_name)
    await audit.record(db, "activity.logged", target=biz.id, detail={"kind": kind, "outcome": outcome, "business": biz.name},
                       actor_id=by_id, actor_name=by_name)
    if outcome == "do_not_contact":
        await mark_dnc(db, biz, reason=CR.DNC, by_id=by_id, by_name=by_name)
    elif outcome == "ceased_trading":
        await mark_dnc(db, biz, reason=CEASED, by_id=by_id, by_name=by_name)
    elif outcome == "wrong_number":
        await block_wrong_number(db, biz, by_id=by_id, by_name=by_name)
    if said_yes and outcome not in ("do_not_contact", "ceased_trading"):  # C5: "They said yes to email", with the address they gave
        await record_permission(db, biz, channel="email", granted=True, method=kind if kind in CR.METHODS else "form",
                                wording=email_permission.get("wording") or default_wording, person_name=email_permission.get("person_name") or "",
                                email=email_permission.get("email") or "", by_id=by_id, by_name=by_name)
    await db.flush()
    if kind != "note":  # a note is not a contact; any other entry moves the saved company's stage (Lists, the assistant and Home read it)
        recent = (await db.execute(select(BusinessActivity).where(BusinessActivity.business_id == biz.id, BusinessActivity.deleted_at.is_(None))
                                   .order_by(func.coalesce(BusinessActivity.occurred_at, BusinessActivity.at).desc()))).scalars().all()
        await sync_stage(db, biz.id, lead_status(recent)["code"], when)
    return row


EDIT_HOURS = 24
DUPLICATE_SECONDS = 60  # an identical entry by the same person on the same business inside this is the first one again
NOT_YOURS = "You can only change your own entries, within 24 hours of saving them."
NO_ENTRY = "That entry isn't there."


async def own_entry(db, activity_id: str, me: str, now: Optional[datetime] = None) -> BusinessActivity:
    """The entry, when the person asking logged it less than 24 hours ago and it isn't deleted. Anyone else, administrators included, is
    refused: the note says nobody else may change what an advisor recorded (D1 covers creating only)."""
    row = (await db.execute(select(BusinessActivity).where(BusinessActivity.id == activity_id))).scalars().first()
    if row is None or row.deleted_at is not None:
        raise TerritoryProblem(404, NO_ENTRY)
    now = now or datetime.utcnow()
    if not me or (row.by_id or "") != me or not row.at or row.at <= now - timedelta(hours=EDIT_HOURS):
        raise TerritoryProblem(403, NOT_YOURS)
    return row


def can_edit(r: BusinessActivity, me: str, now: Optional[datetime] = None) -> bool:
    now = now or datetime.utcnow()
    return bool(me) and (r.by_id or "") == me and r.deleted_at is None and bool(r.at) and r.at > now - timedelta(hours=EDIT_HOURS)


def _snapshot_of(r: BusinessActivity) -> Dict[str, Any]:
    return {"occurred_at": _iso(r.occurred_at), "spoke_to": r.spoke_to or "", "outcome": r.outcome or "", "note": r.note or "",
            "follow_up_due": r.follow_up_due.isoformat() if r.follow_up_due else "", "edited_at": _iso(r.edited_at)}


_UNSET = object()


async def edit_activity(db, activity_id: str, *, me: str, by_name: str, outcome: Any = _UNSET, spoke_to: Any = _UNSET, occurred_at: Any = _UNSET,
                        note: Any = _UNSET, follow_up: Any = _UNSET, now: Optional[datetime] = None) -> BusinessActivity:
    """Change your own entry within 24 hours. The old version is copied to business_activity_versions first. A changed outcome that blocks
    contact ("Asked not to be contacted", "Ceased trading", "Wrong number") takes effect as it would on a new entry; a flag stays (the call
    happened when it happened)."""
    from app.services import audit

    now = now or datetime.utcnow()
    row = await own_entry(db, activity_id, me, now)
    new_outcome = row.outcome or "" if outcome is _UNSET else str(outcome or "").strip()
    new_spoke = row.spoke_to or "" if spoke_to is _UNSET else str(spoke_to or "").strip()
    new_note = row.note or "" if note is _UNSET else str(note or "")
    check_entry(row.kind, new_outcome, new_spoke, new_note)
    new_when = when_of(row) if occurred_at is _UNSET or occurred_at in (None, "") else parse_when(occurred_at, now)
    if new_when < now - timedelta(days=BACKDATE_DAYS):
        raise TerritoryProblem(400, TOO_OLD)
    if follow_up is _UNSET or (row.follow_up_due and str(follow_up or "") == row.follow_up_due.isoformat()):
        new_due = row.follow_up_due
    else:
        new_due = follow_up_date(follow_up, now.date())
    db.add(BusinessActivityVersion(activity_id=row.id, old=_snapshot_of(row), replaced_at=now, by_id=me))
    changed_outcome = new_outcome != (row.outcome or "")
    row.outcome, row.spoke_to, row.note = new_outcome, new_spoke if row.kind in ("visit", "call") else "", CR.clean_wording(new_note, NOTE_MAX)
    row.occurred_at, row.edited_at = new_when, now
    if new_due != row.follow_up_due:
        row.follow_up_due, row.follow_up_done_at = new_due, None
    await audit.record(db, "activity.edited", target=row.business_id, detail={"activity": row.id, "outcome": new_outcome}, actor_id=me,
                       actor_name=by_name)
    if changed_outcome and new_outcome in ("do_not_contact", "ceased_trading", "wrong_number"):
        biz = (await db.execute(select(BusinessRecord).where(BusinessRecord.id == row.business_id))).scalars().first()
        if biz is not None:
            if new_outcome == "wrong_number":
                await block_wrong_number(db, biz, by_id=me, by_name=by_name)
            else:
                await mark_dnc(db, biz, reason=CR.DNC if new_outcome == "do_not_contact" else CEASED, by_id=me, by_name=by_name)
    await db.flush()
    if changed_outcome and row.kind != "note":
        recent = (await db.execute(select(BusinessActivity).where(BusinessActivity.business_id == row.business_id, BusinessActivity.deleted_at.is_(None))
                                   .order_by(func.coalesce(BusinessActivity.occurred_at, BusinessActivity.at).desc()))).scalars().all()
        await sync_stage(db, row.business_id, lead_status(recent)["code"], new_when)
    return row


async def delete_activity(db, activity_id: str, *, me: str, by_name: str, now: Optional[datetime] = None) -> BusinessActivity:
    """Your own entry, within 24 hours: hidden from lists and counts (deleted_at), never removed. A do-not-contact it caused stays: only an
    administrator lifts one."""
    from app.services import audit

    now = now or datetime.utcnow()
    row = await own_entry(db, activity_id, me, now)
    row.deleted_at = now
    await audit.record(db, "activity.deleted", target=row.business_id, detail={"activity": row.id, "kind": row.kind, "outcome": row.outcome or ""},
                       actor_id=me, actor_name=by_name)
    await db.flush()
    return row


# -- the advisor's own export (plan 17, C9) ------------------------------------------------------------------------------
CSV_COLUMNS = ["Date", "Business", "Company number", "Type", "Outcome", "Who they spoke to", "Note", "Follow-up", "Email permission"]
KIND_NAMES = {"visit": "Visit", "call": "Call", "letter": "Letter", "note": "Note", "email": "Email"}
EXPORT_DAYS = 90  # the period when none is given


def export_period(start: Any, end: Any, today: Optional[date] = None) -> Tuple[date, date]:
    today = today or datetime.utcnow().date()
    to = _iso_day(end) or today
    frm = _iso_day(start) or (to - timedelta(days=EXPORT_DAYS))
    if frm > to:
        raise TerritoryProblem(400, "The start date is after the end date.")
    return frm, to


async def activities_csv(db, me: str, start: Any = "", end: Any = "") -> str:
    """The person's own logged visits, calls, letters and notes in the period (deleted ones left out), oldest first. Only the register's name and
    company number, and what the advisor recorded: no Google value and no licence-restricted field. The email permission column says whether
    the business's newest email permission here is a grant (its address is the business's own data)."""
    import csv
    import io

    from app.services.fsb_import import csv_safe

    frm, to = export_period(start, end)
    when = func.coalesce(BusinessActivity.occurred_at, BusinessActivity.at)
    acts = (await db.execute(select(BusinessActivity).where(BusinessActivity.by_id == me, BusinessActivity.deleted_at.is_(None),
                                                            when >= datetime.combine(frm, datetime.min.time()),
                                                            when < datetime.combine(to + timedelta(days=1), datetime.min.time()))
                             .order_by(when))).scalars().all()
    ids = sorted({a.business_id for a in acts})
    names: Dict[str, Tuple[str, str]] = {}
    perms: Dict[str, List[Dict[str, Any]]] = {}
    for i in range(0, len(ids), CHUNK):
        part = ids[i:i + CHUNK]
        for bid, name, number in (await db.execute(select(BusinessRecord.id, BusinessRecord.name, BusinessRecord.registration_number)
                                                   .where(BusinessRecord.id.in_(part)))).all():
            names[bid] = (name or "", number or "")
        for r in (await db.execute(select(ContactPermission).where(ContactPermission.business_id.in_(part)))).scalars().all():
            perms.setdefault(r.business_id, []).append(permission_dict(r))
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(CSV_COLUMNS)
    for a in acts:
        name, number = names.get(a.business_id, ("", ""))
        email_ok = bool((CR.latest_permissions(perms.get(a.business_id, [])).get("email") or {}).get("granted"))
        w.writerow([csv_safe(v) for v in (when_of(a).strftime("%Y-%m-%d %H:%M"), name, number, KIND_NAMES.get(a.kind, a.kind),
                                          OUTCOMES[a.outcome][0] if a.outcome in OUTCOMES else "", SPOKE_TO.get(a.spoke_to or "", ""), a.note or "",
                                          a.follow_up_due.isoformat() if a.follow_up_due else "", "yes" if email_ok else "no")])
    return buf.getvalue()


async def saved_by_client_id(db, client_id: str) -> Optional[Dict[str, Any]]:
    if not client_id:
        return None
    row = (await db.execute(select(BusinessActivity).where(BusinessActivity.client_id == client_id))).scalars().first()
    return activity_dict(row) if row else None


FLAG_WORDS = {CR.ON_TPS: "This number is on TPS", CR.ON_CTPS: "This number is on CTPS", CR.DNC: "This business asked not to be contacted",
              CR.CHECK_TPS: "This number hasn't been checked against TPS/CTPS in the last 14 days",
              CR.NO_PHONE: "We hold no number for this business"}


def saved_message(saved: Optional[Dict[str, Any]]) -> str:
    """The plain line the advisor reads after saving: for a flagged call, why the administrator will see it (plan 17, C6)."""
    if not saved:
        return ""
    if saved.get("flag"):
        return f"Logged. {FLAG_WORDS.get(saved['flag'], 'This call was against the contact rules')}, so your administrator will see this call."
    return "Logged."


async def call_flag(db, biz: BusinessRecord) -> str:
    """"" when a call to this business is allowed now; otherwise the reason (TPS, CTPS, do not contact, no fresh check). Worked out before the
    entry's own outcome is applied. A business whose only number is Google's is not flagged: Google's number is only handed over to dial when
    the call is allowed, and it is never stored to check again."""
    f, o = await facts_for(db, biz)
    call = decide_one(f, o)["call"]
    if call["state"] in (CR.YES, CR.GOOGLE):
        return ""
    return call["reason"][:200]


async def block_wrong_number(db, biz: BusinessRecord, *, by_id: str, by_name: str) -> DoNotContact:
    """The number we hold goes on do-not-contact for calls only. When we hold none (the advisor dialled Google's live number, which is never
    stored), the business's calls are blocked instead, so the same wrong number isn't offered again."""
    from app.services import audit
    from app.services import connections as CONN

    f = facts_of(biz)
    if f["phone"]:
        entry = await CONN.add_block(db, phone=f["phone"], name=biz.name, reason=WRONG_NUMBER, source="territory", channels=["call"])
    else:
        import uuid

        entry = DoNotContact(id=f"dnc_{uuid.uuid4().hex[:12]}", name=biz.name, reason=WRONG_NUMBER, source="territory", channels=["call"],
                             business_id=biz.id)
        db.add(entry)
    await audit.record(db, "dnc.wrong_number", target=biz.id, detail={"business": biz.name}, actor_id=by_id, actor_name=by_name)
    await db.flush()
    return entry


async def mark_dnc(db, biz: BusinessRecord, *, reason: str, by_id: str, by_name: str) -> DoNotContact:
    """Put the whole business on the one do-not-contact list: every channel, its phone and email too, so calls and campaigns elsewhere skip it.
    The business stays in the territory, greyed out, so nobody contacts it again."""
    from app.services import audit
    from app.services import connections as CONN

    f = facts_of(biz)
    entry = await CONN.add_block(db, phone=f["phone"], email=f["email"], name=biz.name, reason=(reason or "Asked not to be contacted")[:200],
                                 source="territory", channels=["call", "email", "social", "visit", "post"])
    entry.business_id = biz.id
    await audit.record(db, "dnc.marked", target=biz.id, detail={"business": biz.name, "reason": (reason or "")[:200]}, actor_id=by_id, actor_name=by_name)
    await db.flush()
    return entry


async def facts_for(db, biz: BusinessRecord) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    f = facts_of(biz)
    return f, (await overlays(db, [f]))[f["id"]]
