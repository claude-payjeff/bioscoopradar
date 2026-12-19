"""RKZ Bios Groningen: rkzbios.nl, a one-screen cinema whose page data lists the current films and dates."""
from __future__ import annotations

import json
import re
from datetime import date, datetime
from urllib.parse import quote

from ...common import TZ
from .base import Show, tidy_title

CINEMA_ID = "rkz-bios-groningen"
SITE = "https://rkzbios.nl"
MEDIA = "https://rkzbiosapi.jimboplatform.nl"  # images are served by the CMS host

_NEXT = re.compile(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.S)


def version_of(spoken: str) -> str:
    """'Nederlands' -> NL; any other spoken language (subtitled) -> OV."""
    spoken = (spoken or "").strip().lower()
    if spoken.startswith("nederlands"):
        return "NL"
    return "OV" if spoken else ""


def parse(page: str, today: date) -> list[Show]:
    m = _NEXT.search(page)
    if not m:
        return []
    props = json.loads(m.group(1)).get("props", {}).get("pageProps", {})
    movies = (props.get("activeMovies") or {}).get("items") or []
    shows = []
    for movie in movies:
        name, version, flags = tidy_title(movie.get("title") or "")
        version = version or version_of(movie.get("spokenLanguage"))
        film_url = f"{SITE}/movie/{quote(name.replace(' ', '-'))}/{movie.get('id')}"
        poster = ((movie.get("moviePoster") or {}).get("meta") or {}).get("download_url") or ""
        for d in movie.get("movieDates") or []:
            if d.get("is_passed"):
                continue
            try:
                start = datetime.fromisoformat(d["date"]).astimezone(TZ).strftime("%Y-%m-%dT%H:%M")
            except (KeyError, ValueError):
                continue
            ticket = (f"{SITE}/tickets?movieId={movie.get('id')}&movieDateId={d.get('id')}"
                      f"&nrOfSeats=1&movieTitle={quote(name)}")
            shows.append(Show(name, start, ticket, film_url, version, flags,
                              MEDIA + poster if poster.startswith("/") else poster))
    return shows


def fetch(http, today: date) -> list[Show]:
    r = http.get(SITE + "/")
    r.raise_for_status()
    return parse(r.text, today)
