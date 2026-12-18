"""Fetch every amenity=cinema in the Netherlands from OpenStreetMap via Nominatim.

Nominatim returns at most 50 results per query, so the country is swept in a
grid and any cell that comes back full is split into four. Respects the
Nominatim usage policy (max 1 request/second, identifying User-Agent).

Output: registry/osm_raw.json  (data (c) OpenStreetMap contributors, ODbL 1.0)
Run occasionally (not daily):  python tools/fetch_osm_cinemas.py
"""
import json
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "registry" / "osm_raw.json"
URL = "https://nominatim.openstreetmap.org/search"
HEADERS = {"User-Agent": "nl-cinema-registry-builder/0.1 (open-source cinema showtimes project)"}
LIMIT = 50
# Bounding box of the Netherlands (incl. Wadden islands and Zuid-Limburg)
WEST, EAST, SOUTH, NORTH = 3.30, 7.25, 50.70, 53.60
STEP = 0.35

session = requests.Session()
session.headers.update(HEADERS)
found = {}
requests_made = 0


def query(west, south, east, north):
    global requests_made
    time.sleep(1.1)
    requests_made += 1
    params = {
        "q": "cinema",
        "countrycodes": "nl",
        "viewbox": f"{west},{north},{east},{south}",
        "bounded": 1,
        "limit": LIMIT,
        "format": "jsonv2",
        "addressdetails": 1,
        "extratags": 1,
        "namedetails": 1,
    }
    for attempt in range(4):
        try:
            r = session.get(URL, params=params, timeout=60)
            r.raise_for_status()
            return r.json()
        except Exception as e:  # noqa: BLE001
            print(f"  retry {attempt + 1}: {e}")
            time.sleep(5 * (attempt + 1))
    raise RuntimeError("Nominatim kept failing")


def sweep(west, south, east, north, depth=0):
    results = query(west, south, east, north)
    cinemas = [x for x in results if x.get("category") == "amenity" and x.get("type") == "cinema"]
    for c in cinemas:
        found[f"{c['osm_type']}/{c['osm_id']}"] = c
    if len(results) >= LIMIT - 5 and depth < 5:
        mx, my = (west + east) / 2, (south + north) / 2
        for box in ((west, south, mx, my), (mx, south, east, my), (west, my, mx, north), (mx, my, east, north)):
            sweep(*box, depth=depth + 1)


def main():
    lon = WEST
    while lon < EAST:
        lat = SOUTH
        while lat < NORTH:
            sweep(round(lon, 4), round(lat, 4), round(min(lon + STEP, EAST), 4), round(min(lat + STEP, NORTH), 4))
            lat += STEP
        print(f"lon {lon:.2f} done, {len(found)} cinemas so far ({requests_made} requests)", flush=True)
        lon += STEP
    OUT.write_text(json.dumps(sorted(found.values(), key=lambda c: (c["osm_type"], c["osm_id"])), ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Saved {len(found)} cinemas to {OUT}")


if __name__ == "__main__":
    main()
