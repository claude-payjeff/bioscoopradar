"""The star tip, the hidden-cinemas count and the promise line. Runs tools/check_home_hints.js
in Chromium. Skipped where Node or Playwright is missing."""
import functools
import http.server
import subprocess
import threading
from pathlib import Path

import pytest

from tests.test_mobile_layout import _playwright_available

ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.skipif(not _playwright_available(), reason="needs Node with Playwright")
def test_home_hints():
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(ROOT))
    handler.log_message = lambda *args: None
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        run = subprocess.run(["node", str(ROOT / "tools" / "check_home_hints.js"), f"http://127.0.0.1:{server.server_port}"],
                             capture_output=True, text=True, timeout=120)
    finally:
        server.shutdown()
    assert run.returncode == 0, run.stdout + run.stderr
