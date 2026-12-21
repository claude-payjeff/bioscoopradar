import io
import json
from datetime import date

from PIL import Image

from tools import fetch_posters


def jpeg(w=600, h=900):
    out = io.BytesIO()
    Image.new("RGB", (w, h), (200, 30, 30)).save(out, "JPEG")
    return out.getvalue()


class FakeResponse:
    def __init__(self, status, body):
        self.status_code, self.body = status, body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def iter_content(self, size):
        yield self.body


class FakeHttp:
    def __init__(self, pages):
        self.pages, self.headers, self.calls = pages, {}, []

    def get(self, url, **kw):
        self.calls.append(url)
        status, body = self.pages.get(url, (404, b""))
        return FakeResponse(status, body)


def site(tmp_path, films, screenings):
    (tmp_path / "data").mkdir(exist_ok=True)
    (tmp_path / "data" / "schedule.json").write_text(json.dumps({"films": films, "screenings": screenings}))
    return tmp_path


def test_downloads_shrinks_and_cleans_up(tmp_path, monkeypatch):
    monkeypatch.setattr(fetch_posters, "PAUSE", 0)
    films = {"a": {"title": "A", "poster": "https://img.example/a.jpg"},
             "b": {"title": "B", "poster": "https://img.example/b.jpg"},       # fails
             "c": {"title": "C", "poster": "https://img.example/c.jpg"},       # not playing
             "d": {"title": "D", "poster": "https://img.example/d.html"},      # not an image
             "e": {"title": "E"}}
    rows = [[f, "x", "2026-12-20T20:00", "", "", ""] for f in "abde"]
    root = site(tmp_path, films, rows)
    (root / "posters").mkdir()
    (root / "posters" / "stale.webp").write_bytes(b"old")
    (root / "posters" / "stale.jpg").write_bytes(b"old")
    http = FakeHttp({"https://img.example/a.jpg": (200, jpeg()),
                     "https://img.example/b.jpg": (500, b""),
                     "https://img.example/d.html": (200, b"<html>hi</html>")})
    m = fetch_posters.run(root, http=http, today=date(2026, 12, 20), log=lambda *a: None)

    assert list(m["films"]) == ["a"]
    path = root / m["films"]["a"]
    with Image.open(path) as im:
        assert im.format == "WEBP" and im.size == (360, 540)
    assert not (root / "posters" / "stale.webp").exists()
    # The JPEG copy for link previews sits next to it; stale copies go with their posters.
    with Image.open(path.with_suffix(".jpg")) as im:
        assert im.format == "JPEG" and im.size == (360, 540)
    assert not (root / "posters" / "stale.jpg").exists()
    assert set(m["failed"]) == {"https://img.example/b.jpg", "https://img.example/d.html"}
    assert "https://img.example/c.jpg" not in http.calls
    assert json.loads((root / "data" / "posters.json").read_text()) == m

    # Next night: nothing is fetched again (the poster is kept, failures wait a week).
    http2 = FakeHttp({})
    fetch_posters.run(root, http=http2, today=date(2026, 12, 21), log=lambda *a: None)
    assert http2.calls == []
    # A week later the failures are retried.
    http3 = FakeHttp({})
    fetch_posters.run(root, http=http3, today=date(2026, 12, 28), log=lambda *a: None)
    assert sorted(http3.calls) == ["https://img.example/b.jpg", "https://img.example/d.html"]


def test_refuses_huge_images(tmp_path, monkeypatch):
    monkeypatch.setattr(fetch_posters, "PAUSE", 0)
    monkeypatch.setattr(fetch_posters.Image, "MAX_IMAGE_PIXELS", 1000)
    root = site(tmp_path, {"a": {"poster": "https://img.example/a.jpg"}}, [["a", "x", "2026-12-20T20:00", "", "", ""]])
    m = fetch_posters.run(root, http=FakeHttp({"https://img.example/a.jpg": (200, jpeg())}),
                          today=date(2026, 12, 20), log=lambda *a: None)
    assert m["films"] == {}


def test_still_becomes_poster_shaped_and_poster_wins(tmp_path, monkeypatch):
    monkeypatch.setattr(fetch_posters, "PAUSE", 0)
    wide = io.BytesIO()
    Image.new("RGB", (720, 405), (40, 200, 40)).save(wide, "JPEG")
    films = {"s": {"title": "S", "still": "https://img.example/s.jpg"},
             "p": {"title": "P", "poster": "https://img.example/p.jpg", "still": "https://img.example/x.jpg"}}
    root = site(tmp_path, films, [[f, "x", "2026-12-20T20:00", "", "", ""] for f in "sp"])
    http = FakeHttp({"https://img.example/s.jpg": (200, wide.getvalue()),
                     "https://img.example/p.jpg": (200, jpeg())})
    m = fetch_posters.run(root, http=http, today=date(2026, 12, 20), log=lambda *a: None)

    assert "https://img.example/x.jpg" not in http.calls          # a real poster beats a still
    assert m["sources"][m["films"]["s"]] == "https://img.example/s.jpg"
    assert m["films"]["s"] != fetch_posters.file_for("https://img.example/s.jpg")
    with Image.open(root / m["films"]["s"]) as im:
        assert im.size == (360, 540)
        middle, top = im.convert("RGB").getpixel((180, 270)), im.convert("RGB").getpixel((180, 10))
        assert middle[1] > 150 and top[1] < middle[1] * 0.6      # the still in the middle, darker around it
