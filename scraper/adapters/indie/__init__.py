"""Small independent cinemas, each with its own website and no shared ticketing platform.

One parser per site (see the modules in this package), all reported as one source so a
week without films at one small venue does not mark the whole source as broken. A site
that fails is listed in result.failed, and the runner keeps its previous screenings.
About 150 requests a night in all, a second apart (Castellum, Omniversum and Amphion need one per day; TicketUnie
venues one per coming event, De Hofnar one per film playing this week; De Pul, De Molenberg, DRU and Denekamp one per
film in the coming week). Theatres on a shared platform (TicketUnie, Peppered, itix, Stager, Active Tickets) are one
module each.
"""
from __future__ import annotations

from ...common import PoliteSession, Screening, SourceResult, slugify, today_nl, window
from . import (activetickets, amphion, cameo, castellum, cinecitta, cpunt, decirkel, demuze, denekamp, depul, despiegel, deweijer, dieren, dru,
               eci, filmhuisgouda, forumsittard, fulco, hetdoek, hofnar, itix, kappen, kattendans, koornbeurs, lingefilm, meerpaal, melkweg,
               molenberg, nieuwekolk, nienoord, oldenzaal, omniversum, oosterbeek, peppered, postkantoor, quatro, rkzbios, roden, ruchte, scagon,
               stager, texel, ticketunie, ventilator, veur, zevenskoop, zwartedoos)
from .base import HEADERS, Show

SITES = [quatro, forumsittard, filmhuisgouda, lingefilm, zevenskoop, castellum, nieuwekolk, roden, decirkel, texel,
         demuze, rkzbios, meerpaal, omniversum, despiegel, oosterbeek,
         nienoord, melkweg, zwartedoos, ventilator, cameo, hofnar, scagon, veur, eci, dieren, cpunt, hetdoek, amphion, oldenzaal, cinecitta,
         deweijer, fulco, postkantoor, depul, molenberg, koornbeurs, ruchte, kappen, dru, denekamp, kattendans,
         *ticketunie.VENUES, *peppered.VENUES, *itix.VENUES, *stager.VENUES, *activetickets.VENUES]


def add_shows(cinema_id: str, shows: list[Show], days: set, result: SourceResult) -> int:
    dubbed = {slugify(s.title) for s in shows if s.version == "NL"}
    count, seen = 0, set()
    for s in shows:
        if s.start[:10] not in days or len(s.start) < 16 or not s.title:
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
                "still": s.still,
                "director": "",
                "releaseDate": "",
                "isKids": s.kids,
                "url": s.film_url or s.url,
            }
        film = result.films[ref]
        film["isKids"] = film["isKids"] or s.kids
        film["poster"] = film["poster"] or s.poster
        film["still"] = film["still"] or s.still
        version = s.version or ("OV" if slugify(s.title) in dubbed else "")
        if (ref, s.start, version) in seen:
            continue
        seen.add((ref, s.start, version))
        result.cinemas.setdefault(cinema_id, {"name": cinema_id, "registryId": cinema_id})
        result.screenings.append(Screening(ref, cinema_id, s.start, version, s.url, tuple(s.flags)))
        count += 1
    return count


def module_path(site) -> str:
    """The file that parses this site: its own module, or the shared platform module of a Venue."""
    name = getattr(site, "__name__", None) or type(site).__module__
    return name.replace(".", "/") + ".py"


def fetch() -> SourceResult:
    result = SourceResult("indie")
    http = PoliteSession(min_interval=1.0, headers=HEADERS)
    days, today = set(window()), today_nl()
    for site in SITES:
        before, bot_before = http.count, http.bot_checks
        detail = {"module": module_path(site), "parsed": 0, "inWindow": 0, "error": ""}
        try:
            shows = site.fetch(http, today)
            detail["parsed"] = len(shows)
            detail["inWindow"] = add_shows(site.CINEMA_ID, shows, days, result)
            result.cinemas.setdefault(site.CINEMA_ID, {"name": site.CINEMA_ID, "registryId": site.CINEMA_ID})
            result.checked.add(site.CINEMA_ID)
        except Exception as e:  # noqa: BLE001
            result.failed.add(site.CINEMA_ID)
            detail["error"] = f"{type(e).__name__}: {e}"[:300]
            if http.bot_checks > bot_before:  # say so, so the health check files it as blocked, not changed
                detail["error"] = ("bot check: the site answered with a challenge page; " + detail["error"])[:300]
            result.errors.append(f"{site.CINEMA_ID}: {detail['error']}")
        detail["requests"] = http.count - before
        result.sites[site.CINEMA_ID] = detail
    result.requests = http.count
    return result
