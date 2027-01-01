"""Cinemas that publish their programme as schema.org ScreeningEvent data (JSON-LD).

One page per cinema carries every coming show as structured data: film, start time,
ticket link and often language, 2D/3D and a synopsis. The visible page may show only
today; the structured data covers the whole programme. One request per cinema.

  Kok CinemaxX Harderwijk, Lelystad   kokcinemaxx.nl/films/<town>/
  Cineworld Beverwijk                 cineworld.nl/films
"""
from __future__ import annotations

import html as htmllib
import json
import re
from datetime import datetime
from urllib.parse import urljoin

from ..common import TZ, PoliteSession, Screening, SourceResult, clean_title, slugify, window

# programme page -> registry id
CINEMAS = {
    "https://www.kokcinemaxx.nl/films/harderwijk/": "kok-cinemaxx-harderwijk",
    "https://www.kokcinemaxx.nl/films/lelystad/": "kok-cinemaxx-lelystad",
    "https://www.cineworld.nl/films": "cineworld-beverwijk",
}
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; bioscoopradar/0.2; +https://github.com/claude-payjeff/bioscoopradar)",
    "Accept": "text/html",
    "Accept-Language": "nl-NL,nl;q=0.9",
}
# Some sites escape the "+" in the script type.
_JSONLD = re.compile(r'<script type="application/ld(?:\+|&#x2B;|&#43;)json"[^>]*>(.*?)</script>', re.S | re.I)
_FORMAT = re.compile(r"\s+(2D|3D)\s*$", re.I)
_LABEL = re.compile(r"\s*\((?:filmtheater|filmhuis|\d{1,2}\+)\)\s*$", re.I)
_SERIES = re.compile(r"^(?:peuter- en kleuterbios|kleuterbios|ladiesnight|ladies night|seniorenbios|poolse film:)\s*:?\s*", re.I)
_DMY = re.compile(r"^(\d{1,2})-(\d{1,2})-(\d{4})[ T](\d{1,2}):(\d{2})")   # "01-01-2027 20:00" or, since Dec 2026, "1-1-2027 20:00:00"


def screening_events(page: str) -> list[dict]:
    """Every schema.org ScreeningEvent in the page's JSON-LD blocks."""
    found = []

    def walk(node):
        if isinstance(node, list):
            for item in node:
                walk(item)
        elif isinstance(node, dict):
            if node.get("@type") == "ScreeningEvent":
                found.append(node)
            elif "@graph" in node:
                walk(node["@graph"])

    for block in _JSONLD.findall(page):
        try:
            walk(json.loads(block))
        except ValueError:
            continue
    return found


def film_title(raw: str) -> tuple[str, str, bool]:
    """'Angry Birds 3 (NL) 3D' -> ('Angry Birds 3', 'NL', True)."""
    title = htmllib.unescape(raw or "").replace("\u2019", "'").strip()
    m = _FORMAT.search(title)
    is_3d = bool(m and m.group(1).upper() == "3D")
    if m:
        title = title[: m.start()]
    title = _SERIES.sub("", _LABEL.sub("", title.strip()))
    title, version = clean_title(title)
    return _LABEL.sub("", title).strip(), version, is_3d


def local_start(value: str) -> str:
    """'2026-12-19T10:00:00+01:00' or '19-12-2026 12:45:00' -> '2026-12-19T10:00' (Amsterdam time)."""
    value = (value or "").strip()
    m = _DMY.match(value)
    if m:
        d, mo, y, h, mi = (int(x) for x in m.groups())
        return f"{y}-{mo:02d}-{d:02d}T{h:02d}:{mi:02d}"
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return ""
    if dt.tzinfo:
        dt = dt.astimezone(TZ)
    return dt.strftime("%Y-%m-%dT%H:%M")


def language_version(value) -> str:
    """inLanguage 'NL' -> NL; 'EN, NL-ond' (subtitled) or other languages -> OV."""
    if isinstance(value, list):
        value = ",".join(str(v.get("name", v)) if isinstance(v, dict) else str(v) for v in value)
    tokens = {t.strip().lower() for t in re.split(r"[,/|]", str(value or "")) if t.strip()}
    if not tokens:
        return ""
    if tokens <= {"nl", "nl-nl", "nederlands", "dutch"}:
        return "NL"
    if any("ond" in t or "sub" in t for t in tokens) or not tokens & {"nl", "nl-nl", "nederlands", "dutch"}:
        return "OV"
    return ""


def plain(text: str) -> str:
    return re.sub(r"\s+", " ", htmllib.unescape(re.sub(r"<[^>]+>", " ", text or ""))).strip()


def director_of(value) -> str:
    people = value if isinstance(value, list) else [value]
    names = [p.get("name", "").strip() for p in people if isinstance(p, dict)]
    return ", ".join(n for n in names if n)


def add_events(page_url: str, events: list[dict], cinema_id: str, days: set, result: SourceResult):
    site = re.match(r"https?://[^/]+", page_url).group(0)
    parsed = [(e, *film_title((e.get("workPresented") or {}).get("name") or e.get("name") or "")) for e in events]
    # A title listed both bare and with "(NL)" means the bare one is the original version.
    dubbed = {slugify(title) for _, title, version, _ in parsed if version == "NL"}
    for e, title, version, is_3d in parsed:
        start = local_start(e.get("startDate"))
        if start[:10] not in days or str(e.get("eventStatus", "")).endswith(("EventCancelled", "EventPostponed")):
            continue
        movie = e.get("workPresented") or {}
        version = version or language_version(e.get("inLanguage") or movie.get("inLanguage"))
        if not version and slugify(title) in dubbed:
            version = "OV"
        is_3d = is_3d or str(e.get("videoFormat", "")).upper() == "3D"
        ref = f"{site}#{slugify(title)}"  # one film for its 2D, 3D and NL/OV listings
        if ref not in result.films:
            synopsis = plain(movie.get("description") or e.get("description") or "")
            image = movie.get("image") or e.get("image") or ""
            result.films[ref] = {
                "title": title,
                "originalTitle": "",
                "kijkwijzer": None,
                "runtime": None,
                "genres": [],
                "synopsis": synopsis if len(synopsis) <= 400 else synopsis[:397].rsplit(" ", 1)[0] + "…",
                "poster": urljoin(page_url, image) if isinstance(image, str) and image else "",
                "director": director_of(movie.get("director") or e.get("director")),
                "releaseDate": "",
                "isKids": False,
                "url": movie.get("url") or page_url,
            }
        result.cinemas.setdefault(cinema_id, {"name": cinema_id, "registryId": cinema_id})
        result.screenings.append(Screening(ref, cinema_id, start, version, e.get("url") or result.films[ref]["url"],
                                           ("3D",) if is_3d else ()))


def fetch() -> SourceResult:
    result = SourceResult("jsonld")
    http = PoliteSession(min_interval=1.0, headers=HEADERS)
    days = set(window())
    for url, cinema_id in CINEMAS.items():
        try:
            r = http.get(url)
            r.raise_for_status()
            events = screening_events(r.text)
            if not events:
                result.failed.add(cinema_id)
                result.errors.append(f"{cinema_id}: no ScreeningEvent data in the page (layout changed?)")
                continue
            add_events(url, events, cinema_id, days, result)
        except Exception as e:  # noqa: BLE001
            result.failed.add(cinema_id)
            result.errors.append(f"{cinema_id}: {type(e).__name__}: {e}")
    result.requests = http.count
    return result
