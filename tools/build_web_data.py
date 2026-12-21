"""The showtimes as the site's pages load them: small files, one per day.

data/schedule.json (written by the scraper) has every screening of the week in one 3 MB file, and
the tools keep using it. The browser only needs the day it shows, so this writes:

  data/films.json        every film with a screening: title, runtime, synopsis, poster, scores,
                         language over the whole week, and the days it plays ("on": places in
                         "days"); plus the days, the days each cinema has screenings
                         ("cinemaDays"), the cinemas we have the programme of, and the screen formats
  data/days/<day>.json   that day's screenings, by cinema:
                         {"urlPrefix": {cinema: prefix}, "shows": {cinema: [[film, "HH:MM", version, url, flags]]}}
                         url is the part after the cinema's prefix (null: no ticket link);
                         empty fields at the end of a row are left out

A page loads films.json and the day it shows, then the other days in the background, so the
first screen needs a sixth of the data. A film or cinema page loads the days of its film or cinema. Day files of days that are gone are removed.

Run after fetch_posters, fetch_ratings and fetch_trailers: python tools/build_web_data.py
"""
import json
import os
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = 3
DAY_FILE = re.compile(r"\d{4}-\d{2}-\d{2}\.json")
POSTER = re.compile(r"posters/([0-9a-f]{16})\.webp")
TRAILER = re.compile(r"[A-Za-z0-9_-]{11}")
FILM_KEYS = ("title", "originalTitle", "runtime", "kijkwijzer", "genres", "isKids", "synopsis", "url", "year")
RATING_KEYS = ("imdb", "metacritic", "rt")
# Screening labels, not screen formats (scraper/common.py SPECIALS): listed apart for the filter.
SPECIALS = ("sneak", "voorpremiere", "premiere", "qa", "intro")


def read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return default


def compact(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def language(versions: set) -> str:
    """Same rule as the page: one version for every screening, else MIX; nothing known: OV."""
    versions = {v for v in versions if v}
    return next(iter(versions)) if len(versions) == 1 else ("OV" if not versions else "MIX")


def url_prefix(urls: list) -> str:
    """The start the ticket links of one cinema on one day share (often all but a number)."""
    urls = [u for u in urls if u]
    return os.path.commonprefix(urls) if len(urls) > 1 else ""


def row(fid, start, version, url, flags, prefix):
    item = [fid, start[11:16], version or "", None if not url else url[len(prefix):], flags or ""]
    while len(item) > 2 and item[-1] in ("", None):
        item.pop()
    return item


def build(root: Path = ROOT, log=print) -> dict:
    root = Path(root)
    schedule = read_json(root / "data" / "schedule.json", {})
    posters = (read_json(root / "data" / "posters.json", {}).get("films") or {})
    ratings_file = read_json(root / "data" / "ratings.json", {})
    ratings = ratings_file.get("films") or {}
    trailers = read_json(root / "data" / "trailers.json", {}).get("films") or {}

    by_day = defaultdict(lambda: defaultdict(list))
    versions, formats, specials = defaultdict(set), set(), set()
    for r in schedule.get("screenings") or []:
        if not isinstance(r, list) or len(r) < 3 or not re.match(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}", r[2] or ""):
            continue
        fid, cinema, start, version, url, flags = (list(r) + ["", "", ""])[:6]
        if fid not in (schedule.get("films") or {}):
            continue
        by_day[start[:10]][cinema].append((fid, start, version, url, flags))
        versions[fid].add(version or "")
        formats.update(f for f in str(flags or "").split(",") if f and f not in SPECIALS)
        specials.update(f for f in str(flags or "").split(",") if f in SPECIALS)

    films = {}
    for fid in sorted(versions):
        f = schedule["films"][fid]
        out = {k: f[k] for k in FILM_KEYS if f.get(k)}
        poster = POSTER.fullmatch(posters.get(fid) or "")
        if poster:
            out["poster"] = poster.group(1)
        if TRAILER.fullmatch(trailers.get(fid) or ""):
            out["trailer"] = trailers[fid]   # a YouTube video id
        scores = {k: ratings[fid][k] for k in RATING_KEYS if k in (ratings.get(fid) or {})}
        if scores:
            out["ratings"] = scores
        out["language"] = language(versions[fid])
        films[fid] = out

    days = sorted(by_day)
    film_days, cinema_days = defaultdict(set), defaultdict(set)
    for i, day in enumerate(days):
        for cinema, rows in by_day[day].items():
            cinema_days[cinema].add(i)
            for x in rows:
                film_days[x[0]].add(i)
    for fid, film in films.items():
        film["on"] = sorted(film_days[fid])
    meta = {"schemaVersion": SCHEMA, "updatedAt": schedule.get("updatedAt"), "days": days,
            "cinemaDays": {c: sorted(v) for c, v in sorted(cinema_days.items())},
            "covered": sorted(schedule.get("cinemaSources") or {}), "formats": sorted(formats),
            "specials": [s for s in SPECIALS if s in specials],
            "ratingsSource": ratings_file.get("source") or "", "films": films}
    written = write_if_changed(root / "data" / "films.json", compact(meta))

    day_dir = root / "data" / "days"
    day_dir.mkdir(exist_ok=True)
    for day in days:
        prefixes, shows = {}, {}
        for cinema in sorted(by_day[day]):
            rows = sorted(by_day[day][cinema], key=lambda x: (x[1], x[0]))
            prefix = url_prefix([x[3] for x in rows])
            if prefix:
                prefixes[cinema] = prefix
            shows[cinema] = [row(*x, prefix) for x in rows]
        doc = {"schemaVersion": SCHEMA, "day": day, "updatedAt": schedule.get("updatedAt"),
               "urlPrefix": prefixes, "shows": shows}
        written += write_if_changed(day_dir / f"{day}.json", compact(doc))
    removed = 0
    for path in day_dir.iterdir():
        if DAY_FILE.fullmatch(path.name) and path.stem not in days:
            path.unlink()
            removed += 1
    log(f"Browser data: {len(films)} films, {len(days)} days, {written} files written, {removed} removed")
    return meta


def write_if_changed(path: Path, text: str) -> int:
    if path.exists() and path.read_text(encoding="utf-8") == text:
        return 0
    path.write_text(text, encoding="utf-8")
    return 1


if __name__ == "__main__":
    build()
    sys.exit(0)
