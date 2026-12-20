"""Filmhuis Cameo Zoetermeer: filmhuiscameo.nl, one page with every coming screening.

Each screening has a modal on the home page: date and time ("Dinsdag 22 december 2026
om 15.00 uur"), title, poster, genre and the weticket.io booking link.
"""
from __future__ import annotations

import html as htmllib
import re
from datetime import date

from .base import Show, nl_date, text, tidy_title

CINEMA_ID = "filmhuis-cameo-zoetermeer"
URL = "https://www.filmhuiscameo.nl/"

_WHEN = re.compile(r'<h4 class="oranje">([^<]*?)\s+om\s+(\d{1,2})[.:](\d{2})\s*uur', re.I)
_TITLE = re.compile(r'<h3 class="blauw"[^>]*>(.*?)</h[35]>', re.S)
_IMAGE = re.compile(r'<img src="([^"]+)"')
_GENRE = re.compile(r"<p>Genre:\s*([^<]*)</p>", re.I)
_TICKET = re.compile(r'<a target="_blank" href="([^"]+)"[^>]*>Reserveer</a>')


def parse(page: str, today: date) -> list[Show]:
    shows = []
    for modal in page.split('<div class="modal fade"')[1:]:  # not every modal has its closing comment
        when, title = _WHEN.search(modal), _TITLE.search(modal)
        if not (when and title):
            continue
        day = nl_date(text(when.group(1)), today)
        if not day:
            continue
        name, version, flags = tidy_title(title.group(1))
        name = re.sub(r"\s+[–-]\s+\d+(?:th|e)? anniversary$", "", name, flags=re.I)
        image, genre, ticket = _IMAGE.search(modal), _GENRE.search(modal), _TICKET.search(modal)
        genre_text = text(genre.group(1)).lower() if genre else ""
        shows.append(Show(name, f"{day}T{int(when.group(2)):02d}:{when.group(3)}",
                          htmllib.unescape(ticket.group(1)) if ticket else URL, URL, version, flags,
                          htmllib.unescape(image.group(1)) if image else "",
                          kids=any(k in genre_text for k in ("kinder", "familie", "jeugd")),
                          genres=[g.strip().capitalize() for g in genre_text.split(",") if g.strip()]))
    return shows


def fetch(http, today: date) -> list[Show]:
    r = http.get(URL)
    r.raise_for_status()
    return parse(r.text, today)
