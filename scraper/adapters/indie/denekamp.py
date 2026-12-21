"""Filmhuis Denekamp (kulturhusdenekamp.nl/filmhuis-denekamp): about one film a month.

The filmhuis page lists its films as blog items ("Film: Sentimental Value", the date
"donderdag 10 december 2026", a portrait poster, a teaser and a link to the film's page).
The time ("20.00 uur") is only on the film's page, so only the films in the coming week get a
request. Tickets are sold through the Kulturhus's SuperSaaS schedule. Usually one or two
requests a night.
"""
from __future__ import annotations

import html as htmllib
import re
from datetime import date, timedelta

from ...common import DAYS_AHEAD
from .base import Show, nl_date, text, tidy_title

CINEMA_ID = "filmhuis-denekamp"
SITE = "https://www.kulturhusdenekamp.nl"
URL = SITE + "/filmhuis-denekamp"

_ITEM = re.compile(r'<div class="com-content-category-blog__item blog-item">(.*?)(?=<div class="com-content-category-blog__item|$)', re.S)
_TIME = re.compile(r'<div class="bezoek-tijd">.*?<div class="bezoek-value">\s*(\d{1,2})[:.](\d{2})', re.S)
_TICKETS = re.compile(r'href="(https://www\.supersaas\.nl/schedule/[^"]+)"')


def films(page: str, today: date) -> list[dict]:
    """[{url, title, day, poster, synopsis, tickets}] of the films on the filmhuis page."""
    out = []
    for item in _ITEM.findall(page):
        head = re.search(r'<h2>\s*<a href="(/filmhuis-denekamp/[^"]+)">(.*?)</a>', item, re.S)
        when = re.search(r'<span class="veld-datum-datum">(.*?)</span>', item, re.S)
        day = nl_date(text(when.group(1)), today) if when else ""
        if not (head and day):
            continue
        title = re.sub(r"^film\s*:\s*", "", text(head.group(2)), flags=re.I)
        poster = re.search(r'<img src="(/images/[^"]+)"', item)
        teaser = re.search(r"</figure>.*?<p>(.*?)</p>", item, re.S)
        tickets = _TICKETS.search(item)
        out.append({"url": SITE + htmllib.unescape(head.group(1)), "title": title, "day": day,
                    "poster": SITE + poster.group(1) if poster else "",
                    "synopsis": text(teaser.group(1)) if teaser else "",
                    "tickets": tickets.group(1) if tickets else ""})
    return out


def parse_event(page: str, film: dict) -> Show | None:
    start = _TIME.search(page)
    if not start:
        return None
    name, version, flags = tidy_title(film["title"])
    return Show(name, f"{film['day']}T{int(start.group(1)):02d}:{start.group(2)}", film["tickets"] or film["url"],
                film["url"], version, flags, poster=film["poster"], synopsis=film["synopsis"])


def fetch(http, today: date) -> list[Show]:
    r = http.get(URL)
    r.raise_for_status()
    if "blog-item" not in r.text:
        raise ValueError("no items on the filmhuis page")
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
