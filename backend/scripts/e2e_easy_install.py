#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2594: an installation from the ONE compose file, for real (GitHub Actions: easy-install.yml).

Runs `docker compose up -d` in an empty folder that holds nothing but
selfhosted/easy/docker-compose.yml, and then does what a person and a stranger would do:

  1. the stack starts with no .env, no other file and NO address set; the setup page answers
     over HTTPS on whatever host it is asked for; over plain HTTP it can only be read;
  2. a stranger: another server's address in the Host header changes nothing in the proxy's
     configuration; wrong codes are refused, the sixth try is locked out even with the RIGHT
     code; the stranger learns nothing from the page's state;
  3. the owner, in a real browser at a phone's width, from http://<the server's IP>: on to
     HTTPS, confirms the address with the code, then company, e-mail, password twice
     -> signed in, in the panel;
  4. afterwards every setup route is 404 and the code opens nothing;
  5. a second `up`, a restart and replaced containers: the same secrets (compared by
     checksum, never printed), the same data, still 404, the owner still signs in;
  6. no secret and no password in any container's log;
  7. EDABLO_ADDRESS set later moves the installation, also the links in its e-mails;
  8. how much memory the installation takes at rest (printed, for the ticket).

With E2E_TRAEFIK=1 the same on a server whose ports 80 and 443 belong to a Traefik started
the way Hostinger starts it, with a second app next to edablo: the file is
selfhosted/easy/traefik/docker-compose.yml, and both apps have to answer all the time.

Environment: E2E_IMAGE, E2E_VERSION (the image under test), E2E_OUT (screenshots).
Needs docker with compose, and playwright with the system's Chrome. It gives the machine a
public IP address on its loopback interface and closes the containers' way out to port 443
(so no certificate authority is asked about an address that is not ours): GitHub Actions only.
The test's own Traefik runs in the host's network, where that rule does not reach: its
certificate resolver points at a closed port on the machine instead of Let's Encrypt (T2668).
It takes 80 and 443 on the server's test address only: a GitHub runner may hold 443 on another
address of the same machine (T2666), which the test does itself to have that case every time.
Without Traefik edablo takes every address, as the file says; only on a machine that holds 443
on a 127.x address of its own it gets the test address (T719).
"""
import json
import os
import re
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
IMAGE, VERSION = os.environ.get("E2E_IMAGE", "edablo"), os.environ.get("E2E_VERSION", "ci")
OUT = os.environ.get("E2E_OUT") or tempfile.mkdtemp(prefix="easy-shots-")
IP, STRANGER = "93.184.216.5", "93.184.216.66"
BASE = f"https://{IP}"
OWNER, PASSWORD, COMPANY = "owner@example.org", "Phone-width-2026!", "Acme Workshop"
TRAEFIK = os.environ.get("E2E_TRAEFIK") == "1"
APP = "n8n.example.org"
ENV = dict(os.environ, EDABLO_IMAGE=IMAGE, EDABLO_VERSION=VERSION)
ENV.pop("EDABLO_ADDRESS", None)
fails = []
CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE      # the certificate is the proxy's own


def check(name, cond, detail=""):
    print(("ok    " if cond else "FAIL  ") + name + ("" if cond else f"\n      {detail}"), flush=True)
    if not cond:
        fails.append(name)


def sh(*cmd, cwd=None, ok=True, timeout=1800):
    r = subprocess.run(cmd, cwd=cwd, env=ENV, capture_output=True, text=True, timeout=timeout)
    if ok and r.returncode != 0:
        print(r.stdout[-3000:], r.stderr[-3000:], flush=True)
        raise SystemExit(f"{' '.join(cmd[:4])} ... failed ({r.returncode})")
    return r


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


OPENER = urllib.request.build_opener(NoRedirect(), urllib.request.HTTPSHandler(context=CTX))


def http(method, url, body=None, headers=None, form=None):
    data = None
    h = dict(headers or {})
    if body is not None:
        data, h["Content-Type"] = json.dumps(body).encode(), "application/json"
    if form is not None:
        data = urllib.parse.urlencode(form).encode()
    try:
        with OPENER.open(urllib.request.Request(url, data=data, method=method, headers=h), timeout=20) as r:
            return r.status, r.read().decode("utf-8", "replace"), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace"), dict(e.headers)
    except (OSError, ssl.SSLError) as e:
        return 0, str(e), {}


def state():
    st, body, _ = http("GET", BASE + "/api/setup/state")
    try:
        return st, json.loads(body)
    except ValueError:
        return st, {}


def wait_for(what, cond, minutes):
    end = time.time() + minutes * 60
    while time.time() < end:
        v = cond()
        if v:
            return v
        time.sleep(5)
    sh("docker", "compose", "ps", "-a", cwd=box, ok=False)
    print(sh("docker", "compose", "logs", "--tail", "80", cwd=box, ok=False).stdout[-6000:])
    if TRAEFIK:
        traefik_report()
    raise SystemExit(f"timed out waiting for {what}")


def secret_sums():
    """Checksums of the secret files, computed inside a container. Never the values."""
    r = sh("docker", "run", "--rm", "--network", "none", "-v", "edablo_secret_db:/a:ro", "-v", "edablo_secret_panel:/b:ro",
           "-v", "edablo_db_secret:/c:ro", "--entrypoint", "sh", "postgres:17.12", "-c",
           "sha256sum /a/* /b/* /c/*")
    return sorted(r.stdout.split("\n"))


def proxy_conf():
    return sh("docker", "compose", "exec", "-T", "caddy", "cat", "/proxy/Caddyfile", cwd=box).stdout


if os.environ.get("GITHUB_ACTIONS") != "true":
    raise SystemExit("this changes the machine's network: it runs in GitHub Actions only")
sh("sudo", "ip", "addr", "add", f"{IP}/32", "dev", "lo")
for rule in (["-j", "REJECT", "--reject-with", "tcp-reset"], ["-d", "172.16.0.0/12", "-j", "RETURN"],
             ["-d", "192.168.0.0/16", "-j", "RETURN"]):       # each goes in front of the one before
    sh("sudo", "iptables", "-I", "DOCKER-USER", "-p", "tcp", "--dport", "443", "-m", "conntrack", "--ctstate", "NEW", *rule)

# ── 0: a server with Traefik and another app ─────────────────────────────────
# A fixed release, so that this test does not change by itself. Raise it on purpose: the
# tag AND the digest (that of the multi-platform index, the same `docker pull` prints).
TRAEFIK_IMAGE = "traefik:v3.8.3@sha256:1b619d8d1a5b81c0669c88bb131d09e8fbf578f5105e6d4bc516121ef7db0a09"
# Where the test's Traefik asks for certificates: nothing listens there. Real requests
# for made-up names would count against Let's Encrypt's limits.
NO_CA = "https://127.0.0.1:9/directory"
TRAEFIK_YML = f"""
services:
  traefik:
    image: {TRAEFIK_IMAGE}
    network_mode: host
    restart: unless-stopped
    command:
      - --global.checknewversion=false
      - --providers.docker=true
      - --providers.docker.exposedbydefault=false
      - --entrypoints.web.address={IP}:80
      - --entrypoints.websecure.address={IP}:443
      - --entrypoints.web.http.redirections.entrypoint.to=websecure
      - --entrypoints.web.http.redirections.entrypoint.scheme=https
      - --certificatesresolvers.letsencrypt.acme.caserver={NO_CA}
      - --certificatesresolvers.letsencrypt.acme.httpchallenge=true
      - --certificatesresolvers.letsencrypt.acme.httpchallenge.entrypoint=web
      - --certificatesresolvers.letsencrypt.acme.email=owner@example.org
      - --certificatesresolvers.letsencrypt.acme.storage=/letsencrypt/acme.json
    volumes: ["traefik-letsencrypt:/letsencrypt", "/var/run/docker.sock:/var/run/docker.sock:ro"]
volumes: {{traefik-letsencrypt: {{}}}}
"""
APP_YML = f"""
services:
  app:
    image: traefik/whoami:v1.11.0
    labels:
      - traefik.enable=true
      - traefik.http.routers.n8n.rule=Host(`{APP}`)
      - traefik.http.routers.n8n.entrypoints=websecure
      - traefik.http.routers.n8n.tls.certresolver=letsencrypt
      - traefik.http.services.n8n.loadbalancer.server.port=80
"""


def app_answers():
    r = sh("curl", "-sk", "-m", "10", "--resolve", f"{APP}:443:{IP}", f"https://{APP}/", ok=False)
    return f"Host: {APP}" in r.stdout


# What some GitHub runners have: a program of their own on one address's port 443 (seen
# 2026-12-29, "outbound-proxy" on 127.0.0.2:443). It ends when this test closes its input.
HOLDER = """import socket, sys
s = socket.socket()
try:
    s.bind(("127.0.0.2", 443))
    s.listen()
except OSError:
    pass  # held already: the case is there without us
sys.stdin.read()
"""


def hold_another_443():
    p = subprocess.Popen(["sudo", "python3", "-c", HOLDER], stdin=subprocess.PIPE)
    for _ in range(50):
        if sh("sudo", "ss", "-ltnH", "( src = 127.0.0.2 and sport = :443 )", ok=False).stdout.strip():
            break
        time.sleep(0.2)
    else:
        raise SystemExit("could not hold 127.0.0.2:443 for the test")
    print("      127.0.0.2:443 is held by another program, as on some GitHub runners", flush=True)
    return p


def others_on_443():
    """Addresses of this machine alone (127.x) on which a program of the machine holds port 443. Docker
    then cannot publish it on every address ("address already in use"), whatever our file says: seen
    2026-12-31, twice. Held on any other address it is a fault, and the installation fails."""
    r = sh("sudo", "ss", "-ltnpH", "sport = :443")
    if r.stdout.strip():
        print(f"      port 443 before the start:\n{r.stdout.rstrip()}", flush=True)
    held = [line.split()[3].rsplit(":", 1)[0] for line in r.stdout.splitlines()]
    return sorted(set(held)) if all(re.fullmatch(r"127(\.\d+){3}", a) and a != "127.0.0.1" for a in held) else []


def traefik_report():
    """Why the test's own Traefik does not answer: its state, its log, who holds its ports."""
    name = "traefik-traefik-1"
    for title, cmd in (
            ("state", ("docker", "inspect", "--format", "{{.State.Status}} exit={{.State.ExitCode}} "
                       "restarts={{.RestartCount}} oom={{.State.OOMKilled}} image={{.Config.Image}} "
                       "error={{.State.Error}}", name)),
            ("log, the last lines", ("docker", "logs", "--tail", "60", name)),
            ("who listens on 80 and 443", ("sudo", "ss", "-ltnp", "( sport = :80 or sport = :443 )")),
            ("containers", ("docker", "ps", "-a"))):
        r = sh(*cmd, ok=False)
        print(f"== Traefik, {title} ==\n{(r.stdout + r.stderr)[-6000:]}", flush=True)


def traefik_started(seconds=60):
    """The other app answers through Traefik; if not, say why and stop."""
    end = time.time() + seconds
    while not app_answers():
        if time.time() >= end:
            traefik_report()
            raise SystemExit(f"Traefik did not answer within {seconds} s: its state and log are above")
        time.sleep(1)


def app(when):
    if TRAEFIK:
        check(f"the other app still answers under its own name: {when}", app_answers())


if TRAEFIK:
    holder = hold_another_443()      # kept in a name: its input stays open while the test runs
    for name, text in (("traefik", TRAEFIK_YML), ("app", APP_YML)):
        d = tempfile.mkdtemp(prefix=name + "-")
        with open(os.path.join(d, "docker-compose.yml"), "w") as f:
            f.write(text)
        sh("docker", "compose", "-p", name, "up", "-d", cwd=d)
    traefik_started()
    print(sh("docker", "exec", "traefik-traefik-1", "traefik", "version").stdout, flush=True)
    app("before edablo")
    # Why this server needs a file of its own.
    r = sh("docker", "run", "--rm", "-p", "80:80", "caddy:2.11.9", "true", ok=False)
    check("a published port 80 cannot start next to Traefik", r.returncode != 0 and "in use" in r.stderr, r.stderr[-300:])
    ports = []
    for n in range(3):          # a range, on ports nobody holds: does a new container get the first one again?
        sh("docker", "run", "-d", "--name", "range", "-p", "9180-9181:80", "caddy:2.11.9")
        ports.append(sh("docker", "port", "range", "80").stdout.split()[0].rsplit(":", 1)[-1])
        sh("docker", "rm", "-f", "range")
    print(f"      a port range 9180-9181, the container replaced twice: {ports}", flush=True)

# ── 1: start ─────────────────────────────────────────────────────────────────
box = tempfile.mkdtemp(prefix="easy-install-")
shutil.copy(os.path.join(ROOT, "selfhosted", "easy", *(["traefik"] if TRAEFIK else []), "docker-compose.yml"), box)
check("the folder holds the compose file and nothing else", os.listdir(box) == ["docker-compose.yml"])
t0 = time.time()
others = [] if TRAEFIK else others_on_443()
if others:
    ENV["EDABLO_HTTPS_PORT"] = f"{IP}:443"       # stays for every later `up` too
    print(f"      a program of this machine holds port 443 on {', '.join(others)}, so no program can take it on every\n"
          f"      address: edablo gets {IP}:443. Everything else is as on a server with nothing set.", flush=True)
sh("docker", "compose", "up", "-d", cwd=box)
seen = set()


def ready():
    st, s = state()
    if s.get("phase"):
        seen.add(s["phase"])
    return s if s.get("phase") == "ready" else None


s = wait_for("the setup page to be ready", ready, 25)
print(f"      ready after {time.time() - t0:.0f} s; phases seen: {sorted(seen)}", flush=True)
check("the page said 'preparing' while the database was made, then went on by itself", "preparing" in seen, seen)
check("the setup page answers over HTTPS", s.get("secure") is True, s)
check("its state carries nothing but phase, secure, error, languages, address",
      set(s) <= {"phase", "secure", "error", "languages", "address"}, s)
check("... and names no address: nobody has confirmed one", s.get("address") ==
      {"url": "", "trust": "", "ip": "", "suggest": "", "confirm": True}, s.get("address"))
app("while edablo waits for its owner")
if TRAEFIK:
    st, body, hd = http("GET", f"http://{IP}/")
    check("plain HTTP: Traefik leads to HTTPS", st in (301, 308) and hd.get("Location", "").startswith(BASE), (st, hd))
else:
    st, body, hd = http("GET", f"http://{IP}/")
    check("plain HTTP serves the page that leads to HTTPS", st == 200 and "Set up edablo" in body, st)
    st, body, hd = http("GET", f"http://{IP}/api/setup/state")
    check("... its state names no address either", json.loads(body).get("address") == {}, body)
    for path in ("create", "address", "domain"):
        st, body, hd = http("POST", f"http://{IP}/api/setup/{path}", {"code": "x"})
        check(f"a POST to {path} over plain HTTP reaches nothing", st == 405, st)
st, body, hd = http("GET", BASE + "/")
check("the page is served with the proxy's security headers",
      st == 200 and "Set up edablo" in body and "Strict-Transport-Security" in hd and "X-Frame-Options" in hd, (st, list(hd)))
st, body, _ = http("GET", BASE + "/api/health")
check("/api/health is 503 until an owner exists (programs wait)", st == 503, st)
ps = sh("docker", "compose", "ps", "--format", "json", cwd=box).stdout
published = re.findall(r'"PublishedPort":\s*(\d+)', ps)
check("no port is published" if TRAEFIK else "only 80 and 443 are published",
      set(published) - {"0"} == (set() if TRAEFIK else {"80", "443"}), published)

logs = sh("docker", "compose", "logs", "--no-color", "panel", cwd=box).stdout
m = re.search(r"SETUP CODE: ([0-9A-Z]{4}-[0-9A-Z]{4}-[0-9A-Z]{4})", logs)
check("the setup code is in the panel's log", bool(m))
code = m.group(1) if m else ""

# ── 2a: a stranger names his own server ──────────────────────────────────────
conf = proxy_conf()
for host in (STRANGER, "evil.example"):
    for url in (f"http://{IP}", BASE):
        for path in ("/", "/api/setup/state"):
            http("GET", url + path, headers={"Host": host})
time.sleep(5)
check("another server's address in the Host header: the proxy's configuration is unchanged",
      proxy_conf() == conf and STRANGER not in conf and "tls internal" in conf)
st, s = state()
check("... and the page still names no address", s.get("address", {}).get("url") == "" and s["address"]["confirm"] is True, s)

# ── 2: a stranger (another address than the owner's: a container of its own) ──
stranger = r'''
import json, ssl, sys, urllib.request, urllib.error, http.client
ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
def post(code):
    import socket
    at = (sys.argv[2], 443)
    c = http.client.HTTPSConnection(*at, context=ctx, timeout=20)
    c.sock = ctx.wrap_socket(socket.create_connection(at, 20), server_hostname="localhost")
    body = json.dumps({"code": code, "company": "Mallory", "language": "en", "email": "m@example.net", "password": "password1"})
    c.request("POST", "/api/setup/create", body, {"Content-Type": "application/json", "Host": "localhost",
              "X-Forwarded-For": "8.8.8.8", "X-Forwarded-Proto": "https"})
    r = c.getresponse(); r.read(); return r.status
out = [post("AAAA-AAAA-AAA%d" % i) for i in range(5)]
out.append(post(sys.argv[1]))
print(json.dumps(out))
'''
r = sh("docker", "run", "--rm", "--network", "edablo_default", "--entrypoint", "python3", f"{IMAGE}:{VERSION}",
       "-c", stranger, code, IP if TRAEFIK else "caddy")      # behind Traefik: from outside, through it
got = json.loads(r.stdout.strip().splitlines()[-1])
check("a stranger's five wrong codes: 403 each", got[:5] == [403] * 5, got)
check("... the sixth try is locked out (429) although it carries the RIGHT code, and an invented "
      "X-Forwarded-For does not help", got[5] == 429, got)
st, s = state()
check("the installation is still waiting for its owner", s.get("phase") == "ready", s)

# ── 3: the owner, in a browser at a phone's width ────────────────────────────
from playwright.sync_api import sync_playwright   # noqa: E402

with sync_playwright() as pw:
    b = pw.chromium.launch(channel="chrome")
    ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True,
                        has_touch=True, ignore_https_errors=True)
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(f"http://{IP}/")
    if not TRAEFIK:             # Traefik has sent the browser to https:// already
        page.wait_for_selector("#wait-go", state="visible", timeout=60000)
        check("over plain HTTP the page asks for nothing, it leads to https:// on the same host",
              not page.is_visible("input") and page.inner_text("#wait-go") == f"Open {BASE}", page.inner_text("#wait-go"))
        page.screenshot(path=os.path.join(OUT, "0-http-phone.png"), full_page=True)
        page.click("#wait-go")
    page.wait_for_selector("#address-form", state="visible", timeout=60000)
    check("the owner is asked whether this is the server", page.inner_text("#here") == IP and page.url == BASE + "/", page.url)
    page.screenshot(path=os.path.join(OUT, "0-address-phone.png"), full_page=True)
    page.fill("#code0", "ZZZZ-ZZZZ-ZZZZ")
    page.click("#address-submit")
    page.wait_for_selector("#e-code0:visible", timeout=20000)
    check("a wrong code confirms nothing", "not the setup code" in page.inner_text("#e-code0")
          and state()[1]["address"]["confirm"] is True)
    page.fill("#code0", code)
    page.click("#address-submit")
    t1 = time.time()
    page.wait_for_selector("#form", state="visible", timeout=300000)
    print(f"      from the confirmed address to the form: {time.time() - t1:.0f} s", flush=True)
    check("the code does not have to be typed twice on the same address", page.input_value("#code") == code)
    conf = proxy_conf()
    check("the confirmed address is served; the setup site on every host is gone",
          f"https://{IP} {{" in conf and "https://localhost" not in conf)
    st, _, hd = http("GET", f"http://{IP}/")
    check("plain HTTP now only redirects to HTTPS", st in (301, 302, 308) and hd.get("Location", "").startswith(BASE), st)
    wide = page.evaluate("document.documentElement.scrollWidth > document.documentElement.clientWidth")
    check("at 390 px the form fits the screen (nothing to scroll sideways)", not wide)
    page.screenshot(path=os.path.join(OUT, "1-form-phone.png"), full_page=True)
    page.fill("#code", "ZZZZ-ZZZZ-ZZZZ")
    page.fill("#company", COMPANY)
    page.fill("#email", OWNER)
    page.fill("#password", PASSWORD)
    page.fill("#password2", PASSWORD + "x")
    page.click("#submit")
    page.wait_for_selector("#e-password2:visible", timeout=10000)
    check("two different passwords are caught on the page, nothing is sent",
          "not the same" in page.inner_text("#e-password2"))
    page.fill("#password2", PASSWORD)
    page.click("#submit")
    page.wait_for_selector("#e-code:visible", timeout=20000)
    check("a wrong code is refused, in words", "not the setup code" in page.inner_text("#e-code"), page.inner_text("#e-code"))
    page.screenshot(path=os.path.join(OUT, "2-wrong-code-phone.png"), full_page=True)
    page.fill("#code", code.lower())
    t1 = time.time()
    page.click("#submit")
    page.wait_for_url(re.compile(r"/panel/"), timeout=600000)
    page.wait_for_load_state("networkidle", timeout=120000)
    print(f"      from 'Create my account' to the panel: {time.time() - t1:.0f} s", flush=True)
    me = page.evaluate("fetch('/api/auth/me', {credentials: 'same-origin'}).then(r => r.status)")
    check("the owner ends signed in, in the panel, without typing anything again", me == 200, me)
    page.screenshot(path=os.path.join(OUT, "3-panel-phone.png"))
    check("no script error on the way", errors == [], errors[:3])
    b.close()
app("after the setup")

# ── 4: afterwards ────────────────────────────────────────────────────────────
def after(label):
    for method, path in (("GET", "/api/setup/state"), ("POST", "/api/setup/create"), ("POST", "/api/setup/domain"),
                         ("POST", "/api/setup/address"),
                         ("GET", "/api/setup/echo?n=" + "a" * 32), ("GET", "/setup/app.js")):
        st, body, _ = http(method, BASE + path, {"code": code, "company": "Mallory Ltd", "language": "en",
                                                 "email": "m@example.net", "password": "password1"} if method == "POST" else None)
        check(f"{label}: {method} {path.split('?')[0]} is 404", st == 404, (st, body[:120]))
    st, body, _ = http("POST", BASE + "/api/auth/login", form={"username": OWNER, "password": PASSWORD})
    check(f"{label}: the owner signs in with the password typed on the page", st == 200 and "error" not in body, (st, body[:200]))
    st, body, _ = http("POST", BASE + "/api/auth/login", form={"username": "m@example.net", "password": "password1"})
    check(f"{label}: nobody else has an account", st in (400, 401, 403), st)


wait_for("the panel", lambda: http("GET", BASE + "/api/health")[0] == 200, 5)
after("after setup")
sums = secret_sums()
check("five secret files exist (four made by secrets, and the panel's database password)",
      len([l for l in sums if l.strip()]) == 5, sums and [l.split()[-1] for l in sums if l.strip()])

# ── 5: second up, restart, new containers ────────────────────────────────────
kept_logs = []
for label, cmd in (("a second `up`", ["docker", "compose", "up", "-d"]),
                   ("a restart", ["docker", "compose", "restart"]),
                   ("replaced containers (what an update does)", ["docker", "compose", "up", "-d", "--force-recreate"])):
    # Replacing a container drops its log: what was written so far is kept here.
    kept_logs.append(sh("docker", "compose", "logs", "--no-color", cwd=box).stdout)
    sh(*cmd, cwd=box)
    wait_for(f"the panel after {label}", lambda: http("GET", BASE + "/api/health")[0] == 200, 15)
    check(f"{label}: every secret file is the same, byte for byte", secret_sums() == sums)
    app(label)
    after(label)
kept_logs.append(sh("docker", "compose", "logs", "--no-color", cwd=box).stdout)
# kept_logs[2] = everything up to the restart (first start, second up, restart); [3] = the replaced containers.
lg = "\n".join(l for l in kept_logs[2].splitlines() if l.startswith(("secrets-1", "edablo-secrets-1")))
check("the secrets service made each file at the first start and kept it at the second",
      lg.count(" made ") == 4 and lg.count(" kept ") >= 4, (lg.count(" made "), lg.count(" kept ")))
lg = "\n".join(l for l in kept_logs[3].splitlines() if "secrets-1" in l.split("|")[0])
check("... and kept it when the containers were replaced", " made " not in lg and lg.count(" kept ") == 4, lg[-300:])
check("the setup code was shown at the first start", kept_logs[2].count("SETUP CODE: ") == 1, kept_logs[2].count("SETUP CODE: "))
check("... and never again, by the replaced containers either", "SETUP CODE" not in kept_logs[3])

# ── 6: nothing secret in any log ─────────────────────────────────────────────
all_logs = os.path.join(box, "all.log")
with open(all_logs, "w") as f:
    f.write("\n".join(kept_logs))
r = sh("docker", "run", "--rm", "--network", "none", "-v", "edablo_secret_db:/a:ro", "-v", "edablo_secret_panel:/b:ro",
       "-v", "edablo_db_secret:/c:ro", "-v", f"{all_logs}:/all.log:ro", "--entrypoint", "sh", "postgres:17.12", "-c",
       'n=0; for f in /a/* /b/* /c/*; do n=$((n+1)); grep -qF -- "$(cat "$f")" /all.log && echo "LEAK ${f##*/}"; done; echo "checked $n"')
check("none of the secret files' values is in any container's log", "LEAK" not in r.stdout and "checked 5" in r.stdout, r.stdout)
text = open(all_logs).read()
check("the owner's password is in no log", PASSWORD not in text)
check("the logs are not empty (the check above looked at something)", len(text) > 5000, len(text))

# ── 7: moved to another address ──────────────────────────────────────────────
ENV["EDABLO_ADDRESS"], BASE = "localhost", "https://localhost"
if TRAEFIK or others:
    # Traefik (or edablo, see others_on_443) listens on the server's test address only: this process's requests for
    # "localhost" go there (what `curl --resolve` does), with the same name in TLS and Host.
    resolve = socket.getaddrinfo
    socket.getaddrinfo = lambda host, *a, **k: resolve(IP if host == "localhost" else host, *a, **k)
sh("docker", "compose", "up", "-d", cwd=box)
wait_for("the panel at its new address", lambda: http("GET", BASE + "/api/health")[0] == 200, 15)
after("after EDABLO_ADDRESS was set")
r = sh("docker", "compose", "exec", "-T", "panel", "python3", "-c",
       "from backend.proxy_address import Address; print(Address('/data/state', '/proxy').public_url())", cwd=box)
check("links in e-mails follow EDABLO_ADDRESS, not the address of the setup", r.stdout.split() == [BASE], r.stdout)

# ── 8: memory at rest ────────────────────────────────────────────────────────
time.sleep(90)
print("\n== memory at rest, 90 s after the last start (docker stats; for the ticket) ==", flush=True)
print(sh("docker", "stats", "--no-stream", "--format", "{{.Name}}\t{{.MemUsage}}\t{{.MemPerc}}").stdout, flush=True)
print(sh("free", "-m").stdout, flush=True)
print(sh("docker", "system", "df").stdout, flush=True)
if TRAEFIK:
    traefik_report()
    r = sh("docker", "logs", "traefik-traefik-1", ok=False)
    lg = r.stdout + r.stderr
    # NO_CA in the log shows that certificates were asked for, and where.
    check("Traefik asked for certificates only at the closed port, never at Let's Encrypt",
          NO_CA in lg and "letsencrypt.org" not in lg, lg[-600:])

sh("docker", "compose", "down", "-v", cwd=box, ok=False)
print()
if fails:
    print(f"{len(fails)} FAILED: " + "; ".join(fails))
    sys.exit(1)
print("all passed")
