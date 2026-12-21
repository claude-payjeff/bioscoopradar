"""Theater De Koornbeurs Franeker (theaterdekoornbeurs.nl/film/): the film programme.

One page lists every coming film screening as div.performance-preview: the day ("di 22 dec"),
the start (p.performance-time), the title (p.performance-artist) and a link to the
performance's page, where tickets are sold. A "KidsFilmBios" label marks children's films.
The images are wide stills, not posters, so none are taken. One request a night.
"""
from __future__ import annotations

import re
from datetime import date

from .base import Show, nl_date, text, tidy_title

CINEMA_ID = "de-koornbeurs-franeker"
SITE = "https://www.theaterdekoornbeurs.nl"
URL = SITE + "/film/"

_ITEM = re.compile(r'<div class="row performance-preview">(.*?)(?=<div class="row performance-preview">|$)', re.S)
_P = '<p class="performance-{}">(.*?)</p>'


def parse(page: str, today: date) -> list[Show]:
    shows = []
    for item in _ITEM.findall(page):
        parts = {k: re.search(_P.format(k), item, re.S) for k in ("day", "month", "time", "artist", "title", "genre")}
        if not all(parts[k] for k in ("day", "month", "time", "artist")):
            continue
        if parts["genre"] and text(parts["genre"].group(1)).lower() != "film":
            continue
        day = nl_date(f"{text(parts['day'].group(1))} {text(parts['month'].group(1))}", today)
        start = re.fullmatch(r"(\d{1,2})[:.](\d{2})", text(parts["time"].group(1)))
        link = re.search(r'<a href="(/voorstelling/[^"]+)"', item)
        if not (day and start and link):
            continue
        name, version, flags = tidy_title(parts["artist"].group(1))
        url = SITE + link.group(1)
        shows.append(Show(name, f"{day}T{int(start.group(1)):02d}:{start.group(2)}", url, url, version, flags,
                          kids="KidsFilmBios" in item))
    return shows


def fetch(http, today: date) -> list[Show]:
    r = http.get(URL)
    r.raise_for_status()
    if "performance-preview" not in r.text:
        raise ValueError("no performances on the film page")
    return parse(r.text, today)
