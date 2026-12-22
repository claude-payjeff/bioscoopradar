import json
from datetime import date, timedelta

from tools import fetch_languages


class Reply:
    status_code = 200

    def __init__(self, data):
        self.data = data

    def json(self):
        return self.data


class FakeTmdb:
    def __init__(self):
        self.asked = []

    def get(self, url, params=None, headers=None, timeout=None):
        path = url.split("/3", 1)[1]
        self.asked.append(path)
        if path == "/find/tt1":
            return Reply({"movie_results": [{"id": 1, "original_language": "en"}]})
        if path == "/search/movie" and params["query"] == "Skeer":
            return Reply({"results": [{"id": 2, "title": "Skeer", "original_title": "Skeer", "original_language": "nl",
                                       "release_date": "2026-11-05"},
                                      {"id": 3, "title": "Skeer 2", "original_title": "Skeer 2", "original_language": "de",
                                       "release_date": "2026-11-05"}]})
        return Reply({"results": []})


def test_each_film_is_looked_up_once_and_misses_again_later(tmp_path):
    (tmp_path / "data").mkdir()
    films = {"dune": {"title": "Dune", "year": 2026}, "skeer": {"title": "Skeer", "year": 2026},
             "onbekend": {"title": "Onbekend", "year": 2026}, "zonder-jaar": {"title": "Zonder jaar"}}
    (tmp_path / "data" / "schedule.json").write_text(json.dumps(
        {"films": films, "screenings": [[f, "kino", "2026-12-22T20:00"] for f in films]}))
    (tmp_path / "data" / "ratings.json").write_text(json.dumps({"lookups": {"dune|2026": {"match": {"imdbId": "tt1"}}}}))
    http, day = FakeTmdb(), date(2026, 12, 22)

    def run(today):
        http.asked.clear()
        return fetch_languages.run(tmp_path, tmdb_key="k", http=http, today=today, log=lambda *a: None)["films"]

    assert run(day) == {"dune": "en", "skeer": "nl"}
    assert http.asked == ["/find/tt1", "/search/movie", "/search/movie"]
    assert run(day + timedelta(days=1)) == {"dune": "en", "skeer": "nl"} and http.asked == []
    assert run(day + timedelta(days=7)) == {"dune": "en", "skeer": "nl"} and http.asked == ["/search/movie"]


def test_without_a_key_nothing_happens(tmp_path):
    assert fetch_languages.run(tmp_path, tmdb_key="", log=lambda *a: None) is None
