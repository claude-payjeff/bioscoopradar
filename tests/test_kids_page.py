"""kinderfilms/: this week's children's films by age and by town, and the app opened on them."""
import functools
import http.server
import json
import re
import subprocess
import threading
from datetime import date
from pathlib import Path

import pytest

from tests.test_build_pages import make_site
from tests.test_mobile_layout import _playwright_available
from tests.test_programme_pages import ld, text
from tools import build_pages

ROOT = Path(__file__).resolve().parent.parent


def kids_site(tmp_path, day="2026-12-22"):
    site = make_site(tmp_path)
    schedule = json.loads((site / "data" / "schedule.json").read_text())
    schedule["films"].update({
        "kat": {"title": "Kat & Muis", "kijkwijzer": "AL", "isKids": True, "runtime": 61, "synopsis": "Een <kat>. " + "woord " * 60},
        "draak": {"title": "Draak", "kijkwijzer": "6", "genres": ["Animation"]},
        "geest": {"title": "Geest", "kijkwijzer": "14", "isKids": True}})   # a cinema calls it a children's film
    (site / "data" / "schedule.json").write_text(json.dumps(schedule))
    (site / "data" / "films.json").write_text(json.dumps({"updatedAt": f"{day}T15:36:07Z", "days": [day], "films": {}}))
    (site / "data" / "days").mkdir()
    (site / "data" / "days" / f"{day}.json").write_text(json.dumps({"day": day, "shows": {
        "vue-den-bosch": [["kat", "10:00", "NL", ""], ["draak", "11:00", "OV", ""], ["draak", "12:00", "NL", ""], ["draak", "15:00", "NL", ""],
                          ["geest", "20:00", "OV", ""], ["a", "20:00", "OV", ""]],
        "fc-oss": [["a", "20:00", "OV", ""]]}}))
    build_pages.build(site)
    return site


def test_the_films_by_age_and_town(tmp_path):
    site = kids_site(tmp_path)
    page = (site / "kinderfilms/index.html").read_text()
    words = text(page)
    assert page.count("<h1") == 1 and "Kinderfilms in de bioscoop: kerstvakantie 2026</h1>" in page
    assert [x["url"].split("/")[-2] for x in ld(page)["itemListElement"]] == ["draak", "kat"]   # most showings first, no 14+
    assert words.index("Voor alle leeftijden") < words.index("Kat &amp; Muis61 min") < words.index("Vanaf 6 jaar") < words.index("DraakNederlands gesproken en ondertiteld")
    assert "Vanaf 9 jaar" not in words and "Een &lt;kat&gt;." in page and "woord…" in page
    assert '<a href="?plaats=Den%20Bosch"' in page and "?plaats=Oss" not in page
    assert '<a href="../privacy/"' in page and '<script src="../app.js?v=' in page and '"kids": true' in page
    assert "kinderfilms/</loc>" in (site / "sitemap.xml").read_text() and "/kinderfilms/" in (site / "llms.txt").read_text()


def test_links_to_it(tmp_path):
    site = kids_site(tmp_path)
    assert (site / "index.html").read_text().count('<a href="kinderfilms/"') == 2   # by the towns, and in the footer
    town = (site / "bioscoop/den-bosch/index.html").read_text()
    assert '<a href="../../kinderfilms/?plaats=Den%20Bosch"' in town and '<a href="../../kinderfilms/"' in town
    assert "Kinderfilms in Oss" not in (site / "bioscoop/oss/index.html").read_text()


def test_outside_the_holidays_and_without_films(tmp_path):
    page = text((kids_site(tmp_path, "2027-01-20") / "kinderfilms/index.html").read_text())
    assert "Welke kinderfilms draaien er deze week?" in page and "vakantie" not in page
    (tmp_path / "empty").mkdir()
    site = make_site(tmp_path / "empty")
    build_pages.build(site)
    assert "Er staan nu geen kinderfilms op het programma." in (site / "kinderfilms/index.html").read_text()


def test_holidays():
    at = lambda d: (build_pages.holiday_at(date.fromisoformat(d)) or [None])[0]
    assert [at(d) for d in ("2026-12-11", "2026-12-12", "2027-01-03", "2027-01-04", "2027-02-06", "2027-05-10")] == \
        [None, "kerstvakantie", "kerstvakantie", None, "voorjaarsvakantie", None]


def test_long_lists_of_films_are_cut():
    assert build_pages.some_of(list("abcde")) == "a, b, c, d, e"
    assert build_pages.some_of(list("abcdefg")) == "a, b, c, d en 3 andere"


@pytest.mark.skipif(not _playwright_available(), reason="needs Node with Playwright")
def test_the_app_on_the_page():
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(ROOT))
    handler.log_message = lambda *args: None
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        run = subprocess.run(["node", str(ROOT / "tools" / "check_kids_page.js"), f"http://127.0.0.1:{server.server_port}"],
                             capture_output=True, text=True, timeout=120)
    finally:
        server.shutdown()
    assert run.returncode == 0, run.stdout + run.stderr
