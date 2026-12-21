"""Pauly/Webflow adapter: data-cin-* items from cuijk.industrybioscoop.nl (19 Dec 2026, trimmed)."""
from pathlib import Path

from scraper.adapters import pauly
from scraper.common import SourceResult

PAGE = (Path(__file__).parent / "fixtures" / "pauly" / "cuijk.html").read_text(encoding="utf-8")
SITE = "https://cuijk.industrybioscoop.nl"


def parsed(days=("2026-12-19",)):
    films, shows = pauly.items(PAGE)
    result = SourceResult("pauly")
    pauly.add_programme(SITE, "service-bioscoop-industry-cuijk", films, shows, set(days), result)
    return result


def test_items():
    films, shows = pauly.items(PAGE)
    assert (len(films), len(shows)) == (10, 12)
    assert shows[0]["movie"] == "dikkie-dik-3-dikkie-dik-krijgt-bezoek-2026" and shows[0]["time"] == "10:00"


def test_screenings_and_versions():
    r = parsed()
    assert len(r.screenings) == 12
    rows = {(r.films[s.film]["title"], s.start[11:]): s.version for s in r.screenings}
    assert rows[("Dikkie Dik 3: Dikkie Dik krijgt bezoek", "10:00")] == "NL"
    assert rows[("Dune: Part Three", "15:00")] == "OV"
    assert all(s.url.startswith("https://admin.pauly.co/external/ticket/") for s in r.screenings)


def test_film_details():
    films = {f["title"]: f for f in parsed().films.values()}
    dune = films["Dune: Part Three"]
    assert (dune["kijkwijzer"], dune["runtime"], dune["genres"], dune["isKids"]) == ("12", 150, ["Adventure"], False)
    assert films["Juf Braaksel en het Meesterbrein"]["isKids"]
    assert films["The Cat in the Hat"]["kijkwijzer"] is None


def test_other_days_and_helpers():
    assert parsed(days=("2026-12-20",)).screenings == []
    assert pauly.day_of("December 19, 2026") == "2026-12-19"
    assert pauly.day_of("") == ""
    assert pauly.version_of("", "NO|RO|EN|SV") == "OV"
    assert pauly.version_of("", "EN|NL") == ""
    assert pauly.version_of("", "NL") == "NL"


def test_trailer_is_the_youtube_id():
    films = {f["title"]: f for f in parsed().films.values()}
    assert films["Dune: Part Three"]["trailer"] == "p0g6HUPnToo"
