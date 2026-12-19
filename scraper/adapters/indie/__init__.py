"""Small independent cinemas, each with its own website and no shared ticketing platform.

One parser per site (see the modules in this package), all reported as one source so a
week without films at one small venue does not mark the whole source as broken. A site
that fails is listed in result.failed, and the runner keeps its previous screenings.
About 25 requests a night in all (Castellum needs one page per day; Wesopa one per coming event).
"""
from __future__ import annotations

from ...common import PoliteSession, Screening, SourceResult, slugify, today_nl, window
from . import castellum, decirkel, demuze, filmhuisgouda, forumsittard, lingefilm, meerpaal, nieuwekolk, quatro, rkzbios, roden, texel, wesopa, zevenskoop
from .base import HEADERS, Show

SITES = [quatro, forumsittard, filmhuisgouda, lingefilm, zevenskoop, castellum, nieuwekolk, roden, decirkel, texel,
         demuze, rkzbios, meerpaal, wesopa]


def add_shows(cinema_id: str, shows: list[Show], days: set, result: SourceResult) -> int:
    dubbed = {slugify(s.title) for s in shows if s.version == "NL"}
    count, seen = 0, set()
    for s in shows:
        if s.start[:10] not in days or not s.title:
            continue
        ref = f"{cinema_id}#{slugify(s.title)}"
        if ref not in result.films:
            result.films[ref] = {
                "title": s.title,
                "originalTitle": "",
                "kijkwijzer": s.kijkwijzer,
                "runtime": None,
                "genres": list(s.genres),
                "synopsis": s.synopsis,
                "poster": s.poster,
                "director": "",
                "releaseDate": "",
                "isKids": s.kids,
                "url": s.film_url or s.url,
            }
        film = result.films[ref]
        film["isKids"] = film["isKids"] or s.kids
        film["poster"] = film["poster"] or s.poster
        version = s.version or ("OV" if slugify(s.title) in dubbed else "")
        if (ref, s.start, version) in seen:
            continue
        seen.add((ref, s.start, version))
        result.cinemas.setdefault(cinema_id, {"name": cinema_id, "registryId": cinema_id})
        result.screenings.append(Screening(ref, cinema_id, s.start, version, s.url, tuple(s.flags)))
        count += 1
    return count


def fetch() -> SourceResult:
    result = SourceResult("indie")
    http = PoliteSession(min_interval=1.0, headers=HEADERS)
    days, today = set(window()), today_nl()
    for site in SITES:
        try:
            add_shows(site.CINEMA_ID, site.fetch(http, today), days, result)
        except Exception as e:  # noqa: BLE001
            result.failed.add(site.CINEMA_ID)
            result.errors.append(f"{site.CINEMA_ID}: {type(e).__name__}: {e}")
    result.requests = http.count
    return result
