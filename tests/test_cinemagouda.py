"""Cinema Gouda adapter: two day blocks and the start of "Later" from the film agenda (19 Dec 2026)."""
from pathlib import Path

from scraper.adapters import cinemagouda
from scraper.common import SourceResult

PAGE = (Path(__file__).parent / "fixtures" / "cinemagouda" / "filmagenda.html").read_text(encoding="utf-8")


def parsed(days=("2026-12-19", "2026-12-20")):
    result = SourceResult("cinemagouda")
    cinemagouda.add_items(cinemagouda.parse(PAGE), set(days), result)
    return result


def by_title(r, title):
    return [s for s in r.screenings if r.films[s.film]["title"] == title]


def test_titles():
    assert cinemagouda.film_title("Disney&#x27;s Hexed (NL-versie)") == ("Disney's Hexed", "NL")
    assert cinemagouda.film_title("Cine&#x2B;: Fatherland") == ("Fatherland", "")
    assert cinemagouda.film_title("River (16&#x2B;)") == ("River", "")


def test_day_blocks_and_the_later_block_is_ignored():
    items = cinemagouda.parse(PAGE)
    assert {it["day"] for it in items} == {"2026-12-19", "2026-12-20"}
    assert not any(it["title"] == "The Angry Birds Movie 3" for it in items)


def test_screenings_flags_and_links():
    r = parsed(days=("2026-12-19",))
    assert len(r.screenings) == 23
    assert [(s.start[11:], s.flags) for s in by_title(r, "Avengers: Doomsday")] == [
        ("14:00", ("3D", "Dolby Atmos")), ("17:25", ("3D", "Dolby Atmos")), ("21:00", ("3D",))]
    assert by_title(r, "Fatherland")[0].url.startswith("https://ticketing.cinemagouda.nl/mtTicket/performance/")
    assert set(r.cinemas) == {"cinema-gouda"}


def test_versions_and_kids():
    r = parsed()
    assert {s.version for s in by_title(r, "Disney's Hexed")} == {"NL", "OV"}
    assert {s.version for s in by_title(r, "The Cat in the Hat")} == {"NL"}
    films = {f["title"]: f for f in r.films.values()}
    assert films["Dikkie Dik 3: Dikkie Dik krijgt bezoek"]["isKids"]
    assert not films["Dune: Part Three"]["isKids"]
    assert films["Fatherland"]["poster"].startswith("https://www.cinemagouda.nl/cache/")


def test_activities_are_left_out():
    page = PAGE.replace(">2D</span>", ">ACTIVITEIT</span>", 1)
    result = SourceResult("cinemagouda")
    cinemagouda.add_items(cinemagouda.parse(page), {"2026-12-19"}, result)
    assert len(result.screenings) == 22


def test_days_outside_the_window_are_left_out():
    assert parsed(days=("2026-12-28",)).screenings == []
