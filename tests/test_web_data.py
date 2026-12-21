import json

from tools import build_web_data


def write(root, name, data):
    (root / "data").mkdir(exist_ok=True)
    (root / "data" / name).write_text(json.dumps(data))


def test_films_and_day_files(tmp_path):
    films = {"a": {"title": "A", "runtime": 100, "poster": "https://x/a.jpg", "still": "https://x/s.jpg", "synopsis": "S"},
             "b": {"title": "B", "isKids": True},
             "c": {"title": "C (not playing)"}}
    rows = [["a", "kino", "2026-12-21T20:30", "OV", "https://tickets.example/kino/123", "70mm"],
            ["a", "kino", "2026-12-21T18:00", "OV", "https://tickets.example/kino/120", ""],
            ["b", "kino", "2026-12-22T10:00", "NL", "", ""],
            ["b", "lab", "2026-12-22T11:00", "", "https://lab.example/", "IMAX,3D"],
            ["b", "lab", "2026-12-22T14:00", "", "", "qa,voorpremiere"],
            ["zz", "kino", "2026-12-22T11:00", "", "", ""],              # film unknown: left out
            ["a", "kino", "not a date", "", "", ""]]
    write(tmp_path, "schedule.json", {"updatedAt": "2026-12-21T04:00:00Z", "films": films, "screenings": rows,
                                      "cinemaSources": {"kino": "cineville", "lab": "indie", "empty": "indie"}})
    write(tmp_path, "posters.json", {"films": {"a": "posters/0123456789abcdef.webp", "b": "../evil.webp"}})
    write(tmp_path, "ratings.json", {"source": "OMDb API (omdbapi.com), TMDB (themoviedb.org)",
                                     "films": {"a": {"imdbId": "tt1", "imdb": 7.4, "rt": 90}}})
    (tmp_path / "data" / "days").mkdir()
    (tmp_path / "data" / "days" / "2026-12-01.json").write_text("{}")          # a day that is gone
    (tmp_path / "data" / "days" / "notes.txt").write_text("kept")

    build_web_data.build(tmp_path, log=lambda *a: None)

    meta = json.loads((tmp_path / "data" / "films.json").read_text())
    assert meta["schemaVersion"] == 3 and meta["days"] == ["2026-12-21", "2026-12-22"]
    assert meta["covered"] == ["empty", "kino", "lab"] and meta["formats"] == ["3D", "70mm", "IMAX"]
    assert meta["specials"] == ["voorpremiere", "qa"]   # labels apart from screen formats, in the site's order
    assert "TMDB" in meta["ratingsSource"]
    assert set(meta["films"]) == {"a", "b"}
    a, b = meta["films"]["a"], meta["films"]["b"]
    assert a == {"title": "A", "runtime": 100, "synopsis": "S", "poster": "0123456789abcdef",
                 "ratings": {"imdb": 7.4, "rt": 90}, "language": "OV", "on": [0]}   # no source URLs, no IMDb id
    assert b == {"title": "B", "isKids": True, "language": "NL", "on": [1]}       # bad poster path dropped
    assert meta["cinemaDays"] == {"kino": [0, 1], "lab": [1]}

    d1 = json.loads((tmp_path / "data" / "days" / "2026-12-21.json").read_text())
    assert d1["day"] == "2026-12-21" and d1["urlPrefix"] == {"kino": "https://tickets.example/kino/12"}
    assert d1["shows"] == {"kino": [["a", "18:00", "OV", "0"], ["a", "20:30", "OV", "3", "70mm"]]}
    d2 = json.loads((tmp_path / "data" / "days" / "2026-12-22.json").read_text())
    assert d2["urlPrefix"] == {}                                             # one link: nothing to share
    assert d2["shows"] == {"kino": [["b", "10:00", "NL"]],
                           "lab": [["b", "11:00", "", "https://lab.example/", "IMAX,3D"], ["b", "14:00", "", None, "qa,voorpremiere"]]}
    assert not (tmp_path / "data" / "days" / "2026-12-01.json").exists()
    assert (tmp_path / "data" / "days" / "notes.txt").exists()


def test_no_ticket_link_but_flags_keeps_its_place(tmp_path):
    rows = [["a", "kino", "2026-12-21T20:30", "", "", "IMAX"],
            ["a", "kino", "2026-12-21T22:00", "", "https://t.example/1", ""],
            ["a", "kino", "2026-12-21T23:00", "", "https://t.example/2", ""]]
    write(tmp_path, "schedule.json", {"films": {"a": {"title": "A"}}, "screenings": rows})
    build_web_data.build(tmp_path, log=lambda *a: None)
    day = json.loads((tmp_path / "data" / "days" / "2026-12-21.json").read_text())
    assert day["shows"]["kino"] == [["a", "20:30", "", None, "IMAX"], ["a", "22:00", "", "1"], ["a", "23:00", "", "2"]]
    assert json.loads((tmp_path / "data" / "films.json").read_text())["films"]["a"]["language"] == "OV"


def test_language_over_the_week():
    assert build_web_data.language({"NL"}) == "NL"
    assert build_web_data.language({"NL", "OV"}) == "MIX"
    assert build_web_data.language({""}) == "OV"
    assert build_web_data.language({"", "AL"}) == "AL"
