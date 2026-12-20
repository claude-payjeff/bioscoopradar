"""Scagon De Luxe Schagen: the site's film agenda (a ZIBER site).

/ag-32126-2/agenda/film lists every coming film screening as a schema.org Event in
microdata: startDate, name, the agenda page and an image, sometimes a ticket link.
"""
from __future__ import annotations

import html as htmllib
import re
from datetime import date

from .base import Show, tidy_title

CINEMA_ID = "scagon-de-luxe-schagen"
SITE = "https://www.scagondeluxe.nl"
URL = SITE + "/ag-32126-2/agenda/film"

_ITEM = re.compile(r'<div class="agenda-item[^"]*"[^>]*itemtype="http://schema.org/Event"(.*?)(?=<div class="agenda-item|<div class="h1-s|$)', re.S)
_START = re.compile(r'itemprop="startDate" content="(\d{4}-\d{2}-\d{2})T(\d{2}):(\d{2})')
_TITLE = re.compile(r'itemprop="name"><a href="([^"]+)">(.*?)</a>', re.S)
_IMAGE = re.compile(r'itemprop="image" content="([^"?]+)')
_TICKET = re.compile(r'href="(https://tickets\.scagondeluxe\.nl/[^"]+)"')


def parse(page: str) -> list[Show]:
    shows = []
    for item in _ITEM.findall(page):
        start, title = _START.search(item), _TITLE.search(item)
        if not (start and title):
            continue
        name, version, flags = tidy_title(htmllib.unescape(title.group(2)))
        film_url = SITE + htmllib.unescape(title.group(1))
        image, ticket = _IMAGE.search(item), _TICKET.search(item)
        shows.append(Show(name, f"{start.group(1)}T{start.group(2)}:{start.group(3)}",
                          htmllib.unescape(ticket.group(1)) if ticket else film_url, film_url, version, flags,
                          image.group(1) if image else ""))
    return shows


def fetch(http, today: date) -> list[Show]:
    r = http.get(URL)
    r.raise_for_status()
    return parse(r.text)
