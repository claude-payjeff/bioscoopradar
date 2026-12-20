"""The site must not scroll sideways on phones. Runs tools/check_mobile_overflow.js in
Chromium with iPhone and iPad screen sizes; skipped where Node or Playwright is missing."""
import functools
import http.server
import shutil
import subprocess
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _playwright_available() -> bool:
    if not shutil.which("node"):
        return False
    return subprocess.run(["node", "-e", "require('playwright')"], capture_output=True).returncode == 0


@pytest.mark.skipif(not _playwright_available(), reason="needs Node with Playwright")
def test_no_sideways_scrolling_on_phones():
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(ROOT))
    handler.log_message = lambda *args: None
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        # The film and cinema pages with the longest names: the likeliest to be too wide.
        films = sorted((ROOT / "film").glob("*/index.html"), key=lambda p: (-len(p.parent.name), p.parent.name))[:1]
        cinemas = sorted((ROOT / "bioscoop").glob("*/*/index.html"), key=lambda p: (-len(p.parent.name), p.parent.name))[:1]
        extra = [f"/{p.parent.relative_to(ROOT).as_posix()}/" for p in films + cinemas]
        run = subprocess.run(["node", str(ROOT / "tools" / "check_mobile_overflow.js"), f"http://127.0.0.1:{server.server_port}", *extra],
                             capture_output=True, text=True, timeout=300)
    finally:
        server.shutdown()
    assert run.returncode == 0, run.stdout + run.stderr
