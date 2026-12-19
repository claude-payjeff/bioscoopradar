"""Kinepolis: the programme API's shape (made-up fixture, see its _note) and cinema code matching."""
import json
from pathlib import Path

from scraper.adapters import kinepolis
from scraper.common import SourceResult
from scraper.fetchers import Reply

FIX = Path(__file__).parent / "fixtures" / "kinepolis_programmation.json"
REGISTRY = json.loads((Path(__file__).parent.parent / "data" / "cinemas.json").read_text())["cinemas"]
WEEK = {f"2026-12-{d}" for d in range(19, 27)}


def parsed():
    result = SourceResult("kinepolis")
    kinepolis.parse(json.loads(FIX.read_text()), REGISTRY, WEEK, result)
    return result


def test_codes_map_to_registry_cinemas_or_are_reported():
    cinemas = kinepolis.kinepolis_cinemas(REGISTRY)
    assert kinepolis.match_code("DORD", cinemas) == "kinepolis-dordrecht"
    assert kinepolis.match_code("JAAR", cinemas) == "kinepolis-jaarbeurs-utrecht"
    assert kinepolis.match_code("GRON", cinemas) == "kinepolis-groningen"
    assert kinepolis.match_code("KBRE", cinemas) == "kinepolis-breda"   # Belgian style: K + town
    assert kinepolis.match_code("CINE", cinemas) is None                 # Cinerama or Cinemeerse: not unique
    assert kinepolis.match_code("ROTT", cinemas) == "cinerama-rotterdam"
    assert kinepolis.match_code("XQZW", cinemas) is None
    assert kinepolis.match_code("DEN", cinemas) is None                  # Den Bosch or Den Helder: not unique


def test_sessions_become_screenings_in_dutch_time():
    r = parsed()
    rows = sorted((s.cinema, s.start, s.version, s.flags, s.url) for s in r.screenings)
    assert rows == [
        ("kinepolis-dordrecht", "2026-12-20T14:30", "OV", (), "https://kinepolis.nl/direct-vista-redirect/105001/0/DORD/0"),
        ("kinepolis-dordrecht", "2026-12-20T20:00", "OV", ("IMAX",), "https://kinepolis.nl/direct-vista-redirect/105002/0/DORD/0"),
        ("kinepolis-jaarbeurs-utrecht", "2026-12-21T11:15", "NL", (), "https://kinepolis.nl/direct-vista-redirect/205001/0/JAAR/0"),
    ]  # the private screening and the one in February are left out
    assert r.films["HO00012999"]["title"] == "Angry Birds 3" and r.films["HO00012154"]["runtime"] == 172
    assert set(r.cinemas) == {"kinepolis-dordrecht", "kinepolis-jaarbeurs-utrecht"} == r.checked
    assert r.errors == ["unknown Kinepolis cinema code XQZW (1 sessions): add it to CODES in scraper/adapters/kinepolis.py"]


def test_a_belgian_style_list_of_documents_also_parses():
    doc = json.loads(FIX.read_text())
    films = [dict(f, documentType="film") for f in doc["films"]]
    result = SourceResult("kinepolis")
    kinepolis.parse(doc["sessions"] + films, REGISTRY, WEEK, result)
    assert len(result.screenings) == 3


class FakeFetcher:
    via, count = "relay", 0

    def __init__(self, reply):
        self.reply = reply

    def get_many(self, paths):
        self.count += len(paths)
        return {p: self.reply for p in paths}


def test_fetch_reports_a_refusal_or_an_answer_that_is_too_big():
    r = kinepolis.fetch(FakeFetcher(Reply(0, b"device error: HttpError('response too large')", "device error: HttpError('response too large')")))
    assert not r.screenings and "too large" in r.errors[0] and r.requests == 1
    r = kinepolis.fetch(FakeFetcher(Reply(403, b"<html>Forbidden</html>")))
    assert "HTTP 403" in r.errors[0]
