import json
import re
import shutil
from pathlib import Path

from tools import build_pages

ROOT = Path(__file__).resolve().parent.parent


def make_site(tmp_path):
    shutil.copy(ROOT / "index.html", tmp_path / "index.html")
    shutil.copy(ROOT / "app.js", tmp_path / "app.js")
    (tmp_path / "assets").mkdir()
    shutil.copy(ROOT / "assets" / "site.css", tmp_path / "assets" / "site.css")
    (tmp_path / "data").mkdir()
    cinemas = [
        {"id": "vue-den-bosch", "name": "Vue Den Bosch", "city": "'s-Hertogenbosch", "address": "Jan Heinsstraat 4B",
         "postcode": "5211TD", "lat": 51.6905, "lon": 5.2976, "website": "https://example.org/vue"},
        {"id": "verkadefabriek", "name": "Verkadefabriek", "city": "Den Bosch", "address": "Boschdijkstraat 45",
         "postcode": "5211VD", "lat": 51.6958, "lon": 5.2952, "website": "https://example.org/verkade"},
        {"id": "kinepolis-den-bosch", "name": "Kinepolis 's-Hertogenbosch", "city": "'s-Hertogenbosch",
         "lat": 51.6853, "lon": 5.2896, "website": "https://example.org/kinepolis"},
        {"id": "fc-oss", "name": "Filmtheater <Oss>", "city": "Oss", "lat": 51.765, "lon": 5.518},
    ]
    (tmp_path / "data" / "cinemas.json").write_text(json.dumps({"cinemas": cinemas}))
    schedule = {"schemaVersion": 2, "films": {"a": {"title": "Film A"}, "b": {"title": "Film B & co"}},
                "screenings": [["a", "vue-den-bosch", "2026-12-19T20:00", "OV", "", ""],
                               ["a", "verkadefabriek", "2026-12-19T21:00", "OV", "", ""],
                               ["b", "verkadefabriek", "2026-12-20T21:00", "NL", "", ""],
                               ["b", "fc-oss", "2026-12-20T21:00", "NL", "", ""]]}
    (tmp_path / "data" / "schedule.json").write_text(json.dumps(schedule))
    return tmp_path


def test_slug_matches_the_app_rule():
    assert build_pages.slugify("Den Bosch") == "den-bosch"
    assert build_pages.slugify("'s-Gravenzande") == "s-gravenzande"
    assert build_pages.slugify("Alphen aan den Rijn") == "alphen-aan-den-rijn"
    assert build_pages.slugify("Hoogezand-Sappemeer") == "hoogezand-sappemeer"


def test_town_pages(tmp_path):
    site = make_site(tmp_path)
    towns = build_pages.build(site)
    assert [t["slug"] for t in towns] == ["den-bosch", "oss"]   # 's-Hertogenbosch merged into Den Bosch

    page = (site / "bioscoop" / "den-bosch" / "index.html").read_text()
    assert "<title>Bioscoop Den Bosch: films en filmtijden vandaag | Bioscoopradar</title>" in page
    assert '<link rel="canonical" href="https://bioscoopradar.nl/bioscoop/den-bosch/" />' in page
    description = re.search(r'<meta name="description" content="([^"]*)"', page).group(1)
    assert "Verkadefabriek" in description and "Kinepolis" not in description   # only cinemas we have times for
    assert page.count("<h1") == 1 and "Bioscoop Den Bosch: films en filmtijden</h1>" in page
    assert re.search(r'<script src="\.\./\.\./app\.js\?v=[0-9a-f]{10}"></script>', page) and '"base": "../../"' in page
    assert '<script type="application/json" id="br-page">' in page and "window.BR_PAGE" not in page
    assert re.search(r'href="\.\./\.\./assets/site\.css\?v=[0-9a-f]{10}"', page) and 'href="../../privacy/"' in page
    assert "Content-Security-Policy" in page
    assert '"place": {"label": "Den Bosch", "lat": 51.6978, "lon": 5.3037}' in page   # the app's city centre
    assert "Film A · Film B &amp; co" in page
    assert '<a href="../oss/"' in page
    assert '"@type":"MovieTheater"' in page

    oss = (site / "bioscoop" / "oss" / "index.html").read_text()
    assert "Filmtheater &lt;Oss&gt;" in oss and "Programma op de eigen website" not in oss

    home = (site / "index.html").read_text()
    assert '<a href="bioscoop/den-bosch/"' in home and "<h1" in home
    assert "bioscoop/oss/" in (site / "sitemap.xml").read_text()


def test_rebuild_is_stable_and_removes_gone_towns(tmp_path):
    site = make_site(tmp_path)
    build_pages.build(site)
    (site / "bioscoop" / "vanished").mkdir()
    before = {p: p.read_text() for p in site.rglob("*.html")}
    build_pages.build(site)
    assert not (site / "bioscoop" / "vanished").exists()
    assert {p: p.read_text() for p in site.rglob("*.html")} == before


def test_web_url_only_http():
    assert build_pages.web_url({"website": "https://www.example.nl/"}) == "https://www.example.nl/"
    assert build_pages.web_url({"website": "javascript:alert(1)"}) == ""
    assert build_pages.web_url({"website": " JavaScript:alert(1)"}) == ""
    assert build_pages.web_url({}) == ""
