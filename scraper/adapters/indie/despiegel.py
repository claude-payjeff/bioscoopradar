"""Filmhuis De Spiegel, Heerlen: its screenings are sold by Parkstad Limburg Theaters (plt.nl).

While the Royal is being rebuilt, De Spiegel screens at PLT Theater Heerlen. PLT's page
www.plt.nl/filmhuisdespiegel lists every coming screening as a tile with the type
("Film - Di 22 dec. 2026 - 20:00 uur"), the title and a link to its ticket page. One request.
"""
from __future__ import annotations

import re
from datetime import date

from .base import Show, nl_date, text, tidy_title

CINEMA_ID = "filmhuis-de-spiegel-royal-heerlen"
URL = "https://www.plt.nl/filmhuisdespiegel"

_TILE = re.compile(r'<a class="show-tile[^"]*" href="(https://www\.plt\.nl/programma/[^"]+)".*?'
                   r'<p id="details_(\d+)">(.*?)</p>\s*<div class="h4" id="title_\2">(.*?)</div>', re.S)
_WHEN = re.compile(r"(\d{1,2}\s+[a-z]+\.?\s+\d{4})\s*-\s*(\d{1,2}):(\d{2})", re.I)


def parse(page: str, today: date) -> list[Show]:
    shows = []
    for url, _, details, title in _TILE.findall(page):
        details = text(details)
        when = _WHEN.search(details)
        if not details.lower().startswith("film") or not when:
            continue
        day = nl_date(when.group(1), today)
        if not day:
            continue
        name, version, flags = tidy_title(title)
        shows.append(Show(name, f"{day}T{int(when.group(2)):02d}:{when.group(3)}", url, url, version, flags))
    return shows


def fetch(http, today: date) -> list[Show]:
    r = http.get(URL)
    r.raise_for_status()
    return parse(r.text, today)
