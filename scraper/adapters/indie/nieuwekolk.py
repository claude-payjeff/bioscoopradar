"""De Nieuwe Kolk Assen: denieuwekolk.nl/bios/agenda — every ticket button is labelled with film, day and time."""
from __future__ import annotations

import html as htmllib
import re
from datetime import date

from .base import Show, nl_date, tidy_title

CINEMA_ID = "de-nieuwe-kolk-assen"
SITE = "https://denieuwekolk.nl"
URL = SITE + "/bios/agenda"

_TICKET = re.compile(
    r'<a href="(/bios/agenda/([^/"]+)/bestel/[^"]+)"[^>]*aria-label="Bestel tickets voor (.+?), '
    r'[a-z]+ (\d{1,2} [a-z]+(?: \d{4})?) (\d{1,2}):(\d{2})"')


def parse(page: str, today: date) -> list[Show]:
    shows = []
    for href, slug, raw_title, day_label, h, m in _TICKET.findall(page):
        day = nl_date(day_label, today)
        if not day:
            continue
        name, version, flags = tidy_title(htmllib.unescape(raw_title))
        shows.append(Show(name, f"{day}T{int(h):02d}:{m}", SITE + href, f"{SITE}/bios/agenda/{slug}", version, flags))
    return shows


def fetch(http, today: date) -> list[Show]:
    r = http.get(URL)
    r.raise_for_status()
    return parse(r.text, today)
