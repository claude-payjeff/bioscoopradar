"""A trailer for each film playing: a YouTube video id, shown on the film's page as a link to YouTube.

Run after fetch_ratings: python tools/fetch_trailers.py

Where a trailer comes from, in this order:
1. The cinema's own listing (C-Cinema and Pauly sites give one; scraper/run.py keeps it as the
   film's "trailer").
2. TMDB (themoviedb.org), with TMDB_API_KEY set: the film is found by its IMDb number from
   last night's scores (data/ratings.json), or else by exactly the same title with the year
   within one, as the scores are. A film without a year, or with no safe match, gets no trailer.
   Of the film's YouTube videos, an official Dutch trailer is preferred, then English;
   a teaser only when there is no trailer.

Nothing from YouTube is loaded on our pages: the page links to youtube.com, and only a visitor
who clicks goes there.

data/trailers.json:
  films:   film id -> YouTube video id (what the pages read)
  lookups: "<title>|<year>" -> {"youtube": id or null, "checked": date}
Found trailers are checked again after 30 days, misses after 7. At most MAX_TMDB requests a night.
"""
import json
import os
import re
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fetch_ratings import Tmdb, norm  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
MAX_TMDB = 800
REFRESH = timedelta(days=30)
RETRY = timedelta(days=7)
YOUTUBE_ID = re.compile(r"[A-Za-z0-9_-]{11}")


def lookup_key(film: dict) -> str | None:
    if not film.get("title") or not film.get("year"):
        return None
    return f"{norm(film.get('originalTitle') or film['title'])}|{film['year']}"


def best_video(videos: list) -> str | None:
    """The film's trailer among TMDB's videos: YouTube only; trailer before teaser, official first,
    Dutch before English, then the newest."""
    def rank(v):
        kind = {"Trailer": 0, "Teaser": 1}[v["type"]]
        lang = {"nl": 0, "en": 1}.get(v.get("iso_639_1"), 2)
        return (kind, 0 if v.get("official") else 1, lang)
    ok = [v for v in videos or [] if v.get("site") == "YouTube" and YOUTUBE_ID.fullmatch(v.get("key") or "")
          and v.get("type") in ("Trailer", "Teaser")]
    ok.sort(key=lambda v: v.get("published_at") or "", reverse=True)   # newest first among equals (min is stable)
    return min(ok, key=rank)["key"] if ok else None


def tmdb_trailer(tmdb: Tmdb, film: dict, imdb_id: str | None) -> str | None:
    """Raises LookupError when tonight's TMDB requests are used up."""
    movie = None
    if imdb_id:
        found = tmdb.get(f"/find/{imdb_id}", external_source="imdb_id")
        if found is None:
            raise LookupError("no TMDB requests left")
        results = (found or {}).get("movie_results") or []
        movie = int(results[0]["id"]) if results and str(results[0].get("id", "")).isdigit() else None
    if movie is None:
        movie = tmdb.movie_id(film)
    if movie is None:
        return None
    data = tmdb.get(f"/movie/{movie}/videos", language="nl-NL", include_video_language="nl,en")
    if data is None:
        raise LookupError("no TMDB requests left")
    return best_video((data or {}).get("results"))


def run(root: Path = ROOT, tmdb_key: str | None = None, http=None, today: date | None = None, log=print) -> dict:
    root, today = Path(root), today or date.today()
    schedule = json.loads((root / "data" / "schedule.json").read_text())
    path = root / "data" / "trailers.json"
    try:
        old = json.loads(path.read_text())
    except (FileNotFoundError, ValueError):
        old = {}
    try:
        rating_lookups = json.loads((root / "data" / "ratings.json").read_text()).get("lookups") or {}
    except (FileNotFoundError, ValueError):
        rating_lookups = {}
    lookups = old.get("lookups") or {}
    tmdb_key = tmdb_key if tmdb_key is not None else os.environ.get("TMDB_API_KEY", "")
    tmdb = Tmdb(tmdb_key, http, max_requests=MAX_TMDB) if tmdb_key else None

    playing = {row[0] for row in schedule.get("screenings", []) if row}
    films, wanted, checked, from_cinema = {}, set(), 0, 0
    for fid in sorted(playing):
        film = (schedule.get("films") or {}).get(fid) or {}
        own = film.get("trailer") or ""
        if YOUTUBE_ID.fullmatch(own):
            films[fid] = own
            from_cinema += 1
            continue
        k = lookup_key(film)
        if not k:
            continue
        wanted.add(k)
        entry = lookups.get(k)
        due = entry is None or date.fromisoformat(entry["checked"]) <= today - (REFRESH if entry.get("youtube") else RETRY)
        if due and tmdb and tmdb.left > 0:
            imdb = ((rating_lookups.get(k) or {}).get("match") or {}).get("imdbId")
            try:
                entry = {"youtube": tmdb_trailer(tmdb, film, imdb), "checked": today.isoformat()}
                lookups[k] = entry
                checked += 1
            except LookupError:
                pass
        if entry and entry.get("youtube"):
            films[fid] = entry["youtube"]

    lookups = {k: v for k, v in lookups.items() if k in wanted}   # forget films no longer playing
    out = {"source": "the cinemas' own listings" + (", TMDB (themoviedb.org)" if any(v.get("youtube") for v in lookups.values()) else ""),
           "films": dict(sorted(films.items())), "lookups": dict(sorted(lookups.items()))}
    text = json.dumps(out, ensure_ascii=False, indent=1) + "\n"
    if not path.exists() or path.read_text() != text:
        path.write_text(text)
    log(f"Trailers: {len(films)} of {len(playing)} films ({from_cinema} from the cinema's listing); "
        f"{checked} looked up" + (f", {MAX_TMDB - tmdb.left} TMDB requests" if tmdb else ", no TMDB_API_KEY"))
    return out


if __name__ == "__main__":
    run()
    sys.exit(0)
