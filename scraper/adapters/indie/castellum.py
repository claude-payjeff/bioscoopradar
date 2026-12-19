"""Theater Castellum Alphen aan den Rijn: castellum.nl/film?date=YYYY-MM-DD, one page per day."""
from __future__ import annotations

import html as htmllib
import re
from datetime import date, timedelta

from ...common import DAYS_AHEAD
from .base import Show, text, tidy_title

CINEMA_ID = "theater-castellum-cinema-alphen-aan-den-rijn"
SITE = "https://castellum.nl"
URL = SITE + "/film?date={day}"

_CARD = re.compile(r'<div class="card-program">')
_LINK = re.compile(r'<a href="(/film/[^"]+)"[^>]*class="card__image"')
_IMAGE = re.compile(r'<img src="([^"]+)"')
_TITLE = re.compile(r'<div class="h5">\s*<a [^>]*>\s*<span>(.*?)</span>', re.S)
_START = re.compile(r'<strong data-id="start">(\d{1,2}):(\d{2})</strong>')
_GENRE = re.compile(r'<li class="card__tag">\s*([^<]+?)\s*</li>')
_SELECTED = re.compile(r'name="date" value="(\d{4}-\d{2}-\d{2})" class="peer hidden" checked')


def parse(page: str, day: str) -> list[Show]:
    selected = _SELECTED.search(page)
    if selected and selected.group(1) != day:  # the site fell back to another day
        return []
    shows = []
    for card in _CARD.split(page)[1:]:
        title, link = _TITLE.search(card), _LINK.search(card)
        if not (title and link):
            continue
        name, version, flags = tidy_title(title.group(1))
        image = _IMAGE.search(card)
        genres = [text(g).lower() for g in _GENRE.findall(card)]
        for h, m in _START.findall(card):
            shows.append(Show(name, f"{day}T{int(h):02d}:{m}", SITE + link.group(1), SITE + link.group(1), version, flags,
                              htmllib.unescape(image.group(1)) if image else "", kids="kinderfilm" in genres))
    return shows


def fetch(http, today: date) -> list[Show]:
    shows = []
    for i in range(DAYS_AHEAD):
        day = (today + timedelta(days=i)).isoformat()
        r = http.get(URL.format(day=day))
        r.raise_for_status()
        shows += parse(r.text, day)
    return shows
