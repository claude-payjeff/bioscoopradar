"""Find which cinemas publish a machine-readable programme we can read directly.

For now this checks one pattern: the `/fk-feed/agenda` JSON feed that a shared
film-theatre website platform exposes (Filmhallen, The Movies, KINO, Hartlooper,
...). One parser for that feed covers every cinema on the platform.
Chains (Pathé, Vue, Kinepolis) get their own adapter and are not probed here.

Output: registry/platforms.json  { cinema_id: {"type": "fk-feed", "url": ...} }
Run occasionally:  python tools/detect_platforms.py   (then rebuild the registry)
"""
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlparse

import requests

ROOT = Path(__file__).resolve().parent.parent
CINEMAS = ROOT / "data" / "cinemas.json"
OUT = ROOT / "registry" / "platforms.json"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; bioscoopradar-platform-check/0.1)"}


def origin(url):
    p = urlparse(url if "://" in url else "https://" + url)
    return f"https://{p.netloc}" if p.netloc else None


def probe(cinema):
    base = origin(cinema.get("website") or "")
    if not base:
        return cinema["id"], None
    url = f"{base}/fk-feed/agenda"
    try:
        r = requests.get(url, headers=HEADERS, timeout=20)
        if r.ok and r.headers.get("content-type", "").startswith("application/json"):
            data = r.json()
            items = data.values() if isinstance(data, dict) else data
            if any(isinstance(x, dict) and "times" in x for x in items):
                return cinema["id"], {"type": "fk-feed", "url": url}
    except Exception:  # noqa: BLE001
        pass
    return cinema["id"], None


def main():
    cinemas = json.loads(CINEMAS.read_text(encoding="utf-8"))["cinemas"]
    targets = [c for c in cinemas if not c.get("chain")]
    found = {}
    with ThreadPoolExecutor(max_workers=6) as pool:
        for cid, result in pool.map(probe, targets):
            if result:
                found[cid] = result
                print(f"  fk-feed: {cid}")
    OUT.write_text(json.dumps(dict(sorted(found.items())), indent=1), encoding="utf-8")
    print(f"Checked {len(targets)} cinema websites; {len(found)} publish an fk-feed agenda")


if __name__ == "__main__":
    main()
