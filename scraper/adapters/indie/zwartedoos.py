"""Filmhuis De Zwarte Doos (TU/e campus, Eindhoven): programmed by Studium Generale.

The Studium Generale programme page lists every event (films, lectures, theatre) as a
tile with a category class ("event-item film"), the title, one line per date with an
itemprop startDate ("1/4/2027 12:00:00 AMT19:30)") and the location last. Films are
the tiles with the film class that take place in De Zwarte Doos. The page mixes coming
and past events, so the window filter does the rest. One request.
"""
from __future__ import annotations

import html as htmllib
import re
from datetime import date

from .base import Show, text, tidy_title

CINEMA_ID = "filmhuis-de-zwarte-doos-eindhoven"
URL = "https://studiumgenerale-eindhoven.nl/nl/programma/"

_TILE = re.compile(r'<div class="[^"]*\bevent-item ([^"]*)">(.*?)</a>', re.S)
_LINK = re.compile(r'<a href="([^"]+)"')
_TITLE = re.compile(r"<h3>(.*?)</h3>", re.S)
_SOLD_OUT = re.compile(r'<span class="sold-out">.*?</span>', re.S)
_START = re.compile(r'itemprop="startDate" content="(\d{1,2})/(\d{1,2})/(\d{4})[^"]*?T(\d{1,2}):(\d{2})')
_SPANS = re.compile(r"<span[^>]*>(.*?)</span>", re.S)
_CANCELLED = re.compile(r"^(?:CANCELED|CANCELLED|GECANCELED|GEANNULEERD)\b", re.I)


def parse(page: str) -> list[Show]:
    shows = []
    for classes, tile in _TILE.findall(page):
        if "film" not in classes.split():
            continue
        spans = [text(s) for s in _SPANS.findall(tile)]
        if not spans or "zwarte doos" not in spans[-1].lower() or "outside" in spans[-1].lower():
            continue
        title_m, link = _TITLE.search(tile), _LINK.search(tile)
        if not title_m:
            continue
        raw = text(_SOLD_OUT.sub("", title_m.group(1))).strip(" |")
        if not raw or _CANCELLED.match(raw):
            continue
        title, version, flags = tidy_title(raw)
        url = htmllib.unescape(link.group(1)) if link else URL
        for month, day, year, hour, minute in _START.findall(tile):
            start = f"{year}-{int(month):02d}-{int(day):02d}T{int(hour):02d}:{minute}"
            shows.append(Show(title, start, url, url, version, flags))
    return shows


def fetch(http, today: date) -> list[Show]:
    r = http.get(URL)
    r.raise_for_status()
    return parse(r.content.decode("utf-8", "replace"))
