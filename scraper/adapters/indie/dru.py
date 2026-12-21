"""DRU Cultuurfabriek Ulft (dru-industriepark.nl/agenda): the films in DRU Industriepark's agenda.

The agenda lists every event as a.agenda-item whose link carries its categories and month
(/agenda/film-kids/2026/12/<slug>), with the day ("23.12") and title, and a ticket button
(the eventgoose shop). Events with "film" among the categories are films; a film night with
food is titled "Pannenkoeken & Pyjama Party | Zootropolis 2", so the film is the part after
"|", and "Kerstfilm Midden in de Winternacht" is the film Midden in de Winternacht. The start
("Aanvang: 10:30") is only on the event's page, so only the films in the coming week get a
request. The images are square crops, so no poster is taken. Usually one to four
requests a night.
"""
from __future__ import annotations

import html as htmllib
import re
from datetime import date, timedelta

from ...common import DAYS_AHEAD
from .base import Show, text, tidy_title

CINEMA_ID = "dru-cultuurfabriek-ulft"
URL = "https://www.dru-industriepark.nl/agenda"

_ITEM = re.compile(r'<a href="(https://www\.dru-industriepark\.nl/agenda/(?:([a-z-]+)/)?(\d{4})/(\d{2})/[^"]+)" '
                   r'class="agenda-item">(.*?)(?=<a href="https://www\.dru-industriepark\.nl/agenda/|$)', re.S)
_DAY = re.compile(r'agenda-item-date[^>]*>.*?(\d{2})\.(\d{2})\s*<', re.S)
_TICKETS = re.compile(r"document\.location\.href = '(https://[^']+)'")
_START = re.compile(r"Aanvang:\s*(\d{1,2})[:.](\d{2})")


def films(page: str) -> list[dict]:
    """[{url, title, day, tickets}] of the agenda's film events."""
    out = []
    for url, categories, year, month, item in _ITEM.findall(page):
        if "film" not in (categories or "").split("-"):
            continue
        title, when = re.search(r"<h3>(.*?)</h3>", item, re.S), _DAY.search(item)
        if not (title and when) or when.group(2) != month:
            continue
        try:
            day = date(int(year), int(month), int(when.group(1))).isoformat()
        except ValueError:
            continue
        name = re.sub(r"^kerstfilm\s+", "", text(title.group(1)).split(" | ")[-1], flags=re.I)
        tickets = _TICKETS.search(item)
        out.append({"url": url, "title": name, "day": day,
                    "tickets": htmllib.unescape(tickets.group(1)) if tickets else url})
    return out


def parse_event(page: str, film: dict) -> Show | None:
    start = _START.search(text(page))
    if not start:
        return None
    name, version, flags = tidy_title(film["title"])
    return Show(name, f"{film['day']}T{int(start.group(1)):02d}:{start.group(2)}", film["tickets"], film["url"],
                version, flags, kids="kids" in film["url"].split("/agenda/")[1].split("/")[0])


def fetch(http, today: date) -> list[Show]:
    r = http.get(URL)
    r.raise_for_status()
    if 'class="agenda-item"' not in r.text:
        raise ValueError("no events in the agenda")
    last = (today + timedelta(days=DAYS_AHEAD)).isoformat()
    shows = []
    for film in films(r.text):
        if film["day"] >= last:   # further ahead: counted, not fetched (see Show.start)
            shows.append(Show(tidy_title(film["title"])[0], film["day"], film["url"], film["url"]))
        elif today.isoformat() <= film["day"] < last:
            page = http.get(film["url"])
            page.raise_for_status()
            show = parse_event(page.text, film)
            if show:
                shows.append(show)
    return shows
