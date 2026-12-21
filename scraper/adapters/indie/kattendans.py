"""Theater De Kattendans Bergeijk (kattendans.nl/programma/): the Dinsdagmiddagfilm.

The programme page (the Theater for WordPress plugin) lists every event as
div.wp_theatre_event with a genre class ("genre-film"), the title, the date ("di 12 jan ‘27"),
the start ("13:30") and the Ticketmatic ticket link. The images are wide banners, so no poster
is taken. A "Verrassingsfilm" (surprise film) has no title to show and is left out.
One request a night.
"""
from __future__ import annotations

import html as htmllib
import re
from datetime import date

from .base import Show, nl_date, text, tidy_title

CINEMA_ID = "theater-de-kattendans-bergeijk"
URL = "https://kattendans.nl/programma/"

_ITEM = re.compile(r'<div class="wp_theatre_event ([^"]*)">(.*?)(?=<div class="wp_theatre_event |$)', re.S)
_TITLE = re.compile(r'<div class="wp_theatre_event_title"><a href="([^"]+)">(.*?)</a>', re.S)
_DATE = re.compile(r'<span class="startdate_date">(.*?)</span>', re.S)
_TIME = re.compile(r'wp_theatre_event_starttime">\s*(\d{1,2})[:.](\d{2})')
_TICKETS = re.compile(r'href="(https://apps\.ticketmatic\.com/widgets/kattendans/[^"]+)"')
_SURPRISE = re.compile(r"^verrassingsfilm$", re.I)


def parse(page: str, today: date) -> list[Show]:
    shows = []
    for classes, item in _ITEM.findall(page):
        if "genre-film" not in classes.split():
            continue
        title, when, start = _TITLE.search(item), _DATE.search(item), _TIME.search(item)
        if not (title and when and start) or _SURPRISE.match(text(title.group(2))):
            continue
        label = re.sub(r"[‘'’]\s*(\d{2})\b", r"20\1", text(when.group(1)))  # "di 12 jan ‘27" -> "di 12 jan 2027"
        day = nl_date(label, today)
        if not day:
            continue
        name, version, flags = tidy_title(title.group(2))
        film_url = htmllib.unescape(title.group(1))
        tickets = _TICKETS.search(item)
        shows.append(Show(name, f"{day}T{int(start.group(1)):02d}:{start.group(2)}",
                          htmllib.unescape(tickets.group(1)) if tickets else film_url, film_url, version, flags))
    return shows


def fetch(http, today: date) -> list[Show]:
    r = http.get(URL)
    r.raise_for_status()
    if "wp_theatre_event" not in r.text:
        raise ValueError("no events on the programme page")
    return parse(r.text, today)
