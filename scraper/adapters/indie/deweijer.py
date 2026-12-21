"""De Weijer Boxmeer: deweijer.nl/agenda/, its filmhuis nights among the theatre's other events.

The agenda page lists every coming event as a grid item whose class names its genre
(`item film`, `item documentaire`), with the date ("do <span>07 jan</span> 2027"), the film's title in <h2>, the start
time ("20:15 uur") and a link to the event page (where tickets are ordered).
The ticket site (Active Tickets) only calls these events "Filmhuis 26|27", so the agenda is read.
Events named after a format rather than a film ("Film & Lunch", the "SoDocu!" documentary
morning) are left out; "Docu: " before a documentary's title is dropped.
"""
from __future__ import annotations

import html as htmllib
import re
from datetime import date

from .base import Show, nl_date, text, tidy_title

CINEMA_ID = "de-weijer-boxmeer"
SITE = "https://www.deweijer.nl"
URL = SITE + "/agenda/"

_ITEM = re.compile(r'<div class="\s*item ([^"]*)"><a href="([^"]+)"(.*?)</a></div>', re.S)
_DATE = re.compile(r'<div class="date">(.*?)</div>', re.S)
_TITLE = re.compile(r"<h2>(.*?)</h2>", re.S)
_START = re.compile(r'class="tag start"><span>(\d{1,2})[:.](\d{2})')
_FORMAT = re.compile(r"^(?:film\s*&\s*\w+|sodocu!?)$", re.I)
_DOCU = re.compile(r"^docu\s*:\s*", re.I)


def parse(page: str, today: date) -> list[Show]:
    shows = []
    for classes, href, body in _ITEM.findall(page):
        if not {"film", "documentaire"} & set(classes.split()):
            continue
        when, title, start = _DATE.search(body), _TITLE.search(body), _START.search(body)
        day = nl_date(text(when.group(1)), today) if when else ""
        if not (day and title and start) or _FORMAT.match(text(title.group(1))):
            continue
        name, version, flags = tidy_title(_DOCU.sub("", text(title.group(1))))
        url = SITE + htmllib.unescape(href) if href.startswith("/") else htmllib.unescape(href)
        # The pictures are wide banners, not posters: other sources give the film's poster.
        shows.append(Show(name, f"{day}T{int(start.group(1)):02d}:{start.group(2)}", url, url, version, flags,
                          kids="kinder" in classes or "jeugd" in classes))
    return shows


def fetch(http, today: date) -> list[Show]:
    r = http.get(URL)
    r.raise_for_status()
    if 'id="grid"' not in r.text:
        raise ValueError("no agenda grid on the page")
    return parse(r.text, today)
