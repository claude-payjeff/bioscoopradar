"""Keep small copies of film posters on our own site: posters/<hash>.webp.

The cinemas' sources give a poster URL for most films (data/schedule.json, films[*].poster).
The site loads nothing from other servers (see the privacy page and the Content-Security-Policy),
so instead of linking to those images, this script downloads each poster once, shrinks it to
360 px wide and saves it as WebP (about 25 kB). Posters of films that are no longer listed are deleted.
Films with no poster anywhere may have a still (films[*].still, a wide picture from the film): it is
fitted into the same poster shape, on a blurred and darkened copy of itself.
Next to each one, posters/<hash>.jpg is the same poster as JPEG: the preview picture when a film page
is shared (WhatsApp and some other apps show no WebP previews).

data/posters.json:
  films:   film id -> "posters/<hash>.webp" (what the page reads)
  sources: "posters/<hash>.webp" -> the URL it came from
  failed:  URL -> date of the last failed download (retried after a week)

Run after the scrape: python tools/fetch_posters.py
"""
import hashlib
import io
import json
import sys
import time
from datetime import date, timedelta
from pathlib import Path

import requests
from PIL import Image, ImageEnhance, ImageFilter, ImageOps

ROOT = Path(__file__).resolve().parent.parent
POSTER_DIR = "posters"
WIDTH = 360                    # shown at up to 180 CSS px (computers), so sharp on 2x screens
MAX_HEIGHT = 600
MAX_BYTES = 10 * 1024 * 1024
MAX_NEW = 400                  # downloads per run, so a first run or a bad night stays bounded
RETRY_AFTER = timedelta(days=7)
PAUSE = 0.3                    # seconds between downloads
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; bioscoopradar/0.2; +https://bioscoopradar.nl)",
           "Accept": "image/webp,image/jpeg,image/png,image/*;q=0.8"}

Image.MAX_IMAGE_PIXELS = 40_000_000   # refuse decompression bombs


def file_for(src: str, still: bool = False) -> str:
    # The size is part of the name, so changing WIDTH replaces every poster (and browsers fetch the new ones).
    key = f"{src}|{WIDTH}" + ("|still" if still else "")
    return f"{POSTER_DIR}/{hashlib.sha1(key.encode()).hexdigest()[:16]}.webp"


def _open(data: bytes) -> Image.Image:
    """Decode an image (JPEG, PNG or WebP only) as RGB."""
    with Image.open(io.BytesIO(data)) as im:
        if im.format not in ("JPEG", "PNG", "WEBP"):
            raise ValueError(f"not a JPEG, PNG or WebP image ({im.format})")
        im.load()
        if im.width < 60 or im.height < 60:
            raise ValueError(f"too small ({im.width}x{im.height})")
        return im.convert("RGB")


def _webp(im: Image.Image) -> bytes:
    out = io.BytesIO()
    im.save(out, "WEBP", quality=70, method=6)   # no metadata
    return out.getvalue()


def shrink(data: bytes) -> bytes:
    """Resize a poster and encode it as WebP."""
    im = _open(data)
    im.thumbnail((WIDTH, MAX_HEIGHT), Image.LANCZOS)
    return _webp(im)


def from_still(data: bytes) -> bytes:
    """A wide still as a 2:3 picture: the still across the middle (its sides trimmed to 4:3 at most,
    so it stays large in small thumbnails), on a blurred, darkened copy of itself. Cropping all the
    way to 2:3 would cut people off. Stills that are already tall are simply cropped to 2:3."""
    im = _open(data)
    height = WIDTH * 3 // 2
    if im.width * 3 <= im.height * 2:
        return _webp(ImageOps.fit(im, (WIDTH, height), Image.LANCZOS))
    back = ImageOps.fit(im, (WIDTH // 4, height // 4), Image.LANCZOS).filter(ImageFilter.GaussianBlur(4))
    back = ImageEnhance.Brightness(back.resize((WIDTH, height), Image.BILINEAR)).enhance(0.45)
    if im.width * 3 > im.height * 4:
        im = ImageOps.fit(im, (im.height * 4 // 3, im.height), Image.LANCZOS)
    front = im.resize((WIDTH, round(im.height * WIDTH / im.width)), Image.LANCZOS)
    back.paste(front, (0, (height - front.height) // 2))
    return _webp(back)


def preview_for(name: str) -> str:
    """posters/<hash>.webp -> posters/<hash>.jpg"""
    return name[:-len(".webp")] + ".jpg"


def make_preview(webp: Path) -> None:
    """Write the JPEG copy of a poster (for link previews), unless it is already there."""
    target = webp.with_suffix(".jpg")
    if target.exists():
        return
    with Image.open(webp) as im:
        im.convert("RGB").save(target, "JPEG", quality=80, optimize=True, progressive=True)


def download(http: requests.Session, url: str) -> bytes:
    with http.get(url, timeout=20, stream=True) as r:
        r.raise_for_status()
        data = b""
        for chunk in r.iter_content(64 * 1024):
            data += chunk
            if len(data) > MAX_BYTES:
                raise ValueError("larger than 10 MB")
        return data


def _url(value) -> str:
    value = (value or "").strip()
    return value if value.startswith(("https://", "http://")) else ""


def wanted_posters(schedule: dict) -> dict:
    """Film id -> (picture URL, is it a still), for films that have a screening. A poster wins."""
    listed = {row[0] for row in schedule.get("screenings", []) if row}
    out = {}
    for fid, film in (schedule.get("films") or {}).items():
        if fid not in listed:
            continue
        if poster := _url(film.get("poster")):
            out[fid] = (poster, False)
        elif still := _url(film.get("still")):
            out[fid] = (still, True)
    return out


def run(root: Path = ROOT, http=None, today: date = None, log=print) -> dict:
    root = Path(root)
    today = today or date.today()
    schedule = json.loads((root / "data" / "schedule.json").read_text())
    manifest_path = root / "data" / "posters.json"
    try:
        old = json.loads(manifest_path.read_text())
    except (FileNotFoundError, ValueError):
        old = {}
    failed = {u: d for u, d in (old.get("failed") or {}).items()
              if date.fromisoformat(d) > today - RETRY_AFTER}
    http = http or requests.Session()
    http.headers.update(HEADERS)
    (root / POSTER_DIR).mkdir(exist_ok=True)

    films, sources, new, errors = {}, {}, 0, 0
    for fid, (src, still) in sorted(wanted_posters(schedule).items()):
        name = file_for(src, still)
        if not (root / name).exists():
            if src in failed or new >= MAX_NEW:
                continue
            new += 1
            try:
                data = download(http, src)
                (root / name).write_bytes(from_still(data) if still else shrink(data))
            except Exception as e:  # one bad image never stops the rest
                errors += 1
                failed[src] = today.isoformat()
                log(f"  {fid}: {type(e).__name__}: {str(e)[:120]}")
                continue
            finally:
                time.sleep(PAUSE)
        films[fid] = name
        sources[name] = src

    for name in sources:
        try:
            make_preview(root / name)
        except Exception as e:  # a missing preview only means a plainer link preview
            log(f"  preview {name}: {type(e).__name__}: {str(e)[:120]}")

    removed = 0
    keep = set(sources) | {preview_for(name) for name in sources}
    for path in [*(root / POSTER_DIR).glob("*.webp"), *(root / POSTER_DIR).glob("*.jpg")]:
        if f"{POSTER_DIR}/{path.name}" not in keep:
            path.unlink()
            removed += 1

    manifest = {"films": films, "sources": dict(sorted(sources.items())), "failed": dict(sorted(failed.items()))}
    text = json.dumps(manifest, ensure_ascii=False, indent=1) + "\n"
    if not manifest_path.exists() or manifest_path.read_text() != text:
        manifest_path.write_text(text)
    log(f"Posters: {len(films)} films, {new - errors} downloaded, {errors} failed, {removed} removed")
    return manifest


if __name__ == "__main__":
    run()
    sys.exit(0)
