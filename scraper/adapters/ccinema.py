"""C-Cinema: three cinemas in West-Brabant (Bergen op Zoom, Etten-Leur, Roosendaal).

Their website is a Nuxt app on a public JSON API (api.c-cinema.nl). One request,
/api/movies with the shows included, returns every film with all its future shows,
each with its cinema and ticket link. The API is slow to build that answer (about a
minute), so it is asked once a night with a long timeout.
"""
from __future__ import annotations

import re

from ..common import (ENGLISH_SUBS, youtube_id, PoliteSession, Screening, SourceResult, clean_title, normalize_genres, normalize_kijkwijzer,
                      slugify, window)
from .cineville import local_start, plain_text

API = "https://api.c-cinema.nl/api/movies?include=shows,shows.venue,genres,classifications,media"
SITE = "https://www.c-cinema.nl"
CINEMAS = {
    "bergen-op-zoom": "c-cinema-kiek-in-de-pot-bergen-op-zoom",
    "etten-leur": "c-cinema-etten-leur",
    "roosendaal": "c-cinema-roosendaal",
}
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; bioscoopradar/0.2; +https://github.com/claude-payjeff/bioscoopradar)",
    "Accept": "application/json",
}
_FORMAT = re.compile(r"\s*-?\s*\b(2D|3D)\s*$", re.I)
# Programme series in front of the title: "C-Cine+ 500 Miles", "Kleuterbios: Fien en Teun ...".
_SERIES = re.compile(r"^(?:c-cine\+|kleuterbios:|ladiesnight:|ladies night:|seniorenbios:|filmclub:)\s*", re.I)


def film_title(raw: str) -> tuple[str, str, bool]:
    """'Angry Birds 3 - 3D' -> ('Angry Birds 3', '', True); "Disney's Hexed (NL) - 2D" -> ("Disney's Hexed", 'NL', False)."""
    title = (raw or "").strip()
    m = _FORMAT.search(title)
    is_3d = bool(m and m.group(1).upper() == "3D")
    if m:
        title = title[: m.start()]
    title = _SERIES.sub("", title.strip())
    title, version = clean_title(title)
    return title.strip(), version, is_3d


def version_of(title_version: str, spoken: str | None, subtitles: str | None) -> str:
    if title_version:
        return title_version
    langs = {s.strip().lower() for s in (spoken or "").split(",") if s.strip()}
    subs = (subtitles or "").lower()
    if langs == {"nederlands"} and not subs:
        return "NL"
    if langs and "nederlands" not in langs:
        return "OV"
    if not langs and "ondertiteld" in subs:
        return "OV"
    return ""


def poster_of(film: dict) -> str:
    for media in film.get("media") or []:
        if media.get("type") == "poster":
            return (media.get("urls") or {}).get("small") or ""
    return ""


def kijkwijzer_of(film: dict) -> str | None:
    for c in film.get("classifications") or []:
        k = normalize_kijkwijzer(c.get("code")) if re.fullmatch(r"AL|\d+", c.get("code") or "") else None
        if k:
            return k
    return None


def add_films(films: list[dict], days: set, result: SourceResult):
    for f in films:
        title, title_version, is_3d = film_title(f.get("name") or "")
        version = version_of(title_version, f.get("spokenLanguages"), f.get("subtitles"))
        english_subs = "engels" in (f.get("subtitles") or "").lower()
        url = f"{SITE}/films/{f.get('slug')}"
        ref = f"{SITE}#{slugify(title)}"  # one film for its 2D and 3D listings
        for s in f.get("shows") or []:
            if s.get("isDeleted") or not s.get("startsAt"):
                continue
            cinema_id = CINEMAS.get(((s.get("venue") or {}).get("slug")) or "")
            start = local_start(s["startsAt"])
            if not cinema_id or start[:10] not in days:
                continue
            if ref not in result.films:
                synopsis = plain_text(f.get("description") or "")
                result.films[ref] = {
                    "title": title,
                    "originalTitle": "",
                    "kijkwijzer": kijkwijzer_of(f),
                    "runtime": f.get("runtime") or None,
                    "genres": normalize_genres(g.get("name") for g in f.get("genres") or []),
                    "synopsis": synopsis if len(synopsis) <= 400 else synopsis[:397].rsplit(" ", 1)[0] + "…",
                    "poster": poster_of(f),
                    "director": f.get("director") or "",
                    "releaseDate": (f.get("releaseDate") or "")[:10],
                    "isKids": bool(f.get("kids")),
                    "url": url,
                    "trailer": youtube_id(f.get("trailer")),
                }
            elif f.get("kids"):
                result.films[ref]["isKids"] = True
            result.cinemas.setdefault(cinema_id, {"name": cinema_id, "registryId": cinema_id})
            result.screenings.append(Screening(ref, cinema_id, start, version, s.get("ticketUrl") or url,
                                               (("3D",) if is_3d else ()) + ((ENGLISH_SUBS,) if english_subs else ())))


def fetch() -> SourceResult:
    result = SourceResult("ccinema")
    http = PoliteSession(min_interval=1.0, headers=HEADERS)
    try:
        r = http.get(API, timeout=(20, 300))
        r.raise_for_status()
        films = r.json().get("data") or []
        add_films(films, set(window()), result)
        missing = set(CINEMAS.values()) - set(result.cinemas)
        if missing:
            result.errors.append(f"no shows for {', '.join(sorted(missing))}")
    except Exception as e:  # noqa: BLE001
        result.errors.append(f"{type(e).__name__}: {e}")
    result.requests = http.count
    return result
