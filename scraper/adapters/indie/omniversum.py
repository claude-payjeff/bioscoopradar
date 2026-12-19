"""Museon-Omniversum, Den Haag: the dome theatre's agenda API (www.museon-omniversum.nl/api/agenda).

The agenda page loads its items with POST /api/agenda: JSON in, JSON out, the same
query the site itself sends. Every film screening is one item with an exact start
time and a link that opens its ticket page. A filter takes one value, so this asks
for films one day at a time (8 small requests) rather than everything (several MB).
Live events (tribute shows, star parties) and lectures are left out.
"""
from __future__ import annotations

from datetime import date, timedelta

from ...common import DAYS_AHEAD
from .base import Show, text, tidy_title

CINEMA_ID = "museon-omniversum-den-haag"
SITE = "https://www.museon-omniversum.nl"
API = SITE + "/api/agenda?culture=nl-NL"
JSON_HEADERS = {"Content-Type": "application/json", "Accept": "application/json"}


def query(day: str) -> dict:
    return {"Limit": 100, "Offset": 0, "OrderItems": [{"Key": "start", "Direction": "asc"}],
            "FilterItems": [{"Key": "agendaItemType.id", "Values": ["Films"]}, {"Key": "filterDate", "Values": [day]}],
            "Text": ""}


def parse(payload: dict) -> list[Show]:
    shows = []
    for item in payload.get("items") or []:
        if (item.get("agendaItemType") or {}).get("id") != "Films" or not item.get("start"):
            continue
        title, version, flags = tidy_title(text(item.get("title")))
        url = SITE + item["detailUrl"] if str(item.get("detailUrl", "")).startswith("/") else SITE + "/agenda/"
        shows.append(Show(title, item["start"][:16], url, url.split("?")[0], version, flags))
    return shows


def fetch(http, today: date) -> list[Show]:
    shows = []
    for n in range(DAYS_AHEAD):
        r = http.post(API, json=query((today + timedelta(days=n)).isoformat()), headers=JSON_HEADERS)
        r.raise_for_status()
        shows += parse(r.json())
    return shows
