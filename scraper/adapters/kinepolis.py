"""Kinepolis Nederland (about 16 cinemas).

The JSON API behind kinepolis.nl:
  GET https://kinepolisweb-programmation.kinepolis.com/api/Programmation/NL/NL/WWW/Cinema/KinepolisNetherlands
returns the programme of every Dutch Kinepolis in one answer: sessions (each with
the cinema's Vista code in `complexOperator`, a UTC `showtime`, `vistaSessionId`
and `rawSessionAttributes` such as "2D,IMAX,English,nl") and the films they refer
to. The Belgian site uses the same API with `KinepolisBelgium`. A session's
booking page is https://kinepolis.nl/direct-vista-redirect/{session}/0/{code}/0.

Kinepolis refuses requests from cloud networks, so in the daily workflow this
goes through the home relay (relay/), like Pathé. One request a night.

Cinema codes: the confirmed ones are in CODES. Another code is accepted when it
uniquely matches the start of one Kinepolis cinema's town, name or web address
(DORD -> Dordrecht, JAAR -> Jaarbeurs); anything else is reported as an error in
data/status.json, never guessed, so it can be added to CODES by hand.
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

from ..common import (TZ, Screening, SourceResult, clean_title, looks_like_kids_film,
                      normalize_genres, normalize_kijkwijzer, slugify, window)
from ..fetchers import make_fetcher

BASE = "https://kinepolisweb-programmation.kinepolis.com/api/Programmation/NL/NL/WWW/Cinema"
NATIONAL = "/KinepolisNetherlands"
BOOKING = "https://kinepolis.nl/direct-vista-redirect/{session}/0/{code}/0"
REGISTRY = Path(__file__).resolve().parents[2] / "data" / "cinemas.json"

# Vista cinema code -> registry id, for codes seen in a real answer or a booking link.
CODES = {
    "DORD": "kinepolis-dordrecht",  # kinepolis.nl/direct-vista-redirect/.../0/DORD/0
}

FLAGS = {"3d": "3D", "imax": "IMAX", "4dx": "4DX", "screenx": "ScreenX", "dolby atmos": "Dolby Atmos",
         "atmos": "Dolby Atmos", "laser ultra": "Laser ULTRA"}
SPOKEN_OV = {"english", "engels", "french", "frans", "german", "duits", "spanish", "spaans", "italian",
             "italiaans", "japanese", "japans", "korean", "koreaans", "ov", "original version"}
SPOKEN_NL = {"dutch", "nederlands", "nederlandse versie", "nl versie", "nlv"}
NOT_A_PLACE = {"kinepolis", "bioscopen", "info", "nl", "https", "www", "business", "com"}


# Kinepolis cinemas the registry doesn't list under the chain (Cinerama is a Cineville member,
# and Cineville, earlier in run.py's SOURCES, keeps it).
ALSO_KINEPOLIS = {"cinerama-rotterdam"}


def kinepolis_cinemas(registry: list[dict]) -> list[dict]:
    return [c for c in registry if c.get("chain") == "Kinepolis" or c["id"] in ALSO_KINEPOLIS]


def _words(cinema: dict) -> set[str]:
    text = " ".join([cinema.get("city", ""), cinema.get("name", ""), cinema.get("website") or ""])
    return {w for w in slugify(text).split("-") if len(w) >= 3 and w not in NOT_A_PLACE}


def match_code(code: str, cinemas: list[dict]) -> str | None:
    """Registry id for a Vista code: CODES first, else one unique prefix match."""
    if code in CODES:
        return CODES[code]
    probe = code.lower()
    for p in (probe, probe[1:] if probe.startswith("k") and len(probe) > 3 else None):
        if not p or len(p) < 3:
            continue
        hits = {c["id"] for c in cinemas if any(w.startswith(p) for w in _words(c))}
        if len(hits) == 1:
            return hits.pop()
    return None


def split_payload(payload) -> tuple[list[dict], list[dict]]:
    """(sessions, films) from either {sessions, films} or a list of typed documents."""
    if isinstance(payload, list):
        docs = [d for d in payload if isinstance(d, dict)]
        sessions = [d for d in docs if d.get("documentType", "session") == "session" and "showtime" in d]
        films = [d for d in docs if d.get("documentType") in ("film", "movie")]
        return sessions, films
    payload = payload or {}
    sessions = next((payload[k] for k in ("sessions", "items", "documents", "results", "data")
                     if isinstance(payload.get(k), list)), [])
    films = next((payload[k] for k in ("films", "movies") if isinstance(payload.get(k), list)), [])
    return [s for s in sessions if isinstance(s, dict)], [f for f in films if isinstance(f, dict)]


def film_ref(session: dict) -> str:
    film = session.get("film")
    if isinstance(film, dict):
        return str(film.get("id") or film.get("corporateId") or "")
    return str(session.get("filmId") or session.get("movieId") or session.get("corporateId") or film or "")


def local_start(showtime: str) -> str | None:
    """ISO time with an offset (UTC from the API) -> Dutch local 'YYYY-MM-DDTHH:MM'."""
    try:
        t = datetime.fromisoformat(showtime.replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if t.tzinfo is not None:
        t = t.astimezone(TZ)
    return t.strftime("%Y-%m-%dT%H:%M")


def attributes(session: dict) -> list[str]:
    raw = session.get("rawSessionAttributes") or ""
    if isinstance(raw, list):
        raw = ",".join(map(str, raw))
    return [a.strip().lower() for a in str(raw).split(",") if a.strip()]


def version_of(attrs: list[str], title_version: str) -> str:
    if title_version:
        return title_version
    if any(a in SPOKEN_NL for a in attrs):
        return "NL"
    if any(a in SPOKEN_OV for a in attrs):
        return "OV"
    return ""


def film_meta(film: dict) -> dict:
    title, _ = clean_title(film.get("title") or film.get("name") or "")
    genres = normalize_genres([g.get("name") if isinstance(g, dict) else g for g in film.get("genres") or []])
    kijkwijzer = normalize_kijkwijzer(film.get("kijkwijzer") or film.get("ageRating") or film.get("rating"))
    runtime = film.get("duration") or film.get("runtime") or None
    return {
        "title": title,
        "originalTitle": film.get("originalTitle") or "",
        "kijkwijzer": kijkwijzer,
        "runtime": runtime if isinstance(runtime, int) else None,
        "genres": genres,
        "synopsis": "",
        "poster": "",
        "director": "",
        "releaseDate": str(film.get("releaseDate") or "")[:10],
        "isKids": looks_like_kids_film(kijkwijzer, genres),
        "url": "",
    }


def parse(payload, registry: list[dict], days: set, result: SourceResult):
    cinemas = kinepolis_cinemas(registry)
    names = {c["id"]: c["name"] for c in cinemas}
    sessions, films = split_payload(payload)
    films_by_id = {str(f.get("id") or f.get("corporateId")): f for f in films}
    unknown: dict[str, int] = {}
    codes: dict[str, str] = {}
    for s in sessions:
        code = str(s.get("complexOperator") or s.get("cinemaCode") or "").strip()
        if not code or s.get("isPublicScreening") is False:
            continue
        if code not in codes:
            codes[code] = match_code(code, cinemas)
        cid = codes[code]
        if cid is None:
            unknown[code] = unknown.get(code, 0) + 1
            continue
        start = local_start(s.get("showtime") or "")
        if not start or start[:10] not in days:
            continue
        ref = film_ref(s)
        film = films_by_id.get(ref)
        if film is None and isinstance(s.get("film"), dict) and s["film"].get("title"):
            film = s["film"]  # some answers carry the film inside the session
        if not ref or not film:
            continue
        if ref not in result.films:
            result.films[ref] = film_meta(film)
        _, title_version = clean_title(film.get("title") or "")
        attrs = attributes(s)
        flags = tuple(sorted({v for k, v in FLAGS.items() if k in attrs}))
        session_id = s.get("vistaSessionId") or s.get("sessionId") or ""
        url = BOOKING.format(session=session_id, code=code) if session_id else "https://kinepolis.nl/"
        result.screenings.append(Screening(ref, cid, start, version_of(attrs, title_version), url, flags))
    for code, cid in codes.items():
        if cid:
            result.cinemas[cid] = {"name": names[cid], "registryId": cid}
            result.checked.add(cid)
    for code, n in sorted(unknown.items()):
        result.errors.append(f"unknown Kinepolis cinema code {code} ({n} sessions): add it to CODES in "
                             f"scraper/adapters/kinepolis.py")
    result.codes = {code: cid for code, cid in codes.items()}  # for the log and tests


def fetch(fetcher=None) -> SourceResult:
    result = SourceResult("kinepolis")
    fetcher = fetcher or make_fetcher(BASE, workers=1)
    result.via = fetcher.via
    registry = json.loads(REGISTRY.read_text(encoding="utf-8"))["cinemas"]
    try:
        reply = fetcher.get_many([NATIONAL])[NATIONAL]
        if reply.status != 200:
            raise RuntimeError(reply.error or f"HTTP {reply.status} ({len(reply.body)} bytes): {str(reply.body)[:120]}")
        parse(reply.json(), registry, set(window()), result)
        print(f"    kinepolis: {len(reply.body)} bytes; codes {getattr(result, 'codes', {})}", flush=True)
    except Exception as e:  # noqa: BLE001
        result.errors.append(f"{type(e).__name__}: {e}")
    result.requests = fetcher.count
    return result
