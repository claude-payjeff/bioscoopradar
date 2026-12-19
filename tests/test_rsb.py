"""RSB Cinemas adapter: a /filmprogramma page built from real programme objects (Dec 2026)."""
from pathlib import Path

from scraper.adapters import rsb
from scraper.common import SourceResult
from scraper.run import Registry

PAGE = (Path(__file__).parent / "fixtures" / "rsb" / "filmprogramma.html").read_text(encoding="utf-8")
SITE = "https://www.cinelounge.nl"


def parsed(days=("2026-12-19",)):
    result = SourceResult("rsb")
    rsb.add_programme(SITE, "cinelounge-houten", rsb.programme(PAGE), set(days), result)
    return result


def test_programme_finds_every_film_once():
    assert len(rsb.programme(PAGE)) == 3


def test_screenings_versions_flags_and_booking_links():
    r = parsed()
    assert len(r.screenings) == 5
    by_title = {}
    for s in r.screenings:
        by_title.setdefault(r.films[s.film]["title"], []).append(s)
    birds = by_title["Angry Birds 3"]
    assert [s.start for s in birds] == ["2026-12-19T09:30", "2026-12-19T13:15"]
    assert {s.version for s in birds} == {"NL"}
    avengers = by_title["Avengers: Doomsday"]
    assert {s.version for s in avengers} == {"OV"}
    assert [s.flags for s in avengers] == [(), (), ("3D",)]
    assert avengers[0].url == f"{SITE}/filmprogramma/avengers-doomsday/reserveren/321997"
    assert all(s.cinema == "cinelounge-houten" for s in r.screenings)


def test_film_details():
    films = {f["title"]: f for f in parsed().films.values()}
    birds, avengers = films["Angry Birds 3"], films["Avengers: Doomsday"]
    assert birds["kijkwijzer"] == "6" and birds["isKids"] and birds["runtime"] == 98
    assert "Animation" in birds["genres"]
    assert avengers["kijkwijzer"] == "12" and not avengers["isKids"] and avengers["runtime"] == 151
    assert avengers["url"] == f"{SITE}/filmprogramma/avengers-doomsday"


def test_days_outside_the_window_are_left_out():
    r = parsed(days=("2027-01-26",))
    assert {r.films[s.film]["title"] for s in r.screenings} == {"The Debut"}


def test_titles():
    assert rsb.film_title("Angry Birds 3 (Nederlands gesproken)") == ("Angry Birds 3", "NL")
    assert rsb.film_title("Senioren Cinema: The Debut") == ("The Debut", "")
    assert rsb.film_title("Kleuter Vroege Vogel: Rintje (NL)") == ("Rintje", "NL")
    assert rsb.film_title("Weapons (16+)") == ("Weapons", "")


def test_kijkwijzer_runtime_and_version():
    assert rsb.kijkwijzer("Grof Taalgebruik,Eng,12,Geweld") == "12"
    assert rsb.kijkwijzer("Alle Leeftijden") == "AL"
    assert rsb.kijkwijzer("Eng") is None
    assert rsb.runtime_minutes("01:20:00") == 80
    assert rsb.runtime_minutes("") is None
    assert rsb.version_of("", "Nederlandstalige kinderfilm") == "NL"
    assert rsb.version_of("", "Reguliere film (Engelstalig)") == "OV"
    assert rsb.version_of("NL", "Reguliere film (Engelstalig)") == "NL"


def test_escaped_quotes_do_not_cut_a_chunk_short():
    html = 'self.__next_f.push([1,"a \\"quoted\\"]) b"])'
    assert rsb.rsc_text(html) == 'a "quoted"]) b'


def test_registry_takes_registry_ids_as_is():
    reg = Registry([{"id": "cinelounge-houten", "name": "CineLounge Houten", "city": "Houten", "lat": 52.0, "lon": 5.2}])
    assert reg.match("x", {"registryId": "cinelounge-houten"}) == "cinelounge-houten"
    assert reg.match("x", {"registryId": "gone-cinema", "city": "Houten"}) is None
