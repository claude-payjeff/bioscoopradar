"""ECI Cultuurfabriek Roermond: ecicultuurfabriek.nl/film/.

The film page lists the next 20 screenings (about six days) as cards: data-date,
"ZO 20 DECEMBER 11:15", title, director, poster and the performance page (which sells
the tickets). The plain URL can be a cached copy from the day before; with the date as
a query string the site renders it afresh. /film/page/2/ is not a next page but the
same list again, so one request a night.
"""
from __future__ import annotations

import html as htmllib
import re
from datetime import date

from .base import Show, text, tidy_title

CINEMA_ID = "eci-cultuurfabriek-roermond"
URL = "https://ecicultuurfabriek.nl/film/"

_CARD = re.compile(r'<div class="col-md-12 fdf-agenda__card" data-date="(\d{4}-\d{2}-\d{2})" data-event-type="([^"]*)"(.*?)'
                   r'(?=<div class="col-md-12 fdf-agenda__card"|$)', re.S)
_TOP = re.compile(r'class="fdf-agenda__top[^"]*" href="([^"]+)"><p>[^<]*?(\d{1,2}):(\d{2})</p><h5>(.*?)</h5>', re.S)
_IMAGE = re.compile(r'data-lazy-src="([^"]+)"')
_GENRE = re.compile(r'class="fdf-agenda__genre"><p>(.*?)</p>', re.S)


def parse(page: str) -> list[Show]:
    shows = []
    for day, kind, card in _CARD.findall(page):
        top = _TOP.search(card)
        if not top or "film" not in kind.lower():
            continue
        url, hour, minute, title = top.groups()
        name, version, flags = tidy_title(title)
        image, genre = _IMAGE.search(card), _GENRE.search(card)
        genre_text = text(genre.group(1)).lower() if genre else ""
        url = htmllib.unescape(url)
        shows.append(Show(name, f"{day}T{int(hour):02d}:{minute}", url, url, version, flags,
                          htmllib.unescape(image.group(1)) if image else "",
                          kids=any(k in genre_text for k in ("kinder", "familie", "jeugd"))))
    return shows


def fetch(http, today: date) -> list[Show]:
    r = http.get(URL, params={"d": today.isoformat()})
    r.raise_for_status()
    return parse(r.text)
