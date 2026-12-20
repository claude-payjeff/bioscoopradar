import json
from datetime import date

from tools import fetch_ratings


class FakeResponse:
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
    }
    TITLES = {
        "tt0060827": {"Response": "True", "imdbRating": "8.1", "Metascore": "86",
                      "Ratings": [{"Source": "Rotten Tomatoes", "Value": "91%"}]},
        "tt0120663": {"Response": "True", "imdbRating": "7.5", "Metascore": "68", "Ratings": []},
    }

    def __init__(self):
        self.calls = []

    def get(self, url, params, timeout):
        self.calls.append({k: v for k, v in params.items() if k != "apikey"})
        if "s" in params:
            found = self.SEARCH.get(params["s"])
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
    })
    http = FakeOmdb()
    out = fetch_ratings.run(root, key="k", http=http, today=date(2026, 12, 20), log=lambda *a: None)
    assert out["films"] == {
        "persona": {"imdbId": "tt0060827", "imdb": 8.1, "metacritic": 86, "rt": 91},
        "big-classic": {"imdbId": "tt0120663", "imdb": 7.5, "metacritic": 68},
    }
    assert not any(c.get("s") == "Sneak Preview" for c in http.calls)
    assert json.loads((root / "data" / "ratings.json").read_text()) == out

    # Next night nothing is asked again; a week later only the miss is retried.
    http2 = FakeOmdb()
    fetch_ratings.run(root, key="k", http=http2, today=date(2026, 12, 21), log=lambda *a: None)
    assert http2.calls == []
    http3 = FakeOmdb()
    fetch_ratings.run(root, key="k", http=http3, today=date(2026, 12, 27), log=lambda *a: None)
    assert http3.calls == [{"s": "Mouse", "type": "movie"}]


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
