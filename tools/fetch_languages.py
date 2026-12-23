"""The original language and the genres of each film playing, from TMDB (themoviedb.org).

Needs TMDB_API_KEY (a GitHub secret in the daily workflow); without it this does nothing.
Run after fetch_ratings: python tools/fetch_languages.py

Cinemas don't all say whether a showing is Dutch spoken, and some label a Dutch film with Dutch
subtitles "OV". tools/build_web_data.py uses the original language to put that right: a Dutch film
is Dutch spoken everywhere. A film is matched as safely as for the scores: by its IMDb number from
data/ratings.json, or else by exactly the same title with the year within one.

TMDB sends the genres in the same answer. They are for the genre filter, which would otherwise miss
the many arthouse films whose cinemas name no genre.

data/languages.json:
  films:   film id -> language code ("nl", "en", "fr", ...)
  genres:  film id -> genres, by TMDB's English names ("Science Fiction", ...)
  lookups: "<title>|<year>" -> {"language": code or null, "genres": [...], "checked": date}
Neither changes, so a film is looked up once; misses are tried again after 7 days.
"""
import json
import os
import re
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fetch_ratings import Tmdb  # noqa: E402
from fetch_trailers import lookup_key  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
MAX_TMDB = 800
RETRY = timedelta(days=7)
GENRES = {28: "Action", 12: "Adventure", 16: "Animation", 35: "Comedy", 80: "Crime", 99: "Documentary", 18: "Drama",
          10751: "Family", 14: "Fantasy", 36: "History", 27: "Horror", 10402: "Music", 9648: "Mystery", 10749: "Romance",
          878: "Science Fiction", 53: "Thriller", 10752: "War", 37: "Western"}


def read(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return {}


def details(tmdb: Tmdb, film: dict, imdb_id: str | None) -> tuple[str | None, list[str]]:
    """(language, genres). Raises LookupError when tonight's TMDB requests are used up."""
    movie = None
    if imdb_id:
        found = tmdb.get(f"/find/{imdb_id}", external_source="imdb_id")
        if found is None:
            raise LookupError("no TMDB requests left")
        movie = next(iter(found.get("movie_results") or []), None)
    movie = movie or tmdb.movie(film) or {}
    code = str(movie.get("original_language") or "").lower()
    genres = [GENRES[g] for g in movie.get("genre_ids") or [] if g in GENRES]
    return code if re.fullmatch(r"[a-z]{2}", code) and code != "xx" else None, genres   # xx: no language


def run(root: Path = ROOT, tmdb_key: str | None = None, http=None, today: date | None = None, log=print) -> dict | None:
    tmdb_key = tmdb_key if tmdb_key is not None else os.environ.get("TMDB_API_KEY", "")
    if not tmdb_key:
        log("Languages: no TMDB_API_KEY, skipped")
        return None
    root, today = Path(root), today or date.today()
    schedule = read(root / "data" / "schedule.json")
    path = root / "data" / "languages.json"
    lookups = read(path).get("lookups") or {}
    rated = read(root / "data" / "ratings.json").get("lookups") or {}
    tmdb = Tmdb(tmdb_key, http, max_requests=MAX_TMDB)

    films, genres, wanted, checked = {}, {}, set(), 0
    playing = {row[0] for row in schedule.get("screenings", []) if row}
    for fid in sorted(playing):
        film = (schedule.get("films") or {}).get(fid) or {}
        k = lookup_key(film)
        if not k:
            continue
        wanted.add(k)
        entry = lookups.get(k)
        if entry is None or "genres" not in entry or (not entry.get("language") and date.fromisoformat(entry["checked"]) <= today - RETRY):
            imdb = ((rated.get(k) or {}).get("match") or {}).get("imdbId")
            try:
                language, kinds = details(tmdb, film, imdb)
                entry = {"language": language or (entry or {}).get("language"), "genres": kinds, "checked": today.isoformat()}
                lookups[k] = entry
                checked += 1
            except LookupError:
                pass
        if entry and entry.get("language"):
            films[fid] = entry["language"]
        if entry and entry.get("genres"):
            genres[fid] = entry["genres"]

    lookups = {k: v for k, v in lookups.items() if k in wanted}   # forget films no longer playing
    out = {"source": "TMDB (themoviedb.org)", "films": dict(sorted(films.items())), "genres": dict(sorted(genres.items())),
           "lookups": dict(sorted(lookups.items()))}
    text = json.dumps(out, ensure_ascii=False, indent=1) + "\n"
    if not path.exists() or path.read_text(encoding="utf-8") != text:
        path.write_text(text, encoding="utf-8")
    log(f"Languages: {len(films)} of {len(playing)} films ({sum(v == 'nl' for v in films.values())} Dutch), genres of {len(genres)}; "
        f"{checked} looked up, {MAX_TMDB - tmdb.left} TMDB requests")
    return out


if __name__ == "__main__":
    run()
    sys.exit(0)
