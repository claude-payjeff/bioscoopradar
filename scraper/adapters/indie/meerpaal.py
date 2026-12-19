"""De Meerpaal Dronten: meerpaal.nl/film, a paged list of film screenings (8 a page) with Ticketmatic links."""
from __future__ import annotations

import html as htmllib
import re
from datetime import date, timedelta

from ...common import DAYS_AHEAD
from .base import Show, nl_date, text, tidy_title

CINEMA_ID = "de-meerpaal-dronten"
SITE = "https://www.meerpaal.nl"
URL = SITE + "/film?page={page}"
MAX_PAGES = 10
NOT_SCREENINGS = {"meerpaal cursussen", "workshop"}

_TITLE = re.compile(r'<h3 class="event-title[^>]*><a href="([^"]+)"[^>]*>(?:<!--\[-->)?(.*?)(?:<!--\]-->)?</a>', re.S)
_TAG = re.compile(r'<div class="Tag text small"[^>]*>([^<]*)</div>')
_WHEN = re.compile(r'<p class="heading-4 mb-0"[^>]*>([^<]*)</p><p class="heading-4 fw-300 mb-0 sm-hide"[^>]*>(\d{1,2}):(\d{2})</p>')
_TICKET = re.compile(r'<a href="(https://apps\.ticketmatic\.com/[^"]+)"')
_IMAGE = re.compile(r'<img src="([^"]+)"')
_PAGES = re.compile(r'page-count="(\d+)"')


def parse(page: str, today: date) -> list[Show]:
    shows = []
    for item in page.split('class="OverviewListItem')[1:]:
        title, when = _TITLE.search(item), _WHEN.search(item)
        tags = {text(t).lower() for t in _TAG.findall(item)}
        if not (title and when) or "film" not in tags or tags & NOT_SCREENINGS:
            continue
        day = nl_date(text(when.group(1)), today)
        if not day:
            continue
        name, version, flags = tidy_title(title.group(2))
        ticket, image = _TICKET.search(item), _IMAGE.search(item)
        film_url = SITE + htmllib.unescape(title.group(1))
        shows.append(Show(name, f"{day}T{int(when.group(2)):02d}:{when.group(3)}",
                          htmllib.unescape(ticket.group(1)) if ticket else film_url, film_url, version, flags,
                          htmllib.unescape(image.group(1)) if image else "",
                          kids=bool(tags & {"kinderfilm", "kinderen", "familiefilm"})))
    return shows


def fetch(http, today: date) -> list[Show]:
    last_day = (today + timedelta(days=DAYS_AHEAD - 1)).isoformat()
    shows, page, pages = [], 1, 1
    while page <= min(pages, MAX_PAGES):
        r = http.get(URL.format(page=page))
        r.raise_for_status()
        found = _PAGES.search(r.text)
        pages = int(found.group(1)) if found else 1
        batch = parse(r.text, today)
        shows += batch
        if batch and max(s.start[:10] for s in batch) > last_day:  # the list is in date order
            break
        page += 1
    return shows
