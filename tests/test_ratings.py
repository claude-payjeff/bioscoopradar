import json
from datetime import date

from tools import fetch_ratings


class FakeResponse:
    status_code = 200

    def __init__(self, data):
        self.data = data

    def json(self):
        return self.data


class FakeOmdb:
    """Answers like OMDb for a few titles; records every request."""
    SEARCH = {
        "Persona": [{"Title": "Persona", "Year": "2018", "imdbID": "tt9000001"},
                    {"Title": "Persona", "Year": "1966", "imdbID": "tt0060827"}],
        "Mouse": [{"Title": "Mighty Mouse", "Year": "2026", "imdbID": "tt9000002"}],
        "Eyes Wide Shut": [{"Title": "Eyes Wide Shut", "Year": "1999", "imdbID": "tt0120663"}],
        # A common title: the 2026 film is not among the first ten results, only with y=2026.
        "The Debut": [{"Title": "The Debut", "Year": str(1990 + i), "imdbID": f"tt80000{i:02}"} for i in range(10)],
        ("The Debut", 2026): [{"Title": "The Debut", "Year": "2026", "imdbID": "tt0000026"}],
    }
    TITLES = {
        "tt0060827": {"Response": "True", "imdbRating": "8.1", "Metascore": "86",
                      "Ratings": [{"Source": "Rotten Tomatoes", "Value": "91%"}]},
        "tt0120663": {"Response": "True", "imdbRating": "7.5", "Metascore": "68", "Ratings": []},
        "tt0000026": {"Response": "True", "imdbRating": "7.0", "Metascore": "72", "Ratings": []},
        "tt0211915": {"Response": "True", "imdbRating": "8.3", "Metascore": "69",
                      "Ratings": [{"Source": "Rotten Tomatoes", "Value": "89%"}]},
    }
    # TMDB knows original and Dutch titles; OMDb only the English one ("Amélie").
    TMDB_SEARCH = {
        "Le fabuleux destin d'Amélie Poulain": [
            {"id": 194, "title": "Amélie", "original_title": "Le Fabuleux Destin d'Amélie Poulain", "release_date": "2001-04-25"}],
        "Violette": [{"id": 77, "title": "Violette", "original_title": "Violette", "release_date": "2013-11-06"}],
    }
    TMDB_IDS = {194: "tt0211915", 77: "tt2401097"}

    def __init__(self):
        self.calls, self.tmdb_calls = [], []

    def get(self, url, params, timeout, headers=None):
        if "themoviedb" in url:
            self.tmdb_calls.append((url, headers))
            if url.endswith("/search/movie"):
                return FakeResponse({"results": self.TMDB_SEARCH.get(params["query"], [])})
            return FakeResponse({"imdb_id": self.TMDB_IDS.get(int(url.split("/")[-2]))})
        self.calls.append({k: v for k, v in params.items() if k != "apikey"})
        if "s" in params:
            found = self.SEARCH.get((params["s"], params["y"]) if "y" in params else params["s"])
            return FakeResponse({"Response": "True", "Search": found} if found else {"Response": "False", "Error": "Movie not found!"})
        return FakeResponse(self.TITLES.get(params["i"], {"Response": "False"}))


def site(tmp_path, films):
    (tmp_path / "data").mkdir()
    rows = [[fid, "x", "2026-12-21T20:00", "", "", ""] for fid in films]
    (tmp_path / "data" / "schedule.json").write_text(json.dumps({"films": films, "screenings": rows}))
    return tmp_path


def test_matches_only_same_title_and_year(tmp_path, monkeypatch):
    monkeypatch.setattr(fetch_ratings, "PAUSE", 0)
    root = site(tmp_path, {
        "persona": {"title": "Persona", "year": 1966},                  # the 1966 film, not the 2018 one
        "mouse": {"title": "Mouse", "year": 2026},                      # only "Mighty Mouse": no match
        "big-classic": {"title": "Big Classic: Eyes Wide Shut", "year": 1999},
        "no-year": {"title": "Sneak Preview"},                         # no year: never looked up
        "the-debut": {"title": "The Debut", "year": 2026},             # found only by searching its year
    })
    http = FakeOmdb()
    out = fetch_ratings.run(root, key="k", http=http, today=date(2026, 12, 20), log=lambda *a: None)
    assert out["films"] == {
        "persona": {"imdbId": "tt0060827", "imdb": 8.1, "metacritic": 86, "rt": 91},
        "big-classic": {"imdbId": "tt0120663", "imdb": 7.5, "metacritic": 68},
        "the-debut": {"imdbId": "tt0000026", "imdb": 7.0, "metacritic": 72},
    }
    assert not any(c.get("s") == "Sneak Preview" for c in http.calls)
    assert json.loads((root / "data" / "ratings.json").read_text()) == out

    # Next night nothing is asked again; a week later only the miss is retried.
    http2 = FakeOmdb()
    fetch_ratings.run(root, key="k", http=http2, today=date(2026, 12, 21), log=lambda *a: None)
    assert http2.calls == []
    http3 = FakeOmdb()
    fetch_ratings.run(root, key="k", http=http3, today=date(2026, 12, 27), log=lambda *a: None)
    assert http3.calls == [{"s": "Mouse", "type": "movie", "y": 2026}, {"s": "Mouse", "type": "movie"},
                           {"s": "Mouse", "type": "movie", "y": 2025}]


def test_misses_of_the_older_search_are_retried_at_once(tmp_path, monkeypatch):
    monkeypatch.setattr(fetch_ratings, "PAUSE", 0)
    root = site(tmp_path, {"the-debut": {"title": "The Debut", "year": 2026}})
    (root / "data" / "ratings.json").write_text(json.dumps(
        {"lookups": {"debut|2026": {"match": None, "checked": "2026-12-20"}}}))
    out = fetch_ratings.run(root, key="k", http=FakeOmdb(), today=date(2026, 12, 21), log=lambda *a: None)
    assert out["films"]["the-debut"]["metacritic"] == 72


def test_no_key_does_nothing(tmp_path):
    root = site(tmp_path, {"persona": {"title": "Persona", "year": 1966}})
    assert fetch_ratings.run(root, key="", log=lambda *a: None) is None
    assert not (root / "data" / "ratings.json").exists()


def test_failed_request_never_prints_the_key(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(fetch_ratings, "PAUSE", 0)

    class Broken:
        def get(self, url, params, timeout):
            raise ConnectionError(f"failed: {url}?apikey={params['apikey']}")

    root = site(tmp_path, {"persona": {"title": "Persona", "year": 1966}})
    fetch_ratings.run(root, key="SECRET123", http=Broken(), today=date(2026, 12, 20))
    assert "SECRET123" not in capsys.readouterr().out


def test_tmdb_finds_films_omdb_knows_only_by_their_english_title(tmp_path, monkeypatch):
    monkeypatch.setattr(fetch_ratings, "PAUSE", 0)
    root = site(tmp_path, {
        "amelie": {"title": "Le fabuleux destin d'Amélie Poulain", "year": 2001},
        "violette": {"title": "Violette", "year": 2026},     # TMDB's Violette is from 2013: not this film
    })
    http = FakeOmdb()
    out = fetch_ratings.run(root, key="k", tmdb_key="eyJtoken", http=http, today=date(2026, 12, 20), log=lambda *a: None)
    assert out["films"] == {"amelie": {"imdbId": "tt0211915", "imdb": 8.3, "metacritic": 69, "rt": 89}}
    assert "TMDB" in out["source"]
    assert http.tmdb_calls[0][1] == {"Authorization": "Bearer eyJtoken"}   # a read token goes in a header


def test_misses_are_retried_once_tmdb_is_added(tmp_path, monkeypatch):
    monkeypatch.setattr(fetch_ratings, "PAUSE", 0)
    root = site(tmp_path, {"amelie": {"title": "Le fabuleux destin d'Amélie Poulain", "year": 2001}})
    fetch_ratings.run(root, key="k", http=FakeOmdb(), today=date(2026, 12, 20), log=lambda *a: None)
    out = fetch_ratings.run(root, key="k", tmdb_key="v3key", http=FakeOmdb(), today=date(2026, 12, 21), log=lambda *a: None)
    assert out["films"]["amelie"]["metacritic"] == 69
    # Without TMDB the next night, the match and its credit stay.
    out = fetch_ratings.run(root, key="k", tmdb_key="", http=FakeOmdb(), today=date(2026, 12, 22), log=lambda *a: None)
    assert "amelie" in out["films"] and "TMDB" in out["source"]
