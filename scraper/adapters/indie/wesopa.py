"""City of Wesopa, Weesp: a theatre that shows films a few times a week, sold through TicketUnie.

wesopa.nl/programma embeds TicketUnie's TicketShop widget. The widget's own page
(secure.ticketunie.com/Widgets/408/357/TicketShop/) is server-rendered HTML once it
gets a syncID: a list of every coming event, about 30 a page, in date order, with day
and month but no year. Each event has a detail page with the full date and a genre.

Films are the events whose genre is "Film", or whose subtitle is a country and a year
("VK, 2025", "Noorwegen 2025"): children's films are listed as "Familie/jeugd", like
children's theatre, but only films carry that subtitle. Only events in the coming days
get a detail request, so this is a handful of requests a night.
"""
from __future__ import annotations

import re
import uuid
from datetime import date, timedelta

from ...common import DAYS_AHEAD
from .base import Show, nl_date, text, tidy_title

CINEMA_ID = "city-of-wesopa-weesp"
WIDGET = "https://secure.ticketunie.com/Widgets/408/357/TicketShop/"
LIST_URL = WIDGET + "?lang=nl&theme=Wesopa&syncID={sync}&p={page}"
DETAIL_URL = WIDGET + "{id}/?lang=nl&theme=Wesopa&syncID={sync}"
TICKET_URL = WIDGET + "{id}/?lang=nl&theme=Wesopa"  # opens the event with its order button
MAX_PAGES = 3

_ITEM = re.compile(
    r'<a href="(\d+)/"[^>]*>.*?<h4>(.*?)</h4>.*?class=info_sub_pb><h6>(.*?)</h6>.*?class=info_time_pb><h6>(\d{1,2}):(\d{2})u'
    r'.*?class=date_pb>(\d{1,2})</div><div class=month_pb>([a-z]+)<', re.S)
_DETAIL = {k: re.compile(rf'class={k}><h6>([^<]*)</h6>') for k in ("detail_date", "detail_time", "detail_genre")}
# "VK, 2025", "VK, VS, 2026", "Frankrijk, België 2026", "Nederland 2024": capitalised names, then a year.
_COUNTRY_YEAR = re.compile(r"^[A-ZÀ-Ý][\wÀ-ÿ.'-]*(?:,?\s+[A-ZÀ-Ý][\wÀ-ÿ.'-]*)*,?\s+(?:19|20)\d{2}$")
_TIME = re.compile(r"(\d{1,2}):(\d{2})")


def parse_list(page: str, today: date) -> list[dict]:
    """Every event on one list page: id, title, subtitle and start ("YYYY-MM-DDTHH:MM")."""
    events = []
    for item in page.split("class=activity-item>")[1:]:
        m = _ITEM.search(item)
        if not m:
            continue
        event_id, title, subtitle, hour, minute, day, month = m.groups()
        when = nl_date(f"{day} {month}", today)
        if when:
            events.append({"id": event_id, "title": text(title), "subtitle": text(subtitle),
                           "start": f"{when}T{int(hour):02d}:{minute}"})
    return events


def parse_detail(page: str, today: date) -> dict:
    """Full date and time (the list has no year) and the genre of one event."""
    found = {k: text(m.group(1)) if (m := rx.search(page)) else "" for k, rx in _DETAIL.items()}
    when, clock = nl_date(found["detail_date"], today), _TIME.search(found["detail_time"])
    start = f"{when}T{int(clock.group(1)):02d}:{clock.group(2)}" if when and clock else ""
    return {"start": start, "genre": found["detail_genre"]}


def is_film(subtitle: str, genre: str) -> bool:
    return genre.lower() == "film" or bool(_COUNTRY_YEAR.match(subtitle))


def to_show(event: dict, detail: dict) -> Show | None:
    if not is_film(event["subtitle"], detail["genre"]):
        return None
    title, version, flags = tidy_title(event["title"])
    url = TICKET_URL.format(id=event["id"])
    genre = detail["genre"].lower()
    return Show(title, detail["start"] or event["start"], url, url, version, flags,
                kids="familie" in genre or "jeugd" in genre)


def fetch(http, today: date) -> list[Show]:
    sync = str(uuid.uuid4())  # the widget only renders its list for a request with a syncID
    last_day = (today + timedelta(days=DAYS_AHEAD - 1)).isoformat()
    events = []
    for page in range(1, MAX_PAGES + 1):
        r = http.get(LIST_URL.format(sync=sync, page=page))
        r.raise_for_status()
        batch = parse_list(r.text, today)
        events += batch
        if not batch or batch[-1]["start"][:10] > last_day:  # the list is in date order
            break
    shows = []
    for event in events:
        if not today.isoformat() <= event["start"][:10] <= last_day:
            continue
        r = http.get(DETAIL_URL.format(id=event["id"], sync=sync))
        r.raise_for_status()
        show = to_show(event, parse_detail(r.text, today))
        if show:
            shows.append(show)
    return shows
