"""Filmhuis Nienoord, Leek: one film a month, as a WordPress post with its dates in the text.

The site's WordPress API (/wp-json/wp/v2/posts) gives the film posts of the categories
avondfilms, middagfilms and kinderfilms. Each post's text opens with its screenings:
"Donderdag 7 en vrijdag 8 januari 2027, 20:00 uur Zondag 10 en dinsdag 12 januari 2027,
14:00 uur". The yearly "Filmzondag" (two films and a lunch, one post) is left out.
One request.
"""
from __future__ import annotations

import re
from datetime import date

from .base import MONTHS, Show, text, tidy_title

CINEMA_ID = "filmhuis-nienoord-leek"
API = "https://filmhuisnienoord.nl/wp-json/wp/v2/posts"
CATEGORIES = {9: "avondfilms", 55: "middagfilms", 11: "kinderfilms"}
PARAMS = {"categories": ",".join(map(str, CATEGORIES)), "per_page": 20, "_fields": "link,title,content,categories"}

# "7 en vrijdag 8 januari 2027, 20:00 uur": one or more days, a month, a year and a time.
_DATES = re.compile(r"(\d{1,2}(?:\s*(?:,|en)\s*(?:[a-z]+\s+)?\d{1,2})*)\s+([a-z]+)\s+(\d{4}),?\s+(\d{1,2})[:.](\d{2})\s*uur", re.I)


def screenings(body: str) -> list[str]:
    """Every start time named in a post's text, as "YYYY-MM-DDTHH:MM"."""
    starts = []
    for days, month, year, hour, minute in _DATES.findall(body):
        if month.lower() not in MONTHS:
            continue
        for day in re.findall(r"\d{1,2}", days):
            try:
                d = date(int(year), MONTHS[month.lower()], int(day))
            except ValueError:
                continue
            starts.append(f"{d.isoformat()}T{int(hour):02d}:{minute}")
    return starts


def parse(posts: list) -> list[Show]:
    shows = []
    for post in posts:
        title, version, flags = tidy_title(text((post.get("title") or {}).get("rendered")))
        body = text((post.get("content") or {}).get("rendered"))
        kids = 11 in (post.get("categories") or [])
        for start in screenings(body):
            shows.append(Show(title, start, post.get("link", ""), post.get("link", ""), version, flags, kids=kids))
    return shows


def fetch(http, today: date) -> list[Show]:
    r = http.get(API, params=PARAMS)
    r.raise_for_status()
    return parse(r.json())
