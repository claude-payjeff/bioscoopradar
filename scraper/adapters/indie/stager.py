"""Venues that sell tickets through a Stager shop (<name>.stager.co).

The shop's event list (/shop/default/events) carries every coming event as schema.org JSON-LD:
an ItemList of Events with name, startDate (with UTC offset), url (the event's order page),
image (a still, mostly) and a short description. One request a night per venue.

A music venue or theatre lists films between its other events; `film` picks them out by title,
and `strip` takes the series name off ('Zienema: Robocop' -> 'Robocop').
An age rating at the end of a title ('Dikkie Dik 3 (AL)') is the Kijkwijzer; '(4+)' is
children's theatre, not a film.

Venues: Filmhuis Doesburg (films only), VERA Groningen (its Zienema film nights),
Podium Islemunda Rotterdam (Cinema Islemunda, and children's films marked with a Kijkwijzer age).
"""
from __future__ import annotations

import html as htmllib
import json
import re
from datetime import date, datetime

from ...common import TZ, normalize_kijkwijzer
from .base import Show, text, tidy_title

_LD = re.compile(r'<script type="application/ld\+json">(.*?)</script>', re.S)
_AGE = re.compile(r"\s*\((AL|6|9|12|14|16|18)\)\s*$", re.I)
KIDS = re.compile(r"\b(kinder|familie|jeugd|cinekid)", re.I)


def events(page: str) -> list[dict]:
    """The Events in the page's JSON-LD (an ItemList, or Events on their own)."""
    out = []
    for block in _LD.findall(page):
        try:
            data = json.loads(block)
        except ValueError:
            continue
        for d in data if isinstance(data, list) else [data]:
            if not isinstance(d, dict):
                continue
            if d.get("@type") == "ItemList":
                out += [i.get("item") for i in d.get("itemListElement") or [] if isinstance(i, dict) and isinstance(i.get("item"), dict)]
            elif d.get("@type") == "Event":
                out.append(d)
    return [e for e in out if e.get("@type") == "Event"]


def local_start(value: str) -> str:
    """'2026-12-23T20:00:00+01:00' -> '2026-12-23T20:00' (Dutch time, also when the shop gives UTC)."""
    try:
        dt = datetime.fromisoformat((value or "").replace("Z", "+00:00"))
    except ValueError:
        return ""
    if dt.tzinfo:
        dt = dt.astimezone(TZ)
    return dt.strftime("%Y-%m-%dT%H:%M")


def parse(page: str, film=None, strip=None) -> list[Show]:
    shows = []
    for e in events(page):
        raw = text(htmllib.unescape(e.get("name") or "")).replace("\u2019", "'")
        if film and not film(raw):
            continue
        if "Cancelled" in (e.get("eventStatus") or "") or "Postponed" in (e.get("eventStatus") or ""):
            continue
        start = local_start(e.get("startDate") or "")
        if not start:
            continue
        name = strip.sub("", raw) if strip else raw
        age = _AGE.search(name)
        name = _AGE.sub("", name)
        title, version, flags = tidy_title(name)
        if not title:
            continue
        url = e.get("url") or ""
        image = e.get("image")
        image = image[0] if isinstance(image, list) and image else image
        if not isinstance(image, str) or "ticketShopLogo" in image:  # the shop's logo stands in for a missing picture
            image = ""
        desc = text(e.get("description") or "")
        # The shop fills an empty description with "<name>, <date>, <venue>": that is no synopsis.
        if desc.startswith(raw[:20]) or re.search(r"\d{2}-\d{2}-\d{4}", desc):
            desc = ""
        kijkwijzer = normalize_kijkwijzer(age.group(1)) if age else None
        shows.append(Show(title, start, url, url, version, flags, still=image,
                          kids=kijkwijzer == "AL" or bool(KIDS.search(raw)), kijkwijzer=kijkwijzer, synopsis=desc))
    return shows


class Venue:
    """One Stager shop; has the CINEMA_ID and fetch() the indie runner expects."""

    def __init__(self, cinema_id: str, shop: str, film=None, strip: str | None = None):
        self.CINEMA_ID = cinema_id
        self.shop = shop
        self.film = film
        self.strip = re.compile(strip, re.I) if strip else None

    def fetch(self, http, today: date) -> list[Show]:
        r = http.get(f"https://{self.shop}.stager.co/shop/default/events")
        r.raise_for_status()
        if '"ItemList"' not in r.text:   # an empty programme still has an (empty) list; no list = the page changed
            raise ValueError("no event list (JSON-LD ItemList) in the shop page")
        return parse(r.text, self.film, self.strip)


_ZIENEMA = re.compile(r"^zienema\b", re.I)
_ISLEMUNDA = re.compile(r"^cinema islemunda\b", re.I)

VENUES = [
    Venue("filmhuis-doesburg", "filmhuisdoesburg"),
    Venue("vera-zienema-groningen", "vera", film=lambda t: bool(_ZIENEMA.match(t)),
          strip=r"^zienema(?:\s+x\s+[^:]+)?\s*:\s*"),
    Venue("islemunda-rotterdam", "islemunda",
          film=lambda t: bool(_ISLEMUNDA.match(t) or _AGE.search(t)),
          strip=r"^cinema islemunda\s*(?:\([^)]*\))?\s*(?:x\s+[^:]+)?\s*:\s*(?:rtm\s*-\s*)?"),
]
