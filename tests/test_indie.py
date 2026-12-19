"""Small independent cinema sites: trimmed real pages from 19 Dec 2026."""
import json
from datetime import date
from pathlib import Path

from scraper.adapters import indie
from scraper.adapters.indie import (base, castellum, decirkel, demuze, filmhuisgouda, forumsittard, lingefilm,
                                    meerpaal, nieuwekolk, quatro, rkzbios, roden, texel, wesopa, zevenskoop)
from scraper.common import SourceResult

FIX = Path(__file__).parent / "fixtures" / "indie"
TODAY = date(2026, 12, 19)
WEEK = {f"2026-12-{d}" for d in range(19, 27)}


def page(name):
    return (FIX / name).read_text(encoding="utf-8")


def summary(shows, n=None):
    return [(s.start, s.title, s.version) for s in shows[:n]]


def test_nl_date_and_titles():
    assert base.nl_date("zaterdag 19 december", TODAY) == "2026-12-19"
    assert base.nl_date("Morgen 20 dec", TODAY) == "2026-12-20"
    assert base.nl_date("zaterdag 2 januari", TODAY) == "2027-01-02"
    assert base.nl_date("ZO 24 JAN", TODAY) == "2027-01-24"
    assert base.nl_date("1 november", TODAY) == "2026-11-01"  # recent past stays in this year
    assert base.nl_date("Vandaag", TODAY) == ""
    assert base.tidy_title("Hexed (Nederlands gesproken)") == ("Hexed", "NL", ())
    assert base.tidy_title("Disney&#39;s Hexed NL") == ("Disney's Hexed", "NL", ())
    assert base.tidy_title("Angry Birds Movie 3 <sup>2D NL</sup>") == ("Angry Birds Movie 3", "NL", ())
    assert base.tidy_title("Violent Night 2 (16 jr.)") == ("Violent Night 2", "", ())
    assert base.tidy_title("A Talent For Murder (Avond)") == ("A Talent For Murder", "", ())
    assert base.tidy_title("Avatar 3D") == ("Avatar", "", ("3D",))


def test_quatro_days_and_versions():
    shows = quatro.parse(page("quatro.html"), TODAY)
    assert {s.start[:10] for s in shows} == {"2026-12-19", "2026-12-20", "2026-12-21"}
    assert ("2026-12-20T13:45", "Angry Birds Movie 3", "NL") in summary(shows)
    avengers = [s.start for s in shows if s.title == "Avengers: Doomsday" and s.start.startswith("2026-12-20")]
    assert avengers == ["2026-12-20T15:15", "2026-12-20T20:45"]  # "15:15 · 20:45" on one line
    assert shows[0].poster.startswith("https://www.quatrocinema.nl/wp-content/uploads/")


def test_forum_sittard_films_only_without_session_labels():
    shows = forumsittard.parse(page("forumsittard.html"), TODAY)
    assert summary(shows, 2) == [("2026-12-19T14:00", "André Rieu - Let It Snow", ""),
                                 ("2026-12-19T20:00", "Toon Hermans - One Man Show 1993", "")]
    assert all("(Avond)" not in s.title and "(Matinee)" not in s.title for s in shows)


def test_filmhuis_gouda_day_from_timestamp_time_from_button():
    shows = filmhuisgouda.parse(page("filmhuisgouda.html"), TODAY)
    assert summary(shows, 2) == [("2026-12-19T14:30", "Fjord", ""), ("2026-12-19T20:00", "La vie d'une femme", "")]
    assert shows[0].url == "https://kassa.filmhuisgouda.nl/shop/tickets-and-seats.php?showid=24607"
    assert shows[0].film_url.startswith("https://www.filmhuisgouda.nl/films/")


def test_lingefilm():
    shows = lingefilm.parse(page("lingefilm.html"), TODAY)
    assert summary(shows, 2) == [("2026-12-19T20:00", "Amadeus (4K Restoration)", ""),
                                 ("2026-12-23T14:30", "Disney's Hexed", "NL")]
    assert shows[0].url == "https://tickets.lingefilm.nl/nl-nl/Show/Details/46189" and shows[0].kijkwijzer == "12"


def test_zevenskoop_repeated_tabs_are_deduplicated():
    shows = zevenskoop.parse(page("zevenskoop.html"), TODAY)
    starts = [s.start for s in shows if s.title == "Spinoza"]
    assert len(starts) == len(set(starts)) and "2026-12-19T20:00" in starts


def test_castellum_one_day():
    shows = castellum.parse(page("castellum-2026-12-20.html"), "2026-12-20")
    assert summary(shows, 2) == [("2026-12-20T11:30", "Racing Johnny", ""),
                                 ("2026-12-20T11:30", "Juf Braaksel en Het Meesterbrein", "")]
    assert shows[0].url == "https://castellum.nl/film/racing-johnny"
    # A page that shows another day than asked for (the site fell back) gives nothing.
    assert castellum.parse(page("castellum-2026-12-20.html"), "2026-12-21") == []


def test_nieuwe_kolk_ticket_labels():
    shows = nieuwekolk.parse(page("nieuwekolk.html"), TODAY)
    assert summary(shows, 2) == [("2026-12-19T15:40", "Disney's Hexed", "NL"),
                                 ("2026-12-19T13:00", "Dikkie Dik 3: Dikkie Dik krijgt bezoek", "")]
    assert shows[0].url.startswith("https://denieuwekolk.nl/bios/agenda/disneys-hexed-nl/bestel/")


def test_roden_films_among_theatre_events():
    shows = roden.parse(page("roden.html"), TODAY)
    assert summary(shows, 3) == [("2026-12-20T14:00", "André Rieu: Christmas Concert - Let it snow", ""),
                                 ("2026-12-23T13:00", "Yugly", ""),
                                 ("2026-12-23T15:30", "Juf Braaksel en het Meesterbrein", "")]
    assert [s.kids for s in shows[:3]] == [False, True, True]
    assert shows[1].url == "https://theaterroden.podiumnederland.nl/mtTicket/performance/10387130"


def test_de_cirkel_film_category_only():
    data = json.loads(page("decirkel.json"))
    shows = decirkel.parse(data, TODAY)
    assert "Astarte Strijkkwartet" not in {s.title for s in shows}
    assert summary(shows, 2) == [("2026-12-20T14:00", "Verhalen uit de Magische tuin", ""),
                                 ("2026-12-20T20:00", "Sense and Sensibility", "")]
    assert shows[0].kids and not shows[1].kids


def test_texel_microdata():
    shows = texel.parse(page("texel.html"), TODAY)
    assert summary(shows, 2) == [("2026-12-19T13:45", "Juf Braaksel en het Meesterbrein", ""),
                                 ("2026-12-19T14:00", "The Cat in the Hat", "NL")]
    assert shows[0].url == "https://tickets.cinematexel.nl/nl-NL/Show/Details/-1381501"
    assert shows[0].film_url.startswith("https://www.cinematexel.nl/films/film/")


def test_de_muze_films_only_and_ticket_links():
    shows = demuze.parse(page("demuze.html"), TODAY)
    titles = {s.title for s in shows}
    assert "Angry Birds 3" in titles and not any("Game Night" in t for t in titles)
    first = [s for s in shows if s.start == "2026-12-21T15:20"]
    assert len(first) == 1 and first[0].url == "https://tickets.demuze.nl/mtTicket/performance/10396312"
    assert first[0].film_url == "https://demuze.nl/programma/angry-birds-3/"


def test_rkz_bios_page_data():
    shows = rkzbios.parse(page("rkzbios.html"), TODAY)
    assert summary(shows, 3) == [("2026-12-19T20:30", "Wild Horse Nine", "OV"),
                                 ("2026-12-21T20:30", "Wild Horse Nine", "OV"),
                                 ("2026-12-28T20:30", "Wildwood", "OV")]
    assert shows[0].url.startswith("https://rkzbios.nl/tickets?movieId=279&movieDateId=497")
    assert shows[0].poster == "https://rkzbiosapi.jimboplatform.nl/media/original_images/wild_horse_nine_poster.jpg"
    assert rkzbios.version_of("Nederlands") == "NL" and rkzbios.version_of("") == ""


def test_meerpaal_films_without_workshops():
    shows = meerpaal.parse(page("meerpaal.html"), TODAY)
    assert summary(shows, 3) == [("2026-12-19T10:30", "Dikkie Dik 3: Dikkie Dik krijgt bezoek", ""),
                                 ("2026-12-19T13:00", "Juf Braaksel en Het Meesterbrein", ""),
                                 ("2026-12-19T15:15", "The Cat in the Hat", "NL")]
    hexed = [s for s in shows if s.title == "Disney's Hexed"][0]
    assert hexed.flags == ("3D",) and hexed.version == "NL" and hexed.kids
    assert not any("Move, Make" in s.title for s in shows)
    assert shows[0].url.startswith("https://apps.ticketmatic.com/widgets/meerpaal/")


def test_wesopa_films_among_theatre():
    events = wesopa.parse_list(page("wesopa_list.html"), TODAY)
    assert len(events) == 30 and events[0] == {"id": "267365", "title": "Elfie Tromp",
                                               "subtitle": "Aai Poesje Aai Poesje", "start": "2026-12-19T20:30"}
    assert events[-1]["start"] == "2027-02-06T20:30"  # no year in the list: January and February are next year
    film = wesopa.parse_detail(page("wesopa_film.html"), TODAY)
    kids = wesopa.parse_detail(page("wesopa_kids.html"), TODAY)
    cabaret = wesopa.parse_detail(page("wesopa_cabaret.html"), TODAY)
    assert film == {"start": "2026-12-20T15:00", "genre": "Film"}
    assert kids == {"start": "2026-12-20T11:00", "genre": "Familie/jeugd"}
    by_id = {e["id"]: e for e in events}
    cycle = wesopa.to_show(by_id["277785"], film)
    assert (cycle.title, cycle.start, cycle.version, cycle.kids) == ("The Cycle of Love", "2026-12-20T15:00", "", False)
    assert cycle.url == "https://secure.ticketunie.com/Widgets/408/357/TicketShop/277785/?lang=nl&theme=Wesopa"
    mice = wesopa.to_show(by_id["278949"], kids)  # a children's film: not "Film", but a country and year
    assert (mice.title, mice.version, mice.kids) == ("Missie Muizenjacht", "NL", True)
    assert wesopa.to_show(by_id["265123"], cabaret) is None
    assert wesopa.to_show(by_id["251026"], {"start": "", "genre": "Pubquiz"}) is None  # "... over heel 2026"
    films = [e["title"] for e in events if wesopa.is_film(e["subtitle"], "")]
    assert films == ["Missie Muizenjacht (NL versie)", "The Cycle of Love", "Toutes directions", "Disney's Hexed (NL)",
                     "Fausse Note", "Azart: Come make Art", "Laatbloeier", "Queen at Sea", "Wild Horse Nine",
                     "The Cat in the Hat", "The Only Living Pickpocket in New York"]


def test_add_shows_window_dedupe_and_versions():
    shows = [base.Show("Hexed", "2026-12-19T14:00", "u1", version="NL"),
             base.Show("Hexed", "2026-12-19T16:00", "u2"),
             base.Show("Hexed", "2026-12-19T16:00", "u2"),
             base.Show("Hexed", "2027-02-01T16:00", "u3"),
             base.Show("Yugly", "2026-12-20T13:00", "u4", kids=True)]
    result = SourceResult("indie")
    assert indie.add_shows("cinema-x", shows, WEEK, result) == 3
    assert [(s.start, s.version) for s in result.screenings[:2]] == [("2026-12-19T14:00", "NL"), ("2026-12-19T16:00", "OV")]
    assert result.films["cinema-x#yugly"]["isKids"] and set(result.cinemas) == {"cinema-x"}


def test_a_failing_site_is_reported_and_the_rest_still_count(monkeypatch):
    class Boom:
        CINEMA_ID = "broken-cinema"

        @staticmethod
        def fetch(http, today):
            raise TimeoutError("slow")

    class Fine:
        CINEMA_ID = "fine-cinema"

        @staticmethod
        def fetch(http, today):
            return [base.Show("Film", f"{sorted(indie.window())[0]}T20:00", "u")]

    monkeypatch.setattr(indie, "SITES", [Boom, Fine])
    result = indie.fetch()
    assert result.failed == {"broken-cinema"} and set(result.cinemas) == {"fine-cinema"}
    assert result.errors == ["broken-cinema: TimeoutError: slow"]
