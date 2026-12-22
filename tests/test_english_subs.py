"""Showings with English subtitles: from the cinema's own words to the filter and english-subtitles/."""
import functools
import http.server
import json
import subprocess
import threading
from pathlib import Path

import pytest

from scraper.adapters import cineville
from scraper.common import SourceResult, english_subs_label
from tests.test_build_pages import make_site
from tests.test_mobile_layout import _playwright_available
from tests.test_programme_pages import ld, text
from tools import build_pages, build_web_data

ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.parametrize("title, clean", [
    ("Godzilla Minus Zero (Japanese, English subs)", "Godzilla Minus Zero"), ("Fjord (English subtitles)", "Fjord"),
    ("Rose - ENG SUB", "Rose"), ("English subs: Joe Speedboot", "Joe Speedboot"), ("Minotaur | Engels ondertiteld", "Minotaur"),
    ("Youri (EN subs)", "Youri")])
def test_titles_that_say_so(title, clean):
    assert english_subs_label(title) == (clean, True)


@pytest.mark.parametrize("title", ["Broken English", "The English Patient", "Submarine", "Fjord (ondertiteld)", "Engel - Subliem", "English subs"])
def test_titles_that_do_not(title):
    assert english_subs_label(title) == (title, False)


def test_cineville_says_it_per_showing():
    prods = {"p": {"id": "p", "title": "Fjord", "slug": "fjord", "attributes": {"spokenLanguages": ["sv"]}}}
    venues = {"v": {"slug": "kino", "name": "KINO", "city": "Rotterdam", "lat": 51.9, "lon": 4.4}}
    event = lambda hour, subs: {"productionId": "p", "venueId": "v", "startDate": f"2026-12-22T{hour}:00:00.000Z", "attributes": {"subtitles": subs}}
    r = SourceResult("cineville")
    cineville.add_screenings([event(18, ["en"]), event(20, ["nl"]), event(21, [])], venues, prods, {"2026-12-22"}, r)
    assert r.films["p"]["spoken"] == ["sv"]
    assert [s.flags for s in r.screenings] == [("ensub",), (), ()] and {s.version for s in r.screenings} == {"OV"}


def site_with_subs(tmp_path):
    site = make_site(tmp_path)
    schedule = json.loads((site / "data" / "schedule.json").read_text())
    schedule["updatedAt"] = "2026-12-19T15:36:07Z"
    schedule["films"]["a"]["spoken"] = ["sv", "xx"]
    schedule["screenings"][1][5] = "70mm,ensub"      # Film A at the Verkadefabriek
    (site / "data" / "schedule.json").write_text(json.dumps(schedule))
    build_web_data.build(site, log=lambda *a: None)
    build_pages.build(site)
    return site


def test_not_a_screen_format(tmp_path):
    films = json.loads((site_with_subs(tmp_path) / "data" / "films.json").read_text())
    assert films["formats"] == ["70mm"] and films["specials"] == []


def test_the_page_is_in_english_and_lists_only_those(tmp_path):
    site = site_with_subs(tmp_path)
    page = (site / "english-subtitles/index.html").read_text()
    words = text(page)
    assert '<html lang="en"' in page and page.count("<h1") == 1 and "Films with English subtitles in Dutch cinemas</h1>" in page
    assert "in Swedish · 101 min · 1 showing · 1 cinema" in words and "Film A: Sat 19 Dec 21:00" in words
    assert "20:00" not in words and [x["name"] for x in ld(page)["itemListElement"]] == ["Film A"]
    assert '"subs": true' in page and '"lang": "en"' in page and '<a href="../kinderfilms/"' in page
    assert "english-subtitles/</loc>" in (site / "sitemap.xml").read_text()
    assert "english-subtitles/?plaats=Den%20Bosch" in (site / "bioscoop/den-bosch/index.html").read_text()
    assert "english-subtitles/?plaats" not in (site / "bioscoop/oss/index.html").read_text()


def test_the_page_without_any(tmp_path):
    site = make_site(tmp_path)
    build_pages.build(site)
    assert "No cinema lists a showing with English subtitles right now." in (site / "english-subtitles/index.html").read_text()


@pytest.mark.skipif(not _playwright_available(), reason="needs Node with Playwright")
def test_the_app_with_english_subtitles():
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(ROOT))
    handler.log_message = lambda *args: None
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        run = subprocess.run(["node", str(ROOT / "tools" / "check_english_subs.js"), f"http://127.0.0.1:{server.server_port}"],
                             capture_output=True, text=True, timeout=120)
    finally:
        server.shutdown()
    assert run.returncode == 0, run.stdout + run.stderr
