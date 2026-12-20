"""Filmhuis Het Doek Lichtenvoorde (in Den Diek): hetdoek.nl, the whole agenda on its home page.

Each film is a section (<a id="item_1598">) with the title and Kijkwijzer icons in an
<h1>, a poster, and one reservation link per screening:
"Den Diek - Lichtenvoorde: Woensdag 23 December 14:00".
"""
from __future__ import annotations

import html as htmllib
import re
from datetime import date

from .base import Show, nl_date, text, tidy_title

CINEMA_ID = "filmhuis-het-doek-lichtenvoorde"
URL = "https://www.hetdoek.nl/"

_HEAD = re.compile(r"<h1>(.*?)</h1>", re.S)
_AGE = re.compile(r'title="(?:Let op met kinderen tot (\d{1,2}) jaar|(Alle leeftijden))"')
_SCREENING = re.compile(r'<a href="([^"]*page=reserveren[^"]*)"[^>]*>([^<]*?):\s*([^<]*?)\s+(\d{1,2}):(\d{2})</a>')
_POSTER = re.compile(r'<img [^>]*src="([^"]+/uploads/images/items/[^"]+)"')


def parse(page: str, today: date) -> list[Show]:
    shows = []
    for section in page.split('<a id="item_')[1:]:
        head = _HEAD.search(section)
        if not head:
            continue
        name, version, flags = tidy_title(text(head.group(1).split("&nbsp;")[0].split("<img")[0]))
        age = _AGE.search(head.group(1))
        kijkwijzer = (age.group(1) or "AL") if age else None
        poster = _POSTER.search(section)
        for link, where, day_label, hour, minute in _SCREENING.findall(section):
            day = nl_date(text(day_label), today)
            if not day or "lichtenvoorde" not in where.lower():
                continue
            url = htmllib.unescape(link)
            shows.append(Show(name, f"{day}T{int(hour):02d}:{minute}", url, URL, version, flags,
                              htmllib.unescape(poster.group(1)) if poster else "", kijkwijzer=kijkwijzer))
    return shows


def fetch(http, today: date) -> list[Show]:
    r = http.get(URL)
    r.raise_for_status()
    return parse(r.text, today)
