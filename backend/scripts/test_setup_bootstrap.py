#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2594: the bootstrap's side of setting an installation up in the browser.

  1. without EDABLO_SETUP nothing of it runs: start() opens no room, and ensure_tenant
     reads EDABLO_ADMIN_* exactly as before;
  2. with it, a command-line start on an installation without an owner says where to go
     instead of asking for .env values;
  3. the rules for the page's fields (the ones tenant_settings applies to .env);
  4. setup_in_browser: the advisory lock is released while a person types and taken for
     the creation; the tenant is created from the page's fields; the room is closed for
     good; the working address becomes the public address;
  5. a creation that failed with nothing made: the page gets a sentence WITHOUT the
     reason (anybody can read the page's state), the log gets the reason, the next
     submission is taken;
  6. a creation that failed half-way: the start stops, no second submission builds on it;
  7. the marker file only saves a start: with it and an EMPTY registry the room opens;
  8. EDABLO_ADDRESS set later wins over the address of the setup, after a restart;
  9. `edablo admin-link` before the setup answers with one line, not a traceback.
Static: a fake cursor, no database.
"""
import os
import subprocess
import sys
import tempfile
import threading

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)
for k in ("EDABLO_SETUP", "EDABLO_MODE", "EDABLO_SELF_HOSTED", "EDABLO_PUBLIC_URL", "EDABLO_PROXY_DIR",
          "EDABLO_ADDRESS", "EDABLO_TLS", "EDABLO_SETUP_CODE"):
    os.environ.pop(k, None)
state = tempfile.mkdtemp(prefix="t2594-boot-")
os.environ["EDABLO_STATE_DIR"] = state
os.environ["BASEROW_ADMIN_EMAIL"] = "edablo-system@example.com"
os.environ["EDABLO_SETUP_PORT"] = "0"
from backend import bootstrap as b, setup_flow as f, setup_room   # noqa: E402

fails, logs = [], []
b.log = logs.append


def check(name, cond, detail=""):
    print(("ok    " if cond else "FAIL  ") + name + ("" if cond else f"\n      {detail}"))
    if not cond:
        fails.append(name)


class Cur:
    def __init__(self):
        self.sql = []

    def execute(self, q, args=()):
        self.sql.append(q.split("(")[0].replace("SELECT ", "").strip())


# ── 1: off ───────────────────────────────────────────────────────────────────
check("EDABLO_SETUP unset: not a browser setup", f.wanted() is False)
opened = []
real_ensure = b.ensure_installation
b.ensure_installation = lambda room=None: opened.append(("ensure", room))
b.start()
check("start() without the switch opens no room and calls the bootstrap as before", opened == [("ensure", None)], opened)
os.environ["EDABLO_SETUP"] = "browser"
opened.clear()
b.start()
check("start() with the switch but not self-hosted: still no room", opened == [("ensure", None)], opened)
b.ensure_installation = real_ensure

rows = {"n": 0}
b._registry_rows = lambda cur: rows["n"]
os.environ.pop("EDABLO_SETUP")
try:
    b.ensure_tenant(Cur())
    msg = ""
except b.BootstrapError as e:
    msg = str(e)
check("without the switch an empty registry asks for EDABLO_ADMIN_EMAIL, as before", "EDABLO_ADMIN_EMAIL is not set" in msg, msg)

# ── 2: on, from the command line ─────────────────────────────────────────────
os.environ["EDABLO_SETUP"] = "Browser"
try:
    f.tenant(Cur(), None)
    msg = ""
except b.BootstrapError as e:
    msg = str(e)
check("with the switch it says: fill in the setup page first", "setup page" in msg and ".env" not in msg, msg)

# ── 3: the fields ────────────────────────────────────────────────────────────
good = {"company": " Acme ", "language": "de", "email": " Owner@Example.org ", "password": "eight888"}
check("a complete submission has no problem", f.browser_problems(good) == {})
for field, value in (("company", "A"), ("company", "x" * 81), ("email", "nobody"), ("email", "a@b"),
                     ("email", "edablo-system@EXAMPLE.com"), ("email", "a" * 250 + "@example.org"),
                     ("password", "seven77"), ("password", "x" * 201), ("language", "fr"), ("language", "")):
    bad = f.browser_problems(dict(good, **{field: value}))
    check(f"{field}={value[:20]!r}: named as the problem", list(bad) == [field], bad)
check("the fields become the tenant's settings (trimmed, lower-case address)",
      f._browser_tenant(good) == {"email": "owner@example.org", "password": "eight888", "owner_name": "",
                                  "name": "Acme", "slug": "main", "language": "de",
                                  "ready": "READY: the owner's account was created on the setup page"},
      f._browser_tenant(good))


# ── 4: the flow ──────────────────────────────────────────────────────────────
class Addr:
    fixed, unconfirmed = [], False

    def __init__(self):
        self.settled = 0

    def status(self): return {}
    def start(self): pass
    def stop(self): pass

    def settle(self):
        self.settled += 1
        return "https://93.184.216.5"


def run(make):
    """One setup_in_browser with a room; `make(settings)` stands for the provisioning."""
    addr = Addr()
    room = setup_room.Room(state, validate=f.browser_problems, address=addr, log=logs.append)
    cur, made = Cur(), []

    def ensure(cur, settings=None):
        made.append(settings)
        return make(settings, len(made))

    b.ensure_tenant = ensure
    out = {}

    def go():
        try:
            out["result"] = f.setup_in_browser(cur, room)
        except b.BootstrapError as e:
            out["error"] = str(e)

    t = threading.Thread(target=go)
    t.start()
    for _ in range(200):
        if room.phase == "ready":
            break
        threading.Event().wait(0.02)
    return room, cur, made, out, t, addr


def submit(room, **over):
    code = next(m for m in reversed(logs) if m.startswith("SETUP CODE: ")).split(": ")[1]
    body = __import__("json").dumps(dict(good, code=code, **over)).encode()
    return room.handle("POST", "/api/setup/create", {"x-forwarded-proto": "https", "content-type": "application/json"},
                       body, "172.18.0.9")[0]


room, cur, made, out, t, addr = run(lambda s, n: ("main", True))
check("the room is opened on a port by itself when no earlier start did", room.serving)
check("the lock is released before anybody is asked to type", cur.sql == ["pg_advisory_unlock"], cur.sql)
check("the submission is accepted", submit(room) == 202)
t.join(5)
check("the tenant is created from the page's fields", made == [f._browser_tenant(good)], made)
check("the lock is taken again for the creation", cur.sql == ["pg_advisory_unlock", "pg_advisory_lock"], cur.sql)
check("it returns what ensure_tenant returned", out.get("result") == ("main", True), out)
check("the room is closed for good", room.phase == "done" and not os.path.exists(room.code_path))
check("the address that works becomes the public address",
      addr.settled == 1 and os.environ.get("EDABLO_PUBLIC_URL") == "https://93.184.216.5")
room.close()

# ── 5: failed, nothing made ──────────────────────────────────────────────────
def flaky(s, n):
    if n == 1:
        raise b.BootstrapError("creating the tenant failed: owner@example.org already exists in Baserow")
    return ("main", True)


room, cur, made, out, t, addr = run(flaky)
submit(room)
for _ in range(200):
    if room.error:
        break
    threading.Event().wait(0.02)
shown = room.handle("GET", "/api/setup/state", {}, b"", "172.18.0.9")[2].decode()
check("the page is told that it failed, without the reason or the address",
      "could not create" in shown and "owner@example.org" not in shown and "Baserow" not in shown, shown)
check("the log has the reason", any("already exists in Baserow" in m for m in logs))
check("the lock is released again while the person corrects it", cur.sql[-1] == "pg_advisory_unlock", cur.sql)
check("the next submission is taken with the same code", submit(room) == 202)
t.join(5)
check("... and creates the tenant", out.get("result") == ("main", True) and len(made) == 2, out)
room.close()

# ── 6: failed half-way ───────────────────────────────────────────────────────
def half(s, n):
    rows["n"] = 1
    raise b.BootstrapError("creating the tenant failed: Baserow stopped answering")


room, cur, made, out, t, addr = run(half)
submit(room)
t.join(5)
check("a creation that left rows behind stops the start", "Baserow stopped answering" in out.get("error", ""), out)
check("... and the room did not go back to taking submissions", room.phase == "creating" and submit(room) == 409)
room.close()
rows["n"] = 0

# ── 7: the marker ────────────────────────────────────────────────────────────
os.environ["EDABLO_SELF_HOSTED"] = "1"
os.environ.pop("EDABLO_PUBLIC_URL", None)
r1 = f.open_setup()
check("no marker: the room answers from the first moment", r1.serving)
r1.close()
f.mark_setup_done()
r2 = f.open_setup()
check("with the marker a start does not open the room", not r2.serving)
room, cur, made, out, t, addr = run(lambda s, n: ("main", True))
check("... but an EMPTY registry opens it all the same (the database decides)", room.serving and room.phase == "ready")
submit(room)
t.join(5)
room.close()
check("no password and no e-mail address in the log",
      not any(good["password"] in m or "owner@example.org" in m.lower() for m in logs
              if "already exists in Baserow" not in m))

# ── 8: a start after the address changed ─────────────────────────────────────
proxy = os.path.join(state, "proxy")
os.makedirs(proxy)
os.environ["EDABLO_PROXY_DIR"] = proxy
with open(os.path.join(state, "address.json"), "w") as fh:
    fh.write('{"confirmed": true, "ip": "93.184.216.5", "names": [], "primary": "https://93.184.216.5"}')
os.environ.pop("EDABLO_PUBLIC_URL", None)
f.open_setup()
check("a start after a setup on the IP: links in e-mails carry the IP",
      os.environ.get("EDABLO_PUBLIC_URL") == "https://93.184.216.5", os.environ.get("EDABLO_PUBLIC_URL"))
os.environ.pop("EDABLO_PUBLIC_URL", None)
os.environ["EDABLO_ADDRESS"] = "panel.example.org"
f.open_setup()
check("then EDABLO_ADDRESS is a domain: after the next start they carry the domain",
      os.environ.get("EDABLO_PUBLIC_URL") == "https://panel.example.org", os.environ.get("EDABLO_PUBLIC_URL"))

# ── 9: `edablo admin-link` before anybody has an account ─────────────────────
# As the image runs it: python3 -m, so the file is loaded as __main__ and setup_flow imports
# it a second time. Only the database is replaced: the start fails inside setup_flow.
run_cli = """
import runpy, sys
from backend import bootstrap as b, setup_flow as f
b._registry_rows = lambda cur: 0
b.ensure_installation = lambda room=None: f.tenant(None, None)
%s
sys.argv = ["bootstrap", "--admin-link"]
runpy._run_module_as_main("backend.bootstrap")
"""


def cli(patch=""):
    env = dict(os.environ, EDABLO_SETUP="browser", PG_HOST="127.0.0.1", PG_PORT="1", EDABLO_BOOTSTRAP_WAIT="1")
    return subprocess.run([sys.executable, "-W", "ignore", "-c", run_cli % patch], cwd=ROOT, capture_output=True,
                          text=True, env=env, timeout=120)


check("the command runs in the copy of the module that setup_flow raises from (one BootstrapError)",
      cli("b.main = lambda: 7").returncode == 7)
p = cli()
check("admin-link without an owner: one FAILED line that says what to do, no traceback",
      p.returncode == 1 and "FAILED: this installation has no account yet" in p.stdout and "Traceback" not in p.stderr,
      (p.returncode, p.stdout[-300:], p.stderr[-300:]))

print()
if fails:
    print(f"{len(fails)} FAILED: " + "; ".join(fails))
    sys.exit(1)
print("all passed")
