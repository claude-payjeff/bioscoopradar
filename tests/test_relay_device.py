"""Relay device rules that need no mailbox: the allowlist, per-site headers and answer size."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "relay" / "device"))
import relay  # noqa: E402

KINEPOLIS = "https://kinepolisweb-programmation.kinepolis.com/api/Programmation/NL/NL/WWW/Cinema/KinepolisNetherlands"


def test_allowlist_has_pathe_and_the_kinepolis_programme_only():
    assert relay.is_allowed("https://www.pathe.nl/api/cinemas", relay.ALLOWED)
    assert relay.is_allowed(KINEPOLIS, relay.ALLOWED)
    for url in ("https://kinepolisweb-programmation.kinepolis.com/api/Login", "https://kinepolis.nl/",
                "https://kinepolisweb-programmation.kinepolis.com.evil.example/api/Programmation/x",
                "http://192.168.1.1/", KINEPOLIS + "/../../x"):
        assert not relay.is_allowed(url, relay.ALLOWED), url


def test_answer_size_is_capped_by_free_flash(monkeypatch):
    monkeypatch.setattr(relay, "flash_free", lambda path: None)
    assert relay.body_limit("www.pathe.nl", "/spool.bin") == relay.MAX_BODY
    assert relay.body_limit("kinepolisweb-programmation.kinepolis.com", "/spool.bin") == 4_000_000
    monkeypatch.setattr(relay, "flash_free", lambda path: 1_500_000)
    assert relay.body_limit("kinepolisweb-programmation.kinepolis.com", "/spool.bin") == 1_500_000 - 65536


class FakeConn:
    seen = []

    def __init__(self, tls, host, port):
        self.host = host

    def request(self, method, path, headers, sink=None, limit=None):
        FakeConn.seen.append((self.host, dict(headers), limit))
        sink(b"{}")
        return 200

    def close(self):
        pass


class FakeSpool:
    def __init__(self):
        self.records = []

    def mark(self):
        return len(self.records)

    def add(self, job_id, part, last, status, data):
        self.records.append((job_id, status, bytes(data)))

    def rollback(self, mark):
        del self.records[mark:]


def test_kinepolis_gets_its_own_site_headers_and_pathe_does_not(monkeypatch, tmp_path):
    monkeypatch.setattr(relay, "Conn", FakeConn)
    monkeypatch.setattr(relay, "flash_free", lambda path: None)
    r = relay.Relay("https://mailbox.example/index.php", "k" * 24, spool_path=str(tmp_path / "s.bin"))
    spool = FakeSpool()
    r.fetch_into({}, {"id": 1, "url": KINEPOLIS}, spool)
    r.fetch_into({}, {"id": 2, "url": "https://www.pathe.nl/api/cinemas"}, spool)
    (k_host, k_headers, k_limit), (p_host, p_headers, p_limit) = FakeConn.seen[-2:]
    assert k_headers["Referer"] == "https://kinepolis.nl/" and k_headers["Origin"] == "https://kinepolis.nl"
    assert "Referer" not in p_headers and k_limit == 4_000_000 and p_limit == relay.MAX_BODY
    assert [rec[:2] for rec in spool.records] == [(1, 200), (2, 200)]
