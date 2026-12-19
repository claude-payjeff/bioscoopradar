"""LingeFilm Geldermalsen: lingefilm.nl/programma/ (WordPress "Theater for WordPress" event list)."""
from __future__ import annotations

import html as htmllib
import re
from datetime import date

from .base import Show, nl_date, text, tidy_title

CINEMA_ID = "lingefilm-geldermalsen"
URL = "https://www.lingefilm.nl/programma/"

_TITLE = re.compile(r'<div class="wp_theatre_event_title"><a href="([^"]+)">(.*?)</a>', re.S)
_IMAGE = re.compile(r'<img[^>]*\ssrc="([^"]+)"')
_DATE = re.compile(r'wp_theatre_event_startdate">([^<]*)<')
_TIME = re.compile(r'wp_theatre_event_starttime">(\d{1,2}):(\d{2})<')
_TICKETS = re.compile(r'<a href="([^"]+)"[^>]*class="wp_theatre_event_tickets_url')
_AGE = re.compile(r"kijkwijzer/(al|\d+)\.svg")


def parse(page: str, today: date) -> list[Show]:
    shows = []
    for block in page.split('<div class="wp_theatre_event">')[1:]:
        title, day, t = _TITLE.search(block), _DATE.search(block), _TIME.search(block)
        if not (title and day and t):
            continue
        start_day = nl_date(text(day.group(1)), today)
        if not start_day:
            continue
        name, version, flags = tidy_title(title.group(2))
        tickets, image, age = _TICKETS.search(block), _IMAGE.search(block), _AGE.search(block)
        film_url = htmllib.unescape(title.group(1))
        shows.append(Show(name, f"{start_day}T{int(t.group(1)):02d}:{t.group(2)}",
                          htmllib.unescape(tickets.group(1)) if tickets else film_url, film_url, version, flags,
                          htmllib.unescape(image.group(1)) if image else "",
                          kijkwijzer=(age.group(1).upper() if age else None)))
    return shows


def fetch(http, today: date) -> list[Show]:
    r = http.get(URL)
    r.raise_for_status()
    return parse(r.text, today)
