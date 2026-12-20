"""Theater De Hofnar Valkenswaard: hofnar.nl/film.

The film page loads /feed/movies.json: every coming film with its page, poster, genre
and the days it plays, but no times. Each film page lists its screenings (Datum,
Aanvang) with a Ticketmatic order link, so only films that play in the coming days
get a request: a handful a night.
"""
from __future__ import annotations

import html as htmllib
import re
from datetime import date, timedelta

from ...common import DAYS_AHEAD
from .base import Show, nl_date, text, tidy_title

CINEMA_ID = "theater-de-hofnar-valkenswaard"
FEED = "https://www.hofnar.nl/feed/movies.json"
KIDS = ("kinder", "familie", "jeugd")

_DATES = re.compile(r'class="event-detail__dates event-detail__dates--full">(.*?)(?:class="event-detail__dates |</section>|$)', re.S)
_ITEM = re.compile(r'class="event-date-item">(.*?)(?=class="event-date-item">|$)', re.S)
_VALUE = re.compile(r'event-info-item__title">([^<]*)</h6>\s*<div class="event-info-item__value">\s*<span>([^<]*)</span>', re.S)
_ORDER = re.compile(r'<a href="(https://bestellen\.hofnar\.nl/[^"]+)"')


def films_in_window(feed: list, today: date) -> list[dict]:
    last = (today + timedelta(days=DAYS_AHEAD - 1)).isoformat()
    return [f for f in feed if any(today.isoformat() <= d <= last for d in (f.get("filters") or {}).get("date", []))]


def parse_film(page: str, film: dict, today: date) -> list[Show]:
    section = _DATES.search(page)
    if not section:
        return []
    name, version, flags = tidy_title(film.get("title", ""))
    genre = f'{film.get("genre", "")} {film.get("teaser", "")}'.lower()
    shows = []
    for item in _ITEM.findall(section.group(1)):
        values = {text(k).lower(): text(v) for k, v in _VALUE.findall(item)}
        day = nl_date(values.get("datum", ""), today)
        clock = re.match(r"(\d{1,2}):(\d{2})", values.get("aanvang", ""))
        if not (day and clock):
            continue
        order = _ORDER.search(item)
        shows.append(Show(name, f"{day}T{int(clock.group(1)):02d}:{clock.group(2)}",
                          htmllib.unescape(order.group(1)) if order else film["url"], film["url"], version, flags,
                          film.get("image", ""), kids=any(k in genre for k in KIDS),
                          genres=[g.strip() for g in film.get("teaser", "").split("|") if g.strip()]))
    return shows


def fetch(http, today: date) -> list[Show]:
    r = http.get(FEED)
    r.raise_for_status()
    shows = []
    for film in films_in_window(r.json(), today):
        page = http.get(film["url"])
        page.raise_for_status()
        shows += parse_film(page.text, film, today)
    return shows
