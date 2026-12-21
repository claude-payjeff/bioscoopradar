"""Filmhuis De Pul Uden (filmpul.com): films at the music venue De Pul, livepul.com.

De Pul's home page previews its next twenty events in date order ("agenda-preview__event":
a link to the event page, the title in h2, "DO 14 JAN"). Only the events in the coming week get
a request for their page; a film's page names its director ("Regisseur:" or "Regie:") or its
series ("Film op woensdag"), and gives the date ("Do 14 jan 2027") and start ("Aanvang 20:00"). Its Tickets button links the
ticket shop. Usually two to six requests a night.
"""
from __future__ import annotations

import html as htmllib
import re
from datetime import date, timedelta

from ...common import DAYS_AHEAD
from .base import Show, nl_date, text, tidy_title

CINEMA_ID = "filmhuis-de-pul-uden"
SITE = "https://www.livepul.com"

_EVENT = re.compile(r'agenda-preview__link_to_event" href="([^"]+)".*?<h2 class="h2">(.*?)</h2>\s*'
                    r'<span class="agenda-preview__event-date">([^<]*)<', re.S)
_DIRECTOR = re.compile(r"\bRegi(?:sseur|e)\s*:|Film op \w+dag", re.I)
_DATE = re.compile(r">\s*Datum\s*<.*?>\s*([a-z]{2}\s+\d{1,2}\s+[a-z]+\.?\s+\d{4})\s*<", re.S | re.I)
_START = re.compile(r">\s*Aanvang\s*<.*?>\s*(\d{1,2})[:.](\d{2})\s*<", re.S | re.I)
_TICKETS = re.compile(r'href="?(https://sales\.ticketing\.cm\.com/[A-Za-z0-9]+)')


def preview(page: str, today: date) -> list[tuple[str, str, str]]:
    """[(event url, title, day)] from the home page's preview."""
    out = []
    for href, title, label in _EVENT.findall(page):
        day = nl_date(text(label), today)
        if day:
            out.append((SITE + htmllib.unescape(href) if href.startswith("/") else htmllib.unescape(href), text(title), day))
    return out


def parse_event(page: str, url: str, today: date) -> Show | None:
    """The film on an event page, or None when the event is no film (no director or film series named)."""
    if not _DIRECTOR.search(page):
        return None
    title = re.search(r'<h1[^>]*>(.*?)</h1>', page, re.S)
    when, start = _DATE.search(page), _START.search(page)
    day = nl_date(text(when.group(1)), today) if when else ""
    if not (title and day and start):
        return None
    name, version, flags = tidy_title(title.group(1))
    tickets = _TICKETS.search(page)
    return Show(name, f"{day}T{int(start.group(1)):02d}:{start.group(2)}", tickets.group(1) if tickets else url, url,
                version, flags)


def fetch(http, today: date) -> list[Show]:
    r = http.get(SITE + "/")
    r.raise_for_status()
    events = preview(r.text, today)
    if not events:
        raise ValueError("no events in the home page's agenda preview")
    last = (today + timedelta(days=DAYS_AHEAD)).isoformat()
    shows = []
    for url, title, day in events:
        if day >= last and "/film-" in url:   # a film further ahead: counted, not fetched (see Show.start)
            shows.append(Show(tidy_title(title)[0], day, url, url))
        elif today.isoformat() <= day < last:
            page = http.get(url)
            page.raise_for_status()
            show = parse_event(page.text, url, today)
            if show:
                shows.append(show)
    return shows
