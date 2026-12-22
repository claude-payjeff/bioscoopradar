"""Cineville member theatres (about 80 filmtheaters and arthouses).

Cineville's own site runs on a public JSON API (HAL style) at api.cineville.nl:
  GET  /venues?page[limit]=1000        -> every theatre, with the slug the site uses
  POST /events/search  {startDate, ...} -> screenings, up to 1000 per page; the
                                            next page is POSTed to _links.next
  POST /productions/search {id: {in}}   -> the films those screenings belong to
So the whole country for the coming week is about a dozen requests.

Theatres map to data/cinemas.json through its "cineville" field (the venue
slug), never by distance: arthouses often sit a few hundred metres from a
chain cinema.
"""
from __future__ import annotations

import re
from datetime import datetime, time, timedelta, timezone

from ..common import ENGLISH_SUBS, TZ, PoliteSession, Screening, SourceResult, clean_title, today_nl, window
from . import ticketlinks

API = "https://api.cineville.nl"
SITE = "https://cineville.nl/nl-NL"
PAGE = 1000
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; bioscoopradar/0.2; +https://github.com/claude-payjeff/bioscoopradar)",
    "Accept": "application/json",
    "Content-Type": "application/json",
}
FLAGS = {"70mm": "70mm", "englishSubs": ENGLISH_SUBS}
_YEAR_OR_RERELEASE = re.compile(r"\s*\((?:\d{4}|re-?release|restored|restauratie|4k)\)\s*$", re.I)


def film_title(raw: str) -> tuple[str, str]:
    """'Youth (2015)' -> ('Youth', ''); 'Het lied van de zee (NL)' -> ('Het lied van de zee', 'NL')."""
    title, version = clean_title(raw)
    while True:
        stripped = _YEAR_OR_RERELEASE.sub("", title).strip()
        if stripped == title:
            break
        title, more = clean_title(stripped)
        version = version or more
    return title, version


def _lang(code: str) -> str:
    return (code or "").split("-")[0].lower()


def screening_version(title_version: str, spoken: list, subtitles: list) -> str:
    """NL = Dutch spoken, OV = original version; '' when it can't be told."""
    if title_version:
        return title_version
    langs = {_lang(c) for c in spoken or [] if c}
    if langs == {"nl"}:
        return "NL"
    if langs and "nl" not in langs:
        return "OV"
    if not langs and any(_lang(s) in ("nl", "en") for s in subtitles or []):
        return "OV"
    return ""


def local_start(iso: str) -> str:
    """'2026-12-19T19:30:00.000Z' -> '2026-12-19T20:30' (Amsterdam time)."""
    dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    return dt.astimezone(TZ).strftime("%Y-%m-%dT%H:%M")


def window_utc(days: list[str]) -> tuple[str, str]:
    first = datetime.combine(datetime.fromisoformat(days[0]).date(), time(0), TZ)
    end = datetime.combine(datetime.fromisoformat(days[-1]).date() + timedelta(days=1), time(0), TZ)
    fmt = "%Y-%m-%dT%H:%M:%SZ"
    return first.astimezone(timezone.utc).strftime(fmt), end.astimezone(timezone.utc).strftime(fmt)


def parse_venues(payload) -> dict:
    """venue id -> {slug, name, city, lat, lon}"""
    out = {}
    for v in (payload.get("_embedded") or {}).get("venues") or []:
        a = v.get("address") or {}
        out[v["id"]] = {"slug": v.get("slug") or v["id"], "name": v.get("name") or "", "city": a.get("city") or "",
                        "lat": a.get("latitude"), "lon": a.get("longitude")}
    return out


_MD_LINK = re.compile(r"\[([^\]]+)\]\([^)]*\)")
_MD_EMPHASIS = re.compile(r"(?<!\w)(\*\*|__|\*|_)(?=\S)(.+?)(?<=\S)\1(?!\w)")


def plain_text(markdown: str) -> str:
    """Cineville writes descriptions in Markdown; the app shows plain text."""
    text = _MD_LINK.sub(r"\1", markdown or "")
    text = _MD_EMPHASIS.sub(r"\2", text)
    return re.sub(r"\s+", " ", text).strip()


def imgix(url: str, width: int) -> str:
    """Ask Cineville's image service for a smaller copy."""
    return f"{url}?w={width}&auto=format" if url.startswith("https://culturekit-assets.imgix.net/") else url


def film_meta(p: dict) -> dict:
    attrs = p.get("attributes") or {}
    loc = p.get("localizableAttributes") or {}
    title, _ = film_title(p.get("title") or "")
    assets = p.get("assets") or {}
    poster = (assets.get("poster") or {}).get("url") or ""
    # Older films often have no poster at Cineville, only a cover: a wide still from the film.
    # fetch_posters turns it into a poster-shaped picture when no source has a real poster.
    still = (assets.get("cover") or {}).get("url") or ""
    synopsis = plain_text(loc.get("shortDescription") or "") or plain_text(loc.get("description") or "")
    if len(synopsis) > 300:   # cut at a word, not in the middle of one
        synopsis = synopsis[:299].rsplit(" ", 1)[0].rstrip(",;:—–- ") + "…"
    return {
        "title": title,
        "originalTitle": "",
        "kijkwijzer": None,
        "runtime": attrs.get("duration") or None,
        "spoken": list(dict.fromkeys(_lang(c) for c in attrs.get("spokenLanguages") or [] if c)),   # what you hear, most first
        "genres": [],
        "synopsis": synopsis,
        "poster": imgix(poster, 480),
        "still": imgix(still, 720),
        "director": ", ".join(attrs.get("directors") or []),
        "releaseDate": (attrs.get("premiereDate") or "")[:10],
        "year": attrs.get("releaseYear") or None,   # production year; premiereDate is the Dutch (re-)release
        "isKids": False,  # Cineville has no genres or age ratings; chains fill this in when they show the film too
        "url": f"{SITE}/films/{p['slug']}" if p.get("slug") else "",
    }


# Venues whose own site another adapter reads: Cineville lists only some of their screenings
# (Melkweg, Ventilator) or has no ticket links for them (Cinecittà), and the first source with
# screenings for a cinema would claim it.
OWN_SITE = {"melkweg", "ventilator-cinema", "cinecitta"}


def add_screenings(events: list, venues: dict, productions: dict, days: set, result: SourceResult):
    for e in events:
        prod = productions.get(e.get("productionId"))
        venue = venues.get(e.get("venueId"))
        if prod is None or venue is None or e.get("isHidden") or venue["slug"] in OWN_SITE:
            continue
        start = local_start(e["startDate"])
        if start[:10] not in days:
            continue
        ref = venue["slug"]
        result.cinemas.setdefault(ref, {"name": venue["name"], "city": venue["city"], "lat": venue["lat"],
                                        "lon": venue["lon"], "cineville": ref})
        film_ref = prod["id"]
        if film_ref not in result.films:
            result.films[film_ref] = film_meta(prod)
        attrs = e.get("attributes") or {}
        _, title_version = film_title(prod.get("title") or "")
        version = screening_version(title_version, (prod.get("attributes") or {}).get("spokenLanguages"),
                                    attrs.get("subtitles"))
        flags = tuple(sorted({FLAGS[t] for t in attrs.get("tags") or [] if t in FLAGS}
                             | ({ENGLISH_SUBS} if any(_lang(s) == "en" for s in attrs.get("subtitles") or []) else set())))
        # No ticket link: leave it empty, so the page links the cinema's own site and says "Website".
        # (Cineville's film page has information only; you can't buy tickets there.)
        url = e.get("ticketingUrl") or ""
        result.screenings.append(Screening(film_ref, ref, start, version, url, flags))


def _search(http, path: str, body: dict) -> list:
    """POST a search and follow its pages; returns every embedded item."""
    items, url = [], API + path
    for _ in range(100):  # safety stop: 100k items
        r = http.post(url, json=body)
        r.raise_for_status()
        data = r.json()
        embedded = data.get("_embedded") or {}
        items.extend(next(iter(embedded.values()), []) if embedded else [])
        nxt = ((data.get("_links") or {}).get("next") or {}).get("href")
        if not nxt:
            return items
        url = API + nxt
    raise RuntimeError(f"{path}: too many pages")


def fetch() -> SourceResult:
    result = SourceResult("cineville")
    http = PoliteSession(min_interval=0.5, headers=HEADERS)
    days = window()
    gte, lt = window_utc(days)
    try:
        r = http.get(f"{API}/venues", params={"page[limit]": PAGE})
        r.raise_for_status()
        venues = parse_venues(r.json())
        events = _search(http, "/events/search", {
            "startDate": {"gte": gte, "lt": lt},
            "productionId": {"isNull": False},
            "isHidden": {"eq": False},
            "sort": {"startDate": "asc"},
            "page": {"limit": PAGE},
        })
        ids = sorted({e["productionId"] for e in events if e.get("productionId")})
        productions = {}
        for i in range(0, len(ids), 200):
            for p in _search(http, "/productions/search", {"id": {"in": ids[i:i + 200]}, "page": {"limit": PAGE}}):
                productions[p["id"]] = p
        missing = len(ids) - len(productions)
        if missing:
            result.errors.append(f"{missing} films not found")
        add_screenings(events, venues, productions, set(days), result)
        # A few cinemas' own booking links, where Cineville has none (see ticketlinks.py).
        ticketlinks.fill(result, http, today_nl())
    except Exception as e:  # noqa: BLE001
        result.errors.append(f"{type(e).__name__}: {e}")
    result.requests = http.count
    return result
