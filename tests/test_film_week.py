"""filmweek/: the coming seven days in numbers."""
import json
import re
import shutil
from pathlib import Path

from tests.test_build_pages import make_site
from tests.test_programme_pages import text
from tools import build_pages, build_web_data

ROOT = Path(__file__).resolve().parent.parent


def page_of(tmp_path, screenings=(), films=None, updated="2026-12-19T05:06:00Z"):
    site = make_site(tmp_path)
    for name in ("count.js", "text-size.js"):
        shutil.copy(ROOT / "assets" / name, site / "assets" / name)
    schedule = json.loads((site / "data" / "schedule.json").read_text())
    schedule["updatedAt"] = updated
    schedule["screenings"] += [[*s, "", ""] for s in screenings]
    schedule["films"].update(films or {})
    (site / "data" / "schedule.json").write_text(json.dumps(schedule))
    build_web_data.build(site, log=lambda *a: None)
    build_pages.build(site)
    return (site / "filmweek/index.html").read_text(), site


def test_the_figures(tmp_path):
    page, site = page_of(tmp_path, films={"old": {"title": "Heel oud", "year": 1935, "runtime": 150}, "tour": {"title": "Audiotour Zaal 1"}, "far": {"title": "Later"}},
                         screenings=[["old", "fc-oss", "2026-12-20T14:00", "OV"], ["old", "fc-oss", "2026-12-21T14:00", "OV"],
                                     ["tour", "fc-oss", "2026-12-21T10:00", ""],      # no film
                                     ["far", "fc-oss", "2026-12-26T20:00", "OV"]])   # the eighth day
    words = text(page)
    assert "19 t/m 21 december 2026" in words and "Later" not in words and "Audiotour" not in words
    assert re.findall(r"<dt[^>]*>([^<]+)</dt><dd[^>]*>([^<]+)</dd>", page) == [
        ("verschillende films", "3"), ("voorstellingen", "6"), ("bioscopen", "3"), ("plaatsen", "2")]
    assert "1 film draait deze week in maar één van de bioscopen" in words
    assert "(1935)" in words and "Filmtheater &lt;Oss&gt;" in page and "2 keer, vanaf zo 20 dec" in words
    assert "Oudste film: Heel oud uit 1935." in words and "Langste zit: Heel oud, 2 uur en 30 minuten." in words
    assert "In ons overzicht staan er 4." in words and "ongeveer 33% van de voorstellingen" in words
    assert "the 3 cinemas we have showtimes for show 3 different films in 6 showings. 1 film can be seen at only one of them." in words


def test_a_light_page_that_fits_the_site(tmp_path):
    page, site = page_of(tmp_path)
    assert "app.js" not in page and " style=" not in page and page.count("<h1") == 1
    assert re.search(r'src="\.\./assets/count\.js\?v=[0-9a-f]{10}"', page) and "connect-src https://bioscoopradar.goatcounter.com;" in page
    for link in set(re.findall(r'href="\.\./((?:film|bioscoop)/[^"]+)"', page)):
        assert (site / link / "index.html").exists(), link
    assert "filmweek/</loc>" in (site / "sitemap.xml").read_text() and "/filmweek/" in (site / "llms.txt").read_text()
    assert '<a href="filmweek/"' in (site / "index.html").read_text()
    assert '<a href="../../filmweek/"' in (site / "bioscoop/oss/index.html").read_text()
    assert " filmweek " in (ROOT / ".github/workflows/update-showtimes.yml").read_text()   # committed every night


def test_without_showings(tmp_path):
    page, _ = page_of(tmp_path, updated="2027-03-01T05:06:00Z")
    assert "Er staan nu geen voorstellingen op het programma." in page


def test_dutch_words():
    assert build_pages.period_nl("2026-12-28", "2027-01-03") == "28 december 2026 t/m 3 januari 2027"
    assert build_pages.period_nl("2027-01-28", "2027-02-03") == "28 januari t/m 3 februari 2027"
    assert build_pages.length_nl(810) == "13 uur en 30 minuten" and build_pages.length_nl(121) == "2 uur en 1 minuut" and build_pages.length_nl(120) == "2 uur"
    assert build_pages.num_nl(24012) == "24.012"


def test_the_counter_follows_the_app():
    """Same address, same way to turn it off, same host as app.js."""
    counter, app = (ROOT / "assets/count.js").read_text(), (ROOT / "app.js").read_text()
    for part in ("https://bioscoopradar.goatcounter.com/count", "localStorage.getItem('skipgc') === 't'", "navigator.webdriver", "'bioscoopradar.nl'"):
        assert part in counter and part in app, part
