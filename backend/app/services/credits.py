"""Credits: one wallet per plugin (Voice, Lead generation, Email outreach, Post scheduler).

- Credits arrive in batches (CreditGrant): plan renewals (expire at the next renewal),
  top-ups (never expire: they outlast the plan month and are spent after it) and staff grants
  (optional expiry).
- Usage takes from the batch closest to expiry first, so as little as possible is lost.
- Each wallet warns its admins once at 20% left and stops only its own plugin at zero
  (when the organisation's credits are enforced).
- AI work is held before it starts (hold), at the price of that moment, and charged when it
  succeeds (confirm) or given back when it fails or times out (release). A hold that would take
  a wallet below zero by even one credit is refused, so work stops before it overspends. A held
  credit is not spendable twice: the balance shown is what is left after holds.
- Never fail closed: if the credit check itself errors, the work runs anyway and is charged
  when it finishes; a charge that cannot be written is kept and charged with the next run.
- A call holds the voice minutes left (reserve_call) and Telnyx ends it when they run out, with
  a wrap-up line a minute before; no grace, so a call never runs past what was paid for. Before
  a call whose minutes left are below the company's average call, the user is warned and may
  accept the shorter call. At zero, call lists pause and the numbers stop taking calls
  (voice_access) until a top-up.
- Phone numbers bought through us cost their rate-card price every calendar month (0: free).
- Usage is settled in the background from what actually happened (finished calls, AI posts,
  WhatsApp messages), so billing can never slow down or break a call.
- The original organisation is tracking-only unless enforcement is switched on, so nothing
  that works today stops working. Self-signup organisations start enforced with starter credits.
"""
from __future__ import annotations

import logging
import math
import os
import re
import uuid
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import func, or_
from sqlalchemy.future import select

from app.core.tenancy import actor_scope, current_actor

logger = logging.getLogger("credits")


def C(value: Any) -> Any:
    """Credits as stored and shown: rounded to hundredths (0.01 credit). Half credits and the like are kept exactly, never rounded up to a
    whole credit; a whole amount comes back as a whole number, so 3 shows as 3 and not 3.0."""
    try:
        r = round(float(value or 0), 2)
    except (TypeError, ValueError):
        return 0
    return int(r) if r == int(r) else r

WALLETS: Dict[str, str] = {
    "voice": "Voice",
    "leadgen": "Leads",
    "scheduler": "Social",
}

# Rate card: credits per unit, and which wallet pays. charged=False: priced but not billed yet.
# A Voice credit is a minute of calls, so calling plans read in minutes (60 credits = 1 hour).
DEFAULT_RATES: Dict[str, Dict[str, Any]] = {
    "voice_minute": {"label": "Voice call minute", "unit": "minute", "credits": 1, "wallet": "voice", "charged": True},
    # A minute on an AI engine or voice that costs us several times more (see voice_minute_item): OpenAI Realtime, Vapi, Retell, ElevenLabs.
    "voice_minute_premium": {"label": "Voice call minute, premium AI", "unit": "minute", "credits": 2, "wallet": "voice", "charged": True},
    "whatsapp_message": {"label": "WhatsApp message sent", "unit": "message", "credits": 1, "wallet": "voice", "charged": True},
    # A written transcript and summary of a call a person made from the browser: recording + speech-to-text + summary.
    "call_transcript": {"label": "Call transcript", "unit": "minute of call", "credits": 1, "wallet": "voice", "charged": True},
    "ai_post": {"label": "AI-written social post", "unit": "post", "credits": 2, "wallet": "scheduler", "charged": True},
    "ai_image": {"label": "AI image redraw", "unit": "image", "credits": 1, "wallet": "scheduler", "charged": True},
    # A video clip costs the platform far more than a picture (roughly 0.3 to 3 USD), so it is priced on its own.
    "ai_video": {"label": "AI video clip", "unit": "clip", "credits": 20, "wallet": "scheduler", "charged": True},
    "lead_lookup": {"label": "Lead researched", "unit": "lead", "credits": 5, "wallet": "leadgen", "charged": True},
    # Research that found a summary, talking points or offices but filled no missing phone, website, email or contact.
    "lead_summary": {"label": "Company summary (research)", "unit": "lead", "credits": 2, "wallet": "leadgen", "charged": True},
    # A person's work email found by the email-finder chain, charged only when a verified one is found. Same price as a lead researched.
    "lead_email": {"label": "Email found", "unit": "email", "credits": 5, "wallet": "leadgen", "charged": True},
    # A person's direct or mobile number from the licensed business data, charged only when one arrives.
    "lead_phone": {"label": "Mobile number found", "unit": "number", "credits": 15, "wallet": "leadgen", "charged": True},
    # Same price as a web lookup on purpose: a found field costs 5 whichever step found it, so the client's price never depends on
    # which provider answered. The deep search costs us more per call than the web lookup, so a lower price lost money.
    "google_deep_search": {"label": "Deep web search", "unit": "search", "credits": 5, "wallet": "leadgen", "charged": True},
    # The live Google block on a company: one Place Details call, charged once per company per 24 hours and only when Google answers.
    "google_view": {"label": "Google details view", "unit": "view", "credits": 1, "wallet": "leadgen", "charged": True},
    # A LinkedIn, Facebook, X or Instagram page: one web search limited to that site, so it is priced below a website, phone or email.
    "lead_social": {"label": "Social page found", "unit": "page", "credits": 2, "wallet": "leadgen", "charged": True},
    # One search asked of the AI assistant in Leads: charged when it lists companies, once a day for the same search. A question that runs
    # no search, or asks about the search already on screen, is free.
    "ai_search": {"label": "AI assistant search", "unit": "search", "credits": 1, "wallet": "leadgen", "charged": True},
    # What an AI search, an AI-written post or an AI image costs when the organisation's own AI model answers (services/own_ai.py): the
    # organisation pays its provider for the model, so only this small fee is taken instead of the item's usual price (see rates()).
    "ai_own_model": {"label": "AI on your own model (search, post or image)", "unit": "use", "credits": 0.3, "wallet": "leadgen", "charged": True},
    "email_send": {"label": "Email sent", "unit": "email", "credits": 1, "wallet": "leadgen", "charged": True},
    # Company checks (Saved Accounts > Check companies). Starting prices, editable in the rate card.
    # Checks against our own records are free, so they have no item. A half credit is allowed: a run
    # adds up what it used and rounds the total up once (see charge()).
    "check_registry": {"label": "Registry check", "unit": "company", "credits": 1, "wallet": "leadgen", "charged": True},
    "check_email": {"label": "Contact email check", "unit": "company", "credits": 5, "wallet": "leadgen", "charged": True},
    # Telnyx charges us about $1 (79p) a month per number. 15 credits keeps at least a 60% margin on every plan (13.3p to 20p a credit);
    # it was 1 credit (13p to 20p), below cost on every number.
    "phone_number_month": {"label": "Phone number, per month", "unit": "number a month", "credits": 15, "wallet": "voice", "charged": True},
    "number_setup": {"label": "Number setup", "unit": "number", "credits": 5, "wallet": "voice", "charged": True},
    # Checking imported phone numbers: 1 credit per 5 numbers that get a real answer.
    "number_check": {"label": "Number check", "unit": "5 numbers", "credits": 1, "wallet": "voice", "charged": True},
    "lead_email_write": {"label": "Personalised email lines (Leads)", "unit": "5 lines", "credits": 1, "wallet": "leadgen", "charged": True},
    "lead_phone_check": {"label": "Phone check (Leads)", "unit": "5 numbers", "credits": 1, "wallet": "leadgen", "charged": True},
    # TPS/CTPS screening of phone numbers. A number with a result under 14 days old is not charged again.
    "tps_check": {"label": "TPS/CTPS check", "unit": "5 numbers", "credits": 2, "wallet": "voice", "charged": True},
    "lead_tps_check": {"label": "TPS/CTPS check (Leads)", "unit": "5 numbers", "credits": 2, "wallet": "leadgen", "charged": True},
}
RATES_KEY = "credit_rates"

# Sensible real-world starting points for "our cost per unit" (admin portal > Revenue), in minor
# currency units (cents/pence — the admin UI's own convention, matching paid_cents elsewhere), so
# margin doesn't start from a lying zero. Telnyx's own USD list prices, researched 2026-10: a real
# vendor cost, not a guess — only applied when the admin has the rate card set to USD, since
# converting to GBP/EUR would need an exchange rate that goes stale and could quietly mislead
# margin instead of just being blank. Items priced by whichever AI provider the organisation
# configured (ai_post, ai_image, email_send, and the AI side of lead_lookup) are left out on
# purpose — there's no one true market price for "an LLM call," so a made-up number there would
# be actively misleading. Staff can still override any of these; stored values always win.
DEFAULT_UNIT_COSTS_USD_CENTS: Dict[str, float] = {
    "phone_number_month": 100.0,   # Telnyx US local number rental ($1.00)
    "number_setup": 0.0,           # Telnyx charges no activation fee on standard local numbers
    "whatsapp_message": 2.5,       # Meta's own per-message fee ($0.025, US marketing-template
                                    # ceiling); Telnyx's BSP markup on top isn't published, check
                                    # your invoice
    "lead_lookup": 1.1,             # Telnyx Number Lookup ($0.003) + one Tavily search ($0.008
                                     # pay-as-you-go) that finds/enriches the lead; the LLM step
                                     # riding alongside it costs whatever provider the org
                                     # configured, left out above
    "number_check": 1.5,            # 5 Telnyx Number Lookups at $0.003 each
    "lead_phone_check": 1.5,        # the same lookups, charged to the Leads wallet
    "lead_phone": 20.0,             # one licensed mobile reveal (about 20 US cents; check the supplier's invoice)
    "tps_check": 2.7,               # 5 screening checks at about 0.4p (0.53 US cents) each; edit if the vendor price changes
    "lead_tps_check": 2.7,          # the same checks, charged to the Leads wallet
    "lead_email_write": 1.0,        # five short AI writing calls
    "google_deep_search": 3.5,      # Google Places Text Search + Place Details, combined ($0.035)
    "google_view": 3.5,             # one Place Details call with the contact and atmosphere fields (about $0.035)
    "lead_social": 0.8,           # one Tavily search limited to the network ($0.008)
}


def default_voice_minute_cost_usd_cents() -> float:
    """Telnyx's own real cost for a call minute, in US cents: the managed Voice AI Assistant's
    all-in rate (STT+LLM+TTS) if that's switched on, else the raw Call Control + SIP carrier leg."""
    from app.services import voice_assistants as VA

    return 5.6 if VA.enabled() else 0.9
SETTLE_LOOKBACK = timedelta(days=3)
STARTER_DAYS = 30  # a free trial, when STARTER_CREDITS is set
LOW_SHARE = 0.20
MAX_CALL_SECS = 14400  # Telnyx's own longest call
WRAP_UP_SECS = 60  # the call is told to wrap up this long before its minutes run out
DEFAULT_CALL_MIN = 3  # average call length assumed before a company has any calls
CALL_HOLD = "callhold:"
HOLD_TTL = timedelta(hours=6)  # holds left by work that never finished are given back


def starter_credits() -> int:
    try:
        val = os.getenv("STARTER_CREDITS")
        return int(val) if val is not None else 0
    except ValueError:
        return 0


def wallet_of(item: str) -> str:
    return DEFAULT_RATES.get(item, {}).get("wallet", "voice")


def _org() -> str:
    from app.core.tenancy import current_org

    return current_org()


def _settings_id(org_id: Optional[str] = None) -> str:
    return f"credits:{org_id or _org()}"


# ── Settings and rate card (app_settings documents) ─────────────────────────
async def _get_doc(db, key: str) -> dict:
    from app.models.models import AppSetting

    row = (await db.execute(select(AppSetting).where(AppSetting.id == key))).scalars().first()
    return dict(row.data or {}) if row else {}


async def _put_doc(db, key: str, data: dict) -> None:
    from app.models.models import AppSetting

    row = (await db.execute(select(AppSetting).where(AppSetting.id == key))).scalars().first()
    if row:
        row.data = data
        row.updated_at = datetime.utcnow()
    else:
        db.add(AppSetting(id=key, data=data))
    await db.flush()  # sessions may not autoflush: the next read must see this


async def _price_rows(db, at: Optional[datetime] = None) -> Dict[str, Any]:
    """The price_list row in force at `at` for each item (newest effective_from, then highest version). The table is platform-wide."""
    from app.models.models import PriceList

    at = at or datetime.utcnow()
    rows = (await db.execute(select(PriceList).where(PriceList.effective_from <= at)
                             .order_by(PriceList.item, PriceList.effective_from.desc(), PriceList.version.desc()))).scalars().all()
    out: Dict[str, Any] = {}
    for r in rows:
        out.setdefault(r.item, r)
    return out


async def rates(db, at: Optional[datetime] = None) -> Dict[str, Dict[str, Any]]:
    """The price list as it stands at `at` (now): credits per unit, with the version that set each price. An item with no row yet is at its standard price."""
    out = {k: dict(v) for k, v in DEFAULT_RATES.items()}
    for k, v in out.items():
        v["standard"] = v["credits"]  # what it costs until staff change it
        v["version"] = None
    for k, row in (await _price_rows(db, at)).items():
        if k in out and row.credits is not None and row.credits >= 0:
            out[k]["credits"] = _price(row.credits)
            out[k]["version"] = row.version
    if at is None and await using_own_model():
        # Today's prices for this request: the items its own model does cost the own-model fee. Every charge, hold and price shown reads this
        # one list, so they always agree. A price list asked for a past date (`at`) is left as it was.
        fee = out[OWN_MODEL_ITEM]["credits"]
        for k in OWN_MODEL_ITEMS:
            if out[k]["credits"] > fee:
                out[k].update(built_in=out[k]["credits"], credits=fee, own_model=True)
    return out


OWN_MODEL_ITEM = "ai_own_model"
OWN_MODEL_ITEMS = ("ai_search", "ai_post", "ai_image")  # what the organisation's own AI model is charged the small fee for


async def using_own_model() -> bool:
    """This request's AI is answered by one of the organisation's own models (the person's pick, else the organisation's default)."""
    try:
        from app.services import own_ai

        return bool(await own_ai.load())
    except Exception as err:
        logger.warning("own-model price not applied: %s", type(err).__name__)
        return False


def _price(v: Any) -> Any:
    """A price in credits, to hundredths like the ledger (so 0.3 stays 0.3); whole numbers stay whole."""
    return C(v)


async def set_rates(db, patch: Dict[str, Any], by: str = "") -> Dict[str, Dict[str, Any]]:
    """A new price is a new price_list row (next version, in force from now); the old row stays, so earlier ledger lines still point at the price
    they were charged at. A price that is already the current one adds nothing."""
    from app.models.models import PriceList

    now = datetime.utcnow()
    current = await _price_rows(db, now)
    for k, v in (patch or {}).items():
        if k not in DEFAULT_RATES:
            continue
        price = max(0, _price(v))
        row = current.get(k)
        if row is not None and float(row.credits) == float(price):
            continue
        card = DEFAULT_RATES[k]
        top = (await db.execute(select(func.coalesce(func.max(PriceList.version), 0)).where(PriceList.item == k))).scalar() or 0
        db.add(PriceList(id=f"pr_{uuid.uuid4().hex[:14]}", item=k, version=int(top) + 1, credits=price, label=card["label"], unit=card["unit"],
                         wallet=card["wallet"], charged=bool(card.get("charged", True)), effective_from=now, by=by[:120]))
    await db.flush()
    return await rates(db)


async def org_settings(db, org_id: Optional[str] = None) -> dict:
    doc = await _get_doc(db, _settings_id(org_id))
    # Every company pays for what it uses: stop at zero unless staff switch it off for one.
    return {"enforce": bool(doc.get("enforce", True)), "debt": dict(doc.get("debt") or {}),
            "low_notified": dict(doc.get("low_notified") or {}) if isinstance(doc.get("low_notified"), dict) else {}}


async def _patch_doc(db, patch: dict, org_id: Optional[str] = None) -> dict:
    doc = await _get_doc(db, _settings_id(org_id))
    doc.update(patch)
    await _put_doc(db, _settings_id(org_id), doc)
    return doc


async def set_org_settings(db, patch: dict, org_id: Optional[str] = None) -> dict:
    clean = {}
    if "enforce" in patch:
        clean["enforce"] = bool(patch["enforce"])
    await _patch_doc(db, clean, org_id)
    return await org_settings(db, org_id)


async def _lock(db, org_id: Optional[str] = None) -> None:
    """Lock this organisation's credit document until the caller commits, so holds and charges
    for one organisation happen one at a time (two requests can never spend the same credit)."""
    from app.models.models import AppSetting

    key = _settings_id(org_id)
    q = select(AppSetting.id).where(AppSetting.id == key).with_for_update()
    if (await db.execute(q)).first() is None:
        db.add(AppSetting(id=key, data={}))
        await db.flush()
        await db.execute(q)


def _holds(doc: dict) -> Dict[str, dict]:
    h = doc.get("holds")
    return dict(h) if isinstance(h, dict) else {}


async def held(db, wallet: str) -> int:
    doc = await _get_doc(db, _settings_id())
    return C(sum(C(h.get("credits", 0)) for h in _holds(doc).values() if h.get("wallet") == wallet))


# ── Wallet balances ─────────────────────────────────────────────────────────
def _live(now: datetime):
    from app.models.models import CreditGrant

    return [CreditGrant.remaining > 0, or_(CreditGrant.expires_at.is_(None), CreditGrant.expires_at > now)]


async def _batches(db, wallet: str, now: Optional[datetime] = None) -> List[Any]:
    """Unexpired batches with credits left, closest to expiry first (never-expiring last)."""
    from app.models.models import CreditGrant

    now = now or datetime.utcnow()
    rows = (await db.execute(select(CreditGrant).where(CreditGrant.wallet == wallet, *_live(now)))).scalars().all()
    return sorted(rows, key=lambda g: (g.expires_at is None, g.expires_at or datetime.max, g.created_at or datetime.min))


async def wallet_balance(db, wallet: str, now: Optional[datetime] = None) -> int:
    """Credits left to spend: batches, less overdraw, less credits held by work in progress."""
    total = sum(g.remaining for g in await _batches(db, wallet, now))
    debt = C((await org_settings(db))["debt"].get(wallet, 0))
    return C(total - debt - await held(db, wallet))


async def balance(db, wallet: Optional[str] = None) -> int:
    """One wallet's balance, or all wallets together."""
    if wallet:
        return await wallet_balance(db, wallet)
    return sum([await wallet_balance(db, w) for w in WALLETS])


async def platform_liability_usd(days: int = 30) -> Dict[str, Optional[float]]:
    """What we still owe customers, in real $, per wallet -- every organisation's unspent
    credits, converted using the blended $-per-credit rate actually observed over the last
    `days` (real AiUsage/EnrichmentAttempt cost divided by real credits charged in that same
    window -- nothing hardcoded, it's whatever the real numbers say right now). None for a
    wallet with no priced usage yet: there's nothing true to convert with, and a made-up rate
    would be worse than admitting we don't know yet."""
    from sqlalchemy import text as _text

    from app.core.orgs import active_org_ids
    from app.core.tenancy import org_scope, system_scope
    from app.database import AsyncSessionLocal

    since = datetime.utcnow() - timedelta(days=days)
    with system_scope():
        async with AsyncSessionLocal() as sdb:
            used = dict((await sdb.execute(_text(
                "SELECT wallet, -sum(amount) FROM credit_ledger WHERE kind = 'usage' AND created_at >= :s GROUP BY 1"),
                {"s": since})).all())
            ai_cost = dict((await sdb.execute(_text(
                "SELECT plugin, sum(cost_usd) FROM ai_usage WHERE created_at >= :s GROUP BY 1"), {"s": since})).all())
            leadgen_cost = (await sdb.execute(_text(
                "SELECT sum(cost_usd) FROM enrichment_attempts WHERE created_at >= :s"), {"s": since})).scalar() or 0.0

    out: Dict[str, Optional[float]] = {}
    for wallet in WALLETS:
        credits_used = float(used.get(wallet, 0) or 0)
        real_cost = float(ai_cost.get(wallet, 0) or 0) + (float(leadgen_cost) if wallet == "leadgen" else 0.0)
        if credits_used <= 0 or real_cost <= 0:
            out[wallet] = None
            continue
        rate = real_cost / credits_used
        outstanding = 0
        for org_id in await active_org_ids():
            with org_scope(org_id):
                async with AsyncSessionLocal() as odb:
                    outstanding += max(0, await wallet_balance(odb, wallet))
        out[wallet] = round(outstanding * rate, 2)
    return out


async def wallets(db, now: Optional[datetime] = None) -> List[Dict[str, Any]]:
    now = now or datetime.utcnow()
    s = await org_settings(db)
    out = []
    for key, label in WALLETS.items():
        batches = await _batches(db, key, now)
        total = sum(g.remaining for g in batches)
        size = sum(g.amount for g in batches)
        on_hold = await held(db, key)
        bal = C(total - C(s["debt"].get(key, 0)) - on_hold)
        soon = [b for b in batches if b.expires_at]
        out.append({
            "key": key, "label": label, "balance": bal, "held": on_hold,
            "low": bool(s["enforce"] and size and bal <= size * LOW_SHARE),
            "empty": bool(s["enforce"] and bal <= 0),
            "nextExpiry": {"amount": soon[0].remaining, "at": soon[0].expires_at.isoformat()} if soon else None,
            "batches": [{"source": b.source, "remaining": b.remaining, "amount": b.amount,
                         "expiresAt": b.expires_at.isoformat() if b.expires_at else None} for b in batches],
        })
    return out


# ── Ledger ──────────────────────────────────────────────────────────────────
def _entry(kind: str, amount: int, wallet: str, item: str = "", quantity: float = 0, ref: Optional[str] = None,
           note: str = "", by: str = "", unit_price: Optional[float] = None, price_version: Optional[int] = None, idem_key: Optional[str] = None):
    from app.models.models import CreditEntry

    return CreditEntry(id=f"cr_{uuid.uuid4().hex[:14]}", kind=kind, wallet=wallet, item=item, quantity=quantity,
                       amount=C(amount), ref=ref, note=note[:300], by=by[:120], unit_price=unit_price, price_version=price_version,
                       idem_key=idem_key)


async def add_credits(db, wallet: str, amount: int, *, source: str = "grant", expires_at: Optional[datetime] = None,
                      note: str = "", by: str = "", ref: str = "", paid_cents: int = 0, paid_currency: str = "") -> int:
    """Add a batch of credits to a wallet. Pays off any overdraw first. Idempotent per ref.
    paid_*: what the customer paid for it (Stripe), for margin reports. Returns the wallet
    balance. Caller commits."""
    from app.models.models import CreditGrant

    if wallet not in WALLETS:
        raise ValueError("Unknown wallet.")
    if amount <= 0:
        raise ValueError("Amount must be above zero.")
    if ref and (await db.execute(select(CreditGrant).where(CreditGrant.ref == ref, CreditGrant.wallet == wallet))).scalars().first():
        return await wallet_balance(db, wallet)
    s = await org_settings(db)
    debt = C(s["debt"].get(wallet, 0))
    paid = C(min(debt, amount))
    if paid:
        s["debt"][wallet] = C(debt - paid)
    lows = s["low_notified"]
    lows.pop(wallet, None)
    await _patch_doc(db, {"debt": s["debt"], "low_notified": lows})
    db.add(CreditGrant(id=f"cg_{uuid.uuid4().hex[:14]}", wallet=wallet, source=source, amount=C(amount),
                       remaining=C(amount - paid), expires_at=expires_at, ref=ref, note=note[:200],
                       paid_cents=int(paid_cents or 0), paid_currency=(paid_currency or "").lower()))
    db.add(_entry("grant", amount, wallet, ref=ref or None, note=note or source, by=by))
    await db.flush()
    return await wallet_balance(db, wallet)


async def _take(db, wallet: str, cost: int, now: Optional[datetime] = None) -> None:
    """Take credits from the batches closest to expiry; anything missing becomes overdraw."""
    left = C(cost)
    for g in await _batches(db, wallet, now):
        if left <= 0:
            break
        used = C(min(g.remaining, left))
        g.remaining = C(g.remaining - used)
        left = C(left - used)
    if left > 0:
        s = await org_settings(db)
        s["debt"][wallet] = C(C(s["debt"].get(wallet, 0)) + left)
        await _patch_doc(db, {"debt": s["debt"]})


async def charge(db, item: str, quantity: float, ref: str, note: str = "", idem: Optional[str] = None) -> int:
    """Charge usage of a price-list item to its wallet. Returns credits charged (0 when `idem` was already charged). Caller commits.
    `idem` is the charge key: a retry with the same key writes nothing and takes nothing. Build it from what is being paid for, never from the
    time or a random number. A charge that tops up an earlier one (a longer call) includes the total after it: call:X:upto:12."""
    card = await rates(db)
    rate = card.get(item)
    if not rate or quantity <= 0:
        return 0
    cost = C(quantity * rate["credits"])  # exact: 4 numbers at 2 credits per 5 is 1.6, an email check at 2.5 is 2.5
    if cost <= 0:
        return 0
    return await _charge_cost(db, item, quantity, cost, ref, note, unit_price=rate["credits"], version=rate.get("version"), idem=idem)


async def _idem_seen(db, idem: str) -> bool:
    from app.models.models import CreditEntry

    return (await db.execute(select(CreditEntry.id).where(CreditEntry.idem_key == idem).limit(1))).first() is not None


async def _charge_cost(db, item: str, quantity: float, cost: int, ref: str, note: str = "", *, unit_price: Optional[float] = None,
                       version: Optional[int] = None, idem: Optional[str] = None) -> int:
    """Write the usage line, then take the credits. With a charge key the line goes in first, inside its own savepoint: a retry (or two at once)
    meets the unique index, gets 0 and has taken nothing from any batch."""
    from sqlalchemy.exc import IntegrityError

    wallet = wallet_of(item)
    if unit_price is None and quantity:
        unit_price = round(float(cost) / float(quantity), 4)
    entry = _entry("usage", -cost, wallet, item, quantity, ref, note, unit_price=unit_price, price_version=version, idem_key=idem or None)
    if idem:
        if await _idem_seen(db, idem):
            return 0
        try:
            async with db.begin_nested():
                db.add(entry)
                await db.flush()
        except IntegrityError:
            return 0
    else:
        db.add(entry)
    await _take(db, wallet, cost)
    await db.flush()
    return cost


async def charged_recently(db, ref: str, item: str, days: int = 90) -> bool:
    """True when this exact thing (a ref such as a company's website lookup) was already charged to this organisation in the last `days`."""
    from app.models.models import CreditEntry

    since = datetime.utcnow() - timedelta(days=days)
    return (await db.execute(select(CreditEntry.id).where(
        CreditEntry.kind == "usage", CreditEntry.ref == ref, CreditEntry.item == item, CreditEntry.created_at >= since).limit(1))).first() is not None


async def _already_charged(db, ref: str, item: str) -> bool:
    from app.models.models import CreditEntry

    return (await db.execute(select(CreditEntry.id).where(
        CreditEntry.kind == "usage", CreditEntry.ref == ref, CreditEntry.item == item).limit(1))).first() is not None


# ── Holds: price fixed when work starts, charged only if it succeeds ──────
# A part is one thing to charge: {"ref", "item", "quantity", "note"}. ref is unique per thing
# (e.g. "gen:<job>" for a written post, "genimg:<job>" for its image), so it is charged once.
def _month_start(now: Optional[datetime] = None) -> datetime:
    now = now or datetime.utcnow()
    return datetime(now.year, now.month, 1)


async def person_month_used(db, user_id: str, now: Optional[datetime] = None) -> int:
    """Credits one person has used so far this calendar month (UTC)."""
    from app.models.models import CreditEntry

    total = (await db.execute(select(func.coalesce(func.sum(CreditEntry.amount), 0)).where(
        CreditEntry.kind == "usage", CreditEntry.user_id == user_id, CreditEntry.created_at >= _month_start(now)))).scalar() or 0
    return -C(total)


async def person_day_used(db, user_id: str, now: Optional[datetime] = None) -> int:
    """Credits one person has used so far today (UTC)."""
    from app.models.models import CreditEntry

    now = now or datetime.utcnow()
    total = (await db.execute(select(func.coalesce(func.sum(CreditEntry.amount), 0)).where(
        CreditEntry.kind == "usage", CreditEntry.user_id == user_id, CreditEntry.created_at >= datetime(now.year, now.month, now.day)))).scalar() or 0
    return -C(total)


def daily_limit_reached(cap: int, used: int, held: int) -> str:
    return f"USR-03: Your daily limit of {cap} credits, set by your admin, is reached ({used + held} used or reserved today). It starts again tomorrow, or ask an admin to raise it."


def limit_reached(cap: int, used: int, held: int) -> str:
    return f"USR-02: Your monthly limit of {cap} credits, set by your admin, is reached ({used + held} used or reserved). Ask an admin to raise it."


async def cap_room(db, actor: str, holds: Dict[str, dict]) -> Optional[int]:
    """Credits left under this person's monthly limit (0 or more), or None when they have no limit."""
    from app.models.models import Operator

    if not actor or actor == "system":
        return None
    try:
        op = await db.get(Operator, actor)
        cap, day_cap = (getattr(op, "monthly_cap", None), getattr(op, "daily_cap", None)) if op else (None, None)
        if cap is None and day_cap is None:
            return None
        held = C(sum(C(h.get("credits", 0)) for h in holds.values() if h.get("actor") == actor))
        rooms = []
        if cap is not None:
            rooms.append(int(cap) - await person_month_used(db, actor) - held)
        if day_cap is not None:
            rooms.append(int(day_cap) - await person_day_used(db, actor) - held)
        return max(0, min(rooms))
    except Exception as err:
        logger.warning(f"[credits] limit room skipped: {err}")
        return None


async def _cap_check(db, actor: str, cost: int, holds: Dict[str, dict]) -> Tuple[bool, str]:
    """Whether this person may spend `cost` more credits this month under the limit their admin set. No limit, or no
    person (a job, an API key without an owner): allowed. Once a limit is known, a failed check refuses (never fails open)."""
    from app.models.models import Operator

    if not actor or actor == "system" or cost <= 0:
        return True, ""
    try:
        op = await db.get(Operator, actor)
        cap, day_cap = (getattr(op, "monthly_cap", None), getattr(op, "daily_cap", None)) if op else (None, None)
    except Exception as err:
        logger.warning(f"[credits] limit lookup skipped: {err}")
        return True, ""
    if cap is None and day_cap is None:
        return True, ""
    try:
        held = C(sum(C(h.get("credits", 0)) for h in holds.values() if h.get("actor") == actor))
        if cap is not None:
            used = await person_month_used(db, actor)
            if used + held + cost > int(cap):
                return False, limit_reached(int(cap), used, held)
        if day_cap is not None:
            day_used = await person_day_used(db, actor)
            if day_used + held + cost > int(day_cap):
                return False, daily_limit_reached(int(day_cap), day_used, held)
    except Exception as err:
        logger.warning(f"[credits] limit check failed, refusing: {err}")
        return False, "USR-02: Couldn't check your credit limit just now. Try again in a moment."
    return True, ""


async def hold(db, parts: List[Dict[str, Any]]) -> Tuple[bool, str]:
    """Hold credits for these parts, all or nothing, at today's prices. Parts already held stay
    held (safe to call again on a retry). Refused when the wallet would go below zero by even
    one credit and the organisation's credits are enforced. Never raises: if the check itself
    fails, work up to FAIL_ALLOWANCE_CREDITS may run and is charged when it is confirmed; more is refused. Caller commits."""
    try:
        await pay_owed(db)
        await _lock(db)
        s = await org_settings(db)
        doc = await _get_doc(db, _settings_id())
        holds = _holds(doc)
        card = await rates(db)
        new: Dict[str, dict] = {}
        need: Dict[str, int] = {}
        for p in parts:
            item, qty = p["item"], float(p.get("quantity", 1))
            if p["ref"] in holds or item not in card or qty <= 0:
                continue
            cost = C(qty * card[item]["credits"])
            if cost <= 0 or await _already_charged(db, p["ref"], item):
                continue
            wallet = card[item]["wallet"]
            new[p["ref"]] = {"item": item, "quantity": qty, "credits": cost, "wallet": wallet,
                             "unit": card[item]["credits"], "version": card[item].get("version"),  # the price it was held at is the one it is charged at
                             "note": str(p.get("note") or card[item]["label"])[:200], "at": datetime.utcnow().isoformat(),
                             "actor": current_actor()}  # who started it: the charge is stamped with them when the work finishes
            need[wallet] = need.get(wallet, 0) + cost
        if not new:
            return True, ""
        ok, why = await _cap_check(db, current_actor(), sum(need.values()), holds)
        if not ok:
            return False, why
        from app.services.plan_rules import cap_refusal

        refused = await cap_refusal([v["item"] for v in new.values()])  # the plan's fair-use cost cap
        if refused:
            return False, refused
        from app.services.social_rules import ai_refusal

        refused = await ai_refusal([v["item"] for v in new.values()])  # the company's rules on AI images and video
        if refused:
            return False, refused
        if s["enforce"]:
            for wallet, cost in need.items():
                if await wallet_balance(db, wallet) < cost:
                    return False, out_of_credits(wallet)
        holds.update(new)
        await _patch_doc(db, {"holds": holds})
        return True, ""
    except Exception as err:
        try:
            await db.rollback()
        except Exception:
            pass
        return _allowed_when_check_fails([(p.get("item", ""), float(p.get("quantity", 1) or 0)) for p in parts or []], "hold", err)


# When the credit check itself fails (database trouble), small work still runs and is charged when it finishes, so a blip never stops a
# call or a single lookup. Bigger work (a bulk run) is refused until the check works again, so a failure can't open the tap on paid work.
FAIL_ALLOWANCE_CREDITS = max(0, int(os.getenv("CREDIT_CHECK_FAIL_ALLOWANCE", "25") or 25))
CHECK_FAILED = "USR-07: Your credits couldn't be checked just now, so this larger job was not started. Try again in a minute."


def _estimate(items: List[Tuple[str, float]]) -> int:
    """Credits these items cost at the standard prices: what the failure rule can still tell when the rate card can't be read."""
    return C(sum(max(float(q or 0), 0) * float(DEFAULT_RATES.get(i, {}).get("credits", 0)) for i, q in items))


def _allowed_when_check_fails(items: List[Tuple[str, float]], what: str, err: Exception) -> Tuple[bool, str]:
    est = _estimate(items)
    if est <= FAIL_ALLOWANCE_CREDITS:
        logger.warning(f"[credits] {what} skipped, small work ({est} credits) runs and is charged when it finishes: {err}")
        return True, ""
    logger.warning(f"[credits] {what} failed for work of about {est} credits, refused until the check works: {err}")
    return False, CHECK_FAILED


def out_of_credits(wallet: str) -> str:
    return f"USR-01: Out of {WALLETS[wallet]} credits. Top up to carry on; nothing more is charged until you do."


async def confirm(db, ref: str, item: str, quantity: float = 1, note: str = "") -> int:
    """The held work succeeded: charge what was held (the price when it started). With no hold
    (the check failed earlier, or the hold expired) it is charged at today's price. Charged once
    per ref. Returns credits charged. Caller commits."""
    await _lock(db)
    doc = await _get_doc(db, _settings_id())
    holds = _holds(doc)
    h = holds.pop(ref, None)
    if h is not None:
        await _patch_doc(db, {"holds": holds})
    if await _already_charged(db, ref, item):
        return 0
    if h is not None:
        # A background job has no signed-in person: use the one who started the work.
        with actor_scope(h.get("actor") or current_actor()):
            return await _charge_cost(db, h["item"], h["quantity"], C(h["credits"]), ref, note or h.get("note", ""),
                                      unit_price=h.get("unit"), version=h.get("version"), idem=f"{ref}:{item}")
    return await charge(db, item, quantity, ref, note, idem=f"{ref}:{item}")


async def release(db, refs: List[str]) -> int:
    """The held work failed, timed out or was cancelled: give the held credits back. Returns the
    credits released. Never raises. Caller commits."""
    try:
        await _lock(db)
        doc = await _get_doc(db, _settings_id())
        holds = _holds(doc)
        freed = C(sum(C(holds.pop(r, {}).get("credits", 0)) for r in refs))
        if freed or any(r in _holds(doc) for r in refs):
            await _patch_doc(db, {"holds": holds})
        return freed
    except Exception as err:
        logger.warning(f"[credits] release skipped (expires on its own): {err}")
        return 0


async def drop_stale_holds(db, now: Optional[datetime] = None) -> int:
    """Give back holds left by work that never finished (e.g. a server restart mid-job)."""
    now = now or datetime.utcnow()
    doc = await _get_doc(db, _settings_id())
    holds = _holds(doc)
    stale = [r for r, h in holds.items() if datetime.fromisoformat(h.get("at") or now.isoformat()) < now - HOLD_TTL]
    for r in stale:
        holds.pop(r)
    if stale:
        await _patch_doc(db, {"holds": holds})
    return len(stale)


# Charges that could not be written (the database was briefly unavailable), per organisation.
# They are charged together with the organisation's next run; settle() also re-finds AI posts.
_OWED: Dict[str, List[Dict[str, Any]]] = {}


async def confirm_safely(db, ref: str, item: str, quantity: float = 1, note: str = "") -> None:
    """confirm() and commit; if that fails, keep the charge for the next run. Never raises."""
    try:
        await confirm(db, ref, item, quantity, note)
        await db.commit()
    except Exception as err:
        logger.warning(f"[credits] charge {ref} kept for the next run: {err}")
        try:
            await db.rollback()
        except Exception:
            pass
        _OWED.setdefault(_org(), []).append({"ref": ref, "item": item, "quantity": quantity, "note": note, "actor": current_actor()})


async def pay_owed(db) -> int:
    """Charge what earlier runs could not. Caller commits."""
    owed = _OWED.pop(_org(), [])
    total = 0
    for i, o in enumerate(owed):
        try:
            with actor_scope(o.get("actor") or ""):
                total += await confirm(db, o["ref"], o["item"], o["quantity"], o["note"])
        except Exception:
            _OWED.setdefault(_org(), []).extend(owed[i:])
            raise
    return total


async def remove_credits(db, wallet: str, amount: int, note: str = "", by: str = "") -> int:
    await _take(db, wallet, amount)
    db.add(_entry("adjust", -amount, wallet, note=note, by=by))
    await db.flush()
    return await wallet_balance(db, wallet)


async def expire(db, now: Optional[datetime] = None) -> int:
    """Record and zero batches that have expired. Returns credits expired. Caller commits."""
    from app.models.models import CreditGrant

    now = now or datetime.utcnow()
    rows = (await db.execute(select(CreditGrant).where(
        CreditGrant.remaining > 0, CreditGrant.expires_at.is_not(None), CreditGrant.expires_at <= now))).scalars().all()
    total = 0.0
    for g in rows:
        db.add(_entry("expire", -g.remaining, g.wallet, ref=g.id, note=f"{g.source.title()} credits expired"))
        total = C(total + g.remaining)
        g.remaining = 0
    if rows:
        await db.flush()
    return total


async def expire_plan_batches(db, wallet: str) -> None:
    """A renewal replaces last period's plan credits (unused plan credits do not roll over)."""
    from app.models.models import CreditGrant

    rows = (await db.execute(select(CreditGrant).where(
        CreditGrant.wallet == wallet, CreditGrant.source == "plan", CreditGrant.remaining > 0))).scalars().all()
    for g in rows:
        db.add(_entry("expire", -g.remaining, wallet, ref=g.id, note="Plan credits replaced at renewal"))
        g.remaining = 0
    if rows:
        await db.flush()


async def can_start(db, item: str, quantity: float = 1, extra: Optional[List[Tuple[str, float]]] = None) -> Tuple[bool, str]:
    """Whether the organisation can afford quantity units of item now (plus extra items that
    come with it, e.g. a post's image). Never raises; if the check itself fails, see FAIL_ALLOWANCE_CREDITS."""
    try:
        card = await rates(db)
        need: Dict[str, int] = {}
        for it, qty in [(item, quantity), *(extra or [])]:
            rate = card.get(it, {})
            wallet = rate.get("wallet", "voice")
            need[wallet] = C(need.get(wallet, 0) + qty * rate.get("credits", 0))
        ok, why = await _cap_check(db, current_actor(), sum(need.values()), _holds(await _get_doc(db, _settings_id())))
        if not ok:
            return False, why
        from app.services.plan_rules import cap_refusal

        refused = await cap_refusal([it for it, _q in [(item, quantity), *(extra or [])]])  # the plan's fair-use cost cap
        if refused:
            return False, refused
        from app.services.social_rules import ai_refusal

        refused = await ai_refusal([it for it, _q in [(item, quantity), *(extra or [])]])  # the company's rules on AI images and video
        if refused:
            return False, refused
        if item == "email_send":
            from app.services.plan_rules import emails_refusal

            refused = await emails_refusal(db, quantity)  # the plan's e-mails a day
            if refused:
                return False, refused
        if not (await org_settings(db))["enforce"]:
            return True, ""
        for wallet, cost in need.items():
            if cost > 0 and await wallet_balance(db, wallet) < cost:
                return False, out_of_credits(wallet)
        return True, ""
    except Exception as err:
        return _allowed_when_check_fails([(item, quantity), *(extra or [])], "check", err)


async def average_call_minutes(db, days: int = 30) -> float:
    """The company's average answered voice call over the last days, in minutes (rounded up per
    call, as charged); DEFAULT_CALL_MIN before it has any."""
    from app.models.models import CallLog

    since = datetime.utcnow() - timedelta(days=days)
    rows = (await db.execute(select(CallLog.duration).where(CallLog.channel == "voice", CallLog.created_at >= since)
                             .order_by(CallLog.created_at.desc()).limit(500))).scalars().all()
    mins = [m for m in (minutes_of(d) for d in rows) if m > 0]
    return round(sum(mins) / len(mins), 1) if mins else float(DEFAULT_CALL_MIN)


PREMIUM_ENGINES = ("openai", "vapi", "retell")  # realtime models and hosted voice platforms: several times Telnyx's own AI per minute
PREMIUM_VOICES = ("elevenlabs",)


def voice_minute_item(stack: Optional[Dict[str, Any]] = None, mission: str = "") -> str:
    """The rate-card item one minute of a call costs: "voice_minute_premium" when the AI runs on a premium engine or voice
    (PREMIUM_ENGINES, PREMIUM_VOICES, read from the active voice stack), else "voice_minute". A person calling from the browser
    (mission "human") and Telnyx's own AI assistant are always the standard minute."""
    m = (mission or "").strip().lower()
    if m == "human" or "telnyx ai assistant" in m:
        return "voice_minute"
    try:
        if stack is None:
            from app.services.voice_plugin_plan import get_active_stack

            stack = get_active_stack()
        engine = str(stack.get("engine") or "").strip().lower()
        voice = " ".join(str(stack.get(k) or "") for k in ("tts", "tts_model", "tts_provider")).lower()
    except Exception:
        return "voice_minute"
    return "voice_minute_premium" if engine in PREMIUM_ENGINES or any(v in voice for v in PREMIUM_VOICES) else "voice_minute"


async def minutes_left(db, item: str = "voice_minute") -> Optional[int]:
    """Whole voice minutes the organisation can still pay for at this minute's price (after what live calls hold).
    None when its credits are not enforced or minutes are free."""
    if not (await org_settings(db))["enforce"]:
        return None
    card = await rates(db)
    per_minute = card.get(item, card["voice_minute"])["credits"]
    if per_minute <= 0:
        return None
    return max(await wallet_balance(db, "voice"), 0) // per_minute


async def short_call_warning(db, calls: int = 1) -> Optional[Dict[str, Any]]:
    """A warning to show before calling when the minutes left are below the company's average
    call (times the number of calls on a list); None when there is enough. Never raises."""
    try:
        left = await minutes_left(db)
        if left is None:
            return None
        avg = await average_call_minutes(db)
        if left >= avg * max(calls, 1):
            return None
        if calls > 1:
            msg = (f"{left} call minutes left; your calls average {avg:g} minutes, so this list will pause when the "
                   f"minutes run out (about {int(left // avg) if avg else 0} of {calls} calls). Each call ends when its minutes run out.")
        else:
            msg = (f"Only {left} call minute{'s' if left != 1 else ''} left; your calls average {avg:g} minutes. "
                   f"This call will end after {left} minute{'s' if left != 1 else ''}, with a wrap-up a minute before.")
        return {"code": "LOW_MINUTES", "message": msg + " Top up for longer calls, or call anyway.",
                "minutesLeft": left, "averageMinutes": avg}
    except Exception as err:
        logger.warning(f"[credits] short-call check skipped: {err}")
        return None


async def reserve_call(db, call_id: str, item: Optional[str] = None) -> Tuple[bool, str, Optional[int]]:
    """Hold the voice minutes left for this call: (allowed, why not, longest it may last in
    seconds, or None for no cap). The hold keeps other calls from spending the same minutes and
    is charged by what the call really used when it ends (charge_finished_call). Never raises:
    if the check fails the call goes ahead uncapped and is charged when it ends. Caller commits.
    item is the minute's rate-card item; left out, it follows the active voice stack (voice_minute_item). The hold keeps it, so the
    call is charged at the price it started on."""
    item = item or voice_minute_item()
    try:
        left = await minutes_left(db, item)
        if left is None:
            return True, "", None
        if left < 1:
            return False, out_of_credits("voice"), None
        minutes = min(left, MAX_CALL_SECS // 60)
        room = await cap_room(db, current_actor(), _holds(await _get_doc(db, _settings_id())))
        if room is not None:  # a person with a monthly limit may only reserve what is left of it
            per_min = max(1, int(math.ceil((await rates(db)).get(item, {}).get("credits", 1))))
            minutes = min(minutes, room // per_min)
            if minutes < 1:
                return False, "USR-02: Your monthly credit limit, set by your admin, leaves no room for another call. Ask an admin to raise it.", None
        ok, why = await hold(db, [{"ref": f"{CALL_HOLD}{call_id}", "item": item, "quantity": minutes,
                                   "note": "Call in progress"}])
        if not ok:
            return False, why, None
        return True, "", minutes * 60
    except Exception as err:
        logger.warning(f"[credits] call reserve skipped: {err}")
        return True, "", None


async def charge_finished_call(db, call_id: str, duration: str, label: str = "") -> None:
    """A call ended: charge the minutes it used and give back the rest of its hold, so the next
    call sees the real balance straight away. Never raises; settle() charges anything missed."""
    from app.services.call_log_writer import log_id_for_call

    try:
        ref = f"call:{log_id_for_call(call_id)}"
        used = minutes_of(duration) - (await _charged(db, [ref])).get(ref, 0)
        held = _holds(await _get_doc(db, _settings_id())).get(f"{CALL_HOLD}{call_id}", {})
        who = held.get("actor") or current_actor()
        if used > 0:
            with actor_scope(who):  # the call ended on its own: charge it to the person who started it, at the price it started on
                await charge(db, held.get("item") or "voice_minute", used, ref, f"Call with {label}" if label else "Call",
                             idem=f"{ref}:upto:{minutes_of(duration)}")
        await release(db, [f"{CALL_HOLD}{call_id}"])
        await db.commit()
    except Exception as err:
        logger.warning(f"[credits] call {call_id} charged on the next settle: {err}")
        try:
            await db.rollback()
        except Exception:
            pass


async def _release_ended_call_holds(db) -> None:
    """Holds of calls that have ended (their minutes are charged from the call log)."""
    from app.models.models import LiveCall

    refs = [r for r in _holds(await _get_doc(db, _settings_id())) if r.startswith(CALL_HOLD)]
    if not refs:
        return
    ids = [r[len(CALL_HOLD):] for r in refs]
    live = {c.id: c.ended for c in (await db.execute(select(LiveCall).where(LiveCall.id.in_(ids)))).scalars().all()}
    done = [f"{CALL_HOLD}{i}" for i in ids if live.get(i, True)]
    if done:
        await release(db, done)


# ── Settling usage from what happened ───────────────────────────────────────
_MMSS = re.compile(r"^\s*(\d+):(\d{1,2})")
_MIN = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*min")


def minutes_of(duration: str) -> int:
    """Billable whole minutes from a call log duration ("03:25", "03:25 min", "4 min"); rounds up."""
    d = str(duration or "")
    m = _MMSS.match(d)
    if m:
        secs = int(m.group(1)) * 60 + int(m.group(2))
        return math.ceil(secs / 60) if secs > 0 else 0
    m = _MIN.match(d)
    if m:
        return math.ceil(float(m.group(1)))
    return 0


async def _charged(db, refs: List[str]) -> Dict[str, float]:
    from app.models.models import CreditEntry

    if not refs:
        return {}
    rows = (await db.execute(
        select(CreditEntry.ref, func.sum(CreditEntry.quantity))
        .where(CreditEntry.kind == "usage", CreditEntry.ref.in_(refs)).group_by(CreditEntry.ref)
    )).all()
    return {r: float(q or 0) for r, q in rows}


async def settle(db, now: Optional[datetime] = None) -> int:
    """Expire old batches and charge usage not yet charged in the current organisation.
    Returns credits charged. Safe to run repeatedly: each thing is charged once (a longer call
    later charges only the difference)."""
    from app.models.models import CallLog, SocialGenJob, WhatsappMessage

    now = now or datetime.utcnow()
    await expire(db, now)
    await drop_stale_holds(db, now)
    # Usage from before credits were switched on for this organisation is never charged.
    doc = await _get_doc(db, _settings_id())
    if not doc.get("tracking_since"):
        await _patch_doc(db, {"tracking_since": now.isoformat()})
        await db.commit()
        return 0
    since = max(now - SETTLE_LOOKBACK, datetime.fromisoformat(doc["tracking_since"]))
    total = await pay_owed(db)

    logs = (await db.execute(select(CallLog).where(CallLog.created_at >= since, CallLog.channel == "voice"))).scalars().all()
    done = await _charged(db, [f"call:{c.id}" for c in logs])
    for c in logs:
        extra = minutes_of(c.duration) - done.get(f"call:{c.id}", 0)
        if extra > 0:
            total += await charge(db, voice_minute_item(mission=c.mission or ""), extra, f"call:{c.id}", f"Call with {c.listed_as}",
                                  idem=f"call:{c.id}:upto:{minutes_of(c.duration)}")
    await _release_ended_call_holds(db)

    # Finished AI posts whose charge was never written (normally charged the moment they finish).
    # One written post (shared by the channels it was written for) and its image.
    jobs = (await db.execute(select(SocialGenJob).where(
        SocialGenJob.updated_at >= since, SocialGenJob.state == "done", SocialGenJob.error.is_(None)))).scalars().all()
    for j in jobs:
        if (j.options or {}).get("billing") != 2:
            continue  # queued before holds existed: charged the old way, already settled
        for ref, item, note in ((f"gen:{j.id}", "ai_post", "AI-written post"), (f"genimg:{j.id}", "ai_image", "AI image")):
            if item == "ai_image" and j.skip_image:
                continue
            if not await _already_charged(db, ref, item):
                total += await confirm(db, ref, item, 1, note)

    msgs = (await db.execute(select(WhatsappMessage).where(
        WhatsappMessage.created_at >= since, WhatsappMessage.direction == "outbound",
        WhatsappMessage.status.in_(["sent", "delivered", "read"])))).scalars().all()
    done = await _charged(db, [f"wa:{m.id}" for m in msgs])
    for m in msgs:
        if not done.get(f"wa:{m.id}"):
            total += await charge(db, "whatsapp_message", 1, f"wa:{m.id}", "WhatsApp message", idem=f"wa:{m.id}")

    total += await settle_number_rent(db, now)

    if total:
        await _warn_low(db)
    await db.commit()
    from app.services import voice_access

    await voice_access.sync(db)  # at zero minutes the numbers stop taking calls; back on after a top-up
    return total


# ── Number rent ─────────────────────────────────────────────────────────────
# A number's rent for a calendar month is paid from the credits in the Voice wallet. Next month's
# rent is taken in the last RENT_WINDOW_DAYS days of this month, as soon as the balance covers it
# (so a top-up pays it within minutes). If it still can't be paid, admins are emailed 7, 5, 3 and
# 1 days before the month closes; the number keeps working until then. A number whose rent for the
# new month is still unpaid when the month turns is released.
RENT_WINDOW_DAYS = 10
RENT_REMINDER_DAYS = (7, 5, 3, 1)


def month_close(now: datetime) -> datetime:
    return datetime(now.year + (now.month == 12), now.month % 12 + 1, 1)


def days_until_close(now: datetime) -> int:
    return max(0, int(math.ceil((month_close(now) - now).total_seconds() / 86400)))


def rent_reminder_due(days_left: int, sent: List[int]) -> Optional[int]:
    """The reminder to send now (the nearest day mark that has been reached and not yet sent)."""
    reached = [d for d in RENT_REMINDER_DAYS if days_left <= d and d not in (sent or [])]
    return min(reached) if reached else None


async def settle_number_rent(db, now: datetime) -> int:
    """Pay rent for numbers bought through us, warn before a month closes, release unpaid ones.
    Returns credits charged. Caller commits."""
    from app.models.models import OrgPhoneNumber

    numbers = (await db.execute(select(OrgPhoneNumber).where(
        OrgPhoneNumber.status == "active", OrgPhoneNumber.provider == "telnyx", OrgPhoneNumber.provider_ref != ""))).scalars().all()
    if not numbers:
        return 0
    rate = (await rates(db)).get("phone_number_month")
    per = C(rate["credits"]) if rate else 0
    if per <= 0:
        return 0
    wallet = wallet_of("phone_number_month")
    enforce = (await org_settings(db))["enforce"]
    cur = now.strftime("%Y-%m")
    nxt_dt = month_close(now)
    nxt = nxt_dt.strftime("%Y-%m")
    total = 0

    async def pay(n, month: str, label: str) -> bool:
        nonlocal total
        if enforce and await wallet_balance(db, wallet) < per:
            return False
        total += await _charge_cost(db, "phone_number_month", 1, per, f"num:{n.id}:{month}", f"Number {n.e164}, {label}", unit_price=per,
                                    version=(await rates(db)).get("phone_number_month", {}).get("version"), idem=f"num:{n.id}:{month}")
        return True

    # This month: anything still unpaid is paid if the balance allows, otherwise the number closes.
    paid = await _charged(db, [f"num:{n.id}:{cur}" for n in numbers])
    closing = []
    for n in numbers:
        if not paid.get(f"num:{n.id}:{cur}") and not await pay(n, cur, f"{now:%B %Y}"):
            closing.append(n)
    if closing:
        from app.api.telnyx_numbers import _release_number
        from app.core.notify import notify

        gone = []
        for n in closing:
            try:
                await _release_number(db, n)
                gone.append(n.e164)
            except Exception as rel_err:
                logger.warning(f"[settle] could not release {n.e164} for unpaid rental: {rel_err}")
        if gone:
            await notify("numbers", "Numbers closed: rental not paid",
                         [f"These numbers were closed because this month's rental ({per} credits each) could not be paid "
                          f"from your Voice credits: <b>{', '.join(gone)}</b>.",
                          "A closed number goes back to the pool and may not be available again; you can buy a new one after topping up."])
    live = [n for n in numbers if n not in closing]

    # Next month: reserve it from this month's balance once the last days begin.
    days_left = days_until_close(now)
    doc = await _get_doc(db, _settings_id())
    notified = dict(doc.get("rent_notified") or {})
    if live and days_left <= RENT_WINDOW_DAYS:
        paid_next = await _charged(db, [f"num:{n.id}:{nxt}" for n in live])
        short = []
        for n in live:
            if not paid_next.get(f"num:{n.id}:{nxt}") and not await pay(n, nxt, f"{nxt_dt:%B %Y}"):
                short.append(n)
        if short:
            due = rent_reminder_due(days_left, notified.get(nxt) or [])
            if due is not None:
                from app.core.notify import notify

                balance = max(await wallet_balance(db, wallet), 0)
                need = per * len(short)
                await notify("numbers", f"Your numbers close in {days_left} day{'s' if days_left != 1 else ''} unless you top up",
                             [f"Keeping <b>{', '.join(n.e164 for n in short)}</b> next month needs <b>{need}</b> Voice credits; "
                              f"you have <b>{balance}</b>.",
                              f"They close on {nxt_dt:%d %B}. Top up in Plans &amp; credits and the rental is taken automatically; "
                              "your numbers keep working until then."])
                notified[nxt] = sorted(set((notified.get(nxt) or []) + [d for d in RENT_REMINDER_DAYS if d >= days_left]))
                await _patch_doc(db, {"rent_notified": {k: v for k, v in notified.items() if k >= cur}})
        elif notified.get(nxt):
            await _patch_doc(db, {"rent_notified": {k: v for k, v in notified.items() if k != nxt}})
    return total


async def _warn_low(db) -> None:
    s = await org_settings(db)
    if not s["enforce"]:
        return
    lows = s["low_notified"]
    for w in await wallets(db):
        if not w["low"] or lows.get(w["key"]):
            continue
        lows[w["key"]] = True
        try:
            from app.core.notify import notify

            await notify("low_credits", f"{w['label']}: credits running low",
                         [f"<b>{max(w['balance'], 0)}</b> {w['label']} credits left (20% or less).",
                          "This app pauses at zero; your other apps keep working. Top up in Plans &amp; credits."])
        except Exception:
            pass
    await _patch_doc(db, {"low_notified": lows})


async def settle_all_orgs() -> None:
    from app.core.orgs import active_org_ids
    from app.core.tenancy import org_scope
    from app.database import AsyncSessionLocal

    for org_id in await active_org_ids():
        try:
            with org_scope(org_id):
                async with AsyncSessionLocal() as db:
                    charged = await settle(db)
            if charged:
                logger.info(f"[credits] {org_id}: charged {charged} credits")
        except Exception as err:
            logger.warning(f"[credits] settle {org_id} failed: {err}")
    try:
        await reconcile_monthly()
    except Exception as err:
        logger.warning(f"[credits] monthly reconcile failed: {err}")


# ── Reconciliation: the ledger, the batches and the balance must say the same thing ───────────────────────────────────────────────────────
RECONCILE_TOLERANCE = 0.01


async def reconcile(db, wallet: Optional[str] = None) -> List[Dict[str, Any]]:
    """Per wallet, for this organisation: everything added, used, expired and adjusted since the start, and whether it adds up. Every ledger line
    changes (credits left in the batches - overdraw) by exactly its amount, so the two sides are equal; `difference` is what is unexplained.
    {wallet, added, used, expired, adjusted, ledger_net, in_batches, debt, held, balance, difference, ok}."""
    from app.models.models import CreditEntry, CreditGrant

    out = []
    s = await org_settings(db)
    for key in ([wallet] if wallet else list(WALLETS)):
        sums = dict((await db.execute(select(CreditEntry.kind, func.coalesce(func.sum(CreditEntry.amount), 0))
                                      .where(CreditEntry.wallet == key).group_by(CreditEntry.kind))).all())
        in_batches = C((await db.execute(select(func.coalesce(func.sum(CreditGrant.remaining), 0)).where(CreditGrant.wallet == key))).scalar())
        debt = C(s["debt"].get(key, 0))
        net = C(sum(float(v or 0) for v in sums.values()))
        diff = C(net - (in_batches - debt))
        out.append({"wallet": key, "added": C(sums.get("grant", 0)), "used": -C(sums.get("usage", 0)), "expired": -C(sums.get("expire", 0)),
                    "adjusted": C(sums.get("adjust", 0)), "ledger_net": net, "in_batches": in_batches, "debt": debt,
                    "held": await held(db, key), "balance": await wallet_balance(db, key), "difference": diff,
                    "ok": abs(diff) <= RECONCILE_TOLERANCE})
    return out


async def reconcile_monthly() -> int:
    """Once a month, for every organisation: reconcile each wallet and tell staff about any that does not add up (code CRED-01). Returns the
    wallets that did not. Each organisation is checked once per calendar month, whenever the server is next up."""
    from app.core.orgs import active_org_ids
    from app.core.tenancy import org_scope
    from app.database import AsyncSessionLocal

    month = datetime.utcnow().strftime("%Y-%m")
    bad = 0
    for org_id in await active_org_ids():
        try:
            with org_scope(org_id):
                async with AsyncSessionLocal() as db:
                    doc = await _get_doc(db, _settings_id())
                    if doc.get("reconciled") == month:
                        continue
                    rows = await reconcile(db)
                    await _patch_doc(db, {"reconciled": month})
                    await db.commit()
            for r in rows:
                if not r["ok"]:
                    bad += 1
                    from app.services.ai_errors import alert_staff

                    await alert_staff("CRED-01", f"{WALLETS[r['wallet']]} credits do not add up: added {r['added']}, used {r['used']}, expired {r['expired']}, "
                                      f"adjusted {r['adjusted']}, left {r['in_batches']} (overdrawn {r['debt']}); {r['difference']} unexplained.",
                                      ref=f"{r['wallet']}:{month}", org_id=org_id)
        except Exception as err:
            logger.warning(f"[credits] reconcile {org_id} failed: {err}")
    return bad


# ── The nightly check: opening + added - used = closing, every day, kept ──────────────────────────────────────────────────────────────────
CHECK_CATCH_UP_DAYS = 31
PRICE_MISMATCH = "do not match the price list"


def _day_range(day: str) -> Tuple[datetime, datetime]:
    start = datetime.strptime(day, "%Y-%m-%d")
    return start, start + timedelta(days=1)


async def _sum(db, wallet: str, *where) -> Dict[str, float]:
    from app.models.models import CreditEntry

    rows = (await db.execute(select(CreditEntry.kind, func.coalesce(func.sum(CreditEntry.amount), 0))
                             .where(CreditEntry.wallet == wallet, *where).group_by(CreditEntry.kind))).all()
    return {k: float(v or 0) for k, v in rows}


async def check_day(db, day: str, wallet: str) -> Dict[str, Any]:
    """Check one UTC day of one wallet for this organisation and keep the result (credit_balance_day). The opening is yesterday's *stored* closing, so a ledger
    line edited or deleted later shows up as a break here; a day already checked keeps its figures and is only re-judged against them.
    Also: the ledger as a whole must equal what is in the batches less overdraw, and every priced usage line must equal quantity x unit price at the
    price-list version it names, or the own-model fee when the organisation's own AI model did the work."""
    from app.models.models import CreditBalanceDay, CreditEntry, PriceList

    start, end = _day_range(day)
    prev = (start - timedelta(days=1)).strftime("%Y-%m-%d")
    row = (await db.execute(select(CreditBalanceDay).where(CreditBalanceDay.wallet == wallet, CreditBalanceDay.day == day))).scalars().first()
    before = (await db.execute(select(CreditBalanceDay).where(CreditBalanceDay.wallet == wallet, CreditBalanceDay.day == prev))).scalars().first()
    inside = await _sum(db, wallet, CreditEntry.created_at >= start, CreditEntry.created_at < end)
    upto_end = C(sum((await _sum(db, wallet, CreditEntry.created_at < end)).values()))
    opening = C(before.closing) if before is not None else C(sum((await _sum(db, wallet, CreditEntry.created_at < start)).values()))
    added, used, expired, adjusted = C(inside.get("grant", 0)), -C(inside.get("usage", 0)), -C(inside.get("expire", 0)), C(inside.get("adjust", 0))
    expected = C(opening + added - used - expired + adjusted)
    problems: List[str] = []
    if row is not None:  # a frozen day: its stored opening and closing are the truth the ledger must still match
        opening, closing = C(row.opening), C(row.closing)
        expected = C(opening + added - used - expired + adjusted)
    else:
        closing = upto_end
    if abs(expected - closing) > RECONCILE_TOLERANCE:
        problems.append(f"opening {opening} + added {added} - used {used} - expired {expired} + adjusted {adjusted} = {expected}, but the closing balance is {closing}")
    if before is not None and abs(C(before.closing) - C(sum((await _sum(db, wallet, CreditEntry.created_at < start)).values()))) > RECONCILE_TOLERANCE:
        problems.append("the ledger before this day no longer adds up to yesterday's closing balance: an earlier line was changed or removed")
    rec = (await reconcile(db, wallet))[0]
    if not rec["ok"]:
        problems.append(f"the ledger and the credit batches disagree by {rec['difference']}")
    prices = {(p.item, p.version): float(p.credits) for p in (await db.execute(select(PriceList))).scalars().all()}
    own_fees = {float(DEFAULT_RATES[OWN_MODEL_ITEM]["credits"])} | {float(_price(c)) for (item, _v), c in prices.items() if item == OWN_MODEL_ITEM}
    own_fees |= {round(f * 2) / 2 for f in own_fees}  # until 2027-01-02 a saved fee was charged at the nearest half credit
    bad = []
    for e in (await db.execute(select(CreditEntry).where(CreditEntry.wallet == wallet, CreditEntry.kind == "usage", CreditEntry.created_at >= start,
                                                         CreditEntry.created_at < end, CreditEntry.price_version.is_not(None)))).scalars().all():
        listed, unit = prices.get((e.item, e.price_version)), float(e.unit_price or 0)
        own_fee = e.item in OWN_MODEL_ITEMS and listed is not None and unit < listed and any(abs(f - unit) <= 0.0001 for f in own_fees)
        if listed is None or (abs(listed - unit) > 0.0001 and not own_fee) or abs(float(e.amount) + round(float(e.quantity or 0) * unit, 2)) > RECONCILE_TOLERANCE:
            bad.append(e.id)
    if bad:
        problems.append(f"{len(bad)} usage line(s) {PRICE_MISMATCH}: {', '.join(bad[:5])}")
    if row is None:
        row = CreditBalanceDay(id=f"cbd_{uuid.uuid4().hex[:14]}", wallet=wallet, day=day)
        db.add(row)
    row.opening, row.added, row.used, row.expired, row.adjusted = opening, added, used, expired, adjusted
    row.closing, row.in_batches, row.debt = closing, rec["in_batches"], rec["debt"]
    row.ok, row.problems, row.checked_at = not problems, problems or None, datetime.utcnow()
    await db.flush()
    return {"wallet": wallet, "day": day, "ok": not problems, "problems": problems, "opening": opening, "closing": closing}


async def nightly_check(db, now: Optional[datetime] = None) -> List[Dict[str, Any]]:
    """Check every complete UTC day not yet checked (at most the last 31; the first run checks only yesterday), every wallet, for this organisation.
    Returns the checks that failed. Caller commits."""
    from app.models.models import CreditBalanceDay

    now = now or datetime.utcnow()
    yesterday = (now - timedelta(days=1)).strftime("%Y-%m-%d")
    failed: List[Dict[str, Any]] = []
    since = (now - timedelta(days=CHECK_CATCH_UP_DAYS)).strftime("%Y-%m-%d")
    for wallet in WALLETS:
        last = (await db.execute(select(func.max(CreditBalanceDay.day)).where(CreditBalanceDay.wallet == wallet))).scalar()
        day = (datetime.strptime(last, "%Y-%m-%d") + timedelta(days=1)).strftime("%Y-%m-%d") if last else yesterday
        if (datetime.strptime(yesterday, "%Y-%m-%d") - datetime.strptime(day, "%Y-%m-%d")).days >= CHECK_CATCH_UP_DAYS:
            day = (datetime.strptime(yesterday, "%Y-%m-%d") - timedelta(days=CHECK_CATCH_UP_DAYS - 1)).strftime("%Y-%m-%d")
        if day <= yesterday:  # once a day: days that failed only on prices are judged again, and not reported a second time
            for d, why in (await db.execute(select(CreditBalanceDay.day, CreditBalanceDay.problems).where(
                    CreditBalanceDay.wallet == wallet, CreditBalanceDay.ok.is_(False), CreditBalanceDay.day >= since))).all():
                if why and all(PRICE_MISMATCH in str(p) for p in why):
                    await check_day(db, d, wallet)
        while day <= yesterday:
            res = await check_day(db, day, wallet)
            if not res["ok"]:
                failed.append(res)
            day = (datetime.strptime(day, "%Y-%m-%d") + timedelta(days=1)).strftime("%Y-%m-%d")
    return failed


async def nightly_check_all(now: Optional[datetime] = None) -> int:
    """The nightly check for every organisation; each failed wallet-day is reported to staff (CRED-01). Run from the settle loop: an organisation whose
    yesterday is already checked costs one small query. Returns the number of failed checks."""
    from app.core.orgs import active_org_ids
    from app.core.tenancy import org_scope
    from app.database import AsyncSessionLocal
    from app.services.ai_errors import alert_staff

    bad = 0
    for org_id in await active_org_ids():
        try:
            with org_scope(org_id):
                async with AsyncSessionLocal() as db:
                    failed = await nightly_check(db, now)
                    await db.commit()
            for r in failed:
                bad += 1
                await alert_staff("CRED-01", f"{WALLETS[r['wallet']]} credits failed the nightly check for {r['day']}: " + "; ".join(r["problems"]),
                                  ref=f"{r['wallet']}:{r['day']}", org_id=org_id)
        except Exception as err:
            logger.warning(f"[credits] nightly check {org_id} failed: {err}")
    return bad


def _line(r) -> Dict[str, Any]:
    """One ledger line as the Plan & credits page and the statement show it: the action, units, unit price, total and the key that tied it to what was done.
    Everything comes from the line itself, never from today's prices."""
    return {"id": r.id, "kind": r.kind, "wallet": r.wallet, "item": r.item, "quantity": r.quantity, "unit_price": float(r.unit_price) if r.unit_price is not None else None,
            "price_version": r.price_version, "amount": r.amount, "total": abs(C(r.amount)), "ref": r.ref or "", "note": r.note, "by": r.by,
            "at": r.created_at.isoformat() if r.created_at else None}


async def nightly_status(db, days: int = 31) -> Dict[str, Any]:
    """The nightly check as the page shows it: the latest day per wallet and how many of the last `days` days passed."""
    from app.models.models import CreditBalanceDay

    since = (datetime.utcnow() - timedelta(days=days)).strftime("%Y-%m-%d")
    rows = (await db.execute(select(CreditBalanceDay).where(CreditBalanceDay.day >= since).order_by(CreditBalanceDay.day.desc()))).scalars().all()
    latest: Dict[str, Any] = {}
    for r in rows:
        latest.setdefault(r.wallet, {"day": r.day, "ok": bool(r.ok), "problems": r.problems or [], "opening": C(r.opening), "closing": C(r.closing)})
    return {"latest": latest, "days_checked": len({r.day for r in rows}), "days_failed": len({r.day for r in rows if not r.ok})}


async def history(db, limit: int = 100) -> List[dict]:
    from app.models.models import CreditEntry

    rows = (await db.execute(select(CreditEntry).order_by(CreditEntry.created_at.desc()).limit(limit))).scalars().all()
    return [_line(r) for r in rows]


async def usage_by_item(db, days: int = 30) -> Dict[str, dict]:
    from app.models.models import CreditEntry

    since = datetime.utcnow() - timedelta(days=days)
    rows = (await db.execute(
        select(CreditEntry.item, func.sum(CreditEntry.quantity), func.sum(CreditEntry.amount))
        .where(CreditEntry.kind == "usage", CreditEntry.created_at >= since).group_by(CreditEntry.item)
    )).all()
    return {item: {"quantity": float(q or 0), "credits": -C(a)} for item, q, a in rows}


async def usage_month(db, month: str, wallet: str = "") -> Dict[str, Any]:
    """A company's credits for one calendar month (UTC): what it used per item, added, expired,
    each day's use, and every ledger line (newest first)."""
    from app.models.models import CreditEntry
    from app.services.revenue import month_range

    card = await rates(db)  # the one price table: lines are named as the price list names them
    start, end = month_range(month)
    q = select(CreditEntry).where(CreditEntry.created_at >= start, CreditEntry.created_at < end)
    if wallet:
        q = q.where(CreditEntry.wallet == wallet)
    rows = (await db.execute(q.order_by(CreditEntry.created_at.desc()))).scalars().all()
    items: Dict[str, Dict[str, Any]] = {}
    days: Dict[str, Dict[str, int]] = {}
    totals = {"used": 0, "added": 0, "expired": 0, "adjusted": 0}
    for r in rows:
        if r.kind == "usage":
            it = items.setdefault(r.item or "other", {"item": r.item or "other", "wallet": r.wallet,
                                                        "label": card.get(r.item, {}).get("label", r.item or "Other"),
                                                        "unit": card.get(r.item, {}).get("unit", ""),
                                                        "units": 0.0, "credits": 0})
            it["units"] += float(r.quantity or 0)
            it["credits"] -= C(r.amount)
            totals["used"] -= C(r.amount)
            day = r.created_at.strftime("%Y-%m-%d") if r.created_at else ""
            days.setdefault(day, {}).setdefault(r.wallet, 0)
            days[day][r.wallet] -= C(r.amount)
        elif r.kind == "grant":
            totals["added"] += C(r.amount)
        elif r.kind == "expire":
            totals["expired"] -= C(r.amount)
        else:
            totals["adjusted"] += C(r.amount)
    return {
        "month": month, "wallet": wallet or None, "totals": {k: C(v) for k, v in totals.items()},
        "items": sorted(({**v, "units": round(v["units"], 2), "credits": C(v["credits"])} for v in items.values()), key=lambda v: -v["credits"]),
        "days": [{"day": d, "byWallet": {k: C(x) for k, x in w.items()}, "credits": C(sum(w.values()))} for d, w in sorted(days.items())],
        "entries": [_line(r) for r in rows],
    }


AUTOMATIC = "system"


async def people_usage(db, viewer: str, is_admin: bool, days: int = 30, user_id: str = "", org_ids: Optional[List[str]] = None,
                       partner_id: str = "") -> Dict[str, Any]:
    """Who used how many credits over the last `days` days. Everyone sees the organisation's total and their own share;
    an admin also sees each person (and any person's detail). `org_ids` + `partner_id` read the usage a partner's own
    screens caused in its clients (see api/partners.py): the caller has already checked those organisations are its active links."""
    from app.models.models import CreditEntry, Operator

    card = await rates(db)
    since = datetime.utcnow() - timedelta(days=days)
    q = select(CreditEntry).where(CreditEntry.kind == "usage", CreditEntry.created_at >= since)
    if org_ids is not None:
        q = q.where(CreditEntry.org_id.in_(org_ids), CreditEntry.partner_id == partner_id)
    rows = (await db.execute(q.order_by(CreditEntry.created_at.desc()))).scalars().all()
    oq = select(Operator) if org_ids is None else select(Operator).where(Operator.org_id.in_(org_ids))
    ops = {o.id: o for o in (await db.execute(oq)).scalars().all()}

    def label(uid: str) -> str:
        o = ops.get(uid)
        if o:
            return o.name or o.username or uid
        return {"": "Before people were recorded", AUTOMATIC: "Automatic (jobs and calls)"}.get(uid, "Account key or integration" if uid in ("api_client", "embed_client") else "Removed user")

    seen_by = viewer if not is_admin else (user_id or "")
    per: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        uid = r.user_id or ""
        p = per.setdefault(uid, {"userId": uid, "name": label(uid), "used": 0, "lastAt": None, "byWallet": {}})
        p["used"] -= C(r.amount)
        p["byWallet"][r.wallet] = p["byWallet"].get(r.wallet, 0) - C(r.amount)
        if p["lastAt"] is None:
            p["lastAt"] = r.created_at.isoformat() if r.created_at else None
    for p in per.values():
        p["used"] = C(p["used"])
        p["byWallet"] = {k: C(v) for k, v in p["byWallet"].items()}
    total = C(sum(p["used"] for p in per.values()))
    out: Dict[str, Any] = {"days": days, "orgTotal": total, "wallets": WALLETS}
    me = per.get(viewer, {"userId": viewer, "name": label(viewer), "used": 0, "byWallet": {}})
    mine = ops.get(viewer)
    out["me"] = {**me, "cap": getattr(mine, "monthly_cap", None), "dailyCap": getattr(mine, "daily_cap", None), "dayUsed": await person_day_used(db, viewer) if mine else 0,
                 "monthUsed": await person_month_used(db, viewer) if mine else 0,
                 "share": round(me["used"] * 100 / total) if total else 0}
    if is_admin:
        people = []
        for uid, o in ops.items():
            p = per.pop(uid, {"userId": uid, "name": label(uid), "used": 0, "lastAt": None, "byWallet": {}})
            people.append({**p, "username": o.username if org_ids is None else "", "cap": o.monthly_cap if org_ids is None else None, "dailyCap": o.daily_cap if org_ids is None else None,
                           "dayUsed": await person_day_used(db, uid) if org_ids is None else None,
                           "monthUsed": await person_month_used(db, uid) if org_ids is None else None,
                           "share": round(p["used"] * 100 / total) if total else 0})
        people += [{**p, "username": "", "cap": None, "monthUsed": None, "share": round(p["used"] * 100 / total) if total else 0} for p in per.values()]
        out["people"] = sorted(people, key=lambda p: -p["used"])
    if seen_by:
        mine_rows = [r for r in rows if (r.user_id or "") == seen_by]
        items: Dict[str, Dict[str, Any]] = {}
        day: Dict[str, int] = {}
        for r in mine_rows:
            it = items.setdefault(r.item or "other", {"item": r.item or "other", "wallet": r.wallet, "label": card.get(r.item, {}).get("label", r.item or "Other"),
                                                        "unit": card.get(r.item, {}).get("unit", ""), "units": 0.0, "credits": 0})
            it["units"] += float(r.quantity or 0)
            it["credits"] -= C(r.amount)
            d = r.created_at.strftime("%Y-%m-%d") if r.created_at else ""
            day[d] = day.get(d, 0) - C(r.amount)
        out["detail"] = {"userId": seen_by, "name": label(seen_by),
                         "items": sorted(({**v, "units": round(v["units"], 2), "credits": C(v["credits"])} for v in items.values()), key=lambda v: -v["credits"]),
                         "days": [{"day": d, "credits": C(c)} for d, c in sorted(day.items())],
                         "lines": [{"id": r.id, "item": r.item, "label": card.get(r.item, {}).get("label", r.item or "Other"), "wallet": r.wallet,
                                    "quantity": r.quantity, "credits": -C(r.amount), "note": r.note,
                                    "at": r.created_at.isoformat() if r.created_at else None} for r in mine_rows[:200]]}
    return out


async def person_history(db, user_id: str, page: int = 1, size: int = 25) -> Dict[str, Any]:
    """Every credit one person has used, newest first, a page at a time, with the all-time totals and what the credits went on."""
    from app.models.models import CreditEntry, Operator

    size = max(5, min(int(size or 25), 100))
    where = (CreditEntry.kind == "usage", CreditEntry.user_id == user_id)
    uses, spent, first, last = (await db.execute(select(func.count(), func.coalesce(func.sum(CreditEntry.amount), 0), func.min(CreditEntry.created_at),
                                                        func.max(CreditEntry.created_at)).where(*where))).one()
    pages = max(1, -(-int(uses or 0) // size))
    page = max(1, min(int(page or 1), pages))
    rows = (await db.execute(select(CreditEntry).where(*where).order_by(CreditEntry.created_at.desc(), CreditEntry.id.desc()).offset((page - 1) * size).limit(size))).scalars().all()
    by_item = (await db.execute(select(CreditEntry.item, CreditEntry.wallet, func.coalesce(func.sum(CreditEntry.quantity), 0), func.sum(CreditEntry.amount)).where(*where)
                                .group_by(CreditEntry.item, CreditEntry.wallet))).all()
    card = await rates(db)
    op = await db.get(Operator, user_id)
    label = lambda item: card.get(item, {}).get("label", item or "Other")
    return {"userId": user_id, "name": (op.name or op.username) if op else "Removed user", "uses": int(uses or 0), "credits": -C(spent), "first": first.isoformat() if first else None,
            "last": last.isoformat() if last else None, "page": page, "pages": pages, "size": size,
            "items": sorted(({"item": i or "other", "wallet": w, "label": label(i), "unit": card.get(i, {}).get("unit", ""), "units": round(float(q or 0), 2), "credits": -C(a)} for i, w, q, a in by_item),
                            key=lambda v: -v["credits"]),
            "lines": [{"id": r.id, "item": r.item, "label": label(r.item), "wallet": r.wallet, "quantity": r.quantity, "credits": -C(r.amount), "note": r.note,
                       "at": r.created_at.isoformat() if r.created_at else None} for r in rows]}


# Kept for callers from before wallets (staff grants without a wallet go to Voice).
async def grant(db, amount: int, note: str = "", by: str = "", wallet: str = "voice",
                expires_at: Optional[datetime] = None) -> int:
    if amount > 0:
        return await add_credits(db, wallet, amount, source="grant", expires_at=expires_at, note=note, by=by)
    if amount < 0:
        return await remove_credits(db, wallet, -amount, note=note, by=by)
    raise ValueError("Amount cannot be zero.")
