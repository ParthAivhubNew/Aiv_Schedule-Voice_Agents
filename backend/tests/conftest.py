"""Test setup.

Unit tests need no database. Tests marked `db` run against the PostgreSQL database in
TEST_DATABASE_URL (it is wiped); without it they are skipped:

    TEST_DATABASE_URL=postgresql+asyncpg://user:pw@localhost/aiv_pytest pytest
"""
import os

import pytest

pytest_plugins = ["tests.voice_fakes"]  # the fake Telnyx fixtures (fake, signed)

TEST_DB = os.environ.get("TEST_DATABASE_URL", "")
# The app builds its engine at import time; a placeholder URL is fine for unit tests
# (nothing connects until a query runs).
os.environ["DATABASE_URL"] = TEST_DB or "postgresql+asyncpg://unused:unused@localhost:1/unused"
os.environ.setdefault("SECRET_KEY", "test-secret-key")
os.environ.setdefault("ALLOW_LOCAL_WEBHOOKS", "true")  # webhook tests post to localhost; production leaves this off


def pytest_collection_modifyitems(config, items):
    if TEST_DB:
        return
    skip = pytest.mark.skip(reason="set TEST_DATABASE_URL to run database tests")
    for item in items:
        if "db" in item.keywords:
            item.add_marker(skip)


@pytest.fixture(autouse=True)
def _loop_safe_asyncio_run(monkeypatch):
    """A test that runs code with asyncio.run gets a fresh event loop. Database connections opened in it (a plan check, a policy read)
    must not go back into the shared pool, or a later test on the session loop gets a connection whose loop is closed ("attached to a
    different loop"). So every asyncio.run in a test drops its own loop's connections when it finishes."""
    import asyncio

    real = asyncio.run

    def run(coro, **kw):
        async def go():
            try:
                return await coro
            finally:
                from app.database import engine

                await engine.dispose(close=False)

        return real(go(), **kw)

    monkeypatch.setattr(asyncio, "run", run)


@pytest.fixture
def every_network_connected(monkeypatch):
    """For tests about something else: posts may be made without setting up a login for each network first."""
    from app.api import scheduler

    async def no_limit(_db):
        return None

    monkeypatch.setattr(scheduler, "_connected_networks", no_limit)


@pytest.fixture(autouse=True)
def fresh_search_figures():
    """Search figures are remembered for a few minutes per organisation and filters; a test's own rows must never be answered from
    an earlier test's figures."""
    from app.services import business_records

    for kept in (business_records._SUMMARIES, business_records._COUNTS, business_records._ORDERED, business_records._SLOW_ORDERS):
        kept.clear()
    yield


@pytest.fixture(autouse=True)
def no_background_ai_usage(monkeypatch):
    """An AI call made without a session records its usage on a session of its own in the background (services/llm_gateway._record).
    In tests that insert would race the database reset between tests, so it is off unless a test switches it back on."""
    from app.services import assistant_limits, llm_gateway

    monkeypatch.setattr(llm_gateway, "_record_in_background", False)
    # The assistant limits count in Redis when it runs; tests count in memory so runs never share or keep counts.
    monkeypatch.setattr(assistant_limits, "_redis", lambda: None)
    monkeypatch.setattr(assistant_limits, "_flags_on", False)
    from app.services import registry_docs

    monkeypatch.setattr(registry_docs, "_later_on", False)
    yield


@pytest.fixture(autouse=True)
def isolated_voice_stack(tmp_path, monkeypatch):
    """Every test starts with an empty in-memory voice stack and no legacy stack file."""
    from app.services import voice_plugin_plan

    monkeypatch.setattr(voice_plugin_plan, "_stack", {})
    monkeypatch.setattr(voice_plugin_plan, "LEGACY_STACK_FILE", str(tmp_path / "active_voice_stack.json"))
    yield


@pytest.fixture(scope="session")
async def schema():
    """Create all tables once (fresh) for the database tests."""
    from app.database import engine
    from app.database import Base
    import app.models.models  # noqa: F401  (registers every table)
    from app.api.scheduler import ensure_social_schema

    async with engine.begin() as conn:
        from sqlalchemy import text

        await conn.execute(text("DROP VIEW IF EXISTS provider_calls"))  # the cost ledger view (services/cost_ledger.py) sits on tables dropped next
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
        from app.core.migrations import NEWEST_DIRECTOR_FN

        await conn.execute(text(NEWEST_DIRECTOR_FN))  # the "New director" filter's function (its migration isn't run here)
    await ensure_social_schema()
    from app.core.tenancy import ensure_tenancy

    async with engine.begin() as conn:
        await ensure_tenancy(conn)
    yield
    await engine.dispose()


@pytest.fixture
async def db(schema):
    """A session on a clean database (all tables emptied before the test)."""
    from sqlalchemy import text

    from app.database import AsyncSessionLocal, engine
    from app.database import Base
    import app.models.models  # noqa: F401  (registers every table)

    async with engine.begin() as conn:
        names = ", ".join(t.name for t in Base.metadata.sorted_tables)
        await conn.execute(text(f"TRUNCATE {names} CASCADE"))
        # The default organisation always exists (the app creates it at startup).
        await conn.execute(text("INSERT INTO organizations (id, name, slug, status) VALUES ('org_default', 'Default', 'default', 'active')"))
    from app.core import auth_middleware

    auth_middleware.forget()
    async with AsyncSessionLocal() as session:
        yield session


@pytest.fixture
async def funded_house_org(db):
    """Aivhub's own company ("org_default") is a normal client with no free pass, so a test that needs the apps open gives it
    a live plan in each app first, like any customer who subscribed. Credit balances stay untouched, so tests can still count them."""
    from datetime import datetime, timedelta

    from app.core.tenancy import org_scope
    from app.models.models import BillingSubscription

    with org_scope("org_default"):
        db.add(BillingSubscription(id="org_default", status="active", current_period_end=datetime.utcnow() + timedelta(days=20),
                                   plans={"voice": "plan_test", "leadgen": "plan_test", "scheduler": "plan_test"}))
        await db.commit()


async def make_user(db, username, role="Operator", password="Str0ng-pass!", org_id="org_default", must_change=False):
    """A signed-in user: returns (operator, access token)."""
    import uuid
    from datetime import datetime, timedelta

    from app.core.accounts import assign_roles, ensure_system_roles
    from app.core.security import create_access_token, hash_password
    from app.models.models import AuthSession, Operator, Organization
    from sqlalchemy.future import select

    if not (await db.execute(select(Organization).where(Organization.id == org_id))).scalars().first():
        db.add(Organization(id=org_id, name=org_id, slug=org_id))
        await db.flush()
    roles = await ensure_system_roles(db, org_id)
    op = Operator(id=f"op_{username}", org_id=org_id, username=username, name=username.title(), role=role,
                  hashed_password=hash_password(password), is_active=True, must_change_password=must_change)
    db.add(op)
    await db.flush()
    from app.core.permissions import LEGACY_ROLE_NAMES

    await assign_roles(db, op, [roles[LEGACY_ROLE_NAMES.get(role.lower(), role)].id])  # "Operator" is now "Membership advisor"
    sid = f"ses_{uuid.uuid4().hex}"
    db.add(AuthSession(id=sid, operator_id=op.id, refresh_jti="x", expires_at=datetime.utcnow() + timedelta(days=1)))
    await db.commit()
    return op, create_access_token(op.id, org_id, role, sid)


@pytest.fixture
async def admin_token(db):
    _, token = await make_user(db, "boss", "Admin")
    return token


@pytest.fixture
async def client(db, admin_token, funded_house_org):
    """API client signed in as an admin."""
    import httpx

    from app.main import app

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                                 headers={"Authorization": f"Bearer {admin_token}"}) as c:
        yield c


@pytest.fixture
async def anon(db):
    """API client that is not signed in."""
    import httpx

    from app.main import app

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        yield c


async def make_staff(db, email="ops@outreach.test", role="staff_admin"):
    """A signed-in staff user of the admin portal (2FA already set up): returns its token."""
    import uuid

    from app.core.security import hash_password
    from app.core.staff import staff_token
    from app.models.models import StaffUser

    sid = f"stf_{uuid.uuid4().hex[:10]}"
    db.add(StaffUser(id=sid, email=email, name=email.split("@")[0], role=role,
                     hashed_password=hash_password("Staff-pass-2026"), totp_enabled=True))
    await db.commit()
    return staff_token(sid, role)


@pytest.fixture
async def staff(db):
    """API client signed in to the admin portal as a staff admin."""
    import httpx

    from app.main import app

    token = await make_staff(db)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                                 headers={"Authorization": f"Bearer {token}"}) as c:
        yield c


@pytest.fixture(autouse=True)
def _provider_wrapper_fresh():
    """No provider starts a test paused by another test's failures, and prices are read again (providers/gateway.py)."""
    from app.providers import gateway
    from app.services import provider_budgets

    gateway.reset_breakers()
    gateway.forget_prices()
    provider_budgets.forget()
    yield
    gateway.reset_breakers()
    gateway.forget_prices()
    provider_budgets.forget()


@pytest.fixture(autouse=True)
def _signup_guard_quiet(monkeypatch):
    """Sign-up limits start empty in every test, and tests that post the sign-up form directly don't need its page token
    (tests/test_signup_guard.py switches the check back on)."""
    from app.services import signup_guard as G

    G.HITS.clear()
    monkeypatch.setattr(G, "FORM_CHECK", False)
    monkeypatch.setattr(G, "_alerted_at", 0.0)


@pytest.fixture(autouse=True)
def _no_real_apollo_key(monkeypatch):
    """A developer's own Apollo key (in .env) must never turn the email finders on in a test: the tests choose their providers."""
    from app.services import enrichment_service

    async def none():
        return ""

    monkeypatch.setattr(enrichment_service, "apollo_key", none)


@pytest.fixture(autouse=True)
def _no_database_policy_for_unit_tests(request, monkeypatch):
    """A unit test has no database, and reading an organisation's exclusion rules now fails closed (AccessDenied 503) instead of quietly
    showing everything. So a unit test gets an empty policy unless it says it is about the real read (`real_policy`) or runs on the database."""
    if "db" in request.keywords or "db" in request.fixturenames or "real_policy" in request.keywords:
        return
    from app.services import tenant_policy as TP

    async def empty(db, org_id):
        return TP.Policy(org_id)

    monkeypatch.setattr(TP, "_load", empty)
