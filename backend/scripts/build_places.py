"""Builds app/data/places.csv.gz, the list of Great Britain's towns, areas and villages the search looks places up in (services/places.py).

Source: OS Open Names, CSV (free, Open Government Licence: "Contains OS data (c) Crown copyright and database right").
    https://osdatahub.os.uk/downloads/open/OpenNames
    python scripts/build_places.py opname_csv_gb.zip
    python scripts/build_places.py --sectors ONSPD_NOV_2026_UK.csv     # only works out each place's postcode sectors again, from the ONS file
"""
import csv
import gzip
import io
import math
import os
import re
import sys
import zipfile
from collections import defaultdict

SECTOR_SHARE = 0.04  # a sector with fewer of the place's postcodes than this is a neighbour's edge. At 0.1, SL3 6 was dropped from Langley (D-22)
OUT = os.path.join(os.path.dirname(__file__), "..", "app", "data", "places.csv.gz")
KINDS = {"City": "city", "Town": "town", "Suburban Area": "area", "Village": "village", "Hamlet": "hamlet", "Other Settlement": "hamlet"}


def to_wgs84(e: float, n: float):
    """British National Grid to latitude/longitude (Ordnance Survey's published formulas, good to about 5 m)."""
    a, b, f0, lat0, lon0, n0, e0 = 6377563.396, 6356256.909, 0.9996012717, math.radians(49), math.radians(-2), -100000.0, 400000.0
    e2, nn = 1 - (b * b) / (a * a), (a - b) / (a + b)
    lat, m = lat0, 0.0
    while n - n0 - m >= 1e-5:
        lat += (n - n0 - m) / (a * f0)
        d, s = lat - lat0, lat + lat0
        m = b * f0 * ((1 + nn + 1.25 * nn**2 + 1.25 * nn**3) * d - (3 * nn + 3 * nn**2 + 2.625 * nn**3) * math.sin(d) * math.cos(s)
                      + (1.875 * nn**2 + 1.875 * nn**3) * math.sin(2 * d) * math.cos(2 * s) - 35 / 24 * nn**3 * math.sin(3 * d) * math.cos(3 * s))
    s2 = math.sin(lat) ** 2
    nu, rho = a * f0 / math.sqrt(1 - e2 * s2), a * f0 * (1 - e2) / (1 - e2 * s2) ** 1.5
    eta2, t, sec, de = nu / rho - 1, math.tan(lat), 1 / math.cos(lat), e - e0
    la = lat - t / (2 * rho * nu) * de**2 + t / (24 * rho * nu**3) * (5 + 3 * t**2 + eta2 - 9 * t**2 * eta2) * de**4
    lo = lon0 + sec / nu * de - sec / (6 * nu**3) * (nu / rho + 2 * t**2) * de**3 + sec / (120 * nu**5) * (5 + 28 * t**2 + 24 * t**4) * de**5
    v = a / math.sqrt(1 - e2 * math.sin(la) ** 2)
    x, y, z = v * math.cos(la) * math.cos(lo), v * math.cos(la) * math.sin(lo), v * (1 - e2) * math.sin(la)
    s, rx, ry, rz = 1 - 20.4894e-6, *(math.radians(r / 3600) for r in (0.1502, 0.2470, 0.8421))
    x, y, z = 446.448 + s * x - rz * y + ry * z, -125.157 + rz * x + s * y - rx * z, 542.060 - ry * x + rx * y + s * z
    a, b = 6378137.0, 6356752.3141
    e2, p = 1 - (b * b) / (a * a), math.hypot(x, y)
    la = math.atan2(z, p * (1 - e2))
    for _ in range(6):
        v = a / math.sqrt(1 - e2 * math.sin(la) ** 2)
        la = math.atan2(z + e2 * v * math.sin(la), p)
    return math.degrees(la), math.degrees(math.atan2(y, x))


def main(path: str) -> None:
    z = zipfile.ZipFile(path)
    rows, sectors = [], defaultdict(set)
    grid = defaultdict(list)
    for name in z.namelist():
        if not re.search(r"/[A-Z]{2}\d\d\.csv$", name, re.I):
            continue
        for r in csv.reader(io.TextIOWrapper(z.open(name), "utf-8-sig")):
            if r[6] == "populatedPlace" and r[7] in KINDS and r[12]:
                x0, y0, x1, y1 = (float(v) for v in r[12:16])
                names = [r[2]] + ([r[4]] if r[4] and r[4] != r[2] else [])
                if r[3] == "cym" and len(names) > 1:  # the English name first: Newport, then Casnewydd
                    names.reverse()
                kind = KINDS[r[7]]
                if r[7] == "Other Settlement" and (x1 - x0) * (y1 - y0) > 1_000_000:  # Brighton and Ilford are filed under this too
                    kind = "area"
                rows.append([names, kind, (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2, (y1 - y0) / 2, r[16], r[21] or r[24], r[24], r[27]])
            elif r[7] == "Postcode":
                x, y = float(r[8]), float(r[9])
                grid[int(x // 1000), int(y // 1000)].append((x, y, r[2][:-2]))
    rows.sort(key=lambda r: (r[0][0], r[6], r[2], r[3]))
    with open(OUT, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as gz, io.TextIOWrapper(gz, "utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["name", "other_name", "kind", "lat", "lng", "half_width_m", "half_height_m", "district", "council", "county", "region", "sectors"])
        for names, kind, x, y, hw, hh, pcd, council, county, region in rows:
            count, total = defaultdict(int), 0
            if kind in ("area", "village", "hamlet"):
                for gx in range(int((x - hw) // 1000), int((x + hw) // 1000) + 1):
                    for gy in range(int((y - hh) // 1000), int((y + hh) // 1000) + 1):
                        for px, py, sector in grid[gx, gy]:
                            if abs(px - x) <= hw and abs(py - y) <= hh:
                                count[sector] += 1
                                total += 1
            near = sorted(s for s, n in count.items() if n >= max(1, total * SECTOR_SHARE))
            la, lo = to_wgs84(x, y)
            w.writerow([names[0], names[1] if len(names) > 1 else "", kind, f"{la:.5f}", f"{lo:.5f}", round(hw), round(hh), pcd, council, county, region, "|".join(near)])
    print(f"{len(rows):,} places, {os.path.getsize(OUT) / 1e6:.1f} MB")


def refresh_sectors(path: str) -> None:
    grid = defaultdict(list)
    with open(path, encoding="utf-8-sig", newline="") as fh:
        for r in csv.DictReader(fh):
            if not r["doterm"] and r["lat"] and float(r["lat"]) < 90:
                lat, lng = float(r["lat"]), float(r["long"])
                grid[int(lat * 50), math.floor(lng * 50)].append((lat, lng, r["pcds"][:-2]))
    with gzip.open(OUT, "rt", encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    for p in rows:
        if p["kind"] not in ("area", "village", "hamlet"):
            continue
        lat, lng = float(p["lat"]), float(p["lng"])
        dlat, dlng = int(p["half_height_m"]) / 111_200, int(p["half_width_m"]) / (111_320 * math.cos(math.radians(lat)))
        count = defaultdict(int)
        for a in range(int((lat - dlat) * 50), int((lat + dlat) * 50) + 1):
            for b in range(math.floor((lng - dlng) * 50), math.floor((lng + dlng) * 50) + 1):
                for x, y, sector in grid.get((a, b), ()):
                    if abs(x - lat) <= dlat and abs(y - lng) <= dlng:
                        count[sector] += 1
        total = sum(count.values())
        if total:
            p["sectors"] = "|".join(sorted(s for s, n in count.items() if n >= max(1, total * SECTOR_SHARE)))
    with open(OUT, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as gz, io.TextIOWrapper(gz, "utf-8", newline="") as fh:
        w = csv.DictWriter(fh, list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    print(f"{len(rows):,} places, {os.path.getsize(OUT) / 1e6:.1f} MB")


if __name__ == "__main__":
    refresh_sectors(sys.argv[2]) if sys.argv[1] == "--sectors" else main(sys.argv[1])
