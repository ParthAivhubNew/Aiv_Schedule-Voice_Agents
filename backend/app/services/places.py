"""Places a person can name in a search: every town, area inside a town, village and hamlet in Great Britain, from OS Open Names
(data/places.csv.gz, built by scripts/build_places.py). "Langley, Slough" is one area, not the town of Slough plus any Langley (D-19).

An area is searched by the postcodes inside it, read from the ONS postcode file (postcode_lookup), and by the locality a company gives in its
address. The extents are boxes, so the edge of an area is approximate. Northern Ireland is not in the list: its places are searched by town."""
from __future__ import annotations

import csv
import difflib
import gzip
import io
import logging
import math
import re
import time
from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger("places")
_FILE = Path(__file__).resolve().parent.parent / "data" / "places.csv.gz"
_WEIGHT = {"city": 5, "town": 4, "borough": 3.5, "area": 3, "village": 2, "hamlet": 1}


@dataclass(frozen=True)
class Place:
    name: str
    other_name: str
    kind: str  # city, town, borough (of London), area (inside a town), village, hamlet
    lat: float
    lng: float
    half_w: int  # metres from the middle to the edge
    half_h: int
    district: str
    council: str
    county: str
    region: str
    sectors: Tuple[str, ...]

    @property
    def is_town(self) -> bool:
        return self.kind in ("city", "town")


def key(text: Any) -> str:
    """"St. Mary's" and "st marys" are the same name."""
    low = str(text or "").lower().replace("&", " and ").replace("'", "").replace("’", "")
    return " ".join(re.sub(r"[^a-z0-9]+", " ", low).split())


def offset(p: Place, lat: float, lng: float) -> Tuple[float, float]:
    """Metres east and north of the middle of the place."""
    return (lng - p.lng) * 111_320 * math.cos(math.radians(p.lat)), (lat - p.lat) * 111_200


def reach(p: Place, lat: float, lng: float) -> float:
    """0 in the middle of the place, 1 on its edge, more outside."""
    dx, dy = offset(p, lat, lng)
    return max(abs(dx) / max(p.half_w, 1), abs(dy) / max(p.half_h, 1))


def gap_m(p: Place, lat: float, lng: float) -> float:
    """Metres from the edge of the place; 0 inside it."""
    dx, dy = offset(p, lat, lng)
    return math.hypot(max(0.0, abs(dx) - p.half_w), max(0.0, abs(dy) - p.half_h))


def _cell(lat: float, lng: float) -> Tuple[int, int]:
    return math.floor(lat * 10), math.floor(lng * 10)


@lru_cache(maxsize=1)
def _all() -> Tuple[List[Place], Dict[str, List[Place]], Dict[Tuple[int, int], List[Place]]]:
    every: List[Place] = []
    by_name: Dict[str, List[Place]] = defaultdict(list)
    grid: Dict[Tuple[int, int], List[Place]] = defaultdict(list)
    with gzip.open(_FILE, "rb") as raw:
        for r in csv.DictReader(io.TextIOWrapper(raw, "utf-8")):
            p = Place(r["name"], r["other_name"], r["kind"], float(r["lat"]), float(r["lng"]), int(r["half_width_m"]), int(r["half_height_m"]),
                      r["district"], r["council"], r["county"], r["region"], tuple(s for s in r["sectors"].split("|") if s))
            every.append(p)
            short = {n.split(" upon ")[0].split(" under ")[0] for n in (key(p.name), key(p.other_name))} if p.kind in ("city", "town", "area") else set()
            for n in ({key(p.name), key(p.other_name)} | short) - {""}:  # "Newcastle" finds Newcastle upon Tyne
                by_name[n].append(p)
            grid[_cell(p.lat, p.lng)].append(p)
    for council in sorted({p.council for p in every if p.county == "Greater London" and p.council}):
        name = _tidy_area(council)
        b = Place(name, "", "borough", 51.507, -0.128, 25_000, 20_000, "", name, "Greater London", "London", ())
        for n in {key(name), key(name).split(" upon ")[0]}:
            by_name[n].append(b)
    return every, dict(by_name), dict(grid)


def _around(p: Place, spread: int = 1) -> List[Place]:
    grid = _all()[2]
    a, b = _cell(p.lat, p.lng)
    return [q for i in range(a - spread, a + spread + 1) for j in range(b - spread, b + spread + 1) for q in grid.get((i, j), [])]


def named(name: str) -> List[Place]:
    return _all()[1].get(key(name), [])


@lru_cache(maxsize=4096)
def town_of(p: Place) -> Optional[Place]:
    """The town or city a place sits inside: the nearest whose extent holds it."""
    if p.is_town or p.kind == "borough":
        return None
    hits = [(reach(t, p.lat, p.lng), t) for t in _around(p, 3) if t.is_town]
    hits = [h for h in hits if h[0] <= 1]
    return min(hits, key=lambda h: h[0])[1] if hits else None


def _tidy_area(name: str) -> str:
    return re.sub(r"^(?:The\s+)?(?:City|County) of\s+", "", name.split(" - ")[-1]).strip()


def _sits_in(p: Place) -> str:
    town = town_of(p)
    if town and key(town.name) != key(p.name):
        return town.name
    around = [_tidy_area(p.county if p.is_town and p.county else p.council), p.region]
    return next((a for a in around if a and key(a) != key(p.name)), "")


@lru_cache(maxsize=4096)
def label(p: Place) -> str:
    """The one name for a place, "Langley, Slough": its town, else its council. The postcode district is used when two would read the same."""
    mine = _sits_in(p)
    if p.kind == "borough":
        return f"{p.name}, London"
    if not mine or any(q != p and key(_sits_in(q)) == key(mine) for q in named(p.name)):
        return f"{p.name}, {p.district}"
    return f"{p.name}, {mine}"


@lru_cache(maxsize=2048)
def find(text: str) -> Optional[Place]:
    """The place a label names; None when it names none."""
    want = key(text)
    return next((p for p in named(str(text or "").partition(",")[0]) if key(label(p)) == want), None)


def _inside(p: Place, where: str) -> bool:
    """Whether `where` (a town, council, county, region or postcode district) is what the place sits in."""
    from app.services.search_guard import COUNTIES

    w = key(where)
    if not w or w == key(p.name):
        return False
    town = town_of(p)
    names = {key(_tidy_area(x)) for x in (p.council, p.county, p.region) if x} | ({key(town.name)} if town else set())
    if w in names or f"greater {w}" in names or w == key(p.district):
        return True
    area = re.match(r"[A-Z]+", p.district)
    return bool(area and w in COUNTIES and area.group(0) in COUNTIES[w])


NEAR_M = 5000  # "Datchet, Slough": a village whose postal address names a town it is next to, not in


MUCH_BIGGER = 20


def _worth_asking(places: List[Place]) -> List[Place]:
    """Biggest first. A hamlet, or a place a twentieth of the size, is dropped when something larger has the name: nobody means the Slough in
    Powys or the Brighton in Cornwall. A town is never dropped for a place that is not one."""
    big = [p for p in places if p.kind != "hamlet"] or places
    top = max(big, key=lambda p: p.half_w * p.half_h, default=None)
    big = [p for p in big if p.half_w * p.half_h * MUCH_BIGGER > top.half_w * top.half_h or (p.is_town and not top.is_town)]
    return sorted(big, key=lambda p: (-_WEIGHT[p.kind], -p.half_w * p.half_h))


def within(name: str, where: str) -> List[Place]:
    """The places called `name` that sit in `where`, or, when none does, the ones right next to the town `where`."""
    every = named(name)
    hits = [p for p in every if _inside(p, where)]
    if not hits:
        towns = [t for t in named(where) if t.is_town]
        hits = [p for p in every if not p.is_town and any(gap_m(t, p.lat, p.lng) <= NEAR_M for t in towns)]
    return _worth_asking(hits)


def choices(name: str) -> List[Place]:
    return _worth_asking(named(name))


@lru_cache(maxsize=1)
def _wider() -> frozenset:
    from app.services.search_guard import COUNTIES

    out = set(COUNTIES) | {"england", "scotland", "wales", "northern ireland", "uk", "united kingdom", "great britain", "britain", "gb"}
    for p in _all()[0]:
        out |= {key(_tidy_area(x)) for x in (p.council, p.county, p.region) if x}
    return frozenset(out - {""})


def is_town(text: str) -> bool:
    """A town or city, Northern Ireland's included."""
    from app.services import search_towns

    return any(p.is_town for p in named(text)) or key(text) in {key(t) for t in search_towns.TOWNS}


def is_wider(text: str) -> bool:
    """A council, county, region or country."""
    return key(text) in _wider()


def close_to(name: str, where: str) -> Optional[Place]:
    """"Langly" in Slough -> Langley: the closest spelling among the places in that town."""
    towns = [t for t in named(where) if t.is_town]
    if not towns:
        return None
    here = {key(p.name): p for p in _around(towns[0], 3) if not p.is_town and gap_m(towns[0], p.lat, p.lng) <= NEAR_M}
    hit = difflib.get_close_matches(key(name), list(here), n=1, cutoff=0.8)
    return here[hit[0]] if hit else None


@lru_cache(maxsize=512)
def _rivals(p: Place) -> Tuple[Place, ...]:
    """Neighbours that share the edge of a place, so a postcode in both boxes goes to the one it is deeper inside. A town that holds the place
    is no rival, nor is a small spot inside it."""
    out = []
    for q in _around(p):
        if q == p or (q.is_town and not p.is_town):
            continue
        dx, dy = offset(p, q.lat, q.lng)
        if abs(dx) > p.half_w + q.half_w or abs(dy) > p.half_h + q.half_h:
            continue
        if reach(p, q.lat, q.lng) <= 1 and q.half_w * q.half_h * 4 < p.half_w * p.half_h:
            continue
        out.append(q)
    return tuple(out)


def holds(p: Place, lat: float, lng: float) -> bool:
    mine = reach(p, lat, lng)
    return mine <= 1 and not any(reach(q, lat, lng) < mine for q in _rivals(p))


def bounds(p: Place) -> Tuple[float, float, float, float]:
    """(west, south, east, north) in degrees."""
    dlat, dlng = p.half_h / 111_200, p.half_w / (111_320 * math.cos(math.radians(p.lat)))
    return p.lng - dlng, p.lat - dlat, p.lng + dlng, p.lat + dlat


_POSTCODES: Dict[str, Tuple[float, Tuple[str, ...]]] = {}  # label -> (when read, its postcodes)
_TTL = 6 * 3600


async def postcodes(db, area: str) -> Tuple[str, ...]:
    """Every live postcode in the area; () when the ONS postcode file is not loaded, and the area is then searched by its postcode sectors."""
    from sqlalchemy import text

    hit = _POSTCODES.get(area)
    if hit and time.monotonic() - hit[0] < _TTL:
        return hit[1]
    p = find(area)
    if p is None:
        return ()
    if p.kind == "borough":
        got = tuple((await db.execute(text("SELECT postcode FROM postcode_lookup WHERE lower(local_authority) = :c ORDER BY postcode"), {"c": p.name.lower()})).scalars())
        rows = []
    else:
        got = ()
        w, s, e, n = bounds(p)
        rows = (await db.execute(text("SELECT postcode, lat, lng FROM postcode_lookup WHERE lat IS NOT NULL AND lng IS NOT NULL "
                                      "AND point(lng, lat) <@ box(point(:w, :s), point(:e, :n))"), {"w": w, "s": s, "e": e, "n": n})).all()
    got = got or tuple(sorted(r[0] for r in rows if holds(p, r[1], r[2])))
    if not got:
        logger.warning(f"[places] no postcodes read for {area}: is the ONS postcode file loaded?")
        return ()
    if len(_POSTCODES) > 500:
        _POSTCODES.clear()
    _POSTCODES[area] = (time.monotonic(), got)
    return got


def cached_postcodes(area: str) -> Tuple[str, ...]:
    hit = _POSTCODES.get(area)
    return hit[1] if hit else ()
