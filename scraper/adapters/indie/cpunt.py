"""Filmhuis Hoofddorp at Theater van C. (C-punt): cpunt.nl/agenda/film.

The film agenda lists every coming screening as an article: "FILMHUIS HOOFDDORP: <title>",
location, date ("zo 03 januari 2027") and time ("16.00"). The same list has the
Filmhuis Nieuw-Vennep screenings, which are left out: only those in Hoofddorp count.
"""
from __future__ import annotations

import html as htmllib
import re
from datetime import date

from .base import Show, nl_date, text, tidy_title

CINEMA_ID = "filmhuis-hoofddorp"
SITE = "https://www.cpunt.nl"
URL = SITE + "/agenda/film"

_ARTICLE = re.compile(r'<div class="article-wrapper[^"]*">(.*?)(?=<div class="article-wrapper|$)', re.S)
_LINK = re.compile(r'<a href="(/agenda/[^"]+)" class="absolute-link')
_TITLE = re.compile(r'<h3 class="article-title[^"]*">(.*?)</h3>', re.S)
_LOCATION = re.compile(r'<p class="article-location[^"]*">(.*?)</p>', re.S)
_DATE = re.compile(r'<p class="article-date">(.*?)</p>', re.S)
_TIME = re.compile(r'<p class="article-time">.*?(\d{1,2})[.:](\d{2})', re.S)
_IMAGE = re.compile(r'<img [^>]*src="([^"]+)"')
_PREFIX = re.compile(r"^filmhuis [\w-]+:\s*", re.I)


def parse(page: str, today: date) -> list[Show]:
    shows = []
    for article in _ARTICLE.findall(page):
        link, title, where = _LINK.search(article), _TITLE.search(article), _LOCATION.search(article)
        when, clock = _DATE.search(article), _TIME.search(article)
        if not (link and title and when and clock) or "hoofddorp" not in text(where.group(1) if where else "").lower():
            continue
        day = nl_date(text(when.group(1)), today)
        if not day:
            continue
        name, version, flags = tidy_title(_PREFIX.sub("", text(title.group(1))))
        url = SITE + htmllib.unescape(link.group(1))
        image = _IMAGE.search(article)
        shows.append(Show(name, f"{day}T{int(clock.group(1)):02d}:{clock.group(2)}", url, url, version, flags,
                          htmllib.unescape(image.group(1)) if image else ""))
    return shows


def fetch(http, today: date) -> list[Show]:
    r = http.get(URL)
    r.raise_for_status()
    return parse(r.text, today)
