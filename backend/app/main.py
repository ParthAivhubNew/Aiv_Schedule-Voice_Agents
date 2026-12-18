from dotenv import load_dotenv
load_dotenv()
from app.core.schema_guard import add_column  # noqa: E402

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Request, Depends, BackgroundTasks
from app.core import test_copy as TEST_COPY
TEST_COPY.install()  # before anything can open a connection: in the test copy nothing reaches a real person (core/test_copy.py)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import JSONResponse
from app.services.data_access import AccessDenied as DataAccessDenied
from contextlib import asynccontextmanager
from sqlalchemy.ext.asyncio import AsyncSession
from pathlib import Path
import os
import asyncio
import logging
import uuid

from app.config import settings
from app.database import engine, Base, get_db
from app.seed_data import seed_database
from app.websockets.call_hub import call_hub

from app.api.auth import router as auth_router
from app.api.signup import router as signup_router
from app.api.credits import router as credits_router
from app.api.billing import router as billing_router
from app.api.admin_portal import router as admin_portal_router
from app.api.voice_studio import router as voice_studio_router
from app.api.telnyx_numbers import router as telnyx_numbers_router
from app.api.whatsapp_inbox import router as whatsapp_inbox_router
from app.api.missions import router as missions_router
from app.api.prospects import router as prospects_router
from app.api.calls import router as calls_router
from app.api.meetings import router as meetings_router
from app.api.schedule import router as schedule_router
from app.api.meeting_links import router as meeting_links_router
from app.api.profile import router as profile_router
from app.api.connections import router as connections_router
from app.api.own_keys import router as own_keys_router
from app.api.analytics import router as analytics_router
from app.api.scheduler import router as scheduler_router
from app.api.scheduler_insights import router as scheduler_insights_router
from app.api.scheduler_tools import public_router as scheduler_public_router, router as scheduler_tools_router
from app.api.logs import router as logs_router
from app.api.sip_webhook import router as sip_webhook_router
from app.api.telnyx_assistant_webhook import router as telnyx_assistant_webhook_router
from app.api.enrichment import router as enrichment_router
from app.api.lead_accounts import router as lead_accounts_router
from app.api.leadgen_connectors import router as leadgen_connectors_router
from app.api.lead_notes import router as lead_notes_router
from app.api.lead_checks import router as lead_checks_router
from app.api.lead_assistant import router as lead_assistant_router
from app.api.plugin_assistant import router as plugin_assistant_router
from app.api.assistant_feedback import router as assistant_feedback_router
from app.api.agent import router as agent_router
from app.api.mail_prefs import router as mail_prefs_router
from app.api.lead_lists import router as lead_lists_router
from app.api.lia import router as lia_router  # Phase 7c
from app.api.saved_searches import router as saved_searches_router  # Phase 4
from app.api.connected import router as connected_router
from app.api.connected_home import router as connected_home_router
from app.api.connected_social import router as connected_social_router
from app.api.calcom import router as calcom_router
from app.api.livekit_router import router as livekit_router
from app.api.vapi_router import router as vapi_router
from app.api.retell_router import router as retell_router
from app.api.custom_voice_router import router as custom_voice_router
from app.api.conversation_templates import router as conversation_templates_router
from app.api.call_lists import router as call_lists_router
from app.api.call_schedules import router as call_schedules_router
from app.api.legal import router as legal_router
from app.api.partner_docs import router as partner_docs_router
from app.api.diagnostics import router as diagnostics_router
from app.api.voices import router as voices_router
from app.api.numbers import router as numbers_router
from app.api.number_check import router as number_check_router
from app.api.tps_check import router as tps_check_router
from app.api.org_policy import router as org_policy_router
from app.api.org_exclusions import router as org_exclusions_router
from app.api.brands import public_router as brand_public_router, staff_router as brand_staff_router
from app.api.fsb import router as fsb_router
from app.api.exports import router as exports_router
from app.api.data_access import router as data_access_router
from app.api.territory import router as territory_router
from app.services import consent_ledger as _consent_ledger  # noqa: F401  (installs the session hook that logs every consent)
from app.api.team_activity import router as team_activity_router
from app.api.email_outreach import router as email_outreach_router
from app.api.email_design import router as email_design_router
from app.api.journeys import router as journeys_router
from app.api.eligibility import router as eligibility_router, staff_router as consent_staff_router
from app.api.icp import router as icp_router, staff_router as fit_weights_staff_router
from app.api.mail_client import router as mail_client_router
from app.api.developer_keys import router as developer_keys_router
from app.api.developer_webhooks import router as developer_webhooks_router
from app.api.partners import router as partners_router
from app.api.embed import router as embed_router
from app.api.embed_connect import router as embed_connect_router
from app.api.v1_public import router as v1_public_router
from app.api.jobs import router as jobs_router
from app.api.human_calls import router as human_calls_router
from app.api.call_permissions import router as call_permissions_router  # Phase 7a
from app.api.inbound_forms import public_router as inbound_public_router, router as inbound_router
from app.api.site_visits import public_router as site_public_router, router as site_router
from app.api.deals import router as deals_router
from app.api.linkedin_signin import router as linkedin_signin_router
from app.api.person_phone_hook import router as person_phone_hook_router
from app.api.support import router as support_router, webhook_router as support_webhook_router
from app.public_api.preview import router as preview_router
from app.websockets.media_stream import router as media_stream_router

logging.basicConfig(level=logging.INFO)
# One INFO line per outgoing HTTP call (the Companies House download alone makes two a second) filled the 500 KB container log in about
# four minutes, so an error from earlier in the day was gone before anyone looked. Their failures still show as warnings.
for _noisy in ("httpx", "httpcore"):
    logging.getLogger(_noisy).setLevel(logging.WARNING)
logger = logging.getLogger(__name__)


async def _social_publish_due_loop():
    """Auto-publish due social posts on a timer, so scheduling works with no browser open."""
    from app.database import AsyncSessionLocal
    from app.api.scheduler import run_publish_due
    from app.core.tenancy import org_scope
    from app.core.orgs import active_org_ids
    while True:
        try:
            await asyncio.sleep(60)
            for org_id in await active_org_ids():
                with org_scope(org_id):
                    async with AsyncSessionLocal() as db:
                        result = await run_publish_due(db)
                    if result.get("published"):
                        logger.info(f"[Social Auto-Publish] {org_id}: published {len(result['published'])} due post(s).")
        except asyncio.CancelledError:
            raise
        except Exception as loop_err:
            logger.warning(f"[Social Auto-Publish] Cycle failed: {loop_err}")


async def _call_schedule_loop():
    """Start scheduled call runs at their time, with no browser open."""
    import time as _time
    from app.database import AsyncSessionLocal
    from app.services import call_schedule_engine
    from app.core.tenancy import org_scope
    from app.core.orgs import active_org_ids
    while True:
        try:
            await asyncio.sleep(30)
            for org_id in await active_org_ids():
                with org_scope(org_id):
                    async with AsyncSessionLocal() as db:
                        started = await call_schedule_engine.tick(db, _time.time() * 1000)
                    if started:
                        logger.info(f"[Call schedules] {org_id}: started {started} run(s).")
        except asyncio.CancelledError:
            raise
        except Exception as loop_err:
            logger.warning(f"[Call schedules] Cycle failed: {loop_err}")


async def _credits_settle_loop():
    """Charge credits for finished calls and AI posts every few minutes (never during a call)."""
    from app.services.credits import settle_all_orgs
    while True:
        try:
            await asyncio.sleep(300)
            await settle_all_orgs()
            from app.services.credits import nightly_check_all

            await nightly_check_all()  # yesterday's opening + added - used = closing, per organisation and wallet, once a day
            from app.services.telnyx_usage import reconcile_due

            await reconcile_due()
            from app.services.whatsapp_signup import check_all

            await check_all()  # numbers waiting to go live on WhatsApp
        except asyncio.CancelledError:
            raise
        except Exception as loop_err:
            logger.warning(f"[Credits] Settle cycle failed: {loop_err}")


# Monthly phone number rental and release-on-unpaid-rental are handled inside
# app.services.credits.settle() (reuses the existing 5-minute settle loop below instead of a
# second, duplicate billing loop — see its comments for why).


async def _telnyx_number_health_loop():
    """Re-check already-active numbers and approved business verifications against Telnyx once
    an hour, in case Telnyx suspended, held or revoked one without sending a webhook (it doesn't
    promise one for every compliance action) — so staff and the affected customer find out the
    same day either way, not only when calls start silently failing."""
    from app.database import AsyncSessionLocal
    from app.core.tenancy import org_scope
    from app.core.orgs import active_org_ids
    from app.services import telnyx_provisioning as TP
    while True:
        try:
            await asyncio.sleep(3600)
            if not TP.platform_ready():
                continue
            for org_id in await active_org_ids():
                with org_scope(org_id):
                    async with AsyncSessionLocal() as db:
                        setup = await TP.get_setup(db)
                        if setup is None or setup.status != "ready":
                            continue
                        await TP.sweep_active_numbers(db, TP.client_for(setup))
                        await db.commit()
        except asyncio.CancelledError:
            raise
        except Exception as loop_err:
            logger.warning(f"[Telnyx] Number health sweep failed: {loop_err}")


async def _platform_balance_check_loop():
    """Every 6 hours: poll every platform provider we can get a real balance from, track how
    fast each is actually depleting, and email staff when one goes low or critical (see
    app.services.platform_balances), and separately check for any Data Source batch run that's
    stalled (see app.services.data_sources) -- same cadence, no reason for a second timer."""
    from app.core.tenancy import system_scope
    from app.database import AsyncSessionLocal
    from app.services.platform_balances import check_and_alert
    while True:
        try:
            await asyncio.sleep(21600)
            with system_scope():
                async with AsyncSessionLocal() as db:
                    await check_and_alert(db)
                async with AsyncSessionLocal() as db:  # paid providers used with no price count as $0: tell staff once a day
                    from app.services.ai_pricing import alert_unpriced

                    await alert_unpriced(db)
                    await db.commit()
                async with AsyncSessionLocal() as db:
                    from app.services.data_sources import check_stuck_runs

                    await check_stuck_runs(db)
        except asyncio.CancelledError:
            raise
        except Exception as loop_err:
            logger.warning(f"[Balances] Check cycle failed: {loop_err}")


async def _source_refresh_loop():
    """Every 6 hours (first check 5 minutes after start): load again every official register whose scheduled refresh is due, and tell staff
    about any that is late (see app.services.data_sources.refresh_due)."""
    from app.core.tenancy import system_scope
    from app.database import AsyncSessionLocal
    from app.services.data_sources import refresh_due

    await asyncio.sleep(300)
    while True:
        try:
            with system_scope():
                async with AsyncSessionLocal() as db:
                    got = await refresh_due(db)
                    if got["started"]:
                        logger.info(f"[data_sources] scheduled refresh started: {', '.join(got['started'])}")
        except asyncio.CancelledError:
            raise
        except Exception as loop_err:
            logger.warning(f"[data_sources] scheduled refresh failed: {loop_err}")
        await asyncio.sleep(21600)


async def _staff_digest_loop():
    """Every few minutes: one email to staff admins with every new alert (app.services.ai_errors.send_digest), not one per alert."""
    from app.services.ai_errors import DIGEST_TICK_SECONDS, send_digest
    await asyncio.sleep(90)
    while True:
        try:
            await send_digest()
        except asyncio.CancelledError:
            raise
        except Exception as loop_err:
            logger.warning(f"[Alerts] Staff digest failed: {loop_err}")
        await asyncio.sleep(DIGEST_TICK_SECONDS)


async def _telnyx_floor_loop():
    """Every 15 minutes: one cheap Telnyx balance read, emailing staff at the $2 / $1.5 floors
    (see app.services.platform_balances.check_telnyx_floor). Emails repeat at most once a day."""
    from app.core.tenancy import system_scope
    from app.database import AsyncSessionLocal
    from app.services.platform_balances import check_telnyx_floor
    await asyncio.sleep(60)
    while True:
        try:
            with system_scope():
                async with AsyncSessionLocal() as db:
                    await check_telnyx_floor(db)
        except asyncio.CancelledError:
            raise
        except Exception as loop_err:
            logger.warning(f"[Balances] Telnyx floor check failed: {loop_err}")
        await asyncio.sleep(900)


async def _find_leads_warm_loop():
    """Keeps the opening Find Leads list ready: read once soon after start-up, then every 15 minutes."""
    await asyncio.sleep(5)
    while True:
        try:
            from app.api.lead_accounts import warm_browse_pages

            await warm_browse_pages()
        except asyncio.CancelledError:
            raise
        except Exception as warm_err:
            logger.warning(f"[FindLeads] Warm-up failed: {warm_err}")
        await asyncio.sleep(900)


async def _registry_feeds_start():
    """The two Companies House live streams, the daily Gazette pull and the accounts files (employee figures). Each one waits quietly when its key is not saved yet."""
    from app.services import accounts_employees as AE
    from app.services import registry_feeds as RF

    await asyncio.sleep(30)
    tasks = [asyncio.create_task(RF.stream_loop(feed)) for feed in RF.STREAMS] + [asyncio.create_task(RF.gazette_loop()), asyncio.create_task(AE.accounts_loop())]
    try:
        await asyncio.gather(*tasks)
    except asyncio.CancelledError:
        for t in tasks:
            t.cancel()
        raise


async def _billing_upkeep_loop():
    """Every few hours: put each company's plans right with Stripe's view (a lost webhook never leaves anyone without the
    credits they paid for or with a plan that has ended), and send last month's report to the owner from the 1st."""
    await asyncio.sleep(600)
    while True:
        try:
            from app.services import billing as B
            from app.services.billing_events import send_due_report

            await B.reconcile_all()
            await send_due_report()
        except asyncio.CancelledError:
            raise
        except Exception as loop_err:
            logger.warning(f"[Billing] Upkeep cycle failed: {loop_err}")
        await asyncio.sleep(6 * 3600)


async def _social_token_refresh_loop():
    """Once a day: renew social logins that end within a week and email staff (never customers)
    about any that need a reconnect. First pass shortly after start so a restart never skips a day."""
    from app.core.tenancy import system_scope
    from app.database import AsyncSessionLocal
    from app.services.social_tokens import run_daily_pass
    delay = 300
    while True:
        try:
            await asyncio.sleep(delay)
            delay = 86400
            with system_scope():
                async with AsyncSessionLocal() as db:
                    await run_daily_pass(db)
        except asyncio.CancelledError:
            raise
        except Exception as loop_err:
            logger.warning(f"[Social Tokens] Daily pass failed: {loop_err}")


async def _social_results_loop():
    """Every hour, per organisation: read published posts' results and followers back from the networks
    (each channel only when its own refresh interval has passed: 6 hours, X once a day), run Listening
    searches that are due, send weekly/monthly reports that are due, and refresh the learned brand style
    once a week. Each job runs on its own, so one failing never stops the others."""
    from app.database import AsyncSessionLocal
    from app.core.tenancy import org_scope
    from app.core.orgs import active_org_ids
    from app.services import brand_voice, social_listening, social_reports
    from app.services.social_metrics import sync_org

    jobs = (("results", lambda db, org: sync_org(db)), ("listening", lambda db, org: social_listening.run_due(db)),
            ("reports", social_reports.send_due), ("learned style", lambda db, org: brand_voice.maybe_relearn(db)))
    await asyncio.sleep(900)
    while True:
        try:
            for org_id in await active_org_ids():
                for name, job in jobs:
                    try:
                        with org_scope(org_id):
                            async with AsyncSessionLocal() as db:
                                await job(db, org_id)
                    except asyncio.CancelledError:
                        raise
                    except Exception as job_err:
                        logger.warning(f"[Social] {name} for {org_id} failed: {job_err}")
        except asyncio.CancelledError:
            raise
        except Exception as loop_err:
            logger.warning(f"[Social Results] Sync cycle failed: {loop_err}")
        await asyncio.sleep(3600)


async def _fx_rates_loop():
    """The ECB exchange rates, read soon after start and then twice a day (services/fx.py), so dollar costs compare with pound payments."""
    from app.core.tenancy import system_scope
    from app.database import AsyncSessionLocal
    from app.services import fx

    await asyncio.sleep(30)
    while True:
        try:
            with system_scope():
                async with AsyncSessionLocal() as db:
                    await fx.refresh(db)
        except asyncio.CancelledError:
            raise
        except Exception as fx_err:
            logger.warning(f"[fx] refresh failed: {fx_err}")
        await asyncio.sleep(12 * 3600)


async def _connector_stats_loop():
    """The Leads Connectors screen's record counts (services/connector_catalog.refresh_stats): read-only, but it reads every shared company
    record, so it waits 10 minutes after start, runs only when the last count is a day old, and checks again every hour."""
    from app.services import connector_catalog

    await asyncio.sleep(600)
    while True:
        try:
            if await connector_catalog.stats_due():
                done = await connector_catalog.refresh_stats()
                logger.info(f"[connectors] counted {len(done['records'])} sources in {done['seconds']}s")
        except asyncio.CancelledError:
            raise
        except Exception as stats_err:
            logger.warning(f"[connectors] count failed: {stats_err}")
        await asyncio.sleep(3600)


async def _data_retention_loop():
    """Once a day, when staff have switched retention on: old call recordings, searched-for names and supplier logs go
    (services/data_retention.py). Off in the test copy: it deletes."""
    from app.services import data_retention

    await asyncio.sleep(900)
    while True:
        try:
            out = await data_retention.daily()
            if out:
                logger.info(f"[retention] {out.get('done')}")
        except asyncio.CancelledError:
            raise
        except Exception as retention_err:
            logger.warning(f"[retention] run failed: {retention_err}")
        await asyncio.sleep(3600)


async def _provider_budget_loop():
    """Every 15 minutes: staff hear when a supplier passes 80% and 100% of its monthly budget (services/provider_budgets.py)."""
    from app.services import provider_budgets

    await asyncio.sleep(300)
    while True:
        try:
            sent = await provider_budgets.check()
            if sent:
                logger.info(f"[budgets] alerts: {', '.join(sent)}")
        except asyncio.CancelledError:
            raise
        except Exception as budget_err:
            logger.warning(f"[budgets] check failed: {budget_err}")
        await asyncio.sleep(900)


async def _demo_expiry_loop():
    """Every hour: demo organisations past their end date are suspended (services/demo_orgs.py)."""
    from app.services import demo_orgs

    await asyncio.sleep(120)
    while True:
        try:
            await demo_orgs.end_expired()
        except asyncio.CancelledError:
            raise
        except Exception as demo_err:
            logger.warning(f"[demo_orgs] expiry check failed: {demo_err}")
        await asyncio.sleep(3600)


async def _scheduled_email_loop():
    """Every minute, per organisation: send one-off emails whose "send later" time has come."""
    from app.database import AsyncSessionLocal
    from app.core.tenancy import org_scope
    from app.core.orgs import active_org_ids
    from app.services import scheduled_sends

    while True:
        try:
            await asyncio.sleep(60)
            for org_id in await active_org_ids():
                try:
                    with org_scope(org_id):
                        async with AsyncSessionLocal() as db:
                            sent = await scheduled_sends.send_due(db)
                    if sent:
                        logger.info(f"[Scheduled emails] {org_id}: sent {sent}.")
                except asyncio.CancelledError:
                    raise
                except Exception as job_err:
                    logger.warning(f"[Scheduled emails] {org_id} failed: {job_err}")
        except asyncio.CancelledError:
            raise
        except Exception as loop_err:
            logger.warning(f"[Scheduled emails] Cycle failed: {loop_err}")


async def _human_calls_loop():
    """Every 5 minutes, per organisation: close browser calls whose tab died, start waiting transcripts, delete old audio."""
    from app.database import AsyncSessionLocal
    from app.core.tenancy import org_scope
    from app.core.orgs import active_org_ids
    from app.services import human_calls

    await asyncio.sleep(120)
    while True:
        try:
            for org_id in await active_org_ids():
                try:
                    with org_scope(org_id):
                        async with AsyncSessionLocal() as db:
                            await human_calls.sweep(db)
                except asyncio.CancelledError:
                    raise
                except Exception as job_err:
                    logger.warning(f"[Human calls] sweep for {org_id} failed: {job_err}")
        except asyncio.CancelledError:
            raise
        except Exception as loop_err:
            logger.warning(f"[Human calls] sweep failed: {loop_err}")
        await asyncio.sleep(300)


@asynccontextmanager
async def lifespan(app: FastAPI):
    if "postgres_secure_password_2026" in str(os.getenv("DATABASE_URL", "")):
        logger.warning("DATABASE_URL uses the public default password from docker-compose.yml. Set POSTGRES_PASSWORD in .env on any "
                       "server that is reachable from outside.")
    logger.info("Initializing database tables...")
    async with engine.begin() as conn:
        # Enable pgvector extension if running on PostgreSQL
        if not str(engine.url).startswith("sqlite"):
            try:
                from sqlalchemy import text
                await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector;"))
                logger.info("Verified pgvector extension enabled.")
            except Exception as ext_err:
                logger.warning(f"Could not enable pgvector extension directly: {ext_err}")
        await conn.run_sync(Base.metadata.create_all)
        from app.services.email_schema import ensure_email_schema
        await ensure_email_schema(conn)
        # Safe migration for new columns on existing tables (PostgreSQL & SQLite)
        try:
            from sqlalchemy import text
            await add_column(conn, ("ALTER TABLE voice_assistants ADD COLUMN IF NOT EXISTS settings JSON;"))
        except Exception as col_err:
            logger.warning(f"Could not add voice_assistants.settings: {col_err}")
        try:
            from sqlalchemy import text
            await add_column(conn, ("ALTER TABLE live_calls ADD COLUMN IF NOT EXISTS carrier_sid VARCHAR;"))
        except Exception:
            try:
                await conn.execute(text("ALTER TABLE live_calls ADD COLUMN carrier_sid VARCHAR;"))
            except Exception:
                pass

        try:
            from sqlalchemy import text
            await add_column(conn, ("ALTER TABLE knowledge_sources ADD COLUMN IF NOT EXISTS chunk_count INTEGER DEFAULT 0;"))
        except Exception:
            try:
                await conn.execute(text("ALTER TABLE knowledge_sources ADD COLUMN chunk_count INTEGER DEFAULT 0;"))
            except Exception:
                pass

        try:
            from sqlalchemy import text
            await add_column(conn, ("ALTER TABLE knowledge_sources ADD COLUMN IF NOT EXISTS last_error TEXT;"))
        except Exception:
            try:
                await conn.execute(text("ALTER TABLE knowledge_sources ADD COLUMN last_error TEXT;"))
            except Exception:
                pass

        try:
            from sqlalchemy import text
            await add_column(conn, ("ALTER TABLE knowledge_sources ADD COLUMN IF NOT EXISTS crawled_at TIMESTAMPTZ;"))
        except Exception:
            try:
                await conn.execute(text("ALTER TABLE knowledge_sources ADD COLUMN crawled_at TIMESTAMP;"))
            except Exception:
                pass

        for col, col_type in [
            ("topic_id", "VARCHAR"),
            ("schedule_id", "VARCHAR"),
            ("tone", "VARCHAR"),
            ("image_url", "TEXT"),
            ("image_prompt", "TEXT"),
            ("hook", "TEXT"),
            ("linkedin_copy", "TEXT"),
            ("x_copy", "TEXT"),
            ("facebook_copy", "TEXT"),
            ("instagram_copy", "TEXT"),
            ("threads_copy", "TEXT"),
            ("hashtags", "JSON"),
            ("cta", "TEXT"),
            ("first_comment", "TEXT"),
            ("alt_text", "TEXT"),
            ("publish_results", "JSON"),
            ("published_at", "VARCHAR"),
        ]:
            try:
                await add_column(conn, (f"ALTER TABLE social_posts ADD COLUMN IF NOT EXISTS {col} {col_type};"))
            except Exception:
                try:
                    await conn.execute(text(f"ALTER TABLE social_posts ADD COLUMN {col} {col_type};"))
                except Exception:
                    pass

        # Safe migration for conversation_templates: business rules + demo script
        # (migrated in from CompanyProfile's old Call Script & Rules fields)
        for col, col_type in [
            ("custom_rules", "TEXT"),
            ("demo_script", "TEXT"),
        ]:
            try:
                await add_column(conn, (f"ALTER TABLE conversation_templates ADD COLUMN IF NOT EXISTS {col} {col_type};"))
            except Exception:
                try:
                    await conn.execute(text(f"ALTER TABLE conversation_templates ADD COLUMN {col} {col_type};"))
                except Exception:
                    pass

        # Safe migration for meetings table Cal.com columns
        for col, col_type in [
            ("host_email", "VARCHAR DEFAULT 'admin@aivhub.io'"),
            ("attendee_email", "VARCHAR"),
            ("calcom_booking_id", "VARCHAR"),
            ("event_type_slug", "VARCHAR DEFAULT '15-min-discovery'"),
            ("cancellation_reason", "TEXT"),
            ("host_timezone", "VARCHAR DEFAULT 'Europe/London'"),
            ("prospect_timezone", "VARCHAR"),
            ("prospect_date", "VARCHAR"),
            ("prospect_time", "VARCHAR"),
            ("starts_at_utc", "TIMESTAMP"),
        ]:
            try:
                await add_column(conn, (f"ALTER TABLE meetings ADD COLUMN IF NOT EXISTS {col} {col_type};"))
            except Exception:
                try:
                    await conn.execute(text(f"ALTER TABLE meetings ADD COLUMN {col} {col_type};"))
                except Exception:
                    pass

        for col, col_type in [
            ("spoken_name", "VARCHAR"),
            ("call_opener", "TEXT"),
            ("call_hook", "TEXT"),
            ("closing_ask", "TEXT"),
            ("custom_rules", "TEXT"),
            ("demo_script", "TEXT"),
            ("calendar_mode", "VARCHAR DEFAULT 'internal'"),
            ("default_outbound_template_id", "VARCHAR"),
            ("default_inbound_template_id", "VARCHAR"),
            ("week_start", "VARCHAR DEFAULT 'monday'"),
            ("time_format", "VARCHAR DEFAULT '24h'"),
            ("approver_emails", "JSON"),
        ]:
            try:
                await add_column(conn, (f"ALTER TABLE company_profile ADD COLUMN IF NOT EXISTS {col} {col_type};"))
            except Exception:
                try:
                    await conn.execute(text(f"ALTER TABLE company_profile ADD COLUMN {col} {col_type};"))
                except Exception:
                    pass

        try:
            from sqlalchemy import text
            await add_column(conn, ("ALTER TABLE org_telnyx ADD COLUMN IF NOT EXISTS credential_connection_id VARCHAR DEFAULT '';"))
        except Exception:
            pass

        try:
            from sqlalchemy import text
            await add_column(conn, ("ALTER TABLE social_oauth_apps ADD COLUMN IF NOT EXISTS config_id VARCHAR DEFAULT '';"))
        except Exception:
            try:
                await conn.execute(text("ALTER TABLE social_oauth_apps ADD COLUMN config_id VARCHAR DEFAULT '';"))
            except Exception:
                pass

        for col, col_type in [
            ("prospect_timezone_override", "VARCHAR"),
            ("working_hours_by_day", "JSON"),
            ("slot_step_minutes", "INTEGER DEFAULT 15"),
            ("flex_minutes", "INTEGER DEFAULT 0"),
            ("booking_policy", "JSON"),
            ("invite_html_attendee", "TEXT"),
            ("invite_html_host", "TEXT"),
        ]:
            try:
                await add_column(conn, (f"ALTER TABLE calcom_settings ADD COLUMN IF NOT EXISTS {col} {col_type};"))
            except Exception:
                try:
                    await conn.execute(text(f"ALTER TABLE calcom_settings ADD COLUMN {col} {col_type};"))
                except Exception:
                    pass

        for col, col_type in [
            ("prospect_timezone", "VARCHAR"),
            ("carrier", "VARCHAR"),
        ]:
            try:
                await add_column(conn, (f"ALTER TABLE live_calls ADD COLUMN IF NOT EXISTS {col} {col_type};"))
            except Exception:
                try:
                    await conn.execute(text(f"ALTER TABLE live_calls ADD COLUMN {col} {col_type};"))
                except Exception:
                    pass

        for col, col_type in [
            ("kind", "VARCHAR DEFAULT 'phone'"),
            ("phone", "VARCHAR"),
            ("email", "VARCHAR"),
            ("video_link", "VARCHAR"),
            ("platform", "VARCHAR"),
            ("address", "VARCHAR"),
            ("notes", "TEXT"),
            ("whatsapp_to", "VARCHAR"),
            ("notify_whatsapp", "BOOLEAN DEFAULT 0"),
            ("meeting_id", "VARCHAR"),
        ]:
            try:
                await add_column(conn, (f"ALTER TABLE schedule_items ADD COLUMN IF NOT EXISTS {col} {col_type};"))
            except Exception:
                try:
                    await conn.execute(text(f"ALTER TABLE schedule_items ADD COLUMN {col} {col_type};"))
                except Exception:
                    pass

        # Safe migration for multi-tenant org_id
        for tbl in ["operators", "company_profile", "missions", "live_calls", "connections"]:
            try:
                await add_column(conn, (f"ALTER TABLE {tbl} ADD COLUMN IF NOT EXISTS org_id VARCHAR;"))
            except Exception:
                try:
                    await conn.execute(text(f"ALTER TABLE {tbl} ADD COLUMN org_id VARCHAR;"))
                except Exception:
                    pass
        try:
            await conn.execute(text("""
                INSERT INTO organizations (id, name, slug, status)
                VALUES ('org_default', 'Default Organization', 'default', 'active')
                ON CONFLICT (id) DO NOTHING;
            """))
        except Exception:
            try:
                await conn.execute(text("""
                    INSERT OR IGNORE INTO organizations (id, name, slug, status)
                    VALUES ('org_default', 'Default Organization', 'default', 'active');
                """))
            except Exception:
                pass
        for tbl in ["operators", "company_profile", "missions", "live_calls"]:
            try:
                await conn.execute(text(f"UPDATE {tbl} SET org_id = 'org_default' WHERE org_id IS NULL;"))
            except Exception:
                pass

    # Numbered schema/data steps (new columns, hashed passwords, roles) run before anything
    # reads the tables through the models, so an upgrade never queries a missing column.
    from app.core.migrations import run_migrations
    from app.core.security import resolve_signing_key
    async with engine.begin() as conn:
        await run_migrations(conn)
    try:  # the one cost ledger over every provider log (services/cost_ledger.py); remade each start so it always matches the code
        from app.services.cost_ledger import create_view

        async with engine.begin() as conn:
            await create_view(conn)
    except Exception as view_err:
        logger.warning(f"[cost ledger] view not made: {view_err}")
    try:  # every provider file with a known price gets its Model Pricing row once (app/providers/registry.py); staff prices always win
        from app.core.tenancy import system_scope
        from app.database import AsyncSessionLocal
        from app.providers import registry as provider_registry

        with system_scope():
            async with AsyncSessionLocal() as s:
                if await provider_registry.seed_prices(s):
                    await s.commit()
        for where, why in provider_registry.problems().items():
            logger.warning(f"[providers] {where} left out: {why}")
    except Exception as reg_err:
        logger.warning(f"[providers] prices not seeded: {reg_err}")
    from app.providers import generic_http  # e-mail finders staff set up in the portal, with no code; never stops start-up

    if await generic_http.load():
        logger.info("[providers] settings-made providers loaded")
    await seed_database()
    try:  # saved companies take the stage their logged territory activity gives (once per start; it only moves stages forward)
        from app.core.tenancy import system_scope
        from app.database import AsyncSessionLocal
        from app.services.territory import backfill_stages

        with system_scope():
            async with AsyncSessionLocal() as stage_db:
                moved = await backfill_stages(stage_db)
                await stage_db.commit()
        if moved:
            logger.info(f"[territory] {moved} saved companies moved to the stage their logged activity gives")
    except Exception as stage_err:
        logger.warning(f"[territory] stages not brought into line: {stage_err}")
    # Organisation isolation: org_id columns, per-org keys, app role and RLS policies.
    from app.core.tenancy import ensure_tenancy
    async with engine.begin() as conn:
        await ensure_tenancy(conn)
    # No login or organisation is made by code at start-up: demo organisations are made by staff (plan 12, B7).
    # A brand-new database seeds provider rows into Aivhub; they belong to the platform.
    from app.core.platform import split_platform
    async with engine.begin() as conn:
        await split_platform(conn)
    try:  # the built-in client our own browser extension signs people in with (services/partners.py); never stops start-up
        from app.services.partners import ensure_first_party

        await ensure_first_party()
    except Exception as fp_err:
        logger.warning(f"[partners] built-in extension client not made: {fp_err}")
    await resolve_signing_key()
    try:
        from app.services.agent_runs import mark_interrupted
        stopped = await mark_interrupted()
        if stopped:
            logger.warning(f"{stopped} assistant run(s) were mid-step when the server stopped; they are marked interrupted and can be resumed.")
    except Exception as run_err:
        logger.warning(f"Could not check interrupted assistant runs: {run_err}")
    try:
        from app.services.data_sources import recover_after_restart
        resumed = await recover_after_restart()
        if resumed:
            logger.warning(f"{resumed} company-people run(s) were running when the server stopped; carrying on from where they left off.")
    except Exception as run_err:
        logger.warning(f"Could not recover data-source runs: {run_err}")
    try:
        from app.services.fsb_import import recover_after_restart as fsb_recover
        if await fsb_recover():
            logger.warning("FSB import(s) were matching when the server stopped; carrying on from where they left off.")
    except Exception as run_err:
        logger.warning(f"Could not recover FSB imports: {run_err}")
    from app.services.telnyx_client import refresh_saved_key
    await refresh_saved_key()
    from app.services.platform_mailbox import refresh as refresh_platform_mailbox
    await refresh_platform_mailbox()
    from app.core.staff import ensure_bootstrap_staff
    await ensure_bootstrap_staff()
    try:
        from app.core.platform import ensure_aivhub_ready
        await ensure_aivhub_ready()
    except Exception as aivhub_err:
        logger.warning(f"Aivhub demo setup skipped: {aivhub_err}")
    if (settings.LIVEKIT_API_SECRET or "").startswith("secret1234567890") or (settings.LIVEKIT_API_KEY or "") == "devkey":
        logger.warning(
            "LiveKit is using the development key/secret that is published in the repository. "
            "Anyone can create LiveKit room tokens with it. Set LIVEKIT_API_KEY / LIVEKIT_API_SECRET "
            "(and the same pair in livekit.yaml) to new random values."
        )
    try:
        from app.database import AsyncSessionLocal
        from app.models.models import LiveCall
        from sqlalchemy.future import select as sweep_select
        async with AsyncSessionLocal() as sweep_db:
            orphans = (await sweep_db.execute(
                sweep_select(LiveCall).where(LiveCall.ended == False)
            )).scalars().all()
            for orphan in orphans:
                orphan.ended = True
                orphan.state = "ended"
                orphan.transcript = (orphan.transcript or []) + [
                    "System: Call auto-closed on server restart — no live session could have survived the process restart."
                ]
            if orphans:
                await sweep_db.commit()
                logger.warning(f"[Startup Sweep] Closed {len(orphans)} orphaned live call(s) left over from a previous process (crash/restart).")
    except Exception as sweep_err:
        logger.warning(f"[Startup Sweep] Could not sweep orphaned live calls: {sweep_err}")
    try:
        from app.database import AsyncSessionLocal
        from app.models.models import Connection
        from app.services.secret_box import seal_config
        from sqlalchemy.future import select
        from app.core.platform import platform_org_id
        from app.core.tenancy import org_scope
        # Built-in provider rows belong to the platform (Outreach), never to a client company.
        with org_scope(platform_org_id()):
            async with AsyncSessionLocal() as init_db:
                # Auto-configure LiveKit (self-hosted) connection if missing or not configured
                r_lk = await init_db.execute(
                    select(Connection).where(
                        Connection.group_name == "Voice Orchestration",
                        Connection.name.ilike("%livekit%")
                    )
                )
                lk_conn = r_lk.scalars().first()
                # Only ever mark this "connected" when a real LIVEKIT_API_KEY is configured —
                # never from the "devkey"/dev-default fallback, so the UI doesn't show a
                # connection as active/saved when nobody actually configured one.
                has_real_livekit_key = bool(settings.LIVEKIT_API_KEY and settings.LIVEKIT_API_KEY != "devkey")
                if not lk_conn:
                    lk_conn = Connection(
                        id=f"c_vo_livekit_{uuid.uuid4().hex[:6]}",
                        group_name="Voice Orchestration",
                        name="LiveKit (self-hosted)",
                        status="connected" if has_real_livekit_key else "not_configured",
                        config=seal_config({
                            "api_key": settings.LIVEKIT_API_KEY or "",
                            "api_secret": settings.LIVEKIT_API_SECRET or "",
                            "base_url": settings.LIVEKIT_URL or "ws://localhost:7880",
                        }) if has_real_livekit_key else {"base_url": settings.LIVEKIT_URL or "ws://localhost:7880"},
                        api_key_masked=f"{settings.LIVEKIT_API_KEY[:4]}••••" if has_real_livekit_key else None,
                    )
                    init_db.add(lk_conn)
                    await init_db.commit()
                    logger.info("Auto-configured LiveKit (self-hosted) connection row (status=%s).", lk_conn.status)
                elif has_real_livekit_key and lk_conn.status != "connected":
                    lk_conn.status = "connected"
                    if not lk_conn.config or not isinstance(lk_conn.config, dict):
                        lk_conn.config = seal_config({
                            "api_key": settings.LIVEKIT_API_KEY,
                            "api_secret": settings.LIVEKIT_API_SECRET or "",
                            "base_url": settings.LIVEKIT_URL or "ws://localhost:7880",
                        })
                    lk_conn.api_key_masked = lk_conn.api_key_masked or f"{settings.LIVEKIT_API_KEY[:4]}••••"
                    await init_db.commit()

                # Ensure xAI Voice Agent is in Text-to-Speech
                r_xai_tts = await init_db.execute(
                    select(Connection).where(
                        Connection.group_name == "Text-to-Speech",
                        Connection.name.ilike("%xai%")
                    )
                )
                if not r_xai_tts.scalars().first():
                    xai_tts_conn = Connection(
                        id=f"c_tts_xai_{uuid.uuid4().hex[:6]}",
                        group_name="Text-to-Speech",
                        name="xAI Voice Agent",
                        status="connected" if settings.XAI_API_KEY else "not_configured",
                        config=seal_config({
                            "api_key": settings.XAI_API_KEY or "",
                            "model": "xai built-in (rex)",
                        }),
                        api_key_masked=f"{(settings.XAI_API_KEY or '')[:6]}••••" if settings.XAI_API_KEY else None,
                    )
                    init_db.add(xai_tts_conn)
                    await init_db.commit()

                # Ensure xAI Voice Agent is in Voice Orchestration
                r_xai_vo = await init_db.execute(
                    select(Connection).where(
                        Connection.group_name == "Voice Orchestration",
                        Connection.name.ilike("%xai%")
                    )
                )
                if not r_xai_vo.scalars().first():
                    xai_vo_conn = Connection(
                        id=f"c_vo_xai_{uuid.uuid4().hex[:6]}",
                        group_name="Voice Orchestration",
                        name="xAI Voice Agent",
                        status="connected" if settings.XAI_API_KEY else "not_configured",
                        config=seal_config({"api_key": settings.XAI_API_KEY or ""}),
                        api_key_masked=f"{(settings.XAI_API_KEY or '')[:6]}••••" if settings.XAI_API_KEY else None,
                    )
                    init_db.add(xai_vo_conn)
                    await init_db.commit()

                # Ensure standard provider connections exist (Telnyx AI/STT/TTS, Twilio, Deepgram, Cartesia, ElevenLabs, etc.)
                standard_templates = [
                    ("LLM", "Telnyx AI", "meta-llama/Meta-Llama-3.1-70B-Instruct"),
                    ("Speech-to-Text", "Telnyx Whisper", "openai/whisper-large-v3"),
                    ("Text-to-Speech", "Telnyx Natural (TTS)", "telnyx/natural"),
                    ("Telephony", "Telnyx", ""),
                    ("Speech-to-Text", "Deepgram", "nova-2"),
                    ("Text-to-Speech", "Cartesia", "sonic-3"),
                    ("Text-to-Speech", "ElevenLabs", "eleven_turbo_v2_5"),
                    ("LLM", "DeepSeek", "deepseek-chat"),
                    ("LLM", "OpenAI", "gpt-4o-mini"),
                    ("LLM", "Anthropic (Claude)", "claude-3-5-sonnet-20241022"),
                    ("Telephony", "Twilio", ""),
                ]
                for group, name, default_model in standard_templates:
                    conn_id = f"c_{group.lower()[:3]}_{name.lower().replace(' ', '_').replace('(', '').replace(')', '')}"
                    res = await init_db.execute(
                        select(Connection).where(
                            (Connection.id == conn_id)
                            | ((Connection.group_name == group) & (Connection.name == name))
                        )
                    )
                    if not res.scalars().first():
                        init_db.add(Connection(
                            id=conn_id,
                            group_name=group,
                            name=name,
                            status="not_configured",
                            config={"model": default_model, "provider": name} if default_model else {"provider": name}
                        ))
                await init_db.commit()

    except Exception as auto_conn_err:
        logger.warning("Auto-configuration of built-in connections skipped: %s", auto_conn_err)
    try:
        from app.database import AsyncSessionLocal
        from app.services.secret_box import migrate_seal_all_connections, migrate_seal_column_secrets
        async with AsyncSessionLocal() as seal_db:
            n1 = await migrate_seal_all_connections(seal_db)
            n2 = await migrate_seal_column_secrets(seal_db)
            if n1 or n2:
                logger.info("Sealed %s connection row(s) and %s column secret row(s) at startup.", n1, n2)
    except Exception as seal_err:
        logger.warning("Secret seal migration skipped: %s", seal_err)
    try:
        from app.services.process_logger import log_process_event
        await log_process_event(
            subsystem="system",
            process_name="backend_startup",
            message=f"{settings.PROJECT_NAME} v{settings.VERSION} started successfully. All database models and pgvector initialized.",
            level="SUCCESS",
            details={"version": settings.VERSION, "dbUrl": str(engine.url).split("@")[-1] if "@" in str(engine.url) else "sqlite"}
        )
    except Exception:
        pass

    try:
        from app.services.voice_plugin_plan import load_active_stack, resolve_voice_plan
        active_stack = await load_active_stack()
        logger.info(f"[Startup Voice Stack] Loaded active voice stack: {active_stack}")
        try:
            plan = await resolve_voice_plan()
            logger.info(
                f"[Startup Voice Plan] Live voice plan ready:\n"
                f"  - Engine: {plan.engine}\n"
                f"  - Voice Name: {plan.voice_name}\n"
                f"  - Carrier: {plan.carrier}\n"
                f"  - STT: {plan.stt.provider if plan.stt else 'None'} (model={plan.stt.model if plan.stt else 'None'})\n"
                f"  - TTS: {plan.tts.provider if plan.tts else 'None'} (model={plan.tts.model if plan.tts else 'None'}, voice_id={plan.tts.voice_id if plan.tts else 'None'})\n"
                f"  - LLM: {plan.llm.provider if plan.llm else 'None'} (model={plan.llm.model if plan.llm else 'None'})\n"
                f"  - External TTS: {plan.external_tts}\n"
                f"  - Note: {plan.note}"
            )
        except Exception as plan_res_err:
            logger.warning(f"[Startup Voice Plan] Live voice plan not fully configured yet: {plan_res_err}")
    except Exception as stack_log_err:
        logger.warning(f"[Startup Voice Plan] Could not inspect active voice stack at startup: {stack_log_err}")

    try:
        from app.database import AsyncSessionLocal
        from app.services.voice_library import migrate_legacy
        async with AsyncSessionLocal() as voice_db:
            await migrate_legacy(voice_db)
    except Exception as voice_mig_err:
        logger.warning(f"[Voices] Library migration failed: {voice_mig_err}")

    try:
        from app.services.org_settings import migrate_calendar_timezone
        await migrate_calendar_timezone()
    except Exception as org_tz_err:
        logger.warning(f"[Org] Timezone migration failed: {org_tz_err}")

    try:
        from app.api.scheduler import ensure_social_schema
        await ensure_social_schema()
    except Exception as social_schema_err:
        logger.warning(f"[Social] Schema check failed: {social_schema_err}")

    # The production config check (services/config_check.py): logged and sent to staff; with APP_ENV=production a blocking problem
    # stops the start-up here, before any background job runs.
    from app.services import config_check
    try:
        await config_check.at_startup()
    except config_check.ConfigRefused:
        raise
    except Exception as cfg_err:
        logger.warning(f"[config] check could not run: {cfg_err}")

    def job(name, factory):
        """A background job, or an idle stand-in when it is off in the test copy (core/test_copy.py). Every vendor call the job makes is
        logged as caused by "JOB <name>" (core/tenancy.current_route), so the platform's own work is never taken for a client's."""
        if TEST_COPY.on() and name not in TEST_COPY.SAFE_JOBS:
            logger.warning(f"[Test copy] background job off: {name}")
            return asyncio.create_task(TEST_COPY.idle())
        from app.core.tenancy import route_scope

        async def labelled():
            with route_scope("JOB", name):
                await factory()

        return asyncio.create_task(labelled())

    # Instructions pushed by an older version had the sync day written in as "today".
    from app.services.telnyx_assistant_sync import sync_active_prompt_to_telnyx
    job("telnyx_prompt_sync", sync_active_prompt_to_telnyx)

    publish_due_task = job("social_publish", _social_publish_due_loop)
    credits_task = job("credits_settle", _credits_settle_loop)
    from app.services.generation_queue import generation_loop
    generation_task = job("generation", generation_loop)
    from app.services.email_worker import email_loop
    email_task = job("email", email_loop)
    from app.services.connection_jobs import connections_loop
    connections_task = job("connections", connections_loop)
    number_health_task = job("telnyx_number_health", _telnyx_number_health_loop)
    balance_check_task = job("platform_balances", _platform_balance_check_loop)
    telnyx_floor_task = job("telnyx_floor", _telnyx_floor_loop)
    staff_digest_task = job("staff_digest", _staff_digest_loop)
    source_refresh_task = job("source_refresh", _source_refresh_loop)
    social_token_task = job("social_token_refresh", _social_token_refresh_loop)
    social_results_task = job("social_results", _social_results_loop)
    billing_upkeep_task = job("billing_upkeep", _billing_upkeep_loop)
    find_leads_warm_task = job("find_leads_warm", _find_leads_warm_loop)
    from app.services.territory import refresh_loop as territory_refresh_loop
    territory_task = job("territory_snapshots", territory_refresh_loop)  # My territory: each advisor's businesses worked out ahead of time
    from app.services.contact_status import worker_loop as contact_status_loop
    contact_status_task = job("contact_status", contact_status_loop)  # the contact-status table: works its recalculation queue off
    from app.services.today_list import today_loop
    today_task = job("territory_today", today_loop)  # each morning's "Today" list of ten businesses per advisor
    try:
        from app.services import registry_feeds as RF

        paused_feeds = await RF.pause_orphaned_jobs()
        if paused_feeds:
            logger.warning(f"[Startup Sweep] Paused orphaned registry job(s) from previous process: {paused_feeds}")
    except Exception as sweep_err:
        logger.warning(f"[Startup Sweep] Could not pause orphaned registry jobs: {sweep_err}")
    registry_feeds_task = job("registry_feeds", _registry_feeds_start)
    from app.services.change_report import monthly_loop as change_report_loop
    change_report_task = job("change_report", change_report_loop)
    call_schedule_task = job("call_schedule", _call_schedule_loop)
    human_calls_task = job("human_calls", _human_calls_loop)
    scheduled_email_task = job("scheduled_emails", _scheduled_email_loop)
    from app.services.workflows import workflow_loop
    workflow_task = job("workflows", workflow_loop)
    fx_task = job("fx_rates", _fx_rates_loop)
    connector_stats_task = job("connector_stats", _connector_stats_loop)
    demo_expiry_task = job("demo_expiry", _demo_expiry_loop)
    provider_budget_task = job("provider_budgets", _provider_budget_loop)
    data_retention_task = job("data_retention", _data_retention_loop)
    from app.services.logo_job import logo_loop
    logo_task = job("company_logos", logo_loop)

    yield

    workflow_task.cancel()
    fx_task.cancel()
    connector_stats_task.cancel()
    demo_expiry_task.cancel()
    provider_budget_task.cancel()
    data_retention_task.cancel()
    logo_task.cancel()
    call_schedule_task.cancel()
    human_calls_task.cancel()
    scheduled_email_task.cancel()
    find_leads_warm_task.cancel()
    territory_task.cancel()
    contact_status_task.cancel()
    today_task.cancel()
    registry_feeds_task.cancel()
    change_report_task.cancel()
    social_results_task.cancel()
    billing_upkeep_task.cancel()
    email_task.cancel()
    connections_task.cancel()
    publish_due_task.cancel()
    generation_task.cancel()
    credits_task.cancel()
    number_health_task.cancel()
    balance_check_task.cancel()
    source_refresh_task.cancel()
    telnyx_floor_task.cancel()
    staff_digest_task.cancel()
    social_token_task.cancel()
    logger.info("Shutting down Outreach by Aivhub Voice Agent API...")

# The full list of internal endpoints is not published unless asked for: EXPOSE_API_DOCS=true shows /docs, /redoc and /openapi.json.
expose_docs = os.getenv("EXPOSE_API_DOCS", "false").lower() in ("1", "true", "yes")

app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    lifespan=lifespan,
    docs_url="/docs" if expose_docs else None,
    redoc_url="/redoc" if expose_docs else None,
    openapi_url="/openapi.json" if expose_docs else None,
)

@app.exception_handler(DataAccessDenied)
async def _data_access_denied(request: Request, err: DataAccessDenied):
    """A person's own data limits refused something: {"detail": message, "code": code} so the screen can show the message as it is."""
    return JSONResponse(status_code=err.status, content={"detail": err.detail, "code": err.code})


from app.services.tenant_policy import PolicyUnavailable  # noqa: E402


@app.exception_handler(PolicyUnavailable)
async def _policy_unavailable(request: Request, err: PolicyUnavailable):
    """The company's rules could not be read: refuse rather than answer without them (services/tenant_policy.py)."""
    return JSONResponse(status_code=503, content={"detail": "Your company's rules couldn't be loaded, so this was not done. Try again in a moment.",
                                                  "code": "rules_unavailable"})


class SecurityHeadersMiddleware:
    """Injects essential security hardening headers on all HTTP responses."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        async def send_with_security_headers(message):
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                existing_names = {h[0].lower() for h in headers}

                hardening = [
                    (b"x-content-type-options", b"nosniff"),
                    (b"x-frame-options", b"DENY"),
                    (b"referrer-policy", b"strict-origin-when-cross-origin"),
                    (b"x-xss-protection", b"0"),
                    (b"strict-transport-security", b"max-age=31536000; includeSubDomains"),
                ]
                for name, val in hardening:
                    if name not in existing_names:
                        headers.append((name, val))
                message["headers"] = headers
            await send(message)

        await self.app(scope, receive, send_with_security_headers)

# A request limit per person and per address for the whole API (log-only until API_LIMITS_ENFORCE is on). Added first, so it runs inside
# the sign-in check below and knows who is asking (core/api_limits.py).
from app.core.api_limits import ApiLimitMiddleware  # noqa: E402

app.add_middleware(ApiLimitMiddleware)

# Response security headers (outermost response wrapper)
app.add_middleware(SecurityHeadersMiddleware)

# Sign-in and permission check for every request (innermost, so CORS headers still apply to 401/403).
from app.core.auth_middleware import AuthMiddleware, install_log_redaction
app.add_middleware(AuthMiddleware)
install_log_redaction()

from app.core.cors import OriginPolicyCORS  # noqa: E402

# Only our own pages, brand domains, partners' listed pages and our extension get credentialed access; the public endpoints answer
# any page without credentials; every other page gets nothing (core/cors.py). It used to be every origin, with credentials.
app.add_middleware(OriginPolicyCORS)

try:
    from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware
    # The proxies whose X-Forwarded-For is believed. The default is loopback and Docker's private networks: the host's nginx reaches
    # us through the frontend container, so without them every visitor looked like that container and shared one set of limits
    # (sign-up, failed sign-ins, forms). Internet traffic never comes from these ranges, so visitors can't fake their address.
    # Set TRUSTED_PROXIES to override (addresses or networks, comma-separated).
    trusted_raw = os.getenv("TRUSTED_PROXIES", "127.0.0.1,::1,172.16.0.0/12")
    trusted_hosts = [h.strip() for h in trusted_raw.split(",") if h.strip()]
    app.add_middleware(ProxyHeadersMiddleware, trusted_hosts=trusted_hosts)
except Exception:
    pass

_media_dir = Path(__file__).resolve().parent / "static" / "generated"
_media_dir.mkdir(parents=True, exist_ok=True)
app.mount("/media/generated", StaticFiles(directory=str(_media_dir)), name="generated-media")

from app.core.profile import AVATAR_DIR  # noqa: E402

AVATAR_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/media/avatars", StaticFiles(directory=str(AVATAR_DIR)), name="avatars")

try:
    from starlette.formparsers import MultiPartParser
    MultiPartParser.max_part_size = 25 * 1024 * 1024
except Exception:
    pass

# Mount REST API Routers
app.include_router(auth_router, prefix=settings.API_PREFIX)
app.include_router(signup_router, prefix=settings.API_PREFIX)
app.include_router(credits_router, prefix=settings.API_PREFIX)
app.include_router(billing_router, prefix=settings.API_PREFIX)
app.include_router(admin_portal_router, prefix=settings.API_PREFIX)
app.include_router(voice_studio_router, prefix=settings.API_PREFIX)
app.include_router(telnyx_numbers_router, prefix=settings.API_PREFIX)
app.include_router(whatsapp_inbox_router, prefix=settings.API_PREFIX)
app.include_router(missions_router, prefix=settings.API_PREFIX)
app.include_router(prospects_router, prefix=settings.API_PREFIX)
app.include_router(calls_router, prefix=settings.API_PREFIX)
app.include_router(calls_router)  # Direct /calls compatibility
app.include_router(meetings_router, prefix=settings.API_PREFIX)
app.include_router(schedule_router, prefix=settings.API_PREFIX)
app.include_router(meeting_links_router, prefix=settings.API_PREFIX)
app.include_router(profile_router, prefix=settings.API_PREFIX)
app.include_router(connections_router, prefix=settings.API_PREFIX)
app.include_router(connections_router)  # Direct /connections compatibility
app.include_router(own_keys_router, prefix=settings.API_PREFIX)
app.include_router(own_keys_router)
app.include_router(analytics_router, prefix=settings.API_PREFIX)
app.include_router(scheduler_router, prefix=settings.API_PREFIX)
app.include_router(scheduler_insights_router, prefix=settings.API_PREFIX)
app.include_router(scheduler_tools_router, prefix=settings.API_PREFIX)
app.include_router(scheduler_public_router, prefix=settings.API_PREFIX)  # /api/l/<code>, shared report pages
app.include_router(logs_router, prefix=settings.API_PREFIX)
app.include_router(sip_webhook_router, prefix=settings.API_PREFIX)
app.include_router(sip_webhook_router)  # Direct /sip-webhook compatibility
app.include_router(telnyx_assistant_webhook_router, prefix=settings.API_PREFIX)
app.include_router(telnyx_assistant_webhook_router)  # Direct /telnyx-assistant compatibility
app.include_router(enrichment_router, prefix=settings.API_PREFIX)
app.include_router(lead_accounts_router, prefix=settings.API_PREFIX)
app.include_router(leadgen_connectors_router, prefix=settings.API_PREFIX)  # plan 10/11 step 6: the Connectors screen and lead sources
app.include_router(lead_notes_router, prefix=settings.API_PREFIX)
app.include_router(lead_checks_router, prefix=settings.API_PREFIX)
app.include_router(lead_assistant_router, prefix=settings.API_PREFIX)
app.include_router(plugin_assistant_router, prefix=settings.API_PREFIX)
app.include_router(assistant_feedback_router, prefix=settings.API_PREFIX)
app.include_router(agent_router, prefix=settings.API_PREFIX)
app.include_router(mail_prefs_router, prefix=settings.API_PREFIX)
app.include_router(lead_lists_router, prefix=settings.API_PREFIX)
app.include_router(lia_router, prefix=settings.API_PREFIX)  # Phase 7c: legitimate interests assessment
app.include_router(saved_searches_router, prefix=settings.API_PREFIX)  # Phase 4: saved searches
app.include_router(inbound_router, prefix=settings.API_PREFIX)
app.include_router(support_router, prefix=settings.API_PREFIX)  # help desk tickets (AIV Support)
app.include_router(support_webhook_router, prefix=settings.API_PREFIX)  # /api/webhooks/ticketing, signed by AIV Support
app.include_router(jobs_router, prefix=settings.API_PREFIX)
app.include_router(human_calls_router, prefix=settings.API_PREFIX)
app.include_router(call_permissions_router, prefix=settings.API_PREFIX)  # Phase 7a
app.include_router(inbound_public_router, prefix=settings.API_PREFIX)  # /api/f/<key>: a published web form, no sign-in
app.include_router(site_router, prefix=settings.API_PREFIX)
app.include_router(deals_router, prefix=settings.API_PREFIX)
app.include_router(linkedin_signin_router, prefix=settings.API_PREFIX)
app.include_router(person_phone_hook_router, prefix=settings.API_PREFIX)
app.include_router(site_public_router, prefix=settings.API_PREFIX)  # /api/v/<key>: the website visitor snippet, no sign-in
app.include_router(connected_router, prefix=settings.API_PREFIX)
app.include_router(connected_home_router, prefix=settings.API_PREFIX)
app.include_router(connected_social_router, prefix=settings.API_PREFIX)
app.include_router(calcom_router, prefix=settings.API_PREFIX)
app.include_router(livekit_router, prefix=settings.API_PREFIX)
app.include_router(livekit_router)  # Direct /livekit compatibility
app.include_router(vapi_router, prefix=settings.API_PREFIX)
app.include_router(vapi_router)  # Direct /vapi compatibility
app.include_router(retell_router, prefix=settings.API_PREFIX)
app.include_router(retell_router)  # Direct /retell compatibility
app.include_router(custom_voice_router, prefix=settings.API_PREFIX)
app.include_router(custom_voice_router)  # Direct /custom-voice compatibility
app.include_router(call_lists_router, prefix=settings.API_PREFIX)
app.include_router(call_schedules_router, prefix=settings.API_PREFIX)
app.include_router(legal_router, prefix=settings.API_PREFIX)  # public notice and opt-out for people in the business data
app.include_router(partner_docs_router, prefix=settings.API_PREFIX)  # partner guides, public
app.include_router(conversation_templates_router, prefix=settings.API_PREFIX)
app.include_router(conversation_templates_router)  # Direct /conversation-templates compatibility
app.include_router(diagnostics_router, prefix=settings.API_PREFIX)
app.include_router(voices_router, prefix=settings.API_PREFIX)
app.include_router(numbers_router, prefix=settings.API_PREFIX)
app.include_router(number_check_router, prefix=settings.API_PREFIX)
app.include_router(tps_check_router, prefix=settings.API_PREFIX)
app.include_router(org_policy_router, prefix=settings.API_PREFIX)
app.include_router(org_exclusions_router, prefix=settings.API_PREFIX)  # the organisation's own exclusion list (admins)
app.include_router(brand_public_router, prefix=settings.API_PREFIX)
app.include_router(brand_staff_router, prefix=settings.API_PREFIX)
app.include_router(fsb_router, prefix=settings.API_PREFIX)  # FSB import, review queue, monthly change report
app.include_router(exports_router, prefix=settings.API_PREFIX)  # admin downloads and the Salesforce update file
app.include_router(data_access_router, prefix=settings.API_PREFIX)  # per-user areas and export/Google switches (admins)
app.include_router(territory_router, prefix=settings.API_PREFIX)  # My territory: who an advisor may contact, and how
app.include_router(team_activity_router, prefix=settings.API_PREFIX)  # Team activity: advisors' counts for their regional manager (plan 17, D3)
app.include_router(email_outreach_router, prefix=settings.API_PREFIX)
app.include_router(email_design_router, prefix=settings.API_PREFIX)
app.include_router(journeys_router, prefix=settings.API_PREFIX)
app.include_router(eligibility_router, prefix=settings.API_PREFIX)
app.include_router(consent_staff_router, prefix=settings.API_PREFIX)
app.include_router(icp_router, prefix=settings.API_PREFIX)
app.include_router(fit_weights_staff_router, prefix=settings.API_PREFIX)
app.include_router(mail_client_router, prefix=settings.API_PREFIX)
app.include_router(developer_keys_router, prefix=settings.API_PREFIX)
app.include_router(developer_webhooks_router, prefix=settings.API_PREFIX)
app.include_router(partners_router, prefix=settings.API_PREFIX)
app.include_router(embed_router, prefix=settings.API_PREFIX)
app.include_router(embed_connect_router, prefix=settings.API_PREFIX)
app.include_router(v1_public_router)  # Direct /v1 API compatibility
app.include_router(v1_public_router, prefix=settings.API_PREFIX)  # /api/v1 compatibility
app.include_router(preview_router, prefix=settings.API_PREFIX)  # /api/p/<token>: preview pages, no sign-in
app.include_router(diagnostics_router)  # Direct /diagnostics compatibility
app.include_router(media_stream_router)  # /ws/media-stream and /ws/listen/{call_id}

# Universal Direct Fallback Webhooks for Twilio Inbound Voice
@app.api_route("/twilio/inbound", methods=["GET", "POST"])
@app.api_route("/twilio/voice", methods=["GET", "POST"])
@app.api_route("/api/twilio/inbound", methods=["GET", "POST"])
@app.api_route("/api/twilio/voice", methods=["GET", "POST"])
async def direct_twilio_inbound_fallback(request: Request, db: AsyncSession = Depends(get_db)):
    from app.api.calls import twilio_inbound_voice
    return await twilio_inbound_voice(request, db)

@app.api_route("/api/sip/webhook", methods=["GET", "POST"])
@app.api_route("/sip/webhook", methods=["GET", "POST"])
async def direct_sip_webhook_slash_alias(request: Request, background_tasks: BackgroundTasks):
    from app.api.sip_webhook import handle_xai_sip_webhook
    return await handle_xai_sip_webhook(request, background_tasks)


# WebSocket Endpoint
@app.websocket("/ws/live")
async def websocket_endpoint(websocket: WebSocket):
    await call_hub.connect(websocket)
    try:
        while True:
            data = await websocket.receive_text()
            # Echo or process client command if needed
            await websocket.send_text(f'{{"type": "ack", "received": "{data}"}}')
    except WebSocketDisconnect:
        call_hub.disconnect(websocket)
    except Exception as e:
        logger.error(f"WebSocket error: {e}")
        call_hub.disconnect(websocket)

@app.get("/health")
async def health_check():
    return {
        "status": "healthy",
        "service": settings.PROJECT_NAME,
        "version": settings.VERSION,
        "mode": settings.VOICE_ENGINE_MODE,
        **({"testCopy": True} if TEST_COPY.on() else {}),  # the test copy says so, so a check can tell the two apps apart
    }

@app.get("/privacy")
@app.get("/privacy-policy")
async def privacy_policy():
    from fastapi.responses import HTMLResponse
    return HTMLResponse("""<!doctype html>
<html><head><title>Outreach by Aivhub - Privacy Policy</title><meta charset="utf-8"><style>body{font-family:sans-serif;max-width:800px;margin:40px auto;line-height:1.6;padding:0 20px;color:#222;}</style></head>
<body>
  <h1>Privacy Policy</h1>
  <p>Last updated: September 2026</p>
  <p>Outreach by Aivhub ("we", "our") respects your privacy. This Privacy Policy explains how our application connects to social media platforms including Facebook, Instagram, LinkedIn, and X.</p>
  <h2>Information We Collect</h2>
  <p>When you authorize Outreach by Aivhub to connect to your Facebook or Instagram account, we receive authorization tokens that allow scheduled posting on your behalf. We do not sell or share your personal data with any third parties.</p>
  <h2>How We Use Data</h2>
  <p>Your authentication tokens are used exclusively to publish social media posts, stories, and updates that you create and schedule inside the Outreach by Aivhub platform.</p>
  <h2>Data Retention and Deletion</h2>
  <p>You can disconnect your social accounts at any time from the Outreach by Aivhub dashboard. Upon disconnection, stored authorization tokens are permanently deleted from our servers. To request manual deletion of any associated data, email support@aivhub.com.</p>
</body></html>""")

@app.get("/terms")
@app.get("/terms-of-service")
async def terms_of_service():
    from fastapi.responses import HTMLResponse
    return HTMLResponse("""<!doctype html>
<html><head><title>Outreach by Aivhub - Terms of Service</title><meta charset="utf-8"><style>body{font-family:sans-serif;max-width:800px;margin:40px auto;line-height:1.6;padding:0 20px;color:#222;}</style></head>
<body>
  <h1>Terms of Service</h1>
  <p>By using Outreach by Aivhub social scheduling and AI voice automation features, you agree to comply with applicable platform policies including Meta Platform Terms and Developer Policies.</p>
</body></html>""")

@app.get("/build-with-outreach")
async def build_with_outreach():
    """The public page for software companies that want to offer Outreach to their own users."""
    from fastapi.responses import HTMLResponse
    return HTMLResponse("""<!doctype html>
<html lang="en"><head><title>Build with Outreach</title><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<style>body{font-family:system-ui,-apple-system,"Segoe UI",sans-serif;max-width:760px;margin:40px auto;line-height:1.6;padding:0 20px;color:#1b1d24}
h1{font-size:30px;margin-bottom:6px}h2{font-size:19px;margin-top:32px}code{background:#eaeefc;padding:1px 5px;border-radius:4px;font-size:.9em}
.lead{color:#555;font-size:17px}a.button{display:inline-block;background:#3457d5;color:#fff;padding:11px 20px;border-radius:10px;text-decoration:none;font-weight:600}
li{margin:4px 0}</style></head>
<body>
  <h1>Build with Outreach</h1>
  <p class="lead">Offer AI calling, lead finding and social posting inside your own software. You build the sign-up and login pages. Your users create an Outreach account or log in to the one they have, and your product uses every feature through one endpoint.</p>
  <p><a class="button" href="/">Create an account and apply</a></p>
  <h2>How it works</h2>
  <ol>
    <li>Create an Outreach account for your company and apply from <b>Developer API &rarr; Partner programme</b>.</li>
    <li>We review the application. When you are approved, accept the partner terms.</li>
    <li>Set your web addresses, return URLs and webhook address, and take your client ID.</li>
    <li>Build your own sign-up and login pages. They call <code>POST /v1/run</code> with the <code>auth</code> plugin.</li>
    <li>Test in the sandbox: simulated calls and numbers, nothing charged.</li>
    <li>Ask to go live. We check the integration and switch it on.</li>
  </ol>
  <h2>What your users get</h2>
  <ul>
    <li>A normal Outreach account that they own, new or existing.</li>
    <li>A clear consent step: your software only reaches what they agreed to share.</li>
    <li>The option to disconnect your software at any time.</li>
  </ul>
  <h2>What you get</h2>
  <ul>
    <li>One endpoint for voice calls, lead search and email, social posts and their results, WhatsApp, mail, phone numbers and balances.</li>
    <li>Connect your users' social networks, mailboxes and video accounts from your own pages, in a popup, without ever handling a password or token.</li>
    <li>A scoped API key for each user, a sandbox with test keys, and signed webhooks for results that arrive later.</li>
    <li>Free while the programme is new. Pricing will be announced before it changes.</li>
  </ul>
  <p style="color:#777;margin-top:32px">Questions? Write to support@aivhub.com.</p>
</body></html>""")

@app.get("/data-deletion")
async def data_deletion():
    from fastapi.responses import HTMLResponse
    return HTMLResponse("""<!doctype html>
<html><head><title>Outreach by Aivhub - User Data Deletion</title><meta charset="utf-8"><style>body{font-family:sans-serif;max-width:800px;margin:40px auto;line-height:1.6;padding:0 20px;color:#222;}</style></head>
<body>
  <h1>User Data Deletion Instructions</h1>
  <p>If you wish to delete your user data and access tokens associated with Outreach by Aivhub:</p>
  <ol>
    <li>Navigate to your Outreach by Aivhub Dashboard &rarr; Social &rarr; Social Accounts.</li>
    <li>Click "Disconnect" on any connected Facebook or Instagram account. All access tokens will be immediately purged.</li>
    <li>Alternatively, you can revoke access directly from your Facebook settings under "Business Integrations".</li>
    <li>For complete data removal, contact support@aivhub.com with your account details.</li>
  </ol>
</body></html>""")

@app.get("/")
async def root():
    return {
        "message": "Welcome to Outreach by Aivhub API",
        "docs": "/docs",
        "health": "/health"
    }
