"""Tries the home relay board with real work, and says where it gets stuck.

    python -m scraper.relaytest        # needs RELAY_URL and RELAY_CLIENT_KEY (GitHub secrets)

First a few cinemas' programmes (how big are they, how long do they take), then a full round of 25
at once, which is what the board takes when the queue is long. Changes nothing on the site.
"""
from __future__ import annotations

import os
import sys
import time

from .adapters.pathe import BASE
from .fetchers import RelayFetcher

SMALL, FULL = 5, 25


def run(fetcher: RelayFetcher, paths: list[str], minutes: float) -> tuple[int, int]:
    """Send paths as one batch; returns how many were answered and their total size."""
    fetcher.deadline = time.monotonic() + minutes * 60
    t0 = time.monotonic()
    got = fetcher.get_many(paths)
    sizes = {p: len(r.body or b"") for p, r in got.items() if r.status == 200}
    print(f"{len(sizes)} of {len(paths)} answered in {time.monotonic() - t0:.0f} s, "
          f"{sum(sizes.values()) / 1024:.0f} KB together, largest {max(sizes.values(), default=0) / 1024:.0f} KB")
    for p, r in got.items():
        if r.status != 200:
            print(f"  {p}: {r.status or ''} {r.error}"[:200])
    return len(sizes), sum(sizes.values())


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
    paths = [f"/cinema/{c['slug']}/shows" for c in first.json()]
    print(f"\n{SMALL} programmes at once:")
    small, _ = run(fetcher, paths[:SMALL], 4)
    print(f"\n{FULL} programmes at once:")
    full, _ = run(fetcher, paths[:FULL], 9)
    return 0 if small == SMALL and full == min(FULL, len(paths)) else 1


if __name__ == "__main__":
    sys.exit(main())
