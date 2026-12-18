from scraper import run
from scraper.common import Screening, SourceResult, window

REG = [
    {"id": "vue-hilversum", "name": "Vue Hilversum", "city": "Hilversum", "lat": 52.22, "lon": 5.17, "chain": "Vue", "aliases": ["vue-hilversum"]},
    {"id": "vue-den-bosch", "name": "Vue Den Bosch", "city": "'s-Hertogenbosch", "lat": 51.69, "lon": 5.30, "chain": "Vue", "aliases": []},
    {"id": "pathe-arena", "name": "Pathé Arena", "city": "Amsterdam", "lat": 52.3123, "lon": 4.9449, "chain": "Pathé", "aliases": ["pathe-arena"]},
    {"id": "filmhuis-bussum", "name": "Filmhuis Bussum", "city": "Bussum", "lat": 52.27, "lon": 5.16, "chain": None, "aliases": ["filmhuis-bussum"]},
]


def test_registry_matching():
    reg = run.Registry(REG)
    assert reg.match("1003", {"name": "Vue Hilversum", "city": "Hilversum", "chain": "Vue"}) == "vue-hilversum"
    assert reg.match("1010", {"name": "Vue Den Bosch", "city": "Den Bosch", "chain": "Vue"}) == "vue-den-bosch"
    assert reg.match("pathe-amsterdam-arena", {"city": "Amsterdam", "lat": 52.3125, "lon": 4.9452, "chain": "Pathé"}) == "pathe-arena"
    assert reg.match("x", {"city": "Utrecht", "chain": "Vue"}) is None


def test_build_merges_films_and_prefers_direct_sources():
    day = window()[1]
    vue_res = SourceResult("vue", cinemas={"1003": {"name": "Vue Hilversum", "city": "Hilversum", "chain": "Vue"}},
                           films={"HO1": {"title": "Disney's Hexed", "originalTitle": "Hexed", "kijkwijzer": "6", "isKids": True, "runtime": 109}},
                           screenings=[Screening("HO1", "1003", f"{day}T14:00", "NL", "https://vue/b", ())])
    interim_res = SourceResult("interim",
                               cinemas={"vue-hilversum": {"legacyId": "vue-hilversum"}, "filmhuis-bussum": {"legacyId": "filmhuis-bussum"}},
                               films={"Hexed": {"title": "Hexed", "ratings": {"audience": 7.1}}},
                               screenings=[Screening("Hexed", "vue-hilversum", f"{day}T15:00", "", "", ()),
                                           Screening("Hexed", "filmhuis-bussum", f"{day}T16:00", "", "", ())])
    films, screenings, sources, status = run.build({"vue": vue_res, "interim": interim_res}, run.Registry(REG))
    assert len(films) == 1
    film = next(iter(films.values()))
    assert film["kijkwijzer"] == "6" and film["ratings"] == {"audience": 7.1} and film["isKids"]
    assert sources == {"vue-hilversum": "vue", "filmhuis-bussum": "interim"}
    assert [(s[1], s[2][11:]) for s in screenings] == [("filmhuis-bussum", "16:00"), ("vue-hilversum", "14:00")]
    assert status["vue"]["ok"] and status["interim"]["cinemas"] == 1


def test_failed_source_carries_over_previous_future_screenings():
    day = window()[2]
    previous = {"cinemaSources": {"pathe-arena": "pathe"}, "films": {"dune": {"title": "Dune"}},
                "screenings": [["dune", "pathe-arena", f"{day}T20:00", "OV", "", ""],
                               ["dune", "pathe-arena", "2000-01-01T20:00", "OV", "", ""]]}
    failed = SourceResult("pathe", errors=["HTTPError: 403"])
    films, screenings, sources, status = run.build({"pathe": failed}, run.Registry(REG), previous)
    assert screenings == [("dune", "pathe-arena", f"{day}T20:00", "OV", "", "")]
    assert sources == {"pathe-arena": "pathe"} and status["pathe"]["carriedOver"] == 1 and not status["pathe"]["ok"]


def test_unknown_versions_are_filled_from_agreeing_sources():
    day = window()[1]
    vue_res = SourceResult("vue", cinemas={"1003": {"name": "Vue Hilversum", "city": "Hilversum", "chain": "Vue"}},
                           films={"HO2": {"title": "Dikkie Dik 3"}},
                           screenings=[Screening("HO2", "1003", f"{day}T10:00", "NL", "", ())])
    interim_res = SourceResult("interim", cinemas={"filmhuis-bussum": {"legacyId": "filmhuis-bussum"}},
                               films={"dd": {"title": "Dikkie Dik 3"}, "other": {"title": "Other"}},
                               screenings=[Screening("dd", "filmhuis-bussum", f"{day}T11:00", "", "", ()),
                                           Screening("other", "filmhuis-bussum", f"{day}T12:00", "", "", ())])
    _, screenings, _, _ = run.build({"vue": vue_res, "interim": interim_res}, run.Registry(REG))
    versions = {(s[0], s[1]): s[3] for s in screenings}
    assert versions[("dikkie-dik-3", "filmhuis-bussum")] == "NL"
    assert versions[("other", "filmhuis-bussum")] == ""
