"""C-Cinema adapter: a trimmed real api.c-cinema.nl /api/movies answer (19 Dec 2026)."""
import json
from pathlib import Path

from scraper.adapters import ccinema
from scraper.common import SourceResult

FILMS = json.loads((Path(__file__).parent / "fixtures" / "ccinema" / "movies.json").read_text(encoding="utf-8"))["data"]


def parsed(days=("2026-12-19",)):
    result = SourceResult("ccinema")
    ccinema.add_films(FILMS, set(days), result)
    return result


def test_screenings_in_amsterdam_time():
    r = parsed()
    assert len(r.screenings) == 26
    assert set(r.cinemas) == set(ccinema.CINEMAS.values())
    first = r.screenings[0]
    assert (first.cinema, first.start) == ("c-cinema-roosendaal", "2026-12-19T11:15")  # 10:15 UTC
    assert first.url.startswith("https://tickets.c-cinema.nl/")


def test_2d_and_3d_listings_are_one_film():
    r = parsed()
    titles = sorted(f["title"] for f in r.films.values())
    assert titles == ["Angry Birds 3", "Avengers: Doomsday", "Disney's Hexed"]
    birds = [s for s in r.screenings if r.films[s.film]["title"] == "Angry Birds 3"]
    assert [s.start[11:] for s in birds if s.flags == ("3D",)] == ["16:15", "16:15"]
    assert {s.version for s in birds} == {"NL"}


def test_versions_and_details():
    r = parsed()
    films = {f["title"]: f for f in r.films.values()}
    assert {s.version for s in r.screenings if r.films[s.film]["title"] == "Avengers: Doomsday"} == {"OV"}
    birds = films["Angry Birds 3"]
    assert birds["kijkwijzer"] == "6" and birds["runtime"] == 98 and birds["isKids"]
    assert birds["genres"][:2] == ["Animation", "Family"]
    assert birds["url"] == "https://www.c-cinema.nl/films/angry-birds-3-2d"
    assert birds["poster"].startswith("https://cdn.c-cinema.nl")


def test_series_prefix_and_later_days():
    r = parsed(days=("2027-01-18",))
    assert {(r.films[s.film]["title"], s.version) for s in r.screenings} == {("500 Miles", "OV")}


def test_titles_and_version_rules():
    assert ccinema.film_title("Angry Birds 3 - 3D") == ("Angry Birds 3", "", True)
    assert ccinema.film_title("Disney's Hexed (NL) - 2D") == ("Disney's Hexed", "NL", False)
    assert ccinema.film_title("C-Cine+ Heart Of The Beast 2D") == ("Heart Of The Beast", "", False)
    assert ccinema.film_title("Kleuterbios: Fien en Teun op de Feestparade")[0] == "Fien en Teun op de Feestparade"
    assert ccinema.version_of("", "Nederlands", None) == "NL"
    assert ccinema.version_of("", "Spaans, Italiaans, Engels", "Nederlands ondertiteld") == "OV"
    assert ccinema.version_of("", "", "Nederlands ondertiteld") == "OV"
    assert ccinema.version_of("", "Nederlands, Frans, Engels", "Nederlands ondertiteld") == ""
    assert ccinema.version_of("", None, None) == ""


def test_trailer_is_the_youtube_id():
    films = {f["title"]: f for f in parsed().films.values()}
    assert all(len(f["trailer"]) == 11 for f in films.values())


def test_youtube_id_accepts_only_youtube_addresses():
    from scraper.common import youtube_id
    assert youtube_id("https://www.youtube.com/embed/nMQKPU006BE?v=nMQKPU006BE") == "nMQKPU006BE"
    assert youtube_id("https://youtu.be/p0g6HUPnToo") == "p0g6HUPnToo"
    assert youtube_id("https://www.youtube.com/watch?feature=x&v=p0g6HUPnToo") == "p0g6HUPnToo"
    assert youtube_id("https://evil.example/watch?v=p0g6HUPnToo") == ""
    assert youtube_id("https://www.youtube.com/watch?v=p0g6HUPnToo123") == ""
    assert youtube_id(None) == ""
