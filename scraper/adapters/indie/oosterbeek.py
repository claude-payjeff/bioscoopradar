"""Filmhuis Oosterbeek: a WooCommerce shop where every screening is a product.

The home page lists the coming screenings in date order, 12 to a page (about four
weeks), each with a date line ("zondag 20 december - 20.00u"), the title and a
category. Films have a category ("vrijdag-zaterdag-zondag", "kinderfilmhuis",
"dokart"); other events (a New Year's party, the film club's talk) have none.
One request.
"""
from __future__ import annotations

import html as htmllib
import re
from datetime import date

from .base import Show, nl_date, text, tidy_title

CINEMA_ID = "filmhuis-oosterbeek"
URL = "https://filmhuisoosterbeek.nl/"

_WHEN = re.compile(r'class="filmhuis-datum">([^<]*?)\s*-\s*(\d{1,2})[.:](\d{2})')
_NAME = re.compile(r'<h6 itemprop="name">(.*?)</h6>', re.S)
_LINK = re.compile(r'href="(https://filmhuisoosterbeek\.nl/film/[^"]+)"')
_CATS = re.compile(r"product_cat-([\w-]+)")
_KIDS_PREFIX = re.compile(r"^kinderfilm\s*[-–]\s*", re.I)


def parse(page: str, today: date) -> list[Show]:
    shows = []
    for item in page.split('<li class="product ')[1:]:
        cats = _CATS.findall(item.split(">", 1)[0])
        when, name, link = _WHEN.search(item), _NAME.search(item), _LINK.search(item)
        if not (cats and when and name):
            continue
        day = nl_date(when.group(1), today)
        if not day:
            continue
        raw = _KIDS_PREFIX.sub("", text(name.group(1)))
        title, version, flags = tidy_title(raw)
        url = htmllib.unescape(link.group(1)) if link else URL
        shows.append(Show(title, f"{day}T{int(when.group(2)):02d}:{when.group(3)}", url, url, version, flags,
                          kids=any("kinder" in c for c in cats) or raw != text(name.group(1))))
    return shows


def fetch(http, today: date) -> list[Show]:
    r = http.get(URL)
    r.raise_for_status()
    return parse(r.content.decode("utf-8", "replace"), today)
