"""Cinema Gouda: cinemagouda.nl/films/filmagenda.

One server-rendered page with a block per day for today and the next eight days; each block
lists the films with their times, labels (2D/3D, NL/OV, Dolby Atmos) and a ticket link.
One request a night.
"""
from __future__ import annotations

import html as htmllib
import re

from ..common import PoliteSession, Screening, SourceResult, clean_title, slugify, window

PAGE_URL = "https://www.cinemagouda.nl/films/filmagenda"
SITE = "https://www.cinemagouda.nl"
CINEMA_ID = "cinema-gouda"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; bioscoopradar/0.2; +https://github.com/claude-payjeff/bioscoopradar)",
    "Accept": "text/html",
    "Accept-Language": "nl-NL,nl;q=0.9",
}
FLAGS = {"3D": "3D", "DOLBY ATMOS": "Dolby Atmos", "IMAX": "IMAX"}
KIDS_LABELS = {"kleuterbios", "peuterbios", "kinderbios"}

_DAY = re.compile(r'<div class="filmoverzicht[^"]*" id="date-(\d{2})-(\d{2})-(\d{4})">')
_ANY_DAY = re.compile(r'<div class="filmoverzicht[^"]*" id="date-')
_TITLE = re.compile(r'<a class="info-block" href="([^"]+)">\s*<h4 class="titel">\s*([^<]+?)\s*<', re.S)
_POSTER = re.compile(r'<a class="img"[^>]*>\s*<img src="([^"]+)"')
_TIME = re.compile(r'<a class="time-item[^"]*" href="([^"]+)">(.*?)</a>', re.S)
_START = re.compile(r'<span class="time">(\d{1,2}):(\d{2})</span>')
_LABEL = re.compile(r'<span class="label [^"]*"[^>]*>([^<]+)</span>')
_VERSION = re.compile(r"\s*\((NL|OV)-versie\)", re.I)
_AGE = re.compile(r"\s*\(\d{1,2}\+\)")
_SERIES = re.compile(r"^Cine\+(?: special)?:\s*", re.I)


def film_title(raw: str) -> tuple[str, str]:
    """'Cine+: Disney's Hexed (NL-versie)' -> ("Disney's Hexed", 'NL')."""
    title = htmllib.unescape(raw or "").strip()
    version = ""
    m = _VERSION.search(title)
    if m:
        version = m.group(1).upper()
        title = title[: m.start()] + title[m.end():]
    title, v = clean_title(_SERIES.sub("", _AGE.sub("", title)).strip())
    return title, version or v


def parse(page: str) -> list[dict]:
    """[{day, title, version, url, poster, labels, times: [(HH:MM, url, [labels])]}], one per film per day."""
    items = []
    starts = list(_ANY_DAY.finditer(page))
    for i, start in enumerate(starts):
        m = _DAY.match(page, start.start())
        if not m:  # the "Later" block
            continue
        day = f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
        block = page[start.end(): starts[i + 1].start() if i + 1 < len(starts) else len(page)]
        for film in block.split('<li class="film-item">')[1:]:
            t = _TITLE.search(film)
            if not t:
                continue
            title, version = film_title(t.group(2))
            head = film.split('<ul class="times">')[0]
            poster = _POSTER.search(film)
            times = []
            for href, body in _TIME.findall(film):
                s = _START.search(body)
                if s:
                    labels = [htmllib.unescape(x).strip() for x in _LABEL.findall(body)]
                    times.append((f"{int(s.group(1)):02d}:{s.group(2)}", htmllib.unescape(href), labels))
            items.append({
                "day": day,
                "title": title,
                "version": version,
                "url": htmllib.unescape(t.group(1)),
                "poster": htmllib.unescape(poster.group(1)) if poster else "",
                "labels": [htmllib.unescape(x).strip() for x in _LABEL.findall(head)],
                "times": times,
            })
    return items


def add_items(items: list[dict], days: set, result: SourceResult):
    dubbed = {slugify(it["title"]) for it in items if it["version"] == "NL"}
    for it in items:
        if it["day"] not in days:
            continue
        ref = f"{SITE}#{slugify(it['title'])}"
        for hhmm, url, labels in it["times"]:
            upper = {label.upper() for label in labels}
            if "ACTIVITEIT" in upper:  # bingo, pub quiz, comedy night
                continue
            if ref not in result.films:
                result.films[ref] = {
                    "title": it["title"],
                    "originalTitle": "",
                    "kijkwijzer": None,
                    "runtime": None,
                    "genres": [],
                    "synopsis": "",
                    "poster": it["poster"],
                    "director": "",
                    "releaseDate": "",
                    "isKids": False,
                    "url": it["url"],
                }
            if {label.lower() for label in it["labels"]} & KIDS_LABELS:
                result.films[ref]["isKids"] = True
            version = it["version"] or ("NL" if "NL" in upper else "OV" if "OV" in upper else "")
            if not version and slugify(it["title"]) in dubbed:
                version = "OV"
            flags = tuple(sorted({FLAGS[x] for x in upper if x in FLAGS}))
            result.cinemas.setdefault(CINEMA_ID, {"name": CINEMA_ID, "registryId": CINEMA_ID})
            result.screenings.append(Screening(ref, CINEMA_ID, f"{it['day']}T{hhmm}", version, url, flags))


def fetch() -> SourceResult:
    result = SourceResult("cinemagouda")
    http = PoliteSession(min_interval=1.0, headers=HEADERS)
    try:
        r = http.get(PAGE_URL)
        r.raise_for_status()
        items = parse(r.text)
        if not items:
            result.errors.append(f"{CINEMA_ID}: no day blocks in the film agenda (layout changed?)")
        add_items(items, set(window()), result)
    except Exception as e:  # noqa: BLE001
        result.errors.append(f"{CINEMA_ID}: {type(e).__name__}: {e}")
    result.requests = http.count
    return result
