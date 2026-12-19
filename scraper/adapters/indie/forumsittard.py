"""Forum Sittard: forumsittard.nl/programma/ — film screenings among the theatre's events."""
from __future__ import annotations

import html as htmllib
import re
from datetime import date

from .base import Show, text, tidy_title

CINEMA_ID = "forum-sittard"
URL = "https://forumsittard.nl/programma/"

_BLOCK = re.compile(r'<a href="([^"]+)" class="programma-blok">')
_IMAGE = re.compile(r"background-image: url\('([^']+)'\)")
_DATE = re.compile(r'<span class="date">(\d{2})\.(\d{2})(?:\.(\d{4}))?</span>')
_TITLE = re.compile(r"<h3>(.*?)</h3>", re.S)
_TIME = re.compile(r'fa-clock"></i>\s*(\d{1,2}):(\d{2})')
_SUFFIX = re.compile(r"\s+-\s+(?:prosecco premi[eè]re|premi[eè]re|ladies night)\b.*$", re.I)


def parse(page: str, today: date) -> list[Show]:
    shows = []
    parts = _BLOCK.split(page)
    for url, body in zip(parts[1::2], parts[2::2]):
        if "filmvertoning" not in body:
            continue
        d, t, title = _DATE.search(body), _TIME.search(body), _TITLE.search(body)
        if not (d and t and title):
            continue
        year = int(d.group(3)) if d.group(3) else today.year
        if not d.group(3) and int(d.group(2)) < today.month - 6:
            year += 1
        name, version, flags = tidy_title(_SUFFIX.sub("", text(title.group(1))))
        image = _IMAGE.search(body)
        shows.append(Show(name, f"{year}-{d.group(2)}-{d.group(1)}T{int(t.group(1)):02d}:{t.group(2)}",
                          htmllib.unescape(url), htmllib.unescape(url), version, flags,
                          htmllib.unescape(image.group(1)) if image else ""))
    return shows


def fetch(http, today: date) -> list[Show]:
    r = http.get(URL)
    r.raise_for_status()
    return parse(r.text, today)
