"""Does the ticket link of each cinema still open? A nightly sample, one link per cinema.

    python -m scraper.linkcheck            # check, write data/linkcheck.json

For every cinema with screenings, the link of its next screening is opened the way a
visitor's browser opens it (redirects followed, browser headers). A link is broken when
the shop answers 404/410 or 5xx, or sends the visitor on to an error page (".../500.html",
"aspxerrorpath=", "/404"). A bot check (401/403/429, or a challenge page) is not a broken
link: we just couldn't look, and it is listed as unchecked.

One bad night is often the shop's own hiccup, so a cinema counts as broken from its second
failed night in a row. scraper.health --issues keeps one GitHub issue, "Broken ticket links",
with those; it closes itself when every link opens again.

Not checked: Pathé (its site doesn't answer GitHub's servers; Pathé goes through the home
relay), and one-page shops whose link ends in "#/...": they answer 200 for any address.
"""
from __future__ import annotations

import argparse
import json
import re
import time
import uuid
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import requests

from .common import BROWSER_HEADERS, looks_like_bot_check

ROOT = Path(__file__).resolve().parent.parent
DAYS = ROOT / "data" / "days"
OUT = ROOT / "data" / "linkcheck.json"

SKIP_HOSTS = ("pathe.nl", "kinepolis.nl", "cinerama.nl")
ERROR_PAGE = re.compile(r"aspxerrorpath=|/(?:404|500|error|fout|not-?found)(?:\.html?|\.aspx)?(?:[/?#]|$)", re.I)
BOT = {401, 403, 429}
NIGHTS = 2          # failed nights in a row before a cinema is reported
GAP = 1.0           # seconds between two requests to the same host

# A browser opening a link asks for a web page. The scraper's headers ask for JSON, and some
# shops (the ".../flow_configs/.../show/<n>" ones) answer that with a 500.
PAGE_HEADERS = {**BROWSER_HEADERS, "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"}

# TicketUnie's event pages need a session number, which the theatre's site (and our app.js,
# withShopSession) makes up in the browser. Do the same, so we test what visitors get.
_TICKETUNIE = re.compile(r"^https://secure\.ticketunie\.com/Widgets/\d+/\d+/TicketShop/\d+/\?")


def as_visitor_opens(url: str) -> str:
    if _TICKETUNIE.match(url) and "syncID=" not in url:
        return url + "&syncID=" + str(uuid.uuid4())
    return url


def next_links(days_dir: Path, now: datetime) -> dict[str, str]:
    """{cinema ref: link of its next screening} from data/days/*.json."""
    links: dict[str, tuple[str, str]] = {}
    today, hhmm = now.date().isoformat(), now.strftime("%H:%M")
    for path in sorted(days_dir.glob("*.json")):
        day = path.stem
        if day < today:
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        prefixes = data.get("urlPrefix") or {}
        for ref, rows in (data.get("shows") or {}).items():
            for row in rows:
                if len(row) < 4 or not isinstance(row[3], str) or (day == today and row[1] < hhmm):
                    continue
                key = f"{day}T{row[1]}"
                if ref not in links or key < links[ref][0]:
                    links[ref] = (key, prefixes.get(ref, "") + row[3])
    return {ref: url for ref, (_, url) in sorted(links.items())}


def checkable(url: str) -> bool:
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or not host:
        return False
    if any(host == h or host.endswith("." + h) for h in SKIP_HOSTS):
        return False
    return not parts.fragment.startswith("/")   # "#/book/3": a one-page shop, always 200


def verdict(status: int, final_url: str, body: str) -> str:
    """'ok', 'broken' or 'unchecked'."""
    if status in BOT or looks_like_bot_check(status, body):
        return "unchecked"
    if status in (404, 410) or status >= 500 or ERROR_PAGE.search(final_url):
        return "broken"
    return "ok" if 200 <= status < 400 else "unchecked"


def check(session: requests.Session, url: str) -> dict:
    opened = as_visitor_opens(url)
    try:
        r = session.get(opened, timeout=30, allow_redirects=True)
    except requests.RequestException as e:
        return {"result": "unchecked", "detail": type(e).__name__}
    body = r.text if "html" in r.headers.get("content-type", "") else ""
    return {"result": verdict(r.status_code, r.url, body), "status": r.status_code,
            "final": r.url if r.url != opened else ""}


def run(links: dict[str, str], previous: dict, today: str, fetch=None) -> dict:
    """Check every link (hosts in parallel, one request at a time per host)."""
    session = requests.Session()
    session.headers.update(PAGE_HEADERS)
    fetch = fetch or (lambda url: check(session, url))
    by_host: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for ref, url in links.items():
        if checkable(url):
            by_host[urlsplit(url).hostname].append((ref, url))

    results: dict[str, dict] = {}

    def one_host(items):
        for i, (ref, url) in enumerate(items):
            if i:
                time.sleep(GAP)
            results[ref] = {"url": url, **fetch(url)}

    with ThreadPoolExecutor(8) as pool:
        list(pool.map(one_host, by_host.values()))

    before = previous.get("failing") or {}
    failing = {}
    for ref, r in sorted(results.items()):
        if r["result"] == "broken":
            prev = before.get(ref, {})
            nights = prev.get("nights", 0) + (prev.get("lastNight") != today)   # a second run the same day doesn't count
            failing[ref] = {**r, "nights": nights, "since": prev.get("since", today), "lastNight": today}
    return {
        "checked": today,
        "links": len(results),
        "ok": sum(r["result"] == "ok" for r in results.values()),
        "unchecked": sorted(ref for ref, r in results.items() if r["result"] == "unchecked"),
        "failing": failing,
        "broken": sorted(ref for ref, f in failing.items() if f["nights"] >= NIGHTS),
    }


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--today", default=datetime.now(ZoneInfo("Europe/Amsterdam")).date().isoformat())
    args = ap.parse_args(argv)
    previous = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    now = datetime.now(ZoneInfo("Europe/Amsterdam")).replace(tzinfo=None)
    if args.today != now.date().isoformat():
        now = datetime.fromisoformat(args.today + "T00:00")
    report = run(next_links(DAYS, now), previous, args.today)
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{report['ok']} of {report['links']} ticket links open; "
          f"{len(report['failing'])} failing tonight, {len(report['broken'])} reported, {len(report['unchecked'])} unchecked")
    for ref, f in report["failing"].items():
        print(f"  {ref}: HTTP {f.get('status')} {f['url']} -> {f.get('final') or '-'} (night {f['nights']})")


if __name__ == "__main__":
    main()
