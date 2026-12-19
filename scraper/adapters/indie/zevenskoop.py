"""Cinema Zevenskoop Den Helder: cinemazevenskoop.nl/filmagenda/ (a tab per weekday, each film with all its days)."""
from __future__ import annotations

import html as htmllib
import re
from datetime import date

from .base import Show, nl_date, text, tidy_title

CINEMA_ID = "cinema-zevenskoop-den-helder"
URL = "https://cinemazevenskoop.nl/filmagenda/"

_FILM = re.compile(r'<div class="row movie-tabs">')
_LINK = re.compile(r'<a href="([^"]+)" title="[^"]*">\s*<img[^>]*src="([^"]+)"')
_TITLE = re.compile(r'<h3 class="no-underline">(.*?)</h3>', re.S)
_DAY = re.compile(r'<li class="[a-z]+-time time-wrap">(.*?)</li>', re.S)
_TIME = re.compile(r'<span class="time[^"]*">\s*(\d{1,2}):(\d{2})\s*</span>')
_DATE = re.compile(r'<span class="threeD[^"]*">([^<]*)</span>')


def parse(page: str, today: date) -> list[Show]:
    shows, seen = [], set()
    for block in _FILM.split(page)[1:]:
        title, link = _TITLE.search(block), _LINK.search(block)
        if not title:
            continue
        name, version, flags = tidy_title(title.group(1))
        film_url = htmllib.unescape(link.group(1)) if link else URL
        for li in _DAY.findall(block):
            d = _DATE.search(li)
            day = nl_date(text(d.group(1)), today) if d else ""
            for h, m in _TIME.findall(li) if day else ():
                start = f"{day}T{int(h):02d}:{m}"
                if (name, start) not in seen:  # every weekday tab repeats the film
                    seen.add((name, start))
                    shows.append(Show(name, start, film_url, film_url, version, flags,
                                      htmllib.unescape(link.group(2)) if link else ""))
    return shows


def fetch(http, today: date) -> list[Show]:
    r = http.get(URL)
    r.raise_for_status()
    return parse(r.text, today)
