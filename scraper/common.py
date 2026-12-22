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
    # "NL" = Dutch spoken (dub or Dutch film), "OV" = original version with subtitles, "" = unknown,
    # ASSUMED_OV = the source only marks dubbed screenings and this one isn't marked.
    # tools/build_web_data.py turns the last two into what the page shows.
    version: str = ""
    url: str = ""      # booking / detail link
    flags: tuple = ()  # e.g. ("3D",), ("IMAX",)


def today_nl() -> date:
    return datetime.now(TZ).date()


def window(days: int = DAYS_AHEAD) -> list[str]:
    start = today_nl()
    return [(start + timedelta(days=i)).isoformat() for i in range(days)]


ASSUMED_OV = "OV?"


def slugify(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


_VERSION_SUFFIX = re.compile(
    r"\s*[\(\[]\s*(nl|ov|nederlandse versie|originele versie|ondertiteld|3d|imax)\s*[\)\]]\s*$",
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


# English subtitles: a flag on the screening (Screening.flags), only where the cinema says so itself.
ENGLISH_SUBS = "ensub"
_EN_SUBS = r"(?:english|engelse?|eng?\.?)[\s-]*(?:subs?|subtitle[sd]|subtitling|ondertiteld|ondertiteling|ondertitels)"
_EN_SUBS_SUFFIX = re.compile(rf"\s*(?:[\(\[][^()\[\]]*\b{_EN_SUBS}\b[^()\[\]]*[\)\]]|[-–:|+]\s*(?:with |met |incl\.? )?{_EN_SUBS})\s*$", re.I)
_EN_SUBS_PREFIX = re.compile(rf"^\s*{_EN_SUBS}\s*[:|–-]\s*(?=\S)", re.I)


def english_subs_label(title: str) -> tuple[str, bool]:
    """'Godzilla Minus Zero (Japanese, English subs)' -> ('Godzilla Minus Zero', True)."""
    title = title or ""
    for pattern in (_EN_SUBS_SUFFIX, _EN_SUBS_PREFIX):
        rest = pattern.sub("", title).strip()
        if rest and rest != title.strip():
            return rest, True
    return title, False


# A release's edition or screen, not a different film: 'La La Land (10th Anniversary)',
# 'Fanny and Alexander (re-release)', 'Avengers: Doomsday (Atmos)'. A longer cut ('Extended Edition',
# "Director's Cut") is a different film to the visitor, so it is not listed here.
_EDITION_WORDS = (r"re-?release|rerelease|heruitbreng\w*|\d+(st|nd|rd|th)?\s*(anniversary|jubileum)\w*|anniversary( edition)?"
                  r"|jubileum\w*|restored|restauratie|gerestaureerd|remastered|[48]k( restoration| restauratie)?"
                  r"|(dolby )?atmos|imax|4dx|screenx|dolby cinema")
_EDITION = re.compile(rf"\s*(?:[\(\[]\s*(?:{_EDITION_WORDS})\s*[\)\]]|[-–:]\s*(?:{_EDITION_WORDS}))\s*$", re.I)
# Letters that NFKD doesn't reduce to ASCII (slugify would drop them: 'Arasında' -> 'arasnda').
_LETTERS = str.maketrans({"ı": "i", "İ": "I", "ł": "l", "Ł": "L", "ø": "o", "Ø": "O", "æ": "ae", "Æ": "AE",
                          "ß": "ss", "đ": "d", "Đ": "D", "œ": "oe", "Œ": "OE"})


# A cinema's series name before the film's title: 'Kleuterbios: Dikkie Dik 3'. Only names that say
# nothing about the screening itself: 'Prikkelarm: Laatbloeier' (a quiet screening) or a Ladies
# Night stays a separate entry, so visitors who look for that kind of screening still see it.
SERIES_PREFIX = re.compile(
    r"^\s*(kleuterbios|peuterbios|kinderbios|kidsbios|filmclub|klassieker|classics?|cult ?bios|matinee)"
    r"\s*[:|–-]\s*(?=\S)", re.I)


# A screening that is more than the film: a sneak preview, a preview before the release, a première,
# or a talk with it. Cinemas say so in the title ('You Can See Everything - voorpremière',
# 'Laatbloeier + Q&A met de regisseur', 'Voorpremière: Wicked'); the label becomes a flag on that
# cinema's screenings, and the film keeps one page. Codes, in the order the site shows them:
SPECIALS = ("sneak", "voorpremiere", "premiere", "qa", "intro")
_SPECIAL_WORDS = {
    "voorpremiere": r"voorpremi[eè]re|avant[- ]?premi[eè]re|preview",
    "premiere": r"(?:nederlandse |nl[- ])?premi[eè]re",
    "qa": r"q\s*(?:&|and|en)\s*a|nagesprek|nabespreking|filmgesprek|meet\s*(?:&|and)\s*greet|in gesprek met",
    "intro": r"inleiding|introductie|intro",
}
# Before the label: a separator, or "met"/"incl."/"plus" ('Amrum met inleiding'). After it, anything
# ('+ Q&A met regisseur Eli Brown'). A bare space is not enough: 'When Harry Met Sally' stays.
_LEAD = r"(?:\s*[-–:|+&/]\s*|\s*\(\s*|\s+(?=(?:met|incl\.?|inclusief|plus)\s))(?:(?:met|incl\.?|inclusief|plus|en)\s+)?(?:de\s+|een\s+)?"
_SPECIAL_SUFFIX = {k: re.compile(rf"{_LEAD}(?:{w})\b.*$", re.I) for k, w in _SPECIAL_WORDS.items()}
_SPECIAL_ANY = {k: re.compile(rf"\b(?:{w})\b", re.I) for k, w in _SPECIAL_WORDS.items()}
_SPECIAL_PREFIX = {k: re.compile(rf"^\s*(?:{w})\s*[:|–-]\s*(?=\S)", re.I) for k, w in _SPECIAL_WORDS.items()}
# A sneak's film is a secret: the title is only the label ('Sneak Preview', 'Verrassingsfilm').
_SNEAK_ONLY = re.compile(r"^\s*(?:sneak(?:\s*preview)?|sneak\s*peek|verrassingsfilm|surprise\s*film)\s*(?:\([^)]*\))?\s*$", re.I)
_SNEAK = re.compile(r"\bsneak\s*(?:preview|peek)?\b|\bverrassingsfilm\b", re.I)


def special_label(title: str) -> tuple[str, list[str]]:
    """'You Can See Everything - voorpremière' -> ('You Can See Everything', ['voorpremiere']);
    'Laatbloeier + Q&A met de regisseur' -> ('Laatbloeier', ['qa']); 'Verrassingsfilm' -> ('Sneak Preview', ['sneak'])."""
    title = title or ""
    if _SNEAK_ONLY.match(title):
        return "Sneak Preview", ["sneak"]
    tags = ["sneak"] if _SNEAK.search(title) else []
    changed = True
    while changed:
        changed = False
        for code in _SPECIAL_WORDS:
            for pattern in (_SPECIAL_SUFFIX[code], _SPECIAL_PREFIX[code]):
                m = pattern.search(title)
                rest = (title[:m.start()] + title[m.end():]).strip() if m else ""
                if not rest:
                    continue
                # the label and whatever followed it: '(voorpremière) + nagesprek' holds two
                tags += [c for c, w in _SPECIAL_ANY.items() if w.search(m.group(0)) and c not in tags]
                title, changed = rest, True
    return title.strip(" -–:|+&/("), sorted(tags, key=SPECIALS.index)


def strip_series(title: str) -> str:
    """'Kleuterbios: Dikkie Dik 3: Dikkie Dik krijgt bezoek' -> 'Dikkie Dik 3: Dikkie Dik krijgt bezoek'."""
    return SERIES_PREFIX.sub("", title or "", count=1)


def strip_edition(title: str) -> str:
    """'La La Land ( 10th Anniversary)' -> 'La La Land'. Repeats: '... (4K) (re-release)'."""
    title = (title or "").strip()
    while True:
        m = _EDITION.search(title)
        if not m or not title[: m.start()].strip():
            return title
        title = title[: m.start()].strip()


def title_keys(*titles: str) -> list[str]:
    """Slugs a film can be recognised by across sources. The first is the film's id (the title
    without edition label, as before, so a film's address doesn't change).

    Variants: the bare title, without 'Disney('s)' or a leading 'The', '&' read as 'and', and one
    key that ignores word order ('2 Aile Arasında' = 'Aile Arasında 2';
    'Dag van de korte film 2026 - Europees kinderprogramma' = 'Europees kinderprogramma Dag van de Korte Film 2026')."""
    keys = []

    def add(s):
        if s and s not in keys:
            keys.append(s)

    for t in titles:
        if not t:
            continue
        base = strip_edition(clean_title(t.translate(_LETTERS))[0])
        anded = re.sub(r"\s*&\s*", " and ", base)
        for variant in (base, anded, strip_series(base), strip_series(anded)):
            for v in (variant, re.sub(r"^disney('?s)?\s+", "", variant, flags=re.I), re.sub(r"^the\s+", "", variant, flags=re.I)):
                add(slugify(v))
    for t in titles:
        words = slugify(strip_series(strip_edition(clean_title((t or "").translate(_LETTERS))[0])).replace("&", " and ")).split("-")
        if len(words) > 1:
            add("~" + "-".join(sorted(words)))
    return keys


_YOUTUBE = re.compile(r"^https?://(?:www\.|m\.)?(?:youtube(?:-nocookie)?\.com/(?:watch\?(?:.*&)?v=|embed/|shorts/|v/)|youtu\.be/)"
                      r"([A-Za-z0-9_-]{11})(?![A-Za-z0-9_-])")


def youtube_id(url) -> str:
    """'https://www.youtube.com/embed/nMQKPU006BE?v=nMQKPU006BE' -> 'nMQKPU006BE'; anything else -> ''."""
    m = _YOUTUBE.match((url or "").strip()) if isinstance(url, str) else None
    return m.group(1) if m else ""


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
