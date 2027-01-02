"""Numbered schema/data steps that run once each, in order, at startup.

Base.metadata.create_all creates new tables; these steps change existing ones (new columns,
data fixes). Each step is recorded in schema_migrations and never runs again. Steps only add:
no drops or renames while running code may still use the old shape.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime
from typing import Any, Awaitable, Callable, Dict, List, Tuple

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

logger = logging.getLogger("migrations")

Step = Callable[[AsyncConnection], Awaitable[None]]


async def _operators_auth_columns(conn: AsyncConnection) -> None:
    for col, typ in (
        ("is_active", "BOOLEAN DEFAULT TRUE"),
        ("must_change_password", "BOOLEAN DEFAULT FALSE"),
        ("password_changed_at", "TIMESTAMP"),
        ("last_login_at", "TIMESTAMP"),
    ):
        await conn.execute(text(f"ALTER TABLE operators ADD COLUMN IF NOT EXISTS {col} {typ}"))
    await conn.execute(text("UPDATE operators SET is_active = TRUE WHERE is_active IS NULL"))
    await conn.execute(text("UPDATE operators SET must_change_password = FALSE WHERE must_change_password IS NULL"))


async def _hash_plain_passwords(conn: AsyncConnection) -> None:
    """No password stays in plain text. Weak old defaults must be changed at next sign-in."""
    from app.core.security import hash_password, is_hashed, is_weak_legacy

    rows = (await conn.execute(text("SELECT id, hashed_password FROM operators"))).all()
    for op_id, stored in rows:
        if is_hashed(stored):
            continue
        weak = is_weak_legacy(stored)
        await conn.execute(
            text("UPDATE operators SET hashed_password = :h, must_change_password = :m WHERE id = :i"),
            {"h": hash_password(stored or "password"), "m": bool(weak), "i": op_id},
        )
    if rows:
        logger.info("Hashed any plain-text operator passwords.")


async def _system_roles(conn: AsyncConnection) -> None:
    """Starter roles for the default organisation and a role for every existing user."""
    from app.core.permissions import DEFAULT_ROLE, LEGACY_ROLE_NAMES, SYSTEM_ROLES
    import json

    now = datetime.utcnow()
    ids = {}
    for name, spec in SYSTEM_ROLES.items():
        role_id = f"role_default_{name.lower().replace(' ', '_')}"
        ids[name] = role_id
        await conn.execute(
            text(
                "INSERT INTO roles (id, org_id, name, description, is_admin, is_system, levels, created_at, updated_at) "
                "VALUES (:id, 'org_default', :name, :d, :a, TRUE, CAST(:lv AS JSON), :now, :now) "
                "ON CONFLICT (id) DO NOTHING"
            ),
            {"id": role_id, "name": name, "d": spec["description"], "a": spec["is_admin"], "lv": json.dumps(spec["levels"]), "now": now},
        )
    ops = (await conn.execute(text("SELECT id, role FROM operators"))).all()
    for op_id, role in ops:
        name = (role or "").strip().title()
        role_id = ids.get(LEGACY_ROLE_NAMES.get(name.lower(), name)) or ids[DEFAULT_ROLE]
        await conn.execute(
            text("INSERT INTO operator_roles (operator_id, role_id) VALUES (:o, :r) ON CONFLICT DO NOTHING"),
            {"o": op_id, "r": role_id},
        )


async def _membership_advisor_role(conn: AsyncConnection) -> None:
    """The starter role "Operator" becomes "Membership advisor" in every organisation (same role, same people, same access), and the
    separate "FSB Operator" role is removed: its people move to Membership advisor first, so nobody is left without a role."""
    advisor, old = "Membership advisor", "Operator"
    orgs = [r[0] for r in (await conn.execute(text("SELECT DISTINCT org_id FROM roles"))).all()]
    for org in orgs:
        have = (await conn.execute(text("SELECT id FROM roles WHERE org_id = :o AND lower(name) = lower(:n)"), {"o": org, "n": advisor})).first()
        starter = (await conn.execute(text("SELECT id FROM roles WHERE org_id = :o AND name = :n AND is_system = TRUE"), {"o": org, "n": old})).first()
        if starter and not have:
            await conn.execute(text("UPDATE roles SET name = :n WHERE id = :i"), {"n": advisor, "i": starter[0]})
            have = starter
        for (fsb_id,) in (await conn.execute(text("SELECT id FROM roles WHERE org_id = :o AND lower(name) = 'fsb operator'"), {"o": org})).all():
            if not have:
                continue  # no role to move people to: leave it, rather than strand them
            await conn.execute(text(
                "UPDATE operator_roles SET role_id = :a WHERE role_id = :f AND operator_id NOT IN (SELECT operator_id FROM operator_roles WHERE role_id = :a)"),
                {"a": have[0], "f": fsb_id})
            await conn.execute(text("DELETE FROM operator_roles WHERE role_id = :f"), {"f": fsb_id})
            await conn.execute(text("DELETE FROM roles WHERE id = :f"), {"f": fsb_id})
    await conn.execute(text("UPDATE operators SET role = :n WHERE lower(role) IN ('operator', 'fsb operator')"), {"n": advisor})


async def _meeting_lunch_columns(conn: AsyncConnection) -> None:
    await conn.execute(text("ALTER TABLE calcom_settings ADD COLUMN IF NOT EXISTS lunch_start VARCHAR DEFAULT '12:00'"))
    await conn.execute(text("ALTER TABLE calcom_settings ADD COLUMN IF NOT EXISTS lunch_end VARCHAR DEFAULT '13:00'"))


async def _operator_profile_columns(conn: AsyncConnection) -> None:
    await conn.execute(text("ALTER TABLE operators ADD COLUMN IF NOT EXISTS notify_prefs JSON"))
    await conn.execute(text("ALTER TABLE operators ADD COLUMN IF NOT EXISTS email_verified BOOLEAN DEFAULT FALSE"))
    await conn.execute(text("ALTER TABLE operators ADD COLUMN IF NOT EXISTS google_sub VARCHAR"))
    await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_operators_google_sub ON operators (google_sub)"))


async def _credit_wallets(conn: AsyncConnection) -> None:
    """Credits move to per-plugin wallets. Each organisation's existing positive balance becomes
    one never-expiring batch in its Voice wallet, so nobody loses credits."""
    import uuid as _uuid

    await conn.execute(text("ALTER TABLE credit_ledger ADD COLUMN IF NOT EXISTS wallet VARCHAR DEFAULT 'voice'"))
    await conn.execute(text("UPDATE credit_ledger SET wallet = 'voice' WHERE wallet IS NULL"))
    rows = (await conn.execute(text("SELECT org_id, COALESCE(SUM(amount), 0) FROM credit_ledger GROUP BY org_id"))).all()
    for org_id, total in rows:
        if total and total > 0:
            await conn.execute(text(
                "INSERT INTO credit_grants (id, org_id, wallet, source, amount, remaining, expires_at, ref, note, created_at) "
                "VALUES (:id, :o, 'voice', 'grant', :a, :a, NULL, 'migration', 'Balance before wallets', now())"
            ), {"id": f"cg_{_uuid.uuid4().hex[:14]}", "o": org_id, "a": int(total)})


async def _billing_plan_currency(conn: AsyncConnection) -> None:
    await conn.execute(text("ALTER TABLE billing_plans ADD COLUMN IF NOT EXISTS currency VARCHAR DEFAULT 'usd'"))


async def _payg_columns(conn: AsyncConnection) -> None:
    """Telnyx pay-as-you-go: each organisation's own outbound app; what was paid for each batch."""
    await conn.execute(text("ALTER TABLE org_telnyx ADD COLUMN IF NOT EXISTS outbound_connection_id VARCHAR DEFAULT ''"))
    await conn.execute(text("ALTER TABLE credit_grants ADD COLUMN IF NOT EXISTS paid_cents INTEGER DEFAULT 0"))
    await conn.execute(text("ALTER TABLE credit_grants ADD COLUMN IF NOT EXISTS paid_currency VARCHAR DEFAULT ''"))


async def _agent_studio(conn: AsyncConnection) -> None:
    """Agent Studio: a user's own phone, company call rules, a script per campaign, and each
    managed assistant's voice and model."""
    await conn.execute(text("ALTER TABLE operators ADD COLUMN IF NOT EXISTS phone VARCHAR DEFAULT ''"))
    await conn.execute(text("ALTER TABLE company_profile ADD COLUMN IF NOT EXISTS studio JSON"))
    await conn.execute(text("ALTER TABLE missions ADD COLUMN IF NOT EXISTS template_id VARCHAR DEFAULT ''"))
    await conn.execute(text("ALTER TABLE voice_assistants ADD COLUMN IF NOT EXISTS voice VARCHAR DEFAULT ''"))
    await conn.execute(text("ALTER TABLE voice_assistants ADD COLUMN IF NOT EXISTS model VARCHAR DEFAULT ''"))


async def _call_takeover(conn: AsyncConnection) -> None:
    await conn.execute(text("ALTER TABLE call_briefs ADD COLUMN IF NOT EXISTS supervisor_leg VARCHAR DEFAULT ''"))
    await conn.execute(text("ALTER TABLE call_briefs ADD COLUMN IF NOT EXISTS supervisor_id VARCHAR DEFAULT ''"))
    await conn.execute(text("ALTER TABLE live_calls ADD COLUMN IF NOT EXISTS summary TEXT DEFAULT ''"))
    await conn.execute(text("ALTER TABLE call_logs ADD COLUMN IF NOT EXISTS summary TEXT DEFAULT ''"))


async def _platform_split(conn: AsyncConnection) -> None:
    from app.core.platform import split_platform

    await split_platform(conn)


async def _ai_keys_owner_only(conn: AsyncConnection) -> None:
    """AI keys belong to Outreach only. Aivhub's AI keys move to the platform record (unless the
    platform already has one by that name); every other company's own AI keys are switched off
    (kept, never used: the AI resolvers read the platform record only)."""
    from app.core.platform import AIVHUB_ORG, platform_org_id

    platform = platform_org_id()
    if platform != AIVHUB_ORG:
        await conn.execute(text(
            "UPDATE connections SET org_id = :p WHERE org_id = :a AND group_name IN ('LLM', 'IMAGE') "
            "AND lower(name) NOT IN (SELECT lower(name) FROM connections WHERE org_id = :p AND group_name IN ('LLM', 'IMAGE'))"),
            {"p": platform, "a": AIVHUB_ORG})
    off = await conn.execute(text(
        "UPDATE connections SET status = 'disabled_by_platform' "
        "WHERE org_id <> :p AND group_name IN ('LLM', 'IMAGE') AND coalesce(status, '') <> 'disabled_by_platform'"),
        {"p": platform})


# Plans 2026_10_10 used to seed, on the same Stripe prices as the plans linked from Stripe.
_SEEDED_PLANS = ["plan_voice_starter", "plan_voice_growth", "topup_voice_1hr", "plan_social_starter",
                 "plan_social_growth", "plan_lead_starter", "plan_lead_growth"]


async def _remove_seeded_billing_plans(conn: AsyncConnection) -> None:
    """Plans are linked from Stripe in the billing screen. The seeded copies sat beside them on the
    same Stripe prices with other credits, so a payment could grant either amount. A subscriber on
    a seeded plan moves to the linked plan with the same price; with none, theirs stays, off sale."""
    import json

    twin = dict((await conn.execute(text(
        "SELECT s.id, (SELECT o.id FROM billing_plans o WHERE o.stripe_price_id = s.stripe_price_id "
        "AND o.id <> ALL(:seeded) ORDER BY o.created_at LIMIT 1) FROM billing_plans s WHERE s.id = ANY(:seeded)"),
        {"seeded": _SEEDED_PLANS})).all())
    held = set()
    for sub_id, raw in (await conn.execute(text("SELECT id, CAST(plans AS TEXT) FROM billing_subscriptions"))).all():
        plans = json.loads(raw or "null") or {}
        moved = {w: twin.get(i) or i for w, i in plans.items()}
        held.update(moved.values())
        if moved != plans:
            await conn.execute(text("UPDATE billing_subscriptions SET plans = CAST(:p AS JSON) WHERE id = :i"),
                               {"p": json.dumps(moved), "i": sub_id})
    for plan_id in twin:
        if plan_id in held:
            await conn.execute(text("UPDATE billing_plans SET active = FALSE WHERE id = :i"), {"i": plan_id})
        else:
            await conn.execute(text("DELETE FROM billing_plans WHERE id = :i"), {"i": plan_id})


async def _merge_leadgen_email_wallets(conn: AsyncConnection) -> None:
    """Merge Leadgen + Email into one wallet 'leadgen' and add cross-reference FK columns."""
    import json

    # 1. Add auto_enroll_campaign_id to missions and mission_id to email_campaigns
    await conn.execute(text("ALTER TABLE missions ADD COLUMN IF NOT EXISTS auto_enroll_campaign_id VARCHAR"))
    await conn.execute(text("ALTER TABLE email_campaigns ADD COLUMN IF NOT EXISTS mission_id VARCHAR"))
    await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_missions_auto_enroll_campaign_id ON missions (auto_enroll_campaign_id)"))
    await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_email_campaigns_mission_id ON email_campaigns (mission_id)"))

    # 2. Update credit_ledger, credit_grants, billing_plans from 'email' to 'leadgen'
    await conn.execute(text("UPDATE credit_ledger SET wallet = 'leadgen' WHERE wallet = 'email'"))
    await conn.execute(text("UPDATE credit_grants SET wallet = 'leadgen' WHERE wallet = 'email'"))
    await conn.execute(text("UPDATE billing_plans SET wallet = 'leadgen' WHERE wallet = 'email'"))

    # 3. Consolidate BillingSubscription.plans JSON. Let failures propagate (same as every
    # other step) so run_migrations does NOT record this step as done and retries it on the
    # next startup instead of silently leaving an org's subscription half-migrated.
    subs = (await conn.execute(text("SELECT id, org_id, plans FROM billing_subscriptions"))).all()
    for sub_id, org_id, raw_plans in subs:
        if not raw_plans:
            continue
        plans_dict = raw_plans if isinstance(raw_plans, dict) else json.loads(raw_plans or "{}")
        if "email" in plans_dict:
            email_plan = plans_dict.pop("email")
            if "leadgen" not in plans_dict:
                plans_dict["leadgen"] = email_plan
            logger.info(f"[migrations] Consolidated subscription {sub_id} for org {org_id} from email to leadgen: {plans_dict}")
            await conn.execute(
                text("UPDATE billing_subscriptions SET plans = CAST(:p AS JSON) WHERE id = :i"),
                {"p": json.dumps(plans_dict), "i": sub_id}
            )

    # 4. Consolidate the per-org overdraft "debt" JSON. org_settings isn't its own table --
    # it's an app_settings row keyed "credits:<org_id>" whose data JSON has a "debt" field
    # (see credits.py org_settings()/_settings_id()). Move debt["email"] -> debt["leadgen"]
    # so pre-existing email-wallet debt isn't silently forgiven by the wallet rename.
    settings_rows = (await conn.execute(
        text("SELECT id, data FROM app_settings WHERE id LIKE 'credits:%'")
    )).all()
    for row_id, raw_data in settings_rows:
        if not raw_data:
            continue
        data_dict = raw_data if isinstance(raw_data, dict) else json.loads(raw_data or "{}")
        debt_dict = dict(data_dict.get("debt") or {})
        if "email" in debt_dict:
            email_debt = debt_dict.pop("email", 0) or 0
            debt_dict["leadgen"] = (debt_dict.get("leadgen", 0) or 0) + email_debt
            data_dict["debt"] = debt_dict
            await conn.execute(
                text("UPDATE app_settings SET data = CAST(:d AS JSON) WHERE id = :i"),
                {"d": json.dumps(data_dict), "i": row_id}
            )


async def _mailbox_aliases(conn: AsyncConnection) -> None:
    await conn.execute(text("ALTER TABLE email_mailboxes ADD COLUMN IF NOT EXISTS aliases JSON"))
    await conn.execute(text("ALTER TABLE email_campaigns ADD COLUMN IF NOT EXISTS alias_map JSON"))


async def _mailbox_dkim_override(conn: AsyncConnection) -> None:
    await conn.execute(text("ALTER TABLE email_mailboxes ADD COLUMN IF NOT EXISTS dkim_override BOOLEAN DEFAULT FALSE"))


async def _enrollment_vars(conn: AsyncConnection) -> None:
    await conn.execute(text("ALTER TABLE email_enrollments ADD COLUMN IF NOT EXISTS vars JSON"))


async def _replan_warming_mailboxes(conn: AsyncConnection) -> None:
    """Warming mailboxes planned earlier today under the old rule (no real emails in week one) keep a campaign
    allowance of 0 until tomorrow. Plan them again so the new rule applies straight away."""
    await conn.execute(text("UPDATE email_mailboxes SET plan_date = '' WHERE status = 'warming' AND COALESCE(campaign_quota, 0) = 0"))


async def _phone_rental_due(conn: AsyncConnection) -> None:
    await conn.execute(text("ALTER TABLE org_phone_numbers ADD COLUMN IF NOT EXISTS rent_due_at TIMESTAMP"))
    await conn.execute(text("UPDATE org_phone_numbers SET rent_due_at = created_at + interval '30 days' WHERE rent_due_at IS NULL AND status = 'active'"))


async def _split_shared_provider_keys_per_plugin(conn: AsyncConnection) -> None:
    """Each plugin (Voice, Leadgen, Post Scheduler) gets its own independent LLM key instead of
    all three sharing one "LLM" pool; Post Scheduler also gets its own "IMAGE" key (the only
    plugin that uses one today). This DUPLICATES existing rows into the new per-plugin groups
    rather than moving them, so every plugin keeps working with the exact key it was already
    using the moment this deploys -- nobody has to reconfigure anything. The old "LLM"/"IMAGE"
    groups are left in place as a fallback (resolve_llm_credentials and _saved_ai_keys both check
    the scoped group first, then fall back to the legacy one), so this is purely additive.
    """
    import json

    rows = (await conn.execute(text(
        "SELECT id, org_id, group_name, name, status, api_key_masked, config FROM connections "
        "WHERE group_name IN ('LLM', 'IMAGE')"
    ))).all()
    for row_id, org_id, group_name, name, status, masked, config in rows:
        targets = ["voice", "leadgen", "scheduler"] if group_name == "LLM" else ["scheduler"]
        for scope in targets:
            new_group = f"{group_name}:{scope}"
            new_id = f"{row_id}_{scope}"
            exists = (await conn.execute(text(
                "SELECT 1 FROM connections WHERE id = :i"), {"i": new_id}
            )).first()
            if exists:
                continue
            await conn.execute(text(
                "INSERT INTO connections (id, org_id, group_name, name, status, api_key_masked, config) "
                "VALUES (:id, :org_id, :group_name, :name, :status, :masked, CAST(:config AS JSON))"
            ), {
                "id": new_id, "org_id": org_id, "group_name": new_group, "name": name,
                "status": status, "masked": masked,
                "config": json.dumps(config) if config is not None else None,
            })


async def _prospect_leadgen_columns(conn: AsyncConnection) -> None:
    """Leadgen's Saved Accounts now persist as real Prospect rows instead of browser-only state;
    these two columns carry the fields Voice's calling prospects never needed."""
    await conn.execute(text("ALTER TABLE prospects ADD COLUMN IF NOT EXISTS email VARCHAR DEFAULT ''"))
    await conn.execute(text("ALTER TABLE prospects ADD COLUMN IF NOT EXISTS opening_hook TEXT DEFAULT ''"))


async def _link_leads_and_calls(conn: AsyncConnection) -> None:
    """Lead Gen companies and Voice calls point at each other: a call prospect remembers the saved
    company it came from, and a saved company remembers its shared contact record and last call."""
    await conn.execute(text("ALTER TABLE prospects ADD COLUMN IF NOT EXISTS lead_id VARCHAR"))
    await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_prospects_lead_id ON prospects (lead_id)"))
    await conn.execute(text("ALTER TABLE lead_accounts ADD COLUMN IF NOT EXISTS registry_id VARCHAR"))
    await conn.execute(text("ALTER TABLE lead_accounts ADD COLUMN IF NOT EXISTS last_call_outcome VARCHAR DEFAULT ''"))
    await conn.execute(text("ALTER TABLE lead_accounts ADD COLUMN IF NOT EXISTS last_called_at TIMESTAMP"))
    for col, ddl in (("stage", "VARCHAR DEFAULT 'new'"), ("last_contact_at", "TIMESTAMP"), ("next_action_at", "TIMESTAMP"),
                     ("next_action", "VARCHAR DEFAULT ''"), ("best_time", "VARCHAR DEFAULT ''"),
                     ("source_post_id", "VARCHAR"), ("suggestions", "JSON")):
        await conn.execute(text(f"ALTER TABLE lead_accounts ADD COLUMN IF NOT EXISTS {col} {ddl}"))
    await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_lead_accounts_stage ON lead_accounts (stage)"))
    await conn.execute(text("ALTER TABLE call_logs ADD COLUMN IF NOT EXISTS lead_id VARCHAR"))
    await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_call_logs_lead_id ON call_logs (lead_id)"))
    await conn.execute(text("ALTER TABLE live_calls ADD COLUMN IF NOT EXISTS lead_id VARCHAR"))
    await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_live_calls_lead_id ON live_calls (lead_id)"))
    # Which way a call went and the two numbers on it: the other person's, and ours.
    for table in ("live_calls", "call_logs"):
        for col in ("direction", "phone", "our_number"):
            await conn.execute(text(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {col} VARCHAR"))
    for col in ("lead_id", "call_id", "registry_id", "source_post_id", "owner_id"):
        await conn.execute(text(f"ALTER TABLE meetings ADD COLUMN IF NOT EXISTS {col} VARCHAR"))
    await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_meetings_owner_id ON meetings (owner_id)"))
    await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_meetings_lead_id ON meetings (lead_id)"))
    await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_meetings_call_id ON meetings (call_id)"))
    await conn.execute(text("ALTER TABLE missions ADD COLUMN IF NOT EXISTS lead_list_id VARCHAR"))
    await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_missions_lead_list_id ON missions (lead_list_id)"))


async def _campaign_calls_and_opens(conn: AsyncConnection) -> None:
    """Call steps in email campaigns (with a condition), the lead behind an enrolment, and email opens."""
    await conn.execute(text("ALTER TABLE email_sequence_steps ADD COLUMN IF NOT EXISTS condition VARCHAR DEFAULT 'always'"))
    await conn.execute(text("ALTER TABLE email_enrollments ADD COLUMN IF NOT EXISTS lead_id VARCHAR"))
    await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_email_enrollments_lead_id ON email_enrollments (lead_id)"))
    await conn.execute(text("ALTER TABLE email_messages ADD COLUMN IF NOT EXISTS open_count INTEGER DEFAULT 0"))
    await conn.execute(text("ALTER TABLE email_messages ADD COLUMN IF NOT EXISTS last_opened_at TIMESTAMP"))


async def _seed_lookup_vendor_prices(conn: AsyncConnection) -> None:
    """Carries forward the per-call vendor prices that used to be hardcoded in
    enrichment_waterfall.py (COST_USD / OTHER_VENDOR_COST_USD) into provider_prices, so billing
    keeps working exactly as it did -- just as editable data now instead of Python constants.
    Runs once; staff can change any of these freely afterwards on the Model Pricing screen."""
    import uuid

    seed = {
        "icypeas": 0.01, "hunter": 0.03, "findymail": 0.03, "leadmagic": 0.02, "bettercontact": 0.05,
        "tavily": 0.008, "telnyx_lookup": 0.003,
    }
    for provider, price in seed.items():
        await conn.execute(text(
            "INSERT INTO provider_prices (id, provider, model, kind, price_in_usd, price_out_usd, confirmed, created_at, updated_at, updated_by) "
            "VALUES (:id, :p, '', 'lookup', :price, 0, TRUE, now(), now(), 'migration') "
            "ON CONFLICT (provider, model, kind) DO NOTHING"
        ), {"id": f"pp_{uuid.uuid4().hex[:12]}", "p": provider, "price": price})


async def _lead_account_business_record_column(conn: AsyncConnection) -> None:
    """Links a Leads user's saved company to the shared, cross-organisation BusinessRecord fact
    sheet (see models.py) -- their own notes/status stay on this row; only the pointer is new."""
    await conn.execute(text("ALTER TABLE lead_accounts ADD COLUMN IF NOT EXISTS business_record_id VARCHAR"))
    await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_lead_accounts_business_record_id ON lead_accounts (business_record_id)"))


async def _business_record_shared_research_column(conn: AsyncConnection) -> None:
    """Carries one organisation's full Research dossier (team, named contacts, sources) into the
    shared, cross-organisation store -- public fact about the business, not that organisation's
    private data, so the next organisation that looks up the same company gets it too, free."""
    await conn.execute(text("ALTER TABLE business_records ADD COLUMN IF NOT EXISTS shared_research JSON"))


async def _seed_google_places_vendor_price(conn: AsyncConnection) -> None:
    """Google Places' real per-lookup cost (Text Search + Place Details, combined), for the
    admin portal's vendor-spend estimate -- same editable row as every other vendor price."""
    import uuid

    await conn.execute(text(
        "INSERT INTO provider_prices (id, provider, model, kind, price_in_usd, price_out_usd, confirmed, created_at, updated_at, updated_by) "
        "VALUES (:id, 'google_places', '', 'lookup', 0.035, 0, TRUE, now(), now(), 'migration') "
        "ON CONFLICT (provider, model, kind) DO NOTHING"
    ), {"id": f"pp_{uuid.uuid4().hex[:12]}"})


async def _seed_provero_tps_vendor_price(conn: AsyncConnection) -> None:
    """The TPS/CTPS screening vendor's price per check (about 0.4p, 0.0053 US dollars) for the admin vendor-spend estimate; editable like the others."""
    import uuid

    await conn.execute(text(
        "INSERT INTO provider_prices (id, provider, model, kind, price_in_usd, price_out_usd, confirmed, created_at, updated_at, updated_by) "
        "VALUES (:id, 'provero_tps', '', 'lookup', 0.0053, 0, TRUE, now(), now(), 'migration') "
        "ON CONFLICT (provider, model, kind) DO NOTHING"
    ), {"id": f"pp_{uuid.uuid4().hex[:12]}"})


async def _lead_account_research_history_column(conn: AsyncConnection) -> None:
    """Re-researching a saved account used to throw away what the last run found; this column
    keeps earlier runs so users can look back at more than just the latest one (see models.py)."""
    await conn.execute(text("ALTER TABLE lead_accounts ADD COLUMN IF NOT EXISTS research_history JSON"))


async def _business_record_postcode_index(conn: AsyncConnection) -> None:
    """Postcode searches (the map's drawn area, and "postcode starts with") are all 'postcode LIKE
    AB1 %' -- without an index each one reads every company. A prefix-ready btree makes them
    instant. On a big store, build it ahead without blocking the app:
    CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_business_records_postcode_prefix ON business_records (postcode varchar_pattern_ops);"""
    if conn.dialect.name != "postgresql":
        return
    await conn.execute(text(
        "CREATE INDEX IF NOT EXISTS ix_business_records_postcode_prefix ON business_records (postcode varchar_pattern_ops)"))


async def _postcode_lookup_authority_index(conn: AsyncConnection) -> None:
    """Local authority searches read the postcodes of a council; this keeps that lookup instant once the national postcode file is loaded."""
    if conn.dialect.name != "postgresql":
        return
    if (await conn.execute(text("SELECT to_regclass('public.postcode_lookup')"))).scalar() is None:
        return
    await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_postcode_lookup_authority ON postcode_lookup (lower(local_authority))"))


async def _business_record_employees(conn: AsyncConnection) -> None:
    """Employee figure from filed accounts, with the accounts date and where it came from. Added empty and instant; the accounts loader fills it."""
    for col, typ in (("employees", "INTEGER"), ("employees_on", "DATE"), ("employees_source", "VARCHAR"), ("trading_postcode", "VARCHAR")):
        await conn.execute(text(f"ALTER TABLE business_records ADD COLUMN IF NOT EXISTS {col} {typ}"))
    await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_business_records_employees ON business_records (employees)"))


async def _business_record_trading_postcode(conn: AsyncConnection) -> None:
    """The trading postcode was added to an already-recorded step, so databases that had run it never got the column: its own step adds it."""
    await conn.execute(text("ALTER TABLE business_records ADD COLUMN IF NOT EXISTS trading_postcode VARCHAR"))


async def _business_record_trading_postcode_index(conn: AsyncConnection) -> None:
    """A postcode search ORs postcode with trading_postcode; one arm without an index made every postcode search read the whole table.
    On a big store build it ahead without blocking the app (then this step finds it done): CREATE INDEX CONCURRENTLY IF NOT EXISTS
    ix_business_records_trading_postcode ON business_records (trading_postcode varchar_pattern_ops) WHERE trading_postcode IS NOT NULL;"""
    if conn.dialect.name != "postgresql":
        return
    small = (await conn.execute(text(
        "SELECT COALESCE(MAX(reltuples), 0) < 200000 FROM pg_class WHERE relname = 'business_records'"))).scalar()
    if small:
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_business_records_trading_postcode ON business_records "
                                "(trading_postcode varchar_pattern_ops) WHERE trading_postcode IS NOT NULL"))
    else:
        logger.warning("ix_business_records_trading_postcode is not built here: build it CONCURRENTLY (see this step's note)")


async def _postcode_lookup_county(conn: AsyncConnection) -> None:
    """The ONS county code on each postcode, so a county is searched by the postcodes the ONS puts in it (villages included)."""
    if conn.dialect.name != "postgresql":
        return
    if (await conn.execute(text("SELECT to_regclass('public.postcode_lookup')"))).scalar() is None:
        return
    await conn.execute(text("ALTER TABLE postcode_lookup ADD COLUMN IF NOT EXISTS county VARCHAR DEFAULT ''"))
    await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_postcode_lookup_county ON postcode_lookup (county)"))


async def _postcode_lookup_area_extras(conn: AsyncConnection) -> None:
    """Deprivation decile and urban/rural on each postcode, plus a point index so a drawn map area is read from this table."""
    if conn.dialect.name != "postgresql":
        return
    if (await conn.execute(text("SELECT to_regclass('public.postcode_lookup')"))).scalar() is None:
        return
    await conn.execute(text("ALTER TABLE postcode_lookup ADD COLUMN IF NOT EXISTS imd_decile INTEGER"))
    await conn.execute(text("ALTER TABLE postcode_lookup ADD COLUMN IF NOT EXISTS area_kind VARCHAR DEFAULT ''"))
    await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_postcode_lookup_imd ON postcode_lookup (imd_decile) WHERE imd_decile IS NOT NULL"))
    await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_postcode_lookup_area_kind ON postcode_lookup (area_kind) WHERE area_kind <> ''"))
    await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_postcode_lookup_point ON postcode_lookup USING gist (point(lng, lat)) "
                            "WHERE lat IS NOT NULL AND lng IS NOT NULL"))


async def _lead_account_verification_column(conn: AsyncConnection) -> None:
    """Saved Accounts > Check companies keeps its result in its own column, apart from what the
    user imported (see models.py)."""
    await conn.execute(text("ALTER TABLE lead_accounts ADD COLUMN IF NOT EXISTS verification JSON"))


async def _lead_account_identity_columns(conn: AsyncConnection) -> None:
    """Company number, postcode, address, country, LinkedIn, import flags and consent on a saved company."""
    for col, kind in (("registration_number", "VARCHAR DEFAULT ''"), ("postcode", "VARCHAR DEFAULT ''"), ("address", "VARCHAR DEFAULT ''"),
                      ("country", "VARCHAR DEFAULT ''"), ("linkedin_url", "VARCHAR DEFAULT ''"), ("import_flags", "JSON"),
                      ("consent_basis", "VARCHAR DEFAULT ''"), ("consent_at", "TIMESTAMP")):
        await conn.execute(text(f"ALTER TABLE lead_accounts ADD COLUMN IF NOT EXISTS {col} {kind}"))
    await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_lead_accounts_registration_number ON lead_accounts (registration_number)"))


async def _company_profile_postal_address(conn: AsyncConnection) -> None:
    await conn.execute(text("ALTER TABLE company_profile ADD COLUMN IF NOT EXISTS postal_address TEXT DEFAULT ''"))


async def _auth_session_rotation_grace(conn: AsyncConnection) -> None:
    await conn.execute(text("ALTER TABLE auth_sessions ADD COLUMN IF NOT EXISTS prev_refresh_jti VARCHAR"))
    await conn.execute(text("ALTER TABLE auth_sessions ADD COLUMN IF NOT EXISTS rotated_at TIMESTAMP"))


async def _auth_session_remember(conn: AsyncConnection) -> None:
    await conn.execute(text("ALTER TABLE auth_sessions ADD COLUMN IF NOT EXISTS remember BOOLEAN DEFAULT FALSE"))


async def _lead_account_field_sources(conn: AsyncConnection) -> None:
    await conn.execute(text("ALTER TABLE lead_accounts ADD COLUMN IF NOT EXISTS field_sources JSON"))


async def _clear_sample_company_profile(conn: AsyncConnection) -> None:
    """Profiles of client orgs were created with AIVHub's own sample details (pitch, legal name,
    registration number, site, privacy contact). Blank only the values that still equal that sample,
    and never touch AIVHub's own org, so edits a client made are kept."""
    sample = {
        "pitch": "AI-powered business intelligence dashboards for mid-market operations teams",
        "industry": "Business intelligence / data consulting",
        "website": "https://aivhub.io",
        "social": "linkedin.com/company/aivhub",
        "legal_name": "AIVHub Ltd",
        "ico_ref": "ZA774219",
        "dpo_contact": "privacy@aivhub.io",
    }
    for col, value in sample.items():
        await conn.execute(
            text(f"UPDATE company_profile SET {col} = '' WHERE {col} = :v AND org_id IS DISTINCT FROM 'org_default'"),
            {"v": value})


# The newest appointment date of a company's current (not resigned) officers, as one indexed value, so "New director" is an index
# lookup. As a check inside each row (EXISTS over the officers JSON) it read all 6.7 million companies: counting 27,835 took 2 m 43 s
# on live, so the count, Best fit order and every page ran out of time. Dates are ISO text, so max() is the newest.
NEWEST_DIRECTOR_FN = (
    "CREATE OR REPLACE FUNCTION br_newest_director(officers json) RETURNS text LANGUAGE sql IMMUTABLE PARALLEL SAFE AS $$ "
    "SELECT max(o->>'appointed_on') FROM json_array_elements(CASE WHEN json_typeof(officers) = 'array' THEN officers ELSE '[]'::json END) o "
    "WHERE o->>'resigned_on' IS NULL $$")
NEWEST_DIRECTOR_INDEX = ("ix_business_records_newest_director ON business_records (br_newest_director(officers)) "
                         "WHERE officers IS NOT NULL")


async def _business_record_newest_director_index(conn: AsyncConnection) -> None:
    """The function behind the "New director" filter, and its index. Building the index on the live register takes minutes and would
    hold up writes, so on a big table it is built first without blocking anything, and this step then finds it done:
    docker compose exec postgres psql -U <user> -d <db> -c "CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_business_records_newest_director
    ON business_records (br_newest_director(officers)) WHERE officers IS NOT NULL;"
    Without the index the filter still works, as slowly as before."""
    if conn.dialect.name != "postgresql":
        return
    await conn.execute(text(NEWEST_DIRECTOR_FN))
    small = (await conn.execute(text(
        "SELECT COALESCE(MAX(reltuples), 0) < 200000 FROM pg_class WHERE relname = 'business_records'"))).scalar()
    if small:
        await conn.execute(text(f"CREATE INDEX IF NOT EXISTS {NEWEST_DIRECTOR_INDEX}"))
    else:
        logger.warning("ix_business_records_newest_director is not built here: build it CONCURRENTLY (see this step's note)")


async def _business_record_sic_text_trigram_index(conn: AsyncConnection) -> None:
    """The Find Leads box looks for a word in the name, the industry AND the official sector text
    (sic_text). The first two have trigram indexes (see _business_record_search_indexes); this one had
    none, so one unindexed part made a word like "cafe" scan the whole table in a big town and time out.

    On a big live table build it first without blocking anything, then restart the app (this step then
    finds it done): docker compose exec postgres psql -U <user> -d <db> -c "CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_business_records_sic_text_trgm ON business_records USING GIN (sic_text gin_trgm_ops);"
    """
    if conn.dialect.name != "postgresql":
        return
    try:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
    except Exception as err:
        logger.warning(f"Could not enable pg_trgm (sector search will fall back to a plain scan): {err}")
        return
    await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_business_records_sic_text_trgm ON business_records USING GIN (sic_text gin_trgm_ops)"))


async def _lead_account_custom_column(conn: AsyncConnection) -> None:
    """Saved Accounts keeps the extra columns a user chose to keep from an imported file."""
    await conn.execute(text("ALTER TABLE lead_accounts ADD COLUMN IF NOT EXISTS custom JSON"))


async def _live_registry_check_config(conn: AsyncConnection) -> None:
    """Teaches the company check how to read a live search hit from the two registers that can be
    asked directly (Companies House, Food Hygiene): which hit field is the name, status, and so on.
    Only adds what is missing; anything staff already set is left alone."""
    import json

    hits = {
        "ds_companies_house": {
            "search_field_map": {"name": "title", "registration_number": "company_number", "status": "company_status",
                                 "company_category": "company_type", "incorporation_date": "date_of_creation",
                                 "address": "address_snippet"},
        },
        "ds_food_hygiene": {
            "search_endpoint": "/Establishments", "search_param": "name", "search_items_path": "establishments",
            "search_extra_params": {"pageSize": "5"}, "test_query": "Tesco",
            "search_field_map": {"name": "BusinessName", "postcode": "PostCode", "industry": "BusinessType",
                                 "address": ["AddressLine1", "AddressLine2", "AddressLine3", "PostCode"]},
            "search_defaults": {"status": "Active"},  # the register lists food businesses currently registered
        },
    }
    for source_id, extra in hits.items():
        row = (await conn.execute(text("SELECT config FROM data_sources WHERE id = :i"), {"i": source_id})).first()
        if not row:
            continue
        config = row[0] if isinstance(row[0], dict) else json.loads(row[0] or "{}")
        for key, value in extra.items():
            config.setdefault(key, value)
        await conn.execute(text("UPDATE data_sources SET config = CAST(:c AS JSON) WHERE id = :i"),
                           {"c": json.dumps(config), "i": source_id})


async def _seed_companies_house_source(conn: AsyncConnection) -> None:
    """The first api-type DataSource -- a config row, not special-cased code (see
    data_source_connector.py). Picks up COMPANIES_HOUSE_API_KEY once, as a one-time convenience
    for whoever already has a key, so there's something to paste into the Data Sources screen
    straight away; from then on the saved row (editable there) is what's actually used, same as
    every other staff-entered key in this app."""
    import json
    import os
    import uuid

    exists = (await conn.execute(text("SELECT 1 FROM data_sources WHERE id = 'ds_companies_house'"))).first()
    if exists:
        return
    config = {
        "trust_tier": "verified_registry",
        "search_endpoint": "/search/companies",
        "search_param": "q",
        "search_items_path": "items",
        "id_field_from_search": "company_number",
        "profile_endpoint": "/company/{id}",
        # A real term the Test button searches for to prove the key actually works -- Tesco is a
        # real, stable UK-registered company, so a working key should always find it.
        "test_query": "Tesco",
        "field_map": {
            "name": "company_name",
            "registration_number": "company_number",
            "address": ["registered_office_address.address_line_1", "registered_office_address.locality",
                        "registered_office_address.postal_code"],
            "region": "registered_office_address.locality",
            "industry": "sic_codes",
            "status": "company_status",
            "company_category": "type",
            "incorporation_date": "date_of_creation",
        },
        # Officers and who actually controls the company -- one extra call each, only for a
        # specific company someone looked up (see fetch_profile), never for a whole bulk import.
        "officers_endpoint": "/company/{id}/officers",
        "officers_items_path": "items",
        "officers_field_map": {"name": "name", "role": "officer_role", "appointed_on": "appointed_on", "resigned_on": "resigned_on"},
        "psc_endpoint": "/company/{id}/persons-with-significant-control",
        "psc_items_path": "items",
        "psc_field_map": {"name": "name", "kind": "kind", "notified_on": "notified_on", "ceased_on": "ceased_on"},
        # Bulk path: their own free monthly full-dataset download (see data_source_connector.py's
        # discover_bulk_files/stream_bulk_rows) -- no API key needed for this file, no company
        # name ever typed; "Start a run" on this source just imports the whole thing.
        "bulk_index_url": "https://download.companieshouse.gov.uk/en_output.html",
        "bulk_link_pattern": r"BasicCompanyData-[\d-]+-part\d+_\d+\.zip",
        "bulk_field_map": {
            "name": ["CompanyName"],
            "registration_number": ["CompanyNumber"],
            "industry": ["SICCode.SicText_1"],
            "region": ["RegAddress.PostTown"],
            "address": ["RegAddress.AddressLine1", "RegAddress.PostTown", "RegAddress.PostCode"],
            "status": ["CompanyStatus"],
            "company_category": ["CompanyCategory"],
            "incorporation_date": ["IncorporationDate"],
        },
    }
    await conn.execute(text(
        "INSERT INTO data_sources (id, name, kind, base_url, auth_type, api_key, config, provides_fields, "
        "max_concurrent_requests, min_delay_ms, run_state, status, created_at, updated_at, updated_by) "
        "VALUES (:id, 'Companies House (UK)', 'api', 'https://api.company-information.service.gov.uk', "
        "'api_key_basic', :key, CAST(:config AS JSON), CAST(:fields AS JSON), 5, 200, 'idle', 'active', "
        "now(), now(), 'migration')"
    ), {
        "id": "ds_companies_house", "key": os.getenv("COMPANIES_HOUSE_API_KEY", "").strip(),
        "config": json.dumps(config),
        "fields": json.dumps(["name", "registration_number", "address", "region", "industry"]),
    })


async def _companies_house_test_query(conn: AsyncConnection) -> None:
    """The Companies House row seeded before test_query existed in its config has no way to
    prove a key works (the Test button needs a real search term) -- add it without touching
    anything staff may have already changed on that row."""
    import json

    row = (await conn.execute(text("SELECT config FROM data_sources WHERE id = 'ds_companies_house'"))).first()
    if not row:
        return
    config = row[0] if isinstance(row[0], dict) else json.loads(row[0] or "{}")
    if config.get("test_query"):
        return
    config["test_query"] = "Tesco"
    await conn.execute(text("UPDATE data_sources SET config = CAST(:c AS JSON) WHERE id = 'ds_companies_house'"), {"c": json.dumps(config)})


async def _companies_house_bulk_config(conn: AsyncConnection) -> None:
    """Adds the bulk-download fields (see _seed_companies_house_source) to a row seeded before
    they existed, without touching anything staff may have already changed on it."""
    import json

    row = (await conn.execute(text("SELECT config FROM data_sources WHERE id = 'ds_companies_house'"))).first()
    if not row:
        return
    config = row[0] if isinstance(row[0], dict) else json.loads(row[0] or "{}")
    if config.get("bulk_index_url"):
        return
    config["bulk_index_url"] = "https://download.companieshouse.gov.uk/en_output.html"
    config["bulk_link_pattern"] = r"BasicCompanyData-[\d-]+-part\d+_\d+\.zip"
    config["bulk_field_map"] = {
        "name": ["CompanyName"], "registration_number": ["CompanyNumber"],
        "industry": ["SICCode.SicText_1"], "region": ["RegAddress.PostTown"],
        "address": ["RegAddress.AddressLine1", "RegAddress.PostTown", "RegAddress.PostCode"],
    }
    await conn.execute(text("UPDATE data_sources SET config = CAST(:c AS JSON) WHERE id = 'ds_companies_house'"), {"c": json.dumps(config)})


async def _companies_house_people_fields(conn: AsyncConnection) -> None:
    """Officers and owners keep what the register publishes about them (nationality, occupation, country, birth year, what the owner controls),
    and a company's whole board is read, not the first 25. Rewrites the two field maps only where they still lack these fields, so a map
    staff have edited is left alone."""
    import json

    row = (await conn.execute(text("SELECT config FROM data_sources WHERE id = 'ds_companies_house'"))).first()
    if not row:
        return
    config = row[0] if isinstance(row[0], dict) else json.loads(row[0] or "{}")
    if "nationality" not in (config.get("officers_field_map") or {}):
        config["officers_endpoint"] = "/company/{id}/officers?items_per_page=100"
        config["officers_field_map"] = {
            "name": "name", "role": "officer_role", "appointed_on": "appointed_on", "resigned_on": "resigned_on",
            "nationality": "nationality", "occupation": "occupation", "country_of_residence": "country_of_residence",
            "born_year": "date_of_birth.year", "born_month": "date_of_birth.month", "appointments_link": "links.officer.appointments",
        }
    if "natures_of_control" not in str(config.get("psc_field_map") or ""):
        config["psc_endpoint"] = "/company/{id}/persons-with-significant-control?items_per_page=50"
        config["psc_field_map"] = {
            "name": "name", "kind": "kind", "notified_on": "notified_on", "ceased_on": "ceased_on",
            "nature_of_control": "natures_of_control", "nationality": "nationality", "country_of_residence": "country_of_residence",
            "born_year": "date_of_birth.year",
        }
    await conn.execute(text("UPDATE data_sources SET config = CAST(:c AS JSON) WHERE id = 'ds_companies_house'"), {"c": json.dumps(config)})


async def _business_record_people_checked(conn: AsyncConnection) -> None:
    """When a company's officers were last read from the registry, and the index the background people job walks (best-ranked first,
    only the companies not read yet). The column is added empty and instantly; the index takes a minute on a few million rows."""
    await conn.execute(text("ALTER TABLE business_records ADD COLUMN IF NOT EXISTS people_checked_at TIMESTAMP"))
    await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_business_records_people_todo ON business_records (rank_score DESC NULLS LAST) WHERE people_checked_at IS NULL"))
    await conn.execute(text("UPDATE business_records SET people_checked_at = now() WHERE officers IS NOT NULL AND people_checked_at IS NULL"))


async def _people_todo_index_with_id(conn: AsyncConnection) -> None:
    """Millions of companies share one rank_score, so the people job's "next unread, best-ranked first" lookup needs `id` in the index
    or it reads the whole tie (30 s per batch on 6.7M rows). Built in the background step of startup; takes a few minutes."""
    await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_business_records_people_todo2 ON business_records (rank_score DESC NULLS LAST, id) WHERE people_checked_at IS NULL"))


async def _journeys(conn: AsyncConnection) -> None:
    """Journeys: the email campaign engine plus manual steps, exit rules, tasks and a call brief. Columns are added empty; existing campaigns
    keep working as they were, and every existing step and person gets a step key so edits cannot move anyone."""
    add = {
        "email_campaigns": [("goal", "TEXT DEFAULT ''"), ("daily_cap", "INTEGER DEFAULT 0"), ("exit_rules", "JSON"), ("owner_id", "VARCHAR DEFAULT ''"),
                            ("tags", "JSON"), ("cc", "VARCHAR DEFAULT ''"), ("bcc", "VARCHAR DEFAULT ''"), ("one_at_a_time", "BOOLEAN DEFAULT TRUE"),
                            ("template_key", "VARCHAR DEFAULT ''")],
        "email_sequence_steps": [("step_key", "VARCHAR DEFAULT ''"), ("title", "VARCHAR DEFAULT ''"), ("notes", "TEXT DEFAULT ''"), ("goal", "TEXT DEFAULT ''"),
                                 ("voicemail", "VARCHAR DEFAULT 'hang_up'"), ("retries", "INTEGER DEFAULT 0"), ("retry_gap_hours", "INTEGER DEFAULT 24"),
                                 ("subject_b", "TEXT DEFAULT ''"), ("body_b", "TEXT DEFAULT ''")],
        "email_enrollments": [("current_step_key", "VARCHAR DEFAULT ''"), ("waiting_on", "VARCHAR DEFAULT ''"), ("waiting_since", "TIMESTAMP"),
                              ("finish_reason", "VARCHAR DEFAULT ''"), ("email_blocked", "BOOLEAN DEFAULT FALSE"), ("call_blocked", "BOOLEAN DEFAULT FALSE"),
                              ("variant", "VARCHAR DEFAULT 'a'"), ("retry_count", "INTEGER DEFAULT 0")],
        "prospects": [("call_brief", "TEXT DEFAULT ''")],
    }
    for table, cols in add.items():
        for col, ddl in cols:
            await conn.execute(text(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {col} {ddl}"))
    await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_email_sequence_steps_step_key ON email_sequence_steps (step_key)"))
    await conn.execute(text("UPDATE email_sequence_steps SET step_key = id WHERE COALESCE(step_key, '') = ''"))
    await conn.execute(text(
        "UPDATE email_enrollments e SET current_step_key = s.step_key FROM email_sequence_steps s "
        "WHERE s.campaign_id = e.campaign_id AND s.step_number = e.current_step AND COALESCE(e.current_step_key, '') = ''"))


async def _business_record_search_indexes(conn: AsyncConnection) -> None:
    """GIN trigram indexes so searching business_records (name/domain/reg number/industry/
    region/email/phone, all ILIKE '%term%') stays fast once there are millions of rows -- a plain
    btree index can't help a leading-wildcard search, pg_trgm's can. SQLite (tests) has no
    extensions, so this is skipped there rather than failing the whole startup."""
    if conn.dialect.name != "postgresql":
        return
    try:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
    except Exception as err:
        logger.warning(f"Could not enable pg_trgm (business_records search will fall back to a plain scan): {err}")
        return
    for col in ("name", "domain", "registration_number", "industry", "region", "email", "phone"):
        await conn.execute(text(
            f"CREATE INDEX IF NOT EXISTS ix_business_records_{col}_trgm ON business_records USING GIN ({col} gin_trgm_ops)"
        ))


async def _companies_house_more_fields(conn: AsyncConnection) -> None:
    """Adds status/category/incorporation-date mapping and officers/PSC endpoints to a row seeded
    before they existed -- see _seed_companies_house_source for what each one does. Never touches
    anything staff may have already changed on this row."""
    import json

    row = (await conn.execute(text("SELECT config FROM data_sources WHERE id = 'ds_companies_house'"))).first()
    if not row:
        return
    config = row[0] if isinstance(row[0], dict) else json.loads(row[0] or "{}")
    if config.get("officers_endpoint"):
        return
    config.setdefault("field_map", {}).update({
        "status": "company_status", "company_category": "type", "incorporation_date": "date_of_creation",
    })
    config["officers_endpoint"] = "/company/{id}/officers"
    config["officers_items_path"] = "items"
    config["officers_field_map"] = {"name": "name", "role": "officer_role", "appointed_on": "appointed_on", "resigned_on": "resigned_on"}
    config["psc_endpoint"] = "/company/{id}/persons-with-significant-control"
    config["psc_items_path"] = "items"
    config["psc_field_map"] = {"name": "name", "kind": "kind", "notified_on": "notified_on", "ceased_on": "ceased_on"}
    config.setdefault("bulk_field_map", {}).update({
        "status": ["CompanyStatus"], "company_category": ["CompanyCategory"], "incorporation_date": ["IncorporationDate"],
    })
    await conn.execute(text("UPDATE data_sources SET config = CAST(:c AS JSON) WHERE id = 'ds_companies_house'"), {"c": json.dumps(config)})


async def _business_record_more_fields(conn: AsyncConnection) -> None:
    """More of what a registry source actually publishes about a company, not just the handful
    of fields the first version mapped -- status/category/incorporation date (already sitting in
    the same bulk file being downloaded, free to add), and officers/significant-control (fetched
    per company on demand -- see data_source_connector.fetch_profile)."""
    for col, typ in (
        ("status", "VARCHAR DEFAULT ''"), ("company_category", "VARCHAR DEFAULT ''"),
        ("incorporation_date", "VARCHAR DEFAULT ''"), ("officers", "JSON"), ("significant_control", "JSON"),
    ):
        await conn.execute(text(f"ALTER TABLE business_records ADD COLUMN IF NOT EXISTS {col} {typ}"))


async def _business_record_search_columns(conn: AsyncConnection) -> None:
    """The columns the Apollo-style filters search on (see BusinessRecord). Added empty and
    instant -- nothing is rewritten here, and no existing column is touched. Filling them for the
    rows already imported is a separate, resumable job (scripts/backfill_business_records.py), so
    a multi-million-row update never blocks the app starting up."""
    for col, typ in (
        ("sic_text", "VARCHAR"), ("sic_codes", "VARCHAR"), ("postcode", "VARCHAR"),
        ("incorporated_on", "DATE"), ("size_band", "VARCHAR"),
    ):
        await conn.execute(text(f"ALTER TABLE business_records ADD COLUMN IF NOT EXISTS {col} {typ}"))


async def _business_record_rank_score(conn: AsyncConnection) -> None:
    """The one number Find Leads sorts by (see BusinessRecord.rank_score). Added empty and instant; filling it
    for the rows already imported, and its index, are part of scripts/backfill_business_records.py --ranking."""
    await conn.execute(text("ALTER TABLE business_records ADD COLUMN IF NOT EXISTS rank_score INTEGER"))


async def _clear_directory_websites(conn: AsyncConnection) -> None:
    """A saved company whose "website" is really a register, directory or rating page (open.endole.co.uk) got it from an earlier
    lookup that did not check. A company's own site is never one of those, so the address is cleared; a new check can find the real one."""
    from app.services.site_check import is_listing_host

    rows = (await conn.execute(text("SELECT id, name, website FROM lead_accounts WHERE website IS NOT NULL AND website <> ''"))).all()
    for acc_id, name, website in rows:
        if is_listing_host(website, name or ""):
            await conn.execute(text("UPDATE lead_accounts SET website = '', domain = '' WHERE id = :i"), {"i": acc_id})


async def _companies_house_search_fields(conn: AsyncConnection) -> None:
    """Teaches the Companies House bulk import to fill the search columns on every future run
    (all four SIC descriptions, the postcode, and the filed-accounts category the size band comes
    from). Only adds map entries; anything staff already set is left alone."""
    import json

    row = (await conn.execute(text("SELECT config FROM data_sources WHERE id = 'ds_companies_house'"))).first()
    if not row:
        return
    config = row[0] if isinstance(row[0], dict) else json.loads(row[0] or "{}")
    bulk_map = config.setdefault("bulk_field_map", {})
    bulk_map.setdefault("sic_text", [f"SICCode.SicText_{i}" for i in range(1, 5)])
    bulk_map.setdefault("postcode", ["RegAddress.PostCode"])
    bulk_map.setdefault("accounts_category", ["Accounts.AccountCategory"])
    await conn.execute(text("UPDATE data_sources SET config = CAST(:c AS JSON) WHERE id = 'ds_companies_house'"), {"c": json.dumps(config)})


async def _seed_open_data_sources(conn: AsyncConnection) -> None:
    """Three free UK registers, ready to start from Platform Keys > Data Sources (nothing runs until
    staff press Start). Each mapping was checked against the publisher's real file or API response:

      * CQC directory (care homes, clinics, dentists, GPs): a CSV whose link changes every month,
        found fresh from the publisher's page. Locations have no company number, so a row is matched
        to other sources by name + postcode.
      * Charity Commission register (England & Wales): one big JSON ZIP. A charity that is also a
        company is stored under its company number, so it merges into its Companies House row and adds
        the phone, email and website to it; other charities get their own CC- number.
      * Food Standards Agency hygiene ratings (restaurants, cafes, takeaways, shops): a no-key JSON API
        read one local authority at a time.

    A source only fills gaps on a company another source already described (see bulk_upsert), so none
    of them can overwrite Companies House's name, status or address. Skipped if a row already exists."""
    import json

    sources = {
        "ds_cqc": ("CQC care directory (England)", "https://www.cqc.org.uk", "none", 500, {
            "trust_tier": "verified_registry",
            "bulk_index_url": "https://www.cqc.org.uk/about-us/transparency/using-cqc-data",
            "bulk_link_pattern": r"https://www\.cqc\.org\.uk/system/files/[0-9-]+/[A-Za-z0-9_]*CQC_directory\.csv",
            "bulk_field_map": {
                "name": ["Name"], "address": ["Address", "Postcode"], "postcode": ["Postcode"], "phone": ["Phone number"],
                "website": ["Service's website (if available)"], "industry": ["Service types"],
                "region": ["Local authority"], "description": ["Specialisms/services"],
            },
            "bulk_defaults": {"status": "Active"},  # the directory lists active registered locations only
            "bulk_uk_phone": True,
            "bulk_match_companies": True,  # joins the Companies House company with its name at its postcode (bulk_upsert)
        }),
        "ds_charity_commission": ("Charity Commission register (England & Wales)", "https://register-of-charities.charitycommission.gov.uk", "none", 500, {
            "trust_tier": "verified_registry",
            "bulk_file_urls": ["https://ccewuksprdoneregsadata1.blob.core.windows.net/data/json/publicextract.charity.zip"],
            "bulk_field_map": {
                "name": ["charity_name"], "company_number": ["charity_company_registration_number"],
                "charity_number": ["registered_charity_number"], "linked_number": ["linked_charity_number"],
                "status": ["charity_registration_status"], "incorporation_date": ["date_of_registration"],
                "address": ["charity_contact_address1", "charity_contact_address2", "charity_contact_address3",
                            "charity_contact_address4", "charity_contact_address5", "charity_contact_postcode"],
                "postcode": ["charity_contact_postcode"], "phone": ["charity_contact_phone"], "email": ["charity_contact_email"],
                "website": ["charity_contact_web"], "description": ["charity_activities"],
            },
            "bulk_registration": [
                {"field": "company_number", "pad": 8},
                {"fields": ["charity_number", "linked_number"], "prefix": "CC-", "joiner": "-"},
                {"field": "charity_number", "prefix": "CC-"},
            ],
            "bulk_value_map": {"status": {"Registered": "Active"}},
            "bulk_defaults": {"industry": "Charity", "company_category": "Registered charity"},
        }),
        "ds_food_hygiene": ("Food Hygiene Ratings (FSA)", "https://api.ratings.food.gov.uk", "none", 300, {
            "trust_tier": "verified_registry",
            "headers": {"x-api-version": "2", "accept": "application/json"},
            "bulk_paged_url": "https://api.ratings.food.gov.uk/Establishments?localAuthorityId={key}&pageNumber={page}&pageSize=5000",
            "bulk_page_size": 5000,
            "bulk_keys_url": "https://api.ratings.food.gov.uk/Authorities/basic",
            "bulk_keys_path": "authorities", "bulk_key_field": "LocalAuthorityId",
            "bulk_items_path": "establishments",
            "bulk_field_map": {
                "name": ["BusinessName"], "industry": ["BusinessType"], "postcode": ["PostCode"], "phone": ["Phone"],
                "region": ["LocalAuthorityName"],
                "address": ["AddressLine1", "AddressLine2", "AddressLine3", "AddressLine4", "PostCode"],
            },
            "bulk_defaults": {"status": "Active"},  # the register lists food businesses currently registered
        }),
        # Employers with 250+ staff report their headcount band every year. The oldest year is read first so the newest wins.
        # ResponsiblePerson names an individual and is not kept.
        "ds_gender_pay_gap": ("Gender Pay Gap Service (employer size)", "https://gender-pay-gap.service.gov.uk", "none", 500, {
            "trust_tier": "verified_registry",
            "bulk_file_urls": ["https://gender-pay-gap.service.gov.uk/viewing/download-data/2024",
                               "https://gender-pay-gap.service.gov.uk/viewing/download-data/2025"],
            "bulk_field_map": {
                "name": ["CurrentName", "EmployerName"], "company_number": ["CompanyNumber"], "postcode": ["PostCode"],
                "address": ["Address"], "employee_estimate": ["EmployerSize"],
            },
            "bulk_registration": [{"field": "company_number", "pad": 8}],
            "bulk_drop_fields": ["ResponsiblePerson"],
        }),
    }
    for source_id, (name, base_url, auth, delay, config) in sources.items():
        if (await conn.execute(text("SELECT 1 FROM data_sources WHERE id = :i"), {"i": source_id})).first():
            continue
        await conn.execute(text(
            "INSERT INTO data_sources (id, name, kind, base_url, auth_type, api_key, config, provides_fields, "
            "max_concurrent_requests, min_delay_ms, run_state, status, created_at, updated_at, updated_by) "
            "VALUES (:id, :name, 'api', :base, :auth, '', CAST(:config AS JSON), CAST(:fields AS JSON), 1, :delay, "
            "'idle', 'active', now(), now(), 'migration')"
        ), {"id": source_id, "name": name, "base": base_url, "auth": auth, "delay": delay, "config": json.dumps(config),
            "fields": json.dumps(["name", "address", "postcode", "phone", "website", "industry"])})


_OGL = "Open Government Licence v3.0"
_SOURCE_NOTES = {
    "ds_companies_house": {"licence": _OGL, "attribution": "Contains public sector information from Companies House.", "personal_data": True},
    "ds_cqc": {"licence": _OGL, "attribution": "Care Quality Commission directory of registered locations.", "personal_data": False,
               "manual_upload_note": "CQC blocks automated downloads. Download the monthly directory CSV in a browser and upload it here."},
    "ds_charity_commission": {"licence": _OGL, "attribution": "Charity Commission for England and Wales register of charities.", "personal_data": True},
    "ds_food_hygiene": {"licence": _OGL, "attribution": "Food Standards Agency food hygiene ratings.", "personal_data": True},  # sole traders are people
    "ds_gender_pay_gap": {"licence": _OGL, "attribution": "Gender Pay Gap Service, UK Government (employer size band).", "personal_data": False},
}


async def _open_data_notes_and_pay_gap(conn: AsyncConnection) -> None:
    """Adds the Gender Pay Gap source, and records on each seeded source its licence, the credit it asks for, and whether its rows
    can name people. The public notice (/api/legal/business-data) lists the credits, and the Data Sources screen shows them."""
    import json

    await _seed_open_data_sources(conn)
    for source_id, notes in _SOURCE_NOTES.items():
        row = (await conn.execute(text("SELECT config FROM data_sources WHERE id = :i"), {"i": source_id})).first()
        if not row:
            continue
        config = row[0] if isinstance(row[0], dict) else json.loads(row[0] or "{}")
        for key, value in notes.items():
            config.setdefault(key, value)
        await conn.execute(text("UPDATE data_sources SET config = CAST(:c AS JSON) WHERE id = :i"), {"c": json.dumps(config), "i": source_id})


_ODS_COLUMNS = ["Organisation Code", "Name", "National Grouping", "High Level Health Geography", "Address Line 1", "Address Line 2",
                "Address Line 3", "Address Line 4", "Address Line 5", "Postcode", "Open Date", "Close Date", "Status Code",
                "Organisation Sub-Type Code", "Parent Organisation Code", "Join Parent Date", "Left Parent Date", "Contact Telephone Number",
                "Null 19", "Null 20", "Null 21", "Amended Record Indicator", "Null 23", "Current Care Organisation", "Null 25",
                "Prescribing Setting", "Null 27"]


async def _more_open_registers(conn: AsyncConnection) -> None:
    """Three more free UK registers (plan 14), ready to start from the staff portal's Data Sources (nothing runs until staff press Start).
    Each mapping was checked against the publisher's real file on 2026-11-27:

      * ICO register of fee payers: every organisation and sole trader that pays the data protection fee (about 1.47 million rows),
        one ZIP of CSV published daily, its dated link found fresh on the ICO's page. The data protection officer's name, e-mail,
        phone and address are named people's details and are never kept.
      * Scottish Charity Regulator (OSCR): every Scottish charity (about 25,000), one ZIP behind a fixed link.
      * NHS organisation data (ODS): GP practices, dental practices and pharmacies in England, three CSVs with no header row. Only
        active ones are kept, and from the GP file only GP practices (prescribing setting RO76), not clinics or out-of-hours services.

    Each fills gaps on a company another source already described, matched by name and postcode (see bulk_upsert)."""
    import json

    sources = {
        "ds_ico": ("ICO register of fee payers", "https://ico.org.uk", {
            "trust_tier": "verified_registry",
            "bulk_index_url": "https://ico.org.uk/about-the-ico/what-we-do/register-of-fee-payers/download-the-register/",
            "bulk_link_pattern": r"/media2/[A-Za-z0-9]+/register-of-data-controllers-\d{4}-\d{2}-\d{2}\.zip",
            "bulk_field_map": {
                "name": ["Organisation_name"], "ico_number": ["Registration_number"],
                "address": ["Organisation_address_line_1", "Organisation_address_line_2", "Organisation_address_line_3",
                            "Organisation_address_line_4", "Organisation_address_line_5", "Organisation_postcode"],
                "postcode": ["Organisation_postcode"], "trading_names": ["Trading_names"],
            },
            "bulk_registration": [{"field": "ico_number", "prefix": "ICO-"}],
            "bulk_match_companies": True,  # a limited company joins its Companies House record (step 2026_12_16 sets it where this already ran)
            "bulk_defaults": {"status": "Active"},
            "bulk_drop_fields": ["DPO_or_Person_responsible_for_DP_Title", "DPO_or_Person_responsible_for_DP_First_name",
                                 "DPO_or_Person_responsible_for_DP_Last_name", "DPO_or_Person_responsible_for_DP_Email",
                                 "DPO_or_Person_responsible_for_DP_Phone", "DPO_or_Person_responsible_for_DP_Address_line_1",
                                 "DPO_or_Person_responsible_for_DP_Address_line_2", "DPO_or_Person_responsible_for_DP_Address_line_3",
                                 "DPO_or_Person_responsible_for_DP_Address_line_4", "DPO_or_Person_responsible_for_DP_Address_line_5",
                                 "DPO_or_Person_responsible_for_DP_Postcode"],
            "licence": _OGL, "attribution": "Information Commissioner's Office register of fee payers.", "personal_data": True,
        }),
        "ds_oscr": ("Scottish Charity Register (OSCR)", "https://www.oscr.org.uk", {
            "trust_tier": "verified_registry",
            "bulk_file_urls": ["https://www.oscr.org.uk/download/charity-register"],
            "bulk_field_map": {
                "name": ["Charity Name"], "charity_number": ["Charity Number"], "status": ["Charity Status"],
                "incorporation_date": ["Registered Date"], "address": ["Principal Office/Trustees Address", "Postcode"],
                "postcode": ["Postcode"], "website": ["Website"], "region": ["Main Operating Location"],
                "description": ["What the charity is set up to do and how it does this"],
            },
            "bulk_registration": [{"field": "charity_number"}],  # already unique: SC000001
            "bulk_value_map": {"status": {"Not Submitted": "Active", "Not Monitored": "Active"}},  # late accounts, still registered
            "bulk_defaults": {"industry": "Charity", "company_category": "Registered charity (Scotland)"},
            "licence": _OGL, "attribution": "Scottish Charity Regulator, Scottish Charity Register.", "personal_data": True,
        }),
        "ds_nhs_ods": ("NHS GP practices, dentists and pharmacies (England)", "https://www.odsdatasearchandexport.nhs.uk", {
            "trust_tier": "verified_registry",
            "bulk_file_urls": ["https://www.odsdatasearchandexport.nhs.uk/api/getReport?report=epraccur",
                               "https://www.odsdatasearchandexport.nhs.uk/api/getReport?report=egdpprac",
                               "https://www.odsdatasearchandexport.nhs.uk/api/getReport?report=edispensary"],
            "bulk_column_names": _ODS_COLUMNS,
            "bulk_field_map": {
                "name": ["Name"], "ods_code": ["Organisation Code"],
                "address": ["Address Line 1", "Address Line 2", "Address Line 3", "Address Line 4", "Address Line 5", "Postcode"],
                "postcode": ["Postcode"], "phone": ["Contact Telephone Number"],
            },
            "bulk_registration": [{"field": "ods_code", "prefix": "NHS-"}],
            "bulk_only": {"Status Code": ["ACTIVE"]},
            "bulk_defaults": {"status": "Active"},
            "bulk_per_file": {
                "epraccur": {"bulk_only": {"Status Code": ["ACTIVE"], "Prescribing Setting": ["RO76"]},
                             "bulk_defaults": {"status": "Active", "industry": "GP practice"}},
                "egdpprac": {"bulk_defaults": {"status": "Active", "industry": "Dental practice"}},
                "edispensary": {"bulk_defaults": {"status": "Active", "industry": "Pharmacy"}},
            },
            "licence": _OGL, "attribution": "Contains NHS organisation data (ODS), NHS England.", "personal_data": True,
        }),
    }
    for source_id, (name, base_url, config) in sources.items():
        if (await conn.execute(text("SELECT 1 FROM data_sources WHERE id = :i"), {"i": source_id})).first():
            continue
        await conn.execute(text(
            "INSERT INTO data_sources (id, name, kind, base_url, auth_type, api_key, config, provides_fields, "
            "max_concurrent_requests, min_delay_ms, run_state, status, created_at, updated_at, updated_by) "
            "VALUES (:id, :name, 'api', :base, 'none', '', CAST(:config AS JSON), CAST(:fields AS JSON), 1, 500, "
            "'idle', 'active', now(), now(), 'migration')"
        ), {"id": source_id, "name": name, "base": base_url, "config": json.dumps(config),
            "fields": json.dumps(["name", "address", "postcode"] + (["phone"] if source_id == "ds_nhs_ods" else [])
                                 + (["website"] if source_id == "ds_oscr" else []))})


async def _bcorp_register(conn: AsyncConnection) -> None:
    """B Lab's public impact dataset as a register on the Data Sources screen. It carries no company number or postcode, so it is not
    matched to Companies House; each row keeps B Lab's own id. Column names are B Lab's published ones, to be confirmed with Preview on the
    first upload. Starts in folder mode (upload the file); a download link set in the source's config makes the weekly refresh fetch it."""
    import json

    if (await conn.execute(text("SELECT 1 FROM data_sources WHERE id = 'ds_bcorp'"))).first():
        return
    config = {
        "trust_tier": "verified_registry",
        "bulk_mode": "folder",
        "bulk_field_map": {
            "name": ["company_name", "Company Name", "name"], "bcorp_id": ["company_id", "Company ID", "id"],
            "website": ["website", "Website"], "region": ["city", "City"], "industry": ["industry", "Industry", "sector", "Sector"],
            "status": ["current_status", "Current Status", "status"],
            "description": ["description", "Description"], "country": ["country", "Country"],
        },
        "bulk_registration": [{"field": "bcorp_id", "prefix": "BCORP-"}, {"field": "name", "prefix": "BCORP-"}],
        "bulk_value_map": {"status": {"Certified": "Active", "certified": "Active", "Decertified": "Inactive", "decertified": "Inactive"}},
        "bulk_defaults": {"company_category": "Certified B Corporation"},
        "licence": "B Lab public data sharing", "attribution": "B Lab Global, B Corp public impact dataset.", "personal_data": False,
    }
    await conn.execute(text(
        "INSERT INTO data_sources (id, name, kind, base_url, auth_type, api_key, config, provides_fields, "
        "max_concurrent_requests, min_delay_ms, run_state, status, created_at, updated_at, updated_by) "
        "VALUES ('ds_bcorp', 'B Corp (B Lab public data)', 'api', 'https://www.bcorporation.net', 'none', '', CAST(:config AS JSON), "
        "CAST(:fields AS JSON), 1, 500, 'idle', 'active', now(), now(), 'migration')"
    ), {"config": json.dumps(config), "fields": json.dumps(["name", "website", "industry"])})


async def _bcorp_drop_certified_date(conn: AsyncConnection) -> None:
    import json

    row = (await conn.execute(text("SELECT config FROM data_sources WHERE id = 'ds_bcorp'"))).first()
    if not row:
        return
    config = row[0] if isinstance(row[0], dict) else json.loads(row[0] or "{}")
    config.get("bulk_field_map", {}).pop("incorporation_date", None)
    await conn.execute(text("UPDATE data_sources SET config = CAST(:c AS JSON) WHERE id = 'ds_bcorp'"), {"c": json.dumps(config)})


async def _business_record_owners_snapshot_on(conn: AsyncConnection) -> None:
    await conn.execute(text("ALTER TABLE business_records ADD COLUMN IF NOT EXISTS owners_snapshot_on DATE"))


REGISTRY_TODO_INDEX = ("ix_business_records_registry_todo ON business_records (rank_score DESC NULLS LAST, id) WHERE registry_read_at IS NULL")


async def _business_record_registry_read(conn: AsyncConnection) -> None:
    """The full-read job's queue, best-ranked first. On a big store build it by hand without blocking the app:
    CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_business_records_registry_todo ON business_records (rank_score DESC NULLS LAST, id) WHERE registry_read_at IS NULL;"""
    await conn.execute(text("ALTER TABLE business_records ADD COLUMN IF NOT EXISTS registry_read_at TIMESTAMP"))
    if conn.dialect.name != "postgresql":
        return
    small = (await conn.execute(text(
        "SELECT COALESCE(MAX(reltuples), 0) < 200000 FROM pg_class WHERE relname = 'business_records'"))).scalar()
    if small:
        await conn.execute(text(f"CREATE INDEX IF NOT EXISTS {REGISTRY_TODO_INDEX}"))
    else:
        logger.warning("ix_business_records_registry_todo is not built here: build it CONCURRENTLY (see this step's note)")


async def _social_account_expiry(conn: AsyncConnection) -> None:
    await conn.execute(text("ALTER TABLE social_accounts ADD COLUMN IF NOT EXISTS expires_at TIMESTAMP"))


async def _operator_profile_details(conn: AsyncConnection) -> None:
    await conn.execute(text("ALTER TABLE operators ADD COLUMN IF NOT EXISTS profile JSON"))
    await conn.execute(text("ALTER TABLE operators ADD COLUMN IF NOT EXISTS avatar_file VARCHAR"))


async def _mailbox_mail_state(conn: AsyncConnection) -> None:
    await conn.execute(text("ALTER TABLE email_mailboxes ADD COLUMN IF NOT EXISTS mail_state JSON"))
    await conn.execute(text("ALTER TABLE email_mailboxes ADD COLUMN IF NOT EXISTS mail_synced_at TIMESTAMP"))


async def _api_key_mailboxes(conn: AsyncConnection) -> None:
    await conn.execute(text("ALTER TABLE api_keys ADD COLUMN IF NOT EXISTS mailbox_ids JSON"))


async def _org_referred_by_partner(conn: AsyncConnection) -> None:
    await conn.execute(text("ALTER TABLE organizations ADD COLUMN IF NOT EXISTS referred_by_partner_id VARCHAR"))
    await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_organizations_referred_by_partner_id ON organizations (referred_by_partner_id)"))


async def _org_brand(conn: AsyncConnection) -> None:
    await conn.execute(text("ALTER TABLE organizations ADD COLUMN IF NOT EXISTS brand_id VARCHAR"))
    await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_organizations_brand_id ON organizations (brand_id)"))


async def _embed_links_and_ledger_stamps(conn: AsyncConnection) -> None:
    await conn.execute(text("ALTER TABLE partner_links ADD COLUMN IF NOT EXISTS external_id VARCHAR DEFAULT ''"))
    await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_partner_links_external_id ON partner_links (external_id)"))
    await conn.execute(text("ALTER TABLE credit_ledger ADD COLUMN IF NOT EXISTS partner_id VARCHAR"))
    await conn.execute(text("ALTER TABLE credit_ledger ADD COLUMN IF NOT EXISTS payer_org_id VARCHAR"))
    await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_credit_ledger_partner_id ON credit_ledger (partner_id)"))


async def _credit_user_and_caps(conn: AsyncConnection) -> None:
    """Who spent each credit line (older lines stay blank = unknown) and an optional monthly limit per person."""
    await conn.execute(text("ALTER TABLE credit_ledger ADD COLUMN IF NOT EXISTS user_id VARCHAR"))
    await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_credit_ledger_org_user_time ON credit_ledger (org_id, user_id, created_at)"))
    await conn.execute(text("ALTER TABLE operators ADD COLUMN IF NOT EXISTS monthly_cap INTEGER"))


async def _operator_daily_cap(conn: AsyncConnection) -> None:
    await conn.execute(text("ALTER TABLE operators ADD COLUMN IF NOT EXISTS daily_cap INTEGER"))
    await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_audit_log_action_time ON audit_log (action, created_at)"))


async def _partner_embed_theme(conn: AsyncConnection) -> None:
    await conn.execute(text("ALTER TABLE partners ADD COLUMN IF NOT EXISTS theme JSON"))


async def _partner_secret_key(conn: AsyncConnection) -> None:
    await conn.execute(text("ALTER TABLE partners ADD COLUMN IF NOT EXISTS secret_hash VARCHAR DEFAULT ''"))
    await conn.execute(text("ALTER TABLE partners ADD COLUMN IF NOT EXISTS secret_prefix VARCHAR DEFAULT ''"))


async def _partner_welcome_credits(conn: AsyncConnection) -> None:
    await conn.execute(text("ALTER TABLE partners ADD COLUMN IF NOT EXISTS welcome_credits INTEGER DEFAULT 0"))
    await conn.execute(text("ALTER TABLE partners ADD COLUMN IF NOT EXISTS welcome_wallet VARCHAR DEFAULT 'leadgen'"))


async def _partner_admin_screens(conn: AsyncConnection) -> None:
    await conn.execute(text("ALTER TABLE partners ADD COLUMN IF NOT EXISTS allow_admin_screens BOOLEAN DEFAULT FALSE"))


async def _eligibility_and_consent(conn: AsyncConnection) -> None:
    """Phase 0 of the email rules: who may get email (worked out from the register), recorded consent, the approval
    queue switch, and the retention flag. The two new tables come from create_all. Existing organisations keep sending
    as they do (approval off); organisations that sign up from now on start with approval on."""
    # A step that cannot get its table lock in 5 seconds fails and is retried at the next start, instead of queueing behind a long query
    # and blocking every read and write on the table behind it. The three CREATE INDEX statements below are not CONCURRENTLY (that cannot
    # run in this transaction): they block writes to lead_accounts while they build, which is short at today's table size.
    await conn.execute(text("SET LOCAL lock_timeout = '5s'"))
    for col, kind in (("consent_id", "VARCHAR DEFAULT ''"), ("eligibility", "VARCHAR DEFAULT ''"), ("eligibility_note", "JSON"),
                      ("retention_flagged_at", "TIMESTAMP"), ("researched_by", "VARCHAR DEFAULT ''")):
        await conn.execute(text(f"ALTER TABLE lead_accounts ADD COLUMN IF NOT EXISTS {col} {kind}"))
    await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_lead_accounts_eligibility ON lead_accounts (eligibility)"))
    await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_lead_accounts_consent_id ON lead_accounts (consent_id)"))
    await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_lead_accounts_retention_flagged_at ON lead_accounts (retention_flagged_at)"))
    await conn.execute(text("ALTER TABLE email_campaigns ADD COLUMN IF NOT EXISTS approval_required BOOLEAN DEFAULT FALSE"))
    await conn.execute(text("ALTER TABLE company_profile ADD COLUMN IF NOT EXISTS send_approval BOOLEAN DEFAULT FALSE"))


async def _icp_and_register_dates(conn: AsyncConnection) -> None:
    """Phase 1: the ideal customer on the company profile, and the register's filing dates as columns. Every column is added
    empty, with no default, so it is instant even on millions of rows. Filling the dates for rows already imported, and their
    indexes (built CONCURRENTLY), is scripts/backfill_register_dates.py; new imports fill them as they load."""
    await conn.execute(text("SET LOCAL lock_timeout = '5s'"))  # fail fast and retry next start rather than queue behind a long query on business_records
    await conn.execute(text("ALTER TABLE company_profile ADD COLUMN IF NOT EXISTS icp JSON"))
    for col in ("accounts_due_on", "last_accounts_on", "confstmt_due_on", "last_confstmt_on"):
        await conn.execute(text(f"ALTER TABLE business_records ADD COLUMN IF NOT EXISTS {col} DATE"))


async def _ensure_fsb_demo_operator(conn: AsyncConnection) -> None:
    """Superseded by _ensure_fsb_demo_account: that first version put the demo admin in the platform's own organisation. Kept as a
    recorded no-op so databases that already applied it do not run it again."""


async def _ensure_fsb_demo_account(conn: AsyncConnection) -> None:
    """Retired: it made the FSB demo organisation and its logins with passwords written in the code. Kept as a recorded no-op so the step
    names stay in schema_migrations; a new database gets no FSB organisation and no login made by code (plan 12, B6)."""


async def _fsb_all_postcodes(conn: AsyncConnection) -> None:
    """FSB covers every postcode: clears the BN-only lock the first demo brand carried (savepointed, never stops the startup)."""
    try:
        async with conn.begin_nested():
            from app.services import fsb_demo

            await fsb_demo.open_up_postcodes(conn)
    except Exception as err:
        logger.warning(f"FSB postcode lock was not cleared: {err}")


async def _fsb_no_free_credits(conn: AsyncConnection) -> None:
    """The FSB demo buys its credits like any customer: takes back the free starter credits and shows the balance (savepointed)."""
    try:
        async with conn.begin_nested():
            from app.services import fsb_demo

            await fsb_demo.remove_starter_credits(conn)
    except Exception as err:
        logger.warning(f"FSB starter credits were not taken back: {err}")


async def _fsb_becomes_real_company(conn: AsyncConnection) -> None:
    """The FSB organisation stops being a demo: "Federation of Small Businesses (demo)" becomes "Federation of Small Businesses" (see
    services/fsb_demo.become_real_company). Users, roles, data and credits stay as they are. Savepointed, never stops the startup."""
    try:
        async with conn.begin_nested():
            from app.services import fsb_demo

            await fsb_demo.become_real_company(conn)
    except Exception as err:
        logger.warning(f"FSB organisation was not renamed: {err}")


async def _operator_username_unique(conn: AsyncConnection) -> None:
    """One account per sign-in name across every company (it was unique only within a company, and sign-in took the first match).
    Savepointed: if older data already holds a duplicate, the index is skipped and sign-in still refuses the shared name (api/auth.py)."""
    try:
        async with conn.begin_nested():
            await conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS uq_operators_username_ci ON operators (lower(username))"))
    except Exception as err:
        logger.warning(f"Usernames are not unique across companies yet, so the index was not made: {err}")


async def _provider_price_billing(conn: AsyncConnection) -> None:
    """Whether a lookup vendor charges only for a find (per_find, what the cost has always assumed) or for every search (per_search)."""
    await conn.execute(text("ALTER TABLE provider_prices ADD COLUMN IF NOT EXISTS billing VARCHAR DEFAULT 'per_find'"))


async def _per_request_lookups(conn: AsyncConnection) -> None:
    """Web search, Google Places, the Telnyx number lookup and TPS screening charge for every request, found or not: say so on Model
    Pricing (the e-mail finders stay per find, which is how their plans charge)."""
    await conn.execute(text("UPDATE provider_prices SET billing = 'per_search' WHERE kind = 'lookup' "
                            "AND provider IN ('tavily', 'google_places', 'telnyx_lookup', 'provero_tps') AND coalesce(billing, 'per_find') = 'per_find'"))


async def _billing_plan_rules(conn: AsyncConnection) -> None:
    """What a plan includes and its fair-use cost cap (services/plan_rules.py). Empty means every provider and no cap."""
    await conn.execute(text("ALTER TABLE billing_plans ADD COLUMN IF NOT EXISTS rules JSON"))


async def _organization_policy(conn: AsyncConnection) -> None:
    """Each company's own rules (services/tenant_policy.py), combined with its brand's. Empty means no company rules."""
    await conn.execute(text("ALTER TABLE organizations ADD COLUMN IF NOT EXISTS policy JSON"))


async def _operator_data_scope(conn: AsyncConnection) -> None:
    """One row per user the admin narrowed (areas, export, Google). A missing row means no personal limit. create_all makes the table on a
    fresh database; this covers one that predates it. Row-level security is added by ensure_tenancy (the table is in TENANT_TABLES)."""
    await conn.execute(text(
        "CREATE TABLE IF NOT EXISTS operator_data_scope ("
        "operator_id VARCHAR PRIMARY KEY REFERENCES operators(id) ON DELETE CASCADE, org_id VARCHAR, districts JSON NOT NULL DEFAULT '[]', "
        "allow_export BOOLEAN NOT NULL DEFAULT TRUE, allow_google BOOLEAN NOT NULL DEFAULT TRUE, updated_by VARCHAR DEFAULT '', updated_at TIMESTAMP)"))


async def _role_is_active(conn: AsyncConnection) -> None:
    """Roles get an on/off switch. Savepointed: a problem here is logged and never stops the startup."""
    try:
        async with conn.begin_nested():
            await conn.execute(text("ALTER TABLE roles ADD COLUMN IF NOT EXISTS is_active BOOLEAN NOT NULL DEFAULT TRUE"))
    except Exception as err:
        logger.warning(f"roles.is_active was not added: {err}")


async def _session_method(conn: AsyncConnection) -> None:
    """How each sign-in began (password or Google), so a company that switches a method off also ends the sessions it started."""
    await conn.execute(text("ALTER TABLE auth_sessions ADD COLUMN IF NOT EXISTS method VARCHAR DEFAULT ''"))


async def _fsb_brand_account_link(conn: AsyncConnection) -> None:
    """The FSB sidebar badge used to be chosen by a list of usernames in the frontend (isFsbAccount). It is now the brand's own setting,
    theme.accountLink; this gives the FSB brand the link it showed before. Only when the brand exists and has no link yet."""
    row = (await conn.execute(text("SELECT theme FROM brands WHERE id = 'brd_fsb'"))).first()
    if row is None:
        return
    theme = row[0] if isinstance(row[0], dict) else {}
    if theme.get("accountLink"):
        return
    theme = {**theme, "accountLink": {"url": "https://account.fsb.org.uk/", "label": "Federation of Small Businesses"}}
    await conn.execute(text("UPDATE brands SET theme = CAST(:t AS JSON) WHERE id = 'brd_fsb'"), {"t": json.dumps(theme)})


async def _org_exclusion_rules(conn: AsyncConnection) -> None:
    """The organisations' own exclusion rules (services/org_rules.py). create_all makes the table on a fresh database; this covers one that
    predates it. Row-level security is added by ensure_tenancy (the table is in TENANT_TABLES)."""
    await conn.execute(text(
        "CREATE TABLE IF NOT EXISTS org_exclusion_rules ("
        "id VARCHAR PRIMARY KEY, org_id VARCHAR, kind VARCHAR NOT NULL, value VARCHAR NOT NULL DEFAULT '', mode VARCHAR NOT NULL DEFAULT 'exclude', "
        "label VARCHAR DEFAULT '', enabled BOOLEAN NOT NULL DEFAULT TRUE, created_by VARCHAR DEFAULT '', created_at TIMESTAMP, updated_at TIMESTAMP, "
        "CONSTRAINT uq_org_exclusion_rule UNIQUE (org_id, kind, value, mode), "
        "CONSTRAINT ck_org_exclusion_kind CHECK (kind IN ('sic','company_type','name_word','category','postcode','company_number','charity_register','status_only','ch_number_only')), "
        "CONSTRAINT ck_org_exclusion_mode CHECK (mode IN ('exclude','keep')), "
        "CONSTRAINT ck_org_exclusion_keep_kind CHECK (mode = 'exclude' OR kind = 'name_word'), "
        "CONSTRAINT ck_org_exclusion_value CHECK (value <> '' OR kind IN ('charity_register','status_only','ch_number_only')))"))


async def _register_listed_rule(conn: AsyncConnection) -> None:
    """Allows the "sole traders on an official register" keep rule (services/org_rules.py, register_listed): the table's checks named the
    old kinds only. Each check is dropped and made again with the new kind; nothing else in the table changes."""
    kinds = ("'sic','company_type','name_word','category','postcode','company_number','charity_register','status_only','ch_number_only',"
             "'register_listed'")
    checks = {
        "ck_org_exclusion_kind": f"kind IN ({kinds})",
        "ck_org_exclusion_keep_kind": "mode = 'exclude' OR kind IN ('name_word','register_listed')",
        "ck_org_exclusion_value": "value <> '' OR kind IN ('charity_register','status_only','ch_number_only','register_listed')",
    }
    for name, rule in checks.items():
        await conn.execute(text(f"ALTER TABLE org_exclusion_rules DROP CONSTRAINT IF EXISTS {name}"))
        await conn.execute(text(f"ALTER TABLE org_exclusion_rules ADD CONSTRAINT {name} CHECK ({rule})"))


async def _size_band_rule(conn: AsyncConnection) -> None:
    """Allows the "company size" exclusion rule (services/org_rules.py, size_band): large companies, or any size the register records, left out
    for an organisation that wants small and medium businesses only. The kind check is made again with the new kind."""
    kinds = ("'sic','company_type','name_word','category','postcode','company_number','charity_register','status_only','ch_number_only',"
             "'register_listed','size_band'")
    await conn.execute(text("ALTER TABLE org_exclusion_rules DROP CONSTRAINT IF EXISTS ck_org_exclusion_kind"))
    await conn.execute(text(f"ALTER TABLE org_exclusion_rules ADD CONSTRAINT ck_org_exclusion_kind CHECK (kind IN ({kinds}))"))


async def _ico_matches_companies(conn: AsyncConnection) -> None:
    """The ICO register lists limited companies under its own number, so each one became a second record of its Companies House company.
    From now on an ICO row joins the company with the same name at the same postcode (business_records.bulk_upsert, match_companies)."""
    await conn.execute(text("UPDATE data_sources SET config = CAST(COALESCE(CAST(config AS JSONB), '{}'::jsonb) || '{\"bulk_match_companies\": true}'::jsonb AS JSON) "
                            "WHERE id = 'ds_ico'"))


async def _cqc_matches_companies(conn: AsyncConnection) -> None:
    """The CQC directory lists care services without a company number, so a company it names became a second record beside its Companies
    House one (Birmingham Business Associate Limited, B19 3QL, held bbacare.com and its phone apart from 06945652). From now on a CQC row joins
    the company with the same name at the same postcode, as the ICO's do. Rows already split are joined by scripts/join_register_rows.py."""
    await conn.execute(text("UPDATE data_sources SET config = CAST(COALESCE(CAST(config AS JSONB), '{}'::jsonb) || '{\"bulk_match_companies\": true}'::jsonb AS JSON) "
                            "WHERE id = 'ds_cqc'"))


async def _seed_fsb_rules(conn: AsyncConnection) -> None:
    """Moves the hard-coded FSB list into the FSB organisation's own rows, once. Every organisation whose brand policy switched the FSB rules on (and
    the FSB demo organisation) that has no rows yet gets the starting list (services/fsb_rules.py), plus its old "extra" items as rows. The old
    exclusions block is then removed from the brand policy and kept in an audit row, so nothing is applied twice and the change can be reversed.
    Savepointed per organisation: a problem is logged and never stops the startup."""
    import json
    import uuid

    from app.services import fsb_demo, fsb_rules, org_rules

    rows = (await conn.execute(text(
        "SELECT o.id, b.id, b.policy FROM organizations o JOIN brands b ON b.id = o.brand_id"))).all()
    for org_id, brand_id, policy in rows:
        pol = policy if isinstance(policy, dict) else json.loads(policy or "{}")
        ex = pol.get("exclusions") if isinstance(pol.get("exclusions"), dict) else {}
        if not (ex.get("fsb") or org_id == fsb_demo.ORG_ID or ex.get("extra")):
            continue
        try:
            async with conn.begin_nested():
                have = (await conn.execute(text("SELECT count(*) FROM org_exclusion_rules WHERE org_id = :o"), {"o": org_id})).scalar() or 0
                if not have:
                    on = ex.get("locked") is not False  # a policy that was never locked enforced nothing on the server: its rows start switched off
                    wanted = ([{**r, "label": "FSB starting list"} for r in fsb_rules.seed_rules(bool(on))]
                              if (ex.get("fsb") or org_id == fsb_demo.ORG_ID) else [])
                    extra, _bad = org_rules.parse_items(ex.get("extra") or [])
                    wanted += [{**r, "enabled": bool(on), "label": "Set before this screen existed"} for r in extra]
                    seen = set()
                    batch = []
                    for r in wanted:
                        key = (r["kind"], r["value"], r["mode"])
                        if key in seen:
                            continue
                        seen.add(key)
                        batch.append({"i": f"exr_{uuid.uuid4().hex[:16]}", "o": org_id, "k": r["kind"], "v": r["value"], "m": r["mode"], "e": bool(r["enabled"]),
                                      "l": r["label"]})
                    if batch:
                        await conn.execute(text(
                            "INSERT INTO org_exclusion_rules (id, org_id, kind, value, mode, label, enabled, created_by, created_at, updated_at) "
                            "VALUES (:i, :o, :k, :v, :m, :l, :e, 'system', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"), batch)
                if "exclusions" in pol:
                    removed = pol.pop("exclusions")
                    await conn.execute(text("UPDATE brands SET policy = CAST(:p AS JSON), updated_at = CURRENT_TIMESTAMP WHERE id = :b"),
                                       {"p": json.dumps(pol), "b": brand_id})
                    await conn.execute(text(
                        "INSERT INTO audit_log (id, org_id, actor_id, actor_name, action, target, detail, created_at) "
                        "VALUES (:i, :o, '', 'system', 'exclusions.moved_to_rules', :b, CAST(:d AS JSON), CURRENT_TIMESTAMP)"),
                        {"i": f"aud_{uuid.uuid4().hex[:16]}", "o": org_id, "b": brand_id, "d": json.dumps({"removed_from_brand": removed})})
        except Exception as err:
            logger.warning(f"FSB exclusion rules were not moved for {org_id}: {err}")


async def _fsb_freeholder_rules(conn: AsyncConnection) -> None:
    """The FSB starting list gained rules for residents' property management (SIC 98000), holding companies (SIC 64209, 64205) and the names
    RTM, management company, freehold, bidco and holdco. An organisation that already holds the starting list gets the missing rows now, switched
    the same way as its other starting-list rows. Rows an admin already has (or removed on purpose before this ran) are never duplicated, and a
    row is added once: the step is recorded. Savepointed per organisation."""
    import uuid

    from app.services import fsb_rules

    wanted = [r for r in fsb_rules.seed_rules(True) if (r["kind"], r["value"]) in (
        [("sic", c) for c in ("98000", "64209", "64205")] + [("name_word", w) for w in ("rtm", "management company", "freehold*", "bidco", "holdco")])]
    orgs = (await conn.execute(text(
        "SELECT org_id, bool_or(enabled) FROM org_exclusion_rules WHERE label = 'FSB starting list' GROUP BY org_id"))).all()
    for org_id, on in orgs:
        try:
            async with conn.begin_nested():
                have = {(r[0], r[1], r[2]) for r in (await conn.execute(text(
                    "SELECT kind, value, mode FROM org_exclusion_rules WHERE org_id = :o"), {"o": org_id})).all()}
                batch = [{"i": f"exr_{uuid.uuid4().hex[:16]}", "o": org_id, "k": r["kind"], "v": r["value"], "m": r["mode"], "e": bool(on)}
                         for r in wanted if (r["kind"], r["value"], r["mode"]) not in have]
                if batch:
                    await conn.execute(text(
                        "INSERT INTO org_exclusion_rules (id, org_id, kind, value, mode, label, enabled, created_by, created_at, updated_at) "
                        "VALUES (:i, :o, :k, :v, :m, 'FSB starting list', :e, 'system', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"), batch)
        except Exception as err:
            logger.warning(f"FSB freeholder rules were not added for {org_id}: {err}")


async def _territory_today(conn: AsyncConnection) -> None:
    """The "Today" lists (services/today_list.py). create_all makes the table on a fresh database; this covers one that predates it.
    Row-level security is added by ensure_tenancy (the table is in TENANT_TABLES)."""
    await conn.execute(text(
        "CREATE TABLE IF NOT EXISTS territory_today ("
        "id VARCHAR PRIMARY KEY, org_id VARCHAR, day DATE NOT NULL, advisor_id VARCHAR NOT NULL, business_id VARCHAR NOT NULL, rank INTEGER DEFAULT 0, "
        "score DOUBLE PRECISION DEFAULT 0, name VARCHAR DEFAULT '', tags JSON, parts JSON, created_at TIMESTAMP)"))
    await conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS uq_territory_today_biz ON territory_today (org_id, day, business_id)"))
    await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_territory_today_advisor ON territory_today (org_id, day, advisor_id)"))
    await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_territory_today_org_id ON territory_today (org_id)"))


async def _company_extra_to_rules(conn: AsyncConnection) -> None:
    """A company's own extra exclusions, typed on the Company rules screen (Organization.policy exclusions.extra), become rows of its own
    list (org_exclusion_rules, Administration > Exclusions), where its admins now keep them. Rule sets and "locked" stay in the company's
    rules. Each row starts on when the company's exclusions were enforced. The removed items are kept in an audit row. Savepointed per
    organisation: a problem is logged and never stops the startup."""
    import json
    import uuid

    from app.services import org_rules

    rows = (await conn.execute(text("SELECT id, policy FROM organizations WHERE policy IS NOT NULL"))).all()
    for org_id, policy in rows:
        pol = policy if isinstance(policy, dict) else json.loads(policy or "{}")
        ex = pol.get("exclusions") if isinstance(pol.get("exclusions"), dict) else {}
        if not ex.get("extra"):
            continue
        try:
            async with conn.begin_nested():
                on = ex.get("locked") is not False
                items, _bad = org_rules.parse_items(ex.get("extra") or [])
                have = {(r[0], r[1], r[2]) for r in (await conn.execute(text(
                    "SELECT kind, value, mode FROM org_exclusion_rules WHERE org_id = :o"), {"o": org_id})).all()}
                batch = []
                for r in items:
                    key = (r["kind"], r["value"], r["mode"])
                    if key in have:
                        continue
                    have.add(key)
                    batch.append({"i": f"exr_{uuid.uuid4().hex[:16]}", "o": org_id, "k": r["kind"], "v": r["value"], "m": r["mode"], "e": bool(on),
                                  "l": "Moved from Company rules"})
                if batch:
                    await conn.execute(text(
                        "INSERT INTO org_exclusion_rules (id, org_id, kind, value, mode, label, enabled, created_by, created_at, updated_at) "
                        "VALUES (:i, :o, :k, :v, :m, :l, :e, 'system', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"), batch)
                removed = list(ex.get("extra") or [])
                pol["exclusions"] = {**ex, "extra": []}
                await conn.execute(text("UPDATE organizations SET policy = CAST(:p AS JSON) WHERE id = :o"), {"p": json.dumps(pol), "o": org_id})
                await conn.execute(text(
                    "INSERT INTO audit_log (id, org_id, actor_id, actor_name, action, target, detail, created_at) "
                    "VALUES (:i, :o, '', 'system', 'exclusions.moved_to_rules', :o, CAST(:d AS JSON), CURRENT_TIMESTAMP)"),
                    {"i": f"aud_{uuid.uuid4().hex[:16]}", "o": org_id, "d": json.dumps({"removed_from_company_rules": removed})})
        except Exception as err:
            logger.warning(f"Company extra exclusions were not moved for {org_id}: {err}")


async def _clear_register_copy_verified(conn: AsyncConnection) -> None:
    """Saving a company used to stamp it "Verified" from our own register copy, which only says the company is on file. Those stamps carry
    no check of their own, so they are cleared and the company reads "Not checked" until a real check runs."""
    await conn.execute(text(
        "UPDATE lead_accounts SET verification = NULL WHERE verification IS NOT NULL AND (verification::jsonb)->>'source' = 'register_copy'"))


def give_ownerless_lists(lists: List[Dict[str, Any]], admin_id: str, admin_name: str) -> int:
    """Every list with no recorded maker becomes the administrator's. A list is skipped when that administrator already has one of the same name.
    Returns how many were handed over."""
    taken = {str(l.get("name", "")).lower() for l in lists if l.get("owner_id") == admin_id}
    given = 0
    for l in lists:
        if l.get("owner_id"):
            continue
        name = str(l.get("name", "")).lower()
        if name in taken:
            continue
        l["owner_id"], l["owner"] = admin_id, admin_name
        taken.add(name)
        given += 1
    return given


async def _ownerless_lists_to_admin(conn: AsyncConnection) -> None:
    """Lists made before a list kept who made it have no owner, and the People panel showed them as "No owner recorded". They belong to the
    organisation's administrator (the longest-standing active one); lists made from now on carry their maker. Savepointed per organisation."""
    rows = (await conn.execute(text("SELECT id, data FROM app_settings WHERE id LIKE 'leadlists:%'"))).all()
    for key, data in rows:
        org = key.split(":", 1)[1]
        try:
            async with conn.begin_nested():
                doc = data if isinstance(data, dict) else json.loads(data or "{}")
                lists = list(doc.get("lists") or [])
                if not any(not l.get("owner_id") for l in lists):
                    continue
                admin = (await conn.execute(text(
                    "SELECT o.id, o.name, o.username FROM operators o JOIN operator_roles r ON r.operator_id = o.id JOIN roles ro ON ro.id = r.role_id "
                    "WHERE ro.is_admin AND ro.is_active AND ro.org_id = :org AND o.is_active IS NOT FALSE "
                    "ORDER BY o.created_at NULLS LAST, o.id LIMIT 1"), {"org": org})).first()
                if admin is None:
                    continue
                if give_ownerless_lists(lists, admin[0], admin[1] or admin[2] or ""):
                    doc["lists"] = lists
                    await conn.execute(text("UPDATE app_settings SET data = CAST(:d AS JSON) WHERE id = :k"), {"d": json.dumps(doc), "k": key})
        except Exception as err:
            logger.warning(f"Lists with no maker were not handed to an administrator for {org}: {err}")


async def _territory_business_dnc(conn: AsyncConnection) -> None:
    """My territory marks a whole business "do not contact": the one do-not-contact list gets the business's register id. create_all makes the
    two new tables (contact_permissions, business_activities); ensure_tenancy adds their row-level security."""
    await conn.execute(text("ALTER TABLE do_not_contact ADD COLUMN IF NOT EXISTS business_id VARCHAR"))
    await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_do_not_contact_business_id ON do_not_contact (business_id)"))


async def _territory_new_dates(conn: AsyncConnection) -> None:
    """My territory's "New in your areas" (plan 16, step 1.3) reads when each business was registered and its newest director appointment from
    the snapshot. Snapshots are rebuilt with them (territory.SNAPSHOT_VERSION 2)."""
    await conn.execute(text("ALTER TABLE territory_facts ADD COLUMN IF NOT EXISTS incorporated_on DATE"))
    await conn.execute(text("ALTER TABLE territory_facts ADD COLUMN IF NOT EXISTS new_director_on VARCHAR DEFAULT ''"))


async def _business_live_state(conn: AsyncConnection) -> None:
    """A company that is not on Companies House can still be shown as Live when a check finds several separate signs it is operating now
    (its own website, a map listing, a verified email, web research). The exclusion rules "Active only" and "Companies House only" accept it."""
    await conn.execute(text("ALTER TABLE business_records ADD COLUMN IF NOT EXISTS live_state VARCHAR"))


async def _notification_link(conn: AsyncConnection) -> None:
    """A notification can carry where Open goes (a saved company in Leads), so the bell no longer guesses a Voice page from its words."""
    await conn.execute(text("ALTER TABLE notifications ADD COLUMN IF NOT EXISTS link JSON"))


STEPS: List[Tuple[str, Step]] = [
    ("2026_10_01_operators_auth_columns", _operators_auth_columns),
    ("2026_10_01_hash_plain_passwords", _hash_plain_passwords),
    ("2026_10_01_system_roles", _system_roles),
    ("2026_10_02_meeting_lunch_columns", _meeting_lunch_columns),
    ("2026_10_02_operator_profile_columns", _operator_profile_columns),
    ("2026_10_03_credit_wallets", _credit_wallets),
    ("2026_10_04_billing_plan_currency", _billing_plan_currency),
    ("2026_10_05_payg_columns", _payg_columns),
    ("2026_10_06_agent_studio", _agent_studio),
    ("2026_10_07_call_takeover", _call_takeover),
    ("2026_10_08_platform_split", _platform_split),
    ("2026_10_09_ai_keys_owner_only", _ai_keys_owner_only),
    ("2026_10_11_merge_leadgen_email", _merge_leadgen_email_wallets),
    ("2026_10_12_phone_rental_due", _phone_rental_due),
    ("2026_10_13_split_shared_provider_keys", _split_shared_provider_keys_per_plugin),
    ("2026_10_14_remove_seeded_billing_plans", _remove_seeded_billing_plans),
    ("2026_10_15_prospect_leadgen_columns", _prospect_leadgen_columns),
    ("2026_10_16_seed_lookup_vendor_prices", _seed_lookup_vendor_prices),
    ("2026_10_17_lead_account_business_record_column", _lead_account_business_record_column),
    ("2026_10_17_seed_companies_house_source", _seed_companies_house_source),
    ("2026_10_18_companies_house_test_query", _companies_house_test_query),
    ("2026_10_19_business_record_search_indexes", _business_record_search_indexes),
    ("2026_10_20_companies_house_bulk_config", _companies_house_bulk_config),
    ("2026_10_21_business_record_more_fields", _business_record_more_fields),
    ("2026_10_22_companies_house_more_fields", _companies_house_more_fields),
    ("2026_10_23_business_record_search_columns", _business_record_search_columns),
    ("2026_10_23_companies_house_search_fields", _companies_house_search_fields),
    ("2026_10_24_seed_open_data_sources", _seed_open_data_sources),
    ("2026_10_25_lead_account_research_history_column", _lead_account_research_history_column),
    ("2026_10_26_seed_google_places_vendor_price", _seed_google_places_vendor_price),
    ("2026_11_21_seed_provero_tps_vendor_price", _seed_provero_tps_vendor_price),
    ("2026_10_27_business_record_shared_research_column", _business_record_shared_research_column),
    ("2026_10_28_social_account_expiry", _social_account_expiry),
    ("2026_10_29_lead_account_verification_column", _lead_account_verification_column),
    ("2026_10_29_live_registry_check_config", _live_registry_check_config),
    ("2026_10_30_business_record_postcode_index", _business_record_postcode_index),
    ("2026_10_31_lead_account_custom_column", _lead_account_custom_column),
    ("2026_11_01_business_record_sic_text_trigram_index", _business_record_sic_text_trigram_index),
    ("2026_11_02_mailbox_aliases", _mailbox_aliases),
    ("2026_11_03_mailbox_dkim_override", _mailbox_dkim_override),
    ("2026_11_04_enrollment_vars", _enrollment_vars),
    ("2026_11_05_replan_warming_mailboxes", _replan_warming_mailboxes),
    ("2026_11_06_link_leads_and_calls", _link_leads_and_calls),
    ("2026_11_07_campaign_calls_and_opens", _campaign_calls_and_opens),
    ("2026_11_08_operator_profile_details", _operator_profile_details),
    ("2026_11_09_mailbox_mail_state", _mailbox_mail_state),
    ("2026_11_10_api_key_mailboxes", _api_key_mailboxes),
    ("2026_11_11_org_referred_by_partner", _org_referred_by_partner),
    ("2026_11_12_partner_secret_key", _partner_secret_key),
    ("2026_11_04_partner_welcome_credits", _partner_welcome_credits),
    ("2026_11_13_embed_links_and_ledger_stamps", _embed_links_and_ledger_stamps),
    ("2026_11_14_partner_embed_theme", _partner_embed_theme),
    ("2026_11_15_open_data_notes_and_pay_gap", _open_data_notes_and_pay_gap),
    ("2026_11_16_business_record_rank_score", _business_record_rank_score),
    ("2026_11_17_clear_directory_websites", _clear_directory_websites),
    ("2026_11_18_companies_house_people_fields", _companies_house_people_fields),
    ("2026_11_19_clear_sample_company_profile", _clear_sample_company_profile),
    ("2026_11_20_lead_account_identity_columns", _lead_account_identity_columns),
    ("2026_11_21_company_profile_postal_address", _company_profile_postal_address),
    ("2026_11_22_auth_session_rotation_grace", _auth_session_rotation_grace),
    ("2026_11_19_business_record_people_checked", _business_record_people_checked),
    ("2026_11_20_journeys", _journeys),
    ("2026_11_21_people_todo_index_with_id", _people_todo_index_with_id),
    ("2026_11_22_partner_admin_screens", _partner_admin_screens),
    ("2026_11_23_credit_user_and_caps", _credit_user_and_caps),
    ("2026_11_24_eligibility_and_consent", _eligibility_and_consent),
    ("2026_11_25_icp_and_register_dates", _icp_and_register_dates),
    ("2026_11_26_auth_session_remember", _auth_session_remember),
    ("2026_11_27_org_brand", _org_brand),
    ("2026_11_28_lead_account_field_sources", _lead_account_field_sources),
    ("2026_11_29_ensure_fsb_demo_operator", _ensure_fsb_demo_operator),
    ("2026_11_30_ensure_fsb_demo_account", _ensure_fsb_demo_account),
    ("2026_12_01_operator_data_scope", _operator_data_scope),
    ("2026_12_02_fsb_all_postcodes", _fsb_all_postcodes),
    ("2026_12_03_role_is_active", _role_is_active),
    ("2026_12_04_fsb_no_free_credits", _fsb_no_free_credits),
    ("2026_12_01_fsb_demo_admin_rename_and_user", _ensure_fsb_demo_account),  # retired with it: a recorded no-op
    ("2026_12_05_fsb_becomes_real_company", _fsb_becomes_real_company),
    ("2026_12_06_organization_policy", _organization_policy),
    ("2026_12_07_operator_username_unique", _operator_username_unique),
    ("2026_12_08_provider_price_billing", _provider_price_billing),
    ("2026_12_09_per_request_lookups", _per_request_lookups),
    ("2026_12_10_billing_plan_rules", _billing_plan_rules),
    ("2026_12_11_fsb_brand_account_link", _fsb_brand_account_link),
    ("2026_12_12_session_method", _session_method),
    ("2026_12_13_more_open_registers", _more_open_registers),
    ("2026_12_05_org_exclusion_rules", _org_exclusion_rules),  # from main: already recorded on live
    ("2026_12_06_seed_fsb_rules", _seed_fsb_rules),  # from main: already recorded on live
    ("2026_12_14_company_extra_to_rules", _company_extra_to_rules),
    ("2026_12_15_register_listed_rule", _register_listed_rule),
    ("2026_12_16_clear_register_copy_verified", _clear_register_copy_verified),
    ("2026_12_16_ico_matches_companies", _ico_matches_companies),
    ("2026_12_17_membership_advisor_role", _membership_advisor_role),
    ("2026_12_18_cqc_matches_companies", _cqc_matches_companies),
    ("2026_12_19_ownerless_lists_to_admin", _ownerless_lists_to_admin),
    ("2026_12_20_territory_business_dnc", _territory_business_dnc),
    ("2026_12_21_territory_new_dates", _territory_new_dates),
    ("2026_12_22_business_record_newest_director_index", _business_record_newest_director_index),
    ("2026_12_23_size_band_rule", _size_band_rule),
    ("2026_12_24_bcorp_register", _bcorp_register),
    ("2026_12_25_bcorp_drop_certified_date", _bcorp_drop_certified_date),
    ("2026_12_26_business_record_owners_snapshot_on", _business_record_owners_snapshot_on),
    ("2026_12_27_business_record_registry_read", _business_record_registry_read),
]


# -- Workstream C (plan 17): advisors recording what they did on My territory ------------------------------------------------------------
async def _advisor_activity_outcomes(conn: AsyncConnection) -> None:
    """C1: what came of each logged visit, call, letter or note: when it happened, who they spoke to, the outcome, a follow-up, the phone's own id
    for offline replays, a flag for a call made against the rules, edits and deletes (the row is never removed), and Salesforce fields for later.
    Added empty and instant; older rows read occurred_at as `at`."""
    for col, kind in (("occurred_at", "TIMESTAMP"), ("spoke_to", "VARCHAR DEFAULT ''"), ("outcome", "VARCHAR DEFAULT ''"),
                      ("follow_up_due", "DATE"), ("follow_up_done_at", "TIMESTAMP"), ("client_id", "VARCHAR"),
                      ("created_offline", "BOOLEAN DEFAULT FALSE"), ("flag", "VARCHAR DEFAULT ''"), ("edited_at", "TIMESTAMP"),
                      ("deleted_at", "TIMESTAMP"), ("salesforce_task_id", "VARCHAR DEFAULT ''"), ("sync_status", "VARCHAR DEFAULT ''")):
        await conn.execute(text(f"ALTER TABLE business_activities ADD COLUMN IF NOT EXISTS {col} {kind}"))
    await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_business_activities_occurred_at ON business_activities (occurred_at)"))
    await conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS uq_business_activities_org_client ON business_activities (org_id, client_id)"))


async def _advisor_soft_opt_in(conn: AsyncConnection) -> None:
    """C8: a soft opt-in is an email permission recorded with its basis (an existing or lapsed customer, or an enquiry about a similar service)
    and the date of it."""
    await conn.execute(text("ALTER TABLE contact_permissions ADD COLUMN IF NOT EXISTS basis VARCHAR DEFAULT ''"))
    await conn.execute(text("ALTER TABLE contact_permissions ADD COLUMN IF NOT EXISTS basis_on DATE"))


# C7's business_activity_versions is a new table: create_all makes it on start and ensure_tenancy secures it (core/tenancy.TENANT_TABLES).


async def _advisor_permission_email(conn: AsyncConnection) -> None:
    """C5: the email address a sole trader gives with their permission, kept on the permission it covers."""
    await conn.execute(text("ALTER TABLE contact_permissions ADD COLUMN IF NOT EXISTS email VARCHAR DEFAULT ''"))


async def _consent_ledger_backfill(conn: AsyncConnection) -> None:
    """The consent ledger starts with what is already on record: every saved company with a consent basis (from its declaration when it has one,
    otherwise marked as recorded before the ledger existed) and every permission an advisor recorded. One line each, once."""
    from app.database import Base
    import app.models.models  # noqa: F401

    await conn.run_sync(lambda c: Base.metadata.tables["consent_ledger"].create(c, checkfirst=True))
    await conn.execute(text(
        "INSERT INTO consent_ledger (id, org_id, business_id, lead_id, address, channel, event, basis, source, source_ref, wording, at) "
        "SELECT 'cl_' || substr(md5(a.id || 'backfill'), 1, 16), a.org_id, coalesce(a.business_record_id, ''), a.id, lower(coalesce(a.email, '')), "
        "'email', 'granted', a.consent_basis, CASE WHEN coalesce(a.consent_id, '') <> '' THEN 'declaration' ELSE 'before_ledger' END, coalesce(a.consent_id, ''), "
        "coalesce(d.wording, 'Recorded before the consent ledger existed: ' || a.consent_basis), coalesce(a.consent_at, now()) "
        "FROM lead_accounts a LEFT JOIN consent_declarations d ON d.id = a.consent_id "
        "WHERE coalesce(a.consent_basis, '') NOT IN ('', 'not_sure') ON CONFLICT (id) DO NOTHING"))
    await conn.execute(text(
        "INSERT INTO consent_ledger (id, org_id, business_id, address, channel, event, basis, source, source_ref, wording, wording_version, by_id, by_name, at) "
        "SELECT 'cl_' || substr(md5(p.id || 'backfill'), 1, 16), p.org_id, p.business_id, lower(coalesce(p.email, '')), p.channel, "
        "CASE WHEN p.granted THEN 'granted' ELSE 'withdrawn' END, coalesce(nullif(p.basis, ''), p.method), 'territory', p.id, coalesce(p.wording, ''), "
        "coalesce(p.wording_version, ''), coalesce(p.by_id, ''), coalesce(p.by_name, ''), coalesce(p.at, now()) FROM contact_permissions p ON CONFLICT (id) DO NOTHING"))


STEPS += [
    ("2026_12_26_consent_ledger_backfill", _consent_ledger_backfill),
    ("2026_12_22_advisor_activity_outcomes", _advisor_activity_outcomes),
    ("2026_12_23_advisor_permission_email", _advisor_permission_email),
    ("2026_12_24_advisor_soft_opt_in", _advisor_soft_opt_in),
    ("2026_12_22_business_live_state", _business_live_state),
    ("2026_12_25_notification_link", _notification_link),
]


async def run_migrations(conn: AsyncConnection) -> None:
    await conn.execute(text(
        "CREATE TABLE IF NOT EXISTS schema_migrations (id VARCHAR PRIMARY KEY, applied_at TIMESTAMP NOT NULL)"
    ))
    done = {r[0] for r in (await conn.execute(text("SELECT id FROM schema_migrations"))).all()}
    for step_id, step in STEPS:
        if step_id in done:
            continue
        logger.info(f"Applying migration {step_id}")
        await step(conn)
        await conn.execute(
            text("INSERT INTO schema_migrations (id, applied_at) VALUES (:i, :t)"),
            {"i": step_id, "t": datetime.utcnow()},
        )


# -- Workstream D (plan 17): the Regional manager --------------------------------------------------------------------------------------------
# Kept at the end of the file, apart from the other workstreams' blocks, so merges don't meet on the same lines. run_migrations reads STEPS
# when it is called, so a step added here still runs.
async def _regional_manager(conn: AsyncConnection) -> None:
    """D1: who manages whom (an advisor has at most one regional manager: operator_data_scope.manager_id), and the "Regional manager" starter
    role in every organisation that already has roles (a new organisation gets it from ensure_system_roles). Once only: a role an admin later
    deletes stays deleted. A role of that name the organisation made itself is left as it is."""
    from app.core.permissions import REGIONAL_MANAGER, SYSTEM_ROLES

    await conn.execute(text("ALTER TABLE operator_data_scope ADD COLUMN IF NOT EXISTS manager_id VARCHAR"))
    await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_operator_data_scope_manager_id ON operator_data_scope (manager_id)"))
    spec = SYSTEM_ROLES[REGIONAL_MANAGER]
    now = datetime.utcnow()
    orgs = [r[0] for r in (await conn.execute(text("SELECT DISTINCT org_id FROM roles WHERE org_id IS NOT NULL"))).all()]
    for org in orgs:
        have = (await conn.execute(text("SELECT 1 FROM roles WHERE org_id = :o AND lower(name) = lower(:n)"), {"o": org, "n": REGIONAL_MANAGER})).first()
        if have:
            continue
        suffix = "default" if org == "org_default" else org
        await conn.execute(text(
            "INSERT INTO roles (id, org_id, name, description, is_admin, is_system, levels, created_at, updated_at) "
            "VALUES (:id, :o, :n, :d, FALSE, TRUE, CAST(:lv AS JSON), :now, :now) ON CONFLICT (id) DO NOTHING"),
            {"id": f"role_{suffix}_regional_manager", "o": org, "n": REGIONAL_MANAGER, "d": spec["description"], "lv": json.dumps(spec["levels"]),
             "now": now})


STEPS += [
    ("2026_12_23_regional_manager", _regional_manager),
]


# -- Plan 18: AI cost per person and prompt-cache savings ------------------------------------------------------------------------------------
async def _ai_usage_person_and_cache(conn: AsyncConnection) -> None:
    """Who made each AI call, how much of its input the provider served from its prompt cache, and the cached-input price."""
    await conn.execute(text("ALTER TABLE ai_usage ADD COLUMN IF NOT EXISTS operator_id VARCHAR DEFAULT ''"))
    await conn.execute(text("ALTER TABLE ai_usage ADD COLUMN IF NOT EXISTS cached_input_tokens INTEGER DEFAULT 0"))
    await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_ai_usage_operator_id ON ai_usage (operator_id)"))
    await conn.execute(text("ALTER TABLE provider_prices ADD COLUMN IF NOT EXISTS price_cached_in_usd DOUBLE PRECISION DEFAULT 0"))


STEPS += [
    ("2026_12_26_ai_usage_person_and_cache", _ai_usage_person_and_cache),
]


# -- Credits are kept to hundredths, so a half credit, or 4 numbers at 2 credits per 5, is charged as it is (error 45) ------------------------
async def _fractional_credits(conn: AsyncConnection) -> None:
    """Widens the three credit columns from whole numbers to numeric(12,2). Every existing value is kept as it was."""
    for table, column in (("credit_ledger", "amount"), ("credit_grants", "amount"), ("credit_grants", "remaining")):
        await conn.execute(text(f"ALTER TABLE {table} ALTER COLUMN {column} TYPE numeric(12,2) USING {column}::numeric"))


async def _one_credits_ledger(conn: AsyncConnection) -> None:
    """The price list becomes a table (version 1 of each item is today's price: the standard one, or the staff override stored in credit_rates), and the
    ledger gets the price it was charged at and a charge key. Old usage lines keep their amount and get unit_price = amount / quantity; they have no
    price version and no key, because neither was recorded at the time."""
    import json
    import uuid

    from app.database import Base
    import app.models.models  # noqa: F401
    from app.services.credits import DEFAULT_RATES

    await conn.run_sync(lambda c: Base.metadata.tables["price_list"].create(c, checkfirst=True))
    await conn.run_sync(lambda c: Base.metadata.tables["credit_balance_day"].create(c, checkfirst=True))
    await conn.execute(text("ALTER TABLE credit_ledger ADD COLUMN IF NOT EXISTS unit_price NUMERIC(12,4)"))
    await conn.execute(text("ALTER TABLE credit_ledger ADD COLUMN IF NOT EXISTS price_version INTEGER"))
    await conn.execute(text("ALTER TABLE credit_ledger ADD COLUMN IF NOT EXISTS idem_key VARCHAR"))
    await conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ux_credit_ledger_idem ON credit_ledger (org_id, idem_key) WHERE idem_key IS NOT NULL"))
    await conn.execute(text("UPDATE credit_ledger SET unit_price = round((-amount / quantity)::numeric, 4) "
                            "WHERE kind = 'usage' AND quantity > 0 AND unit_price IS NULL"))
    if (await conn.execute(text("SELECT 1 FROM price_list LIMIT 1"))).first() is None:
        row = (await conn.execute(text("SELECT data FROM app_settings WHERE id = 'credit_rates'"))).first()
        stored = row[0] if row and isinstance(row[0], dict) else (json.loads(row[0]) if row and row[0] else {})
        for item, r in DEFAULT_RATES.items():
            price = stored.get(item, r["credits"])
            price = price if isinstance(price, (int, float)) and price >= 0 else r["credits"]
            await conn.execute(text(
                "INSERT INTO price_list (id, item, version, credits, label, unit, wallet, charged, effective_from, by, created_at) "
                "VALUES (:id, :item, 1, :c, :l, :u, :w, :ch, '2000-01-01', 'migration', now())"),
                {"id": f"pr_{uuid.uuid4().hex[:14]}", "item": item, "c": price, "l": r["label"], "u": r["unit"], "w": r["wallet"], "ch": bool(r.get("charged", True))})


STEPS += [
    ("2026_12_09_postcode_authority_index", _postcode_lookup_authority_index),
    ("2026_12_10_postcode_county", _postcode_lookup_county),
    ("2026_12_16_postcode_area_extras", _postcode_lookup_area_extras),
    ("2026_12_10_business_employees", _business_record_employees),
    ("2026_12_10_business_trading_postcode", _business_record_trading_postcode),
    ("2026_12_11_business_trading_postcode_index", _business_record_trading_postcode_index),
    ("2026_12_11_operator_daily_cap", _operator_daily_cap),
    ("2026_12_30_fractional_credits", _fractional_credits),
    ("2027_01_03_one_credits_ledger", _one_credits_ledger),
    ("2026_12_31_fsb_freeholder_rules", _fsb_freeholder_rules),
    ("2027_01_02_territory_today", _territory_today),
]


async def _business_record_site_signals_index(conn: AsyncConnection) -> None:
    """The website-claim filters ("says it is a B Corp", "is hiring", ...) read each company's JSON record, and only a few dozen companies
    have had their website read, so "B Corp companies in Oxfordshire" read every OX record and ran out of time (tester, 13 Dec). This small
    partial index holds just the companies with website signals. On a big store build it ahead without blocking the app (then this step
    finds it done): CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_business_records_site_signals ON business_records (id)
    WHERE json_extract_path_text(raw_data, 'site_signals') IS NOT NULL;"""
    if conn.dialect.name != "postgresql":
        return
    small = (await conn.execute(text(
        "SELECT COALESCE(MAX(reltuples), 0) < 200000 FROM pg_class WHERE relname = 'business_records'"))).scalar()
    if small:
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_business_records_site_signals ON business_records (id) "
                                "WHERE json_extract_path_text(raw_data, 'site_signals') IS NOT NULL"))
    else:
        logger.warning("ix_business_records_site_signals is not built here: build it CONCURRENTLY (see this step's note)")


async def _business_record_site_signals_stats(conn: AsyncConnection) -> None:
    """With the index alone the planner still guessed that 7.2 million companies had website signals (it has no figures for a partial
    index's condition), so "B Corp companies in Oxfordshire" walked every OX company in rank order for its first page: 15 s, then register
    order. Statistics on the expression tell it the real number (81 then), and the page took 0.4 s. The statistics are filled in by the
    next ANALYZE: here on a small store, by autovacuum (or ANALYZE business_records, about 5 s live) on a big one."""
    if conn.dialect.name != "postgresql":
        return
    await conn.execute(text("CREATE STATISTICS IF NOT EXISTS st_business_records_site_signals "
                            "ON (json_extract_path_text(raw_data, 'site_signals')) FROM business_records"))
    small = (await conn.execute(text(
        "SELECT COALESCE(MAX(reltuples), 0) < 200000 FROM pg_class WHERE relname = 'business_records'"))).scalar()
    if small:
        await conn.execute(text("ANALYZE business_records"))


STEPS += [
    ("2027_01_04_business_record_site_signals_index", _business_record_site_signals_index),
    ("2027_01_05_business_record_site_signals_stats", _business_record_site_signals_stats),
]


async def _contact_status_has_note(conn: AsyncConnection) -> None:
    """My territory's "Has notes" filter: a stored flag per business, filled from the notes already logged."""
    if conn.dialect.name != "postgresql":
        return
    await conn.execute(text("ALTER TABLE contact_status ADD COLUMN IF NOT EXISTS has_note BOOLEAN DEFAULT FALSE"))
    await conn.execute(text(
        "UPDATE contact_status cs SET has_note = TRUE WHERE NOT cs.has_note AND EXISTS (SELECT 1 FROM business_activities a "
        "WHERE a.org_id = cs.org_id AND a.business_id = cs.business_id AND a.kind = 'note' AND a.deleted_at IS NULL)"))


STEPS += [("2027_01_06_contact_status_has_note", _contact_status_has_note)]


async def _advisor_workflows(conn: AsyncConnection) -> None:
    """Advisors' own workflows (Improvement 2.3): a reminder only its owner sees, and the territory entry a run works on."""
    if conn.dialect.name != "postgresql":
        return
    await conn.execute(text("ALTER TABLE notifications ADD COLUMN IF NOT EXISTS operator_id VARCHAR"))
    await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_notifications_operator_id ON notifications (operator_id)"))
    await conn.execute(text("ALTER TABLE workflow_runs ADD COLUMN IF NOT EXISTS context JSON"))


STEPS += [("2027_01_07_advisor_workflows", _advisor_workflows)]


async def _linkedin_people(conn: AsyncConnection) -> None:
    """The shared LinkedIn people store and each organisation's paid emails for them (services/linkedin_people.py). create_all makes both
    tables on a fresh database; this covers one that predates them. Row-level security on the reveals comes from ensure_tenancy."""
    await conn.execute(text(
        "CREATE TABLE IF NOT EXISTS linkedin_people (id VARCHAR PRIMARY KEY, slug VARCHAR NOT NULL UNIQUE, url VARCHAR NOT NULL, "
        "name VARCHAR DEFAULT '', first_name VARCHAR DEFAULT '', last_name VARCHAR DEFAULT '', headline VARCHAR DEFAULT '', title VARCHAR DEFAULT '', "
        "company_name VARCHAR DEFAULT '', company_linkedin VARCHAR DEFAULT '', location VARCHAR DEFAULT '', business_id VARCHAR, domain VARCHAR DEFAULT '', "
        "sources JSON, lookups JSON, suppressed BOOLEAN DEFAULT FALSE, seen_count INTEGER DEFAULT 0, last_read_org VARCHAR DEFAULT '', "
        "first_seen_at TIMESTAMP, last_seen_at TIMESTAMP)"))
    await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_linkedin_people_business_id ON linkedin_people (business_id)"))
    await conn.execute(text(
        "CREATE TABLE IF NOT EXISTS linkedin_person_reveals (id VARCHAR PRIMARY KEY, org_id VARCHAR, person_id VARCHAR NOT NULL, "
        "kind VARCHAR NOT NULL, value VARCHAR DEFAULT '', status VARCHAR DEFAULT '', created_at TIMESTAMP, "
        "CONSTRAINT uq_linkedin_person_reveal UNIQUE (org_id, person_id, kind))"))
    await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_linkedin_person_reveals_person_id ON linkedin_person_reveals (person_id)"))


STEPS += [("2027_01_08_linkedin_people", _linkedin_people)]


async def _linkedin_tasks(conn: AsyncConnection) -> None:
    await conn.execute(text("ALTER TABLE email_sequence_steps ADD COLUMN IF NOT EXISTS linkedin_action VARCHAR DEFAULT ''"))
    await conn.execute(text("ALTER TABLE journey_tasks ADD COLUMN IF NOT EXISTS linkedin_action VARCHAR DEFAULT ''"))
    await conn.execute(text("ALTER TABLE journey_tasks ADD COLUMN IF NOT EXISTS linkedin_slug VARCHAR DEFAULT ''"))
    await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_journey_tasks_linkedin_slug ON journey_tasks (linkedin_slug)"))


STEPS += [("2027_01_09_linkedin_tasks", _linkedin_tasks)]


async def _site_visits(conn: AsyncConnection) -> None:
    await conn.execute(text("CREATE TABLE IF NOT EXISTS site_trackers (id VARCHAR PRIMARY KEY, org_id VARCHAR, domains JSON, created_at TIMESTAMP)"))
    await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_site_trackers_org_id ON site_trackers (org_id)"))
    await conn.execute(text(
        "CREATE TABLE IF NOT EXISTS site_visits (id VARCHAR PRIMARY KEY, org_id VARCHAR, visitor_id VARCHAR DEFAULT '', enrollment_id VARCHAR DEFAULT '', "
        "lead_id VARCHAR DEFAULT '', email VARCHAR DEFAULT '', url VARCHAR DEFAULT '', title VARCHAR DEFAULT '', referrer VARCHAR DEFAULT '', at TIMESTAMP)"))
    for col in ("org_id", "visitor_id", "lead_id", "at"):
        await conn.execute(text(f"CREATE INDEX IF NOT EXISTS ix_site_visits_{col} ON site_visits ({col})"))


STEPS += [("2027_01_10_site_visits", _site_visits)]


async def _deals_crm(conn: AsyncConnection) -> None:
    await conn.execute(text(
        "CREATE TABLE IF NOT EXISTS deals (id VARCHAR PRIMARY KEY, org_id VARCHAR, lead_id VARCHAR NOT NULL, name VARCHAR DEFAULT '', value FLOAT DEFAULT 0, "
        "currency VARCHAR DEFAULT 'GBP', stage VARCHAR DEFAULT 'interested', close_date DATE, source VARCHAR DEFAULT 'manual', meeting_id VARCHAR DEFAULT '', "
        "owner_id VARCHAR DEFAULT '', created_at TIMESTAMP, updated_at TIMESTAMP, closed_at TIMESTAMP)"))
    for col in ("org_id", "lead_id", "stage"):
        await conn.execute(text(f"CREATE INDEX IF NOT EXISTS ix_deals_{col} ON deals ({col})"))
    await conn.execute(text(
        "CREATE TABLE IF NOT EXISTS crm_links (id VARCHAR PRIMARY KEY, org_id VARCHAR, provider VARCHAR NOT NULL, kind VARCHAR NOT NULL, local_id VARCHAR NOT NULL, "
        "remote_id VARCHAR DEFAULT '', status VARCHAR DEFAULT '', error VARCHAR DEFAULT '', synced_at TIMESTAMP, "
        "CONSTRAINT uq_crm_link UNIQUE (org_id, provider, kind, local_id))"))
    await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_crm_links_org_id ON crm_links (org_id)"))


STEPS += [("2027_01_11_deals_crm", _deals_crm)]


async def _lead_owner(conn: AsyncConnection) -> None:
    """Who on the team looks after each saved lead (set from the browser extension). Existing leads have nobody."""
    await conn.execute(text("SET LOCAL lock_timeout = '5s'"))
    await conn.execute(text("ALTER TABLE lead_accounts ADD COLUMN IF NOT EXISTS owner_id VARCHAR DEFAULT ''"))
    await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_lead_accounts_owner_id ON lead_accounts (owner_id)"))


STEPS += [("2027_01_12_lead_owner", _lead_owner)]


async def _logo_takedowns(conn: AsyncConnection) -> None:
    """A company can ask us to stop showing its logo: the host is kept as "blocked", with why, when and by whom."""
    await conn.execute(text("SET LOCAL lock_timeout = '5s'"))
    await conn.execute(text("ALTER TABLE logo_hosts ADD COLUMN IF NOT EXISTS blocked_reason VARCHAR DEFAULT ''"))
    await conn.execute(text("ALTER TABLE logo_hosts ADD COLUMN IF NOT EXISTS blocked_at TIMESTAMP"))
    await conn.execute(text("ALTER TABLE logo_hosts ADD COLUMN IF NOT EXISTS blocked_by VARCHAR DEFAULT ''"))


STEPS += [("2027_01_13_logo_takedowns", _logo_takedowns)]


async def _site_forms(conn: AsyncConnection) -> None:
    """Forms already on an organisation's own website. Collecting starts switched off for every site that has the snippet."""
    await conn.execute(text("SET LOCAL lock_timeout = '5s'"))
    await conn.execute(text("ALTER TABLE site_trackers ADD COLUMN IF NOT EXISTS capture_forms BOOLEAN DEFAULT false"))
    await conn.execute(text("ALTER TABLE inbound_forms ADD COLUMN IF NOT EXISTS kind VARCHAR DEFAULT 'hosted'"))
    await conn.execute(text("ALTER TABLE inbound_forms ADD COLUMN IF NOT EXISTS external_key VARCHAR DEFAULT ''"))
    await conn.execute(text("ALTER TABLE inbound_forms ADD COLUMN IF NOT EXISTS page_url VARCHAR DEFAULT ''"))
    await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_inbound_forms_external_key ON inbound_forms (external_key)"))


STEPS += [("2027_01_14_site_forms", _site_forms)]


async def _full_registered_address(conn: AsyncConnection) -> None:
    """D-19: the second address line (the locality, "Langley") was never imported, so nothing said which part of a town a company is in.
    New imports keep every line; scripts/backfill_registered_address.py fills the rows already here."""
    row = (await conn.execute(text("SELECT config FROM data_sources WHERE id = 'ds_companies_house'"))).first()
    if not row:
        return
    config = row[0] if isinstance(row[0], dict) else json.loads(row[0] or "{}")
    if config.get("bulk_field_map"):
        config["bulk_field_map"]["address"] = ["RegAddress.CareOf", "RegAddress.AddressLine1", "RegAddress.AddressLine2", "RegAddress.PostTown", "RegAddress.County", "RegAddress.PostCode"]
    if config.get("field_map"):
        config["field_map"]["address"] = [f"registered_office_address.{k}" for k in ("care_of", "address_line_1", "address_line_2", "locality", "region", "postal_code")]
    await conn.execute(text("UPDATE data_sources SET config = CAST(:c AS JSON) WHERE id = 'ds_companies_house'"), {"c": json.dumps(config)})


STEPS += [("2027_01_15_full_registered_address", _full_registered_address)]


async def _company_trading_names(conn: AsyncConnection) -> None:
    """D-22: the trading names a register lists beside the registered one. New imports fill it; scripts/sync_trading_names.py adds those already loaded."""
    await conn.execute(text("CREATE TABLE IF NOT EXISTS company_trading_names (business_record_id VARCHAR NOT NULL REFERENCES business_records(id) ON DELETE CASCADE, "
                            "norm VARCHAR NOT NULL, name VARCHAR NOT NULL, source VARCHAR DEFAULT '', PRIMARY KEY (business_record_id, norm))"))
    if conn.dialect.name != "postgresql":
        return
    try:
        async with conn.begin_nested():
            await conn.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
            await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_company_trading_names_trgm ON company_trading_names USING GIN (name gin_trgm_ops)"))
    except Exception as err:
        logger.warning(f"Trading names are searched without an index (pg_trgm is not available): {err}")


STEPS += [("2027_01_16_company_trading_names", _company_trading_names)]


async def _employee_lookups(conn: AsyncConnection) -> None:
    """D-22: which companies Companies House was already asked about for a staff figure, so none is asked twice."""
    await conn.execute(text("CREATE TABLE IF NOT EXISTS employee_lookups (registration_number VARCHAR PRIMARY KEY, checked_at TIMESTAMP NOT NULL, "
                            "outcome VARCHAR NOT NULL DEFAULT 'asked')"))


STEPS += [("2027_01_17_employee_lookups", _employee_lookups)]


async def _contact_name_parts(conn: AsyncConnection) -> None:
    """D-24: a saved contact's forenames and surname, kept apart. scripts/fix_contact_names.py fills them for the contacts already saved."""
    await conn.execute(text("SET LOCAL lock_timeout = '5s'"))
    await conn.execute(text("ALTER TABLE lead_accounts ADD COLUMN IF NOT EXISTS contact_forenames VARCHAR DEFAULT ''"))
    await conn.execute(text("ALTER TABLE lead_accounts ADD COLUMN IF NOT EXISTS contact_surname VARCHAR DEFAULT ''"))


STEPS += [("2027_01_18_contact_name_parts", _contact_name_parts)]
