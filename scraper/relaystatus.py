"""When did the home relay board last check in with the mailbox?

    python -m scraper.relaystatus        # needs RELAY_URL and RELAY_CLIENT_KEY (GitHub secrets)

The board asks the mailbox for work every few seconds while it is awake, and the mailbox
keeps the time of the latest ask (device_seen). So that time is the end of the board's last
awake spell: about 03:50 UTC plus AWAKE_MINUTES on a night without work, or ten minutes after
the update's last Pathé request on a normal night. Prints it in UTC and Dutch time.
"""
from __future__ import annotations

import os
import sys
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import requests


def describe(seen: int | None, now: int) -> str:
    if not seen:
        return "The mailbox has never heard from the board."
    t = datetime.fromtimestamp(seen, timezone.utc)
    nl = t.astimezone(ZoneInfo("Europe/Amsterdam"))
    ago = max(0, now - seen)
    h, m = divmod(ago // 60, 60)
    return (f"Board last checked in at {t:%Y-%m-%d %H:%M} UTC ({nl:%H:%M} Dutch time), "
            f"{h} h {m} min ago." + (" It is awake now." if ago < 120 else ""))


def main() -> int:
    url, key = os.environ.get("RELAY_URL"), os.environ.get("RELAY_CLIENT_KEY")
    if not url or not key:
        print("RELAY_URL and RELAY_CLIENT_KEY are not set.")
        return 1
    r = requests.get(url, params={"action": "status", "batch": "status-check"},
                     headers={"X-Relay-Key": key, "User-Agent": "bioscoopradar-scraper"}, timeout=60)
    if r.status_code != 200:
        body = " ".join(r.text.split())[:200]
        print(f"Mailbox answered HTTP {r.status_code} (server: {r.headers.get('server', '?')}, "
              f"retry-after: {r.headers.get('retry-after', '-')}): {body}")
        return 1
    d = r.json()
    print(describe(d.get("device_seen"), int(d.get("now") or 0)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
