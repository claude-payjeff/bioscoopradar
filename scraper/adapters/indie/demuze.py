"""De Muze Noordwijk: demuze.nl/programma/ — films among the theatre's shows, one card per performance."""
from __future__ import annotations

import html as htmllib
import re
from datetime import date

from .base import Show, text, tidy_title

CINEMA_ID = "theater-de-muze-noordwijk"
URL = "https://demuze.nl/programma/"

# Each performance card ends in a link whose query holds its date and time.
_LINK = re.compile(r'<a href="(https://demuze\.nl/programma/[^/"]+/)\?speeldata=(\d{4}-\d{2}-\d{2})-(\d{2})-(\d{2})" class="block">'
                   r'.*?<h3[^>]*>(.*?)</h3>', re.S)
_CATEGORY = re.compile(r'uppercase font-bold text-xs[^"]*">\s*([^<]+?)\s*</div>')
_TICKET = re.compile(r'<a href="(https://tickets\.demuze\.nl/mtTicket/[^"]+)"')
_IMAGE = re.compile(r'<img\s[^>]*?src="([^"]+)"', re.S)


def parse(page: str, today: date) -> list[Show]:
    shows, seen, last = [], {}, 0
    for m in _LINK.finditer(page):
        card = page[max(last, m.start() - 5000): m.start()]
        last = m.end()
        categories = _CATEGORY.findall(card)
        if not categories or text(categories[-1]).lower() != "film":
            continue
        start = f"{m.group(2)}T{m.group(3)}:{m.group(4)}"
        name, version, flags = tidy_title(m.group(5))
        tickets, images = _TICKET.findall(card), _IMAGE.findall(card)
        if (name, start) in seen:  # the same performance in the carousel and in the list
            if tickets:
                seen[(name, start)].url = tickets[-1]
            continue
        seen[(name, start)] = show = Show(name, start, tickets[-1] if tickets else m.group(1), m.group(1), version, flags,
                                          htmllib.unescape(images[-1]) if images else "")
        shows.append(show)
    return shows


def fetch(http, today: date) -> list[Show]:
    r = http.get(URL)
    r.raise_for_status()
    return parse(r.text, today)
