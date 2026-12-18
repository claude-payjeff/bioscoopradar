"""Pathé Nederland (31 cinemas).

Unauthenticated JSON API behind www.pathe.nl (documented by the MIT-licensed
pathe-cli project, https://github.com/o-x-e-y/pathe-cli):
  GET /api/cinemas                                   -> cinemas with GPS positions
  GET /api/shows                                     -> national catalogue (title, runtime, genres, rating)
  GET /api/cinema/{cinema}/shows                     -> which titles play on which dates (whole horizon)
  GET /api/show/{show}/showtimes/{cinema}/{date}     -> the screenings of one title, cinema and day
There is no bulk showtimes endpoint, so the matrix decides which (title, cinema,
day) cells exist and only those are fetched, a few at a time.

Pathé blocks requests from some cloud networks; if that happens the run records
the error and the app keeps showing the previous source for those cinemas.
"""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor

from ..common import (PoliteSession, Screening, SourceResult, clean_title, looks_like_kids_film,
                      normalize_genres, normalize_kijkwijzer, window)

BASE = "https://www.pathe.nl/api"
WORKERS = 3
MAX_FAILURE_STREAK = 25
VERSIONS = {"nlnl": "NL", "ov": "OV", "vf": "OV", "vost": "OV"}
FLAGS = {"3d": "3D", "imax": "IMAX", "4dx": "4DX", "dolby-cinema": "Dolby Cinema", "dolby": "Dolby Cinema", "screenx": "ScreenX", "atmos": "Dolby Atmos"}


def parse_cinemas(payload) -> dict:
    out = {}
    for c in payload or []:
        theater = (c.get("theaters") or [{}])[0]
        gps = theater.get("gpsPosition") or {}
        out[c["slug"]] = {
            "name": c.get("name") or c["slug"],
            "city": theater.get("addressCity") or "",
            "lat": gps.get("x"),
            "lon": gps.get("y"),
            "chain": "Pathé",
        }
    return out


def film_meta(show: dict, matrix_cell: dict | None = None) -> dict:
    title, _ = clean_title(show.get("title") or "")
    genres = normalize_genres(show.get("genres"))
    kijkwijzer = normalize_kijkwijzer((show.get("contentRating") or {}).get("ref"))
    poster = show.get("posterPath") or {}
    is_kids = bool((matrix_cell or {}).get("isKids")) or looks_like_kids_film(kijkwijzer, genres)
    return {
        "title": title,
        "originalTitle": show.get("originalTitle") or "",
        "kijkwijzer": kijkwijzer,
        "runtime": show.get("duration") or None,
        "genres": genres,
        "synopsis": "",
        "poster": poster.get("md") or poster.get("lg") or "",
        "director": ", ".join(show.get("directors") or []) if isinstance(show.get("directors"), list) else (show.get("directors") or ""),
        "releaseDate": ((show.get("releaseAt") or {}).get("NL_NL") or "")[:10],
        "isKids": is_kids,
        "url": f"https://www.pathe.nl/nl/films/{show['slug']}" if show.get("slug") else "",
    }


def matrix_cells(cinema_ref: str, matrix: dict, days: set):
    """(show_slug, cinema_ref, date, cell) for every title/day in the window."""
    for show_slug, show in (matrix.get("shows") or {}).items():
        for day in (show.get("days") or {}):
            if day in days:
                yield show_slug, cinema_ref, day, show


def parse_showtimes(show_slug: str, cinema_ref: str, payload) -> list[Screening]:
    out = []
    for st in payload or []:
        t = st.get("time") or ""
        m = re.match(r"(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2})", t)
        if not m or st.get("status") in ("cancelled",):
            continue
        flags = tuple(sorted({FLAGS[tag.lower()] for tag in st.get("tags") or [] if tag.lower() in FLAGS}))
        out.append(Screening(show_slug, cinema_ref, f"{m.group(1)}T{m.group(2)}",
                             VERSIONS.get((st.get("version") or "").lower(), ""), st.get("refCmd") or "", flags))
    return out


def title_from_slug(slug: str) -> str:
    return re.sub(r"-\d+$", "", slug).replace("-", " ").strip().title()


def fetch() -> SourceResult:
    result = SourceResult("pathe")
    http = PoliteSession(min_interval=0.2)
    days = set(window())

    def get(path):
        r = http.get(BASE + path)
        if r.status_code == 404:
            return None
        r.raise_for_status()
        return r.json()

    try:
        result.cinemas = parse_cinemas(get("/cinemas"))
        catalogue = {s["slug"]: s for s in (get("/shows") or {}).get("shows", [])}
        cells = []
        for ref in result.cinemas:
            try:
                cells.extend(matrix_cells(ref, get(f"/cinema/{ref}/shows") or {}, days))
            except Exception as e:  # noqa: BLE001
                result.errors.append(f"matrix {ref}: {e}")

        for show_slug, _, _, cell in cells:
            if show_slug in result.films:
                continue
            show = catalogue.get(show_slug)
            if show is None:  # one-off events are missing from the catalogue
                try:
                    show = get(f"/show/{show_slug}") or {"slug": show_slug, "title": title_from_slug(show_slug)}
                except Exception:  # noqa: BLE001
                    show = {"slug": show_slug, "title": title_from_slug(show_slug)}
                show.setdefault("slug", show_slug)
            result.films[show_slug] = film_meta(show, cell)

        failures = {"streak": 0}

        def one(cell):
            # Stop after a long run of failures (blocked or down) rather than
            # sending thousands of requests that will all fail.
            if failures["streak"] >= MAX_FAILURE_STREAK:
                return []
            show_slug, cinema_ref, day, _ = cell
            try:
                rows = parse_showtimes(show_slug, cinema_ref, get(f"/show/{show_slug}/showtimes/{cinema_ref}/{day}"))
                failures["streak"] = 0
                return rows
            except Exception as e:  # noqa: BLE001
                failures["streak"] += 1
                result.errors.append(f"showtimes {show_slug}/{cinema_ref}/{day}: {e}")
                if failures["streak"] == MAX_FAILURE_STREAK:
                    result.errors.append(f"stopped after {MAX_FAILURE_STREAK} failures in a row")
                return []

        with ThreadPoolExecutor(max_workers=WORKERS) as pool:
            for screenings in pool.map(one, cells):
                result.screenings.extend(screenings)
    except Exception as e:  # noqa: BLE001
        result.errors.append(f"{type(e).__name__}: {e}")
    result.requests = http.count
    return result
