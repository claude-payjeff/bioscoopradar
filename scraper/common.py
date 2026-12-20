"""Shared helpers and the result format every source adapter returns."""
from __future__ import annotations

import math
import re
import threading
import time
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import requests

TZ = ZoneInfo("Europe/Amsterdam")
DAYS_AHEAD = 8  # today + 7: the app shows 7 days, one extra so "tomorrow" stays full after midnight

# The chain sites are single-page apps whose JSON APIs refuse requests that do
# not look like a browser.
BROWSER_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "application/json",
    "Accept-Language": "nl-NL,nl;q=0.9,en;q=0.8",
}


@dataclass
class SourceResult:
    """What one adapter found. Refs are the source's own ids; the runner maps them."""
    source: str
    cinemas: dict = field(default_factory=dict)    # ref -> {name, city, lat, lon}
    films: dict = field(default_factory=dict)      # ref -> film metadata (see Film fields in run.py)
    screenings: list = field(default_factory=list)  # Screening
    errors: list = field(default_factory=list)
    requests: int = 0
    via: str = "direct"  # or "relay" (fetched through the home relay)
    failed: set = field(default_factory=set)  # registry ids whose page could not be read this run
    checked: set = field(default_factory=set)  # cinema refs whose programme was read, even if empty this week
    sites: dict = field(default_factory=dict)  # per-site detail for the health check (indie): see scraper/health.py


@dataclass
class Screening:
    film: str          # film ref within the source
    cinema: str        # cinema ref within the source
    start: str         # local time, "YYYY-MM-DDTHH:MM"
    version: str = ""  # "NL" = Dutch spoken (dub or Dutch film), "OV" = original with Dutch subtitles, "" = unknown
    url: str = ""      # booking / detail link
    flags: tuple = ()  # e.g. ("3D",), ("IMAX",)


def today_nl() -> date:
    return datetime.now(TZ).date()


def window(days: int = DAYS_AHEAD) -> list[str]:
    start = today_nl()
    return [(start + timedelta(days=i)).isoformat() for i in range(days)]


def slugify(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


_VERSION_SUFFIX = re.compile(
    r"\s*[\(\[]\s*(nl|ov|nederlandse versie|originele versie|ondertiteld|3d|imax|engels ondertiteld|english subtitles)\s*[\)\]]\s*$",
    re.I,
)


def clean_title(title: str) -> tuple[str, str]:
    """'Disney's Hexed (NL)' -> ("Disney's Hexed", "NL"). Strips repeated suffixes."""
    title = (title or "").strip()
    version = ""
    while True:
        m = _VERSION_SUFFIX.search(title)
        if not m:
            break
        tag = m.group(1).lower()
        if tag in ("nl", "nederlandse versie"):
            version = "NL"
        elif tag in ("ov", "originele versie", "ondertiteld"):
            version = version or "OV"
        title = title[: m.start()].strip()
    return title, version


def title_keys(*titles: str) -> list[str]:
    """Slugs a film can be recognised by across sources."""
    keys = []
    for t in titles:
        if not t:
            continue
        base, _ = clean_title(t)
        for variant in (base, re.sub(r"^disney'?s\s+", "", base, flags=re.I), re.sub(r"^the\s+", "", base, flags=re.I)):
            s = slugify(variant)
            if s and s not in keys:
                keys.append(s)
    return keys


KIJKWIJZER = {"al": "AL", "0": "AL", "6": "6", "9": "9", "12": "12", "14": "14", "16": "16", "18": "18"}


def normalize_kijkwijzer(value) -> str | None:
    """'al', '-12ans', '12', 'tbc' -> 'AL', '12', '12', None."""
    if value is None:
        return None
    m = re.search(r"(al|\d+)", str(value).lower())
    return KIJKWIJZER.get(m.group(1)) if m else None


GENRES_NL_EN = {
    "actie": "Action", "avontuur": "Adventure", "animatie": "Animation", "biografie": "Biography",
    "documentaire": "Documentary", "drama": "Drama", "familie": "Family", "fantasy": "Fantasy",
    "geschiedenis": "History", "horror": "Horror", "komedie": "Comedy", "misdaad": "Crime",
    "muziek": "Music", "musical": "Musical", "mysterie": "Mystery", "oorlog": "War",
    "romantiek": "Romance", "romantisch": "Romance", "sciencefiction": "Sci-Fi", "science fiction": "Sci-Fi",
    "sport": "Sport", "thriller": "Thriller", "western": "Western", "jeugd": "Family", "kinderen": "Children",
    # Pathé's names
    "kinderfilm": "Kids", "familiefilm": "Family", "fantasie": "Fantasy",
}
# Not genres: placeholders and languages.
NOT_GENRES = {"feature", "family / kids", "nog niet bekend", "onbekend", "nederlands", "overig"}


def normalize_genres(genres) -> list[str]:
    out = []
    for g in genres or []:
        g = str(g).strip()
        if not g or g.lower() in NOT_GENRES:
            continue
        g = GENRES_NL_EN.get(g.lower(), g)
        if g not in out:
            out.append(g)
    return out


KIDS_GENRES = {"family", "children", "animation", "kids"}


def looks_like_kids_film(kijkwijzer: str | None, genres: list[str]) -> bool:
    return kijkwijzer in ("AL", "6") and any(g.lower() in KIDS_GENRES for g in genres)


def haversine_km(lat1, lon1, lat2, lon2) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(h))


# Signs that a site answered with a bot check instead of its page.
BOT_CHECK = re.compile(r"cf-chl|challenge-platform|just a moment\.\.\.|attention required|captcha|_incapsula_resource|"
                       r"datadome|px-captcha|are you a robot|verify you are human|access denied|awswaf|challenge\.js|"
                       r"challenge-container", re.I)


def looks_like_bot_check(status: int, body: str) -> bool:
    """403/429/503, a small page with challenge markers (a big page may mention "captcha" in a
    contact form), or AWS WAF's small HTTP 202 challenge."""
    return (status in (403, 429, 503) or (len(body) < 30_000 and bool(BOT_CHECK.search(body)))
            or (status == 202 and len(body) < 10_000))


class PoliteSession(requests.Session):
    """A requests session with browser headers, retries and a minimum gap between requests."""

    def __init__(self, min_interval: float = 0.25, headers: dict | None = None):
        super().__init__()
        self.headers.update(headers or BROWSER_HEADERS)
        self.min_interval = min_interval
        self._last = 0.0
        self._lock = threading.Lock()
        self.count = 0
        self.bot_checks = 0   # responses that looked like a bot check (see looks_like_bot_check)

    def request(self, method, url, **kwargs):
        kwargs.setdefault("timeout", 30)
        last_exc = None
        for attempt in range(3):
            with self._lock:  # shared by worker threads: keep the gap global
                wait = self.min_interval - (time.monotonic() - self._last)
                if wait > 0:
                    time.sleep(wait)
                self._last = time.monotonic()
                self.count += 1
            try:
                r = super().request(method, url, **kwargs)
            except requests.RequestException as e:
                last_exc = e
                time.sleep(1.5 * (attempt + 1))
                continue
            if r.status_code in (429, 500, 502, 503, 504) and attempt < 2:
                time.sleep(2 * (attempt + 1))
                continue
            if not kwargs.get("stream") and looks_like_bot_check(r.status_code, r.content[:200_000].decode("utf-8", "replace")):
                self.bot_checks += 1
            return r
        raise last_exc
