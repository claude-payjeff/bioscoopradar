"""Theater en Filmhuis De Cirkel Heemskerk: The Events Calendar's REST API, category "Film"."""
from __future__ import annotations

from datetime import date, timedelta

from ...common import DAYS_AHEAD
from .base import Show, text, tidy_title

CINEMA_ID = "theater-en-filmhuis-de-cirkel-heemskerk"
API = "https://www.decirkelheemskerk.nl/wp-json/tribe/events/v1/events"


def parse(data: dict, today: date) -> list[Show]:
    shows = []
    for e in data.get("events") or []:
        categories = {(c.get("name") or "").lower() for c in e.get("categories") or []}
        if not categories & {"film", "jeugdfilm", "filmhuis"}:
            continue
        name, version, flags = tidy_title(e.get("title") or "")
        start = (e.get("start_date") or "").replace(" ", "T")[:16]
        image = (e.get("image") or {}).get("url", "") if isinstance(e.get("image"), dict) else ""
        synopsis = text(e.get("excerpt") or e.get("description") or "")
        shows.append(Show(name, start, e.get("website") or e.get("url") or "", e.get("url") or "", version, flags, image,
                          kids="jeugdfilm" in categories, synopsis=synopsis[:400]))
    return shows


def fetch(http, today: date) -> list[Show]:
    end = today + timedelta(days=DAYS_AHEAD)
    shows, page = [], 1
    while page <= 5:
        r = http.get(API, params={"per_page": 50, "page": page, "start_date": today.isoformat(),
                                  "end_date": f"{end.isoformat()} 23:59:59"})
        r.raise_for_status()
        data = r.json()
        shows += parse(data, today)
        if page >= int(data.get("total_pages") or 1):
            break
        page += 1
    return shows
