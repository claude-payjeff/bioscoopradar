"""Theatres whose website runs on itix, with a film programme.

The site's film page fills itself from /shows.php?type=film, which answers JSON with
the programme as rendered HTML: one <article class="program-block"> per screening,
its link ending in the date and time ('/film/yellow-letters/07-01-2027-14-00'). One
request per venue; the answer says how many pages there are.

Hof 88 puts the film's title in the block's subtitle and the director in its title;
De Reggehof (Filmhuis Alleman) puts the title in the title and "Film" in the subtitle.

Venues: Theater Hof 88 Almelo, De Reggehof Goor.
"""
from __future__ import annotations

import html as htmllib
import re
from datetime import date

from .base import Show, text, tidy_title

MAX_PAGES = 3

_BLOCK = re.compile(r'<article[^>]*class="program-block"(.*?)</article>', re.S)
_LINK = re.compile(r"""document\.location='([^']*/(\d{2})-(\d{2})-(\d{4})-(\d{2})-(\d{2}))'""")
_FIELD = {k: re.compile(rf'class="program-block__{k}"[^>]*>(.*?)</', re.S) for k in ("title", "subtitle", "genre")}
_IMAGE = re.compile(r"""(?:<img src="|url\(')([^"']*/resolve/image/[^"']+)""")


def parse(feed: dict, site: str, title_in_subtitle: bool = False) -> list[Show]:
    shows = []
    for block in _BLOCK.findall(feed.get("html") or ""):
        link = _LINK.search(block)
        if not link:
            continue
        path, day, month, year, hour, minute = link.groups()
        fields = {k: text(m.group(1)) if (m := rx.search(block)) else "" for k, rx in _FIELD.items()}
        raw = fields["subtitle"] if title_in_subtitle else fields["title"]
        if not raw:
            continue
        name, version, flags = tidy_title(raw)
        url = site + htmllib.unescape(path)
        image = _IMAGE.search(block)
        poster = htmllib.unescape(image.group(1)) if image else ""
        if poster.startswith("//"):
            poster = "https:" + poster
        elif poster.startswith("/"):
            poster = site + poster
        genre = " ".join(fields.values()).lower()
        shows.append(Show(name, f"{year}-{month}-{day}T{hour}:{minute}", url, url, version, flags, poster,
                          kids=any(k in genre for k in ("kinderfilm", "familiefilm", "jeugd"))))
    return shows


class Venue:
    """One itix site; has the CINEMA_ID and fetch() the indie runner expects."""

    def __init__(self, cinema_id: str, site: str, title_in_subtitle: bool = False):
        self.CINEMA_ID = cinema_id
        self.site, self.title_in_subtitle = site, title_in_subtitle

    def fetch(self, http, today: date) -> list[Show]:
        shows, page, pages = [], 1, 1
        while page <= min(pages, MAX_PAGES):
            r = http.get(f"{self.site}/shows.php", params={"genres": "", "dates": "", "type": "film", "page": page})
            r.raise_for_status()
            feed = r.json()
            pages = int(feed.get("pages") or 1)
            shows += parse(feed, self.site, self.title_in_subtitle)
            page += 1
        return shows


VENUES = [
    Venue("theater-hof-88-almelo", "https://www.hof88.nl", title_in_subtitle=True),
    Venue("de-reggehof-goor", "https://www.reggehof.nl"),
]
