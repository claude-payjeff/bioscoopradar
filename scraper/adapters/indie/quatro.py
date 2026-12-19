"""Quatro Cinema Heerlen: quatrocinema.nl/films/ lists ten days as accordion sections."""
from __future__ import annotations

import re
from datetime import date, timedelta

from .base import Show, nl_date, text, tidy_title

CINEMA_ID = "quatro-cinema-heerlen"
URL = "https://www.quatrocinema.nl/films/"

_SECTION = re.compile(r'<a class="accordion-section-title[^"]*" href="#accordion-\d+">(.*?)</a>', re.S)
_ROW = re.compile(
    r"<div class='row'>\s*<a href='([^']+)'><img[^>]*src=\"([^\"]+)\"[^>]*></a>\s*"
    r'<div class="programma_title"><h3><a [^>]*>(.*?)</a></h3><p>([^<]*)</p>', re.S)
_TIME = re.compile(r"\b(\d{1,2}):(\d{2})\b")


def parse(page: str, today: date) -> list[Show]:
    shows = []
    sections = list(_SECTION.finditer(page))
    for i, sec in enumerate(sections):
        label = text(sec.group(1)).lower()
        day = (today.isoformat() if label.startswith("vandaag")
               else (today + timedelta(days=1)).isoformat() if label == "morgen" else nl_date(label, today))
        if not day:
            continue
        block = page[sec.end(): sections[i + 1].start() if i + 1 < len(sections) else len(page)]
        for film_url, poster, raw_title, times in _ROW.findall(block):
            title, version, flags = tidy_title(raw_title)
            for h, m in _TIME.findall(times):
                shows.append(Show(title, f"{day}T{int(h):02d}:{m}", film_url, film_url, version, flags, poster))
    return shows


def fetch(http, today: date) -> list[Show]:
    r = http.get(URL)
    r.raise_for_status()
    return parse(r.text, today)
