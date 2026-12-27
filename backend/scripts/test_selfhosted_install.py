#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2388: the one-command installer (site/install.sh) against a fake `docker`.

What runs for real: install.sh itself under /bin/sh, init-env.sh with the real openssl,
the installation files of selfhosted/ (taken "out of the image" by the fake), and a real
HTTP server for the health check. What is faked: docker and its answers.

  1. a fresh install without questions: .env readable by the owner only, the answers in
     it, the health check asked, the owner's password REMOVED from .env afterwards, and
     NO secret anywhere in what the installer printed (password, PG_PASS, Baserow
     admin password, token keys);
  2. run again: only started and checked, no secret regenerated;
  3. no password: the one-time link from the panel's log is printed;
  4. a service that is not running, a panel that does not answer: exit 1, said so;
  5. the domain: written as a URL it is cleaned up; a wrong one is refused;
  6. no Docker and no permission to install: nothing is installed, exit 1;
  7. not x86-64: refused before anything else;
  8. the swap file (T2557): asked for on a small server without swap, all or nothing, never
     touching a swap or a /swapfile that is there. Paths and swap tools are stand-ins here;
     the real swap is made in GitHub Actions (installer-swap.yml, e2e_install_swap.sh);
  9. a password typed on a terminal is asked twice and never shown (T2559), and only its hash
     is ever written, whatever ends the installer (T2658);
 10. no group of the server is changed (T2656); for real: e2e_install_sudo.py.
The real thing, from a clean Ubuntu and Debian without Docker, is the ticket's run in an
isolated systemd container; see T2388.
"""
import os
import pty
import re
import select
import shutil
import socket
import stat
import subprocess
import sys
import tempfile

import bcrypt

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
INSTALL = os.path.join(ROOT, "site", "install.sh")
SH = os.path.join(ROOT, "selfhosted")
fails = []


def check(name, cond, detail=""):
    print(("ok    " if cond else "FAIL  ") + name + ("" if cond else f"\n      {detail}"))
    if not cond:
        fails.append(name)


box = tempfile.mkdtemp(prefix="t2388-install-")

# The installation files as the image carries them (/app/selfhosted), as one tar.
files_tar = os.path.join(box, "selfhosted.tar")
subprocess.run(["tar", "-cf", files_tar, "-C", SH, "."], check=True)

FAKE = r'''#!/bin/sh
# docker, as far as install.sh asks it
echo "$*" >> "$LOG"
case "$*" in
  "info") exit 0 ;;
  "info --format {{.DockerRootDir}}") echo "$BOX"; exit 0 ;;
  "version --format {{.Server.Version}}") echo 99.0.0; exit 0 ;;
  "compose version --short") echo "${COMPOSE_VER:-2.30.1}"; exit 0 ;;
  pull*) echo "denied" >&2; exit 1 ;;
  "image inspect"*) exit 0 ;;
  "run --rm --no-healthcheck --network none --entrypoint tar"*) cat "$FILES_TAR"; exit 0 ;;
  "run "*" hash-password") [ "${OLD_IMAGE:-}" != 1 ] || { echo "exec: hash-password: not found" >&2; exit 127; }
     exec python3 "$BOX/hash.py" ;;
esac
[ "$1" = compose ] || exit 0
shift
case "$*" in
  "ps -aq panel") [ "${HAS_PANEL:-}" != 1 ] || echo 0123abcd; exit 0 ;;
  "up -d")
     [ "${FAIL:-}" != up ] || exit 1
     # the panel starts answering /api/health
     [ "${FAIL:-}" = health ] || { sleep "${HEALTH_DELAY:-0}"; exec python3 "$BOX/health.py" "$HEALTH_PORT"; } >/dev/null 2>&1 &
     echo $! > "$BOX/health.pid"; sleep 0.5; exit 0 ;;
  "up -d --no-deps panel") touch "$BOX/remade"; exit 0 ;;
  "logs --no-color panel")
     # SECOND_START: the panel that was made anew is not ready at the first question
     if [ "${SECOND_START:-}" = slow ] && [ -f "$BOX/remade" ] && [ ! -f "$BOX/asked" ]; then
       touch "$BOX/asked"; echo "panel-1  | preparing"; exit 0
     fi
     if [ "${NO_PASSWORD:-}" = 1 ]; then
       echo "panel-1  | SET THE PASSWORD OF THE ADMIN (o@example.com) -- one-time link, valid 72 hours:"
       echo "panel-1  |   http://localhost:8080/panel/invite/ONE-TIME-TOKEN"
     fi
     echo "panel-1  | installation ready: edablo 1.0.0"; exit 0 ;;
  "ps -a --format {{.Service}} {{.State}} {{.ExitCode}}")
     printf 'postgres running 0\nbaserow running 0\npanel running 0\n'
     [ "${FAIL:-}" = dbsetup ] && echo "db-setup exited 1" || echo "db-setup exited 0"
     [ "${FAIL:-}" = service ] && echo "jobs exited 1" || echo "jobs running 0"; exit 0 ;;
  "ps --format {{.Service}}") printf 'postgres\nbaserow\npanel\njobs\n'; exit 0 ;;
esac
exit 0
'''
HEALTH = r'''import sys, http.server
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200 if self.path == "/api/health" else 404); self.end_headers()
    def log_message(self, *a): pass
http.server.HTTPServer(("127.0.0.1", int(sys.argv[1])), H).serve_forever()
'''
fake_dir = os.path.join(box, "fakebin")
os.makedirs(fake_dir)
with open(os.path.join(fake_dir, "docker"), "w") as f:
    f.write(FAKE)
os.chmod(os.path.join(fake_dir, "docker"), 0o755)
# `edablo hash-password` is the real line of the image's entrypoint
with open(os.path.join(SH, "entrypoint.sh"), encoding="utf-8") as f, open(os.path.join(box, "hash.py"), "w") as g:
    g.write(re.search(r"hash-password\) exec python3 -c '([^']*)'", f.read()).group(1) + "\n")
with open(os.path.join(box, "health.py"), "w") as f:
    f.write(HEALTH)


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def stop_health():
    pid_file = os.path.join(box, "health.pid")
    if os.path.exists(pid_file):
        with open(pid_file) as f:
            pid = f.read().strip()
        if pid:
            subprocess.run(["kill", pid], capture_output=True)
        os.remove(pid_file)


def run(target, path=None, port=None, **env_extra):
    log = os.path.join(box, "docker.log")
    open(log, "w").close()
    port = port or free_port()
    env = {
        "PATH": path or (fake_dir + os.pathsep + os.environ["PATH"]),
        "HOME": box, "LOG": log, "BOX": box, "FILES_TAR": files_tar,
        "HEALTH_PORT": str(port), "EDABLO_PORT": str(port),
        "EDABLO_DIR": target, "EDABLO_IMAGE": "edablo", "EDABLO_VERSION": "local",
        "EDABLO_INSTALL_PACKAGES": "0",
        # the box is in /tmp, often a small tmpfs: section 7 tests the disk check itself
        "EDABLO_SKIP_CHECKS": "1",
    }
    env.update({k: str(v) for k, v in env_extra.items()})
    # stdin and the terminal are not there: every question takes its variable or default
    p = subprocess.run(["setsid", "sh", INSTALL], env=env, stdin=subprocess.DEVNULL,
                       capture_output=True, text=True, timeout=120)
    stop_health()
    with open(log) as f:
        return p, p.stdout + p.stderr, f.read()


def env_file(d):
    out = {}
    if not os.path.exists(os.path.join(d, ".env")):
        return out
    with open(os.path.join(d, ".env")) as f:
        for line in f:
            m = re.match(r"^([A-Z_]+)=(.*)$", line.rstrip("\n"))
            if m:
                out[m.group(1)] = m.group(2)
    return out


def hash_of(d, value):
    """Does .env hold the hash of this password, and the password itself nowhere?"""
    line = env_file(d).get("EDABLO_ADMIN_PASSWORD_HASH", "")
    with open(os.path.join(d, ".env"), encoding="utf-8") as f:
        return value not in f.read() and line[:1] == line[-1:] == "'" and bcrypt.checkpw(value.encode(), line[1:-1].encode())


SECRETS = ("PG_PASS", "BASEROW_ADMIN_PASS", "BASEROW_TOKEN_KEY", "FILE_TOKEN_KEY")
PASSWORD = "Test pass#1$x"

# ── 1. fresh install ─────────────────────────────────────────────────────────
d1 = os.path.join(box, "one")
p, out, calls = run(d1, EDABLO_ADMIN_EMAIL="owner@example.com", EDABLO_ADMIN_PASSWORD=PASSWORD,
                    EDABLO_DOMAIN="", EDABLO_TENANT_NAME="Acme Kitchen", EDABLO_LANGUAGE="pl")
check("fresh install: exit 0", p.returncode == 0, out[-1500:])
e = env_file(d1) if os.path.exists(os.path.join(d1, ".env")) else {}
mode = stat.S_IMODE(os.stat(os.path.join(d1, ".env")).st_mode) if e else 0
check(".env is readable by the owner only (600)", mode == 0o600, oct(mode))
check("every secret generated", all(len(e.get(k, "")) >= 32 for k in SECRETS),
      {k: len(e.get(k, "")) for k in SECRETS})
check("answers written to .env", e.get("EDABLO_ADMIN_EMAIL") == "owner@example.com"
      and e.get("EDABLO_TENANT_NAME") == "'Acme Kitchen'" and e.get("EDABLO_LANGUAGE") == "pl"
      and e.get("EDABLO_IMAGE") == "edablo" and e.get("EDABLO_VERSION") == "local", e)
check("neither the owner's password nor its hash is in .env after the start",
      e.get("EDABLO_ADMIN_PASSWORD") == "" and e.get("EDABLO_ADMIN_PASSWORD_HASH") == ""
      and PASSWORD not in open(os.path.join(d1, ".env")).read(), "still set")
check("the password is in no docker command", PASSWORD not in calls and "hash-password" in calls, calls)
log = calls.splitlines() if isinstance(calls, str) else list(calls)
AGAIN = "compose up -d --no-deps panel"        # the running panel had the password from .env
check("the panel is made again without the password, before the health check",
      AGAIN in log and log.index(AGAIN) < next(i for i, c in enumerate(log) if c.startswith("compose ps -a")), log)
check("the installer says the password was not written down", "It was not written to .env" in out, out[-800:])
leaked = [k for k in SECRETS if e.get(k) and e[k] in out] + (["password"] if PASSWORD in out else [])
check("no secret in what the installer printed", not leaked, leaked)
check("a first start says how long it usually takes", "usually takes about 6 minutes" in out, out[-900:])
ADMIN_LINK = "compose exec panel edablo admin-link"
check("the end says how to get in without the password", "Cannot sign in?" in out and ADMIN_LINK in out, out[-800:])
check("the health check asked the panel", "/api/health answers" in out, out[-800:])
check("all services checked", "Services  all running" in out, out[-800:])
check("the stack was started", "compose up -d" in calls, calls)
check("ports checked before .env exists (nothing listens on the panel's port)", "Port " in out)

# ── 2. run again ─────────────────────────────────────────────────────────────
before = env_file(d1)
p, out, calls = run(d1, port=int(before["EDABLO_PORT"]))
check("run again: exit 0", p.returncode == 0, out[-1500:])
check("run again: the panel is not restarted, no word of a first start",
      AGAIN not in calls and "first start" not in out, (calls, out[-900:]))
check("run again: the way back in is still said", ADMIN_LINK in out, out[-800:])
check("run again: says the installation exists", "There is already an installation" in out)
check("run again: no secret regenerated", env_file(d1) == before)
check("run again: nothing downloaded", "pull" not in calls, calls)

# ── 3. no password: the one-time link ───────────────────────────────────────
d3 = os.path.join(box, "link")
p, out, _ = run(d3, EDABLO_ADMIN_EMAIL="o@example.com", EDABLO_ADMIN_PASSWORD="", NO_PASSWORD=1)
check("no password: exit 0 and the one-time link printed",
      p.returncode == 0 and "/panel/invite/ONE-TIME-TOKEN" in out, out[-800:])
check("no password: nothing claims a password was removed", "password you chose" not in out)

# ── 4. something does not run ────────────────────────────────────────────────
p, out, _ = run(os.path.join(box, "svc"), EDABLO_ADMIN_EMAIL="o@example.com", FAIL="service")
check("a stopped service: exit 1, named", p.returncode == 1 and "Not running: jobs (exited)" in out, out[-800:])
check("db-setup that finished (exited 0) is not a stopped service (T2451)", "db-setup" not in out, out[-800:])
p, out, _ = run(os.path.join(box, "dbs"), EDABLO_ADMIN_EMAIL="o@example.com", FAIL="dbsetup")
check("db-setup that failed: exit 1, named (T2451)",
      p.returncode == 1 and "Not running: db-setup (exited)" in out, out[-800:])
p, out, _ = run(os.path.join(box, "hl"), EDABLO_ADMIN_EMAIL="o@example.com", FAIL="health",
                HEALTH_TRIES=2)
check("a panel that does not answer: exit 1", p.returncode == 1 and "does not answer" in out, out[-800:])
# "installation ready" comes a few seconds before the panel listens (T2344, a clean server)
d_slow = os.path.join(box, "slow")
p, out, _ = run(d_slow, EDABLO_ADMIN_EMAIL="o@example.com", EDABLO_ADMIN_PASSWORD="Slow-Start-Pass-1",
                HEALTH_DELAY=4)
check("a panel that answers a few seconds later: exit 0", p.returncode == 0, out[-800:])
check("... and the hash is removed from .env", not env_file(d_slow).get("EDABLO_ADMIN_PASSWORD_HASH"))
# T2564: the panel made anew without the password is waited for like the first one
for name in ("remade", "asked"):
    if os.path.exists(os.path.join(box, name)):
        os.remove(os.path.join(box, name))
p, out, calls = run(os.path.join(box, "again"), EDABLO_ADMIN_EMAIL="o@example.com",
                    EDABLO_ADMIN_PASSWORD="Slow-Start-Pass-1", SECOND_START="slow")
after = calls.split("up -d --no-deps panel", 1)[-1]
check("a second start that is not ready at once: exit 0", p.returncode == 0, out[-800:])
check("... its log is asked until it says ready, before the health check",
      after.split("ps -a", 1)[0].count("logs --no-color panel") >= 2, after[:800])

# ── 5. the domain ────────────────────────────────────────────────────────────
d5 = os.path.join(box, "dom")
p, out, _ = run(d5, EDABLO_ADMIN_EMAIL="o@example.com", EDABLO_DOMAIN="https://Panel.Example.invalid/",
                EDABLO_NO_START=1, EDABLO_HTTP_PORT=free_port(), EDABLO_HTTPS_PORT=free_port())
e = env_file(d5) if os.path.exists(os.path.join(d5, ".env")) else {}
check("a domain written as a URL is cleaned up; HTTPS profile and public URL set",
      p.returncode == 0 and e.get("EDABLO_DOMAIN") == "panel.example.invalid"
      and e.get("COMPOSE_PROFILES") == "pdf,https"
      and e.get("EDABLO_PUBLIC_URL") == "https://panel.example.invalid", out[-800:] + str(e))
check("a domain that does not resolve: a warning, not a stop", "does not resolve yet" in out, out[-800:])
for bad in ("panel_example.com", "localhost", "a..b.com", "-x.example.com", "x.com:8080"):
    p, out, _ = run(os.path.join(box, "bad"), EDABLO_ADMIN_EMAIL="o@example.com", EDABLO_DOMAIN=bad)
    check(f"a wrong domain is refused: {bad}", p.returncode == 1 and "is not a domain name" in out, out[-500:])
    check(f"... and nothing is created for it: {bad}", not os.path.exists(os.path.join(box, "bad", ".env")))
    shutil.rmtree(os.path.join(box, "bad"), ignore_errors=True)
held = socket.socket()
held.bind(("127.0.0.1", 0))
held.listen(1)
p, out, _ = run(os.path.join(box, "busy"), EDABLO_ADMIN_EMAIL="o@example.com", EDABLO_DOMAIN="panel.example.invalid",
                EDABLO_HTTP_PORT=held.getsockname()[1], EDABLO_HTTPS_PORT=free_port())
held.close()
if shutil.which("ss"):
    check("a port that is taken is refused before .env exists",
          p.returncode == 1 and "is taken on this server" in out
          and not os.path.exists(os.path.join(box, "busy", ".env")), out[-600:])
p, out, _ = run(os.path.join(box, "cv"), EDABLO_ADMIN_EMAIL="o@example.com", COMPOSE_VER="2.17.0")
check("Compose older than 2.20 is refused", p.returncode == 1 and "too old" in out, out[-500:])


# T2492: every answer is checked before .env exists; nothing with a line end reaches it
OK_MAIL = {"EDABLO_ADMIN_EMAIL": "o@example.com"}
for what, extra in (
        ("a line end in the organisation", {"EDABLO_TENANT_NAME": "A\nEDABLO_BIND=0.0.0.0"}),
        ("a carriage return in the organisation", {"EDABLO_TENANT_NAME": "A\rB"}),
        ("a line end in the domain", {"EDABLO_DOMAIN": "a.example.com\nb"}),
        ("BASEROW_WORKERS that is no number", {"BASEROW_WORKERS": "3; x"}),
        ("BASEROW_WORKERS 0", {"BASEROW_WORKERS": "0"}),
        ("a port that is no number", {"EDABLO_HTTP_PORT": "80x"}),
        ("a mode that does not exist", {"EDABLO_MODE": "both"})):
    d = os.path.join(box, "refused")
    p, out, _ = run(d, **{**OK_MAIL, **extra})
    check(f"refused: {what}; no .env is left", p.returncode == 1 and "ERROR:" in out
          and not os.path.exists(os.path.join(d, ".env")) and not os.path.exists(os.path.join(d, ".env.new")), out[-500:])
    shutil.rmtree(d, ignore_errors=True)
# awk fails halfway through writing .env.new (a full disk): the copy of the secrets goes away
real_awk = shutil.which("awk")
bad_awk = tempfile.mkdtemp(dir=box, prefix="awk-")
with open(os.path.join(bad_awk, "awk"), "w") as f:
    f.write('#!/bin/sh\n[ -n "${K:-}" ] && { cat .env; exit 1; }\nexec %s "$@"\n' % real_awk)
os.chmod(os.path.join(bad_awk, "awk"), 0o755)
d = os.path.join(box, "halfway")
p, out, _ = run(d, path=bad_awk + os.pathsep + fake_dir + os.pathsep + os.environ["PATH"], **OK_MAIL)
check("a failed write of .env stops the installer and leaves no .env.new",
      p.returncode == 1 and "Could not write" in out and not os.path.exists(os.path.join(d, ".env.new")), out[-500:])
p = subprocess.run(["sh", "-c", 'umask 077; exec setsid sh "$0"', INSTALL], capture_output=True, text=True, stdin=subprocess.DEVNULL,
                   env={"PATH": fake_dir + os.pathsep + os.environ["PATH"], "HOME": box, "BOX": box, "FILES_TAR": files_tar,
                        "LOG": os.path.join(box, "docker.log"), "EDABLO_DIR": os.path.join(box, "umask"), "EDABLO_IMAGE": "edablo",
                        "EDABLO_VERSION": "local", "EDABLO_SKIP_CHECKS": "1", "EDABLO_NO_START": "1",
                        "EDABLO_PORT": str(free_port()), **OK_MAIL})
modes = {f: stat.S_IMODE(os.stat(os.path.join(box, "umask", f)).st_mode) for f in ("Caddyfile", "db-setup.sh", "restore.sh", ".env")}
check("installed with umask 077 the containers can still read their files; .env stays private",
      modes == {"Caddyfile": 0o644, "db-setup.sh": 0o755, "restore.sh": 0o755, ".env": 0o600}, {k: oct(v) for k, v in modes.items()})


# ── 6 + 7. a PATH without docker, and another architecture ──────────────────
def bin_without(*names, extra=None):
    """A PATH directory with every command of this system except `names`."""
    b = tempfile.mkdtemp(dir=box, prefix="bin-")
    for part in os.environ["PATH"].split(os.pathsep):
        if not os.path.isdir(part) or part == fake_dir:
            continue
        for n in os.listdir(part):
            t = os.path.join(b, n)
            if n in names or n in (extra or {}) or os.path.lexists(t):
                continue
            os.symlink(os.path.join(part, n), t)
    for n, body in (extra or {}).items():
        with open(os.path.join(b, n), "w") as f:
            f.write("#!/bin/sh\n" + body)
        os.chmod(os.path.join(b, n), 0o755)
    return b


apt_log = os.path.join(box, "apt.log")
nodocker = bin_without("docker", extra={"apt-get": f'echo "$*" >> {apt_log}\n',
                                        "sudo": f'echo "sudo $*" >> {apt_log}\n'})
p, out, _ = run(os.path.join(box, "nd"), path=nodocker, EDABLO_ADMIN_EMAIL="o@example.com")
debian_like = os.path.exists("/etc/os-release") and re.search(
    r"^(ID|ID_LIKE)=.*(debian|ubuntu)", open("/etc/os-release").read(), re.M)
if debian_like:
    check("no Docker, no permission to install: exit 1, nothing installed",
          p.returncode == 1 and "Nothing was installed" in out and not os.path.exists(apt_log),
          out[-800:])
    check("... and it says how to get Docker", "docs.docker.com/engine/install/" in out
          and "EDABLO_INSTALL_PACKAGES=1" in out, out[-800:])
else:
    check("no Docker on a system it cannot install on: exit 1, nothing installed",
          p.returncode == 1 and not os.path.exists(apt_log), out[-800:])

# T2656: nobody gets into the group docker without asking for it, whoever installs Docker.
# Everything the installer does with sudo is written down; "docker" answers only through it.
GROUPS = r"\b(usermod|gpasswd|groupadd|groupmod|adduser|addgroup|newgrp|vigr)\b"
sudo_log = os.path.join(box, "sudo.log")
group_log = os.path.join(box, "group.log")
group_tools = {n: f'echo "{n} $*" >> {group_log}\n' for n in
               ("usermod", "gpasswd", "groupadd", "groupmod", "adduser", "addgroup", "newgrp", "vigr")}
real_fake = os.path.join(box, "docker-answers")
shutil.copy(os.path.join(fake_dir, "docker"), real_fake)
DENIED = f'[ "$AS_ROOT" = 1 ] || {{ echo "permission denied" >&2; exit 1; }}\nexec {real_fake} "$@"\n'
for present in (True, False):
    if not present and not debian_like:
        continue
    what = "Docker is there" if present else "the installer installs Docker"
    b = bin_without("docker", extra={**group_tools, "id": '[ "$1" = -u ] && echo 1000 || echo anna\n'})
    with open(os.path.join(b, "docker.new"), "w") as f:
        f.write("#!/bin/sh\n" + DENIED)
    os.chmod(os.path.join(b, "docker.new"), 0o755)
    if present:
        os.rename(os.path.join(b, "docker.new"), os.path.join(b, "docker"))
    for n, body in (("sudo", f'echo "$*" >> {sudo_log}\n[ "$1" != -n ] || shift\ncase "$1" in\n'
                             '  docker) AS_ROOT=1; export AS_ROOT; exec "$@" ;;\n'
                             f'  env) case "$*" in *docker-ce*) mv {b}/docker.new {b}/docker ;; esac ;;\n'
                             '  tee) cat >/dev/null ;;\n'
                             '  usermod|gpasswd|groupadd|groupmod|adduser|addgroup|sh) "$@" ;;\nesac\nexit 0\n'),):
        p_sudo = os.path.join(b, n)
        if os.path.lexists(p_sudo):
            os.remove(p_sudo)
        with open(p_sudo, "w") as f:
            f.write("#!/bin/sh\n" + body)
        os.chmod(p_sudo, 0o755)
    for old in (sudo_log, group_log):
        if os.path.exists(old):
            os.remove(old)
    p, out, _ = run(os.path.join(box, f"nogroup-{present}"), path=b, EDABLO_ADMIN_EMAIL="o@example.com", EDABLO_SWAP="0",
                    EDABLO_ADMIN_PASSWORD="No-Group-1", EDABLO_INSTALL_PACKAGES="1")
    asked = open(sudo_log).read() if os.path.exists(sudo_log) else ""
    check(f"{what}, the user is not in its group: installed with sudo", p.returncode == 0 and "edablo is running" in out
          and (present or "docker-ce" in asked), out[-1200:])
    check(f"{what}: no group is changed", not os.path.exists(group_log) and not re.search(GROUPS, asked), asked)
    check(f"{what}: every command it prints has sudo", "sudo docker compose exec panel edablo admin-link" in out
          and "back up with sudo ./backup.sh" in out and not re.search(r"(?<!sudo )docker compose [a-z]", out), out[-1200:])
    check(f"{what}: the way into the group stands next to what it means",
          "Whoever is in the group docker has full control of the server." in out, out[-1500:])

arm = bin_without("uname", extra={"uname": 'case "$1" in -m) echo aarch64 ;; *) echo Linux ;; esac\n'})
p, out, calls = run(os.path.join(box, "arm"), path=fake_dir + os.pathsep + arm, EDABLO_ADMIN_EMAIL="o@example.com")
check("not x86-64: refused before Docker is asked anything",
      p.returncode == 1 and "x86-64" in out and calls == "", out[-500:] + calls)

small_df = bin_without("df", extra={"df": 'printf "Filesystem 1024-blocks Used Available Capacity Mounted on\\n'
                                           '/dev/x 20000000 18000000 2000000 90%% /\\n"\n'})
p, out, calls = run(os.path.join(box, "disk"), path=fake_dir + os.pathsep + small_df,
                    EDABLO_ADMIN_EMAIL="o@example.com", EDABLO_SKIP_CHECKS="")
check("less than 10 GB free: refused before anything is downloaded",
      p.returncode == 1 and "Only 1 GB free" in out and "EDABLO_SKIP_CHECKS=1" in out and "pull" not in calls,
      out[-600:] + calls)
p, out, calls = run(os.path.join(box, "disk2"), path=fake_dir + os.pathsep + small_df,
                    EDABLO_ADMIN_EMAIL="o@example.com", EDABLO_NO_START=1)
check("... and EDABLO_SKIP_CHECKS=1 goes on with a warning",
      p.returncode == 0 and "WARNING: Only 1 GB free" in out, out[-600:])

# ── 8. the swap file ─────────────────────────────────────────────────────────
# A copy of install.sh whose system paths lie in a folder of this test. Nothing here can
# reach the swap or the fstab of the machine it runs on: that is checked first.
SYSTEM = ("/proc/meminfo", "/proc/swaps", "/etc/fstab", "/swapfile")
LINE = "/swapfile none swap sw 0 0"


def swap_run(name, mem=4000000, swap=0, tty=None, fail="", fstab="/dev/sda1 / ext4 defaults 0 1\n",
             existing=None, free_gb=50, sudo=True, again=False, **env_extra):
    """One run on a server as described; returns (exit code, output, state of the server)."""
    root = os.path.join(box, "swap-" + name)
    path = {s: os.path.join(root, os.path.basename(s)) for s in SYSTEM}
    if not again:
        os.makedirs(root)
        with open(path["/proc/meminfo"], "w") as f:
            f.write(f"MemTotal: {mem} kB\nSwapTotal: {swap} kB\n")
        with open(path["/proc/swaps"], "w") as f:
            f.write("Filename Type Size Used Priority\n")
        with open(path["/etc/fstab"], "w") as f:
            f.write(fstab)
        if existing is not None:
            with open(path["/swapfile"], "w") as f:
                f.write(existing)
        copy = open(INSTALL, encoding="utf-8").read()
        for s in SYSTEM:
            copy = copy.replace(s, path[s])
        with open(os.path.join(root, "install.sh"), "w", encoding="utf-8") as f:
            f.write(copy)
        tools = os.path.join(root, "bin")
        os.makedirs(tools)
        own = path["/swapfile"]
        bodies = {
            # refuses any path but the test's own
            "fallocate": f'[ "$3" = {own} ] || exit 9\n[ "$FAIL_AT" = fallocate ] && {{ echo "not supported" >&2; exit 1; }}\necho data > "$3"\n',
            "mkswap": f'[ "$1" = {own} ] || exit 9\n[ "$FAIL_AT" = mkswap ] && exit 1\necho swap > "$1"\n',
            "swapon": f'[ "$1" = {own} ] || exit 9\n[ "$FAIL_AT" = swapon ] && {{ echo "swapon failed: Operation not permitted" >&2; exit 1; }}\n'
                      f'[ "$FAIL_AT" = silent ] && exit 0\necho "$1 file 2097148 0 -2" >> {path["/proc/swaps"]}\n'
                      f'sed -i "s/^SwapTotal:.*/SwapTotal: 2097148 kB/" {path["/proc/meminfo"]}\n',
            "swapoff": f'[ "$1" = {own} ] || exit 9\nsed -i "\\|^$1 |d" {path["/proc/swaps"]}\n',
            "df": f'printf "F 1024-blocks Used Available Capacity Mounted\\n/dev/x 1 1 {free_gb * 1048576} 1%% /\\n"\n',
            "id": '[ "$1" = -u ] && echo 1000 || echo tester\n',
        }
        if sudo:
            bodies["sudo"] = '[ "$1" = -n ] && shift\nexec "$@"\n'
        for n, body in bodies.items():
            with open(os.path.join(tools, n), "w") as f:
                f.write("#!/bin/sh\n" + body)
            os.chmod(os.path.join(tools, n), 0o755)
    left = re.sub("|".join(re.escape(path[s]) for s in SYSTEM), "", open(os.path.join(root, "install.sh")).read())
    if any(s in left for s in SYSTEM):
        raise SystemExit("the copy of install.sh still names a real system path")
    base = os.environ["PATH"] if sudo else bin_without("sudo", "docker")
    env = {"PATH": os.pathsep.join([os.path.join(root, "bin"), fake_dir, base]), "HOME": box, "BOX": box,
           "LOG": os.path.join(box, "docker.log"), "FILES_TAR": files_tar, "FAIL_AT": fail,
           "EDABLO_DIR": os.path.join(root, "edablo"), "EDABLO_IMAGE": "edablo", "EDABLO_VERSION": "local",
           "EDABLO_ADMIN_EMAIL": "o@example.com", "EDABLO_ADMIN_PASSWORD": "Swap-Test-1", "EDABLO_DOMAIN": "",
           "EDABLO_TENANT_NAME": "Ab", "EDABLO_LANGUAGE": "en", "EDABLO_PORT": str(free_port()),
           "EDABLO_INSTALL_PACKAGES": "0", "EDABLO_NO_START": "1"}
    env.update(env_extra)
    cmd = ["sh", os.path.join(root, "install.sh")]
    if tty is None:
        p = subprocess.run(["setsid"] + cmd, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
        code, out = p.returncode, p.stdout + p.stderr
    else:                                        # a real terminal, and `tty` typed on it
        pid, fd = pty.fork()
        if pid == 0:
            os.execvpe("sh", cmd, env)
        os.write(fd, tty.encode())
        raw = b""
        while True:
            try:
                part = os.read(fd, 65536)
            except OSError:
                break
            if not part:
                break
            raw += part
        code, out = os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]), raw.decode(errors="replace")
    state = {k: (open(v).read() if os.path.exists(v) else None) for k, v in path.items()}
    return code, out.replace(root, ""), {
        "file": state["/swapfile"], "on": path["/swapfile"] in state["/proc/swaps"],
        "fstab": state["/etc/fstab"].replace(root, ""),
        "mode": stat.S_IMODE(os.stat(path["/swapfile"]).st_mode) if state["/swapfile"] is not None else None}


FSTAB = "/dev/sda1 / ext4 defaults 0 1\n"
ASKS = "Add a 2 GB swap file"
BY_HAND = "sudo mkswap /swapfile && sudo swapon /swapfile"
UNTOUCHED = {"file": None, "on": False, "fstab": FSTAB, "mode": None}
ADDED = {"file": "swap\n", "on": True, "fstab": FSTAB + LINE + "\n", "mode": 0o600}

c, out, st = swap_run("yes", tty="\n")
check("swap: a small server without swap is asked, Enter = yes: made, on, 600, in fstab",
      c == 0 and ASKS in out and st == ADDED, (c, st, out[-900:]))
c, out, st = swap_run("yes", tty="\n", again=True)
check("swap: the second run asks nothing and changes nothing",
      c == 0 and ASKS not in out and "==> Swap" not in out and st == ADDED, (c, st, out[-900:]))
c, out, st = swap_run("no", tty="n\n")
check("swap: no = nothing changes, the commands are printed, the installation goes on",
      c == 0 and ASKS in out and st == UNTOUCHED and BY_HAND in out and "Prepared in" in out, (c, st, out[-900:]))
c, out, st = swap_run("notty")
check("swap: without a terminal nothing is made, the commands are printed",
      c == 0 and st == UNTOUCHED and BY_HAND in out, (c, st, out[-900:]))
c, out, st = swap_run("var1", EDABLO_SWAP="1")
check("swap: EDABLO_SWAP=1 makes it without a terminal", c == 0 and st == ADDED, (c, st, out[-900:]))
c, out, st = swap_run("var0", tty="\n", EDABLO_SWAP="0")
check("swap: EDABLO_SWAP=0 is not asked, nothing changes", c == 0 and ASKS not in out and st == UNTOUCHED, (c, st, out[-900:]))
c, out, st = swap_run("has", swap=2097148, EDABLO_SWAP="1")
check("swap: 2 GB of swap already there: not a word, nothing changes",
      c == 0 and "==> Swap" not in out and st == UNTOUCHED, (c, st, out[-900:]))
c, out, st = swap_run("little", swap=524284, EDABLO_SWAP="1")
check("swap: 512 MB is too little: the file is added next to it", c == 0 and st == ADDED, (c, st, out[-900:]))
c, out, st = swap_run("big", mem=8000000, EDABLO_SWAP="1")
check("swap: 8 GB of RAM: nothing offered", c == 0 and "==> Swap" not in out and st == UNTOUCHED, (c, st, out[-900:]))
c, out, st = swap_run("file", existing="someone's", EDABLO_SWAP="1")
check("swap: a /swapfile that is there but not in use is left alone",
      c == 0 and st["file"] == "someone's" and not st["on"] and st["fstab"] == FSTAB
      and "leaves it alone" in out, (c, st, out[-900:]))
own_line = os.path.join(box, "swap-line", "swapfile") + " none swap sw 0 0\n"
c, out, st = swap_run("line", fstab=FSTAB + own_line, EDABLO_SWAP="1")
check("swap: a line that is already in fstab is not written twice", c == 0 and st == ADDED, (c, st, out[-900:]))
for at, why in (("fallocate", "not supported"), ("mkswap", ""), ("swapon", "Operation not permitted"),
                ("silent", "does not list")):
    c, out, st = swap_run("fail-" + at, fail=at, EDABLO_SWAP="1")
    check(f"swap: {at} fails: said why, everything removed, the installation goes on",
          c == 0 and st == UNTOUCHED and "no swap added" in out and why in out and "Prepared in" in out, (c, st, out[-900:]))
c, out, st = swap_run("disk", free_gb=11, EDABLO_SWAP="1")
check("swap: 11 GB free on a new server: not made, so the images still fit",
      c == 0 and st == UNTOUCHED and "11 GB free" in out, (c, st, out[-900:]))
c, out, st = swap_run("nosudo", sudo=False, EDABLO_SWAP="1")
if os.getuid() != 0:
    check("swap: neither root nor sudo: nothing is made, the commands are printed",
          c == 0 and st == UNTOUCHED and "needs root" in out and BY_HAND in out, (c, st, out[-900:]))
c, out, st = swap_run("glue", fstab=FSTAB.rstrip("\n"), EDABLO_SWAP="1")
check("swap: an fstab without a line end at the end does not get two entries on one line",
      c == 0 and st == ADDED, (c, st, out[-900:]))

# ── 9. the password typed on a terminal (T2559) ─────────────────────────────
NEW, AGAIN_Q = "Password, at least 8 characters", "The same password again"


def typed_run(name, answers, ask=(), **env_extra):
    """A real terminal: every answer is typed only when its question is on the screen.
    Returns (exit code, the whole screen, questions left unanswered, .env)."""
    d = os.path.join(box, "typed-" + name)
    env = {"PATH": fake_dir + os.pathsep + os.environ["PATH"], "HOME": box, "BOX": box,
           "LOG": os.path.join(box, "docker.log"), "FILES_TAR": files_tar, "EDABLO_DIR": d,
           "EDABLO_IMAGE": "edablo", "EDABLO_VERSION": "local", "EDABLO_ADMIN_EMAIL": "o@example.com",
           "EDABLO_DOMAIN": "", "EDABLO_TENANT_NAME": "Ab", "EDABLO_LANGUAGE": "en",
           "EDABLO_PORT": str(free_port()), "EDABLO_INSTALL_PACKAGES": "0", "EDABLO_SKIP_CHECKS": "1",
           "EDABLO_SWAP": "0", "EDABLO_NO_START": "1"}
    env.update(env_extra)
    for name_of_variable in ask:                 # these are asked on the terminal
        del env[name_of_variable]
    pid, fd = pty.fork()
    if pid == 0:
        os.execvpe("sh", ["sh", INSTALL], env)
    screen, seen, left = b"", 0, list(answers)
    while True:
        if not select.select([fd], [], [], 30)[0]:
            os.kill(pid, 9)
            break
        try:
            part = os.read(fd, 65536)
        except OSError:
            break
        if not part:
            break
        screen += part
        if left and left[0][0].encode() in screen[seen:]:
            question, answer = left.pop(0)
            seen = len(screen)
            os.write(fd, (answer + "\n").encode())
    code = os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1])
    return code, screen.decode(errors="replace"), left, env_file(d)


c, out, left, e = typed_run("same", [(NEW, "Typed-Pass-1"), (AGAIN_Q, "Typed-Pass-1")])
check("typed twice the same: goes on, that password is the one in .env",
      c == 0 and not left and out.count(AGAIN_Q) == 1 and "not the same" not in out
      and hash_of(os.path.join(box, "typed-same"), "Typed-Pass-1"), (c, left, out[-900:]))
check("a typed password is never on the screen", "Typed-Pass" not in out, out[-900:])
c, out, left, e = typed_run("differ", [(NEW, "Typed-Pass-1"), (AGAIN_Q, "Typed-Pasa-1"),
                                       (NEW, "Other-Pass-2"), (AGAIN_Q, "Other-Pass-2")])
check("two different passwords: said so, asked from the start, the second pair is taken",
      c == 0 and not left and "not the same" in out and out.count(NEW) == 2
      and hash_of(os.path.join(box, "typed-differ"), "Other-Pass-2"), (c, left, out[-900:]))
check("... and none of them is on the screen", "-Pas" not in out, out[-900:])
c, out, left, e = typed_run("short", [(NEW, "short"), (NEW, "Long-Enough-3"), (AGAIN_Q, "Long-Enough-3")])
check("too short: said why, asked again without asking to repeat it",
      c == 0 and not left and "it is too short" in out and out.count(AGAIN_Q) == 1
      and hash_of(os.path.join(box, "typed-short"), "Long-Enough-3"), (c, left, out[-900:]))
c, out, left, e = typed_run("empty", [(NEW, "")])
check("Enter for a one-time link: nothing to repeat",
      c == 0 and not left and AGAIN_Q not in out and not e.get("EDABLO_ADMIN_PASSWORD_HASH"), (c, out[-900:]))
FROM_VAR = "-".join(["From", "Variable", "1"])   # built: a literal here reads as a key to gitleaks
c, out, left, e = typed_run("var", [], EDABLO_ADMIN_PASSWORD=FROM_VAR, PASSWORD_AGAIN="x")
check("a password from the variable is not asked at all",
      c == 0 and NEW not in out and AGAIN_Q not in out and hash_of(os.path.join(box, "typed-var"), FROM_VAR),
      (c, out[-900:]))

# T2559: what is typed or given arrives exactly, here as its hash (T2658), below as text


def env_read(d, key="EDABLO_ADMIN_PASSWORD"):
    r = subprocess.run(["sh", "-c", '. "$1"; env_get "$3" "$2"', "sh",
                        os.path.join(SH, "env-read.sh"), os.path.join(d, ".env"), key], capture_output=True, text=True)
    return r.returncode, r.stdout


BS, Q = chr(92), chr(39)          # a backslash and a single quote
VALUES = (("spaces at both ends", "  two ends  "), ("an apostrophe", "Joe" + Q + "s kitchen"),
          ("a backslash at the end", "longenough" + BS), ("a backslash in the middle", "long" + BS + "enough"),
          ("a backslash before an apostrophe", "long" + BS + Q + "enough"),
          ("two backslashes at the end", "longenough" + BS * 2),
          ("quotes, dollar and hash", 'a"b $HOME #c ' + Q + "d" + Q + " ${X}"),
          ("... and a backslash at the end", 'a"b $HOME ' + Q + BS),
          ("Polish letters", "zażółć-gęślą"))
for i, (what, value) in enumerate(VALUES):
    c, out, left, e = typed_run("v%d" % i, [(NEW, value), (AGAIN_Q, value)])
    check(f"typed, {what}: the hash is of what was typed", c == 0 and not left
          and hash_of(os.path.join(box, "typed-v%d" % i), value), (c, left, out[-600:]))
for i, (what, value) in enumerate(VALUES):
    d = os.path.join(box, "given-%d" % i)
    p, out, _ = run(d, EDABLO_ADMIN_EMAIL="o@example.com", EDABLO_ADMIN_PASSWORD=value, EDABLO_NO_START=1)
    check(f"from the variable, {what}: the hash is of what was given", p.returncode == 0 and hash_of(d, value), out[-600:])
    check(f"... and not printed: {what}", value not in out)
d = os.path.join(box, "given-full")
p, out, _ = run(d, EDABLO_ADMIN_EMAIL="o@example.com", EDABLO_ADMIN_PASSWORD="end" + Q + "of-line" + BS)
check("nothing of such a password is in .env after the start",
      p.returncode == 0 and env_read(d) == (0, "") == env_read(d, "EDABLO_ADMIN_PASSWORD_HASH")
      and "password you chose" in out, out[-600:])

# T2658: whatever ends the installer, no start password stays in clear text
SECRET_PASS = "-".join(["Left", "Behind", "9"])
MAIL = {"EDABLO_ADMIN_EMAIL": "o@example.com"}
p, out, _ = run(os.path.join(box, "nostart"), EDABLO_ADMIN_PASSWORD=SECRET_PASS, EDABLO_NO_START=1, **MAIL)
check("EDABLO_NO_START=1: only the hash is in .env, and the installer says so", p.returncode == 0
      and hash_of(os.path.join(box, "nostart"), SECRET_PASS) and "only its hash is" in out, out[-600:])
p, out, _ = run(os.path.join(box, "failup"), EDABLO_ADMIN_PASSWORD=SECRET_PASS, FAIL="up", **MAIL)
check("the start fails: only the hash is in .env", p.returncode != 0 and hash_of(os.path.join(box, "failup"), SECRET_PASS), out[-600:])
p, out, _ = run(os.path.join(box, "oldimage"), EDABLO_ADMIN_PASSWORD=SECRET_PASS, OLD_IMAGE=1, NO_PASSWORD=1, **MAIL)
e = env_file(os.path.join(box, "oldimage"))
check("an image that cannot make the hash: said so, nothing written, the one-time link instead", p.returncode == 0
      and "it is not used" in out and "ONE-TIME-TOKEN" in out and not e.get("EDABLO_ADMIN_PASSWORD")
      and not e.get("EDABLO_ADMIN_PASSWORD_HASH") and SECRET_PASS not in out, out[-900:])


def left_behind(name, line, **extra):
    """An installation whose .env still has the start password, as an earlier installer left it."""
    d = os.path.join(box, name)
    run(d, EDABLO_NO_START=1, **MAIL)
    with open(os.path.join(d, ".env")) as f:
        text = re.sub(r"(?m)^EDABLO_ADMIN_PASSWORD=.*\n", "", f.read())
    with open(os.path.join(d, ".env"), "w") as f:
        f.write(text + line + "\nAFTER=1\n")
    p, out, calls = run(d, port=int(env_file(d)["EDABLO_PORT"]), **extra)
    return d, p, out, open(os.path.join(d, ".env")).read()


STAYS = "container still has it"
for i, line in enumerate((f"EDABLO_ADMIN_PASSWORD={SECRET_PASS}", f"  export EDABLO_ADMIN_PASSWORD = '{SECRET_PASS}'",
                          f'EDABLO_ADMIN_PASSWORD="{SECRET_PASS}$x"')):
    d, p, out, text = left_behind(f"left-{i}", line)
    check(f"run again over a password left in .env ({i + 1}): removed, said so, the rest stays",
          p.returncode == 0 and "It has been removed" in out and SECRET_PASS not in text + out and "AFTER=1" in text
          and STAYS not in out, text[-300:] + out[-600:])
d, p, out, text = left_behind("left-ns", f"EDABLO_ADMIN_PASSWORD={SECRET_PASS}", EDABLO_NO_START=1, HAS_PANEL=1)
check("... with EDABLO_NO_START=1 and a container that has it: a sentence says where, and the command",
      p.returncode == 0 and SECRET_PASS not in text and STAYS in out and "compose up -d" in out.split(STAYS)[1], out[-600:])
check("... and its hash is kept: the account may not exist yet", hash_of(d, SECRET_PASS), text[-300:])
d, p, out, text = left_behind("left-up", f"EDABLO_ADMIN_PASSWORD={SECRET_PASS}", FAIL="up", HAS_PANEL=1)
check("... and the same when the start fails", p.returncode != 0 and SECRET_PASS not in text and STAYS in out, out[-600:])
d = os.path.join(box, "typed-ctrl")
c, out, left, e = typed_run("ctrl", [(NEW, SECRET_PASS), (AGAIN_Q, chr(3))])
check("Ctrl+C at the password question: nothing of it on the disk", c != 0 and not e and not any(
    SECRET_PASS.encode() in open(os.path.join(r, n), "rb").read() for r, _, names in os.walk(d) for n in names), (c, e))

TAB = "long" + chr(9) + "enough"
for what, value, why in (("a tab", TAB, "control character"), ("a line end", "longenough" + chr(10) + "PG_PASS=x", "control character"),
                         ("an arrow key", "longenough" + chr(27) + "[D", "control character"),
                         ("7 characters", "seven77", "too short"), ("4 letters in 8 bytes", "żółć", "too short")):
    d = os.path.join(box, "early")
    p, out, calls = run(d, EDABLO_ADMIN_EMAIL="o@example.com", EDABLO_ADMIN_PASSWORD=value)
    check(f"the variable with {what}: refused at once, before the server is looked at or anything is downloaded",
          p.returncode == 1 and "EDABLO_ADMIN_PASSWORD cannot be used" in out and why in out and calls == ""
          and "This server" not in out and not os.path.exists(d) and value not in out, (calls, out[-600:]))
p, out, _ = run(d1, port=int(env_file(d1)["EDABLO_PORT"]), EDABLO_ADMIN_PASSWORD="short")
check("with an installation already there the variable is not judged", p.returncode == 0, out[-600:])
# (a tab typed at a terminal is a character of the line, not completion)
c, out, left, e = typed_run("tab", [(NEW, TAB), (NEW, "No-Tab-Now-4"), (AGAIN_Q, "No-Tab-Now-4")])
check("a tab typed: refused at the question, with the reason, asked again",
      c == 0 and not left and "cannot be used" in out and "control character" in out
      and hash_of(os.path.join(box, "typed-tab"), "No-Tab-Now-4"), (c, left, out[-900:]))

# T2559: the owner's e-mail and the organisation's name are written like the password
MAIL_Q, NAME_Q = "Your e-mail", "Name of your organisation"
ASKED = ("EDABLO_ADMIN_EMAIL", "EDABLO_TENANT_NAME")
NAMES = (("an apostrophe", "o" + Q + "brien@example.com", "O" + Q + "Brien & Sons"),
         ("quotes, dollar, backslash", "a$b" + Q + "c@example.com", 'The "Best" $HOME #1 ' + BS))
for i, (what, mail, name) in enumerate(NAMES):
    c, out, left, _ = typed_run("n%d" % i, [(MAIL_Q, mail), (NEW, ""), (NAME_Q, name)], ask=ASKED)
    d = os.path.join(box, "typed-n%d" % i)
    got = (env_read(d, "EDABLO_ADMIN_EMAIL"), env_read(d, "EDABLO_TENANT_NAME"))
    check(f"typed e-mail and name with {what}: saved as typed",
          c == 0 and not left and got == ((0, mail), (0, name)), (c, left, got, out[-600:]))
    d = os.path.join(box, "given-n%d" % i)
    p, out, _ = run(d, EDABLO_ADMIN_EMAIL=mail, EDABLO_TENANT_NAME=name, EDABLO_NO_START=1)
    got = (env_read(d, "EDABLO_ADMIN_EMAIL"), env_read(d, "EDABLO_TENANT_NAME"))
    check(f"e-mail and name from the variables with {what}: saved as given",
          p.returncode == 0 and got == ((0, mail), (0, name)), (got, out[-600:]))
p, out, _ = run(os.path.join(box, "full-n"), EDABLO_ADMIN_EMAIL=NAMES[0][1], EDABLO_ADMIN_PASSWORD="Name-Test-5")
check("a whole installation with O'Brien: exit 0, the last screen names the address",
      p.returncode == 0 and NAMES[0][1] + " with the password" in out, out[-800:])

c, out, left, e = typed_run("bad", [(MAIL_Q, "not-an-address"), (MAIL_Q, "a@b@example.com"), (MAIL_Q, "o@example.com"),
                                    (NEW, ""), (NAME_Q, "X"), (NAME_Q, "A" + chr(27) + "[D"), (NAME_Q, "Fine Ltd")], ask=ASKED)
check("a wrong e-mail and a wrong name: refused at the question with the reason, asked again",
      c == 0 and not left and "not an e-mail address" in out and "more than one @" in out
      and "at least 2 characters" in out and "control character" in out
      and env_read(os.path.join(box, "typed-bad"), "EDABLO_TENANT_NAME") == (0, "Fine Ltd"), (c, left, out[-900:]))
for key, value, why in (("EDABLO_ADMIN_EMAIL", "not-an-address", "not an e-mail address"),
                        ("EDABLO_ADMIN_EMAIL", "a b@example.com", "a space"),
                        ("EDABLO_TENANT_NAME", "X", "at least 2 characters"),
                        ("EDABLO_TENANT_NAME", "Ab" + chr(10) + "EDABLO_BIND=0.0.0.0", "control character")):
    d = os.path.join(box, "early-n")
    p, out, calls = run(d, **{"EDABLO_ADMIN_EMAIL": "o@example.com", key: value})
    check(f"{key}, {why}: refused at once, nothing downloaded or created",
          p.returncode == 1 and f"{key} cannot be used" in out and why in out and calls == ""
          and not os.path.exists(d), (calls, out[-600:]))

# ── static ───────────────────────────────────────────────────────────────────
src = open(INSTALL, encoding="utf-8").read()
check("install.sh parses (sh -n)", subprocess.run(["sh", "-n", INSTALL]).returncode == 0)
check("install.sh never traces its commands (set -x would print every secret)",
      not re.search(r"^\s*set\s+-[a-z]*x", src, re.M))
code = [l for l in src.splitlines() if not re.match(r"\s*(#|say\b)", l)]
check("install.sh: no command that changes groups, only the line that tells how (T2656)",
      not [l for l in code if re.search(GROUPS, l)] and src.count("usermod") == 1, [l for l in code if re.search(GROUPS, l)])
check("install.sh: everything runs from main() on the last line (a cut download runs nothing)",
      src.rstrip().endswith('main "$@"'))
# T2559: the command the last screen names is one the image really has
entry = open(os.path.join(SH, "entrypoint.sh"), encoding="utf-8").read()
image = open(os.path.join(ROOT, "Dockerfile"), encoding="utf-8").read()
check("`edablo admin-link` exists in the image",
      re.search(r"^\s*admin-link\)\s+exec python3 -m backend\.bootstrap --admin-link", entry, re.M)
      and "COPY selfhosted/entrypoint.sh /usr/local/bin/edablo" in image)
boot = open(os.path.join(ROOT, "backend", "bootstrap.py"), encoding="utf-8").read()
check("the log's hint under a one-time link is that command, as typed on the server",
      "sudo docker compose exec panel edablo admin-link" in boot
      and not re.search(r"log\(.*python3 -m backend\.bootstrap --admin-link", boot))
init = open(os.path.join(SH, "init-env.sh"), encoding="utf-8").read()
check("init-env.sh: no secret on a command line (ps shows command lines)",
      "ENVIRON[k[i]]" in init and not re.search(r"\|PG_PASS=\$\(", init))

shutil.rmtree(box, ignore_errors=True)
print("\n" + "\n".join("FAILED: " + f for f in fails) + f"\n{len(fails)} failed" if fails else "\nall passed")
sys.exit(1 if fails else 0)
