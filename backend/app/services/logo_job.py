"""Company logos for the whole register, fetched ahead of time by a background job that can be started, paused and stopped.

Two steps, both resumable and neither repeats work:
1. Seeding: walks business_records in id order and writes every company's website host into `logo_hosts` as "waiting". Where it got to is
   kept (`seeded_after`), and a host already in the table is skipped, so it can run twice or stop half way.
2. Fetching: takes the hosts that are due, a few at a time, marks them "working" (a short lease), reads each logo with services/logos.py
   (which shrinks it to a small WebP and keeps it on disk) and records found or none. A found logo is looked at again after 60 days, a
   miss after 30. A crash only gives the batch in hand back when its lease runs out.

Control (state running, paused or stopped; speed; night only) lives in one settings document, so the Admin page and the command line
`scripts/logo_job.py` act on the same thing. The job starts stopped: nothing is fetched until someone presses Start."""
from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timedelta
from typing import Any, Dict, List

from sqlalchemy import func, select, update

from app.models.models import BusinessRecord, LogoHost
from app.services import logos

logger = logging.getLogger("logo_job")

STATE_KEY = "logo_job"
DEFAULTS: Dict[str, Any] = {"state": "stopped", "rate": 3, "night_only": False, "seeded_after": "", "seed_done": False}
STATES = ("running", "paused", "stopped")
FOUND_AGAIN = timedelta(days=60)
NONE_AGAIN = timedelta(days=30)
LEASE = timedelta(minutes=15)
SEED_CHUNK = 5000
CYCLE_SECONDS = 10
NIGHT = range(0, 7)  # local server hour: midnight to 06:59
MAX_RATE = 20


class _Site:
    """Just enough of a company for the same website rule the logo request uses."""

    def __init__(self, name, website, domain, contacts_web):
        self.name, self.website, self.domain = name or "", website or "", domain or ""
        self.raw_data = {"contacts_web": contacts_web} if isinstance(contacts_web, dict) else {}


def sites_of(row) -> List[str]:
    """The website(s) a company is shown with, by the rule the grid's logo request uses (own site first, then the web-found one)."""
    from app.services import lead_filters

    biz = _Site(row[1], row[2], row[3], row[4])
    out = []
    for pick in (lead_filters._own_site, lead_filters._web_site):
        try:  # one odd address must never stop the walk through the register: it just has no logo host
            site = pick(biz)
            host = logos.host_of(site) if site else ""
        except Exception:
            continue
        if host and host not in out:
            out.append(host)
    return out


# ── Control ─────────────────────────────────────────────────────────────────
async def control(db) -> Dict[str, Any]:
    from app.services.credits import _get_doc

    return {**DEFAULTS, **(await _get_doc(db, STATE_KEY))}


async def set_control(db, **changes: Any) -> Dict[str, Any]:
    from app.services.credits import _put_doc

    cur = await control(db)
    if "state" in changes and changes["state"] not in STATES:
        raise ValueError("state must be running, paused or stopped")
    if "rate" in changes:
        changes["rate"] = max(1, min(MAX_RATE, int(changes["rate"])))
    cur.update({k: v for k, v in changes.items() if k in DEFAULTS})
    await _put_doc(db, STATE_KEY, cur)
    return cur


async def reset_seed(db) -> Dict[str, Any]:
    """Start the register walk again from the beginning (safe: hosts already known are skipped)."""
    return await set_control(db, seeded_after="", seed_done=False)


# ── Seeding ─────────────────────────────────────────────────────────────────
async def seed_chunk(db, after: str = "", size: int = SEED_CHUNK) -> Dict[str, Any]:
    """The next `size` companies after `after`: their hosts are added as waiting. -> {last, scanned, added, done}"""
    from sqlalchemy.dialects.postgresql import insert

    rows = (await db.execute(
        select(BusinessRecord.id, BusinessRecord.name, BusinessRecord.website, BusinessRecord.domain, BusinessRecord.raw_data["contacts_web"])
        .where(BusinessRecord.id > after).order_by(BusinessRecord.id).limit(size))).all()
    hosts = list(dict.fromkeys(h for r in rows for h in sites_of(r)))
    added = 0
    if hosts:
        res = await db.execute(insert(LogoHost).values([{"host": h, "status": "waiting", "attempts": 0} for h in hosts])
                               .on_conflict_do_nothing(index_elements=["host"]))
        added = res.rowcount or 0
    return {"last": rows[-1][0] if rows else after, "scanned": len(rows), "added": added, "done": len(rows) < size}


# ── Takedowns: a company asked us to stop showing its logo ─────────────────
async def block(db, site: str, reason: str, by: str) -> Dict[str, Any]:
    """Stop showing a website's logo (and its sub-sites'), and delete the copy kept on this server. Blocking again updates the reason."""
    from sqlalchemy.dialects.postgresql import insert

    host = logos.host_of(site)
    if not host:
        raise ValueError("Enter the company's website, for example acme.co.uk.")
    values = {"status": logos.BLOCKED, "next_try_at": None, "blocked_reason": str(reason or "").strip()[:300],
              "blocked_at": datetime.utcnow(), "blocked_by": str(by or "")[:200]}
    await db.execute(insert(LogoHost).values(host=host, attempts=0, **values).on_conflict_do_update(index_elements=["host"], set_=values))
    logos.forget(host)
    return {"host": host, "reason": values["blocked_reason"], "blocked_at": values["blocked_at"].isoformat(), "blocked_by": values["blocked_by"]}


async def unblock(db, host: str) -> bool:
    """Show the logo again: the host goes back in the queue to be read afresh."""
    res = await db.execute(update(LogoHost).where(LogoHost.host == logos.host_of(host), LogoHost.status == logos.BLOCKED).values(
        status="waiting", next_try_at=None, blocked_reason="", blocked_at=None, blocked_by=""))
    return bool(res.rowcount)


async def blocked_list(db) -> List[Dict[str, Any]]:
    rows = (await db.execute(select(LogoHost).where(LogoHost.status == logos.BLOCKED).order_by(LogoHost.blocked_at.desc()))).scalars().all()
    return [{"host": r.host, "reason": r.blocked_reason or "", "blocked_at": r.blocked_at.isoformat() if r.blocked_at else "",
             "blocked_by": r.blocked_by or ""} for r in rows]


# ── Fetching ────────────────────────────────────────────────────────────────
async def claim(db, n: int, now: datetime) -> List[str]:
    """Take up to n due hosts (waiting, or past their next date) and lease them, so nobody else takes them and a crash gives them back."""
    # Two plain index lookups (waiting first, then past their date) are quick on millions of rows, where one OR with a sort is not.
    rows = list((await db.execute(select(LogoHost.host).where(LogoHost.status == "waiting").limit(n).with_for_update(skip_locked=True))).scalars().all())
    if len(rows) < n:
        rows += list((await db.execute(
            select(LogoHost.host).where(LogoHost.next_try_at <= now, LogoHost.status.in_(("found", "none")))
            .order_by(LogoHost.next_try_at).limit(n - len(rows)).with_for_update(skip_locked=True))).scalars().all())
    if rows:
        await db.execute(update(LogoHost).where(LogoHost.host.in_(rows)).values(status="working", next_try_at=now + LEASE))
    await db.commit()
    return list(rows)


async def fetch_one(host: str) -> bool:
    try:
        return await logos.logo_for(host) is not None
    except Exception as err:  # a logo is a nicety: a failure is a miss, never a crash
        logger.debug(f"[logo_job] {host}: {err}")
        return False


async def fetch_batch(db, n: int, now: datetime) -> Dict[str, int]:
    hosts = await claim(db, n, now)
    if not hosts:
        return {"taken": 0, "found": 0, "none": 0}
    stopped = await logos.blocked_hosts(db, hosts)  # a site under a taken-down parent (shop.acme.co.uk under acme.co.uk) is never read
    todo = [h for h in hosts if h not in stopped]
    got = dict(zip(todo, await asyncio.gather(*(fetch_one(h) for h in todo))))
    found = [got.get(h, False) for h in hosts]
    done = datetime.utcnow()
    for host, ok in zip(hosts, found):
        await db.execute(update(LogoHost).where(LogoHost.host == host).values(
            status="found" if ok else "none", attempts=LogoHost.attempts + 1, fetched_at=done,
            next_try_at=done + (FOUND_AGAIN if ok else NONE_AGAIN)))
    await db.commit()
    return {"taken": len(hosts), "found": sum(found), "none": len(hosts) - sum(found)}


async def release_stale(db, now: datetime) -> int:
    """Hosts left "working" by a crash or restart go back to waiting once their lease has run out."""
    res = await db.execute(update(LogoHost).where(LogoHost.status == "working", LogoHost.next_try_at <= now).values(status="waiting", next_try_at=None))
    await db.commit()
    return res.rowcount or 0


async def stats(db) -> Dict[str, Any]:
    counts = dict((await db.execute(select(LogoHost.status, func.count()).group_by(LogoHost.status))).all())
    ctl = await control(db)
    total = sum(v for k, v in counts.items() if k != logos.BLOCKED)
    done = counts.get("found", 0) + counts.get("none", 0)
    return {**ctl, "waiting": counts.get("waiting", 0), "working": counts.get("working", 0), "found": counts.get("found", 0),
            "none": counts.get("none", 0), "blocked": counts.get(logos.BLOCKED, 0), "total": total, "percent": round(100 * done / total, 1) if total else 0.0}


def active_now(ctl: Dict[str, Any], hour: int) -> bool:
    return ctl.get("state") == "running" and (not ctl.get("night_only") or hour in NIGHT)


async def cycle(db, now: datetime | None = None) -> Dict[str, Any]:
    """One turn of the job: when running (and in hours), a slice of seeding and a batch of fetching. Returns what it did."""
    now = now or datetime.utcnow()
    ctl = await control(db)
    if not active_now(ctl, datetime.now().hour):
        return {"ran": False}
    out: Dict[str, Any] = {"ran": True}
    if not ctl.get("seed_done"):
        step = await seed_chunk(db, ctl.get("seeded_after") or "")
        await set_control(db, seeded_after=step["last"], seed_done=step["done"])
        await db.commit()
        out["seed"] = step
    out["fetch"] = await fetch_batch(db, max(1, int(ctl.get("rate") or 3) * CYCLE_SECONDS), now)
    return out


async def logo_loop() -> None:
    """The background job (started with the app). It does nothing until the state is running."""
    from app.core.tenancy import system_scope
    from app.database import AsyncSessionLocal

    await asyncio.sleep(120)
    try:
        with system_scope():
            async with AsyncSessionLocal() as db:
                await release_stale(db, datetime.utcnow() + LEASE)  # at start nothing is really in hand: give every leftover back
    except asyncio.CancelledError:
        raise
    except Exception as err:
        logger.warning(f"[logo_job] start-up tidy failed: {err}")
    while True:
        started = time.monotonic()
        did = False
        try:
            with system_scope():
                async with AsyncSessionLocal() as db:
                    did = (await cycle(db)).get("ran", False)
        except asyncio.CancelledError:
            raise
        except Exception as err:
            logger.warning(f"[logo_job] cycle failed: {err}")
        await asyncio.sleep(max(1.0, CYCLE_SECONDS - (time.monotonic() - started)) if did else 30)
