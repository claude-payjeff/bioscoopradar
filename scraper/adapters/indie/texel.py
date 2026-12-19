"""CinemaTexel Den Burg: the home page lists every published show as schema.org ScreeningEvent microdata."""
from __future__ import annotations

import html as htmllib
import re
from datetime import date

from .base import Show, tidy_title

CINEMA_ID = "cinema-texel-den-burg"
URL = "https://www.cinematexel.nl/"

_EVENT = re.compile(r'itemtype="http://schema.org/ScreeningEvent">(.*?)</time>', re.S)
_PLACE = re.compile(r'<span class="hidden" itemprop="location".*?</span>', re.S)
_META = re.compile(r'<meta itemprop="(name|url|image|description)" content="([^"]*)"')
_TICKET = re.compile(r'<a href="([^"]+)"[^>]*class="track-ticket-link')
_START = re.compile(r'<time datetime="(\d{4}-\d{2}-\d{2}) (\d{2}:\d{2})" itemprop="startDate"')


def parse(page: str, today: date) -> list[Show]:
    shows = []
    for event in _EVENT.findall(page):
        start = _START.search(event)
        meta = {}
        for key, value in _META.findall(_PLACE.sub("", event, count=1)):
            meta.setdefault(key, htmllib.unescape(value))  # the first url is the film, the offer's comes later
        if not start or "name" not in meta:
            continue
        name, version, flags = tidy_title(meta["name"])
        ticket = _TICKET.search(event)
        shows.append(Show(name, f"{start.group(1)}T{start.group(2)}",
                          htmllib.unescape(ticket.group(1)) if ticket else meta.get("url", ""), meta.get("url", ""),
                          version, flags, meta.get("image", ""), synopsis=meta.get("description", "")[:400]))
    return shows


def fetch(http, today: date) -> list[Show]:
    r = http.get(URL)
    r.raise_for_status()
    return parse(r.text, today)
