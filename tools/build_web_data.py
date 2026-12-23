"""The showtimes as the site's pages load them: small files, one per day.

data/schedule.json (written by the scraper) has every screening of the week in one 3 MB file, and
the tools keep using it. The browser only needs the day it shows, so this writes:

  data/films.json        every film with a screening: title, runtime, synopsis, poster, scores,
                         language over the whole week, and the days it plays ("on": places in
                         "days") and the choices of the genre filter it belongs to ("kinds"); plus the days, the days each cinema has screenings
                         ("cinemaDays"), the cinemas we have the programme of, and the screen formats
  data/days/<day>.json   that day's screenings, by cinema:
                         {"urlPrefix": {cinema: prefix}, "shows": {cinema: [[film, "HH:MM", version, url, flags]]}}
                         url is the part after the cinema's prefix (null: no ticket link);
                         empty fields at the end of a row are left out

A page loads films.json and the day it shows, then the other days in the background, so the
first screen needs a sixth of the data. A film or cinema page loads the days of its film or cinema. Day files of days that are gone are removed.

Run after fetch_posters, fetch_ratings, fetch_languages and fetch_trailers: python tools/build_web_data.py
"""
import json
import os
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = 3
ASSUMED_OV = "OV?"   # as in scraper/common.py
DAY_FILE = re.compile(r"\d{4}-\d{2}-\d{2}\.json")
POSTER = re.compile(r"posters/([0-9a-f]{16})\.webp")
TRAILER = re.compile(r"[A-Za-z0-9_-]{11}")
FILM_KEYS = ("title", "originalTitle", "runtime", "kijkwijzer", "genres", "isKids", "synopsis", "url", "year")
RATING_KEYS = ("imdb", "metacritic", "rt")
# Screening labels, not screen formats (scraper/common.py SPECIALS): listed apart for the filter.
SPECIALS = ("sneak", "voorpremiere", "premiere", "qa", "intro")
# The genre filter's choices, in the site's order (GENRE_CHOICES in app.js), with the names that
# cinemas and TMDB use. Children's films have a button of their own.
KINDS = {
    "action": {"action", "actie", "adventure", "avontuur", "western"},
    "comedy": {"comedy", "komedie", "romantische komedie", "romantic comedy"},
    "romance": {"romance", "romantiek", "romantische komedie", "romantic comedy"},
    "drama": {"drama"},
    "scifi": {"sci-fi", "science fiction", "sciencefiction", "fantasy"},
    "thriller": {"thriller", "crime", "misdaad", "mystery"},
    "horror": {"horror"},
    "animation": {"animation", "animatie", "stop-motion animatie", "anime"},
    "documentary": {"documentary", "documentaire"},
    "music": {"music", "muziek", "musical"},
}
ENGLISH_SUBS = "ensub"   # its own choice under "Taal van de film"


def read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return default


def compact(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def settle_version(version: str, stated: set, original: str, kids: bool) -> str:
    """What the page says about one screening: "NL", "OV", or "" when nobody really knows.

    version   what the cinema says ("OV?": it only marks dubbed screenings, and this isn't marked)
    stated    the "NL" and "OV" that cinemas state themselves for this film
    original  the film's original language ("nl", "en", ...; "" when not known)

    A wrong label is worse than none, because people buy tickets on it.
    """
    if original == "nl":
        return "NL"   # several cinemas call a Dutch film with Dutch subtitles "OV"
    if version in ("NL", "OV"):
        return version
    if version == ASSUMED_OV:
        return "OV" if "NL" not in stated and (original or stated) else ""
    if stated == {"NL"}:
        return "NL"
    # Films for grown-ups are never dubbed here; a children's film may well be.
    return "OV" if "NL" not in stated and not kids and (original or stated) else ""


def language(versions: set) -> str:
    """Over all of a film's screenings: the one version, "" when none is known, else MIX."""
    return next(iter(versions)) if len(versions) == 1 else "MIX"


def kinds_of(*genre_lists) -> list:
    names = {str(g).strip().lower() for genres in genre_lists for g in genres or []}
    return [kind for kind, known in KINDS.items() if names & known]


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
    from_tmdb = read_json(root / "data" / "languages.json", {})
    originals, tmdb_genres = from_tmdb.get("films") or {}, from_tmdb.get("genres") or {}
    stated = defaultdict(set)
    for r in schedule.get("screenings") or []:
        if isinstance(r, list) and len(r) > 3 and r[3] in ("NL", "OV"):
            stated[r[0]].add(r[3])

    by_day = defaultdict(lambda: defaultdict(list))
    versions, formats, specials = defaultdict(set), set(), set()
    for r in schedule.get("screenings") or []:
        if not isinstance(r, list) or len(r) < 3 or not re.match(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}", r[2] or ""):
            continue
        fid, cinema, start, version, url, flags = (list(r) + ["", "", ""])[:6]
        if fid not in (schedule.get("films") or {}):
            continue
        version = settle_version(version, stated[fid], originals.get(fid) or "",
                                 bool(schedule["films"][fid].get("isKids")))
        by_day[start[:10]][cinema].append((fid, start, version, url, flags))
        versions[fid].add(version)
        formats.update(f for f in str(flags or "").split(",") if f and f not in SPECIALS and f != ENGLISH_SUBS)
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
        if language(versions[fid]):
            out["language"] = language(versions[fid])
        kinds = kinds_of(f.get("genres"), tmdb_genres.get(fid))
        if kinds:
            out["kinds"] = kinds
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
