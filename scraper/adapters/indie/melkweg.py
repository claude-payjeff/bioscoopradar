"""Melkweg Cinema, Amsterdam: the film page's Next.js data (www.melkweg.nl/nl/film/).

The page embeds its data as JSON (<script id="__NEXT_DATA__">). Its event lists hold
every coming film event with the profile "Film", an exact start time (UTC), a cancelled
flag and a link. Names carry the year: "Your Name (2016)". One request.

Cineville lists only some Melkweg screenings, so the Cineville adapter skips Melkweg.
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime
from zoneinfo import ZoneInfo

from .base import Show, text, tidy_title

CINEMA_ID = "melkweg-cinema-amsterdam"
SITE = "https://www.melkweg.nl"
URL = SITE + "/nl/film/"
TZ = ZoneInfo("Europe/Amsterdam")

_DATA = re.compile(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.S)
_YEAR = re.compile(r"\s*\((?:19|20)\d{2}\)\s*$")


def _events(node):
    if isinstance(node, dict):
        if node.get("type") == "events" and isinstance(node.get("attributes"), dict):
            yield node
        for v in node.values():
            yield from _events(v)
    elif isinstance(node, list):
        for v in node:
            yield from _events(v)


def parse(page: str) -> list[Show]:
    m = _DATA.search(page)
    if not m:
        raise ValueError("no __NEXT_DATA__ on the film page")
    shows, seen = [], set()
    for event in _events(json.loads(m.group(1))):
        a = event["attributes"]
        if event.get("id") in seen or a.get("profile") != "Film" or a.get("isCancelled") or not a.get("startTime"):
            continue
        seen.add(event.get("id"))
        start = datetime.fromisoformat(a["startTime"].replace("Z", "+00:00")).astimezone(TZ)
        title, version, flags = tidy_title(_YEAR.sub("", text(a.get("name"))))
        url = SITE + a["url"] if str(a.get("url", "")).startswith("/") else URL
        shows.append(Show(title, start.strftime("%Y-%m-%dT%H:%M"), url, url, version, flags))
    return sorted(shows, key=lambda s: s.start)


def fetch(http, today: date) -> list[Show]:
    r = http.get(URL)
    r.raise_for_status()
    return parse(r.content.decode("utf-8", "replace"))
