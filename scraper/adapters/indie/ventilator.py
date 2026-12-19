"""Ventilator Cinema (OT301, Amsterdam): run by Amsterdam Alternative.

Amsterdam Alternative's agenda loads its events from a JSON feed for a span of months:
each item has a venue ("OT301"), a room ("-Ventilator Cinema"), a type ("Film") and a
Unix start time. Films are the items of type Film in the Ventilator room (the room
also hosts parties and talks). One request, for this month and the next.
"""
from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

from .base import Show, text, tidy_title

CINEMA_ID = "ventilator-cinema-ot301-amsterdam"
FEED = "https://amsterdamalternative.nl/services/get-events-past-v25.php"
EVENT = "https://amsterdamalternative.nl/agenda/{}"
_NL = ZoneInfo("Europe/Amsterdam")


def parse(payload: dict) -> list[Show]:
    shows = []
    for item in payload.get("items") or []:
        room = str(item.get("venue_room") or "")
        kind = (item.get("type") or {}).get("label", "")
        if item.get("venue") != "OT301" or "ventilator cinema" not in room.lower() or kind != "Film":
            continue
        title, version, flags = tidy_title(text(item.get("title", "")))
        start = datetime.fromtimestamp(int(item["start"]), _NL).strftime("%Y-%m-%dT%H:%M")
        url = EVENT.format(item["id"])
        shows.append(Show(title, start, url, url, version, flags))
    return shows


def fetch(http, today: date) -> list[Show]:
    r = http.get(FEED, params={"image": "false", "month": today.month, "months": 2})
    r.raise_for_status()
    return parse(r.json())
