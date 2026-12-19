"""RSB Cinemas: five independent cinemas on one shared website platform.

Each site (Next.js, data from backend.rsbcinemas.nl) renders its whole
programme into the /filmprogramma page as React Server Component data: every
film with its shows per day (start time, 3D, booking link) and the film's
details (Kijkwijzer, genres, runtime, kids flag, Dutch-spoken marker). So one
page request per cinema is the whole programme.
"""
from __future__ import annotations

import json
import re

from ..common import PoliteSession, Screening, SourceResult, normalize_genres, window

# site -> registry id (data/cinemas.json). The platform has no public list of its cinemas.
SITES = {
    "https://www.cinelounge.nl": "cinelounge-houten",
    "https://www.cinetwins.nl": "cine-twins-malden",
    "https://www.taketen.nl": "take-ten-uden",
    "https://www.cinemagold.nl": "cinema-gold-veldhoven",
    "https://www.cinemaroma.nl": "cinema-roma-wijchen",
}
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; bioscoopradar/0.2; +https://github.com/claude-payjeff/bioscoopradar)",
    "Accept": "text/html",
    "Accept-Language": "nl-NL,nl;q=0.9",
}
# The chunk is a JSON string literal; match it as one so escaped quotes inside don't end it early.
_RSC_CHUNK = re.compile(r'self\.__next_f\.push\(\[1,"((?:[^"\\]|\\.)*)"\]\)', re.S)
_NL_SPOKEN = re.compile(r"\s*\((?:nederlands gesproken|nl)\)\s*$", re.I)
_AGE_SUFFIX = re.compile(r"\s*\(\d{1,2}\+\)\s*$")
# Programme series written in front of the film title: "Senioren Cinema: The Debut".
_SERIES = re.compile(r"^(?:senioren cinema|kleuter vroege vogel|arthouse avond|docu op het doek|ladies night|"
                     r"vroege vogel|peuter ?film|baby ?bios|filmclub|preview)\s*:\s*", re.I)


def rsc_text(html: str) -> str:
    """The page's React Server Component payload, unescaped."""
    return "".join(json.loads(f'"{c}"') for c in _RSC_CHUNK.findall(html))


def programme(html: str) -> list[dict]:
    """Every film object with a 'days' schedule in the page."""
    text = rsc_text(html)
    decoder = json.JSONDecoder()
    films, seen = [], set()
    for m in re.finditer(r'"movie_url"\s*:\s*"', text):
        start = text.rfind('{"id"', 0, m.start())
        if start < 0:
            continue
        try:
            obj, _ = decoder.raw_decode(text, start)
        except ValueError:
            continue
        if isinstance(obj.get("days"), dict) and obj.get("id") not in seen:
            seen.add(obj["id"])
            films.append(obj)
    return films


def film_title(raw: str) -> tuple[str, str]:
    """'Senioren Cinema: Violette' -> ('Violette', ''); 'Angry Birds 3 (Nederlands gesproken)' -> ('Angry Birds 3', 'NL')."""
    title = (raw or "").strip()
    version = ""
    if _NL_SPOKEN.search(title):
        title, version = _NL_SPOKEN.sub("", title), "NL"
    title = _AGE_SUFFIX.sub("", title)
    title = _SERIES.sub("", title)
    if _NL_SPOKEN.search(title):
        title, version = _NL_SPOKEN.sub("", title), "NL"
    return title.strip(), version


def kijkwijzer(rating: str | None) -> str | None:
    """'Grof Taalgebruik,Eng,12,Geweld' -> '12'; 'Alle Leeftijden' -> 'AL'; '9 jaar' -> '9'."""
    for token in (rating or "").split(","):
        token = token.strip().lower()
        if token.startswith("alle leeftijden"):
            return "AL"
        m = re.fullmatch(r"(\d{1,2})(?:\s*jaar)?", token)
        if m and m.group(1) in ("6", "9", "12", "14", "16", "18"):
            return m.group(1)
    return None


def runtime_minutes(value: str | None) -> int | None:
    m = re.fullmatch(r"(\d+):(\d{2})(?::\d{2})?", value or "")
    return int(m.group(1)) * 60 + int(m.group(2)) if m else None


def version_of(title_version: str, categories: str | None) -> str:
    if title_version:
        return title_version
    cat = (categories or "").lower()
    if "nederlandstalig" in cat or "nederlands gesproken" in cat:
        return "NL"
    if "engelstalig" in cat or "ondertiteld" in cat:
        return "OV"
    return ""


def add_programme(site: str, cinema_id: str, films: list[dict], days: set, result: SourceResult):
    for f in films:
        for day, info in (f.get("days") or {}).items():
            if day not in days:
                continue
            for s in (info or {}).get("shows") or []:
                movie = s.get("kts_movie") or {}
                start = (s.get("start_time") or "").replace(" ", "T")[:16]
                if start[:10] not in days:
                    continue
                title, title_version = film_title(movie.get("movie_title") or f.get("movie_title") or "")
                film_ref = f"{site}#{movie.get('movie_slug') or f.get('id')}"
                if film_ref not in result.films:
                    genres = normalize_genres(g.strip() for g in (movie.get("genre") or "").split(" - "))
                    plot = (movie.get("plot_short") or "").strip()
                    result.films[film_ref] = {
                        "title": title,
                        "originalTitle": "",
                        "kijkwijzer": kijkwijzer(movie.get("rating")),
                        "runtime": runtime_minutes(movie.get("run_time")),
                        "genres": genres,
                        "synopsis": plot if len(plot) <= 400 else plot[:397].rsplit(" ", 1)[0] + "…",
                        "poster": movie.get("movie_image") or "",
                        "director": movie.get("director") or "",
                        "releaseDate": "",
                        "isKids": bool(movie.get("kids")),
                        "url": site + (f.get("movie_url") or movie.get("movie_url") or ""),
                    }
                version = version_of(title_version, movie.get("categories"))
                flags = ("3D",) if s.get("three_d") else ()
                url = s.get("reservation_url") or result.films[film_ref]["url"]
                result.screenings.append(Screening(film_ref, cinema_id, start, version, url, flags))


def fetch() -> SourceResult:
    result = SourceResult("rsb")
    http = PoliteSession(min_interval=1.0, headers=HEADERS)
    days = set(window())
    for site, cinema_id in SITES.items():
        try:
            r = http.get(f"{site}/filmprogramma")
            r.raise_for_status()
            films = programme(r.text)
            if not films:
                result.failed.add(cinema_id)
                result.errors.append(f"{cinema_id}: no programme found in the page (layout changed?)")
                continue
            result.cinemas[cinema_id] = {"name": cinema_id, "registryId": cinema_id}
            add_programme(site, cinema_id, films, days, result)
        except Exception as e:  # noqa: BLE001
            result.failed.add(cinema_id)
            result.errors.append(f"{cinema_id}: {type(e).__name__}: {e}")
    result.requests = http.count
    return result
