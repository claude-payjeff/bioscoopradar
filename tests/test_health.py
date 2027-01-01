import json
from datetime import date

from scraper import health, repair
from scraper.common import BOT_CHECK


def status(**sites):
    return {"sources": {"indie": {"sites": {cid: {"module": f"scraper/adapters/indie/{cid}.py", **d}
                                            for cid, d in sites.items()}}}}


def run_days(days):
    """days: list of (date, {cid: detail}); returns the health after the last day."""
    h = {}
    for day, sites in days:
        h = health.update(status(**sites), h, day)
    return h


def test_error_kinds():
    assert health.classify_error("RuntimeError: HTTP 403 Forbidden") == "blocked"
    assert health.classify_error("HTTPError: 429 Client Error: Too Many Requests") == "blocked"
    assert health.classify_error("ReadTimeout: HTTPSConnectionPool(host='x'): Read timed out.") == "down"
    assert health.classify_error("HTTPError: 503 Server Error") == "down"
    assert health.classify_error("ValueError: no __NEXT_DATA__ on the film page") == "changed"
    assert health.classify_error("HTTPError: 404 Client Error: Not Found") == "changed"
    assert health.classify_error("KeyError: 'events'") == "changed"


def test_parser_error_is_reported_at_once():
    good = {"parsed": 12, "error": ""}
    h = run_days([("2026-12-01", {"a": good}), ("2026-12-02", {"a": good}),
                  ("2026-12-03", {"a": {"parsed": 0, "error": "ValueError: no __NEXT_DATA__"}})])
    assert [(p["site"], p["kind"]) for p in h["problems"]] == [("a", "changed")]
    assert h["sites"]["a"]["lastOk"] == "2026-12-02"


def test_empty_site_needs_a_second_day_and_a_usual_count():
    good, empty = {"parsed": 10, "error": ""}, {"parsed": 0, "error": ""}
    days = [(f"2026-12-0{i}", {"a": good}) for i in range(1, 5)]
    h = run_days(days + [("2026-12-05", {"a": empty})])
    assert h["problems"] == [] and h["sites"]["a"]["problemSince"] == "2026-12-05"
    h = health.update(status(a=empty), h, "2026-12-06")
    assert [(p["site"], p["kind"], p["since"]) for p in h["problems"]] == [("a", "changed", "2026-12-05")]
    # A good night clears it.
    h = health.update(status(a=good), h, "2026-12-07")
    assert h["problems"] == [] and h["sites"]["a"]["problemSince"] is None


def test_quiet_site_is_never_flagged():
    counts = [0, 1, 0, 2, 0, 0, 1, 0]
    h = run_days([(f"2026-12-{i + 1:02d}", {"veur": {"parsed": n, "error": ""}}) for i, n in enumerate(counts)])
    assert h["problems"] == []


def test_blocked_and_down_wait_a_day():
    good = {"parsed": 10, "error": ""}
    blocked = {"parsed": 0, "error": "RuntimeError: HTTP 403 (1011 bytes)"}
    h = run_days([("2026-12-01", {"a": good}), ("2026-12-02", {"a": blocked})])
    assert h["problems"] == []
    h = health.update(status(a=blocked), h, "2026-12-03")
    assert [(p["site"], p["kind"]) for p in h["problems"]] == [("a", "blocked")]


def test_same_day_runs_replace_each_other():
    h = run_days([("2026-12-01", {"a": {"parsed": 3, "error": ""}}), ("2026-12-01", {"a": {"parsed": 5, "error": ""}})])
    assert h["sites"]["a"]["history"] == [{"date": "2026-12-01", "parsed": 5, "error": ""}]


def test_repair_code_rules():
    ok = "from __future__ import annotations\nimport re\nfrom datetime import date\nfrom .base import Show, text\n"
    assert repair.check_module(ok) == []
    bad = "import os\nimport subprocess\nx = getattr(object, 'y')\ny = ().__class__.__bases__\nopen('f')\n"
    assert repair.check_module(bad) == ["imports os", "imports subprocess", "uses .__bases__", "uses .__class__",
                                        "uses getattr", "uses open"]
    assert repair.check_module("def f(:\n") and repair.check_module("def f(:\n")[0].startswith("syntax error")


def test_repair_file_rules():
    module = "scraper/adapters/indie/amphion.py"
    assert repair.check_paths([module, "tests/test_indie.py", "tests/fixtures/indie/amphion_day.html"], module) == []
    assert repair.check_paths(["scraper/adapters/indie/cameo.py", "tests/conftest.py", ".github/workflows/x.yml",
                               "tests/fixtures/indie/x.py", "tests/fixtures/indie/sub/x.html"], module) == [
        "not allowed to change scraper/adapters/indie/cameo.py", "not allowed to change tests/conftest.py",
        "not allowed to change .github/workflows/x.yml", "not allowed to change tests/fixtures/indie/x.py",
        "not allowed to change tests/fixtures/indie/sub/x.html"]


def test_repair_live_sanity():
    from scraper.adapters.indie.base import Show
    today = date(2026, 12, 20)
    good = [Show("Youri", "2026-12-22T20:00", "https://x.nl/bestel/1", "", "", ())]
    assert repair.sane(good, today) == []
    assert repair.sane([], today) == ["the live site gives no screenings"]
    bad = [Show("<b>x</b>", "2031-01-01T20:00", "javascript:x", "", "", ())]
    assert repair.sane(bad, today) == ["odd link 'javascript:x'", "odd title '<b>x</b>'", "start 2031-01-01T20:00 is far from today"]


def test_replay_serves_saved_responses(tmp_path):
    (tmp_path / "001.html").write_bytes("<p>Café</p>".encode())
    session = repair.ReplaySession.__new__(repair.ReplaySession)
    import requests
    requests.Session.__init__(session)
    prepared = session.prepare_request(requests.Request("GET", "https://x.nl/film", params={"d": "2026-12-20"}))
    entry = {"key": repair._key(prepared), "file": "001.html", "method": "GET", "url": prepared.url, "status": 200,
             "encoding": "utf-8", "headers": {"content-type": "text/html"}}
    (tmp_path / "index.json").write_text(json.dumps({"responses": [entry]}))
    replay = repair.ReplaySession(tmp_path)
    r = replay.get("https://x.nl/film", params={"d": "2026-12-20"})
    assert (r.status_code, r.text) == (200, "<p>Café</p>")
    assert replay.get("https://x.nl/other").status_code == 404


def test_bot_check_pages_are_recognised():
    aws = '<html><head><title></title><script>window.awsWafCookieDomainList = [];</script>' \
          '<script src="https://x.token.awswaf.com/x/challenge.js"></script></head><body><div id="challenge-container">'
    assert BOT_CHECK.search(aws)
    assert BOT_CHECK.search("<title>Just a moment...</title>")
    assert not BOT_CHECK.search("<title>Film | Melkweg Amsterdam</title><h1>Your Name (2016)</h1>")


def test_bot_check_pages_are_blocked_not_changed():
    from scraper.common import looks_like_bot_check
    waf = '<html><head><script src="https://abc.token.awswaf.com/abc/challenge.js"></script></head></html>'
    assert looks_like_bot_check(202, waf)
    assert looks_like_bot_check(403, "")
    assert not looks_like_bot_check(200, "<html>" + "x" * 40_000 + "captcha in a contact form</html>")
    assert not looks_like_bot_check(200, "<html><body>De film begint om 20:00</body></html>")
    # The small-venue runner puts this in front of the error when a response looked like a bot check.
    error = "bot check: the site answered with a challenge page; ValueError: no __NEXT_DATA__ on the film page"
    assert health.classify_error(error) == "blocked"


def chain(day_counts, carried=(), **extra):
    """A status with one non-indie source whose cinemas read the given number of showings."""
    return {"sources": {"jsonld": {"cinemas": sum(1 for n in day_counts.values() if n), "perCinema": day_counts,
                                   "carriedCinemas": list(carried)}, **extra}}


def chain_days(days):
    h = {}
    for i, counts in enumerate(days):
        health.update(chain(counts), h, f"2027-01-{i + 1:02d}")
    return h


def test_a_chain_cinema_that_goes_empty_is_reported_at_once():
    h = chain_days([{"a": 100, "b": 50}] * 3 + [{"b": 50}])
    assert [(p["site"], p["kind"]) for p in h["problems"]] == [("a", "empty")]
    assert "no showings tonight (usually about 100)" in h["problems"][0]["detail"]
    assert h["cinemas"]["a"]["problemSince"] == "2027-01-04"
    h = chain_days([{"a": 100, "b": 50}] * 3 + [{"a": 20, "b": 50}])
    assert "only 20 showings" in h["problems"][0]["detail"]
    h = chain_days([{"a": 100, "b": 50}] * 3 + [{"a": 30, "b": 50}])   # fewer, but not a quarter
    assert h["problems"] == []


def test_a_chain_cinema_is_fine_again_when_it_comes_back():
    h = chain_days([{"a": 100}] * 3 + [{"a": 0, "b": 5}, {"a": 90, "b": 5}])
    assert h["problems"] == [] and h["cinemas"]["a"]["problemSince"] is None and h["cinemas"]["a"]["lastOk"] == "2027-01-05"


def test_small_new_carried_or_moved_cinemas_are_not_reported():
    assert chain_days([{"q": 5}] * 3 + [{"q": 0, "a": 1}])["problems"] == []        # quiet by nature
    assert chain_days([{"a": 100}, {"b": 1}])["problems"] == []                      # no usual count yet
    h = chain_days([{"a": 100, "b": 1}] * 3)
    health.update(chain({"b": 1}, carried=["a"]), h, "2027-01-04")                  # got yesterday's times
    assert h["problems"] == []
    h = chain_days([{"a": 100, "b": 1}] * 3)
    moved = chain({"b": 1}, indie={"sites": {"a": {"module": "m.py", "parsed": 90, "error": ""}}})
    health.update(moved, h, "2027-01-04")                                            # now read by its own parser
    assert [p for p in h["problems"] if p["kind"] == "empty"] == []


def test_a_failed_source_is_left_to_the_red_run():
    h = chain_days([{"a": 100, "b": 100}] * 3)
    health.update(chain({}), h, "2027-01-04")
    assert h["problems"] == [] and "jsonld" not in h["sourcesRead"]


def test_many_cinemas_of_one_source_make_one_problem():
    full = {c: 50 for c in "abcdefg"}
    h = chain_days([full] * 3 + [{"a": 50, "b": 50}])
    assert [(p["site"], p["kind"]) for p in h["problems"]] == [("jsonld", "empty")]
    assert "5 cinemas" in h["problems"][0]["detail"]


def test_issue_text_for_an_empty_cinema():
    h = chain_days([{"a": 100, "b": 50}] * 3 + [{"b": 50}])
    body = health.issue_body(h["problems"][0])
    assert "**a** (empty) since 2027-01-04" in body and "Check the cinema's own programme" in body
    assert health.repairable(h["problems"][0])   # jsonld is a shared reader the repair may change
    assert not health.repairable({**h["problems"][0], "source": "pathe"})   # Pathé is left to a person


def test_repair_targets_for_shared_readers(tmp_path, monkeypatch):
    monkeypatch.setattr(repair, "HEALTH", tmp_path / "health.json")
    (tmp_path / "health.json").write_text(json.dumps({"cinemas": {"cineworld-beverwijk": {"source": "jsonld"},
                                                                  "kok-cinemaxx-lelystad": {"source": "jsonld"},
                                                                  "pathe-arena": {"source": "pathe"}}}))
    t = repair.Target("cineworld-beverwijk")
    assert (t.module, t.test, t.fixtures) == ("scraper/adapters/jsonld.py", "tests/test_jsonld.py", "tests/fixtures/jsonld/")
    assert repair.Target("jsonld").module == t.module                       # a whole-source issue
    assert repair.cinemas_of("jsonld") == ["cineworld-beverwijk", "kok-cinemaxx-lelystad"]
    assert "Edit(scraper/adapters/jsonld.py)" in t.tools() and "scraper/adapters/indie" not in t.tools()
    assert repair.check_paths(["scraper/adapters/jsonld.py", "tests/test_jsonld.py", "tests/fixtures/jsonld/x.html"],
                              t.module, t.test, t.fixtures) == []
    assert repair.check_paths(["scraper/common.py", "tests/test_indie.py"], t.module, t.test, t.fixtures) == \
        ["not allowed to change scraper/common.py", "not allowed to change tests/test_indie.py"]
    assert all(not repair.check_module((repair.ROOT / f"scraper/adapters/{s}.py").read_text()) for s in repair.REPAIRABLE)
    try:
        repair.Target("pathe-arena")                                         # not a reader the repair may change
        raise AssertionError("pathe-arena should not be a repair target")
    except SystemExit:
        pass


def test_shared_reader_is_recorded_and_replayed(tmp_path, monkeypatch):
    """A shared reader's pages are saved in one folder and read back offline."""
    from scraper.adapters import jsonld
    monkeypatch.setattr(repair, "HEALTH", tmp_path / "health.json")
    monkeypatch.setattr(repair, "WORK", tmp_path / "work")
    (tmp_path / "health.json").write_text(json.dumps({"cinemas": {"cineworld-beverwijk": {"source": "jsonld"}}}))
    monkeypatch.setattr(jsonld, "CINEMAS", {"https://www.cineworld.nl/films": "cineworld-beverwijk"})
    page = ('<script type="application/ld+json">{"@type": "ScreeningEvent", "name": "Rose", '
            f'"startDate": "{repair.today_nl().strftime("%-d-%-m-%Y")} 23:59:00", "url": "https://www.cineworld.nl/film/rose/1"}}</script>')

    class Fake(repair.RecordingSession):
        def request(self, method, url, **kw):  # no network: answer like the site would
            r = repair.requests.models.Response()
            r.status_code, r._content, r.encoding = 200, page.encode(), "utf-8"
            r.headers = repair.CaseInsensitiveDict({"content-type": "text/html"})
            r.request, r.url = repair.requests.Request(method, url).prepare(), url
            key = repair._key(self.prepare_request(repair.requests.Request(method, url)))
            name = f"{len(self.index) + 1:03d}.html"
            (self.folder / name).write_bytes(r.content)
            self.index.append({"key": key, "file": name, "method": method, "url": url, "status": 200,
                               "encoding": "utf-8", "headers": dict(r.headers)})
            return r
    monkeypatch.setattr(repair, "RecordingSession", Fake)
    repair.record("cineworld-beverwijk")
    shows = repair.parse("cineworld-beverwijk")
    assert [(s.title, s.cinema) for s in shows] == [("Rose", "cineworld-beverwijk")]


def test_repair_verdict_and_when_to_stop_escalating(monkeypatch):
    closed = "The page says: closed for renovation until 15 January.\nVERDICT: NO PROGRAMME"
    assert repair.verdict(closed) == "NO PROGRAMME"
    assert repair.verdict("Fixed the date format.\n**VERDICT: repaired**") == "REPAIRED"
    assert repair.verdict("I looked around.") == ""
    # the last verdict counts (a page could contain the words; the model's own line comes last)
    assert repair.verdict("VERDICT: NO PROGRAMME\n...\nVERDICT: UNSURE") == "UNSURE"
    monkeypatch.setattr(repair, "changed_files", lambda: [".repair/x/001.html"])
    assert repair.stop_escalating(closed)
    assert not repair.stop_escalating("Could not find it.\nVERDICT: UNSURE")
    # it says "no programme" but edited the parser anyway: let the next model try
    monkeypatch.setattr(repair, "changed_files", lambda: ["scraper/adapters/jsonld.py"])
    assert not repair.stop_escalating(closed)


def test_repair_prompt_asks_for_a_verdict():
    import inspect
    text = inspect.getsource(repair.prompt)
    assert "VERDICT: REPAIRED" in text and "VERDICT: NO PROGRAMME" in text and "VERDICT: UNSURE" in text
