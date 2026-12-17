"""Postcode -> map point, for the Find Leads map and its draw-an-area search.

The company store holds a postcode for each company, not coordinates. A postcode's centre is public
geography: it is read from the ONS Postcode Directory we load (postcode_lookup), and only a postcode that
file lacks is looked up from postcodes.io (free, UK, no key) and cached for every organisation in PostcodeGeo.
Nothing is guessed: a postcode that cannot be found is simply not on the map.
"""
from __future__ import annotations

import asyncio
import logging
import math
import re
from typing import Any, Dict, Iterable, List, Optional, Tuple

import httpx
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import PostcodeGeo

logger = logging.getLogger("geocoding")

API = "https://api.postcodes.io"
BULK = 100          # postcodes.io accepts at most 100 per bulk request
MAX_POINTS = 100
MAX_VERTICES = 300
MAX_STEP_KM = 4.0   # up to this grid step, the districts under each grid point are read directly (postcodes within 2 km)
# A wider area (2026-12-02: Kendal to Sedbergh, about 45 km across, was refused before anything was counted) is covered by the districts
# whose centre is within about one step of each grid point. postcodes.io looks at most 25 km around a point, so that is the widest step.
MAX_WIDE_STEP_KM = 25.0
MIN_STEP_KM = 1.5
NEAR_RADIUS_M = 3000  # how far from the outline a district's centre may be and still be considered

Point = Tuple[float, float]  # (lat, lng)


def norm_postcode(value: Any) -> str:
    """'sw1a1aa' / 'SW1A  1AA' -> 'SW1A 1AA'; '' when it is not a full UK postcode."""
    raw = re.sub(r"\s+", "", str(value or "").upper())
    m = re.match(r"^([A-Z]{1,2}\d[A-Z\d]?)(\d[A-Z]{2})$", raw)
    return f"{m.group(1)} {m.group(2)}" if m else ""


def clean_polygon(area: Any) -> List[Point]:
    """The drawn area as [(lat, lng), ...]; raises ValueError for anything that is not a usable polygon."""
    pts: List[Point] = []
    try:
        for item in area or []:
            lat, lng = float(item[0]), float(item[1])
            if not (-90 <= lat <= 90 and -180 <= lng <= 180):
                raise ValueError
            pts.append((lat, lng))
    except (TypeError, ValueError, IndexError):
        raise ValueError("The drawn area is not valid. Draw it again.")
    if len(pts) < 3:
        raise ValueError("Draw an area with at least three corners.")
    if len(pts) > MAX_VERTICES:
        raise ValueError("The drawn area is too detailed. Draw it with fewer corners.")
    return pts


def point_in_polygon(lat: float, lng: float, poly: List[Point]) -> bool:
    """Ray casting; the polygon is small and flat enough (UK-sized) that plain lat/lng is exact enough."""
    inside = False
    j = len(poly) - 1
    for i in range(len(poly)):
        yi, xi = poly[i]
        yj, xj = poly[j]
        if (yi > lat) != (yj > lat) and lng < (xj - xi) * (lat - yi) / ((yj - yi) or 1e-12) + xi:
            inside = not inside
        j = i
    return inside


def _grid_step_km(poly: List[Point]) -> float:
    lats = [p[0] for p in poly]
    lngs = [p[1] for p in poly]
    south, north, west, east = min(lats), max(lats), min(lngs), max(lngs)
    mid = (south + north) / 2
    height_km = (north - south) * 111.0
    width_km = (east - west) * 111.0 * math.cos(math.radians(mid))
    step = max(MIN_STEP_KM, math.sqrt(max(height_km * width_km, 0.01) / 60))
    if step > MAX_WIDE_STEP_KM:
        across = int(round(max(height_km, width_km), -1))
        raise ValueError(f"That area is about {across:,} km across, too big to map in one go. Draw a smaller one, or search by town "
                         "or industry with the filters instead.")
    return step


def edge_points(poly: List[Point], step_km: float, limit: int = 40) -> List[Point]:
    """Points along the drawn outline, about one per step: the districts a shape only just enters sit
    at its edge, where the inside grid can miss them."""
    out: List[Point] = []
    for i in range(len(poly)):
        (a_lat, a_lng), (b_lat, b_lng) = poly[i], poly[(i + 1) % len(poly)]
        km = math.hypot((b_lat - a_lat) * 111.0, (b_lng - a_lng) * 111.0 * math.cos(math.radians((a_lat + b_lat) / 2)))
        n = max(1, int(km / step_km))
        out.extend((a_lat + (b_lat - a_lat) * k / n, a_lng + (b_lng - a_lng) * k / n) for k in range(n))
    if len(out) > limit:  # keep an even spread rather than only the first edges
        stride = len(out) / limit
        out = [out[int(k * stride)] for k in range(limit)]
    return out


def sample_points(poly: List[Point]) -> List[Point]:
    """A grid of points inside the polygon (plus points along its outline), dense enough that every
    outcode the area touches is near one. Raises ValueError when the area is too large to cover reliably."""
    lats = [p[0] for p in poly]
    lngs = [p[1] for p in poly]
    south, north, west, east = min(lats), max(lats), min(lngs), max(lngs)
    mid = (south + north) / 2
    step = _grid_step_km(poly)
    dlat = step / 111.0
    dlng = step / (111.0 * max(math.cos(math.radians(mid)), 0.1))
    out: List[Point] = []
    lat = south + dlat / 2
    while lat < north:
        lng = west + dlng / 2
        while lng < east:
            if point_in_polygon(lat, lng, poly):
                out.append((lat, lng))
            lng += dlng
        lat += dlat
    if len(out) > MAX_POINTS - 40:  # an even spread, so a big area is not covered only in its south
        stride = len(out) / (MAX_POINTS - 40)
        out = [out[int(k * stride)] for k in range(MAX_POINTS - 40)]
    return out + edge_points(poly, step)


async def _post(path: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    async with httpx.AsyncClient(timeout=15.0) as client:
        r = await client.post(f"{API}{path}", json=payload)
        r.raise_for_status()
        return r.json()


async def _get(path: str, params: Dict[str, Any]) -> Dict[str, Any]:
    async with httpx.AsyncClient(timeout=15.0) as client:
        r = await client.get(f"{API}{path}", params=params)
        r.raise_for_status()
        return r.json()


_OUTCODE_CACHE: Dict[Tuple[Point, ...], List[str]] = {}
FULL_UK_ROWS = 1_500_000  # the whole ONS Postcode Directory holds about 1.8 million live postcodes; a partial load (one area) stays far below
LOCAL_BUFFER_KM = 1.0
_FULL_UK: Dict[str, Any] = {"at": 0.0, "ok": False}


async def local_postcodes_ready() -> bool:
    """True once the national postcode file is loaded in full, so a drawn area can be read from our own table. Checked every 10 minutes."""
    import time

    if time.monotonic() - _FULL_UK["at"] < 600:
        return _FULL_UK["ok"]
    ok = False
    try:
        from sqlalchemy import text

        from app.database import AsyncSessionLocal

        async with AsyncSessionLocal() as s:
            if s.get_bind().dialect.name == "postgresql":
                est = (await s.execute(text("SELECT reltuples FROM pg_class WHERE oid = to_regclass('public.postcode_lookup')"))).scalar()
                if est is not None and est >= 0:  # the planner's row estimate: instant, and kept current by autovacuum after a load
                    ok = float(est) >= FULL_UK_ROWS
                else:
                    n = (await s.execute(text("SELECT count(*) FROM (SELECT 1 FROM postcode_lookup WHERE lat IS NOT NULL LIMIT :n) t"),
                                         {"n": FULL_UK_ROWS})).scalar()
                    ok = int(n or 0) >= FULL_UK_ROWS
    except Exception as err:
        logger.info(f"[geocoding] postcode table not usable for areas: {err}")
    _FULL_UK.update(at=time.monotonic(), ok=ok)
    return ok


def buffered(poly: List[Point], km: float = LOCAL_BUFFER_KM) -> List[Point]:
    """The outline pushed about `km` outward from its centre, so districts that only just touch the edge are taken in too."""
    c_lat = sum(p[0] for p in poly) / len(poly)
    c_lng = sum(p[1] for p in poly) / len(poly)
    k_lng = 111.0 * max(math.cos(math.radians(c_lat)), 0.1)
    out: List[Point] = []
    for lat, lng in poly:
        dy, dx = (lat - c_lat) * 111.0, (lng - c_lng) * k_lng
        d = math.hypot(dx, dy) or 1e-9
        out.append((lat + dy / d * km / 111.0, lng + dx / d * km / k_lng))
    return out


async def _local_outcodes(poly: List[Point]) -> List[str]:
    """Every postcode district with a live postcode inside the (slightly widened) area, read from the ONS file in postcode_lookup."""
    from sqlalchemy import text

    from app.database import AsyncSessionLocal

    shape = "(" + ",".join(f"({lng:.6f},{lat:.6f})" for lat, lng in buffered(poly)) + ")"
    async with AsyncSessionLocal() as s:
        rows = (await s.execute(text(
            "SELECT district, count(*) AS n FROM postcode_lookup WHERE lat IS NOT NULL AND lng IS NOT NULL "
            "AND point(lng, lat) <@ CAST(CAST(:shape AS TEXT) AS polygon) GROUP BY district ORDER BY n DESC"), {"shape": shape})).all()
    return [str(r[0]).upper() for r in rows if r[0]]


async def outcodes_for_area(poly: List[Point]) -> List[str]:
    """The postcode districts (e.g. 'RG1', 'RG30') the drawn area touches. Once the national postcode file is loaded they are read from it
    (every district with a postcode inside the shape). Otherwise, or if that finds none, the districts under the shape come from
    postcodes.io's reverse lookup; districts that only just enter it are found with its 'districts near this point' lookup along the
    outline. The answer is kept for the next search over the same shape (a big area is searched in several steps)."""
    key = tuple((round(a, 5), round(b, 5)) for a, b in poly)
    if key in _OUTCODE_CACHE:
        return _OUTCODE_CACHE[key]
    step = _grid_step_km(poly)
    if await local_postcodes_ready():
        try:
            local = await _local_outcodes(poly)
        except Exception as err:
            logger.warning(f"[geocoding] local area lookup failed, using postcodes.io: {err}")
            local = []
        if local:
            if len(_OUTCODE_CACHE) > 64:
                _OUTCODE_CACHE.clear()
            _OUTCODE_CACHE[key] = local
            return local
    points = sample_points(poly)
    found: List[str] = []

    def add(code: Any) -> None:
        code = str(code or "").upper()
        if code and code not in found:
            found.append(code)

    sem = asyncio.Semaphore(8)

    async def near(point: Point, radius: int = NEAR_RADIUS_M, limit: int = 5) -> Optional[List[str]]:
        async with sem:
            try:
                res = await _get("/outcodes", {"lat": point[0], "lon": point[1], "radius": radius, "limit": limit})
            except Exception:
                return None
        return [h.get("outcode") for h in res.get("result") or []]

    if step <= MAX_STEP_KM:
        try:
            data = await _post("/postcodes", {"geolocations": [
                {"latitude": lat, "longitude": lng, "radius": 2000, "limit": 10} for lat, lng in points]})
        except Exception as err:
            logger.warning(f"[geocoding] area lookup failed: {err}")
            raise ValueError("The map service didn't answer, so the area couldn't be searched. Try again in a moment.")
        for item in data.get("result") or []:
            for hit in (item or {}).get("result") or []:
                add(hit.get("outcode"))
    else:
        # A wide area: the districts whose centre is within a step of each grid point (a little over, so none between two points is missed).
        radius = int(min(MAX_WIDE_STEP_KM, step * 1.15) * 1000)
        answers = await asyncio.gather(*(near(p, radius, 30) for p in points[:MAX_POINTS - 40]))
        if all(a is None for a in answers):
            raise ValueError("The map service didn't answer, so the area couldn't be searched. Try again in a moment.")
        for codes in answers:
            for code in codes or []:
                add(code)

    for codes in await asyncio.gather(*(near(p) for p in edge_points(poly, step))):
        for code in codes or []:  # best effort: the districts under the shape are already in
            add(code)
    if len(_OUTCODE_CACHE) > 64:
        _OUTCODE_CACHE.clear()
    _OUTCODE_CACHE[key] = found
    return found


async def _from_onspd(db: AsyncSession, wanted: List[str]) -> Dict[str, Point]:
    """Points of the live postcodes the ONS file holds (postcode_lookup). Postcodes it lacks are left for the cache and postcodes.io."""
    from app.models.models import PostcodeLookup as PL

    found: Dict[str, Point] = {}
    try:
        async with db.begin_nested():
            for i in range(0, len(wanted), 5000):
                rows = (await db.execute(select(PL.postcode, PL.lat, PL.lng).where(
                    PL.postcode.in_(wanted[i:i + 5000]), PL.lat.isnot(None), PL.lng.isnot(None), PL.lat.between(-90, 90)))).all()
                found.update({pc: (float(lat), float(lng)) for pc, lat, lng in rows if lat and lng})
    except Exception as err:
        logger.info(f"[geocoding] postcode table not read: {err}")
        return {}
    return found


async def geocode(db: AsyncSession, postcodes: Iterable[Any], *, max_lookups: int = 1500) -> Dict[str, Optional[Point]]:
    """{normalised postcode: (lat, lng) or None}. The ONS postcode table answers first, then the cache; the rest are
    fetched from postcodes.io in bulk (at most `max_lookups` new ones per call) and cached.
    A postcodes.io outage just leaves the uncached ones out -- never an error for the search."""
    wanted = list(dict.fromkeys(pc for pc in (norm_postcode(p) for p in postcodes) if pc))
    out: Dict[str, Optional[Point]] = {}
    if not wanted:
        return out
    out.update(await _from_onspd(db, wanted))
    rest = [pc for pc in wanted if pc not in out]
    for i in range(0, len(rest), 5000):
        rows = (await db.execute(select(PostcodeGeo).where(PostcodeGeo.postcode.in_(rest[i:i + 5000])))).scalars().all()
        for r in rows:
            out[r.postcode] = (r.lat, r.lng) if r.lat is not None and r.lng is not None else None
    missing = [pc for pc in wanted if pc not in out][:max_lookups]
    if not missing:
        return out
    sem = asyncio.Semaphore(4)

    async def fetch(chunk: List[str]) -> List[Tuple[str, Optional[Point]]]:
        async with sem:
            try:
                data = await _post("/postcodes", {"postcodes": chunk})
            except Exception as err:
                logger.warning(f"[geocoding] postcodes.io lookup failed: {err}")
                return []
        res: List[Tuple[str, Optional[Point]]] = []
        for item in data.get("result") or []:
            hit = (item or {}).get("result")
            query = norm_postcode((item or {}).get("query"))
            if not query:
                continue
            ok = hit and hit.get("latitude") is not None and hit.get("longitude") is not None
            res.append((query, (float(hit["latitude"]), float(hit["longitude"])) if ok else None))
        return res

    chunks = [missing[i:i + BULK] for i in range(0, len(missing), BULK)]
    new: List[Tuple[str, Optional[Point]]] = [x for part in await asyncio.gather(*(fetch(c) for c in chunks)) for x in part]
    if new:
        values = [{"postcode": pc, "lat": pt[0] if pt else None, "lng": pt[1] if pt else None} for pc, pt in new]
        if db.get_bind().dialect.name == "postgresql":
            await db.execute(pg_insert(PostcodeGeo).values(values).on_conflict_do_nothing(index_elements=["postcode"]))
        else:
            for v in values:
                await db.merge(PostcodeGeo(**v))
        await db.flush()
        out.update(dict(new))
    return out
