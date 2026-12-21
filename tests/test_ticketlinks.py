"""Booking links for Cineville cinemas, from their own ticket shop or agenda (scraper/adapters/ticketlinks.py)."""
import json
from datetime import date
from types import SimpleNamespace

from scraper.adapters import ticketlinks
from scraper.common import Screening, SourceResult

TODAY = date(2026, 12, 21)


def stager_page(*events):
    items = [{"@type": "ListItem", "position": i + 1,
              "item": {"@type": "Event", "name": name, "startDate": start, "url": url}}
             for i, (name, start, url) in enumerate(events)]
    return ('<html><script type="application/ld+json">'
            + json.dumps({"@context": "https://schema.org", "@type": "ItemList", "itemListElement": items})
            + "</script></html>")


def test_stager_reads_local_start_times():
    page = stager_page(("The Devils", "2026-12-21T20:00:00+01:00", "https://tbeest.stager.co/shop/default/events/1"),
                       ("Late", "2026-12-21T22:30:00Z", "https://tbeest.stager.co/shop/default/events/2"))
    assert ticketlinks.stager(page, TODAY) == [
        ("2026-12-21T20:00", "The Devils", "https://tbeest.stager.co/shop/default/events/1"),
        ("2026-12-21T23:30", "Late", "https://tbeest.stager.co/shop/default/events/2")]


LEDEL = """
<div class="event"> <a class="image" href="/events/dikkie-dik-krijgt-bezoek-2/"> <figure>
<img src="/site/assets/files/5404996/ovatic_307524_2.-event-programme.jpg" alt=""> </figure>
<div class="show-date">ma <span>21</span> dec<br/><span class="show-starttime">13:30 uur</span></div> </a>
<div class="inner"> <div class="top"> <div class="event-artist"><h3><a href="/events/dikkie-dik-krijgt-bezoek-2/">DIKKIE DIK KRIJGT BEZOEK</a></h3></div>
</div> </div> </div>
<div class="event"> <a class="image" href="/events/laatbloeier/"> <figure><img src="/x.jpg" alt=""></figure>
<div class="show-date">do <span>21</span> jan<br/><span class="show-starttime">14:00 uur</span></div> </a>
<div class="inner"><h3><a href="/events/laatbloeier/">LAATBLOEIER</a></h3></div> </div>
"""


def test_ledel_links_the_order_page_or_the_screening_page():
    assert ticketlinks.ledel(LEDEL, TODAY) == [
        ("2026-12-21T13:30", "DIKKIE DIK KRIJGT BEZOEK", "https://www.ledeltheater.nl/bestel-kaarten/?id=307524"),
        ("2027-01-21T14:00", "LAATBLOEIER", "https://www.ledeltheater.nl/events/laatbloeier/")]


DAKOTA = """
<div class="agenda"> <h2 class="agenda_day">Ma <span class="daynum">21</span> Dec</h2> <div class="agenda_day_programs">
<article class="tease tease-event tease-film"> <a class="event-info" href="https://www.theaterdakota.nl/event/laatbloeier/">
<span class="time">16.00 uur</span> <h2 class="h2">Laatbloeier</h2> <p>Tekst.</p> </a>
<a class="buybutton" href="https://tickets.theaterdakota.nl/nl-NL/Show/Details/12004087" target="_blank">Bestel</a> </article>
<article class="tease tease-event tease-film"> <span class="time">19.30 uur</span> <h2 class="h2">Geen kaarten</h2> </article>
</div> <h2 class="agenda_day">Za <span class="daynum">2</span> Jan</h2> <div class="agenda_day_programs">
<article class="tease tease-event tease-film"> <span class="time">13.30 uur</span> <h2 class="h2">Juf Braaksel &amp; co</h2>
<a class="buybutton" href="https://tickets.theaterdakota.nl/nl-NL/Show/Details/12004102">Bestel</a> </article>
"""


def test_dakota_reads_day_headings_and_buy_buttons():
    assert ticketlinks.dakota(DAKOTA, TODAY) == [
        ("2026-12-21T16:00", "Laatbloeier", "https://tickets.theaterdakota.nl/nl-NL/Show/Details/12004087"),
        ("2027-01-02T13:30", "Juf Braaksel & co", "https://tickets.theaterdakota.nl/nl-NL/Show/Details/12004102")]


def test_pick_by_time_then_title():
    events = [("2026-12-21T20:00", "The Devils", "a"),
              ("2026-12-21T21:00", "Concert", "b"), ("2026-12-21T21:00", "Wild Horse Nine", "c")]
    assert ticketlinks.pick(events, "2026-12-21T20:00", "anything") == "a"
    assert ticketlinks.pick(events, "2026-12-21T21:00", "Wild Horse Nine") == "c"
    assert ticketlinks.pick(events, "2026-12-21T21:00", "Something else") == ""   # unsure: no link
    assert ticketlinks.pick(events, "2026-12-21T19:00", "The Devils") == ""


class FakeHttp:
    def __init__(self, pages):
        self.pages = pages

    def get(self, url, **kwargs):
        if url not in self.pages:
            raise OSError("offline")
        return SimpleNamespace(text=self.pages[url], raise_for_status=lambda: None)


def test_fill_keeps_screenings_and_only_adds_links():
    result = SourceResult("cineville")
    result.films = {"f1": {"title": "The Devils"}, "f2": {"title": "Laatbloeier"}}
    result.screenings = [Screening("f1", "podium-t-beest", "2026-12-21T20:00"),
                         Screening("f1", "podium-t-beest", "2026-12-22T20:00"),                  # not in the shop
                         Screening("f2", "theater-dakota", "2026-12-21T16:00", url="https://www.theaterdakota.nl/agenda/"),
                         Screening("f2", "ledeltheater", "2026-12-21T16:00")]                      # site offline
    http = FakeHttp({ticketlinks.SHOPS["podium-t-beest"][1]: stager_page(
                         ("The Devils", "2026-12-21T20:00:00+01:00", "https://tbeest.stager.co/shop/default/events/1")),
                     ticketlinks.SHOPS["theater-dakota"][1]: DAKOTA})
    assert ticketlinks.fill(result, http, TODAY) == 2
    assert [s.url for s in result.screenings] == [
        "https://tbeest.stager.co/shop/default/events/1", "",
        "https://tickets.theaterdakota.nl/nl-NL/Show/Details/12004087", ""]
    assert result.errors == []
