import json
from types import SimpleNamespace as NS

from scraper import duplicates as d
from scraper import health, run

LONG = "le-fabuleux-destin-d-amelie-poulain"
FILMS = {"amelie": {"title": "Amélie"},
         LONG: {"title": "Le fabuleux destin d'Amélie Poulain", "year": 2001, "runtime": 122},
         "carol": {"title": "Carol", "year": 2015, "runtime": 118},
         "the-muppet-christmas-carol": {"title": "The Muppet Christmas Carol", "year": 1992, "runtime": 86}}
SCHEDULE = {"films": FILMS, "screenings": [["amelie", "x", "2026-12-24T20:00"]] + [[LONG, "y", "2026-12-24T20:00"]] * 3}


class Client:
    """Answers with the given verdicts, in the order of the pairs."""
    def __init__(self, *verdicts, stop="end_turn", extra=()):
        self.calls, self.verdicts, self.stop, self.extra = [], verdicts, stop, list(extra)
        self.messages = NS(create=self.create)

    def create(self, **kw):
        self.calls.append(kw)
        answers = [{"pair": i, "verdict": v, "reason": "Because @someone [said](http://x) so."} for i, v in enumerate(self.verdicts)]
        return NS(stop_reason=self.stop, usage=NS(input_tokens=2000, output_tokens=1000),
                  content=[NS(type="thinking"), NS(type="text", text=json.dumps({"answers": answers + self.extra}))])


def status():
    return {"possibleDuplicateFilms": run.possible_duplicates(FILMS)}


def empty(tmp_path):
    return d.load(tmp_path / "none.json")


def test_a_title_inside_a_longer_one_is_a_possible_duplicate():
    pairs = {d.key(p[0], p[2]) for p in run.possible_duplicates(FILMS)}
    assert pairs == {f"amelie|{LONG}", "carol|the-muppet-christmas-carol"}
    # two different IMDb numbers settle it
    left = run.possible_duplicates(FILMS, imdb_ids={"carol": "tt1", "the-muppet-christmas-carol": "tt2"})
    assert [d.key(p[0], p[2]) for p in left] == [f"amelie|{LONG}"]


def test_judged_pairs_are_merged_or_silenced_and_not_asked_again(tmp_path):
    m, client = empty(tmp_path), Client("same", "different")
    assert d.judge(client, SCHEDULE, status(), {}, m, "2026-12-24") == 2
    assert m["pairs"][f"amelie|{LONG}"]["merge"] == ["amelie", LONG]   # the one with fewer showings joins
    assert m["usage"] == [{"date": "2026-12-24", "pairs": 2, "in": 2000, "out": 1000, "usd": 0.0007}]
    assert d.open_pairs(status(), m) == []
    d.judge(client, SCHEDULE, status(), {}, m, "2026-12-25")
    assert len(client.calls) == 1
    # and the next scan uses them
    d.save(m, tmp_path / "m.json")
    (tmp_path / "a.json").write_text("{}")
    rules = run.load_film_rules(tmp_path / "a.json", tmp_path / "m.json")
    assert rules["merge"] == {"amelie": LONG}
    assert run.possible_duplicates({k: FILMS[k] for k in ("carol", "the-muppet-christmas-carol")}, rules) == []


def test_what_a_person_wrote_wins(tmp_path):
    m = empty(tmp_path)
    d.judge(Client("same", "different"), SCHEDULE, status(), {}, m, "2026-12-24")
    d.save(m, tmp_path / "m.json")
    (tmp_path / "a.json").write_text(json.dumps({"different": [[LONG, "amelie"]], "merge": {"carol": "the-muppet-christmas-carol"}}))
    rules = run.load_film_rules(tmp_path / "a.json", tmp_path / "m.json")
    assert rules["merge"] == {"carol": "the-muppet-christmas-carol"}
    assert rules["different"] == [[LONG, "amelie"]]


def test_same_is_not_believed_against_the_facts(tmp_path):
    m = empty(tmp_path)
    d.judge(Client("same", "same"), SCHEDULE, status(), {}, m, "2026-12-24")
    p = m["pairs"]["carol|the-muppet-christmas-carol"]
    assert p["verdict"] == "unsure" and "merge" not in p and "years differ" in p["reason"]
    assert [x[0] for x in d.open_pairs(status(), m)] == ["carol"]
    assert "years differ" in health.duplicates_body(d.open_pairs(status(), m))
    assert d.contradiction({"runtime": 90}, {"runtime": 120}) and d.contradiction({}, {}, "tt1", "tt2")
    assert not d.contradiction({"year": 2025, "runtime": 100}, {"year": 2026, "runtime": 104})
    # a second film with the same title has the id "rose-2": a rule on its title would catch the first
    assert d.merge_rule("rose-2", {"title": "Rose"}, "rose-the-film", {"title": "Rose: the film"}, {}) is None


def test_useless_answers_change_nothing(tmp_path):
    for client in (Client("same", "same", stop="max_tokens"), Client("maybe", "yes"),
                   Client("same", "same", extra=[{"pair": 0, "verdict": "different", "reason": ""},
                                                 {"pair": 1, "verdict": "different", "reason": ""},
                                                 {"pair": 7, "verdict": "same", "reason": ""}])):
        m = empty(tmp_path)
        assert d.judge(client, SCHEDULE, status(), {}, m, "2026-12-24") == 0
        assert m["pairs"] == {} and len(m["usage"]) == 1
        assert [x[4] for x in d.open_pairs(status(), m)] == ["Not judged yet."] * 2


def test_reasons_are_plain_text():
    assert d.plain("See @bob [this](http://x) | <b>`code`</b>\n# now") == "See bob this (http: x) b code b now"


def test_answers_are_forgotten_a_month_after_the_films(tmp_path):
    m = empty(tmp_path)
    d.judge(Client("same", "different"), SCHEDULE, status(), {}, m, "2026-12-01")
    merged = {LONG: {"title": "x", "aliases": ["amelie"]}}   # merged films still count as playing
    assert not d.forget_old(m, merged, "2026-12-05")
    assert d.forget_old(m, merged, "2026-12-20") and len(m["pairs"]) == 2
    assert d.forget_old(m, merged, "2027-01-10") and list(m["pairs"]) == [f"amelie|{LONG}"]


def test_cost_report():
    m = {"usage": [{"date": "2026-12-24", "pairs": 10, "in": 3000, "out": 1000, "usd": 0.0008},
                   {"date": "2026-12-26", "pairs": 2, "in": 1000, "out": 200, "usd": 0.0002}]}
    text = d.cost_report(m, "2027-01-02")   # ten days
    assert "12 pairs judged in 2 requests" in text and "$0.0007 a week" in text and "$0.04 a year" in text
    assert d.cost_report({"usage": []}, "2027-01-02") == "Nothing spent yet."
