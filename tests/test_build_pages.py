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
    schedule = {"schemaVersion": 2,
                "films": {"a": {"title": "Film A", "originalTitle": "Film A original", "year": 2025, "runtime": 101,
                                "kijkwijzer": "12", "genres": ["Drama"], "synopsis": "Een <spannend> verhaal."},
                          "b": {"title": "Film B & co"}},
                "screenings": [["a", "vue-den-bosch", "2026-12-19T20:00", "OV", "", ""],
                               ["a", "verkadefabriek", "2026-12-19T21:00", "OV", "", ""],
                               ["b", "verkadefabriek", "2026-12-20T21:00", "NL", "", ""],
                               ["b", "fc-oss", "2026-12-20T21:00", "NL", "", ""]]}
    (tmp_path / "data" / "schedule.json").write_text(json.dumps(schedule))
    (tmp_path / "data" / "posters.json").write_text(json.dumps({"films": {"a": "posters/abc123.webp", "b": "../evil.webp"}}))
    (tmp_path / "data" / "ratings.json").write_text(json.dumps({"films": {"a": {"metacritic": 71, "imdb": 7.4}}}))
    return tmp_path


def test_slug_matches_the_app_rule():
    assert build_pages.slugify("Den Bosch") == "den-bosch"
    assert build_pages.slugify("'s-Gravenzande") == "s-gravenzande"
    assert build_pages.slugify("Alphen aan den Rijn") == "alphen-aan-den-rijn"
    assert build_pages.slugify("Hoogezand-Sappemeer") == "hoogezand-sappemeer"


def test_town_titles_name_one_or_two_cinemas():
    title = build_pages.town_title
    assert title("Hoogeveen", ["Luxor Hoogeveen"]) == "Bioscoop Hoogeveen (Luxor): films en filmtijden vandaag | Bioscoopradar"
    assert title("Amstelveen", ["Cinema Amstelveen"]).startswith("Bioscoop Amstelveen (Cinema Amstelveen):")
    assert title("Den Bosch", ["Kinepolis 's-Hertogenbosch"]).startswith("Bioscoop Den Bosch (Kinepolis):")
    assert title("Alphen aan den Rijn", ["Theater Castellum Cinema", "Vue Alphen aan den Rijn"]) == \
        "Bioscoop Alphen aan den Rijn (Theater Castellum Cinema en Vue): films en filmtijden | Bioscoopradar"   # long: no "vandaag"
    assert title("Utrecht", ["A", "B", "C"]) == title("Nergens", []) .replace("Nergens", "Utrecht") == "Bioscoop Utrecht: films en filmtijden vandaag | Bioscoopradar"


def test_town_pages(tmp_path):
    site = make_site(tmp_path)
    counts = build_pages.build(site)
    assert counts == {"towns": 2, "cinemas": 3, "films": 2}
    assert sorted(p.name for p in (site / "bioscoop").iterdir()) == ["den-bosch", "oss"]   # 's-Hertogenbosch merged into Den Bosch

    page = (site / "bioscoop" / "den-bosch" / "index.html").read_text()
    assert re.search(r"<title>Bioscoop Den Bosch \((Vue en Verkadefabriek|Verkadefabriek en Vue)\): films en filmtijden \| Bioscoopradar</title>", page)
    assert "<title>Bioscoop Oss (Filmtheater &lt;Oss&gt;): films en filmtijden | Bioscoopradar</title>" in (site / "bioscoop/oss/index.html").read_text()
    assert '<link rel="canonical" href="https://bioscoopradar.nl/bioscoop/den-bosch/" />' in page
    description = re.search(r'<meta name="description" content="([^"]*)"', page).group(1)
    assert "Verkadefabriek" in description and "Kinepolis" not in description   # only cinemas we have times for
    assert page.count("<h1") == 1 and "Bioscoop Den Bosch: films en filmtijden</h1>" in page
    assert re.search(r'<script src="\.\./\.\./app\.js\?v=[0-9a-f]{10}"></script>', page) and '"base": "../../"' in page
    assert '<script type="application/json" id="br-page">' in page and "window.BR_PAGE" not in page
    assert re.search(r'href="\.\./\.\./assets/site\.css\?v=[0-9a-f]{10}"', page) and 'href="../../privacy/"' in page
    assert "Content-Security-Policy" in page
    assert '"place": {"label": "Den Bosch", "lat": 51.6978, "lon": 5.3037}' in page   # the app's city centre
    assert ('<a href="../../film/a/" class="text-zinc-300 hover:text-amber-400">Film A</a> · '
            '<a href="../../film/b/" class="text-zinc-300 hover:text-amber-400">Film B &amp; co</a>') in page
    assert '<a href="verkadefabriek/"' in page                    # a cinema with times links to its page
    assert '<a href="kinepolis-den-bosch/"' not in page           # one without has no page
    assert '<a href="../oss/"' in page
    assert '"@type":"MovieTheater"' in page

    oss = (site / "bioscoop" / "oss" / "index.html").read_text()
    assert "Filmtheater &lt;Oss&gt;" in oss and "Programma op de eigen website" not in oss

    home = (site / "index.html").read_text()
    assert '<a href="bioscoop/den-bosch/"' in home and "<h1" in home
    assert "bioscoop/oss/" in (site / "sitemap.xml").read_text()


def test_film_pages(tmp_path):
    site = make_site(tmp_path)
    build_pages.build(site)
    page = (site / "film" / "a" / "index.html").read_text()
    assert "<title>Film A in de bioscoop: waar draait het? | Bioscoopradar</title>" in page
    assert '<link rel="canonical" href="https://bioscoopradar.nl/film/a/" />' in page
    assert page.count("<h1") == 1 and "Film A in de bioscoop</h1>" in page
    assert '"film": "a"' in page and '"base": "../../"' in page
    assert re.search(r'<script src="\.\./\.\./app\.js\?v=[0-9a-f]{10}"></script>', page)
    description = re.search(r'<meta name="description" content="([^"]*)"', page).group(1)
    assert "2 bioscopen in Den Bosch" in description
    # Facts, synopsis (escaped), scores with their source, poster, and where it plays, linked.
    assert "2025 · 101 min · 12+ · Drama" in page and "Een &lt;spannend&gt; verhaal." in page
    assert "Metascore 71 · IMDb 7,4" in page and "via OMDb" in page
    assert 'src="../../posters/abc123.webp"' in page
    assert 'content="https://bioscoopradar.nl/posters/abc123.webp"' in page        # share preview image
    assert '<a href="../../bioscoop/den-bosch/vue-den-bosch/"' in page
    assert '"@type":"Movie"' in page and '"duration":"PT101M"' in page and "aggregateRating" not in page
    other = (site / "film" / "b" / "index.html").read_text()
    assert "evil.webp" not in other and "Metascore" not in other           # only safe poster paths


def test_cinema_pages(tmp_path):
    site = make_site(tmp_path)
    build_pages.build(site)
    page = (site / "bioscoop" / "den-bosch" / "verkadefabriek" / "index.html").read_text()
    assert "<title>Verkadefabriek Den Bosch: filmagenda en filmtijden | Bioscoopradar</title>" in page
    assert '<link rel="canonical" href="https://bioscoopradar.nl/bioscoop/den-bosch/verkadefabriek/" />' in page
    assert '"cinema": "verkadefabriek"' in page and '"base": "../../../"' in page
    assert 'href="../../../assets/site.css?v=' in page and 'href="../../../privacy/"' in page
    assert "Boschdijkstraat 45, 5211VD Den Bosch" in page and 'href="https://example.org/verkade"' in page
    assert '<a href="../../../film/a/"' in page and '<a href="../../../film/b/"' in page
    assert '<a href="../vue-den-bosch/"' in page                      # the town's other cinemas with times
    assert '"@type":"MovieTheater"' in page
    # A name that already holds the town isn't doubled in the title.
    vue = (site / "bioscoop" / "den-bosch" / "vue-den-bosch" / "index.html").read_text()
    assert "<title>Vue Den Bosch: filmagenda" in vue
    sitemap = (site / "sitemap.xml").read_text()
    assert "bioscoop/den-bosch/verkadefabriek/" in sitemap and "film/b/" in sitemap
    assert "kinepolis-den-bosch" not in sitemap


def test_rebuild_is_stable_and_removes_gone_pages(tmp_path):
    site = make_site(tmp_path)
    build_pages.build(site)
    for gone in ("bioscoop/vanished", "bioscoop/den-bosch/closed-cinema", "film/old-film"):
        (site / gone).mkdir(parents=True)
    before = {p: p.read_text() for p in site.rglob("*.html")}
    build_pages.build(site)
    for gone in ("bioscoop/vanished", "bioscoop/den-bosch/closed-cinema", "film/old-film"):
        assert not (site / gone).exists()
    assert {p: p.read_text() for p in site.rglob("*.html")} == before


def test_web_url_only_http():
    assert build_pages.web_url({"website": "https://www.example.nl/"}) == "https://www.example.nl/"
    assert build_pages.web_url({"website": "javascript:alert(1)"}) == ""
    assert build_pages.web_url({"website": " JavaScript:alert(1)"}) == ""
    assert build_pages.web_url({}) == ""


def test_about_and_privacy_say_who_and_how():
    """What the law and the data's licences ask for: who runs the site, how to object, whom to credit."""
    about, privacy = ((ROOT / d / "index.html").read_text() for d in ("over", "privacy"))
    for page in (about, privacy):
        assert "Jeff" in page and "mailto:info@bioscoopradar.nl" in page and page.count('id="english"') == 1
    assert about.count("../assets/credits/tmdb.svg") == 2 and (ROOT / "assets/credits/tmdb.svg").exists()
    assert about.count("not endorsed, certified, or otherwise approved by TMDB") == 2
    assert about.count("openstreetmap.org/copyright") == 2 and about.count("CC BY-NC 4.0") == 2
    assert privacy.count("#toggle-goatcounter") == 2 and "artikel 6 lid 1 onder f" in privacy and "Article 6(1)(f)" in privacy


def test_every_page_links_to_about(tmp_path):
    site = make_site(tmp_path)
    build_pages.build(site)
    assert '<a href="over/"' in (site / "index.html").read_text()
    assert '<a href="../../over/"' in (site / "bioscoop/oss/index.html").read_text()
    assert "<loc>https://bioscoopradar.nl/over/</loc>" in (site / "sitemap.xml").read_text()
