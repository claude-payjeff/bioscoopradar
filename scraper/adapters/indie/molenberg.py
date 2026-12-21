"""De Molenberg Delfzijl (demolenberg.nl): its filmhuis, in the theatre's programme.

The programme page lists every event as article.events__item with its genres in data-genres
("film" for the filmhuis), a link to the event's page and the day ("di 22 dec"), but no time.
Only the films in the coming week get a request for their page, whose schema.org Event gives
startDate and whose ticket button links the Podium Nederland shop. Usually one to five requests
a night.
"""
from __future__ import annotations

import html as htmllib
import re
from datetime import date, timedelta

from ...common import DAYS_AHEAD
from .base import Show, nl_date, text, tidy_title

CINEMA_ID = "de-molenberg-delfzijl"
URL = "https://www.demolenberg.nl/voorstellingen/"

_ITEM = re.compile(r'<article class="events__item"(.*?)</article>', re.S)
_START = re.compile(r'"startDate"\s*:\s*"(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})')
_TICKETS = re.compile(r'href="(https://demolenberg\.podiumnederland\.nl/mtTicket/performance\?id=\d+)"')
_KIJKWIJZER = re.compile(r"<strong>Kijkwijzer</strong>\s*:\s*(AL|6|9|12|14|16|18)\b")


def films(page: str, today: date) -> list[dict]:
    """[{url, title, day, poster, synopsis}] of the programme's film events."""
    out = []
    for item in _ITEM.findall(page):
        genres = re.search(r'data-genres="([^"]*)"', item)
        if not genres or "film" not in genres.group(1).split():
            continue
        link = re.search(r'<a href="([^"]+)"', item)
        title = re.search(r'<h2 class="events__item__title">(.*?)</h2>', item, re.S)
        when = re.search(r'<time class="event__date">(.*?)</time>', item, re.S)
        day = nl_date(text(when.group(1)), today) if when else ""
        if not (link and title and day):
            continue
        poster = re.search(r'data-src="(https://www\.demolenberg\.nl/wp-content/uploads/[^"]+)"', item)
        intro = re.search(r'<p class="events__item__introduction">(.*?)</p>', item, re.S)
        out.append({"url": htmllib.unescape(link.group(1)), "title": title.group(1), "day": day,
                    "poster": poster.group(1) if poster else "", "synopsis": text(intro.group(1)) if intro else ""})
    return out


def parse_event(page: str, film: dict) -> Show | None:
    start = _START.search(page)
    if not start:
        return None
    name, version, flags = tidy_title(film["title"])
    tickets = _TICKETS.search(page)
    age = _KIJKWIJZER.search(page)
    return Show(name, f"{start.group(1)}T{start.group(2)}", tickets.group(1) if tickets else film["url"], film["url"],
                version, flags, poster=film["poster"], synopsis=film["synopsis"],
                kijkwijzer=age.group(1) if age else None)


def fetch(http, today: date) -> list[Show]:
    r = http.get(URL)
    r.raise_for_status()
    if "events__item" not in r.text:
        raise ValueError("no events on the programme page")
    last = (today + timedelta(days=DAYS_AHEAD)).isoformat()
    shows = []
    for film in films(r.text, today):
        if film["day"] >= last:   # further ahead: counted, not fetched (see Show.start)
            shows.append(Show(tidy_title(film["title"])[0], film["day"], film["url"], film["url"]))
        elif today.isoformat() <= film["day"] < last:
            page = http.get(film["url"])
            page.raise_for_status()
            show = parse_event(page.text, film)
            if show:
                shows.append(show)
    return shows
