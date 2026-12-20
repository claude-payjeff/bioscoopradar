"""Het Veur Theater Leidschendam: one film a month, on hetveurtheater.nl/film/.

The page carries each coming screening as a schema.org Event in JSON-LD, named
"Film: <title>", with its start time and the performance page (which sells tickets).
"""
from __future__ import annotations

import json
import re
from datetime import date

from .base import Show, tidy_title

CINEMA_ID = "het-veur-theater-leidschendam"
URL = "https://www.hetveurtheater.nl/film/"

_JSONLD = re.compile(r'<script type="application/ld\+json"[^>]*>(.*?)</script>', re.S)
_FILM = re.compile(r"^\s*film(?:\s+\w+)?\s*:\s*", re.I)  # "Film: Wen er maar aan", "Film januari: ..."
_START = re.compile(r"^(\d{4}-\d{2}-\d{2})T(\d{2}):(\d{2})")


def parse(page: str) -> list[Show]:
    shows = []
    for block in _JSONLD.findall(page):
        try:
            data = json.loads(block)
        except ValueError:
            continue
        for event in data if isinstance(data, list) else [data]:
            if not isinstance(event, dict) or event.get("@type") != "Event":
                continue
            name, start = event.get("name") or "", _START.match(event.get("startDate") or "")
            if not (start and _FILM.match(name)):
                continue
            title, version, flags = tidy_title(_FILM.sub("", name).replace("\xa0", " "))
            url = (event.get("offers") or {}).get("url") or event.get("url") or URL
            image = event.get("image") or ""
            shows.append(Show(title, f"{start.group(1)}T{start.group(2)}:{start.group(3)}", url, url, version, flags,
                              image if isinstance(image, str) else ""))
    return shows


def fetch(http, today: date) -> list[Show]:
    r = http.get(URL)
    r.raise_for_status()
    return parse(r.text)
