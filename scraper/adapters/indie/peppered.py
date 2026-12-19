"""Theatres whose website runs on Peppered, with films between their other shows.

A Peppered site's agenda can list single performances ("list_type=events") between
two dates, filtered to films ("production_type=movie"). Each performance is a card with
the title, the film page, the poster, genres and Kijkwijzer, and its order button
carries the start time (data-event-start='2026-12-20 14:00:00'). Twenty cards a page,
in date order; a week is one to three pages.

Veluvine does not mark films as movies; there the filter is left off and a card counts
as a film when one of its genres says "film".

Venues: De Leest Waalwijk, Westland Theater De Naald Naaldwijk, De Lawei Drachten,
Theater het Kruispunt Barendrecht, Veluvine Nunspeet.
"""
from __future__ import annotations

import html as htmllib
import re
from datetime import date, timedelta
from urllib.parse import urlencode

from ...common import DAYS_AHEAD
from .base import Show, nl_date, text, tidy_title

MAX_PAGES = 5
KIDS = ("jeugd", "familie", "kinder", "cinekid")
_SERIES = re.compile(r"^cinekid presenteert:\s*", re.I)

_TITLE = re.compile(r'<h3 class="title">(.*?)</h3>', re.S)
_LINK = re.compile(r'<a class="desc" href="([^"]+)"')
_IMAGE = re.compile(r'<img src="([^"]+)"')
_GENRE = re.compile(r'class="genres__link"[^>]*>([^<]*)<')
_KIJKWIJZER = re.compile(r'/kijkwijzer/(al|\d{1,2})\.svg', re.I)
_START = re.compile(r"data-event-start='(\d{4}-\d{2}-\d{2}) (\d{2}):(\d{2})")
_TOP_DATE = re.compile(r'class="start">\s*([^<]*?)\s*</span>\s*<span class="time">\s*(\d{1,2}):(\d{2})', re.S)
_PAGE = re.compile(r"(p\d+_page)=(\d+)")


def parse(page: str, site: str, today: date, films_only: bool = True) -> list[Show]:
    shows = []
    for card in page.split('class=" eventCard')[1:]:
        head = card[:200]
        genres = [text(g).lower() for g in _GENRE.findall(card)]
        is_film = "production-type-movie" in head if films_only else any("film" in g for g in genres)
        title, link = _TITLE.search(card), _LINK.search(card)
        if not (is_film and title and link):
            continue
        start = _START.search(card)
        if start:
            when = f"{start.group(1)}T{start.group(2)}:{start.group(3)}"
        else:  # no order button (sold out, or not on sale yet): the card's own date and time
            top = _TOP_DATE.search(card)
            day = nl_date(text(top.group(1)), today) if top else ""
            if not day:
                continue
            when = f"{day}T{int(top.group(2)):02d}:{top.group(3)}"
        raw = htmllib.unescape(title.group(1))
        name, version, flags = tidy_title(_SERIES.sub("", text(raw)))
        url = site + htmllib.unescape(link.group(1)) if link.group(1).startswith("/") else htmllib.unescape(link.group(1))
        image, age = _IMAGE.search(card), _KIJKWIJZER.search(card)
        shows.append(Show(name, when, url, url, version, flags, htmllib.unescape(image.group(1)) if image else "",
                          kids=any(k in g for g in genres + [raw.lower()] for k in KIDS),
                          kijkwijzer=age.group(1).upper() if age else None))
    return shows


def page_links(page: str) -> tuple[str, int]:
    """The paging parameter of the agenda block ('p54_page') and the highest page this page links to."""
    found = _PAGE.findall(page)
    return (found[0][0], max(int(n) for _, n in found)) if found else ("", 1)


class Venue:
    """One Peppered site; has the CINEMA_ID and fetch() the indie runner expects."""

    def __init__(self, cinema_id: str, site: str, path: str = "/programma", films_only: bool = True):
        self.CINEMA_ID = cinema_id
        self.site, self.path, self.films_only = site, path, films_only

    def url(self, today: date, extra: dict | None = None) -> str:
        params = {"list_type": "events", "start": today.isoformat(),
                  "end": (today + timedelta(days=DAYS_AHEAD - 1)).isoformat()}
        if self.films_only:
            params["production_type"] = "movie"
        return f"{self.site}{self.path}?{urlencode({**params, **(extra or {})})}"

    def fetch(self, http, today: date) -> list[Show]:
        shows, n, extra = [], 1, {}
        while True:
            r = http.get(self.url(today, extra))
            r.raise_for_status()
            shows += parse(r.text, self.site, today, self.films_only)
            key, last = page_links(r.text)
            n += 1
            if not key or n > last or n > MAX_PAGES:
                return shows
            extra = {key: n}


VENUES = [
    Venue("theater-de-leest-waalwijk", "https://www.deleest.nl"),
    Venue("westland-theater-de-naald-naaldwijk", "https://www.westlandtheater.nl"),
    Venue("de-lawei-drachten", "https://www.lawei.nl", "/agenda"),
    Venue("theater-het-kruispunt-barendrecht", "https://www.theaterhetkruispunt.nl", "/agenda"),
    Venue("veluvine-nunspeet", "https://www.veluvinenunspeet.nl", "/agenda", films_only=False),
]
