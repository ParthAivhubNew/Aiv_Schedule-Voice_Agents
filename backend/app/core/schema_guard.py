"""Start-up column additions that don't lock a table when there is nothing to add.

`ALTER TABLE t ADD COLUMN IF NOT EXISTS c ...` takes an exclusive lock on t before it looks for c, even when c is already there. Run on
every start, those statements queued behind searches still running from the old process and held up every other query on the table
(2026-12-02: the server deadlocked at start-up and paging stalled). add_column looks first and only alters when the column is missing.
"""
from __future__ import annotations

import re
from typing import Any

from sqlalchemy import text

_ADD = re.compile(r'ALTER\s+TABLE\s+"?(\w+)"?\s+ADD\s+COLUMN\s+IF\s+NOT\s+EXISTS\s+"?(\w+)"?', re.I)


def _dialect(conn: Any) -> str:
    try:
        return conn.dialect.name
    except AttributeError:  # an AsyncSession rather than a connection
        return conn.get_bind().dialect.name


async def add_column(conn: Any, sql: str) -> None:
    """Run an `ALTER TABLE ... ADD COLUMN IF NOT EXISTS ...` statement only when the column is missing (Postgres); elsewhere as given."""
    m = _ADD.search(sql)
    if m and _dialect(conn) == "postgresql":
        found = (await conn.execute(text(
            "SELECT 1 FROM information_schema.columns WHERE table_schema = current_schema() AND table_name = :t AND column_name = :c"),
            {"t": m.group(1).lower(), "c": m.group(2).lower()})).first()
        if found:
            return
    await conn.execute(text(sql))
