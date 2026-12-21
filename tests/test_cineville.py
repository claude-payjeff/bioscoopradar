"""Cineville adapter: parsing real API samples (tests/fixtures/cineville, from 19 Dec 2026)."""
import json
from pathlib import Path

from scraper.adapters import cineville
from scraper.common import SourceResult
from scraper.run import Registry

FIX = Path(__file__).parent / "fixtures" / "cineville"


def load(name):
    return json.loads((FIX / name).read_text(encoding="utf-8"))


def parsed():
    venues = cineville.parse_venues(load("venues.json"))
    productions = {p["id"]: p for p in load("productions.json")["_embedded"]["productions"]}
    events = load("events.json")["_embedded"]["events"]
    result = SourceResult("cineville")
    cineville.add_screenings(events, venues, productions, {"2026-12-19"}, result)
    return result


def test_screenings_times_and_versions():
    r = parsed()
    by_film = {r.films[s.film]["title"]: s for s in r.screenings}
    # hidden events and events without a film are skipped
    assert len(r.screenings) == 4
    dune = by_film["Dune: Part Three"]
    assert (dune.cinema, dune.start, dune.version, dune.flags) == ("kino", "2026-12-19T20:30", "OV", ("70mm",))
    assert by_film["Missie muizenjacht"].version == "NL"         # Dutch spoken
    assert by_film["Kort voor kleintjes"].version == "NL"        # "nl-NL"
    assert by_film["Royal Ballet & Opera: De Notenkraker"].version == "OV"  # no spoken language, Dutch subtitles
    assert all(s.url.startswith("http") for s in r.screenings)


def test_film_metadata():
    r = parsed()
    dune = next(f for f in r.films.values() if f["title"] == "Dune: Part Three")
    assert dune["url"] == "https://cineville.nl/nl-NL/films/dune-part-three"
    assert dune["runtime"] and dune["poster"].endswith("?w=480&auto=format")
    assert dune["isKids"] is False and dune["genres"] == []


def test_titles_lose_year_and_rerelease_labels():
    assert cineville.film_title("Youth (2015)") == ("Youth", "")
    assert cineville.film_title("Le fabuleux destin d'Amélie Poulain (re-release)")[0] == "Le fabuleux destin d'Amélie Poulain"
    assert cineville.film_title("Het lied van de zee (NL)") == ("Het lied van de zee", "NL")
    assert cineville.film_title("Smultronstället (Wild Strawberries)")[0] == "Smultronstället (Wild Strawberries)"


def test_version_rules():
    v = cineville.screening_version
    assert v("", ["nl", "en"], []) == ""  # mixed: can't tell
    assert v("", ["fr"], []) == "OV"
    assert v("", [], []) == ""
    assert v("NL", ["en"], []) == "NL"   # title says dubbed


def test_window_is_amsterdam_midnight_in_utc():
    assert cineville.window_utc(["2026-12-19", "2026-12-20"]) == ("2026-12-18T23:00:00Z", "2026-12-20T23:00:00Z")
    assert cineville.window_utc(["2026-07-01"]) == ("2026-06-30T22:00:00Z", "2026-07-01T22:00:00Z")


def test_registry_matches_cineville_slug_only():
    reg = Registry([
        {"id": "kino-rotterdam", "name": "KINO", "city": "Rotterdam", "lat": 51.91, "lon": 4.47, "cineville": "kino"},
        {"id": "pathe-next-door", "name": "Pathé", "city": "Rotterdam", "lat": 51.9101, "lon": 4.4701, "chain": "Pathé"},
    ])
    assert reg.match("kino", {"cineville": "kino", "lat": 51.9101, "lon": 4.4701}) == "kino-rotterdam"
    # an unknown Cineville venue is left unmapped, not matched to the cinema next door
    assert reg.match("new", {"cineville": "new", "lat": 51.9101, "lon": 4.4701, "city": "Rotterdam"}) is None


def test_markdown_is_stripped_from_descriptions():
    md = "De grote doorbraak van Denis Villeneuve (_Arrival_, _Dune_), zie **[trailer](https://x.nl)**."
    assert cineville.plain_text(md) == "De grote doorbraak van Denis Villeneuve (Arrival, Dune), zie trailer."
    assert cineville.plain_text("film_titel_met_underscores") == "film_titel_met_underscores"


def test_cover_still_when_there_is_no_poster():
    base = "https://culturekit-assets.imgix.net/1/assets/"
    meta = cineville.film_meta({"title": "12 Angry Men", "slug": "12-angry-men",
                                "assets": {"poster": None, "cover": {"url": base + "c.jpg"}}})
    assert meta["poster"] == ""
    assert meta["still"] == base + "c.jpg?w=720&auto=format"
    assert cineville.film_meta({"title": "X", "assets": None})["still"] == ""
