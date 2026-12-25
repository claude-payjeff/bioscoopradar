"""Amphion Doetinchem (Amphion Filmhuis): amphion.nl/film/dag/YYYYMMDD, one page per day.

The day page lists that day's screenings: title, poster, a link ending in the date and
time ('/film/the-debut-jesse-eisenberg/20-12-2026-10-45/') and an order link. The film
list itself (/film/) has no times, so this is one request per day of the window.
"""
from __future__ import annotations

import html as htmllib
import re
from datetime import date, timedelta

from ...common import DAYS_AHEAD
from .base import Show, text, tidy_title

CINEMA_ID = "amphion-doetinchem"
SITE = "https://www.amphion.nl"
DAY = SITE + "/film/dag/{:%Y%m%d}"

_SECTION = re.compile(r'<section class="show"(.*?)</section>', re.S)
_TITLE = re.compile(r'<a href="(/film/[^"]+/(\d{2})-(\d{2})-(\d{4})-(\d{2})-(\d{2})/)"\s*class="title">(.*?)</a>', re.S)
_IMAGE = re.compile(r'<img src="([^"]+)"')
_ORDER = re.compile(r'href="(/bestel\?sid=\d+)"')


def parse(page: str) -> list[Show]:
    shows = []
    for section in _SECTION.findall(page):
        found = _TITLE.search(section)
        if not found:
            continue
        path, day, month, year, hour, minute, title = found.groups()
        name, version, flags = tidy_title(title)
        if re.search(r"\bthuis via picl\b", name, re.I):   # an advertisement for watching at home, listed as a film
            continue
        film_url = SITE + htmllib.unescape(path)
        image, order = _IMAGE.search(section), _ORDER.search(section)
        shows.append(Show(name, f"{year}-{month}-{day}T{hour}:{minute}",
                          SITE + htmllib.unescape(order.group(1)) if order else film_url, film_url, version, flags,
                          htmllib.unescape(image.group(1)) if image else ""))
    return shows


def fetch(http, today: date) -> list[Show]:
    shows = []
    for n in range(DAYS_AHEAD):
        r = http.get(DAY.format(today + timedelta(days=n)))
        r.raise_for_status()
        shows += parse(r.text)
    return shows
