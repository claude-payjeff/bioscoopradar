"""Tries the home relay board with real work, and says where it gets stuck.

    python -m scraper.relaytest        # needs RELAY_URL and RELAY_CLIENT_KEY (GitHub secrets)

First a few cinemas' programmes the way the scan asks for them (large answers, five at a time), then
the details of 25 cinemas: small answers, a full round for the board. Changes nothing on the site.
"""
from __future__ import annotations

import os
import sys
import time

from .adapters.pathe import BASE
from .fetchers import RelayFetcher

LARGE, SMALL = 10, 25


def run(fetcher: RelayFetcher, paths: list[str], minutes: float, large: bool = False) -> int:
    """Ask for paths; returns how many were answered."""
    fetcher.deadline = time.monotonic() + minutes * 60
    t0 = time.monotonic()
    got = (fetcher.get_large if large else fetcher.get_many)(paths)
    sizes = {p: len(r.body or b"") for p, r in got.items() if r.status in (200, 404)}
    print(f"{len(sizes)} of {len(paths)} answered in {time.monotonic() - t0:.0f} s, "
          f"{sum(sizes.values()) / 1024:.0f} KB together, largest {max(sizes.values(), default=0) / 1024:.0f} KB")
    for p, r in got.items():
        if r.status not in (200, 404):
            print(f"  {p}: {r.status or ''} {r.error}"[:200])
    return len(sizes)


def main() -> int:
    url, key = os.environ.get("RELAY_URL"), os.environ.get("RELAY_CLIENT_KEY")
    if not url or not key:
        print("RELAY_URL and RELAY_CLIENT_KEY are not set.")
        return 1
    fetcher = RelayFetcher(BASE, url, key, poll_s=5)
    fetcher.deadline = time.monotonic() + 240
    first = fetcher.get_many(["/cinemas"])["/cinemas"]
    if first.status != 200:
        print(f"No list of cinemas: {first.status or ''} {first.error}")
        return 1
    slugs = [c["slug"] for c in first.json()]
    print(f"\n{LARGE} cinema programmes:")
    large = run(fetcher, [f"/cinema/{s}/shows" for s in slugs[:LARGE]], 8, large=True)
    print(f"\n{SMALL} small requests at once:")
    small = run(fetcher, [f"/cinema/{s}" for s in slugs[:SMALL]], 5)
    return 0 if large == min(LARGE, len(slugs)) and small == min(SMALL, len(slugs)) else 1


if __name__ == "__main__":
    sys.exit(main())
