"""schema.org JSON-LD adapter: kokcinemaxx.nl/films/harderwijk/ (19 Dec 2026, trimmed)."""
from pathlib import Path

from scraper.adapters import jsonld as kok
from scraper.common import SourceResult

PAGE = (Path(__file__).parent / "fixtures" / "jsonld" / "films-harderwijk.html").read_text(encoding="utf-8")


def parsed(days=("2026-12-19",)):
    result = SourceResult("kok")
    kok.add_events("https://www.kokcinemaxx.nl/films/harderwijk/", kok.screening_events(PAGE), "kok-cinemaxx-harderwijk", set(days), result)
    return result


def test_finds_screening_events_only():
    events = kok.screening_events(PAGE)
    assert len(events) == 30 and all(e["@type"] == "ScreeningEvent" for e in events)


def test_screenings():
    r = parsed()
    assert len(r.screenings) == 29
    assert list(r.cinemas) == ["kok-cinemaxx-harderwijk"]
    first = r.screenings[0]
    assert (r.films[first.film]["title"], first.start) == ("Juf Braaksel en het Meesterbrein", "2026-12-19T10:00")
    assert first.url == "https://www.kokcinemaxx.nl/tickets/?showid=168212"


def test_2d_3d_and_dutch_versions_are_one_film():
    r = parsed()
    titles = {f["title"] for f in r.films.values()}
    assert {"Angry Birds 3", "Disney's Hexed", "Avengers: Doomsday", "The Cat in the Hat"} <= titles
    avengers = [s for s in r.screenings if r.films[s.film]["title"] == "Avengers: Doomsday"]
    assert [(s.start[11:], s.flags) for s in avengers] == [
        ("14:00", ()), ("15:30", ("3D",)), ("21:00", ("3D",)), ("21:30", ())]
    birds = [s for s in r.screenings if r.films[s.film]["title"] == "Angry Birds 3"]
    assert {(s.version, s.flags) for s in birds} == {("NL", ("3D",))}


def test_film_details():
    films = {f["title"]: f for f in parsed().films.values()}
    juf = films["Juf Braaksel en het Meesterbrein"]
    assert juf["director"] == "David Cocheret"
    assert juf["url"] == "https://www.kokcinemaxx.nl/film/juf-braaksel-en-het-meesterbrein/"
    assert juf["synopsis"].startswith("Juf Braaksel is terug en ze is… lief?!")
    assert "<p>" not in juf["synopsis"]


def test_ov_listing_later_in_the_week():
    r = parsed(days=("2026-12-24",))
    assert [(r.films[s.film]["title"], s.version) for s in r.screenings] == [("The Angry Birds Movie 3", "OV")]


def test_titles():
    assert kok.film_title("Angry Birds 3 (NL) 3D") == ("Angry Birds 3", "NL", True)
    assert kok.film_title("Disney&#8217;s Hexed (NL) 2D") == ("Disney's Hexed", "NL", False)
    assert kok.film_title("Peuter- en kleuterbios Fien en Teun: De Feestparade")[0] == "Fien en Teun: De Feestparade"
    assert kok.film_title("Ladiesnight Nooit Te Oud")[0] == "Nooit Te Oud"
    assert kok.film_title("Sense and Sensibility (Filmtheater)")[0] == "Sense and Sensibility"


CINEWORLD = (Path(__file__).parent / "fixtures" / "jsonld" / "cineworld-films.html").read_text(encoding="utf-8")


def test_cineworld_escaped_script_type_and_dmy_dates():
    result = SourceResult("jsonld")
    events = kok.screening_events(CINEWORLD)
    assert len(events) == 4
    kok.add_events("https://www.cineworld.nl/films", events, "cineworld-beverwijk", {"2026-12-19"}, result)
    rows = sorted((result.films[s.film]["title"], s.start, s.version) for s in result.screenings)
    assert rows == [("Avengers: Doomsday", "2026-12-19T12:45", "OV"), ("Chateau Moordland", "2026-12-19T18:30", "NL"),
                    ("Dune: Part Three", "2026-12-19T15:30", "OV"), ("Ebenezer", "2026-12-19T16:00", "OV")]
    avengers = next(f for f in result.films.values() if f["title"] == "Avengers: Doomsday")
    assert avengers["poster"].startswith("https://www.cineworld.nl/media/")
    assert avengers["director"] == "Anthony Russo, Joe Russo"


def test_dates_languages_and_formats():
    assert kok.local_start("19-12-2026 12:45:00") == "2026-12-19T12:45"
    assert kok.local_start("2026-12-19T10:00:00+01:00") == "2026-12-19T10:00"
    assert kok.local_start("2026-12-19T09:00:00Z") == "2026-12-19T10:00"
    assert kok.language_version("EN, NL-ond") == "OV"
    assert kok.language_version("NL") == "NL"
    assert kok.language_version("") == ""
    assert kok.film_title("Violent Night 2 (16&#x2B;)")[0] == "Violent Night 2"
    result = SourceResult("jsonld")
    kok.add_events("https://x.nl/films", [{"@type": "ScreeningEvent", "name": "Film", "startDate": "2026-12-19T20:00:00+01:00",
                                         "videoFormat": "3D", "url": "https://x.nl/t/1"}], "x", {"2026-12-19"}, result)
    assert result.screenings[0].flags == ("3D",)


def test_dates_without_leading_zeros():
    """Cineworld writes "1-1-2027 20:00:00" since the end of 2026."""
    page = ('<script type="application/ld+json">{"@type": "ScreeningEvent", "name": "Rose", "startDate": "1-1-2027 20:00:00", '
            '"url": "https://www.cineworld.nl/film/rose/1"}</script>')
    result = SourceResult("jsonld")
    kok.add_events("https://www.cineworld.nl/films", kok.screening_events(page), "cineworld-beverwijk", {"2027-01-01"}, result)
    assert [s.start for s in result.screenings] == ["2027-01-01T20:00"]
