"""Pathé Nederland (31 cinemas).

Unauthenticated JSON API behind www.pathe.nl (documented by the MIT-licensed
pathe-cli project, https://github.com/o-x-e-y/pathe-cli):
  GET /api/cinemas                                   -> cinemas with GPS positions
  GET /api/shows                                     -> national catalogue (title, runtime, genres, rating)
  GET /api/cinema/{cinema}/shows                     -> which titles play on which dates (whole horizon)
  GET /api/show/{show}/showtimes/{cinema}/{date}     -> the screenings of one title, cinema and day
There is no bulk showtimes endpoint, so the matrix decides which (title, cinema,
day) cells exist and only those are fetched, a few at a time.

Pathé refuses requests from cloud networks (GitHub included), so in the daily
workflow this goes through the home relay (relay/). Without the relay it is
tried directly; failures are recorded and the previous data is kept.
"""
from __future__ import annotations

import re

from ..common import (Screening, SourceResult, clean_title, looks_like_kids_film,
                      normalize_genres, normalize_kijkwijzer, window)
from ..fetchers import make_fetcher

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


def fetch(fetcher=None) -> SourceResult:
    """Four phases: lists, per-cinema matrices, missing film details, showtimes.

    Runs directly, or through the home relay when RELAY_URL / RELAY_CLIENT_KEY
    are set (Pathé refuses requests from cloud servers)."""
    result = SourceResult("pathe")
    fetcher = fetcher or make_fetcher(BASE, workers=WORKERS, max_failure_streak=MAX_FAILURE_STREAK)
    result.via = fetcher.via
    days = set(window())

    try:
        first = fetcher.get_many(["/cinemas", "/shows"])
        result.cinemas = parse_cinemas(first["/cinemas"].json())
        try:
            catalogue = {s["slug"]: s for s in (first["/shows"].json() or {}).get("shows", [])}
        except Exception as e:  # noqa: BLE001  (titles then come from /show/{slug})
            result.errors.append(f"catalogue: {e}")
            catalogue = {}

        matrix_paths = {ref: f"/cinema/{ref}/shows" for ref in result.cinemas}
        matrices = getattr(fetcher, "get_large", fetcher.get_many)(list(matrix_paths.values()))
        cells = []
        for ref, path in matrix_paths.items():
            try:
                cells.extend(matrix_cells(ref, matrices[path].json() or {}, days))
            except Exception as e:  # noqa: BLE001
                result.errors.append(f"matrix {ref}: {e}")

        missing = sorted({c[0] for c in cells if c[0] not in catalogue})
        details = fetcher.get_many([f"/show/{slug}" for slug in missing])
        for show_slug, _, _, cell in cells:
            if show_slug in result.films:
                continue
            show = catalogue.get(show_slug)
            if show is None:  # one-off events are missing from the catalogue
                try:
                    show = details[f"/show/{show_slug}"].json()
                except Exception:  # noqa: BLE001
                    show = None
                show = dict(show or {"title": title_from_slug(show_slug)})
                show.setdefault("slug", show_slug)
            result.films[show_slug] = film_meta(show, cell)

        st_paths = {f"/show/{c[0]}/showtimes/{c[1]}/{c[2]}": c for c in cells}
        replies = fetcher.get_many(list(st_paths))
        skipped, unanswered = 0, {}
        for path, (show_slug, cinema_ref, day, _) in st_paths.items():
            reply = replies[path]
            if reply.error.startswith("skipped"):
                skipped += 1
                continue
            if not reply.status:  # no answer at all: count these instead of listing each
                unanswered[reply.error] = unanswered.get(reply.error, 0) + 1
                continue
            try:
                result.screenings.extend(parse_showtimes(show_slug, cinema_ref, reply.json()))
            except Exception as e:  # noqa: BLE001
                result.errors.append(f"showtimes {show_slug}/{cinema_ref}/{day}: {e}")
        if skipped:
            result.errors.append(f"stopped after {MAX_FAILURE_STREAK} failures in a row ({skipped} requests skipped)")
        for why, n in sorted(unanswered.items(), key=lambda kv: -kv[1]):
            result.errors.append(f"{n} of {len(st_paths)} showtime requests unanswered: {why[:120]}")
    except Exception as e:  # noqa: BLE001
        result.errors.append(f"{type(e).__name__}: {e}")
    result.requests = fetcher.count
    return result
