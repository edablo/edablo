#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2594: nobody but the person who installed it becomes the owner of an installation.

The setup page (backend/setup_room.py) is a public door on a new server. Every test here
is an attempt to take the installation over, or to make the room say more than it may:

   1. the room tells nothing: no code, no e-mail, no password in any answer or log line;
   2. plain HTTP: every POST is refused before the code is read, and is not an attempt;
   3. a wrong code is refused; five from one caller lock that caller out, the right code
      included; another caller is not locked;
   4. many callers together: everybody waits, the right code included;
   5. the caller is the hop the proxy wrote, not what the request claims;
   6. while the database is being prepared there is no code, and nothing matches "no code";
   7. the right code works once; a second submission and a race of twenty get one answer;
   8. after the owner exists every route is 404 and the code file is gone;
   9. a failed creation leaves the code valid and says why;
  10. bodies: too large, not JSON, not an object, wrong method, wrong type;
  11. wrong fields do not use up the code and are not an attempt;
  12. the code survives a restart, is private on disk, and is compared in constant time;
  13. a typed code from the environment is used only when it is long enough;
  14. the domain step and the address step need the code too; no page view is evidence of
      an address, and there is no account before the address is confirmed;
  15. everything else under /api/ answers 503, never the page (programs must wait);
  16. over a real socket: the same answers, and a body larger than allowed is cut off.
Static, no Docker, no database.
"""
import hmac
import json
import os
import re
import stat
import sys
import tempfile
import threading
import types
import urllib.error
import urllib.request

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)
from backend import attempt_guard as ag, setup_room as sr   # noqa: E402

fails = []
seen_bodies = []      # every answer and every log line of every test, searched at the end
SECRETS = set()       # every code and password used


def check(name, cond, detail=""):
    print(("ok    " if cond else "FAIL  ") + name + ("" if cond else f"\n      {detail}"))
    if not cond:
        fails.append(name)


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class FakeAddress:
    def __init__(self):
        self.confirmed, self.domains, self.unconfirmed = [], [], False

    def confirm(self, host):
        self.confirmed.append(host)
        self.unconfirmed = False
        return True, {}

    def status(self):
        return {"url": "https://203.0.113.5", "trust": "trusted", "suggest": ""}

    def echo(self, n):
        return "e" * 64

    def add_domain(self, name):
        self.domains.append(name)
        return True, {"url": "https://" + name}

    def start(self):
        pass

    def stop(self):
        pass


def validate(f):
    bad = {}
    if len(f["company"].strip()) < 2:
        bad["company"] = "too short"
    if "@" not in f["email"]:
        bad["email"] = "not an address"
    if len(f["password"]) < 8:
        bad["password"] = "too short"
    return bad


def room(**kw):
    d = tempfile.mkdtemp(prefix="t2594-room-")
    logs = []
    clock = kw.pop("clock", None) or Clock()
    ag.time = types.SimpleNamespace(monotonic=clock)     # the throttle's clock is the sign-in guard's
    r = sr.Room(d, validate=validate, address=kw.pop("address", FakeAddress()),
                log=lambda m: (logs.append(m), seen_bodies.append(m)), **kw)
    r._logs, r._clock = logs, clock
    return r


def code_of(r):
    line = next(m for m in r._logs if m.startswith("SETUP CODE: "))
    c = line.split(": ", 1)[1]
    SECRETS.add(c)
    SECRETS.add(sr.normalise(c))
    return c


HTTPS = {"x-forwarded-proto": "https", "content-type": "application/json", "host": "203.0.113.5"}
GOOD = {"company": "Acme Ltd", "language": "en", "email": "owner@example.org", "password": "correct horse 42"}
SECRETS.add(GOOD["password"])


def call(r, method, path, body=None, headers=None, peer="172.18.0.5", fwd="198.51.100.7"):
    h = dict(HTTPS if headers is None else headers)
    if fwd:
        h["x-forwarded-for"] = fwd
    raw = json.dumps(body).encode() if isinstance(body, (dict, list)) else (body or b"")
    st, hd, out = r.handle(method, path, h, raw, peer)
    text = out.decode("utf-8", "replace")
    seen_bodies.append(text)
    seen_bodies.append(json.dumps(hd))
    try:
        return st, json.loads(text), hd
    except ValueError:
        return st, text, hd


def create(r, code, **kw):
    return call(r, "POST", "/api/setup/create", dict(GOOD, code=code), **kw)


# ── 1, 6: preparing ──────────────────────────────────────────────────────────
r = room()
st, body, _ = call(r, "GET", "/api/setup/state")
check("state while preparing: 200 and phase preparing", st == 200 and body["phase"] == "preparing", body)
check("state has only these keys", set(body) <= {"phase", "secure", "error", "languages", "address"}, body)
check("no code file before the database said there is no owner", not os.path.exists(r.code_path))
for guess in ("", "-", None, "0", "0000-0000-0000"):
    st, body, _ = create(r, guess)
    check(f"preparing: code {guess!r} is refused (409)", st == 409, (st, body))
check("preparing: nothing was accepted", r.wait(0) is None)
r.phase = sr.READY      # as if a bug opened the phase without a code
for guess in ("", "-", None):
    st, body, _ = create(r, guess, fwd=f"198.51.100.{10 + len(str(guess))}")
    check(f"ready without a code: {guess!r} still matches nothing (403)", st == 403, (st, body))
check("ready without a code: nothing was accepted", r.wait(0) is None)

# ── 2: plain HTTP ────────────────────────────────────────────────────────────
r = room()
r.open()
code = code_of(r)
for name, h in (("no header", {"content-type": "application/json"}),
                ("http", {"content-type": "application/json", "x-forwarded-proto": "http"}),
                ("http first of two", {"content-type": "application/json", "x-forwarded-proto": "http, https"})):
    st, body, _ = create(r, code, headers=h)
    check(f"plain HTTP ({name}): the RIGHT code is refused with 400", st == 400, (st, body))
    st, body, _ = call(r, "POST", "/api/setup/domain", {"code": code, "domain": "x.example.org"}, headers=h)
    check(f"plain HTTP ({name}): the domain step is refused with 400", st == 400, (st, body))
check("plain HTTP: nothing was accepted", r.wait(0) is None and r.phase == sr.READY)
for _ in range(20):
    create(r, "WRNG-WRNG-WRNG", headers={"content-type": "application/json"})
check("plain HTTP: refused requests are not counted as attempts", r.throttle.wait("198.51.100.7") == 0)

# ── 3: wrong codes, one caller ───────────────────────────────────────────────
codes = []
for i in range(5):
    st, body, _ = create(r, f"AAAA-BBBB-CCC{i}")
    codes.append(st)
check("five wrong codes: each refused with 403", codes == [403] * 5, codes)
st, body, hd = create(r, code)
check("the sixth try of that caller is 429, although the code is RIGHT", st == 429 and int(hd["Retry-After"]) > 0, (st, body))
check("... and nothing was accepted", r.wait(0) is None)
st, body, _ = create(r, "AAAA-BBBB-CCC9", fwd="198.51.100.99")
check("another caller is not locked out (403, not 429)", st == 403, (st, body))
r._clock.t += 601
st, body, _ = create(r, "AAAA-BBBB-CCCD")
check("after the lock-out the caller may try again", st == 403, (st, body))
for i in range(4):
    create(r, f"AAAA-BBBB-CCD{i}")
r._clock.t += 601
st, _, _ = create(r, code)
check("the second lock-out is longer than the first (still 429 after 10 minutes)", st == 429, st)
r._clock.t += 601
st, _, _ = create(r, code)
check("... and ends: the right code is accepted (202)", st == 202, st)

# ── 4: everybody together ────────────────────────────────────────────────────
r = room()
r.open()
code = code_of(r)
for i in range(60):
    st, _, _ = create(r, "ZZZZ-ZZZZ-ZZZZ", fwd=f"203.0.{i // 250}.{i % 250 + 1}")
check("sixty wrong codes from sixty callers: each 403", st == 403, st)
st, body, _ = create(r, code, fwd="192.0.2.200")
check("then everybody waits: a new caller with the RIGHT code gets 429", st == 429, (st, body))
r._clock.t += 601
st, _, _ = create(r, code, fwd="192.0.2.200")
check("ten minutes later the right code works", st == 202, st)

# ── 5: who the caller is ─────────────────────────────────────────────────────
r = room()
r.open()
code = code_of(r)
for i in range(5):
    create(r, "QQQQ-QQQQ-QQQQ", fwd=f"10.9.9.{i}, 198.51.100.7")      # invents a new address each time
st, _, _ = create(r, code, fwd="1.2.3.4, 198.51.100.7")
check("an invented X-Forwarded-For does not reset the count (429)", st == 429, st)
r = room()
r.open()
code = code_of(r)
for i in range(5):
    create(r, "QQQQ-QQQQ-QQQQ", peer="8.8.4.4", fwd=f"10.1.1.{i}")   # direct, from outside
st, _, _ = create(r, code, peer="8.8.4.4", fwd="10.1.1.77")
check("a caller from outside is counted by its socket, whatever header it sends (429)", st == 429, st)

# ── 7: once, and a race ──────────────────────────────────────────────────────
r = room()
r.open()
code = code_of(r)
check("the code has 12 characters of the alphabet", len(sr.normalise(code)) == 12
      and set(sr.normalise(code)) <= set(sr.ALPHABET), code)
st, body, _ = create(r, code.lower().replace("-", " "))
check("the right code, typed in lower case with spaces: 202", st == 202, (st, body))
got = r.wait(0)
check("the bootstrap receives the four fields and nothing else", got == GOOD, got)
st, body, _ = create(r, code, fwd="198.51.100.8")
check("a second submission while the first is being created: 409", st == 409, (st, body))

r = room()
r.open()
code = code_of(r)
answers = []
gate = threading.Barrier(20)


def racer(i):
    gate.wait()
    answers.append(create(r, code, fwd=f"198.51.100.{100 + i}")[0])


ts = [threading.Thread(target=racer, args=(i,)) for i in range(20)]
[t.start() for t in ts]
[t.join() for t in ts]
check("twenty at the same moment with the right code: exactly one 202", answers.count(202) == 1
      and answers.count(409) == 19, sorted(answers))

# ── 8: after the owner exists ────────────────────────────────────────────────
r.done()
check("the code file is deleted", not os.path.exists(r.code_path))
for method, path in (("GET", "/"), ("GET", "/setup/app.js"), ("GET", "/api/setup/state"),
                     ("GET", "/api/setup/echo?n=" + "a" * 32), ("POST", "/api/setup/create"),
                     ("POST", "/api/setup/domain"), ("POST", "/api/setup/address"), ("GET", "/api/health"), ("GET", "/panel/")):
    st, body, _ = call(r, method, path, dict(GOOD, code=code))
    check(f"after the owner exists: {method} {path} is 404", st == 404, (st, body))
check("... and the old code opens nothing", r.wait(0) is None and not r._code_ok(code))

# ── 9: a creation that failed ────────────────────────────────────────────────
r = room()
r.open()
code = code_of(r)
create(r, code)
r.wait(0)
r.failed("Baserow did not answer")
st, body, _ = call(r, "GET", "/api/setup/state")
check("after a failed creation the page shows why and is ready again",
      body["phase"] == "ready" and "Baserow" in body["error"], body)
st, _, _ = create(r, code)
check("... and the same code works for the next try", st == 202 and r.wait(0) == GOOD, st)

# ── 10: bodies and methods ───────────────────────────────────────────────────
r = room()
r.open()
code = code_of(r)
st, _, _ = call(r, "POST", "/api/setup/create", b"x" * (sr.MAX_BODY + 1))
check("a body over the limit: 413", st == 413, st)
st, _, _ = call(r, "POST", "/api/setup/create", b"{not json")
check("not JSON: 400", st == 400, st)
st, _, _ = call(r, "POST", "/api/setup/create", [code])
check("a list instead of an object: 400", st == 400, st)
st, _, _ = call(r, "POST", "/api/setup/create", dict(GOOD, code=code),
                headers={"x-forwarded-proto": "https", "content-type": "application/x-www-form-urlencoded"})
check("a form post (what another website can send without asking): 415", st == 415, st)
st, _, _ = call(r, "POST", "/api/setup/create", dict(GOOD, code=code),
                headers={"x-forwarded-proto": "https", "content-type": "text/plain"})
check("text/plain: 415", st == 415, st)
for m in ("GET", "PUT", "DELETE"):
    st, _, _ = call(r, m, "/api/setup/create", dict(GOOD, code=code))
    check(f"{m} /api/setup/create: 405", st == 405, st)
st, _, _ = call(r, "POST", "/api/setup/state", {})
check("POST /api/setup/state: 405", st == 405, st)
st, _, _ = call(r, "POST", "/", dict(GOOD, code=code))
check("POST to the page: 405", st == 405, st)
st, body, _ = call(r, "POST", "/api/setup/create", dict(GOOD, code={"$ne": ""}))
check("a code that is not text: 403", st == 403, (st, body))
st, body, _ = call(r, "POST", "/api/setup/create", dict(GOOD, code=code, password=["x"] * 9))
check("a password that is not text is read as empty (422)", st == 422, (st, body))
check("none of these was accepted", r.wait(0) is None)

# ── 11: wrong fields ─────────────────────────────────────────────────────────
r = room()
r.open()
code = code_of(r)
for i in range(8):
    st, body, _ = call(r, "POST", "/api/setup/create", dict(GOOD, code=code, password="short"))
check("eight submissions with the right code and a short password: 422 each, never locked",
      st == 422 and "password" in body["fields"], (st, body))
check("... the code is not used up", create(r, code)[0] == 202)

# ── 12: on disk, restart, constant time ──────────────────────────────────────
r = room()
r.open()
code = code_of(r)
mode = stat.S_IMODE(os.stat(r.code_path).st_mode)
check("the code file is readable by its owner only", mode == 0o600, oct(mode))
again = sr.Room(r.state_dir, validate=validate, log=seen_bodies.append)
again.open()
check("a restart keeps the same code", again._code_ok(code))
called = []
real = hmac.compare_digest
sr.hmac.compare_digest = lambda a, b: (called.append(1), real(a, b))[1]
create(again, "AAAA-AAAA-AAAA")
sr.hmac.compare_digest = real
check("the code is compared with hmac.compare_digest", called == [1], called)
check("a look-alike is read as its digit (O = 0, I = L = 1)", sr.normalise("o0Il-1") == "00111")
many = {sr.new_code() for _ in range(200)}
check("codes are random (200 different ones)", len(many) == 200)
SECRETS.update(many)

# ── 13: a typed code ─────────────────────────────────────────────────────────
r = room(env_code="short1234")
r.open()
check("EDABLO_SETUP_CODE shorter than 16 is not used", not r._code_ok("short1234")
      and any("not used" in m for m in r._logs), r._logs)
check("... a generated code is used instead", r._code_ok(code_of(r)))
typed = "my-own-long-code-2026"
SECRETS.add(typed)
r = room(env_code=typed)
r.open()
check("EDABLO_SETUP_CODE of 16+ is used", r._code_ok(typed))
check("... and is NOT printed", not any(typed in m for m in r._logs), r._logs)
check("... and no code file is written for it", not os.path.exists(r.code_path))

# ── 14: the domain step ──────────────────────────────────────────────────────
a = FakeAddress()
r = room(address=a)
r.open()
code = code_of(r)
st, _, _ = call(r, "POST", "/api/setup/domain", {"domain": "panel.example.org"})
check("the domain step without the code: 403", st == 403 and a.domains == [], (st, a.domains))
st, _, _ = call(r, "POST", "/api/setup/domain", {"code": "AAAA-AAAA-AAAA", "domain": "panel.example.org"})
check("... with a wrong code: 403, and it counts as an attempt", st == 403 and a.domains == [])
st, body, _ = call(r, "POST", "/api/setup/domain", {"code": code, "domain": "panel.example.org"})
check("... with the code: handed to the address keeper", st == 200 and a.domains == ["panel.example.org"], (st, body))
check("the domain step does not use up the code", create(r, code)[0] == 202)

# ── 14b: the address step (what may be adopted: test_proxy_address.py) ───────
a = FakeAddress()
a.unconfirmed = True
r = room(address=a)
r.open()
code = code_of(r)
for h in (dict(HTTPS), {"host": "evil.example"}):
    for path in ("/", "/api/setup/state", "/api/setup/echo?n=" + "a" * 32):
        call(r, "GET", path, headers=h)
check("no page view hands its Host to the address keeper", a.confirmed == [], a.confirmed)
st, _, _ = call(r, "POST", "/api/setup/address", {})
check("the address step without the code: 403", st == 403 and a.confirmed == [], st)
st, _, _ = call(r, "POST", "/api/setup/address", {"code": code}, headers={"content-type": "application/json", "host": "x"})
check("... with the code over plain HTTP: 400", st == 400 and a.confirmed == [], st)
check("no account while the address is not confirmed: 409", create(r, code)[0] == 409 and r.wait(0) is None)
for i in range(5):
    call(r, "POST", "/api/setup/address", {"code": f"AAAA-AAAA-AAA{i}"}, fwd="198.51.100.44")
st, _, _ = call(r, "POST", "/api/setup/address", {"code": code}, fwd="198.51.100.44")
check("... guessing the code there is throttled like everywhere (429)", st == 429 and a.confirmed == [], st)
st, _, _ = call(r, "POST", "/api/setup/address", {"code": code})
check("... with the code over HTTPS: the Host of that request goes to the address keeper",
      st == 200 and a.confirmed == [HTTPS["host"]], (st, a.confirmed))
check("... and does not use up the code", create(r, code)[0] == 202)
st, body, _ = call(r, "GET", "/api/setup/state", headers={"host": "x"})
check("over plain HTTP the state names no address", body["address"] == {}, body)

# ── 15: the rest of /api, and the page ───────────────────────────────────────
r = room()
for p in ("/api/health", "/api/auth/login", "/api/setup/", "/api/setup/createx", "/api/"):
    st, body, hd = call(r, "GET", p)
    check(f"GET {p}: 503 with JSON", st == 503 and isinstance(body, dict), (st, body))
st, body, hd = call(r, "GET", "/api/setup/echo?n=nothex")
check("echo with a malformed value: 404", st == 404, st)
st, body, hd = call(r, "GET", "/api/setup/echo?n=" + "a" * 32)
check("echo answers with the keeper's value", st == 200 and body == "e" * 64, (st, body))
for p in ("/", "/panel/", "/panel/invite/abc", "/setup/../../etc/passwd", "/%2e%2e/%2e%2e/etc/passwd"):
    st, body, hd = call(r, "GET", p)
    check(f"GET {p}: the page, nothing else", st == 200 and "<title>" in body and "root:" not in body
          and hd["Content-Type"].startswith("text/html"), (st, body[:80]))
check("the page may not be framed and is never cached",
      hd["X-Frame-Options"] == "DENY" and hd["Cache-Control"] == "no-store" and "frame-ancestors 'none'" in hd["Content-Security-Policy"])
st, body, hd = call(r, "GET", "/setup/app.js")
check("the script is served as a script", st == 200 and hd["Content-Type"].startswith("text/javascript"), st)
page = call(r, "GET", "/")[1]
check("the page has no inline script (the policy forbids it)", "<script>" not in page and 'src="/setup/app.js"' in page)
said = body[body.index("var PREPARING = {"):body.index("var STILL_WARNS = {")]
check("while it prepares the page says, in each of the five languages, that the code is in the log of panel later",
      all(re.search(rf"\n    {lang}: \[", said) for lang in sr.LANGUAGES) and said.count("SETUP CODE") == len(sr.LANGUAGES) - 1
      and len(re.findall(r"panel", said)) == len(sr.LANGUAGES) and "setup code" in said, said[:200])
note = body[body.index("var STILL_WARNS = {"):body.index("var sent = null")]
check("the sentence about 'Not secure' exists in each of the five languages",
      re.findall(r"\n    (\w\w): '", note) == list(sr.LANGUAGES) and note.lower().count("incogni") + note.count("incógnito") + note.count("Inkognito")
      == len(sr.LANGUAGES), note[:200])
check("... and is shown only for a trusted certificate of the very address that is open",
      "a.trust === 'trusted' && a.url === window.location.origin" in body and body.count("$('still-warns').hidden = ") == 1
      and re.search(r'id="still-warns"[^>]* hidden>', page))
check("the page is usable on a phone (viewport)", 'name="viewport"' in page)

# ── 16: a real socket ────────────────────────────────────────────────────────
r = room()
port = r.serve("127.0.0.1", 0)
r.open()
code = code_of(r)


def http(method, path, body=None, headers=None):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=body, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            out = resp.read().decode()
            seen_bodies.append(out)
            return resp.status, out
    except urllib.error.HTTPError as e:
        out = e.read().decode()
        seen_bodies.append(out)
        return e.code, out


st, out = http("GET", "/api/setup/state")
check("socket: state answers", st == 200 and json.loads(out)["phase"] == "ready", (st, out))
st, out = http("POST", "/api/setup/create", json.dumps(dict(GOOD, code=code)).encode(),
               {"Content-Type": "application/json"})
check("socket: the right code without the proxy's HTTPS mark is refused (400)", st == 400, (st, out))
st, out = http("POST", "/api/setup/create", b"x" * 20000, {"Content-Type": "application/json", "X-Forwarded-Proto": "https"})
check("socket: an oversized body is refused (413)", st == 413, (st, out))
st, out = http("POST", "/api/setup/create", json.dumps(dict(GOOD, code=code)).encode(),
               {"Content-Type": "application/json", "X-Forwarded-Proto": "https"})
check("socket: the right code over the proxy's HTTPS is accepted (202)", st == 202 and r.wait(1) == GOOD, (st, out))
r.done()
st, out = http("GET", "/api/setup/state")
check("socket: 404 once the owner exists", st == 404, (st, out))
r.close()
try:
    http("GET", "/")
    closed = False
except OSError:
    closed = True
check("socket: after close() the port is free for the application", closed)

# ── 1: nothing leaked, anywhere above ────────────────────────────────────────
leaks = []
for text in seen_bodies:
    if isinstance(text, str) and not text.startswith("SETUP CODE: "):
        for s in SECRETS:
            if s and s in text:
                leaks.append((s[:4] + "...", text[:80]))
check("no code and no password in any answer or log line (except the one framed line with the code)",
      not leaks, leaks[:3])
check("the e-mail address is in no answer and no log line",
      not any(GOOD["email"] in t for t in seen_bodies if isinstance(t, str)))

print()
if fails:
    print(f"{len(fails)} FAILED: " + "; ".join(fails))
    sys.exit(1)
print("all passed")
