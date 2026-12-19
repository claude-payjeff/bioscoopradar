"""Luxor: three cinemas in Drenthe and Overijssel (Hoogeveen, Meppel, Steenwijk) on one website.

luxor.nl/films-programma is one server-rendered page with every film, every day and all
three cinemas, with booking links. One request a night.

(Luxor Reuver, Luxor Venray and Filmtheater Luxor Zutphen are separate businesses.)
"""
from __future__ import annotations

import html as htmllib
import re

from ..common import PoliteSession, Screening, SourceResult, clean_title, slugify, window

SITE = "https://www.luxor.nl"
# The cinema's name on the page (the orange heading) -> registry id.
CINEMAS = {"hoogeveen": "luxor-hoogeveen", "meppel": "luxor-meppel", "steenwijk": "luxor-steenwijk"}
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; bioscoopradar/0.2; +https://github.com/claude-payjeff/bioscoopradar)",
    "Accept": "text/html",
    "Accept-Language": "nl-NL,nl;q=0.9",
}
FLAGS = {"3d": "3D", "dolby atmos": "Dolby Atmos", "imax": "IMAX", "4dx": "4DX"}
AGES = {"al": "AL", "6": "6", "9": "9", "12": "12", "14": "14", "16": "16", "18": "18"}

_FILM = re.compile(r'<div class="row" data-showdates=')
_TITLE = re.compile(r'<div class="title[^"]*"><a href=\'([^\']+)\'[^>]*>([^<]+)</a>')
_POSTER = re.compile(r"<img [^>]*src='([^']+)'")
_AGE = re.compile(r"icon-kijkwijzer-(al|\d+)'")
_DAY = re.compile(r'<div class="shows"[^>]*data-showdate="(\d{8})"')
_THEATRE = re.compile(r'<div class="theatres" data-theatre="\d+"[^>]*>\s*<h6[^>]*>([^<]+)</h6>')
_SHOW = re.compile(
    r'<div class="show-label"[^>]*>([^<]*)</div>\s*<div class="showtime">\s*<a href="([^"]+)"[^>]*>\s*'
    r"<span class='start'>(\d{1,2}:\d{2})</span>(.*?)</a>",
    re.S,
)
_TAGS = re.compile(r'<div class="tags">([^<]*)</div>')


def text(s: str) -> str:
    return htmllib.unescape(s or "").strip()


def parse(page: str) -> list[dict]:
    """[{title, url, poster, kijkwijzer, shows: [(cinema name, 'YYYY-MM-DD', 'HH:MM', url, label, [tags])]}]."""
    films = []
    for block in _FILM.split(page)[1:]:
        m = _TITLE.search(block)
        if not m:
            continue
        poster = _POSTER.search(block)
        age = _AGE.search(block)
        film = {
            "title": text(m.group(2)),
            "url": SITE + m.group(1),
            "poster": SITE + poster.group(1) if poster else "",
            "kijkwijzer": AGES.get(age.group(1)) if age else None,
            "shows": [],
        }
        days = list(_DAY.finditer(block))
        for i, d in enumerate(days):
            day_html = block[d.end(): days[i + 1].start() if i + 1 < len(days) else len(block)]
            day = f"{d.group(1)[:4]}-{d.group(1)[4:6]}-{d.group(1)[6:]}"
            theatres = list(_THEATRE.finditer(day_html))
            for j, t in enumerate(theatres):
                t_html = day_html[t.end(): theatres[j + 1].start() if j + 1 < len(theatres) else len(day_html)]
                for s in _SHOW.finditer(t_html):
                    tags = [text(x) for x in _TAGS.findall(s.group(4))]
                    film["shows"].append((text(t.group(1)), day, s.group(3).zfill(5), text(s.group(2)), text(s.group(1)), tags))
        films.append(film)
    return films


def flags_of(tags: list[str]) -> tuple:
    found = set()
    for tag in tags:
        for part in tag.split("/"):
            if part.strip().lower() in FLAGS:
                found.add(FLAGS[part.strip().lower()])
    return tuple(sorted(found))


def add_films(films: list[dict], days: set, result: SourceResult):
    # A title listed both bare and with "(NL)" means the bare one is the original version.
    dubbed = {slugify(clean_title(f["title"])[0]) for f in films if clean_title(f["title"])[1] == "NL"}
    for f in films:
        title, version = clean_title(f["title"])
        if not version and slugify(title) in dubbed:
            version = "OV"
        ref = f["url"]
        for cinema_name, day, time, url, label, tags in f["shows"]:
            cinema_id = CINEMAS.get(slugify(cinema_name))
            if not cinema_id or day not in days:
                continue
            if ref not in result.films:
                result.films[ref] = {
                    "title": title,
                    "originalTitle": "",
                    "kijkwijzer": f["kijkwijzer"],
                    "runtime": None,
                    "genres": [],
                    "synopsis": "",
                    "poster": f["poster"],
                    "director": "",
                    "releaseDate": "",
                    "isKids": label.lower() == "luxor kids",
                    "url": f["url"],
                }
            result.cinemas.setdefault(cinema_id, {"name": cinema_id, "registryId": cinema_id})
            result.screenings.append(Screening(ref, cinema_id, f"{day}T{time}", version, url, flags_of(tags)))


def fetch() -> SourceResult:
    result = SourceResult("luxor")
    http = PoliteSession(min_interval=1.0, headers=HEADERS)
    try:
        r = http.get(f"{SITE}/films-programma")
        r.raise_for_status()
        films = parse(r.text)
        if not films:
            result.errors.append("no films found in the programme page (layout changed?)")
        add_films(films, set(window()), result)
        missing = set(CINEMAS.values()) - set(result.cinemas)
        if films and missing:
            result.errors.append(f"no shows for {', '.join(sorted(missing))}")
    except Exception as e:  # noqa: BLE001
        result.errors.append(f"{type(e).__name__}: {e}")
    result.requests = http.count
    return result
