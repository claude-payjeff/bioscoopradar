"""Cinemas whose website runs on Tricket (an Astro site): Movieskoop Emmeloord, Bios Hardenberg.

The home page's schedule grid is an Astro island whose props hold every production with
all its screenings (UTC start, hall, ticket link), Kijkwijzer codes, language and
runtime. One request per cinema.
"""
from __future__ import annotations

import html as htmllib
import json
import re

from ..common import PoliteSession, Screening, SourceResult, clean_title, slugify, window
from .cineville import local_start, plain_text

SITES = {
    "https://www.movieskoop.nl": "movieskoop-cinemas-emmeloord",
    "https://www.bioshardenberg.nl": "bios-hardenberg",
}
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; bioscoopradar/0.2; +https://github.com/claude-payjeff/bioscoopradar)",
    "Accept": "text/html",
    "Accept-Language": "nl-NL,nl;q=0.9",
}
AGES = {"NL_AGE_ALL": "AL", "NL_AGE_6": "6", "NL_AGE_9": "9", "NL_AGE_12": "12", "NL_AGE_14": "14",
        "NL_AGE_16": "16", "NL_AGE_18": "18"}
_ISLAND = re.compile(r"<astro-island\b[^>]*?\bprops=\"([^\"]*)\"", re.S)
_FORMAT = re.compile(r"\s*\((2D|3D)(?:\s+(NL|OV))?\)\s*$", re.I)
_SUFFIX = re.compile(r"\s+cinema\s*\+\s*$", re.I)
_ARTICLE = re.compile(r"^(.*?),\s*(The|De|Het|Les|Le|La|Il|El|Die|Der|Das)\b(.*)$")
_NOT_FILMS = re.compile(r"\bsim ?racing\b", re.I)


def astro_value(value):
    """Astro serialises island props as [type, value] pairs: 0 plain/object, 1 array, 3 date, ..."""
    if isinstance(value, list) and len(value) == 2 and isinstance(value[0], int):
        kind, inner = value
        if kind == 0 and isinstance(inner, dict):
            return {k: astro_value(v) for k, v in inner.items()}
        if kind == 1 and isinstance(inner, list):
            return [astro_value(v) for v in inner]
        return inner
    if isinstance(value, dict):
        return {k: astro_value(v) for k, v in value.items()}
    return value


def productions(page: str) -> list[dict]:
    for raw in _ISLAND.findall(page):
        try:
            props = astro_value(json.loads(htmllib.unescape(raw)))
        except ValueError:
            continue
        if isinstance(props, dict) and isinstance(props.get("productions"), list):
            return props["productions"]
    return []


def localized(value) -> str:
    """Texts come per locale: {'nl-NL': '...'}."""
    if isinstance(value, dict):
        return value.get("nl-NL") or next((v for v in value.values() if isinstance(v, str) and v), "")
    return value if isinstance(value, str) else ""


def film_title(raw: str) -> tuple[str, str, bool]:
    """'Cat in the Hat, The (2D NL)' -> ('The Cat in the Hat', 'NL', False)."""
    title = (raw or "").strip()
    version, is_3d = "", False
    m = _FORMAT.search(title)
    if m:
        is_3d = m.group(1).upper() == "3D"
        version = (m.group(2) or "").upper()
        title = title[: m.start()]
    title = _SUFFIX.sub("", title.strip())
    title, suffix_version = clean_title(title)
    a = _ARTICLE.match(title)
    if a:  # "Hunger Games: Sunrise on the Reaping, The" -> "The Hunger Games: Sunrise on the Reaping"
        title = f"{a.group(2)} {a.group(1)}{a.group(3)}"
    return title.strip(), version or suffix_version, is_3d


def version_of(title_version: str, language: str | None) -> str:
    if title_version:
        return title_version
    langs = {x.strip().lower() for x in (language or "").split(",") if x.strip()}
    if langs == {"nederlands"}:
        return "NL"
    if langs and "nederlands" not in langs:
        return "OV"
    return ""


def add_productions(site: str, cinema_id: str, prods: list[dict], days: set, result: SourceResult):
    for p in prods:
        title, title_version, is_3d = film_title(p.get("title") or "")
        if not title or _NOT_FILMS.search(title):
            continue
        version = version_of(title_version, p.get("language"))
        ratings = p.get("contentRatings") or []
        ref = f"{site}#{slugify(title)}"  # 2D/3D and NL/OV listings are one film
        url = f"{site}/films/{p.get('slug')}" if p.get("slug") else site
        for s in p.get("screenings") or []:
            if not s.get("startAtUtc"):
                continue
            start = local_start(s["startAtUtc"])
            if start[:10] not in days:
                continue
            if ref not in result.films:
                synopsis = plain_text(re.sub(r"<[^>]+>", " ", localized(p.get("shortDescription")) or localized(p.get("description"))))
                synopsis = re.sub(r"\s+", " ", synopsis).strip()
                result.films[ref] = {
                    "title": title,
                    "originalTitle": "",
                    "kijkwijzer": next((AGES[r] for r in ratings if r in AGES), None),
                    "runtime": p.get("durationInMinutes") or None,
                    "genres": [],
                    "synopsis": synopsis if len(synopsis) <= 400 else synopsis[:397].rsplit(" ", 1)[0] + "…",
                    "poster": p.get("thumbnail") or "",
                    "director": p.get("directedBy") if isinstance(p.get("directedBy"), str) else "",
                    "releaseDate": (p.get("releaseDate") or "")[:10],
                    "isKids": False,
                    "url": url,
                }
            result.cinemas.setdefault(cinema_id, {"name": cinema_id, "registryId": cinema_id})
            result.screenings.append(Screening(ref, cinema_id, start, version, s.get("url") or url,
                                               ("3D",) if is_3d else ()))


def fetch() -> SourceResult:
    result = SourceResult("tricket")
    http = PoliteSession(min_interval=1.0, headers=HEADERS)
    days = set(window())
    for site, cinema_id in SITES.items():
        try:
            r = http.get(site + "/")
            r.raise_for_status()
            prods = productions(r.text)
            if not prods:
                result.failed.add(cinema_id)
                result.errors.append(f"{cinema_id}: no schedule data in the page (layout changed?)")
                continue
            add_productions(site, cinema_id, prods, days, result)
        except Exception as e:  # noqa: BLE001
            result.failed.add(cinema_id)
            result.errors.append(f"{cinema_id}: {type(e).__name__}: {e}")
    result.requests = http.count
    return result
