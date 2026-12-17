"""One database, many organisations, each seeing only its own rows.

How it works
- Every tenant table has an org_id column. Its database default is the current organisation,
  so code that inserts rows does not need to set it.
- PostgreSQL row-level security (RLS) on each tenant table only shows and accepts rows whose
  org_id equals the session setting app.org_id. Application sessions run as the role
  outreach_app, which RLS applies to (the connecting superuser/owner would bypass it).
- Which organisation a session belongs to comes from a context variable: the auth middleware
  sets it from the signed-in user; background jobs and webhooks set it with org_scope().
  Code that must see every organisation (e.g. a job queue picking the next job) uses
  system_scope(); then no role switch happens.

So a missed filter in any query can never leak another organisation's data.
"""
from __future__ import annotations

import contextvars
import logging
from contextlib import contextmanager
from typing import Iterator, List, Optional

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncConnection

logger = logging.getLogger("tenancy")

DEFAULT_ORG = "org_default"
APP_ROLE = "outreach_app"
SYSTEM = "*"

_current_org: contextvars.ContextVar[str] = contextvars.ContextVar("current_org", default=DEFAULT_ORG)

# Tables whose rows belong to one organisation.
TENANT_TABLES: List[str] = [
    "company_profile", "knowledge_sources", "knowledge_chunks", "services", "faqs", "connections",
    "contact_registry", "missions", "prospects", "live_calls", "call_logs", "meetings",
    "meeting_event_types", "calcom_settings", "schedule_items", "notifications", "voices",
    "social_schedules", "social_posts", "social_post_versions", "social_gen_jobs",
    "scheduler_settings", "plan_chat_threads", "social_accounts", "social_oauth_states", "social_emails",
    "process_logs", "conversation_templates", "conversation_variables", "org_phone_numbers",
    "credit_ledger", "credit_balance_day", "org_telnyx", "verification_submissions", "number_orders",
    "whatsapp_threads", "whatsapp_messages", "whatsapp_signups", "credit_grants", "billing_subscriptions",
    "voice_assistants", "call_briefs", "call_lists", "call_schedules",
    "email_mailboxes", "email_send_logs", "email_messages", "email_campaigns", "email_sequence_steps",
    "email_enrollments", "mail_messages", "billing_events", "enrichment_attempts", "lead_accounts", "number_checks",
    "public_api_idempotency", "public_api_audit", "public_objects", "meeting_providers",
    "contact_events", "do_not_contact", "connection_rules", "social_engagers", "journey_tasks",
    "social_post_metrics", "social_account_stats", "social_media", "social_links", "social_link_clicks",
    "social_reports", "social_report_runs", "social_listen_topics", "social_mentions", "social_video_jobs",
    "agent_runs", "workflow_runs", "contact_reveals", "person_emails", "lead_notes",
    "inbound_forms", "inbound_form_submissions", "human_calls", "email_approvals", "consent_declarations",
    "call_consents",  # Phase 7a
    "audit_log", "suppressed_companies", "operator_data_scope", "org_exclusion_rules",
    "fsb_imports", "fsb_import_rows", "change_reports",  # FSB import, review queue, monthly change report
    "contact_permissions", "business_activities", "territory_snapshots", "territory_facts", "territory_today",  # My territory: recorded permissions and logged visits, calls and letters
    "business_activity_versions",  # plan 17, C7: an entry as it was before its maker edited it
    "contact_status", "contact_status_dirty", "consent_ledger",  # the one contact-status engine (services/contact_status.py)
    "support_tickets",  # help-desk tickets raised from Outreach (services/support_desk.py)
    "assistant_flags",  # plan 18: assistant messages held back as attempts to change its rules, or over a limit
    "linkedin_person_reveals",  # a LinkedIn person's email an organisation paid for (the people themselves are shared: linkedin_people)
    "site_trackers", "site_visits",  # an organisation's website snippet and the visits it counted
    "deals", "crm_links",  # the deal pipeline and what was sent to the organisation's own CRM
]
# Tables that keep one row per organisation under a fixed id (e.g. id "default").
# Provider groups every organisation runs on (ours); see ensure_tenancy.
SHARED_PROVIDER_GROUPS = ["LLM", "Speech-to-Text", "Text-to-Speech", "Voice Orchestration", "Telephony", "Embeddings",
                          "Business Discovery", "Messaging", "IMAGE", "Telnyx AI Assistant", "Email Finder",
                          # Per-plugin LLM/IMAGE keys (Platform Keys page, one tab per plugin); the
                          # bare "LLM"/"IMAGE" above stay listed too as the legacy fallback group.
                          "LLM:voice", "LLM:leadgen", "LLM:scheduler", "IMAGE:scheduler", "VIDEO:scheduler"]
PER_ORG_SINGLETONS = ["company_profile", "calcom_settings", "scheduler_settings", "conversation_templates"]

ORG_DEFAULT_SQL = f"coalesce(nullif(current_setting('app.org_id', true), ''), '{DEFAULT_ORG}')"


def current_org() -> str:
    org = _current_org.get()
    return DEFAULT_ORG if org in ("", SYSTEM, "default", None) else org


def is_system() -> bool:
    return _current_org.get() == SYSTEM


def set_org(org_id: str) -> contextvars.Token:
    return _current_org.set(org_id or DEFAULT_ORG)


@contextmanager
def org_scope(org_id: str) -> Iterator[None]:
    token = _current_org.set(org_id or DEFAULT_ORG)
    try:
        yield
    finally:
        _current_org.reset(token)


# The person (operator id) whose action is running: stamped on the credit lines it causes. Blank outside a signed-in request.
_current_actor: contextvars.ContextVar[str] = contextvars.ContextVar("current_actor", default="")


def current_actor() -> str:
    return _current_actor.get() or ""


@contextmanager
def actor_scope(operator_id: str) -> Iterator[None]:
    token = _current_actor.set(operator_id or "")
    try:
        yield
    finally:
        _current_actor.reset(token)


# The signed-in PERSON whose personal data limits apply to this request (see services/data_access.py). Unlike the actor above it is never
# set for developer API keys, so a key keeps its current behaviour. The holder is a per-request dict: the limits are read once per request.
_scope_operator: contextvars.ContextVar[str] = contextvars.ContextVar("scope_operator", default="")
_scope_holder: contextvars.ContextVar = contextvars.ContextVar("scope_holder", default=None)


def scope_operator() -> str:
    return _scope_operator.get() or ""


def scope_holder():
    return _scope_holder.get()


@contextmanager
def scope_actor(operator_id: str) -> Iterator[None]:
    t1 = _scope_operator.set(operator_id or "")
    t2 = _scope_holder.set({})
    try:
        yield
    finally:
        _scope_holder.reset(t2)
        _scope_operator.reset(t1)


# The request being served ("POST /api/leads/companies/x/find-website"), so work that reaches a paid vendor can say which action caused it.
# Background tasks started by the request inherit it; a background job of the app says "JOB <name>" (main.py); a script run by hand
# says "script <file>", so a vendor call is never left without a cause and internal bulk work is never taken for a client's.
_current_route: contextvars.ContextVar[str] = contextvars.ContextVar("current_route", default="")


def _process_route() -> str:
    import os
    import sys

    name = os.path.basename(sys.argv[0] or "") if sys.argv else ""
    # Only a Python script run by hand (python bn_enrich_all.py) is named; the web server and the test runner are not scripts.
    return f"script {name}"[:200] if name.endswith(".py") and name != "__main__.py" else ""


def current_route() -> str:
    return _current_route.get() or _process_route()


@contextmanager
def route_scope(method: str, path: str) -> Iterator[None]:
    token = _current_route.set(f"{method} {path}"[:200])
    try:
        yield
    finally:
        _current_route.reset(token)


@contextmanager
def system_scope() -> Iterator[None]:
    token = _current_org.set(SYSTEM)
    try:
        yield
    finally:
        _current_org.reset(token)


async def in_org(org_id: str, coro):
    """Await coro with org_id as the current organisation (for tasks spawned by system jobs)."""
    with org_scope(org_id):
        return await coro


_rls_ready = False


def install_session_hook(session_class) -> None:
    """Every transaction of an app session starts with the organisation setting and role."""

    @event.listens_for(session_class, "after_begin")
    def _after_begin(session, transaction, connection):  # noqa: ANN001
        if not _rls_ready or connection.dialect.name != "postgresql":
            return
        org = _current_org.get()
        if org == SYSTEM:
            connection.exec_driver_sql("SELECT set_config('app.org_id', '', true)")
            return
        connection.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": org or DEFAULT_ORG})
        connection.exec_driver_sql(f"SET LOCAL ROLE {APP_ROLE}")


async def _table_exists(conn: AsyncConnection, name: str) -> bool:
    return bool((await conn.execute(text("SELECT to_regclass(:n)"), {"n": f"public.{name}"})).scalar())


async def _org_column(conn: AsyncConnection, table: str):
    """(nullable, default) of the table's org_id column, or None when it has none yet."""
    row = (await conn.execute(text(
        "SELECT is_nullable, column_default FROM information_schema.columns WHERE table_schema = 'public' AND table_name = :t AND column_name = 'org_id'"),
        {"t": table})).first()
    return None if row is None else (row[0] == "YES", row[1] or "")


async def _policy_qual(conn: AsyncConnection, table: str, name: str) -> Optional[str]:
    return (await conn.execute(text("SELECT qual FROM pg_policies WHERE schemaname = 'public' AND tablename = :t AND policyname = :p"),
                               {"t": table, "p": name})).scalar()


async def _rls_on(conn: AsyncConnection, table: str) -> bool:
    return bool((await conn.execute(text("SELECT relrowsecurity FROM pg_class WHERE oid = CAST(:t AS regclass)"), {"t": f"public.{table}"})).scalar())


async def ensure_tenancy(conn: AsyncConnection) -> None:
    """Idempotent: org_id columns, per-org keys, the app role, grants and RLS policies.
    Runs at every startup (after create_all) so new tables are covered too."""
    global _rls_ready
    if conn.dialect.name != "postgresql":
        return
    await conn.execute(text(f"""
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{APP_ROLE}') THEN
            CREATE ROLE {APP_ROLE} NOLOGIN NOSUPERUSER NOBYPASSRLS;
          END IF;
        END $$;"""))
    await conn.execute(text(f"GRANT {APP_ROLE} TO CURRENT_USER"))
    await conn.execute(text(f"GRANT USAGE ON SCHEMA public TO {APP_ROLE}"))
    await conn.execute(text(f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {APP_ROLE}"))
    await conn.execute(text(f"GRANT USAGE, SELECT, UPDATE ON ALL SEQUENCES IN SCHEMA public TO {APP_ROLE}"))

    # Each step checks first and changes only what is missing. ALTER TABLE, ENABLE ROW LEVEL SECURITY and CREATE/DROP POLICY take an
    # exclusive lock even when they change nothing: run on every start, they queued behind searches still running from the old process,
    # held up every other query on the table, and on 2026-12-02 deadlocked ("Application startup failed").
    for table in TENANT_TABLES:
        if not await _table_exists(conn, table):
            continue
        col = await _org_column(conn, table)
        if col is None:
            await conn.execute(text(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS org_id VARCHAR"))
            col = (True, "")
        await conn.execute(text(f"UPDATE {table} SET org_id = '{DEFAULT_ORG}' WHERE org_id IS NULL OR org_id IN ('', 'default')"))
        if "app.org_id" not in col[1]:
            await conn.execute(text(f"ALTER TABLE {table} ALTER COLUMN org_id SET DEFAULT {ORG_DEFAULT_SQL}"))
        if col[0]:
            await conn.execute(text(f"ALTER TABLE {table} ALTER COLUMN org_id SET NOT NULL"))
        if not await _table_exists(conn, f"ix_{table}_org_id"):
            await conn.execute(text(f"CREATE INDEX IF NOT EXISTS ix_{table}_org_id ON {table} (org_id)"))
        if not await _rls_on(conn, table):
            await conn.execute(text(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY"))
        if "app.org_id" not in (await _policy_qual(conn, table, "org_isolation") or ""):
            await conn.execute(text(f"DROP POLICY IF EXISTS org_isolation ON {table}"))
            await conn.execute(text(
                f"CREATE POLICY org_isolation ON {table} "
                f"USING (org_id = current_setting('app.org_id', true)) "
                f"WITH CHECK (org_id = current_setting('app.org_id', true))"
            ))

    # Client organisations use Outreach's own AI and telephony providers without holding or
    # seeing the keys: they may read (never change) the platform's provider connections.
    # Mailboxes and calendars stay private to each organisation.
    if await _table_exists(conn, "connections"):
        import os as _os

        from app.core.platform import platform_org_id

        platform = platform_org_id().replace("'", "")
        shared = ", ".join(f"'{g}'" for g in SHARED_PROVIDER_GROUPS)
        qual = await _policy_qual(conn, "connections", "platform_providers") or ""
        if f"'{platform}'" not in qual or not all(f"'{g}'" in qual for g in SHARED_PROVIDER_GROUPS):
            await conn.execute(text("DROP POLICY IF EXISTS platform_providers ON connections"))
            await conn.execute(text(
                f"CREATE POLICY platform_providers ON connections FOR SELECT "
                f"USING (org_id = '{platform}' AND group_name IN ({shared}))"
            ))

    # Fixed-id rows (id = "default") exist once per organisation.
    for table in PER_ORG_SINGLETONS:
        if not await _table_exists(conn, table):
            continue
        cols = (await conn.execute(text(
            "SELECT a.attname FROM pg_index i JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = ANY(i.indkey) "
            "WHERE i.indrelid = CAST(:t AS regclass) AND i.indisprimary"), {"t": table})).scalars().all()
        if set(cols) == {"id"}:
            await conn.execute(text(f"ALTER TABLE {table} DROP CONSTRAINT IF EXISTS {table}_pkey"))
            await conn.execute(text(f"ALTER TABLE {table} ADD PRIMARY KEY (id, org_id)"))

    # Names that were unique across the whole app are unique per organisation.
    if await _table_exists(conn, "meeting_event_types"):
        unique = (await conn.execute(text(
            "SELECT i.indisunique FROM pg_index i WHERE i.indexrelid = to_regclass('public.ix_meeting_event_types_slug')"))).scalar()
        if unique is None or unique:  # missing, or still the old app-wide unique one
            await conn.execute(text("DROP INDEX IF EXISTS ix_meeting_event_types_slug"))
            await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_meeting_event_types_slug ON meeting_event_types (slug)"))
        if not await _table_exists(conn, "uq_meeting_event_types_org_slug"):
            await conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS uq_meeting_event_types_org_slug ON meeting_event_types (org_id, slug)"))
    if await _table_exists(conn, "voices"):
        if (await conn.execute(text("SELECT 1 FROM pg_constraint WHERE conname = 'uq_voices_provider_voice'"))).first():
            await conn.execute(text("ALTER TABLE voices DROP CONSTRAINT IF EXISTS uq_voices_provider_voice"))
        if not await _table_exists(conn, "uq_voices_org_provider_voice"):
            await conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS uq_voices_org_provider_voice ON voices (org_id, provider, voice_id)"))
    await ensure_append_only(conn)
    _rls_ready = True
    logger.info("Organisation isolation (row-level security) is active on %d tables.", len(TENANT_TABLES))


# Permanent records: rows can be added, never changed or deleted (by the app or anyone else).
APPEND_ONLY_TABLES: List[str] = ["credit_awards"]


async def ensure_append_only(conn: AsyncConnection) -> None:
    await conn.execute(text("""
        CREATE OR REPLACE FUNCTION refuse_change() RETURNS trigger AS $$
        BEGIN
          RAISE EXCEPTION '% is a permanent record: rows cannot be changed or deleted', TG_TABLE_NAME;
        END $$ LANGUAGE plpgsql"""))
    for table in APPEND_ONLY_TABLES:
        if not await _table_exists(conn, table):
            continue
        if (await conn.execute(text("SELECT 1 FROM pg_trigger WHERE tgname = :n AND tgrelid = CAST(:t AS regclass)"),
                               {"n": f"{table}_append_only", "t": f"public.{table}"})).first():
            continue  # already there: re-creating it took an exclusive lock on every start
        await conn.execute(text(f"DROP TRIGGER IF EXISTS {table}_append_only ON {table}"))
        await conn.execute(text(
            f"CREATE TRIGGER {table}_append_only BEFORE UPDATE OR DELETE ON {table} "
            f"FOR EACH ROW EXECUTE FUNCTION refuse_change()"))


def mark_ready(value: bool = True) -> None:
    global _rls_ready
    _rls_ready = value
