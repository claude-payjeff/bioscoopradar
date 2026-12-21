"""The nightly ticket-link check (scraper/linkcheck.py) and its issue text (scraper/health.py)."""
import json
from datetime import datetime

from scraper import health, linkcheck

TU = "https://secure.ticketunie.com/Widgets/408/357/TicketShop/277786/?lang=nl&theme=Wesopa"


def test_ticketunie_links_get_a_session_like_in_the_browser():
    opened = linkcheck.as_visitor_opens(TU)
    assert opened.startswith(TU + "&syncID=") and len(opened) == len(TU) + 8 + 36
    assert linkcheck.as_visitor_opens("https://tickets.kriterion.nl/x?a=1") == "https://tickets.kriterion.nl/x?a=1"


def test_app_js_adds_the_same_session():
    js = (linkcheck.ROOT / "app.js").read_text(encoding="utf-8")
    assert "withShopSession(prefix + url)" in js and "syncID=" in js


def test_verdicts():
    v = linkcheck.verdict
    assert v(200, "https://shop.nl/event/1", "<html>Bestel</html>") == "ok"
    assert v(200, "https://secure.ticketunie.com/widgets/500.html?aspxerrorpath=/Widgets/408/357/TicketShop/1/", "") == "broken"
    assert v(200, "https://shop.nl/404", "") == "broken"
    assert v(404, "https://shop.nl/event/1", "") == "broken"
    assert v(500, "https://shop.nl/event/1", "") == "broken"
    assert v(403, "https://shop.nl/event/1", "") == "unchecked"
    assert v(429, "https://shop.nl/event/1", "") == "unchecked"
    assert v(200, "https://shop.nl/e", "<title>Just a moment...</title> cf-challenge") == "unchecked"


def test_which_links_are_checked():
    assert linkcheck.checkable("https://tickets.kriterion.nl/event/5")
    assert not linkcheck.checkable("https://s.pathe.nl/x")
    assert not linkcheck.checkable("https://tickets.annexcinema.nl/#/book/3")
    assert not linkcheck.checkable("http://example.nl/x")


def test_next_screening_per_cinema(tmp_path):
    def day(d, shows, prefix=None):
        (tmp_path / f"{d}.json").write_text(json.dumps({"schemaVersion": 3, "day": d, "urlPrefix": prefix or {}, "shows": shows}))
    day("2026-12-20", {"a": [["f", "20:00", "", "/old"]]}, {"a": "https://a.nl"})
    day("2026-12-21", {"a": [["f", "10:00", "", "/gone"], ["f", "21:00", "", "/late"], ["g", "19:30", "", "/next"]],
                       "b": [["f", "12:00", "", None]]}, {"a": "https://a.nl"})
    day("2026-12-22", {"b": [["f", "15:00", "", "https://b.nl/1"]]})
    assert linkcheck.next_links(tmp_path, datetime(2026, 12, 21, 18, 0)) == {"a": "https://a.nl/next", "b": "https://b.nl/1"}


def test_reported_from_the_second_failed_night():
    links = {"wesopa": TU, "kriterion": "https://tickets.kriterion.nl/e/1", "annex": "https://tickets.annexcinema.nl/#/book/3"}
    answers = {TU: {"result": "broken", "status": 200, "final": "https://secure.ticketunie.com/widgets/500.html"},
               "https://tickets.kriterion.nl/e/1": {"result": "ok", "status": 200, "final": ""}}
    fetch = lambda url: answers[url]
    first = linkcheck.run(links, {}, "2026-12-21", fetch)
    assert first["links"] == 2 and first["ok"] == 1 and first["broken"] == []
    assert first["failing"]["wesopa"]["nights"] == 1
    again = linkcheck.run(links, first, "2026-12-21", fetch)          # a second run the same day
    assert again["failing"]["wesopa"]["nights"] == 1 and again["broken"] == []
    second = linkcheck.run(links, first, "2026-12-22", fetch)
    assert second["broken"] == ["wesopa"] and second["failing"]["wesopa"]["since"] == "2026-12-21"
    body = health.links_body(second)
    assert "| wesopa | 200 |" in body and "500.html" in body
    answers[TU] = {"result": "ok", "status": 200, "final": ""}
    fixed = linkcheck.run(links, second, "2026-12-23", fetch)
    assert fixed["failing"] == {} and fixed["broken"] == []


def test_asks_for_a_web_page_like_a_browser():
    # Shops on ".../flow_configs/.../show/<n>" answer an Accept: application/json request with a 500.
    assert linkcheck.PAGE_HEADERS["Accept"].startswith("text/html")
