"""Interim feed: the daily schedule.json of the original Mijn FilmLadder project.

Used only for cinemas that no direct source covers yet. That feed is scraped
from filmladder.nl, whose terms do not allow reuse, so it is a stop-gap for
testing and should be switched off (INTERIM_FEED_URL = "") before the site is
promoted publicly.
"""
from __future__ import annotations

from ..common import PoliteSession, Screening, SourceResult, clean_title, normalize_genres, window

INTERIM_FEED_URL = "https://jktmail.github.io/mijn-filmladder/schedule.json"


def parse(payload, days: set, result: SourceResult):
    for t in payload.get("theaters") or []:
        result.cinemas[t["id"]] = {"name": t.get("name", t["id"]), "city": t.get("city", ""), "legacyId": t["id"]}
    for m in payload.get("movies") or []:
        if not m.get("title"):
            continue
        ref = m.get("id") or m["title"]
        title, title_version = clean_title(m["title"])
        ratings = m.get("ratings") or {}
        result.films[ref] = {
            "title": title,
            "originalTitle": "",
            "kijkwijzer": None,  # the legacy feed's age ratings were guesses
            "runtime": int(m["duration"]) if str(m.get("duration") or "").isdigit() else None,
            "genres": normalize_genres(m.get("genres")),
            "synopsis": m.get("synopsis") or "",
            "poster": "",
            "isKids": bool(m.get("isKids")),
            # The legacy scraper stored Filmladder's own star score under "imdb".
            "ratings": {"audience": ratings["imdb"]} if isinstance(ratings.get("imdb"), (int, float)) else {},
        }
        # The legacy feed says "OV" whenever the title has no (NL) marker, which is
        # wrong for Dutch films, so only a real marker counts; run.py fills the gaps
        # from the chains' screening data where it can.
        version = title_version or ("NL" if m.get("language") == "NL" else "")
        for s in m.get("showtimes") or []:
            if s.get("day") not in days:
                continue
            for t in s.get("times") or []:
                result.screenings.append(Screening(ref, s["theaterId"], f"{s['day']}T{t:0>5}", version, "", ()))


def fetch() -> SourceResult:
    result = SourceResult("interim")
    if not INTERIM_FEED_URL:
        return result
    http = PoliteSession(min_interval=0)
    try:
        r = http.get(INTERIM_FEED_URL)
        r.raise_for_status()
        parse(r.json(), set(window()), result)
    except Exception as e:  # noqa: BLE001
        result.errors.append(f"{type(e).__name__}: {e}")
    result.requests = http.count
    return result
