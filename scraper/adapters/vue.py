"""Vue Cinemas Nederland (20 cinemas).

vuecinemas.nl is a Sitecore/Next.js site. Its own front end:
  1. POST /api/microservice/auth/token          -> anonymous guest token, set as a cookie
  2. GET  /api/microservice/showings/cinemas    -> all cinemas (open, no token needed)
  3. GET  /api/microservice/showings/cinemas/{id}/films?...  -> films with every session
One request per cinema returns its whole programme (about 10 days, plus a few
later special screenings).
"""
from __future__ import annotations

from ..common import (ASSUMED_OV, PoliteSession, Screening, SourceResult, clean_title, looks_like_kids_film,
                      normalize_genres, normalize_kijkwijzer, window)

BASE = "https://www.vuecinemas.nl"
FILMS_PARAMS = {"minEmbargoLevel": 3, "includesSession": "true", "includeSessionAttributes": "true"}
FLAG_NAMES = {"3D": "3D", "DOLBY 3D": "3D", "IMAX": "IMAX", "Dolby Cinema": "Dolby Cinema", "INFINITY VISION": "Infinity Vision"}


def parse_cinemas(payload) -> dict:
    out = {}
    for group in payload.get("result") or []:
        for c in group.get("cinemas") or []:
            out[str(c["cinemaId"])] = {"name": f"Vue {c['cinemaName']}", "city": c["cinemaName"], "chain": "Vue"}
    return out


def session_version(session) -> str:
    langs = {a.get("name") for a in session.get("attributes") or [] if a.get("attributeType") == "Language"}
    # "Nederlandse Versie" = Dutch spoken (dubbed or a Dutch film). "Netherlands" means Dutch
    # subtitles, but Vue also gives it to Dutch films ('Skeer') and forgets the mark on some dubbed
    # ones ('Missie Muizenjacht'), so the rest is only probably the original version.
    return "NL" if "Nederlandse Versie" in langs else ASSUMED_OV


def parse_films(cinema_ref: str, payload, days: set, result: SourceResult):
    for f in payload.get("result") or []:
        film_ref = f["filmId"]
        title, title_version = clean_title(f.get("filmTitle") or "")
        genres = normalize_genres(f.get("genres"))
        kijkwijzer = normalize_kijkwijzer((f.get("certificate") or {}).get("name"))
        attrs = {a.get("name") for a in f.get("filmAttributes") or []}
        if film_ref not in result.films:
            result.films[film_ref] = {
                "title": title,
                "originalTitle": f.get("originalTitle") or "",
                "kijkwijzer": kijkwijzer,
                "runtime": f.get("runningTime") or None,
                "genres": genres,
                "synopsis": (f.get("synopsisShort") or "").strip(),
                "poster": f.get("posterImageSrc") or "",
                "director": f.get("director") or "",
                "releaseDate": (f.get("releaseDate") or "")[:10],
                "isKids": "Donald Duck" in attrs or looks_like_kids_film(kijkwijzer, genres),
                "url": f.get("filmUrl") or "",
            }
        for group in f.get("showingGroups") or []:
            for s in group.get("sessions") or []:
                start = (s.get("startTime") or "")[:16]
                if start[:10] not in days:
                    continue
                flags = tuple(sorted({FLAG_NAMES[a["name"]] for a in s.get("attributes") or [] if a.get("name") in FLAG_NAMES}))
                version = title_version or session_version(s)
                url = BASE + s["bookingUrl"] if s.get("bookingUrl") else (f.get("filmUrl") or "")
                result.screenings.append(Screening(film_ref, cinema_ref, start, version, url, flags))


def fetch() -> SourceResult:
    result = SourceResult("vue")
    http = PoliteSession(min_interval=0.5)
    days = set(window())
    try:
        http.post(f"{BASE}/api/microservice/auth/token").raise_for_status()
        r = http.get(f"{BASE}/api/microservice/showings/cinemas")
        r.raise_for_status()
        result.cinemas = parse_cinemas(r.json())
        for ref in result.cinemas:
            r = http.get(f"{BASE}/api/microservice/showings/cinemas/{ref}/films", params=FILMS_PARAMS)
            if r.status_code != 200:
                result.errors.append(f"cinema {ref}: HTTP {r.status_code}")
                continue
            parse_films(ref, r.json(), days, result)
    except Exception as e:  # noqa: BLE001
        result.errors.append(f"{type(e).__name__}: {e}")
    result.requests = http.count
    return result
