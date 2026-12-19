"""Cinemas on Vista's classic web ticketing ("Browsing" pages).

Each cinema has one server-rendered page with every film it is showing and every coming
session, with the language (OV/NL), 2D/3D and a ticket link. One request per cinema.

  Foroxity Filmarena Roermond   foroxity.nl/Browsing/Cinemas/Details/0000000002
  Foroxity Sittard              foroxity.nl/Browsing/Cinemas/Details/0000000001
"""
from __future__ import annotations

import html as htmllib
import re
from urllib.parse import unquote, urljoin

from ..common import PoliteSession, Screening, SourceResult, clean_title, slugify, window

# cinema page -> registry id
CINEMAS = {
    "https://foroxity.nl/Browsing/Cinemas/Details/0000000002": "foroxity-filmarena-roermond",
    "https://foroxity.nl/Browsing/Cinemas/Details/0000000001": "foroxity-sittard",
}
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; bioscoopradar/0.2; +https://github.com/claude-payjeff/bioscoopradar)",
    "Accept": "text/html",
    "Accept-Language": "nl-NL,nl;q=0.9",
}
AGES = {"AL": "AL", "6": "6", "9": "9", "12": "12", "14": "14", "16": "16", "18": "18"}
# Session attributes -> the flags the app shows.
FLAGS = {"3D": "3D", "3D HFR": "3D", "IMAX": "IMAX", "DolbyAtmos": "Dolby Atmos", "4DX": "4DX"}
# Language tags in a title that mean a subtitled original version.
_FOREIGN = re.compile(r"\s*\((?:EN|FR|ES|DE|IT|PL|TK|TR|JP|KR)\)\s*$")
_EXTRA = re.compile(r"\s*\((Infinity Vision|IMAX|(?:Dolby )?Atmos)\)\s*$", re.I)
_3D = re.compile(r"\s+3D\b", re.I)

_TITLE = re.compile(r'<a href="([^"]+)">\s*<h3 class="film-title">([^<]+)</h3>')
_POSTER = re.compile(r'<img src="([^"]*FilmPosterGraphic[^"]*)"')
_RATING = re.compile(r"RatingIconGraphic/([^?\"]+)")
_SESSION = re.compile(r'<a href="([^"]+)" class="session-time[^"]*">(.*?)</a>', re.S)
_ATTRIBUTE = re.compile(r"AttributeIconGraphic/([^?\"]+)")
_TIME = re.compile(r'<time datetime="(\d{4}-\d{2}-\d{2}T\d{2}:\d{2})')


def film_title(raw: str) -> tuple[str, str, set]:
    """'Avengers: Doomsday 3D (Infinity Vision)' -> ('Avengers: Doomsday', '', {'3D'})."""
    title = htmllib.unescape(raw or "").strip()
    foreign = bool(_FOREIGN.search(title))
    title = _FOREIGN.sub("", title)
    flags = set()
    extra = _EXTRA.search(title)
    if extra:
        flags |= {"Dolby Atmos"} if "atmos" in extra.group(1).lower() else {"IMAX"} if extra.group(1).upper() == "IMAX" else set()
        title = title[: extra.start()]
    title, version = clean_title(title)
    if _3D.search(title):
        flags.add("3D")
    title = _3D.sub("", title).strip()
    return title, version or ("OV" if foreign else ""), flags


def parse(page: str, page_url: str) -> list[dict]:
    """[{title, version, flags, url, poster, kijkwijzer, sessions: [(start, url, [attributes])]}]."""
    films = []
    for block in page.split('<div class="film-item')[1:]:
        m = _TITLE.search(block)
        if not m:
            continue
        title, version, flags = film_title(m.group(2))
        poster = _POSTER.search(block)
        rating = _RATING.search(block)
        sessions = []
        for href, body in _SESSION.findall(block):
            t = _TIME.search(body)
            if t:
                attributes = [unquote(a) for a in _ATTRIBUTE.findall(body)]
                sessions.append((t.group(1), urljoin(page_url, htmllib.unescape(href)), attributes))
        films.append({
            "title": title,
            "version": version,
            "flags": flags,
            "url": urljoin(page_url, htmllib.unescape(m.group(1))),
            "poster": urljoin(page_url, htmllib.unescape(poster.group(1))) if poster else "",
            "kijkwijzer": AGES.get(rating.group(1)) if rating else None,
            "sessions": sessions,
        })
    return films


def add_cinema(page: str, page_url: str, cinema_id: str, days: set, result: SourceResult) -> int:
    site = re.match(r"https?://[^/]+", page_url).group(0)
    films = parse(page, page_url)
    dubbed = {slugify(f["title"]) for f in films if f["version"] == "NL"}
    count = 0
    for film in films:
        ref = f"{site}#{slugify(film['title'])}"  # one film for its 2D, 3D and NL/OV listings
        for start, url, attributes in film["sessions"]:
            if start[:10] not in days:
                continue
            if ref not in result.films:
                result.films[ref] = {
                    "title": film["title"],
                    "originalTitle": "",
                    "kijkwijzer": film["kijkwijzer"],
                    "runtime": None,
                    "genres": [],
                    "synopsis": "",
                    "poster": film["poster"],
                    "director": "",
                    "releaseDate": "",
                    "isKids": False,
                    "url": film["url"],
                }
            entry = result.films[ref]
            entry["kijkwijzer"] = entry["kijkwijzer"] or film["kijkwijzer"]
            if "Kids" in attributes:
                entry["isKids"] = True
            version = film["version"] or ("NL" if "NL" in attributes else "OV" if "OV" in attributes else "")
            if not version and slugify(film["title"]) in dubbed:
                version = "OV"
            flags = film["flags"] | {FLAGS[a] for a in attributes if a in FLAGS}
            result.cinemas.setdefault(cinema_id, {"name": cinema_id, "registryId": cinema_id})
            result.screenings.append(Screening(ref, cinema_id, start, version, url, tuple(sorted(flags))))
            count += 1
    return count


def fetch() -> SourceResult:
    result = SourceResult("vista")
    http = PoliteSession(min_interval=1.0, headers=HEADERS)
    days = set(window())
    for url, cinema_id in CINEMAS.items():
        try:
            r = http.get(url)
            r.raise_for_status()
            if 'class="film-item' not in r.text:
                result.failed.add(cinema_id)
                result.errors.append(f"{cinema_id}: no film list in the page (layout changed?)")
                continue
            add_cinema(r.text, url, cinema_id, days, result)
        except Exception as e:  # noqa: BLE001
            result.failed.add(cinema_id)
            result.errors.append(f"{cinema_id}: {type(e).__name__}: {e}")
    result.requests = http.count
    return result
