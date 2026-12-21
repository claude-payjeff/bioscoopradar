"""De Ruchte Someren (deruchte.nl/programma/): the filmhuis films in the theatre's programme.

One page lists every coming event as div#event-N: the title in h2, the category ("Film"),
the date ("di. 05.01.27"), the start ("20:00 uur / vanaf € 7,65"), a link to the event's page
and a cart link to the Ticketmatic shop. The images are square crops, so no poster is taken.
One request a night.
"""
from __future__ import annotations

import html as htmllib
import re
from datetime import date

from .base import Show, text, tidy_title

CINEMA_ID = "de-ruchte-someren"
URL = "https://www.deruchte.nl/programma/"

_ITEM = re.compile(r'<div id="event-\d+"(.*?)(?=<div id="event-\d+"|$)', re.S)
_DATE = re.compile(r'class="date">\s*[a-z]{2}\.?\s*(\d{2})\.(\d{2})\.(\d{2})\s*<', re.I)
_TIME = re.compile(r'class="time">\s*(\d{1,2})[:.](\d{2})\s*uur')
_CART = re.compile(r'href="(https://apps\.ticketmatic\.com/widgets/deruchte/[^"]+)" class="cart"')
_PAGE = re.compile(r'href="(https://www\.deruchte\.nl/voorstelling/[^"]+)"')


def parse(page: str) -> list[Show]:
    shows = []
    for item in _ITEM.findall(page):
        category = re.search(r'class="category">(.*?)<', item, re.S)
        if not category or text(category.group(1)).lower() not in ("film", "filmhuis", "filmhuisfilm"):
            continue
        title, when, start = re.search(r"<h2>(.*?)</h2>", item, re.S), _DATE.search(item), _TIME.search(item)
        if not (title and when and start):
            continue
        dd, mm, yy = when.groups()
        try:
            day = date(2000 + int(yy), int(mm), int(dd)).isoformat()
        except ValueError:
            continue
        name, version, flags = tidy_title(title.group(1))
        cart, film_page = _CART.search(item), _PAGE.search(item)
        film_url = film_page.group(1) if film_page else URL
        shows.append(Show(name, f"{day}T{int(start.group(1)):02d}:{start.group(2)}",
                          htmllib.unescape(cart.group(1)) if cart else film_url, film_url, version, flags))
    return shows


def fetch(http, today: date) -> list[Show]:
    r = http.get(URL)
    r.raise_for_status()
    if 'id="event-' not in r.text:
        raise ValueError("no events on the programme page")
    return parse(r.text)
