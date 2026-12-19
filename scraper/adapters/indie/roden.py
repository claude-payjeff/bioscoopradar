"""Theater de Winsinghhof Roden: films (film club and children's films) among the theatre's events."""
from __future__ import annotations

import html as htmllib
import re
from datetime import date

from .base import Show, text, tidy_title

CINEMA_ID = "cinema-de-winsinghhof-roden"
URL = "https://theaterroden.nl/voorstellingen"
FILM_GENRES = {"filmclub": False, "kinderfilm": True, "film": False}

_GENRE = re.compile(r'class="event-genre"><a [^>]*>([^<]*)</a>')
_TITLE = re.compile(r'<a href="([^"]+)" class="event-hgroup"><h3 class="event-title">(.*?)</h3>(?:<h4 class="event-subtitle">(.*?)</h4>)?')
_DATE = re.compile(r'<time datetime="(\d{4}-\d{2}-\d{2}) (\d{2}:\d{2})"')
_TICKET = re.compile(r'<a href="([^"]+/mtTicket/[^"]+)"')
_IMAGE = re.compile(r'background-image: url\(([^)]+)\)|<img [^>]*src="([^"]+)"')


def parse(page: str, today: date) -> list[Show]:
    shows = []
    for event in page.split('<article class="event')[1:]:
        genre, title = _GENRE.search(event), _TITLE.search(event)
        if not (genre and title) or text(genre.group(1)).lower() not in FILM_GENRES:
            continue
        if '<span class="btn">Geannuleerd</span>' in event:
            continue
        raw = text(title.group(2)) + (f": {text(title.group(3))}" if title.group(3) and text(title.group(3)) else "")
        name, version, flags = tidy_title(raw)
        ticket = _TICKET.search(event)
        film_url = htmllib.unescape(title.group(1))
        image = _IMAGE.search(event)
        for day, hhmm in _DATE.findall(event):
            shows.append(Show(name, f"{day}T{hhmm}", htmllib.unescape(ticket.group(1)) if ticket else film_url, film_url,
                              version, flags, htmllib.unescape(image.group(1) or image.group(2)) if image else "",
                              kids=FILM_GENRES[text(genre.group(1)).lower()]))
    return shows


def fetch(http, today: date) -> list[Show]:
    r = http.get(URL)
    r.raise_for_status()
    return parse(r.text, today)
