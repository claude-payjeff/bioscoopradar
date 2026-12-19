"""Tricket adapter: the Astro schedule island of bioshardenberg.nl (19 Dec 2026, trimmed)."""
from pathlib import Path

from scraper.adapters import tricket
from scraper.common import SourceResult

PAGE = (Path(__file__).parent / "fixtures" / "tricket" / "bios-hardenberg.html").read_text(encoding="utf-8")
SITE = "https://www.bioshardenberg.nl"


def parsed(days=("2026-12-19",)):
    result = SourceResult("tricket")
    tricket.add_productions(SITE, "bios-hardenberg", tricket.productions(PAGE), set(days), result)
    return result


def test_decodes_astro_props():
    prods = tricket.productions(PAGE)
    assert len(prods) == 6
    assert prods[0]["title"] == "Cat in the Hat, The (2D NL)"
    assert prods[0]["contentRatings"][0] == "NL_AGE_6"
    assert prods[0]["screenings"][0]["startAtUtc"] == "2026-12-19T15:15:00.000Z"


def test_screenings():
    r = parsed()
    rows = sorted((r.films[s.film]["title"], s.start[11:], s.version, s.flags) for s in r.screenings)
    assert rows == [
        ("Avengers: Doomsday", "15:00", "OV", ("3D",)),
        ("Avengers: Doomsday", "18:00", "OV", ()),
        ("Avengers: Doomsday", "20:45", "OV", ("3D",)),
        ("The Cat in the Hat", "16:15", "NL", ()),
        ("The Hunger Games: Sunrise on the Reaping", "21:00", "OV", ()),
    ]
    assert all(s.url.startswith("https://tickets.bioshardenberg.nl/#/checkout/") for s in r.screenings)
    assert list(r.cinemas) == ["bios-hardenberg"]


def test_film_details():
    films = {f["title"]: f for f in parsed().films.values()}
    cat = films["The Cat in the Hat"]
    assert cat["kijkwijzer"] == "6" and cat["runtime"] == 114
    assert cat["url"] == f"{SITE}/films/cat-in-the-hat-the-2d-nl"
    assert cat["synopsis"].startswith("Maak kennis met")
    assert cat["poster"].startswith("https://img.tricket.net/")


def test_titles_and_versions():
    assert tricket.film_title("Cat in the Hat, The (2D NL)") == ("The Cat in the Hat", "NL", False)
    assert tricket.film_title("Disney's Hexed (3D NL)") == ("Disney's Hexed", "NL", True)
    assert tricket.film_title("Jumanji: Open World (2D OV)") == ("Jumanji: Open World", "OV", False)
    assert tricket.film_title("Enfants vont bien, Les") == ("Les Enfants vont bien", "", False)
    assert tricket.film_title("Laatbloeier cinema +")[0] == "Laatbloeier"
    assert tricket.film_title("Ebenezer: A Christmas Carol ")[0] == "Ebenezer: A Christmas Carol"
    assert tricket.version_of("", "Engels, Hindi") == "OV"
    assert tricket.version_of("", "Nederlands") == "NL"
    assert tricket.version_of("", None) == ""


def test_non_films_are_skipped():
    r = SourceResult("tricket")
    tricket.add_productions(SITE, "bios-hardenberg", [{"title": "Sim Racing Emmeloord", "screenings": [
        {"startAtUtc": "2026-12-19T10:00:00.000Z", "url": "x"}]}], {"2026-12-19"}, r)
    assert r.screenings == []
