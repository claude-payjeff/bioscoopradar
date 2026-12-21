"""Theater De Kappen Haaksbergen (dekappen.nl/agenda): FilmHuis De Kappen's films in the agenda.

The agenda lists every coming event with its title in h2 ("FilmHuis De Kappen: Calle Malaga",
"FilmHuis De Kappen Jeugd: Dikkie Dik en de verdwenen knuffel"), the date ("zondag 10 januari
2027"), the time ("14:30" or "11:00 - 12:30") and an INFO & TICKETS link to the event's page.
The FilmHuis events are the films; "Jeugd" marks children's films. One request a night.
"""
from __future__ import annotations

import html as htmllib
import re
from datetime import date

from .base import Show, nl_date, text, tidy_title

CINEMA_ID = "theater-de-kappen-haaksbergen"
SITE = "https://www.dekappen.nl/"
URL = SITE + "agenda"

_ITEM = re.compile(r'_pnl_item"(.*?)(?=_pnl_item"|$)', re.S)
_FILMHUIS = re.compile(r"^FilmHuis\b(?P<rest>[^:]*):\s*(?P<title>.+)$", re.I)
_DATE = re.compile(r'_ltl_Datum"[^>]*>(.*?)<', re.S)
_TIME = re.compile(r'_lbl_tijd"[^>]*>\s*(\d{1,2})[:.](\d{2})')
_LINK = re.compile(r'_hyp2"[^>]*href="([^"#]+)"')


def parse(page: str, today: date) -> list[Show]:
    shows = []
    for item in _ITEM.findall(page):
        heading = re.search(r"<h2[^>]*>(.*?)</h2>", item, re.S)
        m = _FILMHUIS.match(text(heading.group(1))) if heading else None
        when, start = _DATE.search(item), _TIME.search(item)
        day = nl_date(text(when.group(1)), today) if when else ""
        if not (m and day and start):
            continue
        name, version, flags = tidy_title(m.group("title"))
        link = _LINK.search(item)
        url = SITE + htmllib.unescape(link.group(1)).lstrip("/") if link else URL
        shows.append(Show(name, f"{day}T{int(start.group(1)):02d}:{start.group(2)}", url, url, version, flags,
                          kids="jeugd" in m.group("rest").lower()))
    return shows


def fetch(http, today: date) -> list[Show]:
    r = http.get(URL)
    r.raise_for_status()
    if "_pnl_item" not in r.text:
        raise ValueError("no events in the agenda")
    return parse(r.text, today)
