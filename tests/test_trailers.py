import json
from datetime import date

from tools import fetch_trailers


class FakeResponse:
    status_code = 200

    def __init__(self, data):
        self.data = data

    def json(self):
        return self.data


class FakeTmdb:
    """Answers like TMDB for a few films; records every request path."""
    def __init__(self):
        self.paths = []

    def get(self, url, params=None, headers=None, timeout=None):
        path = url.split("/3", 1)[1]
        self.paths.append(path)
        if path == "/find/tt0055254":
            return FakeResponse({"movie_results": [{"id": 12230}]})
        if path == "/search/movie" and params["query"] == "Violette":
            return FakeResponse({"results": [{"id": 77, "title": "Violette", "original_title": "Violette",
                                              "release_date": "2013-11-06"}]})
        if path == "/search/movie":
            return FakeResponse({"results": []})
        if path == "/movie/12230/videos":
            return FakeResponse({"results": [
                {"site": "YouTube", "type": "Teaser", "official": True, "iso_639_1": "nl", "key": "teaserNL000"},
                {"site": "YouTube", "type": "Trailer", "official": True, "iso_639_1": "en", "key": "trailerEN00",
                 "published_at": "2020-01-01"},
                {"site": "YouTube", "type": "Trailer", "official": True, "iso_639_1": "nl", "key": "trailerNLol",
                 "published_at": "2019-01-01"},
                {"site": "YouTube", "type": "Trailer", "official": True, "iso_639_1": "nl", "key": "trailerNLnw",
                 "published_at": "2021-01-01"},
                {"site": "Vimeo", "type": "Trailer", "official": True, "iso_639_1": "nl", "key": "123"}]})
        if path == "/movie/77/videos":
            return FakeResponse({"results": [{"site": "YouTube", "type": "Featurette", "key": "featurette1"}]})
        return FakeResponse({})


def setup(tmp_path, films, screenings, ratings=None):
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "schedule.json").write_text(json.dumps({"films": films, "screenings": screenings}))
    if ratings:
        (tmp_path / "data" / "ratings.json").write_text(json.dumps(ratings))


def test_cinema_trailer_first_then_tmdb_by_imdb_number_then_by_title(tmp_path):
    films = {"dalmatiers": {"title": "101 Dalmatiërs", "year": 1961},
             "dune": {"title": "Dune: Part Three", "year": 2026, "trailer": "p0g6HUPnToo"},
             "violette": {"title": "Violette", "year": 2013},
             "nameless": {"title": "Filmquiz"},
             "gone": {"title": "Old", "year": 2000}}
    rows = [[f, "c", "2026-12-22T20:00"] for f in ("dalmatiers", "dune", "violette", "nameless")]
    ratings = {"lookups": {"101dalmatiers|1961": {"match": {"imdbId": "tt0055254"}}}}
    setup(tmp_path, films, rows, ratings)
    http = FakeTmdb()
    out = fetch_trailers.run(tmp_path, tmdb_key="k", http=http, today=date(2026, 12, 21), log=lambda *_: None)
    assert out["films"] == {"dalmatiers": "trailerNLnw", "dune": "p0g6HUPnToo"}
    assert out["lookups"]["violette|2013"] == {"youtube": None, "checked": "2026-12-21"}
    assert "/search/movie" not in [p for p in http.paths[:2]]   # the IMDb number was used, not a title search
    assert not any("Filmquiz" in json.dumps(p) for p in http.paths)

    # The next night nothing is looked up again; a week later the miss is retried.
    http = FakeTmdb()
    fetch_trailers.run(tmp_path, tmdb_key="k", http=http, today=date(2026, 12, 22), log=lambda *_: None)
    assert http.paths == []
    http = FakeTmdb()
    fetch_trailers.run(tmp_path, tmdb_key="k", http=http, today=date(2026, 12, 28), log=lambda *_: None)
    assert http.paths == ["/search/movie", "/movie/77/videos"]


def test_without_a_key_only_the_cinemas_trailers(tmp_path):
    setup(tmp_path, {"dune": {"title": "Dune", "year": 2026, "trailer": "p0g6HUPnToo"},
                     "x": {"title": "X", "year": 2026, "trailer": "javascript:alert(1)"}},
          [["dune", "c", "2026-12-22T20:00"], ["x", "c", "2026-12-22T20:00"]])
    out = fetch_trailers.run(tmp_path, tmdb_key="", today=date(2026, 12, 21), log=lambda *_: None)
    assert out["films"] == {"dune": "p0g6HUPnToo"}
