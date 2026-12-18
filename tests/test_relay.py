"""End-to-end test of the home relay, all on localhost:

    RelayFetcher (scraper)  ->  PHP mailbox (php -S)  <-  device relay.py  ->  fake "Pathé" (HTTPS)

The device runs under this Python by default; set MICROPYTHON=/path/to/micropython
to run the device code under MicroPython's Unix port instead. Skipped when php
or openssl is missing.
"""
import http.server
import json
import os
import shutil
import socket
import ssl
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).parent / "fixtures" / "pathe"
DEVICE_DIR = ROOT / "relay" / "device"
CLIENT_KEY = "client-key-0123456789abcdef"
DEVICE_KEY = "device-key-0123456789abcdef"
BIG = (b'{"big":"' + b"x" * 300_000 + b'"}')

def _php_has_sqlite():
    if not shutil.which("php"):
        return False
    out = subprocess.run(["php", "-m"], capture_output=True, text=True).stdout.lower()
    return "pdo_sqlite" in out


pytestmark = pytest.mark.skipif(not _php_has_sqlite() or not shutil.which("openssl"),
                                reason="needs php with pdo_sqlite, and openssl")


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_port(port, timeout=10):
    end = time.time() + timeout
    while time.time() < end:
        try:
            socket.create_connection(("127.0.0.1", port), 0.2).close()
            return
        except OSError:
            time.sleep(0.05)
    raise RuntimeError(f"port {port} did not open")


def upstream_routes():
    routes = {
        "/api/cinemas": (FIX / "cinemas.json").read_bytes(),
        "/api/shows": (FIX / "shows.json").read_bytes(),
        "/api/cinema/pathe-helmond/shows": (FIX / "cinema-pathe-helmond.json").read_bytes(),
        "/api/big": BIG,
    }
    for f in FIX.glob("*__*__*.json"):
        show, cinema, day = f.stem.split("__")
        routes[f"/api/show/{show}/showtimes/{cinema}/{day}"] = f.read_bytes()
    return routes


class Upstream(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"  # keep-alive, like the real site
    routes: dict = {}
    seen: list = []

    def log_message(self, *a):
        pass

    def do_GET(self):
        Upstream.seen.append((self.path, self.headers.get("User-Agent", "")))
        body = Upstream.routes.get(self.path)
        if body is None:
            body, code = b'{"error":"not found"}', 404
        else:
            code = 200
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        if self.path.endswith("/big") or "helmond/shows" in self.path:
            # chunked, as many servers send it
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            for i in range(0, len(body), 7000):
                piece = body[i:i + 7000]
                self.wfile.write(b"%x\r\n%s\r\n" % (len(piece), piece))
            self.wfile.write(b"0\r\n\r\n")
        else:
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("relay")
    # fake Pathé over HTTPS with a self-signed certificate
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1", "-subj", "/CN=127.0.0.1",
                    "-keyout", str(tmp / "key.pem"), "-out", str(tmp / "cert.pem")], check=True, capture_output=True)
    up_port = free_port()
    Upstream.routes = upstream_routes()
    server = http.server.ThreadingHTTPServer(("127.0.0.1", up_port), Upstream)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(tmp / "cert.pem", tmp / "key.pem")
    server.socket = ctx.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"https://127.0.0.1:{up_port}/api"

    # the mailbox under PHP's built-in server
    mb = tmp / "mailbox"
    mb.mkdir()
    shutil.copy(ROOT / "relay" / "mailbox" / "index.php", mb / "index.php")
    (mb / "config.php").write_text(
        "<?php return " + "['client_key' => '%s', 'device_key' => '%s', 'db_path' => '%s', "
        "'allowed_prefixes' => ['%s/', 'https://127.0.0.1:%d/secret/']];" % (CLIENT_KEY, DEVICE_KEY, tmp / "q.sqlite", base, up_port))
    mb_port = free_port()
    php = subprocess.Popen(["php", "-S", f"127.0.0.1:{mb_port}", "-t", str(mb)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    wait_port(mb_port)
    yield {"base": base, "mailbox": f"http://127.0.0.1:{mb_port}/index.php", "tmp": tmp, "up_port": up_port}
    php.terminate()
    server.shutdown()


@pytest.fixture()
def device(env):
    """Runs the device loop until the test ends."""
    allowed = (env["base"] + "/",)
    spool = str(env["tmp"] / "spool.bin")
    micropython = os.environ.get("MICROPYTHON")
    if micropython:
        script = env["tmp"] / "run_device.py"
        script.write_text(
            "import sys, time\nsys.path.insert(0, %r)\nimport relay\nrelay.GAP = 0.01\n"
            "r = relay.Relay(%r, %r, spool_path=%r, allowed=%r)\n"
            "while True:\n    w = r.round()\n    if w:\n        time.sleep(0.2)\n"
            % (str(DEVICE_DIR), env["mailbox"], DEVICE_KEY, spool, allowed))
        proc = subprocess.Popen([micropython, str(script)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        yield
        proc.kill()
        print(proc.stdout.read().decode()[-2000:])
        return
    sys.path.insert(0, str(DEVICE_DIR))
    import relay  # noqa: E402
    relay.GAP = 0.01
    stop = threading.Event()
    r = relay.Relay(env["mailbox"], DEVICE_KEY, spool_path=spool, allowed=allowed)

    def loop():
        while not stop.is_set():
            if r.round():
                stop.wait(0.2)

    t = threading.Thread(target=loop, daemon=True)
    t.start()
    yield
    stop.set()
    t.join(10)


def fetcher(env, **kw):
    from scraper.fetchers import RelayFetcher
    kw = {"poll_s": 0.2, "device_grace_s": 20, **kw}
    return RelayFetcher(env["base"], env["mailbox"], CLIENT_KEY, **kw)


def test_mailbox_rejects_bad_keys_and_urls(env):
    import requests
    r = requests.get(env["mailbox"], params={"action": "status", "batch": "x"}, headers={"X-Relay-Key": DEVICE_KEY})
    assert r.status_code == 403  # device key can't use client actions
    r = requests.get(env["mailbox"], params={"action": "take"}, headers={"X-Relay-Key": CLIENT_KEY})
    assert r.status_code == 403  # and the other way round
    r = requests.post(env["mailbox"], params={"action": "enqueue"}, headers={"X-Relay-Key": CLIENT_KEY},
                      json={"batch": "x", "urls": ["https://evil.example/api/x"]})
    assert r.status_code == 400 and "not allowed" in r.text


def test_relay_round_trip(env, device):
    f = fetcher(env)
    replies = f.get_many(["/cinemas", "/shows", "/big", "/cinema/pathe-helmond/shows", "/nope"])
    assert replies["/cinemas"].json() == json.loads((FIX / "cinemas.json").read_bytes())
    assert replies["/shows"].json() == json.loads((FIX / "shows.json").read_bytes())
    assert replies["/big"].body == BIG  # 300 KB: bigger than the device's RAM, chunked upstream
    assert replies["/cinema/pathe-helmond/shows"].json()["shows"]
    assert replies["/nope"].status == 404 and replies["/nope"].json() is None
    # the allowed site gets the scraper's browser string (Pathe blocks others)
    from scraper.common import BROWSER_HEADERS
    assert all(ua == BROWSER_HEADERS["User-Agent"] for _, ua in Upstream.seen)


def test_device_allowlist_is_enforced_on_the_device(env, device):
    from scraper.fetchers import RelayFetcher
    # The mailbox allows /secret/ (as if it were misconfigured); the device must still refuse it.
    f = RelayFetcher(f"https://127.0.0.1:{env['up_port']}/secret", env["mailbox"], CLIENT_KEY, poll_s=0.2)
    reply = f.get_many(["/x"])["/x"]
    assert reply.status == 0 and "allowlist" in reply.error
    assert not any(p.startswith("/secret") for p, _ in Upstream.seen)


def test_pathe_adapter_through_relay(env, device, monkeypatch):
    from scraper.adapters import pathe
    monkeypatch.setattr(pathe, "window", lambda: ["2026-09-13", "2026-09-14"])
    res = pathe.fetch(fetcher(env))
    assert res.via == "relay"
    assert len(res.cinemas) == 31
    assert res.films and res.screenings
    helmond = [s for s in res.screenings if s.cinema == "pathe-helmond"]
    assert any(s.version == "NL" for s in helmond) and any(s.version == "OV" for s in helmond)
    assert res.errors == []


def test_relay_keeps_nothing_but_errors_when_no_device_answers(env):
    # No device running: once the grace period passes, every path comes back as
    # an error instead of the whole batch raising (answers that did arrive are kept).
    f = fetcher(env, device_grace_s=1)
    replies = f.get_many(["/cinemas", "/shows"])
    assert set(replies) == {"/cinemas", "/shows"}
    assert all(r.status == 0 and "offline" in r.error for r in replies.values())
