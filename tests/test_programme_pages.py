"""The week's times in the pages themselves (for search engines and AI crawlers, which may run no scripts)."""
import json
import re

from tests.test_build_pages import make_site
from tools import build_pages


def with_times(tmp_path):
    site = make_site(tmp_path)
    (site / "data" / "films.json").write_text(json.dumps(
        {"updatedAt": "2026-12-19T15:36:07Z", "days": ["2026-12-19", "2026-12-20"], "films": {}}))
    (site / "data" / "days").mkdir()
    days = {"2026-12-19": {"vue-den-bosch": [["a", "14:00", "NL", "1"], ["a", "20:00", "OV", "2"], ["gone", "20:00", "", ""]],
                           "verkadefabriek": [["a", "21:00", "OV", "9"]]},
            "2026-12-20": {"verkadefabriek": [["b", "21:00", "NL", ""], ["b", "11:30", "NL", ""]], "fc-oss": [["b", "21:00", "", ""]]}}
    for day, shows in days.items():
        (site / "data" / "days" / f"{day}.json").write_text(json.dumps(
            {"day": day, "urlPrefix": {"vue-den-bosch": "https://tickets.example/", "verkadefabriek": "javascript:"}, "shows": shows}))
    build_pages.build(site)
    return site


def ld(page):
    return json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', page, re.S).group(1))


def text(page):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", page))


def test_a_cinema_page_has_its_week_and_events(tmp_path):
    page = (with_times(tmp_path) / "bioscoop/den-bosch/vue-den-bosch/index.html").read_text()
    assert 'data-programme-day="2026-12-19"' in page and "Zaterdag 19 december" in page
    assert "Film A: 14:00 (Nederlands gesproken); 20:00 (ondertiteld)" in text(page)
    assert "Filmtijden bijgewerkt op zaterdag 19 december 2026 om 16:36" in text(page)
    theater, *events = ld(page)["@graph"]
    assert theater["@type"] == "MovieTheater"
    assert [e["startDate"] for e in events] == ["2026-12-19T20:00:00+01:00"]   # 14:00 had been at 16:36
    assert events[0]["offers"]["url"] == "https://tickets.example/2" and events[0]["location"]["address"]["addressLocality"]


def test_no_unsafe_ticket_links_in_events(tmp_path):
    page = (with_times(tmp_path) / "bioscoop/den-bosch/verkadefabriek/index.html").read_text()
    assert "javascript:" not in page and all("offers" not in e for e in ld(page)["@graph"][1:])


def test_town_and_film_pages_have_the_times(tmp_path):
    site = with_times(tmp_path)
    town = text((site / "bioscoop/den-bosch/index.html").read_text())
    assert "Programma van Vue Den Bosch deze week" in town and "Film B &amp; co: 11:30, 21:00" in town
    film = text((site / "film/b/index.html").read_text())
    assert "Alle tijden deze week" in film and "Verkadefabriek, Den Bosch (Nederlands gesproken): zo 20 dec 11:30, 21:00" in film


def test_sitemap_llms_and_home(tmp_path):
    site = with_times(tmp_path)
    assert "<lastmod>2026-12-19T16:36:07+01:00</lastmod>" in (site / "sitemap.xml").read_text()
    llms = (site / "llms.txt").read_text()
    assert llms.startswith("# Bioscoopradar") and "bioscoop/den-bosch/" in llms
    assert "## Good for" in llms and "?plaats=Utrecht&km=alleen" in llms and "Not for: booking" in llms
    assert "ld-site" in (site / "index.html").read_text()
    assert "ld-site" not in (site / "bioscoop/oss/index.html").read_text()


def test_llms_names_a_missing_chain_only_while_it_is_missing(tmp_path):
    times = build_pages.Times(make_site(tmp_path), {})
    assert "No times yet for Kinepolis: send" in build_pages.llms_txt([], set(), 0, times, "Kinepolis")
    assert "No times yet" not in build_pages.llms_txt([], set(), 0, times, "")


def test_the_description_counts_the_other_towns():
    places = [(n, n.lower(), [{}]) for n in ("Amsterdam", "Breda", "Delft", "Ede", "Goes")]
    assert "Amsterdam, Breda, Delft en 2 andere plaatsen" in build_pages.film_texts({"title": "X"}, places)["description"]
    assert "Amsterdam, Breda, Delft en 1 andere plaats," in build_pages.film_texts({"title": "X"}, places[:4])["description"]
    assert "Amsterdam, Breda en Delft," in build_pages.film_texts({"title": "X"}, places[:3])["description"]
