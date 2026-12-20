"""Filmhuis Dieren: filmhuisdieren.nl/index/2/agenda.html, every coming screening.

Each entry is a small table: film page link, poster, title in capitals with a suffix
such as " - MATINEE" or " - familiefilm", "ZO 20 DECEMBER | 14:30" and Kijkwijzer icons.
"""
from __future__ import annotations

import html as htmllib
import re
from datetime import date

from .base import Show, nl_date, text, tidy_title

CINEMA_ID = "filmhuis-dieren"
URL = "https://www.filmhuisdieren.nl/index/2/agenda.html"

_ENTRY = re.compile(r'class="agenda_cover"(.*?)(?=class="agenda_cover"|$)', re.S)
_LINK = re.compile(r'<a href="([^"]+/filminformatie/[^"]+)"[^>]*><h3>(.*?)</h3>', re.S)
_WHEN = re.compile(r'<span\s+style="color: #FDC300;">\s*([^<|]+?)\s*\|\s*(\d{1,2})[:.](\d{2})', re.S)
_IMAGE = re.compile(r'<img src="([^"]+)"')
_KIJKWIJZER = re.compile(r"/kijkwijzer/kijkw(al|\d{1,2})\.png", re.I)
# " - MATINEE", " - familiefilm", " - KNITFLIX MATINEE", " - GRATIS JUBILEUMFILM"
_SUFFIX = re.compile(r"\s+-\s+[\w ]*?\b(matinee|familiefilm|kinderfilm|jeugdfilm|jubileumfilm|filmclub)\s*$", re.I)


def smart_case(title: str) -> str:
    """'SENSE AND SENSIBILITY' -> 'Sense and Sensibility'; mixed-case titles stay as they are."""
    if title != title.upper():
        return title
    small = {"and", "of", "the", "a", "an", "in", "on", "to", "de", "het", "een", "en", "van", "la", "le", "les", "du"}
    words = title.lower().split()
    return " ".join(w if i and w in small else w[:1].upper() + w[1:] for i, w in enumerate(words))


def parse(page: str, today: date) -> list[Show]:
    shows = []
    for entry in _ENTRY.findall(page):
        link, when = _LINK.search(entry), _WHEN.search(entry)
        if not (link and when):
            continue
        day = nl_date(text(when.group(1)), today)
        if not day:
            continue
        raw = text(link.group(2))
        suffix = _SUFFIX.search(raw)
        name, version, flags = tidy_title(smart_case(_SUFFIX.sub("", raw)))
        url = htmllib.unescape(link.group(1)).replace(" ", "%20")
        image, age = _IMAGE.search(entry), _KIJKWIJZER.search(entry)
        shows.append(Show(name, f"{day}T{int(when.group(2)):02d}:{when.group(3)}", url, url, version, flags,
                          htmllib.unescape(image.group(1)) if image else "",
                          kids=bool(suffix and suffix.group(1).lower() in ("familiefilm", "kinderfilm", "jeugdfilm")),
                          kijkwijzer=age.group(1).upper() if age else None))
    return shows


def fetch(http, today: date) -> list[Show]:
    r = http.get(URL)
    r.raise_for_status()
    return parse(r.text, today)
