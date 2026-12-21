"""Fulcotheater IJsselstein: its cinema (/bioscoop/) and its filmhuis (/filmhuis/).

Both pages are WordPress (Divi) blog lists, one article per screening: the film's title in
h2.entry-title (a title ending in ':' continues in div#voorstelling-titel: 'Dikkie Dik 3:' +
'Dikkie Dik krijgt bezoek'), the date and time ("woensdag 23 december 2026, 11:00"), a short
synopsis and a wide picture (sometimes with a 480x685 crop, too narrow a slice of it to pass for a
poster: the wide picture is taken as a still). The article's page is where tickets are
ordered. Articles without a date are "verwacht" (coming soon) and skipped. Two requests a night.
"""
from __future__ import annotations

import html as htmllib
import re
from datetime import date

from .base import Show, nl_date, text, tidy_title

CINEMA_ID = "fulcotheater-ijsselstein"
PAGES = ("https://www.fulcotheater.nl/bioscoop/", "https://www.fulcotheater.nl/filmhuis/")

_TITLE = re.compile(r'<h2 class="entry-title">\s*<a href="([^"]+)">(.*?)</a>', re.S)
_SUBTITLE = re.compile(r'<div id="voorstelling-titel">(.*?)</div>', re.S)
_WHEN = re.compile(r'class="published">([^<]*?),\s*(\d{1,2})[:.](\d{2})\s*<')
_STILL = re.compile(r'featured-image[^>]*>\s*<img[^>]*?\ssrc="(https://www\.fulcotheater\.nl/wp-content/uploads/[^"]+)"')
_SYNOPSIS = re.compile(r'post-content-inner[^>]*>\s*<p>(.*?)</p>', re.S)


def parse(page: str, today: date) -> list[Show]:
    shows = []
    for art in page.split('<article id="post-')[1:]:
        title, when = _TITLE.search(art), _WHEN.search(art)
        if not (title and when):
            continue
        day = nl_date(when.group(1), today)
        if not day:
            continue
        raw = text(title.group(2))
        sub = _SUBTITLE.search(art)
        if raw.endswith(":") and sub and text(sub.group(1)):
            raw = f"{raw} {text(sub.group(1))}"
        name, version, flags = tidy_title(raw.rstrip(":"))
        url = htmllib.unescape(title.group(1))
        still, synopsis = _STILL.search(art), _SYNOPSIS.search(art)
        shows.append(Show(name, f"{day}T{int(when.group(2)):02d}:{when.group(3)}", url, url, version, flags,
                          still=still.group(1) if still else "", synopsis=text(synopsis.group(1)) if synopsis else ""))
    return shows


def fetch(http, today: date) -> list[Show]:
    shows = []
    for url in PAGES:
        r = http.get(url)
        r.raise_for_status()
        if '<article id="post-' not in r.text:
            raise ValueError(f"no articles on {url}")
        shows += parse(r.text, today)
    return shows
