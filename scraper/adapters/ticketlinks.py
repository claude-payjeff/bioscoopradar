"""Booking links for Cineville cinemas whose Cineville data has none, or only a general agenda link.

Cineville stays the source of these cinemas' programme. This only adds each screening's own
booking page, read from the cinema's ticket shop or agenda and matched on start time (and on
title when two events start at the same minute). One request per cinema a night.

  't Beest (Goes), WORM (Rotterdam)  Stager shop: a schema.org list of every event with its shop page
  Ledeltheater (Oostburg)            /film/: each screening has its own page with an order button
  Theater Dakota (Den Haag)          /agenda/?type=film: day headings, start times and "Bestel" links

Screenings without a match keep what Cineville gave, so a change on one of these sites costs
links, never screenings.
"""
from __future__ import annotations

import html
import json
import re
from datetime import date, datetime

from ..common import TZ, slugify
from .indie.base import nl_date

# Cineville venue slug -> (parser, page)
SHOPS = {
    "podium-t-beest": ("stager", "https://tbeest.stager.co/shop/default/events"),
    "worm": ("stager", "https://worm.stager.co/shop/default/events"),
    "ledeltheater": ("ledel", "https://www.ledeltheater.nl/film/"),
    "theater-dakota": ("dakota", "https://www.theaterdakota.nl/agenda/?type=film"),
}

Event = tuple  # (start "YYYY-MM-DDTHH:MM", title, url)


def stager(page: str, today: date) -> list[Event]:
    out = []
    for block in re.findall(r'<script type="application/ld\+json">(.*?)</script>', page, re.S):
        try:
            data = json.loads(block)
        except ValueError:
            continue
        items = data.get("itemListElement") or [] if isinstance(data, dict) else []
        for it in items:
            ev = it.get("item") or {} if isinstance(it, dict) else {}
            url, start = ev.get("url") or "", ev.get("startDate") or ""
            if ev.get("@type") != "Event" or not url.startswith("https://") or not start:
                continue
            try:
                local = datetime.fromisoformat(start).astimezone(TZ).strftime("%Y-%m-%dT%H:%M")
            except ValueError:
                continue
            out.append((local, html.unescape(ev.get("name") or ""), url))
    return out


_LEDEL_WHEN = re.compile(r'<div class="show-date">\s*\w+\s*<span>(\d{1,2})</span>\s*(\w+)\s*<br\s*/?>\s*'
                         r'<span class="show-starttime">(\d{1,2})[:.](\d{2})')


def ledel(page: str, today: date) -> list[Event]:
    out = []
    for block in page.split('<div class="event">')[1:]:
        path = re.search(r'href="(/events/[^"]+)"', block)
        when = _LEDEL_WHEN.search(block)
        title = re.search(r'<h3><a [^>]*>(.*?)</a>', block, re.S)
        if not (path and when and title):
            continue
        d = nl_date(f"{when.group(1)} {when.group(2)}", today)
        if not d:
            continue
        # The order page itself when the screening's number is known (in its image name), else its
        # own page, which has the order button.
        ovatic = re.search(r"ovatic_(\d+)_", block)
        url = (f"https://www.ledeltheater.nl/bestel-kaarten/?id={ovatic.group(1)}" if ovatic
               else "https://www.ledeltheater.nl" + path.group(1))
        out.append((f"{d}T{int(when.group(3)):02d}:{when.group(4)}",
                    html.unescape(re.sub(r"<[^>]+>", "", title.group(1))).strip(), url))
    return out


_DAKOTA_DAY = re.compile(r'<h2 class="agenda_day">\s*\w+\s*<span class="daynum">(\d{1,2})</span>\s*(\w+)\s*</h2>')
_DAKOTA_EVENT = re.compile(
    r'<span class="time">(\d{1,2})[.:](\d{2})[^<]*</span>\s*<h2[^>]*>(.*?)</h2>.*?'
    r'<a class="buybutton" href="(https://tickets\.theaterdakota\.nl/[^"]+)"', re.S)


def dakota(page: str, today: date) -> list[Event]:
    out = []
    days = list(_DAKOTA_DAY.finditer(page))
    for i, m in enumerate(days):
        d = nl_date(f"{m.group(1)} {m.group(2)}", today)
        block = page[m.end(): days[i + 1].start() if i + 1 < len(days) else len(page)]
        if not d:
            continue
        for article in block.split("<article")[1:]:
            e = _DAKOTA_EVENT.search(article)
            if e:
                hh, mm, title, url = e.groups()
                out.append((f"{d}T{int(hh):02d}:{mm}", html.unescape(re.sub(r"<[^>]+>", "", title)).strip(), html.unescape(url)))
    return out


PARSERS = {"stager": stager, "ledel": ledel, "dakota": dakota}


def _words(title: str) -> set:
    return {w for w in slugify(title).split("-") if len(w) > 2}


def pick(events: list[Event], start: str, title: str) -> str:
    """The booking link of the event at this start time; by title when several start then."""
    at = [e for e in events if e[0] == start]
    if len(at) == 1:
        return at[0][2]
    want = _words(title)
    scored = sorted(((len(want & _words(e[1])), e[2]) for e in at), reverse=True)
    if scored and scored[0][0] and (len(scored) == 1 or scored[0][0] > scored[1][0]):
        return scored[0][1]
    return ""


def fill(result, http, today: date) -> int:
    """Give this source's screenings at SHOPS venues their own booking link. Returns how many got one."""
    filled = 0
    for venue, (kind, page_url) in SHOPS.items():
        mine = [s for s in result.screenings if s.cinema == venue]
        if not mine:
            continue
        try:
            r = http.get(page_url, headers={"Accept": "text/html"})
            r.raise_for_status()
            events = PARSERS[kind](r.text, today)
        except Exception as e:  # noqa: BLE001
            # Only links are lost, never screenings, so this is a note in the log, not a source error
            # (errors can mark all of Cineville as broken).
            print(f"[cineville] ticket links for {venue} not read: {type(e).__name__}: {e}", flush=True)
            continue
        for s in mine:
            url = pick(events, s.start, (result.films.get(s.film) or {}).get("title", ""))
            if url:
                s.url = url
                filled += 1
    return filled
