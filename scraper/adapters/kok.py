"""Kok CinemaxX: Harderwijk and Lelystad.

Each cinema's programme page (kokcinemaxx.nl/films/<town>/) carries every coming show
as schema.org ScreeningEvent data (JSON-LD): film, start time and ticket link. The
visible page only shows today, but the structured data covers the whole programme,
so one request per cinema is enough.
"""
from __future__ import annotations

import html as htmllib
import json
import re

from ..common import PoliteSession, Screening, SourceResult, clean_title, slugify, window

SITE = "https://www.kokcinemaxx.nl"
CINEMAS = {
    f"{SITE}/films/harderwijk/": "kok-cinemaxx-harderwijk",
    f"{SITE}/films/lelystad/": "kok-cinemaxx-lelystad",
}
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; bioscoopradar/0.2; +https://github.com/claude-payjeff/bioscoopradar)",
    "Accept": "text/html",
    "Accept-Language": "nl-NL,nl;q=0.9",
}
_JSONLD = re.compile(r'<script type="application/ld\+json"[^>]*>(.*?)</script>', re.S)
_FORMAT = re.compile(r"\s+(2D|3D)\s*$", re.I)
_LABEL = re.compile(r"\s*\((?:filmtheater|filmhuis)\)\s*$", re.I)
_SERIES = re.compile(r"^(?:peuter- en kleuterbios|kleuterbios|ladiesnight|ladies night|seniorenbios|poolse film:)\s*:?\s*", re.I)


def screening_events(page: str) -> list[dict]:
    """Every schema.org ScreeningEvent in the page's JSON-LD blocks."""
    found = []

    def walk(node):
        if isinstance(node, list):
            for item in node:
                walk(item)
        elif isinstance(node, dict):
            if node.get("@type") == "ScreeningEvent":
                found.append(node)
            elif "@graph" in node:
                walk(node["@graph"])

    for block in _JSONLD.findall(page):
        try:
            walk(json.loads(block))
        except ValueError:
            continue
    return found


def film_title(raw: str) -> tuple[str, str, bool]:
    """'Angry Birds 3 (NL) 3D' -> ('Angry Birds 3', 'NL', True)."""
    title = htmllib.unescape(raw or "").replace("\u2019", "'").strip()
    m = _FORMAT.search(title)
    is_3d = bool(m and m.group(1).upper() == "3D")
    if m:
        title = title[: m.start()]
    title = _SERIES.sub("", _LABEL.sub("", title.strip()))
    title, version = clean_title(title)
    return title.strip(), version, is_3d


def plain(text: str) -> str:
    return re.sub(r"\s+", " ", htmllib.unescape(re.sub(r"<[^>]+>", " ", text or ""))).strip()


def add_events(events: list[dict], cinema_id: str, days: set, result: SourceResult):
    parsed = [(e, *film_title((e.get("workPresented") or {}).get("name") or e.get("name") or "")) for e in events]
    # A title listed both bare and with "(NL)" means the bare one is the original version.
    dubbed = {slugify(title) for _, title, version, _ in parsed if version == "NL"}
    for e, title, version, is_3d in parsed:
        start = (e.get("startDate") or "")[:16]
        if start[:10] not in days or e.get("eventStatus", "").endswith(("EventCancelled", "EventPostponed")):
            continue
        if not version and slugify(title) in dubbed:
            version = "OV"
        movie = e.get("workPresented") or {}
        ref = f"{SITE}#{slugify(title)}"  # one film for its 2D, 3D and NL/OV listings
        if ref not in result.films:
            synopsis = plain(movie.get("description") or e.get("description") or "")
            director = movie.get("director") or {}
            result.films[ref] = {
                "title": title,
                "originalTitle": "",
                "kijkwijzer": None,
                "runtime": None,
                "genres": [],
                "synopsis": synopsis if len(synopsis) <= 400 else synopsis[:397].rsplit(" ", 1)[0] + "…",
                "poster": movie.get("image") or e.get("image") or "",
                "director": director.get("name", "") if isinstance(director, dict) else "",
                "releaseDate": "",
                "isKids": False,
                "url": movie.get("url") or SITE,
            }
        result.cinemas.setdefault(cinema_id, {"name": cinema_id, "registryId": cinema_id})
        result.screenings.append(Screening(ref, cinema_id, start, version, e.get("url") or result.films[ref]["url"],
                                           ("3D",) if is_3d else ()))


def fetch() -> SourceResult:
    result = SourceResult("kok")
    http = PoliteSession(min_interval=1.0, headers=HEADERS)
    days = set(window())
    for url, cinema_id in CINEMAS.items():
        try:
            r = http.get(url)
            r.raise_for_status()
            events = screening_events(r.text)
            if not events:
                result.errors.append(f"{cinema_id}: no ScreeningEvent data in the page (layout changed?)")
                continue
            add_events(events, cinema_id, days, result)
        except Exception as e:  # noqa: BLE001
            result.errors.append(f"{cinema_id}: {type(e).__name__}: {e}")
    result.requests = http.count
    return result
