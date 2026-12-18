import json
from pathlib import Path

from scraper.adapters import interim, pathe, vue
from scraper.common import SourceResult, clean_title, normalize_kijkwijzer, title_keys

FIX = Path(__file__).parent / "fixtures"


def load(name):
    return json.loads((FIX / name).read_text(encoding="utf-8"))


def test_clean_title_and_keys():
    assert clean_title("Minions & Monsters (NL)") == ("Minions & Monsters", "NL")
    assert clean_title("Avatar: Fire and Ash (OV) (3D)")[0] == "Avatar: Fire and Ash"
    assert "hexed" in title_keys("Disney's Hexed")
    assert "angry-birds-movie-3" in title_keys("The Angry Birds Movie 3")


def test_kijkwijzer():
    assert normalize_kijkwijzer("al") == "AL"
    assert normalize_kijkwijzer("-12ans") == "12"
    assert normalize_kijkwijzer("tbc") is None


def test_vue_parse_films():
    payload = load("vue/films-1003.json")
    days = {s["startTime"][:10] for f in payload["result"] for g in f["showingGroups"] for s in g["sessions"]}
    res = SourceResult("vue")
    vue.parse_films("1003", payload, days, res)
    assert len(res.films) == 3
    titles = {f["title"]: f for f in res.films.values()}
    juf = titles["Juf Braaksel en het Meesterbrein"]
    assert juf["isKids"]
    avengers = titles["Avengers: Doomsday"]
    assert avengers["kijkwijzer"] == "12" and not avengers["isKids"]
    by_film = {}
    for s in res.screenings:
        by_film.setdefault(res.films[s.film]["title"], []).append(s)
    assert {s.version for s in by_film["Juf Braaksel en het Meesterbrein"]} == {"NL"}
    assert {s.version for s in by_film["Avengers: Doomsday"]} == {"OV"}
    assert all(s.url.startswith("https://www.vuecinemas.nl/kopen/") for s in res.screenings)
    assert any("Infinity Vision" in s.flags for s in by_film["Avengers: Doomsday"])
    assert all(len(s.start) == 16 and s.start[10] == "T" for s in res.screenings)


def test_vue_parse_cinemas():
    out = vue.parse_cinemas({"result": [{"cinemas": [{"cinemaId": 1003, "cinemaName": "Hilversum"}]}]})
    assert out == {"1003": {"name": "Vue Hilversum", "city": "Hilversum", "chain": "Vue"}}


def test_pathe_cinemas():
    out = pathe.parse_cinemas(load("pathe/cinemas.json"))
    assert len(out) == 31
    noord = out["pathe-amsterdam-noord"]
    assert noord["city"] == "Amsterdam" and 52.3 < noord["lat"] < 52.5 and 4.8 < noord["lon"] < 5.0


def test_pathe_matrix_and_meta():
    matrix = load("pathe/cinema-pathe-helmond.json")
    cells = list(pathe.matrix_cells("pathe-helmond", matrix, {"2026-09-13"}))
    assert cells and all(c[2] == "2026-09-13" for c in cells)
    shows = {s["slug"]: s for s in load("pathe/shows.json")["shows"]}
    meta = pathe.film_meta(shows["spider-man-brand-new-day-48103"])
    assert meta["title"] == "Spider-Man: Brand New Day"
    assert meta["kijkwijzer"] == "12" and meta["runtime"] == 145
    assert "Action" in meta["genres"]
    minions = pathe.film_meta(shows["minions-monsters-nl-48100"])
    assert "(NL)" not in minions["title"]


def test_pathe_showtimes():
    rows = pathe.parse_showtimes("minions-monsters-nl-48100", "pathe-helmond",
                                 load("pathe/minions-monsters-nl-48100__pathe-helmond__2026-09-13.json"))
    assert [r.start for r in rows] == ["2026-09-13T10:30", "2026-09-13T12:40"]
    assert {r.version for r in rows} == {"NL"}
    assert rows[0].url.startswith("https://s.pathe.nl/")
    spider = pathe.parse_showtimes("spider-man-brand-new-day-48103", "pathe-arena", load("pathe/showtimes-spider-arena.json"))
    assert {r.version for r in spider} == {"OV"}
    assert any({"3D", "4DX"} <= set(r.flags) for r in spider)


def test_interim_parse():
    payload = {
        "movies": [{
            "title": "Minions & Monsters (NL)", "genres": ["Animation"], "language": "Nederlands",
            "ratings": {"imdb": 6.9}, "duration": 90,
            "showtimes": [{"theaterId": "filmhuis-bussum", "day": "2026-12-19", "times": ["14:00", "16:30"]}],
        }],
        "theaters": [{"id": "filmhuis-bussum", "name": "Filmhuis Bussum"}],
    }
    res = SourceResult("interim")
    interim.parse(payload, {"2026-12-19"}, res)
    assert [s.start for s in res.screenings] == ["2026-12-19T14:00", "2026-12-19T16:30"]
    assert {s.version for s in res.screenings} == {"NL"}
    film = next(iter(res.films.values()))
    assert film["title"] == "Minions & Monsters" and film["ratings"] == {"audience": 6.9}


def test_pathe_genres_are_normalized():
    from scraper.common import normalize_genres
    assert normalize_genres(["Animatie", "Kinderfilm", "Nog niet bekend", "Familiefilm", "Fantasie", "Nederlands"]) == \
        ["Animation", "Kids", "Family", "Fantasy"]
