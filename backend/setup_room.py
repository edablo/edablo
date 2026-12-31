# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/setup_room.py -- T2594: the first-run page of an installation that is set up
# in the browser (EDABLO_SETUP=browser), instead of by values in .env.
#
# The room is a small web server on the panel's own port. backend/bootstrap.py opens it
# BEFORE the application is imported and closes it when the owner exists; the application
# then takes the port. So the application has no setup route at all: once there is an
# owner, nothing here can be reached, whatever a volume or a restore brings back.
#
#   GET  /                    the page (any path that is not /api/... gets it)
#   GET  /setup/app.js        its script
#   GET  /api/setup/state     how far the installation is; never the code, never an e-mail
#   GET  /api/setup/echo?n=   which server answers (proxy_address.py); proves nothing to others
#   POST /api/setup/address   {code}: the address this page is open at is the server's
#   POST /api/setup/domain    {code, domain}: serve the panel under a name of the owner's
#   POST /api/setup/create    {code, company, language, email, password}: the one owner
#   everything else under /api/ answers 503, so programs wait instead of misreading a page
#
# IT IS A PUBLIC DOOR ON A NEW SERVER. What keeps a stranger from becoming the owner:
#   * a one-time code (60 random bits), shown only in the panel's log, compared with
#     hmac.compare_digest, deleted when the owner is created;
#   * wrong codes are counted per caller and for everybody together (Throttle);
#   * nothing is accepted over plain HTTP: a POST without `X-Forwarded-Proto: https`
#     (written by the proxy of this installation) is refused before the code is read;
#   * no address is adopted, served or named to a page before somebody showed the code: a
#     Host header is the caller's own claim (proxy_address.py). Over plain HTTP the page
#     gets no address at all; it leads to https:// on the host it was opened at;
#   * one submission at a time, and only while the database says there is no owner.
#
# IMPORT RULE (bootstrap.py): the standard library only.
from __future__ import annotations

import hmac
import ipaddress
import json
import os
import re
import secrets
import socket
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .attempt_guard import AttemptGuard, drop_inner_hop

_HERE = os.path.dirname(os.path.abspath(__file__))
PAGE_DIR = os.path.join(_HERE, "setup_page")

# Crockford's alphabet: no I, L, O, U. Typed look-alikes are read as the digit.
ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
CODE_LEN = 12
ENV_CODE_MIN = 16
MAX_BODY = 8192
MAX_REQUESTS = 128      # answered at the same time
REQUEST_SECONDS = 30.0  # one request, from its first byte to the last
LANGUAGES = ("en", "pl", "de", "es", "it")

PREPARING, READY, CREATING, DONE = "preparing", "ready", "creating", "done"

_HEADERS = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
                               "object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
}


def _cut(sock) -> None:
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass   # silent-ok: already closed


def new_code() -> str:
    raw = "".join(secrets.choice(ALPHABET) for _ in range(CODE_LEN))
    return "-".join(raw[i:i + 4] for i in range(0, CODE_LEN, 4))


def normalise(code) -> str:
    """What is compared: upper case, no separators, look-alikes read as digits."""
    if not isinstance(code, str):
        return ""
    s = re.sub(r"[^0-9A-Za-z]", "", code[:128]).upper()
    return s.replace("O", "0").replace("I", "1").replace("L", "1")


class Throttle:
    """Wrong codes. Per caller: `limit` in `window` seconds locks that caller out, twice
    as long each time (up to an hour). For everybody together: `global_limit` in the same
    window makes every caller wait, the right code included; that is what stops guessing
    from many addresses, and its price is that a stranger can delay a setup. The counting
    is the sign-in's (attempt_guard), not a second copy."""

    def __init__(self, limit=5, window=600.0, global_limit=60):
        self._caller = AttemptGuard("setup-code", limit, window, window, 3600.0)
        self._all = AttemptGuard("setup-code-all", global_limit, window, window, window)

    def wait(self, key: str) -> int:
        """Seconds this caller has to wait; 0 = may try."""
        return max(self._caller.retry_after(key), self._all.retry_after("*"))

    def failed(self, key: str) -> None:
        self._caller.fail(key)
        self._all.fail("*")


def _caller(headers: dict, peer: str) -> str:
    """Whose attempt this is. Behind the installation's proxy the socket belongs to the
    proxy, which writes the real caller as the LAST entry of X-Forwarded-For; everything
    before it is the caller's own claim. A socket from outside is believed as it is."""
    try:
        ip = ipaddress.ip_address(peer)
        inside = ip.is_private or ip.is_loopback
    except ValueError:
        inside = False
    hops = [h.strip() for h in (headers.get("x-forwarded-for") or "").split(",") if h.strip()]
    if inside and hops:
        return drop_inner_hop(hops)[-1][:64]
    return peer or "?"


def _json(status: int, obj, extra=None):
    h = dict(_HEADERS, **{"Content-Type": "application/json"})
    if extra:
        h.update(extra)
    return status, h, json.dumps(obj).encode("utf-8")


class Room:
    """The setup room. `validate(fields) -> {field: message}` says what is wrong with a
    submission (bootstrap.py owns the rules); `address` is a proxy_address.Address or None."""

    def __init__(self, state_dir, *, validate, address=None, env_code="", log=print):
        self.state_dir = state_dir
        self.validate = validate
        self.address = address
        self.log = log
        self.throttle = Throttle()
        self.phase = PREPARING
        self.error = ""
        self._code = ""            # normalised; "" = no code exists, nothing matches
        self._env_code = env_code or ""
        self._lock = threading.Lock()
        self._got = threading.Event()
        self._submission = None
        self._server = None
        self._files = {}

    # ── the code ─────────────────────────────────────────────────────────────
    @property
    def code_path(self):
        return os.path.join(self.state_dir, "setup-code")

    def open(self) -> None:
        """The database says there is no owner: make (or read back) the code, show it in
        the log, accept submissions. Called by the bootstrap, never by a request."""
        shown = ""
        if self._env_code:
            if len(normalise(self._env_code)) >= ENV_CODE_MIN:
                self._code, shown = normalise(self._env_code), "the value of EDABLO_SETUP_CODE"
            else:
                self.log(f"EDABLO_SETUP_CODE is shorter than {ENV_CODE_MIN} letters and digits: not used")
        if not self._code:
            try:
                with open(self.code_path, encoding="ascii") as f:
                    shown = f.read().strip()
            except OSError:
                shown = ""
            if len(normalise(shown)) != CODE_LEN:
                shown = new_code()
                os.makedirs(self.state_dir, exist_ok=True)
                fd = os.open(self.code_path + ".new", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                with os.fdopen(fd, "w", encoding="ascii") as f:
                    f.write(shown + "\n")
                os.replace(self.code_path + ".new", self.code_path)
            self._code = normalise(shown)
        self.log("=" * 72)
        self.log("edablo is ready to be set up. Open the address of this server in a browser.")
        self.log(f"SETUP CODE: {shown}")
        self.log("The page asks for it once. It stops working when the first account exists.")
        self.log("=" * 72)
        with self._lock:
            self.phase, self.error = READY, ""

    def _code_ok(self, given) -> bool:
        mine = self._code
        theirs = normalise(given)
        # compare_digest also when there is no code, so that both paths take the same time
        same = hmac.compare_digest(theirs.encode("ascii", "replace"), (mine or "-").encode("ascii"))
        return bool(mine) and same

    # ── what the bootstrap does with a submission ────────────────────────────
    def wait(self, timeout=None):
        """The accepted submission, or None when `timeout` passed without one."""
        if not self._got.wait(timeout):
            return None
        return self._submission

    def failed(self, message: str) -> None:
        """Creating the owner did not work: say why on the page, take the next try. The
        code stays valid, because nothing was created with it."""
        with self._lock:
            self._submission = None
            self._got.clear()
            self.phase, self.error = READY, str(message)[:400]

    def done(self) -> None:
        """The owner exists. The code is dead and every route answers 404."""
        with self._lock:
            self.phase, self._code, self._submission = DONE, "", None
        for p in (self.code_path, self.code_path + ".new"):
            try:
                os.remove(p)
            except OSError:
                pass   # silent-ok: already gone; the code in memory is cleared above

    # ── requests ─────────────────────────────────────────────────────────────
    def _file(self, name, ctype):
        if name not in self._files:
            with open(os.path.join(PAGE_DIR, name), "rb") as f:
                self._files[name] = f.read()
        return 200, dict(_HEADERS, **{"Content-Type": ctype}), self._files[name]

    def _state(self, secure):
        out = {"phase": self.phase, "secure": secure, "error": self.error, "languages": list(LANGUAGES)}
        if self.address is not None:
            a = self.address.status()
            # Over plain HTTP: only an address the owner wrote into the compose file for the
            # proxy in front. Anything else the page finds by itself.
            out["address"] = a if secure or a.get("trust") == "external" else {}
        return out

    def _body(self, method, headers, body):
        """-> (dict, None) or (None, answer)."""
        if method != "POST":
            return None, _json(405, {"error": "Method not allowed"}, {"Allow": "POST"})
        if (headers.get("content-type") or "").split(";")[0].strip().lower() != "application/json":
            return None, _json(415, {"error": "Send JSON"})
        if len(body) > MAX_BODY:
            return None, _json(413, {"error": "Too large"})
        try:
            data = json.loads(body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            data = None
        if not isinstance(data, dict):
            return None, _json(400, {"error": "Not understood"})
        return data, None

    def _gate(self, headers, peer, data, secure):
        """The checks every POST passes, in this order. -> an answer, or None = go on."""
        if not secure:
            # Before the code is even looked at: over plain HTTP it must not be sent again.
            return _json(400, {"error": "This page works over HTTPS only. Open the address with https://"})
        who = _caller(headers, peer)
        wait = self.throttle.wait(who)
        if wait:
            return _json(429, {"error": "Too many wrong codes. Try again later.", "retry_after": wait},
                         {"Retry-After": str(wait)})
        if self.phase == PREPARING:
            return _json(409, {"error": "The installation is still being prepared."})
        if not self._code_ok(data.get("code")):
            self.throttle.failed(who)
            return _json(403, {"error": "That is not the setup code. It is in the log of the panel."})
        return None

    def handle(self, method, path, headers, body=b"", peer=""):
        """One request -> (status, headers, body). `headers` has lower-case names."""
        path = path.split("?", 1)
        query = path[1] if len(path) > 1 else ""
        path = path[0]
        if self.phase == DONE:
            return _json(404, {"error": "Not found"})
        secure = (headers.get("x-forwarded-proto") or "").split(",")[0].strip().lower() == "https"
        if not path.startswith("/api/"):
            if method not in ("GET", "HEAD"):
                return _json(405, {"error": "Method not allowed"}, {"Allow": "GET"})
            if path == "/setup/app.js":
                return self._file("app.js", "text/javascript; charset=utf-8")
            return self._file("index.html", "text/html; charset=utf-8")
        if path == "/api/setup/state":
            if method != "GET":
                return _json(405, {"error": "Method not allowed"}, {"Allow": "GET"})
            return _json(200, self._state(secure))
        if path == "/api/setup/echo":
            m = re.fullmatch(r"n=([0-9a-f]{32})", query)
            answer = self.address.echo(m.group(1)) if (m and self.address is not None and method == "GET") else None
            if not answer:
                return _json(404, {"error": "Not found"})
            return 200, dict(_HEADERS, **{"Content-Type": "text/plain"}), answer.encode("ascii")
        if path == "/api/setup/address":
            data, bad = self._body(method, headers, body)
            bad = bad or self._gate(headers, peer, data, secure)
            if bad:
                return bad
            ok, info = (True, {}) if self.address is None else self.address.confirm(headers.get("host") or "")
            return _json(200 if ok else 422, dict(info, ok=ok))
        if path == "/api/setup/domain":
            data, bad = self._body(method, headers, body)
            bad = bad or self._gate(headers, peer, data, secure)
            if bad:
                return bad
            if self.address is None:
                return _json(409, {"error": "This installation's address is set outside the panel."})
            ok, info = self.address.add_domain(str(data.get("domain") or ""))
            return _json(200 if ok else 422, dict(info, ok=ok))
        if path == "/api/setup/create":
            data, bad = self._body(method, headers, body)
            bad = bad or self._gate(headers, peer, data, secure)
            if bad:
                return bad
            if self.address is not None and self.address.unconfirmed:
                return _json(409, {"error": "Confirm the address of this server first."})
            fields = {k: data.get(k) if isinstance(data.get(k), str) else "" for k in
                      ("company", "language", "email", "password")}
            problems = self.validate(fields)
            if problems:
                return _json(422, {"error": "Please correct the marked fields.", "fields": problems})
            with self._lock:
                if self.phase != READY:
                    return _json(409, {"error": "The account is already being created."})
                self.phase, self.error, self._submission = CREATING, "", fields
            self._got.set()
            return _json(202, {"ok": True})
        return _json(503, {"error": "This installation is being set up."}, {"Retry-After": "15"})

    # ── the server ───────────────────────────────────────────────────────────
    @property
    def serving(self) -> bool:
        return self._server is not None

    def serve(self, host="0.0.0.0", port=8080) -> int:
        room, slots = self, threading.BoundedSemaphore(MAX_REQUESTS)

        class Handler(BaseHTTPRequestHandler):
            timeout = 15
            protocol_version = "HTTP/1.0"      # one request per connection: no idle sockets held
            server_version = "edablo-setup"
            sys_version = ""

            def log_message(self, *args):       # no access log: it would carry callers' data
                return

            def _go(self):
                try:
                    length = int(self.headers.get("Content-Length") or 0)
                except ValueError:
                    length = -1
                if length < 0 or length > MAX_BODY:
                    status, headers, body = _json(413, {"error": "Too large"})
                else:
                    data = self.rfile.read(length) if length else b""
                    heads = {k.lower(): v for k, v in self.headers.items()}
                    try:
                        status, headers, body = room.handle(self.command, self.path, heads, data,
                                                            self.client_address[0])
                    except Exception as e:   # noqa: BLE001 -- one broken request must not end the room
                        room.log(f"setup page: a request failed ({type(e).__name__})")
                        status, headers, body = _json(500, {"error": "Something went wrong."})
                self.send_response(status)
                for k, v in headers.items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(body)

            do_GET = do_POST = do_HEAD = do_PUT = do_DELETE = do_PATCH = do_OPTIONS = _go

        class Server(ThreadingHTTPServer):
            daemon_threads = True
            allow_reuse_address = True
            request_queue_size = 64

            def handle_error(self, request, client_address):
                room.log(f"setup page: a request ended early ({type(sys.exc_info()[1]).__name__})")

            def process_request(self, request, client_address):
                if not slots.acquire(blocking=False):
                    return self.shutdown_request(request)
                try:
                    super().process_request(request, client_address)
                except BaseException:
                    slots.release()
                    raise

            def process_request_thread(self, request, client_address):
                # Handler.timeout is for one read; this is for the whole request
                stop = threading.Timer(REQUEST_SECONDS, _cut, (request,))
                stop.daemon = True
                stop.start()
                try:
                    super().process_request_thread(request, client_address)
                finally:
                    stop.cancel()
                    slots.release()

        self._server = Server((host, port), Handler)
        threading.Thread(target=self._server.serve_forever, name="setup-room", daemon=True).start()
        if self.address is not None:
            self.address.start()
        return self._server.server_address[1]

    def close(self) -> None:
        """Free the port for the application."""
        if self.address is not None:
            self.address.stop()
        srv, self._server = self._server, None
        if srv is not None:
            srv.shutdown()
            srv.server_close()
