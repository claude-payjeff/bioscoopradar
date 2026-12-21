"""Keep small copies of film posters on our own site: posters/<hash>.webp.

The cinemas' sources give a poster URL for most films (data/schedule.json, films[*].poster).
The site loads nothing from other servers (see the privacy page and the Content-Security-Policy),
so instead of linking to those images, this script downloads each poster once, shrinks it to
360 px wide and saves it as WebP (about 25 kB). Posters of films that are no longer listed are deleted.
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
from PIL import Image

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


def file_for(src: str) -> str:
    # The size is part of the name, so changing WIDTH replaces every poster (and browsers fetch the new ones).
    return f"{POSTER_DIR}/{hashlib.sha1(f'{src}|{WIDTH}'.encode()).hexdigest()[:16]}.webp"


def shrink(data: bytes) -> bytes:
    """Decode an image (JPEG, PNG or WebP only), resize it and encode it as WebP without metadata."""
    with Image.open(io.BytesIO(data)) as im:
        if im.format not in ("JPEG", "PNG", "WEBP"):
            raise ValueError(f"not a JPEG, PNG or WebP image ({im.format})")
        im.load()
        if im.width < 60 or im.height < 60:
            raise ValueError(f"too small ({im.width}x{im.height})")
        im = im.convert("RGB")
        im.thumbnail((WIDTH, MAX_HEIGHT), Image.LANCZOS)
        out = io.BytesIO()
        im.save(out, "WEBP", quality=70, method=6)
        return out.getvalue()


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


def wanted_posters(schedule: dict) -> dict:
    """Film id -> poster URL, for films that have a screening."""
    listed = {row[0] for row in schedule.get("screenings", []) if row}
    out = {}
    for fid, film in (schedule.get("films") or {}).items():
        src = (film.get("poster") or "").strip()
        if fid in listed and src.startswith(("https://", "http://")):
            out[fid] = src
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
    for fid, src in sorted(wanted_posters(schedule).items()):
        name = file_for(src)
        if not (root / name).exists():
            if src in failed or new >= MAX_NEW:
                continue
            new += 1
            try:
                (root / name).write_bytes(shrink(download(http, src)))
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
