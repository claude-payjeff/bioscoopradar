"""Luxor adapter: three real film blocks from luxor.nl/films-programma (19 Dec 2026)."""
from pathlib import Path

from scraper.adapters import luxor
from scraper.common import SourceResult

PAGE = (Path(__file__).parent / "fixtures" / "luxor" / "films-programma.html").read_text(encoding="utf-8")


def parsed(days=("2026-12-19",), page=PAGE):
    result = SourceResult("luxor")
    luxor.add_films(luxor.parse(page), set(days), result)
    return result


def test_parse_films_and_kijkwijzer():
    films = luxor.parse(PAGE)
    assert [(f["title"], f["kijkwijzer"]) for f in films] == [
        ("Juf Braaksel en het Meesterbrein", "AL"), ("Avengers: Doomsday", "12"), ("The Cat in the Hat (NL)", "6")]
    assert films[0]["poster"].startswith("https://www.luxor.nl/media/poster/")


def test_screenings_per_cinema():
    r = parsed()
    assert len(r.screenings) == 18
    assert set(r.cinemas) == {"luxor-hoogeveen", "luxor-meppel", "luxor-steenwijk"}
    avengers = [s for s in r.screenings if r.films[s.film]["title"] == "Avengers: Doomsday"]
    assert [s.start[11:] for s in avengers if s.cinema == "luxor-meppel"] == ["14:45", "18:20", "20:45"]
    three_d = [s for s in avengers if s.flags]
    assert [(s.start, s.flags) for s in three_d] == [("2026-12-19T20:00", ("3D", "Dolby Atmos"))]
    assert three_d[0].url.endswith("tickets.php?showid=1390")


def test_versions_and_kids():
    r = parsed()
    films = {f["title"]: f for f in r.films.values()}
    assert {s.version for s in r.screenings if r.films[s.film]["title"] == "The Cat in the Hat"} == {"NL"}
    assert {s.version for s in r.screenings if r.films[s.film]["title"] == "Avengers: Doomsday"} == {""}
    assert films["Juf Braaksel en het Meesterbrein"]["isKids"] and not films["Avengers: Doomsday"]["isKids"]


def test_bare_title_next_to_a_dubbed_one_is_ov():
    # The same film listed twice: rename Avengers to "The Cat in the Hat" without (NL).
    page = PAGE.replace(">Avengers: Doomsday<", ">The Cat in the Hat<")
    r = parsed(page=page)
    versions = {s.version for s in r.screenings if s.film.endswith("avengers-doomsday")}
    assert versions == {"OV"}


def test_days_outside_the_window_are_left_out():
    assert parsed(days=("2031-01-01",)).screenings == []


def test_flags():
    assert luxor.flags_of(["3D / RELAX STOEL"]) == ("3D",)
    assert luxor.flags_of(["Kies je comfort", "Voorpremière"]) == ()
