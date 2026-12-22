"""Review scores (Metacritic, IMDb, Rotten Tomatoes) for the films playing, via the OMDb API.

Needs the environment variable OMDB_API_KEY (a GitHub secret in the daily workflow); without it
this does nothing. Run after the scrape: python tools/fetch_ratings.py

OMDb only knows a film by its English title, so 'Le fabuleux destin d'Amélie Poulain' is not found
there. With TMDB_API_KEY (TMDB's API key or its read access token) set too, a film OMDb's search
misses is looked up on TMDB, which knows original and Dutch titles, and TMDB's IMDb number is then
used to get the scores from OMDb. The same rule applies: exactly the same title, year within one.

A film is matched only when it is safe: OMDb has a film with exactly the same title (original title
first, then the listed title) whose year is within one year of ours. OMDb's search gives only ten
results, so a common title ('Mouse', 'The Debut') is searched in the film's own year first, then
without a year, then the year before (festival premieres). A film without a year, or
with no such match (most Dutch, kids' and event screenings), simply gets no score. That costs
coverage but never shows the score of a different film with the same name.

data/ratings.json:
  films:   film id -> {"metacritic": 67, "imdb": 7.6, "rt": 85, "imdbId": "tt3896198"} (what the page reads)
  lookups: "<title>|<year>" -> the match (or null) and the date it was checked
Matches are refreshed every 14 days (scores still move in a film's first weeks), misses retried
after 7 days. At most MAX_REQUESTS a night, well within the free key's 1,000 a day.

Scores are from OMDb (omdbapi.com), which asks for a credit; the page shows one.
"""
import json
import os
import re
import sys
import time
import unicodedata
from datetime import date, timedelta
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
API = "https://www.omdbapi.com/"
TMDB = "https://api.themoviedb.org/3"
MAX_REQUESTS = 700
REFRESH = timedelta(days=14)
RETRY = timedelta(days=7)
PAUSE = 0.2
SEARCH_VERSION = 2   # misses found by an older way of searching are tried again at once
TMDB_VERSION = 3     # ... and once more when TMDB is added
MAX_TMDB = 600


def norm(title: str) -> str:
    t = unicodedata.normalize("NFKD", title or "").encode("ascii", "ignore").decode().lower()
    t = t.replace("&", " and ")
    t = re.sub(r"^(the|a|an|de|het|een|le|la|les|el|il|der|die|das)\s+", "", t)
    return re.sub(r"[^a-z0-9]+", "", t)


def queries(film: dict) -> list:
    """Titles to try, most specific first. 'Big Classic: Eyes Wide Shut' also tries 'Eyes Wide Shut'."""
    out = []
    for t in (film.get("originalTitle"), film.get("title")):
        t = (t or "").strip()
        if t and t not in out:
            out.append(t)
    for t in list(out):
        if ": " in t:
            rest = t.split(": ", 1)[1].strip()
            rest = re.sub(r"\s*-\s*(extended|director'?s cut|4k|restored).*$", "", rest, flags=re.I)
            if rest and rest not in out:
                out.append(rest)
    return out


def number(value, cast=float):
    try:
        return cast(str(value).replace("%", "").replace(",", "").split("/")[0])
    except (TypeError, ValueError):
        return None


class Omdb:
    def __init__(self, key: str, http=None, max_requests: int = MAX_REQUESTS):
        self.key, self.http = key, http or requests.Session()
        self.left = max_requests

    def get(self, **params) -> dict | None:
        if self.left <= 0:
            return None
        self.left -= 1
        time.sleep(PAUSE)
        try:
            r = self.http.get(API, params={**params, "apikey": self.key}, timeout=20)
            data = r.json()
        except Exception as e:  # noqa: BLE001 - the message would contain the URL, so the key: never print it
            print(f"  OMDb request failed ({type(e).__name__})")
            return None
        if data.get("Error") and "limit" in data["Error"].lower():
            self.left = 0
        return data

    def match(self, film: dict) -> dict | None:
        """{"imdbId", "title", "year"} for a safe match, None if there is none. Raises LookupError if out of requests."""
        year = film.get("year")
        for q in queries(film):
            for y in (year, None, year - 1):
                data = self.get(s=q, type="movie", **({"y": y} if y else {}))
                if data is None:
                    raise LookupError("no requests left")
                best = None
                for c in data.get("Search") or []:
                    cy = number(c.get("Year", "")[:4], int)
                    if norm(c.get("Title")) == norm(q) and cy and abs(cy - year) <= 1:
                        if best is None or abs(cy - year) < abs(best[0] - year):
                            best = (cy, c)
                if best:
                    return {"imdbId": best[1]["imdbID"], "title": best[1]["Title"], "year": best[0]}
        return None

    def scores(self, imdb_id: str) -> dict | None:
        data = self.get(i=imdb_id)
        if data is None:
            raise LookupError("no requests left")
        if data.get("Response") != "True":
            return None
        out = {"imdbId": imdb_id}
        imdb, meta = number(data.get("imdbRating")), number(data.get("Metascore"), int)
        if imdb is not None:
            out["imdb"] = round(imdb, 1)
        if meta is not None:
            out["metacritic"] = meta
        for r in data.get("Ratings") or []:
            if r.get("Source") == "Rotten Tomatoes" and number(r.get("Value"), int) is not None:
                out["rt"] = number(r.get("Value"), int)
        return out


class Tmdb:
    """Finds a film's IMDb number by its original or Dutch title."""

    def __init__(self, key: str, http=None, max_requests: int = MAX_TMDB):
        self.http = http or requests.Session()
        # A read access token (a long JWT) goes in a header, a v3 API key in the query.
        self.auth = ({"headers": {"Authorization": f"Bearer {key}"}, "params": {}} if key.startswith("eyJ")
                     else {"headers": {}, "params": {"api_key": key}})
        self.left = max_requests

    def get(self, path: str, **params) -> dict | None:
        if self.left <= 0:
            return None
        self.left -= 1
        time.sleep(PAUSE)
        try:
            r = self.http.get(TMDB + path, params={**params, **self.auth["params"]},
                              headers=self.auth["headers"], timeout=20)
            return r.json() if r.status_code == 200 else {}
        except Exception as e:  # noqa: BLE001 - never print the URL: it may hold the key
            print(f"  TMDB request failed ({type(e).__name__})")
            return {}

    def movie(self, film: dict) -> dict | None:
        """TMDB's search result for the film: exactly the same title, year within one."""
        year = film.get("year")
        if not year:
            return None
        for q in queries(film):
            data = self.get("/search/movie", query=q, language="nl-NL", include_adult="false")
            if data is None:
                raise LookupError("no TMDB requests left")
            best = None
            for c in data.get("results") or []:
                cy = number((c.get("release_date") or "")[:4], int)
                if cy and abs(cy - year) <= 1 and norm(q) in (norm(c.get("original_title")), norm(c.get("title"))):
                    if best is None or abs(cy - year) < abs(best[0] - year):
                        best = (cy, c)
            if best:
                return best[1]
        return None

    def movie_id(self, film: dict) -> int | None:
        found = self.movie(film)
        return int(found["id"]) if found else None

    def imdb_id(self, film: dict) -> str | None:
        tmdb_id = self.movie_id(film)
        if tmdb_id is None:
            return None
        ext = self.get(f"/movie/{tmdb_id}/external_ids")
        if ext is None:
            raise LookupError("no TMDB requests left")
        imdb = (ext or {}).get("imdb_id") or ""
        return imdb if re.fullmatch(r"tt\d+", imdb) else None


def run(root: Path = ROOT, key: str | None = None, http=None, today: date | None = None, log=print,
        tmdb_key: str | None = None) -> dict | None:
    key = key if key is not None else os.environ.get("OMDB_API_KEY", "")
    if not key:
        log("Ratings: no OMDB_API_KEY, skipped")
        return None
    root, today = Path(root), today or date.today()
    schedule = json.loads((root / "data" / "schedule.json").read_text())
    path = root / "data" / "ratings.json"
    try:
        old = json.loads(path.read_text())
    except (FileNotFoundError, ValueError):
        old = {}
    lookups = old.get("lookups") or {}
    omdb = Omdb(key, http)
    tmdb_key = tmdb_key if tmdb_key is not None else os.environ.get("TMDB_API_KEY", "")
    tmdb = Tmdb(tmdb_key, http) if tmdb_key else None
    version = TMDB_VERSION if tmdb else SEARCH_VERSION
    via_tmdb = 0

    playing = {row[0] for row in schedule.get("screenings", []) if row}
    films, checked, wanted = {}, 0, set()
    for fid in sorted(playing):
        film = (schedule.get("films") or {}).get(fid) or {}
        if not film.get("year") or not film.get("title"):
            continue
        k = f"{norm(film.get('originalTitle') or film['title'])}|{film['year']}"
        wanted.add(k)
        entry = lookups.get(k)
        due = (entry is None
               or date.fromisoformat(entry["checked"]) <= today - (REFRESH if entry.get("match") else RETRY)
               or (not entry.get("match") and entry.get("search", 1) < version))
        if due and omdb.left > 0:
            try:
                found = omdb.match(film) if not (entry and entry.get("match")) else {"imdbId": entry["match"]["imdbId"]}
                via = entry.get("via") if entry and entry.get("match") else None
                if not found and tmdb:
                    imdb = tmdb.imdb_id(film)   # out of TMDB requests: LookupError, tried again next night
                    if imdb:
                        found, via, via_tmdb = {"imdbId": imdb}, "tmdb", via_tmdb + 1
                scores = omdb.scores(found["imdbId"]) if found else None
                entry = {"match": scores, "checked": today.isoformat(), "search": version}
                if scores and via:
                    entry["via"] = via
                lookups[k] = entry
                checked += 1
            except LookupError:
                pass
        if entry and entry.get("match"):
            m = entry["match"]
            if any(x in m for x in ("metacritic", "imdb", "rt")):
                films[fid] = m

    lookups = {k: v for k, v in lookups.items() if k in wanted}   # forget films no longer playing
    tmdb_used = any(v.get("via") == "tmdb" and v.get("match") for v in lookups.values())
    out = {"source": "OMDb API (omdbapi.com)" + (", TMDB (themoviedb.org)" if tmdb_used else ""),
           "films": dict(sorted(films.items())), "lookups": dict(sorted(lookups.items()))}
    text = json.dumps(out, ensure_ascii=False, indent=1) + "\n"
    if not path.exists() or path.read_text() != text:
        path.write_text(text)
    with_mc = sum(1 for v in films.values() if "metacritic" in v)
    log(f"Ratings: {len(films)} of {len(playing)} films have a score ({with_mc} Metacritic); "
        f"{checked} looked up ({via_tmdb} found through TMDB), {MAX_REQUESTS - omdb.left} OMDb requests"
        + (f", {MAX_TMDB - tmdb.left} TMDB requests" if tmdb else ""))
    return out


if __name__ == "__main__":
    run()
    sys.exit(0)
