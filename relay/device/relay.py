# Bioscoopradar relay: fetches allow-listed URLs from a home connection.
#
# Runs on an ESP32-C3 with MicroPython (main.py starts it), and also under
# normal Python for testing. The device only ever connects outward:
#
#   1. ask the mailbox (on payjeff.com) for a few jobs        -> ?action=take
#   2. fetch them from the allow-listed site, one kept-alive connection,
#      spooling the answers to flash (bodies can be bigger than RAM)
#   3. upload the spooled answers to the mailbox in parts     -> ?action=put
#
# Only one TLS connection is open at a time, so it fits in the C3's memory.
# The allowlist is hard-coded here on purpose: whatever the mailbox asks, the
# device never fetches anything else (nothing on your home network, either).

import gc
import json
import socket
import time

try:
    import ssl
except ImportError:  # pragma: no cover
    import ussl as ssl

VERSION = "1.3"
ALLOWED = ("https://www.pathe.nl/api/",
           "https://kinepolisweb-programmation.kinepolis.com/api/Programmation/")
# Extra headers per site: the ones the site's own web page sends with its API calls.
SITE_HEADERS = {
    "kinepolisweb-programmation.kinepolis.com": {"Origin": "https://kinepolis.nl", "Referer": "https://kinepolis.nl/"},
}
# Bigger answers allowed per site (Kinepolis sends the whole country at once).
# Never more than the flash has free for the spool, see body_limit().
SITE_MAX_BODY = {"kinepolisweb-programmation.kinepolis.com": 4_000_000}
# Sent to the mailbox, which is ours.
USER_AGENT = "Mozilla/5.0 (compatible; bioscoopradar-relay/" + VERSION + "; +https://github.com/claude-payjeff/bioscoopradar)"
# Sent to the allowed site: the same browser string the scraper sends when it
# fetches directly (scraper/common.py). Pathe's firewall answers 403 to
# "compatible; ..." and curl strings, even from a home connection.
FETCH_USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
TAKE = 25               # jobs per round
PART = 8192             # bytes per uploaded part
POST_MAX = 32768        # bytes per upload request
MAX_BODY = 2_000_000    # refuse bigger answers (protects the flash)
GAP = 0.25              # seconds between requests to the same site
TIMEOUT = 30


def log(*args):
    print("[relay]", *args)


try:  # MicroPython's millisecond ticks wrap around; ticks_diff handles that
    _ticks, _diff = time.ticks_ms, time.ticks_diff
except AttributeError:
    def _ticks():
        return int(time.monotonic() * 1000)

    def _diff(a, b):
        return a - b


def since(t0):
    """Seconds since the _ticks() value t0."""
    return _diff(_ticks(), t0) / 1000


def parse_url(url):
    if url.startswith("https://"):
        tls, rest, port = True, url[8:], 443
    elif url.startswith("http://"):
        tls, rest, port = False, url[7:], 80
    else:
        raise ValueError("bad url")
    slash = rest.find("/")
    hostport, path = (rest, "/") if slash < 0 else (rest[:slash], rest[slash:])
    host = hostport
    if ":" in hostport:
        host, p = hostport.split(":", 1)
        port = int(p)
    return tls, host, port, path


def is_allowed(url, allowed):
    if len(url) > 500 or ".." in url or "@" in url or " " in url or "\r" in url or "\n" in url:
        return False
    for prefix in allowed:
        if url.startswith(prefix):
            return True
    return False


class HttpError(Exception):
    pass


def flash_free(path):
    """Free bytes on the file system that holds path, or None if unknown."""
    try:
        import os
        st = os.statvfs(path.rsplit("/", 1)[0] or "/")
        return st[0] * st[3]
    except Exception:
        return None


def body_limit(host, spool_path):
    """Largest answer to accept from host: its own limit, capped by free flash
    (less 64 KB for the spool's record headers and the other files)."""
    limit = SITE_MAX_BODY.get(host, MAX_BODY)
    free = flash_free(spool_path)
    if free is not None:
        limit = max(MAX_BODY // 4, min(limit, free - 65536))
    return limit


class Conn:
    """One HTTP/1.1 connection that is reused while the server allows it."""

    def __init__(self, tls, host, port):
        self.tls, self.host, self.port = tls, host, port
        self.sock = None
        self.buf = b""

    def open(self):
        addr = socket.getaddrinfo(self.host, self.port, socket.AF_INET, socket.SOCK_STREAM)[0][-1]
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(TIMEOUT)
        s.connect(addr)
        if self.tls:
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            try:
                ctx.check_hostname = False
            except AttributeError:
                pass
            ctx.verify_mode = ssl.CERT_NONE
            s = ctx.wrap_socket(s, server_hostname=self.host)
        self.sock = s
        self.buf = b""

    def close(self):
        if self.sock is not None:
            try:
                self.sock.close()
            except Exception:
                pass
        self.sock = None
        self.buf = b""
        gc.collect()

    def _write_all(self, data):
        send = getattr(self.sock, "sendall", None)
        if send is None:  # MicroPython Unix plain sockets: write() writes everything
            send = self.sock.write
        send(data)

    def _fill(self):
        # recv returns whatever has arrived; MicroPython's read(n) would wait
        # for all n bytes, which hangs on a kept-alive connection.
        data = self.sock.recv(2048)
        if not data:
            raise OSError("connection closed")
        self.buf += data

    def _readline(self):
        while b"\n" not in self.buf:
            if len(self.buf) > 8192:
                raise HttpError("header line too long")
            self._fill()
        i = self.buf.index(b"\n")
        line, self.buf = self.buf[:i + 1], self.buf[i + 1:]
        return line.decode().strip()

    def _read_exact(self, n, sink):
        while n > 0:
            if not self.buf:
                self._fill()
            piece, self.buf = self.buf[:n], self.buf[n:]
            n -= len(piece)
            sink(piece)

    def request(self, method, path, headers, body_len=0, body_iter=None, sink=None, limit=MAX_BODY):
        """Send a request and stream the response body into sink(bytes).

        Returns the status code. Raises OSError for connection problems (the
        connection is closed then) and HttpError for a response that is too big
        or malformed."""
        if self.sock is None:
            self.open()
        lines = ["%s %s HTTP/1.1" % (method, path), "Host: %s" % self.host]
        for k in headers:
            lines.append("%s: %s" % (k, headers[k]))
        if method == "POST":
            lines.append("Content-Length: %d" % body_len)
        self._write_all(("\r\n".join(lines) + "\r\n\r\n").encode())
        if body_iter is not None:
            for piece in body_iter:
                self._write_all(piece)

        status_line = self._readline()
        parts = status_line.split(" ")
        if len(parts) < 2 or not parts[0].startswith("HTTP/"):
            raise HttpError("bad status line: " + status_line[:60])
        status = int(parts[1])
        length, chunked, close = None, False, False
        while True:
            line = self._readline()
            if not line:
                break
            k, _, v = line.partition(":")
            k, v = k.strip().lower(), v.strip().lower()
            if k == "content-length":
                length = int(v)
            elif k == "transfer-encoding" and "chunked" in v:
                chunked = True
            elif k == "connection" and v == "close":
                close = True

        total = [0]

        def guarded(piece):
            total[0] += len(piece)
            if total[0] > limit:
                raise HttpError("response too large")
            if sink is not None:
                sink(piece)

        try:
            if chunked:
                while True:
                    size = int(self._readline().split(";")[0], 16)
                    if size == 0:
                        while self._readline():  # trailers
                            pass
                        break
                    self._read_exact(size, guarded)
                    self._readline()
            elif length is not None:
                self._read_exact(length, guarded)
            else:  # no length: the body runs until the server closes
                close = True
                while True:
                    if self.buf:
                        piece, self.buf = self.buf, b""
                        guarded(piece)
                    try:
                        self._fill()
                    except OSError:
                        break
        except HttpError:
            self.close()
            raise
        if close:
            self.close()
        return status


class Spool:
    """Answers waiting to be uploaded: a file on flash plus an index of records."""

    def __init__(self, path):
        self.path = path
        self.f = open(path, "wb")
        self.records = []  # (offset, length) of whole records
        self.pos = 0

    def add(self, job_id, part, last, status, data):
        head = (json.dumps({"id": job_id, "part": part, "last": 1 if last else 0,
                            "status": status, "len": len(data)}) + "\n").encode()
        self.f.write(head)
        self.f.write(data)
        n = len(head) + len(data)
        self.records.append((self.pos, n))
        self.pos += n

    def mark(self):
        return len(self.records)

    def rollback(self, mark):
        del self.records[mark:]  # the bytes stay in the file but are never sent

    def groups(self):
        """Records grouped into upload requests of at most POST_MAX bytes."""
        group, size = [], 0
        for rec in self.records:
            if group and size + rec[1] > POST_MAX:
                yield group, size
                group, size = [], 0
            group.append(rec)
            size += rec[1]
        if group:
            yield group, size

    def close(self):
        self.f.close()

    def read_group(self, group):
        with open(self.path, "rb") as f:
            for off, n in group:
                f.seek(off)
                while n > 0:
                    piece = f.read(min(n, 2048))
                    if not piece:
                        raise OSError("spool truncated")
                    n -= len(piece)
                    yield piece


class Relay:
    def __init__(self, mailbox_url, device_key, spool_path="/spool.bin", allowed=ALLOWED, feed=None):
        tls, host, port, path = parse_url(mailbox_url)
        self.mailbox = Conn(tls, host, port)
        self.mailbox_path = path
        self.key = device_key
        self.spool_path = spool_path
        self.allowed = allowed
        self.feed = feed or (lambda: None)
        self.last_request = {}
        self.stats = {"jobs": 0, "errors": 0, "rounds": 0}
        self.pbuf = bytearray(PART)
        self.clock = None  # (seconds since midnight UTC, _ticks()) from the mailbox

    def _mb(self, method, action, body_len=0, body_iter=None):
        out = []
        status = self.mailbox.request(
            method, self.mailbox_path + ("&" if "?" in self.mailbox_path else "?") + action,
            {"X-Relay-Key": self.key, "User-Agent": USER_AGENT, "Accept": "application/json",
             "Content-Type": "application/octet-stream"},
            body_len=body_len, body_iter=body_iter, sink=out.append, limit=200_000)
        text = b"".join(out)
        if status != 200:
            raise HttpError("mailbox %s: HTTP %d %s" % (action.split("&")[0], status, text[:120]))
        return json.loads(text)

    def take(self):
        for attempt in range(2):
            try:
                r = self._mb("GET", "action=take&n=%d" % TAKE)
                if "utc_sod" in r:
                    self.clock = (int(r["utc_sod"]), _ticks())
                return r.get("jobs") or [], int(r.get("wait", 60))
            except OSError:
                self.mailbox.close()
                if attempt:
                    raise
        return [], 60

    def fetch_into(self, conns, job, spool):
        url = job["url"]
        mark = spool.mark()
        if not is_allowed(url, self.allowed):
            spool.add(job["id"], 0, True, 0, b"refused by device allowlist")
            return
        tls, host, port, path = parse_url(url)
        key = (host, port)
        conn = conns.get(key)
        if conn is None:
            conn = conns[key] = Conn(tls, host, port)
        if key in self.last_request:
            wait = GAP - since(self.last_request[key])
            if wait > 0:
                time.sleep(wait)
        # One fixed 8 KB buffer for the whole run: no new big allocations per
        # response, so the small heap doesn't fragment.
        pbuf = self.pbuf
        st = {"n": 0, "part": 0}

        def sink(piece):
            mv, i, total = memoryview(piece), 0, len(piece)
            while i < total:
                take = min(PART - st["n"], total - i)
                pbuf[st["n"]:st["n"] + take] = mv[i:i + take]
                st["n"] += take
                i += take
                if st["n"] == PART:
                    spool.add(job["id"], st["part"], False, 0, pbuf)
                    st["n"] = 0
                    st["part"] += 1

        headers = {"User-Agent": FETCH_USER_AGENT, "Accept": "application/json",
                   "Accept-Language": "nl-NL,nl;q=0.9,en;q=0.8"}
        headers.update(SITE_HEADERS.get(host, {}))
        limit = body_limit(host, self.spool_path)
        for attempt in range(2):
            try:
                self.last_request[key] = _ticks()
                status = conn.request("GET", path, headers, sink=sink, limit=limit)
                spool.add(job["id"], st["part"], True, status, memoryview(pbuf)[:st["n"]])
                return
            except (OSError, HttpError, ValueError) as e:
                conn.close()
                spool.rollback(mark)
                st["n"], st["part"] = 0, 0
                # Retry once: a kept-alive connection may have been closed by the server.
                if attempt or isinstance(e, HttpError):
                    self.stats["errors"] += 1
                    spool.add(job["id"], 0, True, 0, ("device error: %r" % (e,)).encode())
                    return

    def upload(self, spool):
        for group, size in spool.groups():
            for attempt in range(3):
                try:
                    self._mb("POST", "action=put", body_len=size, body_iter=spool.read_group(group))
                    break
                except (OSError, HttpError) as e:
                    self.mailbox.close()
                    log("upload failed:", e)
                    if attempt == 2:
                        raise
                    time.sleep(5 * (attempt + 1))
            self.feed()

    def round(self):
        """One take / fetch / upload round. Returns seconds to wait before the next."""
        self.feed()
        jobs, wait = self.take()
        if not jobs:
            self.mailbox.close()
            return wait
        self.mailbox.close()  # one TLS connection at a time
        spool = Spool(self.spool_path)
        conns = {}
        try:
            for job in jobs:
                self.fetch_into(conns, job, spool)
                self.stats["jobs"] += 1
                self.feed()
                gc.collect()
        finally:
            for c in conns.values():
                c.close()
            spool.close()
        self.upload(spool)
        self.stats["rounds"] += 1
        return 0

    def utc_sod(self):
        """Current seconds since midnight UTC, or None if the mailbox never said."""
        if self.clock is None:
            return None
        return int(self.clock[0] + since(self.clock[1])) % 86400

    def run(self, ensure_network=None, rounds=None, max_awake_s=None, linger_s=None,
            idle_poll_s=None, leave_when_idle=None):
        """Work until told to stop. Returns why it stopped.

        max_awake_s: stop after this long, whatever happens.
        linger_s: after doing work, stop once there has been none for this long.
        idle_poll_s: check the mailbox at least this often when there's nothing to do.
        leave_when_idle: callable; when idle and it returns True, stop."""
        failures = 0
        started, last_work = _ticks(), None
        while rounds is None or rounds > 0:
            if rounds is not None:
                rounds -= 1
            try:
                if ensure_network:
                    ensure_network()
                wait = self.round()
                failures = 0
                if not wait:
                    last_work = _ticks()
            except Exception as e:  # keep going whatever happens
                self.mailbox.close()
                failures += 1
                wait = min(300, 15 * failures)
                log("round failed (%d):" % failures, repr(e))
            if max_awake_s is not None and since(started) > max_awake_s:
                return "awake limit"
            if wait and linger_s is not None and last_work is not None and since(last_work) > linger_s:
                return "work done"
            if wait and leave_when_idle is not None and leave_when_idle():
                return "outside window"
            if wait and idle_poll_s is not None:
                wait = min(wait, idle_poll_s)
            if wait:
                log("idle; %d jobs, %d errors so far; next check in %ds" % (
                    self.stats["jobs"], self.stats["errors"], wait))
                start = _ticks()
                while since(start) < wait:
                    self.feed()
                    time.sleep(min(5, max(0.01, wait - since(start))))
