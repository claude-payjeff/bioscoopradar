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
    small_res = SourceResult("rsb",
                               cinemas={"vue-hilversum": {"legacyId": "vue-hilversum"}, "filmhuis-bussum": {"legacyId": "filmhuis-bussum"}},
                               films={"Hexed": {"title": "Hexed", "ratings": {"audience": 7.1}}},
                               screenings=[Screening("Hexed", "vue-hilversum", f"{day}T15:00", "", "", ()),
                                           Screening("Hexed", "filmhuis-bussum", f"{day}T16:00", "", "", ())])
    films, screenings, sources, status = run.build({"vue": vue_res, "rsb": small_res}, run.Registry(REG))
    assert len(films) == 1
    film = next(iter(films.values()))
    assert film["kijkwijzer"] == "6" and film["ratings"] == {"audience": 7.1} and film["isKids"]
    assert sources == {"vue-hilversum": "vue", "filmhuis-bussum": "rsb"}
    assert [(s[1], s[2][11:]) for s in screenings] == [("filmhuis-bussum", "16:00"), ("vue-hilversum", "14:00")]
    assert status["vue"]["ok"] and status["rsb"]["cinemas"] == 1


def test_failed_source_carries_over_previous_future_screenings():
    day = window()[2]
    previous = {"cinemaSources": {"pathe-arena": "pathe"}, "films": {"dune": {"title": "Dune"}},
                "screenings": [["dune", "pathe-arena", f"{day}T20:00", "OV", "", ""],
                               ["dune", "pathe-arena", "2000-01-01T20:00", "OV", "", ""]]}
    failed = SourceResult("pathe", errors=["HTTPError: 403"])
    films, screenings, sources, status = run.build({"pathe": failed}, run.Registry(REG), previous)
    assert screenings == [("dune", "pathe-arena", f"{day}T20:00", "OV", "", "")]
    assert sources == {"pathe-arena": "pathe"} and status["pathe"]["carriedOver"] == 1 and not status["pathe"]["ok"]


def test_carried_over_film_merges_with_the_same_film_from_a_later_source():
    day = window()[2]
    previous = {"cinemaSources": {"pathe-arena": "pathe"},
                "films": {"home-alone": {"title": "Home Alone", "kijkwijzer": "6", "runtime": 103}},
                "screenings": [["home-alone", "pathe-arena", f"{day}T20:00", "NL", "", ""]]}
    skipped = SourceResult("pathe", errors=["skipped this run"])
    house = SourceResult("rsb", cinemas={"filmhuis-bussum": {"legacyId": "filmhuis-bussum"}},
                         films={"ha": {"title": "Home Alone", "year": 1990}},
                         screenings=[Screening("ha", "filmhuis-bussum", f"{day}T14:00", "", "", ())])
    films, screenings, _, _ = run.build({"pathe": skipped, "rsb": house}, run.Registry(REG), previous)
    assert list(films) == ["home-alone"]
    assert films["home-alone"]["year"] == 1990 and films["home-alone"]["kijkwijzer"] == "6"
    assert {s[0] for s in screenings} == {"home-alone"}


def test_a_failed_cinema_of_a_working_source_carries_over():
    day = window()[2]
    previous = {"cinemaSources": {"filmhuis-bussum": "rsb", "vue-hilversum": "rsb"}, "films": {"dune": {"title": "Dune"}},
                "screenings": [["dune", "filmhuis-bussum", f"{day}T20:00", "OV", "", ""],
                               ["dune", "vue-hilversum", f"{day}T21:00", "OV", "", ""]]}
    res = SourceResult("rsb", cinemas={"vue-hilversum": {"registryId": "vue-hilversum"}},
                       films={"x": {"title": "Other"}},
                       screenings=[Screening("x", "vue-hilversum", f"{day}T18:00", "", "", ())],
                       errors=["filmhuis-bussum: timeout"], failed={"filmhuis-bussum"})
    _, screenings, sources, status = run.build({"rsb": res}, run.Registry(REG), previous)
    # Bussum (failed) keeps yesterday's show; Hilversum (read fine) only has today's data.
    assert sorted((s[1], s[2][11:]) for s in screenings) == [("filmhuis-bussum", "20:00"), ("vue-hilversum", "18:00")]
    assert sources == {"filmhuis-bussum": "rsb", "vue-hilversum": "rsb"} and status["rsb"]["carriedOver"] == 1
    # scraper/health.py warns per cinema from these, and leaves carried-over cinemas alone
    assert status["rsb"]["carriedCinemas"] == ["filmhuis-bussum"] and status["rsb"]["perCinema"] == {"vue-hilversum": 1}


def test_checked_cinema_without_films_this_week_is_covered():
    day = window()[1]
    res = SourceResult("indie", cinemas={"filmhuis-bussum": {"registryId": "filmhuis-bussum"},
                                         "vue-hilversum": {"registryId": "vue-hilversum"}},
                       films={"x": {"title": "Yugly"}},
                       screenings=[Screening("x", "vue-hilversum", f"{day}T14:00", "", "", ())],
                       checked={"filmhuis-bussum", "vue-hilversum"})
    films, screenings, sources, status = run.build({"indie": res}, run.Registry(REG))
    assert sources == {"filmhuis-bussum": "indie", "vue-hilversum": "indie"}
    assert [s[1] for s in screenings] == ["vue-hilversum"]


def _two_sources(title_a, title_b, **build_kw):
    day = window()[1]
    vue_res = SourceResult("vue", cinemas={"1003": {"name": "Vue Hilversum", "city": "Hilversum", "chain": "Vue"}},
                           films={"A": {"title": title_a}},
                           screenings=[Screening("A", "1003", f"{day}T14:00", "", "", ())])
    house = SourceResult("rsb", cinemas={"filmhuis-bussum": {"legacyId": "filmhuis-bussum"}},
                         films={"B": {"title": title_b}},
                         screenings=[Screening("B", "filmhuis-bussum", f"{day}T15:00", "", "", ())])
    films, _, _, _ = run.build({"vue": vue_res, "rsb": house}, run.Registry(REG), **build_kw)
    return films


def test_title_variants_of_one_film_merge_and_keep_their_old_ids():
    cases = [("Fanny and Alexander (re-release)", "Fanny & Alexander", "fanny-and-alexander"),
             ("La La Land ( 10th Anniversary)", "La La Land", "la-la-land"),
             ("Avengers: Doomsday (Atmos)", "Avengers: Doomsday", "avengers-doomsday"),
             ("Disney Hexed", "Disney's Hexed", "disney-hexed"),
             ("2 Aile Arasında", "Aile Arasında 2", "2-aile-arasinda"),
             ("Amélie – 25th anniversary", "Amélie", "amelie"),
             ("Kleuterbios: Dikkie Dik 3", "Dikkie Dik 3", "kleuterbios-dikkie-dik-3"),
             ("Dag van de korte film 2026 - Europees kinderprogramma",
              "Europees kinderprogramma Dag van de Korte Film 2026", "dag-van-de-korte-film-2026-europees-kinderprogramma")]
    for a, b, fid in cases:
        films = _two_sources(a, b)
        assert list(films) == [fid], (a, b, list(films))
    films = _two_sources("La La Land ( 10th Anniversary)", "La La Land")
    assert films["la-la-land"]["title"] == "La La Land" and films["la-la-land"]["aliases"] == ["la-la-land-10th-anniversary"]
    films = _two_sources("Kleuterbios: Dikkie Dik 3", "Dikkie Dik 3")
    assert films["kleuterbios-dikkie-dik-3"]["title"] == "Dikkie Dik 3"


def test_different_films_and_special_screenings_stay_apart():
    for a, b in [("Paddington 2", "Paddington"), ("Prikkelarm: Laatbloeier", "Laatbloeier"),
                 ("The Lord of the Rings: The Two Towers (Extended Edition)", "The Lord of the Rings: The Two Towers"),
                 ("Dag van de korte film 2026 - Europees kinderprogramma", "Dag van de korte film 2026 - Nederlands kinderprogramma")]:
        assert len(_two_sources(a, b)) == 2, (a, b)


def test_film_rules_merge_and_separate():
    rules = {"merge": {"rbo-26-27-de-notenkraker": "royal-ballet-opera-de-notenkraker"}, "separate": set(), "different": []}
    films = _two_sources("Royal Ballet & Opera: De Notenkraker", "RBO 26/27: De Notenkraker", rules=rules)
    assert list(films) == ["royal-ballet-opera-de-notenkraker"]
    assert films["royal-ballet-opera-de-notenkraker"]["aliases"] == ["rbo-26-27-de-notenkraker"]
    rules = {"merge": {}, "separate": {"la-la-land-10th-anniversary"}, "different": []}
    assert sorted(_two_sources("La La Land (10th Anniversary)", "La La Land", rules=rules)) == ["la-la-land", "la-la-land-10th-anniversary"]


def test_titles_with_the_same_imdb_number_last_night_merge():
    films = _two_sources("Les Misérables", "Les Miserables: The Staged Concert",
                         imdb_ids={"les-miserables": "tt1", "les-miserables-the-staged-concert": "tt1"})
    assert list(films) == ["les-miserables"]


def test_possible_duplicates_lists_look_alikes_but_not_sequels():
    films = {"royal-ballet-de-notenkraker": {"title": "Royal Ballet: De Notenkraker"},
             "royal-ballet-opera-de-notenkraker": {"title": "Royal Ballet & Opera: De Notenkraker"},
             "paddington": {"title": "Paddington"}, "paddington-2": {"title": "Paddington 2"},
             "bridget-jones-diary": {"title": "Bridget Jones' Diary"}, "bridget-jones-s-baby": {"title": "Bridget Jones's Baby"}}
    pairs = run.possible_duplicates(films, {"different": [["bridget-jones-diary", "bridget-jones-s-baby"]]})
    assert [(p[0], p[2]) for p in pairs] == [("royal-ballet-de-notenkraker", "royal-ballet-opera-de-notenkraker")]


def test_special_labels():
    from scraper.common import special_label
    cases = {
        "You Can See Everything - voorpremière": ("You Can See Everything", ["voorpremiere"]),
        "Laatbloeier + Q&A met de regisseur": ("Laatbloeier", ["qa"]),
        "Voorpremière: Wicked": ("Wicked", ["voorpremiere"]),
        "Amrum met inleiding": ("Amrum", ["intro"]),
        "The Debut (voorpremière) + nagesprek": ("The Debut", ["voorpremiere", "qa"]),
        "Sentimental Value - Nederlandse première": ("Sentimental Value", ["premiere"]),
        "Verrassingsfilm": ("Sneak Preview", ["sneak"]),
        "Sneak Preview (OV)": ("Sneak Preview", ["sneak"]),
    }
    for title, expected in cases.items():
        assert special_label(title) == expected, title
    # a label word inside a real title is no label
    for title in ["When Harry Met Sally", "Cinemini: Spelen met eten", "The Premiere", "Introducing Lola", "Preview",
                  "Billie Eilish - Hit Me Hard and Soft: The Tour", "Feestelijk Plezier met Peppa: De Bioscoopbelevenis"]:
        assert special_label(title) == (title, []), title


def test_special_screening_is_flagged_on_the_film_s_own_page():
    films = _two_sources("You Can See Everything - voorpremière", "You Can See Everything")
    assert list(films) == ["you-can-see-everything"]
    assert films["you-can-see-everything"]["aliases"] == ["you-can-see-everything-voorpremiere"]   # old address redirects
    day = window()[1]
    vue_res = SourceResult("vue", cinemas={"1003": {"name": "Vue Hilversum", "city": "Hilversum", "chain": "Vue"}},
                           films={"A": {"title": "Laatbloeier + Q&A"}, "S": {"title": "Sneak Preview"}},
                           screenings=[Screening("A", "1003", f"{day}T14:00", "", "", ("3D",)),
                                       Screening("S", "1003", f"{day}T21:00", "", "", ())])
    house = SourceResult("rsb", cinemas={"filmhuis-bussum": {"legacyId": "filmhuis-bussum"}}, films={"B": {"title": "Laatbloeier"}},
                         screenings=[Screening("B", "filmhuis-bussum", f"{day}T15:00", "", "", ())])
    films, screenings, _, _ = run.build({"vue": vue_res, "rsb": house}, run.Registry(REG))
    assert sorted(films) == ["laatbloeier", "sneak-preview"]
    flags = {(s[0], s[1]): s[5] for s in screenings}
    assert flags[("laatbloeier", "vue-hilversum")] == "3D,qa"
    assert flags[("laatbloeier", "filmhuis-bussum")] == ""   # the other cinema's screening has no talk
    assert flags[("sneak-preview", "vue-hilversum")] == "sneak"


def test_amelie_is_one_film_under_either_title():
    rules = run.load_film_rules()
    long, short = {"title": "Le fabuleux destin d'Amélie Poulain", "year": 2001}, {"title": "Amélie (25th Anniversary)"}
    assert set(run.film_keys(long, rules, {})) & set(run.film_keys(short, rules, {}))


def test_merged_film_keeps_its_own_id_and_title_whichever_source_is_first():
    rules = {"merge": {"amelie": "le-fabuleux-destin-d-amelie-poulain"}, "separate": set(), "different": []}
    long, short = "Le fabuleux destin d'Amélie Poulain", "Amélie (25th Anniversary)"
    for a, b in ((long, short), (short, long)):
        films = _two_sources(a, b, rules=rules)
        assert list(films) == ["le-fabuleux-destin-d-amelie-poulain"], (a, b)
        f = films["le-fabuleux-destin-d-amelie-poulain"]
        assert f["title"] == long and f["aliases"] == ["amelie", "amelie-25th-anniversary"], (a, b)


def _again(tmp_path, monkeypatch, fetched):
    """--again pathe on a small previous scan; returns (schedule, status)."""
    import json
    day = window()[0]
    previous = {"cinemaSources": {"vue-alkmaar": "vue", "pathe-tuschinski-amsterdam": "pathe"},
                "films": {"rose": {"title": "Rose", "year": 2026, "aliases": ["rose-4k"]}, "carol": {"title": "Carol"}},
                "screenings": [["rose", "vue-alkmaar", day + "T00:01", "", "", ""], ["carol", "pathe-tuschinski-amsterdam", window()[1] + "T20:00", "", "", ""],
                               ["carol", "pathe-tuschinski-amsterdam", day + "T00:00", "", "", ""]]}
    status = {"updatedAt": "2026-12-23T05:10:00Z", "sources": {
        "vue": {"cinemas": 20, "screenings": 1}, "pathe": {"cinemas": 0, "boardOffline": True}}}
    (tmp_path / "s.json").write_text(json.dumps(previous))
    (tmp_path / "status.json").write_text(json.dumps(status))
    monkeypatch.setitem(run.SOURCES, "pathe", lambda: fetched)
    monkeypatch.setitem(run.SOURCES, "vue", lambda: 1 / 0)   # must not be asked
    run.main(["--again", "pathe", "--previous", str(tmp_path / "s.json"), "--out", str(tmp_path / "s.json"),
              "--status", str(tmp_path / "status.json")])
    return json.loads((tmp_path / "s.json").read_text()), json.loads((tmp_path / "status.json").read_text())


def test_again_reads_one_source_and_leaves_the_rest_alone(tmp_path, monkeypatch):
    got = SourceResult("pathe", via="relay", cinemas={"pathe-tuschinski-amsterdam": {"registryId": "pathe-tuschinski-amsterdam", "name": "x"}},
                       films={"king": {"title": "King"}},
                       screenings=[Screening("king", "pathe-tuschinski-amsterdam", window()[1] + "T21:00", "", "", ())])
    schedule, status = _again(tmp_path, monkeypatch, got)
    # Vue's film, its past time today and its old address stay; Pathé's programme is the new one, plus
    # what had already begun today
    assert sorted((r[0], r[1], r[2][11:]) for r in schedule["screenings"]) == [
        ("carol", "pathe-tuschinski-amsterdam", "00:00"), ("king", "pathe-tuschinski-amsterdam", "21:00"), ("rose", "vue-alkmaar", "00:01")]
    assert schedule["films"]["rose"]["aliases"] == ["rose-4k"]
    assert status["updatedAt"] == schedule["updatedAt"] == "2026-12-23T05:10:00Z"
    assert status["sources"]["vue"] == {"cinemas": 20, "screenings": 1}
    assert status["sources"]["pathe"]["cinemas"] == 1 and status["sources"]["pathe"]["retries"] == 1
    assert "boardOffline" not in status["sources"]["pathe"]


def test_again_with_the_board_still_offline_keeps_the_old_times(tmp_path, monkeypatch):
    got = SourceResult("pathe", via="relay", errors=["RuntimeError: relay device offline (last seen 40 min ago)"])
    schedule, status = _again(tmp_path, monkeypatch, got)
    assert {r[0] for r in schedule["screenings"]} == {"rose", "carol"}
    assert status["sources"]["pathe"]["boardOffline"] is True and status["sources"]["pathe"]["retries"] == 1


def test_a_refusal_is_not_an_offline_board(tmp_path, monkeypatch):
    got = SourceResult("pathe", via="relay", errors=["RuntimeError: HTTP 403: Forbidden"])
    assert "boardOffline" not in _again(tmp_path, monkeypatch, got)[1]["sources"]["pathe"]
