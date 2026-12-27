#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2594: selfhosted/easy/docker-compose.yml, the ONE file an installation starts from.

  1. it stands alone: no .env, no file beside it, no variable that must be set, no build;
  2. it does not drift from selfhosted/docker-compose.yml: every service is compared with
     its twin there, and each difference is listed HERE with its reason. A change in
     either file that is not on the list fails, and so does a listed difference that is
     gone (the list cannot rot);
  3. images are the ones the full package pins;
  4. the secrets script, run for real (sh): makes four files of the right shape, a second
     run changes nothing, a damaged file is made again, no value is printed;
  5. the proxy's start script, run for real with a stand-in `caddy`: waits for the
     configuration, loads a changed one, survives a refused one, stops on TERM;
  6. the image's entrypoint reads the secret files only when asked to, never over a
     variable that is set, and prints no value;
  7. only the proxy publishes ports; only the panel serves the setup page.
  8. selfhosted/easy/traefik/docker-compose.yml, for a server whose ports 80 and 443 belong
     to a Traefik (Hostinger), is the first file with the changes in TRAEFIK below and no other.
     `test_easy_compose.py --write` writes it again after a change of the first file.
Static: no Docker. The real start is the workflow easy-install.yml.
"""
import base64
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time

import yaml

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
EASY = os.path.join(ROOT, "selfhosted", "easy", "docker-compose.yml")
BASE = os.path.join(ROOT, "selfhosted", "docker-compose.yml")
fails = []


def check(name, cond, detail=""):
    print(("ok    " if cond else "FAIL  ") + name + ("" if cond else f"\n      {detail}"))
    if not cond:
        fails.append(name)


def read(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


easy_text, base_text = read(EASY), read(BASE)
easy, base = yaml.safe_load(easy_text), yaml.safe_load(base_text)
env_example = dict(l.split("=", 1) for l in read(os.path.join(ROOT, "selfhosted", ".env.example")).splitlines()
                   if re.match(r"^[A-Z_]+=", l))

# ── 8: the file for a server with Traefik ────────────────────────────────────
# Why a second file: a published port that is taken makes `up` fail, and a range (80-81) gives
# out the NEXT port at the next start, so the panel would move away from its address.
TRAEFIK_FILE = os.path.join(ROOT, "selfhosted", "easy", "traefik", "docker-compose.yml")
TRAEFIK = [
    ("# edablo on your own server, from this ONE file: panel + Baserow + Postgres + HTTPS.\n#\n",
     """# edablo on your own server, from this ONE file: panel + Baserow + Postgres + HTTPS.
#
# FOR A SERVER WHERE TRAEFIK RUNS ALREADY and holds the ports 80 and 443 (a new server at
# Hostinger, "Docker and Traefik"). On any other server take the file one folder up.
# Traefik hands every HTTPS connection to edablo that no other app has a Host rule for, and
# does not open it: edablo has its own certificate. Other apps next to it (n8n) keep their
# addresses. It needs Traefik's Docker provider and an entrypoint named websecure on 443.
#
# Written by backend/scripts/test_easy_compose.py --write from the file one folder up.
#
"""),
    ("""#       EDABLO_TLS         external = another proxy in front ends HTTPS; this one serves
#                          plain HTTP on EDABLO_HTTP_PORT to it. Needs EDABLO_ADDRESS.
#       EDABLO_HTTP_PORT, EDABLO_HTTPS_PORT   other ports than 80 and 443
""", ""),
    ("    EDABLO_TLS: ${EDABLO_TLS:-}\n", "    EDABLO_TLS: passthrough\n"),
    ("""    ports:
      - "${EDABLO_HTTP_PORT:-80}:80"
      - "${EDABLO_HTTPS_PORT:-443}:443"
""", """    # No port is published: Traefik holds 80 and 443 and reaches this container by itself.
    # An app with a Host rule of its own goes first; what is left comes here, still encrypted.
    # The PROXY header carries the visitor's address, which wrong codes are counted by.
    labels:
      traefik.enable: "true"
      traefik.tcp.routers.edablo.rule: HostSNI(`*`)
      traefik.tcp.routers.edablo.entrypoints: websecure
      traefik.tcp.routers.edablo.tls.passthrough: "true"
      traefik.tcp.routers.edablo.service: edablo
      traefik.tcp.services.edablo.loadbalancer.server.port: "443"
      traefik.tcp.services.edablo.loadbalancer.proxyprotocol.version: "2"
"""),
]


def behind_traefik(text):
    for old, new in TRAEFIK:
        if text.count(old) != 1:
            raise SystemExit(f"selfhosted/easy/docker-compose.yml: found {text.count(old)} times, not once:\n{old}")
        text = text.replace(old, new)
    return text


if "--write" in sys.argv:
    os.makedirs(os.path.dirname(TRAEFIK_FILE), exist_ok=True)
    with open(TRAEFIK_FILE, "w", encoding="utf-8") as f:
        f.write(behind_traefik(easy_text))
    print("written: selfhosted/easy/traefik/docker-compose.yml")
    sys.exit(0)
check("the file for Traefik is the first file with the listed changes (else: --write)",
      os.path.exists(TRAEFIK_FILE) and read(TRAEFIK_FILE) == behind_traefik(easy_text))
second = yaml.safe_load(read(TRAEFIK_FILE))
check("... it publishes no port at all", not [n for n, s in second["services"].items() if s.get("ports")])
check("... only the proxy is offered to Traefik", [n for n, s in second["services"].items() if s.get("labels")] == ["caddy"])
check("... and it is the same project with the same volumes", second["name"] == easy["name"] and second["volumes"] == easy["volumes"])

# ── 1: it stands alone ───────────────────────────────────────────────────────
body = "\n".join(l for l in easy_text.splitlines() if not l.lstrip().startswith("#"))
check("no env_file", "env_file" not in body)
check("no build", not any("build" in s for s in easy["services"].values()))
binds = [v for s in easy["services"].values() for v in s.get("volumes", [])
         if isinstance(v, str) and v.split(":")[0].startswith((".", "/", "~"))]
check("no file or folder of the host is mounted", binds == [], binds)
check("every volume used is declared", {v.split(":")[0] for s in easy["services"].values() for v in s.get("volumes", [])}
      <= set(easy["volumes"]))
check("no variable that must be set (${X:?...} or a bare ${X} / $X)",
      not re.search(r"\$\{[A-Za-z_]+:?\?", body) and not re.search(r"\$\{[A-Za-z_]+\}", body)
      and not re.search(r"(?<!\$)\$[A-Za-z_]", body.replace("$$", "")),
      re.findall(r"\$\{[A-Za-z_]+:?\?[^}]*\}|\$\{[A-Za-z_]+\}", body))
check("the project name is fixed, as in the full package", easy["name"] == base["name"] == "edablo")

# ── 2: no drift ──────────────────────────────────────────────────────────────
IMG = "${EDABLO_IMAGE:-" + env_example["EDABLO_IMAGE"] + "}:${EDABLO_VERSION:-stable}"
REQ = "${EDABLO_IMAGE:?set EDABLO_IMAGE in .env (see .env.example)}:${EDABLO_VERSION:-stable}"


def paths(a, b, at=""):
    """Every path at which two parsed services differ."""
    if isinstance(a, dict) and isinstance(b, dict):
        out = set()
        for k in set(a) | set(b):
            if k not in a or k not in b:
                out.add(f"{at}{k}")
            else:
                out |= paths(a[k], b[k], f"{at}{k}.")
        return out
    return set() if a == b else {at.rstrip(".")}


PANEL_ENV = {
    "environment.EDABLO_MODE": "always one company: nothing to choose without a terminal",
    "environment.EDABLO_SETUP": "the owner is asked for in the browser",
    "environment.EDABLO_SETUP_CODE": "a typed setup code, for a control panel without a log view",
    "environment.EDABLO_PROXY_DIR": "the panel writes the proxy's configuration",
    "environment.EDABLO_ADDRESS": "the address set by hand",
    "environment.EDABLO_TLS": "another proxy in front",
    "environment.EDABLO_SECRETS_DIR": "secrets come from files, not from .env",
    "environment.FILE_TOKEN_KEY": "read from its file by the image",
    "environment.BASEROW_ADMIN_EMAIL": "was in .env",
    "environment.ANTHROPIC_API_KEY": "was in .env",
    "environment.N8N_WEBHOOK_HOSTS": "was in .env", "environment.N8N_WEBHOOK_SECRET": "was in .env",
    "environment.EDABLO_SMTP_HOST": "was in .env", "environment.EDABLO_SMTP_PORT": "was in .env",
    "environment.EDABLO_SMTP_SECURITY": "was in .env", "environment.EDABLO_SMTP_USER": "was in .env",
    "environment.EDABLO_SMTP_PASSWORD": "was in .env", "environment.EDABLO_SMTP_FROM": "was in .env",
    "environment.EDABLO_RECOVERY": "Recovery in the panel is not in the one-file installation: it is switched on with ./recovery.sh, a file of the folder",
    "env_file": "there is no .env",
    "image": "a default instead of a value that must be in .env",
    "volumes": "plus the secret files and the proxy's configuration",
}
ALLOWED = {
    "postgres": {"environment.POSTGRES_PASSWORD": "from a file", "environment.POSTGRES_PASSWORD_FILE": "from a file",
                 "volumes": "plus the secret file", "depends_on": "after the secrets exist"},
    "db-setup": {"environment.EDABLO_RECOVERY": "no Recovery in the panel here: no role for it is made",
                 "image": "the panel's image carries the script; no file beside the compose file",
                 "user": "that image does not start as root", "entrypoint": "reads the password file, then the same script",
                 "environment.PGPASSWORD": "from a file", "volumes": "the secret file instead of the script"},
    "baserow": {"entrypoint": "reads the password file, then the image's own start",
                "environment.DATABASE_PASSWORD": "from a file", "volumes": "plus the secret file",
                "environment.BASEROW_AMOUNT_OF_GUNICORN_WORKERS": "2 by default: a 4 GB server, and nobody to add swap"},
    "panel": dict(PANEL_ENV, ports="reached through the proxy only",
                  **{"depends_on.secrets": "after the secrets exist"}),
    "jobs": dict(PANEL_ENV, **{"environment.EDABLO_ADMIN_PASSWORD": "there is no such variable here",
                               "environment.EDABLO_ADMIN_PASSWORD_HASH": "nor this one"}),
    "mcp": {"image": "a default", "ports": "reached through the proxy only",
            "environment.EDABLO_MCP_ALLOWED_HOSTS": "EDABLO_ADDRESS takes the place of EDABLO_DOMAIN"},
    "gotenberg": {"profiles": "PDF is always on: a profile needs a variable"},
    "print-gate": {"profiles": "PDF is always on"},
    "clean-up": {k: v for k, v in PANEL_ENV.items() if k != "volumes"},
    "office": {}, "office-gate": {}, "cad-gate": {},
    "cad": {"image": "a default"},
    "caddy": {"profiles": "always on: it is how the installation is reached",
              "command": "loads the configuration the panel writes, again when it changes",
              "environment": "no EDABLO_DOMAIN: the panel knows the address",
              "volumes": "the panel's configuration instead of a file beside the compose file"},
}
check("services of the full package that are left out: the route server (it needs a map on the host) "
      "and Recovery in the panel (T2642: it needs ./recovery.sh and its worker script beside the compose file)",
      set(base["services"]) - set(easy["services"]) == {"osrm", "recovery"}, set(base["services"]) - set(easy["services"]))
check("services added: secrets only", set(easy["services"]) - set(base["services"]) == {"secrets"})
for name in sorted(set(easy["services"]) & set(base["services"])):
    diff = paths(base["services"][name], easy["services"][name])
    allowed = set(ALLOWED.get(name, {}))
    check(f"{name}: differs from the full package only where listed", diff <= allowed, sorted(diff - allowed))
    check(f"{name}: every listed difference is still there", allowed <= diff, sorted(allowed - diff))
for svc in ("panel", "jobs", "mcp", "cad"):
    want = IMG + ("-cad" if svc == "cad" else "")
    if svc == "cad":     # a name of its own, for an EDABLO_VERSION that ends with a digest (T2657)
        want = "${EDABLO_CAD_IMAGE:-" + want + "}"
    check(f"{svc}: the image is the full package's with its default filled in",
          easy["services"][svc]["image"] == want
          and base["services"][svc]["image"] == ("${EDABLO_CAD_IMAGE:-" + REQ + "-cad}" if svc == "cad" else REQ), easy["services"][svc]["image"])
check("db-setup runs the script of the full package from the image",
      easy["services"]["db-setup"]["image"] == IMG
      and easy["services"]["db-setup"]["entrypoint"][-1].endswith("exec sh /app/selfhosted/db-setup.sh")
      and os.path.exists(os.path.join(ROOT, "selfhosted", "db-setup.sh"))
      and "COPY selfhosted ./selfhosted" in read(os.path.join(ROOT, "Dockerfile")))
check("the panel's volumes: the full package's, then the two new ones",
      easy["services"]["panel"]["volumes"] == base["services"]["panel"]["volumes"]
      + ["secret_panel:/run/secret-panel:ro", "proxy_config:/proxy"])
check("networks are the same", easy["networks"] == base["networks"])
check("volumes: the full package's (without Recovery's) plus secret_db, secret_panel, proxy_config",
      set(easy["volumes"]) == (set(base["volumes"]) - {"recovery_data"}) | {"secret_db", "secret_panel", "proxy_config"})

# ── 3: images ────────────────────────────────────────────────────────────────
base_images = {s["image"] for s in base["services"].values()}
for name, s in sorted(easy["services"].items()):
    img = s["image"]
    check(f"{name}: image {img.split(':-')[-1][:40]} is one the full package pins",
          img in base_images or img.replace(":-" + env_example["EDABLO_IMAGE"] + "}", ":?set EDABLO_IMAGE in .env (see .env.example)}") in base_images, img)
check("Baserow's version is the one .env.example names",
      easy["services"]["baserow"]["image"] == "${BASEROW_IMAGE:-" + env_example["BASEROW_IMAGE"] + "}")

# ── 7: who is reachable ──────────────────────────────────────────────────────
with_ports = sorted(n for n, s in easy["services"].items() if s.get("ports"))
check("only the proxy publishes ports", with_ports == ["caddy"], with_ports)
check("... 80 and 443, movable", easy["services"]["caddy"]["ports"]
      == ["${EDABLO_HTTP_PORT:-80}:80", "${EDABLO_HTTPS_PORT:-443}:443"])
check("the panel is set up in the browser; jobs never serves that page",
      easy["services"]["panel"]["environment"]["EDABLO_SETUP"] == "browser"
      and easy["services"]["jobs"]["environment"]["EDABLO_SETUP"] == "")
check("the proxy reads the configuration and cannot write it",
      "proxy_config:/proxy:ro" in easy["services"]["caddy"]["volumes"])
check("the superuser's password is mounted for Postgres, Baserow and db-setup only",
      sorted(n for n, s in easy["services"].items() if any(str(v).startswith("secret_db:") for v in s.get("volumes", [])))
      == ["baserow", "db-setup", "postgres", "secrets"])
check("the panel's secrets are mounted for the panel and jobs only (read-only)",
      sorted(n for n, s in easy["services"].items() if any(str(v).startswith("secret_panel:") for v in s.get("volumes", [])))
      == ["jobs", "panel", "secrets"])
check("the secrets service has no network at all", easy["services"]["secrets"]["network_mode"] == "none")
check("no secret is written in the file",
      not re.search(r"(PASS|PASSWORD|KEY|SECRET|TOKEN)[A-Z_]*:\s*[\"']?[A-Za-z0-9][A-Za-z0-9+_=-]{11,}", body))

# ── 4: the secrets script, for real ──────────────────────────────────────────
box = tempfile.mkdtemp(prefix="t2594-easy-")
script = easy["services"]["secrets"]["command"][0].replace("$$", "$")
for d in ("secret/db", "secret/panel", "proxy"):
    os.makedirs(os.path.join(box, d))
local = "chown() { :; }\n" + script.replace("/secret/", box + "/secret/").replace(" /proxy", " " + box + "/proxy")


def run_secrets():
    return subprocess.run(["sh", "-c", local], capture_output=True, text=True)


def files():
    out = {}
    for d in ("secret/db", "secret/panel"):
        for n in sorted(os.listdir(os.path.join(box, d))):
            os.chmod(os.path.join(box, d), 0o700)
            p = os.path.join(box, d, n)
            os.chmod(p, 0o600)
            with open(p, "rb") as f:
                out[n] = f.read()
            os.chmod(p, 0o400)
    return out


r1 = run_secrets()
check("first run: exit 0", r1.returncode == 0, r1.stdout + r1.stderr)
modes = {n: stat.S_IMODE(os.stat(os.path.join(box, d, n)).st_mode) for d in ("secret/db", "secret/panel")
         for n in os.listdir(os.path.join(box, d))}
first = files()
check("four files", sorted(first) == ["baserow-admin-pass", "baserow-token-key", "file-token-key", "pg-password"], sorted(first))
check("each is readable by its owner only", set(modes.values()) == {0o400}, modes)
check("pg-password and baserow-admin-pass: 48 hex characters",
      all(re.fullmatch(rb"[0-9a-f]{48}", first[n]) for n in ("pg-password", "baserow-admin-pass")))
check("file-token-key: 64 hex characters", bool(re.fullmatch(rb"[0-9a-f]{64}", first["file-token-key"])))
key = first["baserow-token-key"]
check("baserow-token-key: 32 random bytes, url-safe base64 (what Fernet takes)",
      len(key) == 44 and len(base64.urlsafe_b64decode(key)) == 32 and b"+" not in key and b"/" not in key, key[:4])
try:
    from cryptography.fernet import Fernet
    Fernet(key)
    check("... accepted by Fernet itself", True)
except ImportError:
    print("skip  cryptography is not installed here: Fernet itself not asked")
check("all four differ", len(set(first.values())) == 4)
check("the log says 'made' four times and prints no value",
      r1.stdout.count("made") == 4 and not any(v.decode() in r1.stdout + r1.stderr for v in first.values()), r1.stdout)
r2 = run_secrets()
check("second run: exit 0, every file kept byte for byte", r2.returncode == 0 and files() == first, r2.stdout + r2.stderr)
check("... the log says 'kept' four times and prints no value",
      r2.stdout.count("kept") == 4 and "made" not in r2.stdout
      and not any(v.decode() in r2.stdout for v in first.values()), r2.stdout)
p = os.path.join(box, "secret/panel/file-token-key")
os.chmod(os.path.join(box, "secret/panel"), 0o700)
os.chmod(p, 0o600)
open(p, "w").close()
r3 = run_secrets()
third = files()
check("an empty file is made again, the other three are kept",
      r3.returncode == 0 and len(third["file-token-key"]) == 64
      and all(third[n] == first[n] for n in first if n != "file-token-key"), r3.stdout + r3.stderr)
check("no half-written file is left behind", not any(n.endswith(".new") for n in third))

# ── 5: the proxy's start script, for real ────────────────────────────────────
px = os.path.join(box, "proxy")
bindir = os.path.join(box, "bin")
os.mkdir(bindir)
calls = os.path.join(box, "caddy.log")
with open(os.path.join(bindir, "caddy"), "w") as f:
    f.write(f'''#!/bin/sh
echo "$1" >> {calls}
case "$1" in
  run) trap 'echo stopped >> {calls}; exit 0' TERM; while :; do sleep 0.2; done ;;
  reload) grep -q BROKEN "$3" && exit 1; exit 0 ;;
esac
''')
os.chmod(os.path.join(bindir, "caddy"), 0o755)
wrapper = easy["services"]["caddy"]["command"][2].replace("$$", "$").replace("/proxy/Caddyfile", px + "/Caddyfile") \
    .replace("sleep 3", "sleep 0.3").replace("sleep 2", "sleep 0.2")
proc = subprocess.Popen(["sh", "-c", wrapper], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                        env=dict(os.environ, PATH=bindir + ":" + os.environ["PATH"]), start_new_session=True)


def log():
    return read(calls).split() if os.path.exists(calls) else []


def until(cond, s=6.0):
    end = time.time() + s
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.1)
    return False


time.sleep(0.6)
check("without a configuration the proxy is not started", log() == [], log())
with open(px + "/Caddyfile", "w") as f:
    f.write("one\n")
check("it starts when the panel has written one", until(lambda: log() == ["run"]), log())
time.sleep(0.8)
check("an unchanged configuration is not loaded again", log() == ["run"], log())
with open(px + "/Caddyfile", "w") as f:
    f.write("two\n")
check("a changed one is loaded", until(lambda: log() == ["run", "reload"]), log())
with open(px + "/Caddyfile", "w") as f:
    f.write("BROKEN\n")
check("a refused one is tried once", until(lambda: log() == ["run", "reload", "reload"]), log())
time.sleep(0.8)
check("... and the proxy goes on running with the one before", proc.poll() is None and log().count("reload") == 2, log())
os.killpg(proc.pid, signal.SIGTERM)
try:
    proc.wait(8)
except subprocess.TimeoutExpired:
    os.killpg(proc.pid, signal.SIGKILL)
out = proc.stdout.read()
check("TERM stops the proxy and the script", proc.returncode is not None and "stopped" in log(), (proc.returncode, log()))
check("the script says what it did", "refused" in out and "changed" in out, out)

# ── 6: the entrypoint ────────────────────────────────────────────────────────
ep = read(os.path.join(ROOT, "selfhosted", "entrypoint.sh"))
m = re.search(r"\nif \[ -n \"\$\{EDABLO_SECRETS_DIR:-\}\" \].*?\nfi\n", ep, re.S)
check("the entrypoint has the block that reads the secret files", bool(m))
block = m.group(0) if m else ""
sd = os.path.join(box, "epsecrets")
os.mkdir(sd)
for n, v in (("baserow-admin-pass", "admin-secret-value"), ("baserow-token-key", "token-secret-value")):
    with open(os.path.join(sd, n), "w") as f:
        f.write(v)


def entry_vars(env, arg="serve"):
    r = subprocess.run(["bash", "-c", "exec 3>&1 1>&2\nset -- " + arg + "\n" + block +
                        '\necho "A=${BASEROW_ADMIN_PASS:-} T=${BASEROW_TOKEN_KEY:-} F=${FILE_TOKEN_KEY:-}" >&3'],
                       capture_output=True, text=True, env=dict({"PATH": os.environ["PATH"]}, **env))
    return r.stdout.strip(), r.stderr


got, err = entry_vars({})
check("without EDABLO_SECRETS_DIR nothing is read and nothing is said", got == "A= T= F=" and err == "", (got, err))
got, err = entry_vars({"EDABLO_SECRETS_DIR": sd})
check("with it: the files become the variables", got == "A=admin-secret-value T=token-secret-value F=", got)
check("... a missing file is named, without any value", "file-token-key is missing" in err
      and "secret-value" not in err, err)
got, err = entry_vars({"EDABLO_SECRETS_DIR": sd, "BASEROW_ADMIN_PASS": "from-env"})
check("a variable that is set is not replaced", got.startswith("A=from-env "), got)
got, err = entry_vars({"EDABLO_SECRETS_DIR": sd}, "mcp")
check("the MCP server gets none of them", got == "A= T= F=" and err == "", (got, err))
got, err = entry_vars({"EDABLO_SECRETS_DIR": sd}, "healthcheck")
check("nor does the health check", got == "A= T= F=" and err == "", (got, err))

shutil.rmtree(box, ignore_errors=True)
print()
if fails:
    print(f"{len(fails)} FAILED: " + "; ".join(fails))
    sys.exit(1)
print("all passed")
