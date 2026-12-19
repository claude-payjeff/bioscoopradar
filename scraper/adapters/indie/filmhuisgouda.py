"""Filmhuis Gouda: filmhuisgouda.nl/agenda — each show's ticket button carries its day and time."""
from __future__ import annotations

import html as htmllib
import re
from datetime import date, datetime, timezone

from ...common import TZ
from .base import Show, text, tidy_title

CINEMA_ID = "filmhuis-gouda"
URL = "https://www.filmhuisgouda.nl/agenda"

_ROW = re.compile(r'<div class="border-b border-gray-99 py-\[10px\]">(.*?)</button>', re.S)
_FILM = re.compile(r'<a [^>]*href="(https://www\.filmhuisgouda\.nl/films/[^"]+)"')
_TITLE = re.compile(r"<h3[^>]*>(.*?)</h3>", re.S)
_IMAGE = re.compile(r'<img src="([^"]+)"')
_TICKET = re.compile(r'data-target="([^"]+)"\s+data-inttime="(\d+)"')
_TIME = re.compile(r"\b(\d{1,2}):(\d{2})\b")
_NOT_FILMS = re.compile(r"abonnement", re.I)


def parse(page: str, today: date) -> list[Show]:
    shows = []
    for row in _ROW.findall(page):
        film, title, ticket = _FILM.search(row), _TITLE.search(row), _TICKET.search(row)
        hhmm = _TIME.search(text(row.split("data-inttime", 1)[-1].split(">", 1)[-1]))
        if not (film and title and ticket and hhmm):
            continue
        # The timestamp is the day (local midnight); the time is in the button text.
        day = datetime.fromtimestamp(int(ticket.group(2)) / 1000, timezone.utc).astimezone(TZ)
        start = day.replace(hour=int(hhmm.group(1)), minute=int(hhmm.group(2)))
        name, version, flags = tidy_title(title.group(1))
        if _NOT_FILMS.search(name):  # film club season tickets
            continue
        image = _IMAGE.search(row)
        shows.append(Show(name, start.strftime("%Y-%m-%dT%H:%M"), htmllib.unescape(ticket.group(1)), film.group(1),
                          version, flags, htmllib.unescape(image.group(1)) if image else ""))
    return shows


def fetch(http, today: date) -> list[Show]:
    r = http.get(URL)
    r.raise_for_status()
    return parse(r.text, today)
