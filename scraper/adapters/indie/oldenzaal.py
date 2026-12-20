"""Filmhuis Oldenzaal (in Stadstheater De Bond): filmhuisoldenzaal.nl, its programme on the home page.

The page is an Elementor/JetEngine listing, one item per screening: a date field
("dinsdag 22 dec - 20:00"), the film's page link (/movies/<slug>/) with its title,
a poster and an order link at Stadstheater De Bond.
"""
from __future__ import annotations

import html as htmllib
import re
from datetime import date

from .base import Show, nl_date, text, tidy_title

CINEMA_ID = "filmhuis-oldenzaal"
URL = "https://filmhuisoldenzaal.nl/"

_ITEM = re.compile(r'<div class="jet-listing-grid__item ')
_FIELD = re.compile(r'jet-listing-dynamic-field__content"\s*>(.*?)</div>', re.S)
_WHEN = re.compile(r"^(.*?\d{1,2}\s+[a-z]+)\.?\s*-\s*(\d{1,2})[:.](\d{2})$", re.I)
_TITLE = re.compile(r'<a href="(https://filmhuisoldenzaal\.nl/movies/[^"]+)" class="jet-listing-dynamic-link__link">'
                    r'<span class="jet-listing-dynamic-link__label">(.*?)</span>', re.S)
_ORDER = re.compile(r'href="(https://www\.stadstheaterdebond\.nl/bestel/[^"]+)"')
_POSTER = re.compile(r'<a href="(https://filmhuisoldenzaal\.nl/wp-content/uploads/[^"]+\.(?:jpe?g|png|webp))" class="elementor-clickable"')
_GENRE = re.compile(r'href="https://filmhuisoldenzaal\.nl/genre/([^/"]+)/"')


def parse(page: str, today: date) -> list[Show]:
    shows = []
    for item in _ITEM.split(page)[1:]:
        when = next((m for f in _FIELD.findall(item) if (m := _WHEN.match(text(f)))), None)
        title = _TITLE.search(item)
        if not (when and title):
            continue
        day = nl_date(when.group(1), today)
        if not day:
            continue
        name, version, flags = tidy_title(title.group(2))
        film_url = htmllib.unescape(title.group(1))
        order, poster = _ORDER.search(item), _POSTER.search(item)
        genres = sorted({g.replace("-", " ") for g in _GENRE.findall(item)})
        shows.append(Show(name, f"{day}T{int(when.group(2)):02d}:{when.group(3)}",
                          htmllib.unescape(order.group(1)) if order else film_url, film_url, version, flags,
                          poster.group(1) if poster else "", genres=[g.capitalize() for g in genres],
                          kids=any(g in ("kinderfilm", "familiefilm", "familie") for g in genres)))
    return shows


def fetch(http, today: date) -> list[Show]:
    r = http.get(URL)
    r.raise_for_status()
    return parse(r.text, today)
