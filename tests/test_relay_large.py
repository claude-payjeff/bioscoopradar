"""Large answers go through the home board a few at a time (it once got stuck on 25 at once)."""
from scraper.adapters import pathe
from scraper.fetchers import LARGE_AT_ONCE, RelayFetcher, Reply


def make(monkeypatch, answer):
    fetcher, batches = RelayFetcher("https://x/api", "https://mailbox", "k"), []

    def get_many(paths):
        batches.append(list(paths))
        return {p: answer(p, len(batches)) for p in paths}
    monkeypatch.setattr(fetcher, "get_many", get_many)
    return fetcher, batches


def test_every_programme_is_asked_for_once_in_small_portions(monkeypatch):
    fetcher, batches = make(monkeypatch, lambda p, n: Reply(200, p.encode()))
    paths = [f"/cinema/{i}/shows" for i in range(31)]
    got = fetcher.get_large(paths)
    assert [len(b) for b in batches] == [5, 5, 5, 5, 5, 5, 1] and LARGE_AT_ONCE == 5
    assert sum(batches, []) == paths and all(got[p].body == p.encode() for p in paths)


def test_a_quiet_board_ends_the_wait(monkeypatch):
    fetcher, batches = make(monkeypatch, lambda p, n: Reply(200, b"{}") if n == 1 else Reply(error="offline"))
    got = fetcher.get_large([f"/{i}" for i in range(20)])
    assert len(batches) == 2 and len(got) == 20
    assert [r.status for r in got.values()].count(200) == 5 and got["/19"].error == "offline"


def test_the_pathe_scan_asks_for_programmes_that_way():
    asked = []

    class Fake:
        via, count = "relay", 0

        def get_many(self, paths):
            if paths and "/shows" in paths[0] and paths[0].startswith("/cinema/"):
                raise AssertionError("programmes must go through get_large")
            return {p: Reply(200, b'[{"slug": "pathe-x", "name": "Pathe X"}]' if p == "/cinemas" else b"{}") for p in paths}

        def get_large(self, paths):
            asked.extend(paths)
            return {p: Reply(200, b"{}") for p in paths}
    pathe.fetch(Fake())
    assert asked and all(p.endswith("/shows") for p in asked)
