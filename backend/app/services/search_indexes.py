"""The indexes Find Leads' search needs on the shared company store, built without stopping the app.

The numbered start-up steps (core/migrations.py) build these only on a small store; on a big one they log "build it CONCURRENTLY"
and leave it to whoever deploys, because a plain CREATE INDEX holds up every write for minutes. A store that never had that done by
hand searched without them: every keyword or sector search read the whole table (the SIC code arm of the OR had no index, so
Postgres could use none of the others either), which is 2 s on 0.8M companies and a time-out on millions.

`ensure()` runs once after start-up, in the background: CREATE INDEX CONCURRENTLY blocks no reads or writes, one advisory lock
keeps two app copies from building at once, and an index left half-built by a restart (invalid) is dropped and built again.
It can also be run by hand:  python -m app.services.search_indexes
"""
import asyncio
import logging
from typing import List, Tuple

from sqlalchemy import text

logger = logging.getLogger(__name__)

# (name, the rest of CREATE INDEX). Each one is named by the code that depends on it.
INDEXES: Tuple[Tuple[str, str], ...] = (
    # keyword / sector / SIC picker: "|43220%" (main code) and "%|43220%" (any listed code), see business_records._sic_codes
    ("ix_business_records_sic_codes_trgm", "ON business_records USING GIN (sic_codes gin_trgm_ops)"),
    # postcode searches also read the trading postcode once this exists, see business_records._check_trading_index
    ("ix_business_records_trading_postcode", "ON business_records (trading_postcode varchar_pattern_ops) WHERE trading_postcode IS NOT NULL"),
    # "newest first" walks this, see business_records._newest_rows
    ("ix_business_records_incorporated_on", "ON business_records (incorporated_on)"),
    # the "New director" signal (the function is made by core/migrations.py)
    ("ix_business_records_newest_director", "ON business_records (br_newest_director(officers)) WHERE officers IS NOT NULL"),
    # the website-claim filters (B Corp, hiring, ...)
    ("ix_business_records_site_signals", "ON business_records (id) WHERE json_extract_path_text(raw_data, 'site_signals') IS NOT NULL"),
)
_LOCK_KEY = 8_412_077_31  # any fixed number: one build at a time across every copy of the app


async def missing(conn) -> List[str]:
    """The names that are not there, or are there but unusable (a build that was cut short)."""
    rows = (await conn.execute(text(
        "SELECT c.relname, i.indisvalid AND i.indisready FROM pg_class c JOIN pg_index i ON i.indexrelid = c.oid "
        "WHERE c.relname = ANY(:names)"), {"names": [n for n, _ in INDEXES]})).all()
    ok = {name for name, usable in rows if usable}
    return [n for n, _ in INDEXES if n not in ok]


async def ensure(delay: float = 0.0) -> List[str]:
    """Build what is missing; returns the names built. Never raises: a search without an index is slow, not broken."""
    from app.database import engine

    if engine.dialect.name != "postgresql":
        return []
    built: List[str] = []
    try:
        if delay:
            await asyncio.sleep(delay)  # let the app finish starting before the disk is put to work
        async with engine.connect() as plain:
            conn = await plain.execution_options(isolation_level="AUTOCOMMIT")  # CONCURRENTLY cannot run inside a transaction
            todo = await missing(conn)
            if not todo:
                return []
            if not (await conn.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": _LOCK_KEY})).scalar():
                logger.info("[search indexes] another copy of the app is building them")
                return []
            try:
                await conn.execute(text("SET statement_timeout = 0"))  # a build on millions of rows takes minutes
                await conn.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
                for name, rest in INDEXES:
                    if name not in todo:
                        continue
                    try:
                        await conn.execute(text(f"DROP INDEX CONCURRENTLY IF EXISTS {name}"))  # only ever an invalid leftover: a usable one is not in `todo`
                        logger.warning(f"[search indexes] building {name} (the app stays usable; searches speed up when it is done)")
                        await conn.execute(text(f"CREATE INDEX CONCURRENTLY IF NOT EXISTS {name} {rest}"))
                        built.append(name)
                    except Exception as err:
                        logger.warning(f"[search indexes] could not build {name}: {err}")
                if built:
                    await conn.execute(text("ANALYZE business_records"))  # so the planner knows what the new indexes hold
                    logger.warning(f"[search indexes] built: {', '.join(built)}")
            finally:
                await conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": _LOCK_KEY})
    except Exception as err:
        logger.warning(f"[search indexes] check failed: {err}")
    return built


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    print("built:", asyncio.run(ensure()) or "nothing was missing")
