"""timer/start-scan.php against a fake GitHub: once a night, in Dutch time, and loud when it fails."""
import json
import shutil
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "timer" / "start-scan.php"
pytestmark = pytest.mark.skipif(not shutil.which("php"), reason="needs PHP")
NIGHT = "2026-12-23T04:07:00Z"   # 05:07 Dutch winter time


@pytest.fixture
def timer(tmp_path):
    seen, state = [], {"runs": [], "start": 204, "list": 200, "status": {}}

    class GitHub(BaseHTTPRequestHandler):
        def answer(self, code, body=None):
            self.send_response(code)
            self.end_headers()
            if body is not None:
                self.wfile.write(json.dumps(body).encode())

        def do_GET(self):
            if self.path == "/status.json":
                assert not self.headers["Authorization"]   # the token goes to GitHub's API only
                seen.append(("STATUS",))
                return self.answer(200, state["status"])
            seen.append(("GET", parse_qs(urlparse(self.path).query)["created"][0], self.headers["Authorization"]))
            self.answer(state["list"], {"workflow_runs": state["runs"]})

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            ref = body["ref"]
            seen.append(("POST", ref, self.headers["Authorization"], *([body["inputs"]] if "inputs" in body else [])))
            self.answer(422 if state["start"] == 204 and ref != "main" else state["start"])

        def log_message(self, *a):
            pass

    server = HTTPServer(("127.0.0.1", 0), GitHub)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    shutil.copy(SCRIPT, tmp_path)
    (tmp_path / "bioscoopradar-github-token.txt").write_text("test-token\n")

    def run(now=NIGHT, *args, **changes):
        state.update(changes)
        seen.clear()
        r = subprocess.run(["php", str(tmp_path / SCRIPT.name), *args], capture_output=True, text=True, timeout=30,
                           env={"PATH": "/usr/bin:/bin:/usr/local/bin", "BIOSCOOPRADAR_TEST_NOW": now, "NO_PROXY": "*",
                                "BIOSCOOPRADAR_TEST_API": f"http://127.0.0.1:{server.server_port}"})
        assert "test-token" not in r.stdout + r.stderr
        return r.returncode, r.stdout, list(seen)

    run.folder = tmp_path
    yield run
    server.shutdown()


def test_starts_once_a_night(timer):
    assert timer() == (0, "", [("GET", ">=2026-12-23T02:00:00Z", "Bearer test-token"), ("POST", "main", "Bearer test-token")])
    assert [s[0] for s in timer(runs=[{"conclusion": None}])[2]] == ["GET"]   # running
    for run in ({"conclusion": "success"}, {"conclusion": "failure"}):   # done, failed: only looks whether the board was offline
        assert [s[0] for s in timer(runs=[run])[2]] == ["GET", "STATUS"]
    assert len(timer(runs=[{"conclusion": "cancelled"}])[2]) == 2


def test_dutch_hours_in_winter_and_summer(timer):
    for now, starts in (("2026-12-23T03:59:00Z", False), ("2026-12-23T08:07:00Z", True), ("2026-12-23T09:07:00Z", False),
                        ("2027-07-01T03:07:00Z", True), ("2027-07-01T02:07:00Z", False)):
        assert any(s[0] == "POST" for s in timer(now)[2]) == starts, now


def test_reads_pathe_again_when_the_home_board_was_offline(timer):
    def status(updated="2026-12-23T05:10:00Z", **pathe):
        return {"updatedAt": updated, "sources": {"pathe": pathe}}
    noon, done = "2026-12-23T11:07:00Z", [{"conclusion": "failure"}]
    code, out, seen = timer(noon, runs=done, status=status(boardOffline=True))
    assert (code, out) == (0, "") and seen[-1] == ("POST", "main", "Bearer test-token", {"again": "pathe"})
    for quiet in (status(boardOffline=True, retries=2), status(), status("2026-12-22T05:10:00Z", boardOffline=True), {}):
        code, out, seen = timer(noon, status=quiet)
        assert (code, out, seen[-1]) == (0, "", ("STATUS",)), quiet
    # not at night, and not while something runs
    assert not timer("2026-12-23T21:07:00Z", status=status(boardOffline=True))[2]
    assert [s[0] for s in timer(noon, runs=[{"conclusion": None}, *done])[2]] == ["GET"]


def test_check_starts_nothing(timer):
    code, out, seen = timer(NIGHT, "check")
    assert code == 0 and "All good" in out and [s[1] for s in seen] == ["timer-check-no-such-branch"]
    code, out, _ = timer(NIGHT, "check", start=403)
    assert code == 1 and "Actions: Read and write" in out


def test_says_what_is_wrong(timer):
    code, out, _ = timer(list=401)
    assert code == 1 and "expired" in out
    code, out, _ = timer(list=200, start=403)
    assert code == 1 and "may not start" in out
    (timer.folder / "bioscoopradar-github-token.txt").unlink()
    code, out, seen = timer()
    assert code == 1 and "no token" in out and not seen
