"""Vista "Browsing" adapter: five real film blocks from Foroxity Roermond (19 Dec 2026)."""
from pathlib import Path

from scraper.adapters import vista
from scraper.common import SourceResult

PAGE = (Path(__file__).parent / "fixtures" / "vista" / "foroxity-roermond.html").read_text(encoding="utf-8")
URL = "https://foroxity.nl/Browsing/Cinemas/Details/0000000002"
WEEK = {f"2026-12-{d}" for d in range(19, 27)}


def parsed(days=WEEK, page=PAGE):
    result = SourceResult("vista")
    vista.add_cinema(page, URL, "foroxity-filmarena-roermond", set(days), result)
    return result


def test_titles_lose_language_format_and_screen_tags():
    assert vista.film_title("Avengers: Doomsday 3D (Infinity Vision)") == ("Avengers: Doomsday", "", {"3D"})
    assert vista.film_title("Dune: Part Three (Atmos)") == ("Dune: Part Three", "", {"Dolby Atmos"})
    assert vista.film_title("Fausse Note (FR)") == ("Fausse Note", "OV", set())
    assert vista.film_title("Shrek 5 (NL)") == ("Shrek 5", "NL", set())


def test_parse_film_blocks():
    films = vista.parse(PAGE, URL)
    assert [(f["title"], f["kijkwijzer"], len(f["sessions"]) > 0) for f in films] == [
        ("Dune: Part Three", "12", True), ("Dune: Part Three", "12", True), ("Angry Birds 3", "6", True),
        ("Ice Age: Boiling Point", None, False), ("Avengers: Doomsday", "12", True)]
    assert films[0]["poster"].startswith("https://foroxity.nl/CDN/media/entity/get/FilmPosterGraphic/")
    start, url, attributes = films[0]["sessions"][0]
    assert start == "2026-12-19T14:45"
    assert url.startswith("https://foroxity.nl/Ticketing/visSelectTickets.aspx?cinemacode=0000000002&txtSessionId=")
    assert "DolbyAtmos" in attributes


def test_screenings_versions_and_flags():
    r = parsed(days={"2026-12-19"})
    dune = sorted((s.start[11:], s.flags) for s in r.screenings if r.films[s.film]["title"] == "Dune: Part Three")
    assert dune == [("14:45", ("Dolby Atmos",)), ("19:30", ("Dolby Atmos",)), ("21:15", ())]
    assert {s.version for s in r.screenings} == {"OV"}
    assert len({s.film for s in r.screenings}) == 1  # the Atmos listing is the same film


def test_kids_and_dubbed_and_3d():
    r = parsed()
    films = {f["title"]: f for f in r.films.values()}
    assert films["Angry Birds 3"]["isKids"] and not films["Dune: Part Three"]["isKids"]
    assert {s.version for s in r.screenings if r.films[s.film]["title"] == "Angry Birds 3"} == {"NL"}
    assert {s.flags for s in r.screenings if r.films[s.film]["title"] == "Avengers: Doomsday"} == {("3D",)}
    assert "Ice Age: Boiling Point" not in films  # no sessions, so no film entry


def test_days_outside_the_window_are_left_out():
    assert parsed(days={"2027-01-01"}).screenings == []
    assert set(parsed().cinemas) == {"foroxity-filmarena-roermond"}
