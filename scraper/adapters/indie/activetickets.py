"""Theatres that sell tickets through Active Tickets (tickets.<venue>.nl), with films between their shows.

The ticket site's home page (/nl-NL) lists every coming event (`li.at-show`), each with labelled
fields: title, genre, date (dd-mm-yyyy) and start time, and a Tickets button to the event's page.
Films are the events whose genre is a film genre ("Film", "Kinderfilm", "Documentaire").
One request a night per venue.

Venues: Theaterkerk Bemmel, Arto Theater Schoonhoven. (De Weijer Boxmeer sells through Active
Tickets too, but titles its films there only "Filmhuis 26|27", so deweijer.py reads its own agenda.)
"""
from __future__ import annotations

import html as htmllib
import re
from datetime import date

from .base import Show, text, tidy_title

FILM_GENRES = {"film", "films", "kinderfilm", "familiefilm", "documentaire", "filmhuis", "jeugdfilm"}
_FIELD = re.compile(r'class="at-property-value at-show-([a-z-]+)[^"]*"[^>]*>(.*?)</span>\s*</span>', re.S)
_BUTTON = re.compile(r'class="[^"]*at-ticket-button[^"]*" href="([^"]+)"')
_DATE = re.compile(r"^(\d{1,2})-(\d{1,2})-(\d{4})$")
_TIME = re.compile(r"^(\d{1,2})[:.](\d{2})$")
_SERIES = re.compile(r"^movienight(?:\s+special)?\s*:\s*", re.I)   # Arto's "Movienight Special: Calle Málaga"


def parse(page: str, base: str) -> list[Show]:
    shows = []
    for item in page.split('<li id="at-show-')[1:]:
        fields = {k: text(v) for k, v in _FIELD.findall(item)}
        genre = fields.get("genre", "").lower()
        if genre not in FILM_GENRES:
            continue
        d, t = _DATE.match(fields.get("displaydate", "")), _TIME.match(fields.get("starttime", ""))
        if not (d and t and fields.get("title")):
            continue
        try:
            day = date(int(d.group(3)), int(d.group(2)), int(d.group(1))).isoformat()
        except ValueError:
            continue
        title, version, flags = tidy_title(_SERIES.sub("", fields["title"]))
        button = _BUTTON.search(item)
        url = base + htmllib.unescape(button.group(1)) if button and button.group(1).startswith("/") else base + "/nl-NL"
        shows.append(Show(title, f"{day}T{int(t.group(1)):02d}:{t.group(2)}", url, url, version, flags,
                          kids="kinder" in genre or "jeugd" in genre))
    return shows


class Venue:
    """One Active Tickets site; has the CINEMA_ID and fetch() the indie runner expects."""

    def __init__(self, cinema_id: str, host: str):
        self.CINEMA_ID = cinema_id
        self.base = f"https://{host}"

    def fetch(self, http, today: date) -> list[Show]:
        r = http.get(self.base + "/nl-NL")
        r.raise_for_status()
        if "list-at-shows" not in r.text:
            raise ValueError("no event list (list-at-shows) on the ticket site")
        return parse(r.text, self.base)


VENUES = [
    Venue("theaterkerk-bemmel", "tickets.theaterkerk.nl"),
    Venue("arto-theater-schoonhoven", "tickets.artotheater.nl"),
]
