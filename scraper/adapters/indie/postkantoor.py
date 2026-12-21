"""Het Postkantoor Bovenkarspel: hetpostkantoor.info, a few films a month among its other events.

The home page lists the coming events (WordPress, Eventchamp theme) as `gt-event-style-*` cards:
the title links to the event page (where tickets are ordered), the category links to
/eventcat/<slug>/, and the date ("12 januari 2027") and start time ("20:00") follow.
Films are the cards in the category "film"; the title's series label ("FILM:",
"Donderdagmiddagfilm:") is taken off. One request a night.
"""
from __future__ import annotations

import html as htmllib
import re
from datetime import date

from .base import Show, nl_date, text, tidy_title

CINEMA_ID = "het-postkantoor-bovenkarspel"
URL = "https://www.hetpostkantoor.info/"

_CARD = re.compile(r'<div class="gt-event-style-\d">')
_TITLE = re.compile(r'<div class="gt-title"><a href="([^"]+)">(.*?)</a>', re.S)
_DATE = re.compile(r'class="gt-date">.*?<span>(.*?)</span>', re.S)
_TIME = re.compile(r'class="gt-time">.*?<span>\s*(\d{1,2})[:.](\d{2})', re.S)
_CATEGORY = re.compile(r"/eventcat/([a-z0-9-]+)/")
_SERIES = re.compile(r"^\s*(?:film|[a-z]*middagfilm|[a-z]*avondfilm|filmavond|filmmiddag)\s*:\s*", re.I)


def parse(page: str, today: date) -> list[Show]:
    shows, seen = [], set()
    for card in _CARD.split(page)[1:]:
        if "film" not in _CATEGORY.findall(card):
            continue
        title, when, time = _TITLE.search(card), _DATE.search(card), _TIME.search(card)
        day = nl_date(text(when.group(1)), today) if when else ""
        if not (title and day and time):
            continue
        start = f"{day}T{int(time.group(1)):02d}:{time.group(2)}"
        url = htmllib.unescape(title.group(1))
        if (url, start) in seen:   # the page shows some events twice (a highlight and the list)
            continue
        seen.add((url, start))
        name, version, flags = tidy_title(_SERIES.sub("", text(title.group(2))))
        shows.append(Show(name, start, url, url, version, flags))
    return shows


def fetch(http, today: date) -> list[Show]:
    r = http.get(URL)
    r.raise_for_status()
    if "gt-event-style" not in r.text:
        raise ValueError("no event cards on the home page")
    return parse(r.text, today)
