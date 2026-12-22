"""Ways to fetch many JSON URLs from one site: directly, or through the home relay.

Both return {path: Reply}. Adapters fetch in phases (first the lists, then
the details those lists name), so the relay needs only a few round trips.
"""
from __future__ import annotations

import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone

import requests

from .common import PoliteSession


@dataclass
class Reply:
    status: int = 0          # HTTP status; 0 = no answer
    body: bytes | str = b""
    error: str = ""

    def json(self):
        """Parsed body; None for 404; raises for anything else that isn't a 200 with JSON."""
        if self.status == 404:
            return None
        if self.status != 200:
            raise RuntimeError(self.error or f"HTTP {self.status}: {str(self.body)[:120]}")
        return json.loads(self.body)


class DirectFetcher:
    """Plain HTTPS from wherever this runs, a few requests at a time."""

    def __init__(self, base: str, workers: int = 3, min_interval: float = 0.2, max_failure_streak: int = 25):
        self.base = base
        self.http = PoliteSession(min_interval=min_interval)
        self.workers = workers
        self.max_failure_streak = max_failure_streak
        self.via = "direct"

    @property
    def count(self):
        return self.http.count

    def get_many(self, paths: list[str]) -> dict[str, Reply]:
        streak = {"n": 0}

        def one(path):
            # Stop after a long run of failures (blocked or down) rather than
            # sending thousands of requests that will all fail.
            if streak["n"] >= self.max_failure_streak:
                return path, Reply(error=f"skipped after {self.max_failure_streak} failures in a row")
            try:
                r = self.http.get(self.base + path)
                reply = Reply(r.status_code, r.content)
            except Exception as e:  # noqa: BLE001
                reply = Reply(error=f"{type(e).__name__}: {e}")
            streak["n"] = 0 if reply.status in (200, 404) else streak["n"] + 1
            return path, reply

        unique = list(dict.fromkeys(paths))
        with ThreadPoolExecutor(max_workers=self.workers) as pool:
            return dict(pool.map(one, unique))


LARGE_AT_ONCE = 5   # cinema programmes the home board fetches in one go, see RelayFetcher.get_large


class RelayError(RuntimeError):
    pass


class RelayFetcher:
    """Through the mailbox (relay/mailbox/index.php) and the device on a home connection."""

    def __init__(self, base: str, mailbox_url: str, client_key: str, budget_s: float = 70 * 60,
                 poll_s: float = 10, device_grace_s: float = 900, session: requests.Session | None = None):
        self.base = base
        self.mailbox = mailbox_url
        self.key = client_key
        self.deadline = time.monotonic() + budget_s
        self.poll_s = poll_s
        self.device_grace_s = device_grace_s
        self.http = session or requests.Session()
        self.http.headers.update({"X-Relay-Key": client_key, "User-Agent": "bioscoopradar-scraper"})
        self.count = 0
        self.via = "relay"
        self.batches = 0

    def _call(self, method, action, **kw):
        params = {"action": action, **kw.pop("params", {})}
        for attempt in range(3):
            try:
                r = self.http.request(method, self.mailbox, params=params, timeout=60, **kw)
                if r.status_code == 200:
                    return r
                # The web host answers 429 now and then when calls come quickly: wait and ask again.
                if r.status_code in (429, 502, 503, 504) and attempt < 2:
                    time.sleep(float(r.headers.get("Retry-After") or 0) or 5 * (attempt + 1))
                    continue
                raise RelayError(f"mailbox {action}: HTTP {r.status_code} {r.text[:200]}")
            except requests.RequestException as e:
                if attempt == 2:
                    raise RelayError(f"mailbox {action}: {e}") from e
                time.sleep(5 * (attempt + 1))

    def get_many(self, paths: list[str]) -> dict[str, Reply]:
        unique = list(dict.fromkeys(paths))
        if not unique:
            return {}
        self.batches += 1
        batch = datetime.now(timezone.utc).strftime("b%Y%m%d%H%M%S") + f"-{self.batches}"
        by_url = {self.base + p: p for p in unique}
        self._call("POST", "enqueue", json={"batch": batch, "urls": list(by_url)})
        self.count += len(unique)
        started = time.monotonic()
        last_done, last_progress = -1, started
        try:
            while True:
                st = self._call("GET", "status", params={"batch": batch}).json()
                if st["done"] != last_done:
                    print(f"    relay batch {batch}: {st['done']}/{st['total']} done", flush=True)
                    last_done, last_progress = st["done"], time.monotonic()
                if st["done"] >= st["total"]:
                    break
                seen_ago = None if st.get("device_seen") is None else st["now"] - st["device_seen"]
                stalled = time.monotonic() - last_progress
                # Giving up keeps what has arrived: the missing paths come back
                # as errors, the rest as normal answers.
                if stalled > self.device_grace_s and (seen_ago is None or seen_ago > self.device_grace_s):
                    when = "never" if seen_ago is None else f"{int(seen_ago // 60)} min ago"
                    return self._collect(batch, by_url, f"relay device offline (last seen {when})")
                if time.monotonic() > self.deadline:
                    return self._collect(batch, by_url, "relay time budget used up")
                time.sleep(self.poll_s)
            return self._collect(batch, by_url)
        finally:
            try:
                self._call("POST", "clear", params={"batch": batch})
            except RelayError:
                pass

    def get_large(self, paths: list[str]) -> dict[str, Reply]:
        """get_many for big answers, a few at a time. The board takes up to 25 requests and keeps the
        answers on its flash until it has them all: 25 cinema programmes (about 1.8 MB, Dec 2026) don't
        fit, and then it tries the same 25 again and again. Five are about 360 KB."""
        unique = list(dict.fromkeys(paths))
        out: dict[str, Reply] = {}
        for i in range(0, len(unique), LARGE_AT_ONCE):
            got = self.get_many(unique[i:i + LARGE_AT_ONCE])
            out.update(got)
            if not any(r.status for r in got.values()):   # the board has gone quiet: don't wait for the rest
                why = next(iter(got.values())).error
                out.update({p: Reply(error=why) for p in unique if p not in out})
                break
        return out

    def _collect(self, batch, by_url, gave_up: str = "") -> dict[str, Reply]:
        out, after = {}, 0
        while True:
            r = self._call("GET", "results", params={"batch": batch, "after": after})
            lines = [ln for ln in r.text.splitlines() if ln.strip()]
            if not lines:
                break
            for ln in lines:
                row = json.loads(ln)
                after = max(after, row["id"])
                path = by_url.get(row["url"])
                if path is None:
                    continue
                status = int(row["status"])
                out[path] = Reply(status, row["body"].encode("utf-8"),
                                  "" if status else (row["body"] or "device error")[:200])
        missing = [path for path in by_url.values() if path not in out]
        if gave_up:
            print(f"    relay batch {batch}: {gave_up}; keeping {len(out)} answers, {len(missing)} missing",
                  flush=True)
        for path in missing:
            out[path] = Reply(error=gave_up or "no answer from relay")
        return out


def make_fetcher(base: str, **direct_kw):
    """The relay when RELAY_URL and RELAY_CLIENT_KEY are set (GitHub secrets), else direct."""
    url, key = os.environ.get("RELAY_URL", "").strip(), os.environ.get("RELAY_CLIENT_KEY", "").strip()
    if url and key:
        return RelayFetcher(base, url, key)
    return DirectFetcher(base, **direct_kw)
