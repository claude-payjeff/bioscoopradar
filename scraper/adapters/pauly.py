"""Cinemas with a Webflow site and Pauly ticketing: Industry Cuijk, Cinema Floralis Lisse.

The home page carries the programme as Webflow collection lists marked with
data-cin-* attributes: one list of films (title, poster, languages, Kijkwijzer, runtime,
genres) and lists of showtimes (film slug, date, time, ticket link). One request per cinema.
"""
from __future__ import annotations

import html as htmllib
import re
from datetime import datetime

from ..common import PoliteSession, youtube_id, Screening, SourceResult, clean_title, normalize_genres, normalize_kijkwijzer, window
from .cineville import plain_text

SITES = {
    "https://cuijk.industrybioscoop.nl": "service-bioscoop-industry-cuijk",
    "https://veghel.industrybioscoop.nl": "servicebioscoop-industry-veghel",
    "https://cinemafloralis.nl": "cinema-floralis-lisse",
}
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; bioscoopradar/0.2; +https://github.com/claude-payjeff/bioscoopradar)",
    "Accept": "text/html",
    "Accept-Language": "nl-NL,nl;q=0.9",
}
_ITEM = re.compile(r'(?=<div data-cin-(?:showtime|movie)="1")')
_FIELD = re.compile(r'<div data-cin-field="([a-z-]+)"[^>]*>([^<]*)</div>')
KIDS_LABELS = {"kinderfilm", "kleuterbioscoop", "kids"}


def items(page: str) -> tuple[list[dict], list[dict]]:
    """(films, showtimes), each a dict of the data-cin-field values."""
    films, shows = [], []
    for chunk in _ITEM.split(page):
        if not chunk.startswith('<div data-cin-'):
            continue
        # an item's fields come first; stop before the next list or item
        fields = {k: htmllib.unescape(v).strip() for k, v in _FIELD.findall(chunk[:4000])}
        (shows if chunk.startswith('<div data-cin-showtime') else films).append(fields)
    return films, shows


def day_of(text: str) -> str:
    """'December 19, 2026' -> '2026-12-19'."""
    try:
        return datetime.strptime(text.strip(), "%B %d, %Y").strftime("%Y-%m-%d")
    except ValueError:
        return ""


def version_of(title_version: str, languages: str) -> str:
    if title_version:
        return title_version
    langs = {x.strip().upper() for x in (languages or "").split("|") if x.strip()}
    if langs == {"NL"}:
        return "NL"
    if langs and "NL" not in langs:
        return "OV"
    return ""


def add_programme(site: str, cinema_id: str, films: list[dict], shows: list[dict], days: set, result: SourceResult):
    by_slug = {f.get("slug"): f for f in films if f.get("slug")}
    for s in shows:
        day, time = day_of(s.get("start", "")), s.get("time", "")
        film = by_slug.get(s.get("movie"))
        if not film or day not in days or not re.fullmatch(r"\d{1,2}:\d{2}", time):
            continue
        title, title_version = clean_title(film.get("title", ""))
        ref = f"{site}#{film['slug']}"
        if ref not in result.films:
            synopsis = re.sub(r"\s+", " ", plain_text(re.sub(r"<[^>]+>", " ", film.get("description", "")))).strip()
            labels = {film.get("label", "").lower(), film.get("type", "").lower()}
            result.films[ref] = {
                "title": title,
                "originalTitle": "",
                "kijkwijzer": normalize_kijkwijzer((film.get("rating") or "").split("|")[0]) if film.get("rating") else None,
                "runtime": int(film["duration"]) if film.get("duration", "").isdigit() and film["duration"] != "0" else None,
                "genres": normalize_genres((film.get("genres") or "").split("|")),
                "synopsis": synopsis if len(synopsis) <= 400 else synopsis[:397].rsplit(" ", 1)[0] + "…",
                "poster": film.get("poster", ""),
                "director": "",
                "releaseDate": day_of(film.get("release", "")),
                "isKids": bool(labels & KIDS_LABELS),
                "url": site,
                "trailer": youtube_id(film.get("trailer")),
            }
        result.cinemas.setdefault(cinema_id, {"name": cinema_id, "registryId": cinema_id})
        result.screenings.append(Screening(ref, cinema_id, f"{day}T{time.zfill(5)}",
                                           version_of(title_version, film.get("languages", "")),
                                           s.get("ticket") or site, ()))


def fetch() -> SourceResult:
    result = SourceResult("pauly")
    http = PoliteSession(min_interval=1.0, headers=HEADERS)
    days = set(window())
    for site, cinema_id in SITES.items():
        try:
            r = http.get(site + "/")
            r.raise_for_status()
            films, shows = items(r.text)
            if not shows:
                result.failed.add(cinema_id)
                result.errors.append(f"{cinema_id}: no showtimes in the page (layout changed?)")
                continue
            add_programme(site, cinema_id, films, shows, days, result)
        except Exception as e:  # noqa: BLE001
            result.failed.add(cinema_id)
            result.errors.append(f"{cinema_id}: {type(e).__name__}: {e}")
    result.requests = http.count
    return result
