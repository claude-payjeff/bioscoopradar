"""Cinecittà Tilburg: the agenda on cinecittatilburg.nl reads its own JSON feeds.

  GET /rest-api/v1/agenda/days/                          -> the days with screenings
  GET /rest-api/v1/wordpress-integration/shows/?day=D    -> that day's screenings: start, film
                                                            (movie_sync_id) and a direct ticket link
  GET /wp-json/wp/v2/movie?movie_sync_id=N&lang=nl       -> the film: title, languages, age rating, poster
One request for the days, one per day in the window and one per film (about 35 a night).
Cineville lists Cinecittà too, but without ticket links, so cineville.OWN_SITE skips it there.
"""
from __future__ import annotations

import html as htmllib
from datetime import date, timedelta

from ...common import DAYS_AHEAD, ENGLISH_SUBS, normalize_kijkwijzer
from .base import Show, text, tidy_title

CINEMA_ID = "cinecitta-tilburg"
SITE = "https://cinecittatilburg.nl"
DAYS = SITE + "/rest-api/v1/agenda/days/"
SHOWS = SITE + "/rest-api/v1/wordpress-integration/shows/?day={}"
MOVIE = (SITE + "/wp-json/wp/v2/movie?movie_sync_id={}&lang=nl"
         "&_fields=title,link,classification,language_spoken,language_subtitles,short_description,flyer_image,type")
KIDS_TYPES = {"kids", "children", "kinderfilm", "family"}


def languages(value: str) -> set:
    return {x.strip().upper() for x in (value or "").replace("/", ",").split(",") if x.strip()}


def version_of(movie: dict) -> str:
    spoken, subs = languages(movie.get("language_spoken")), languages(movie.get("language_subtitles"))
    if spoken == {"NL"}:
        return "NL"
    if spoken and "NL" not in spoken:
        return "OV"
    if subs == {"NL"} and spoken != {"NL"}:
        return "OV"
    return ""


def make_shows(shows: list, movies: dict) -> list[Show]:
    out = []
    for s in shows:
        movie = movies.get(str(s.get("movie_sync_id") or ""))
        start = (s.get("start") or "")[:16]
        if not movie or len(start) != 16:
            continue
        title, version, flags = tidy_title(htmllib.unescape((movie.get("title") or {}).get("rendered") or ""))
        if languages(movie.get("language_subtitles")) & {"EN", "ENG"}:
            flags = (*flags, ENGLISH_SUBS)
        film_url = movie.get("link") or SITE
        ticket = s.get("ticket_url") or s.get("order_url") or ""
        url = ticket if s.get("available_online") and ticket.startswith("https://") else film_url
        out.append(Show(title, start, url, film_url, version or version_of(movie), flags,
                        movie.get("flyer_image") or "", (movie.get("type") or "").lower() in KIDS_TYPES,
                        normalize_kijkwijzer(movie.get("classification")),
                        text(movie.get("short_description") or "")[:300]))
    return out


def fetch(http, today: date) -> list[Show]:
    last = today + timedelta(days=DAYS_AHEAD - 1)
    r = http.get(DAYS)
    r.raise_for_status()
    days = [d for d in r.json() if today.isoformat() <= str(d) <= last.isoformat()]
    shows = []
    for d in days:
        r = http.get(SHOWS.format(d))
        r.raise_for_status()
        shows += r.json()
    movies = {}
    for sync_id in sorted({str(s.get("movie_sync_id")) for s in shows if s.get("movie_sync_id")}):
        r = http.get(MOVIE.format(sync_id))
        r.raise_for_status()
        found = r.json()
        if found:
            movies[sync_id] = found[0]
    return make_shows(shows, movies)
