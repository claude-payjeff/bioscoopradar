"""Shared pieces for the small single-cinema sites."""
from __future__ import annotations

import html as htmllib
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date

from ...common import clean_title

HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; bioscoopradar/0.2; +https://github.com/claude-payjeff/bioscoopradar)",
    "Accept": "text/html,application/json",
    "Accept-Language": "nl-NL,nl;q=0.9",
}


@dataclass
class Show:
    title: str
    start: str                 # local time, "YYYY-MM-DDTHH:MM"; or only "YYYY-MM-DD" for a film further ahead
                               # whose time is on its own page: counted by the health check, never listed
    url: str = ""              # ticket link, else the film page
    film_url: str = ""
    version: str = ""          # "NL", "OV" or "" (unknown)
    flags: tuple = ()
    poster: str = ""
    kids: bool = False
    kijkwijzer: str | None = None
    synopsis: str = ""
    genres: list = field(default_factory=list)
    still: str = ""            # a wide picture from the film, used when no source has a poster


MONTHS = {
    "jan": 1, "januari": 1, "feb": 2, "februari": 2, "mrt": 3, "maart": 3, "mar": 3, "apr": 4, "april": 4,
    "mei": 5, "jun": 6, "juni": 6, "jul": 7, "juli": 7, "aug": 8, "augustus": 8, "sep": 9, "sept": 9,
    "september": 9, "okt": 10, "oktober": 10, "oct": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}
_DAY_MONTH = re.compile(r"(\d{1,2})\s+([a-z]+)\.?(?:\s+(\d{4}))?", re.I)


def text(s: str) -> str:
    """Tags stripped, entities decoded, whitespace collapsed."""
    return re.sub(r"\s+", " ", htmllib.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def nl_date(label: str, today: date) -> str:
    """'zaterdag 19 december', '20 DEC', 'Morgen 20 dec' -> '2026-12-20'.

    Without a year, the date is taken in the year that puts it nearest after today
    (a programme can list the next weeks, not last year)."""
    m = _DAY_MONTH.search(label or "")
    if not m or m.group(2).lower() not in MONTHS:
        return ""
    day, month = int(m.group(1)), MONTHS[m.group(2).lower()]
    year = int(m.group(3)) if m.group(3) else today.year
    try:
        d = date(year, month, day)
        if not m.group(3) and (d - today).days < -60:
            d = date(year + 1, month, day)
    except ValueError:
        return ""
    return d.isoformat()


_TAGS = [
    (re.compile(r"\s*\((?:nederlands gesproken|nl[- ]versie|nederlandse versie)\)", re.I), "NL"),
    (re.compile(r"\s*\((?:ov[- ]versie|originele versie|engels gesproken)\)", re.I), "OV"),
    (re.compile(r"\s+NL$"), "NL"),
    (re.compile(r"\s+OV$"), "OV"),
]
_NOISE = re.compile(r"\s*\((?:\d{1,2}\s*(?:\+|jr\.?|jaar)|avond|matinee|middag|ochtend)\)", re.I)
_3D = re.compile(r"\s*\b3D\b", re.I)
_2D = re.compile(r"\s*\b2D\b", re.I)


def tidy_title(raw: str) -> tuple[str, str, tuple]:
    """'Hexed (Nederlands gesproken)' -> ('Hexed', 'NL', ()); 'Angry Birds 3 NL' -> ('Angry Birds 3', 'NL', ())."""
    title = unicodedata.normalize("NFKC", text(raw)).replace("\u2019", "'")   # NFKC: "Knuﬀel" -> "Knuffel"
    version = ""
    for pattern, v in _TAGS:
        if pattern.search(title):
            version = version or v
            title = pattern.sub("", title)
    title = _NOISE.sub("", title)
    flags = ("3D",) if _3D.search(title) else ()
    title = _2D.sub("", _3D.sub("", title))
    title, v = clean_title(title.strip(" -"))
    return title.strip(" -"), version or v, flags
