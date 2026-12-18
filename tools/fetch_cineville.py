"""Fetch Cineville's public list of member theatres (name, address, coordinates, website).

Used only to cross-check OpenStreetMap and fill in film theatres it misses.
Output: registry/cineville_theaters.json
Run occasionally:  python tools/fetch_cineville.py
"""
import json
import re
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "registry" / "cineville_theaters.json"
URL = "https://cineville.nl/en-GB/cinemas"


def main():
    html = requests.get(URL, headers={"User-Agent": "Mozilla/5.0 (compatible; bioscoopradar-registry/0.1)"}, timeout=30).text
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    if not m:
        raise SystemExit("Cineville page layout changed: no __NEXT_DATA__ found")
    theaters = json.loads(m.group(1))["props"]["pageProps"]["theaters"]
    out = [{
        "name": t["name"],
        "slug": t["slug"],
        "website": t.get("website"),
        **{k: (t.get("address") or {}).get(k) for k in ("street", "houseNumber", "postalCode", "city", "latitude", "longitude")},
    } for t in theaters]
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Saved {len(out)} Cineville theatres to {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
