from scraper.relaystatus import describe


def test_describe():
    assert describe(None, 100) == "The mailbox has never heard from the board."
    # 2026-12-22 07:10 UTC is 08:10 in Amsterdam (winter); asked at 09:25 UTC.
    seen = 1797923400
    out = describe(seen, seen + 75 * 60)
    assert "2026-12-22 07:10 UTC (08:10 Dutch time), 1 h 15 min ago." in out and "awake now" not in out
    assert describe(seen, seen + 30).endswith("It is awake now.")


def test_mailbox_call_waits_out_a_429(monkeypatch):
    import requests
    from scraper import fetchers

    class Answer:
        def __init__(self, code):
            self.status_code, self.text, self.headers = code, "", {"Retry-After": "0"}

    answers = [Answer(429), Answer(200)]

    class Session(requests.Session):
        def request(self, *a, **kw):
            return answers.pop(0)

    monkeypatch.setattr(fetchers.time, "sleep", lambda s: None)
    relay = fetchers.RelayFetcher("https://example.org", "https://mailbox.example/", "k" * 24, session=Session())
    assert relay._call("GET", "status").status_code == 200 and not answers
