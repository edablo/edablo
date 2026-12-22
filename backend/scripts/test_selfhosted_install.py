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
  7. not x86-64: refused before anything else.
The real thing, from a clean Ubuntu and Debian without Docker, is the ticket's run in an
isolated systemd container; see T2388.
"""
import os
import re
import shutil
import socket
import stat
import subprocess
import sys
import tempfile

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
esac
[ "$1" = compose ] || exit 0
shift
case "$*" in
  "up -d")
     # the panel starts answering /api/health
     [ "${FAIL:-}" = health ] || { sleep "${HEALTH_DELAY:-0}"; exec python3 "$BOX/health.py" "$HEALTH_PORT"; } >/dev/null 2>&1 &
     echo $! > "$BOX/health.pid"; sleep 0.5; exit 0 ;;
  "logs --no-color panel")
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
check("the owner's password is removed from .env after the start", e.get("EDABLO_ADMIN_PASSWORD") == "",
      "EDABLO_ADMIN_PASSWORD still set")
check("the installer says the password was removed", "has been removed from .env" in out, out[-800:])
leaked = [k for k in SECRETS if e.get(k) and e[k] in out] + (["password"] if PASSWORD in out else [])
check("no secret in what the installer printed", not leaked, leaked)
check("the health check asked the panel", "/api/health answers" in out, out[-800:])
check("all services checked", "Services  all running" in out, out[-800:])
check("the stack was started", "compose up -d" in calls, calls)
check("ports checked before .env exists (nothing listens on the panel's port)", "Port " in out)

# ── 2. run again ─────────────────────────────────────────────────────────────
before = env_file(d1)
p, out, calls = run(d1, port=int(before["EDABLO_PORT"]))
check("run again: exit 0", p.returncode == 0, out[-1500:])
check("run again: says the installation exists", "There is already an installation" in out)
check("run again: no secret regenerated", env_file(d1) == before)
check("run again: nothing downloaded", "pull" not in calls, calls)

# ── 3. no password: the one-time link ───────────────────────────────────────
d3 = os.path.join(box, "link")
p, out, _ = run(d3, EDABLO_ADMIN_EMAIL="o@example.com", EDABLO_ADMIN_PASSWORD="", NO_PASSWORD=1)
check("no password: exit 0 and the one-time link printed",
      p.returncode == 0 and "/panel/invite/ONE-TIME-TOKEN" in out, out[-800:])
check("no password: nothing claims a password was removed", "has been removed" not in out)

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
check("... and the password is removed from .env", not env_file(d_slow).get("EDABLO_ADMIN_PASSWORD"))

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
        ("a quote in the organisation", {"EDABLO_TENANT_NAME": "Joe's"}),
        ("a line end in the password", {"EDABLO_ADMIN_PASSWORD": "longenough\nPG_PASS=x"}),
        ("a backslash at the end of the password", {"EDABLO_ADMIN_PASSWORD": "longenough\\"}),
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

# ── static ───────────────────────────────────────────────────────────────────
src = open(INSTALL, encoding="utf-8").read()
check("install.sh parses (sh -n)", subprocess.run(["sh", "-n", INSTALL]).returncode == 0)
check("install.sh never traces its commands (set -x would print every secret)",
      not re.search(r"^\s*set\s+-[a-z]*x", src, re.M))
check("install.sh: everything runs from main() on the last line (a cut download runs nothing)",
      src.rstrip().endswith('main "$@"'))
init = open(os.path.join(SH, "init-env.sh"), encoding="utf-8").read()
check("init-env.sh: no secret on a command line (ps shows command lines)",
      "ENVIRON[k[i]]" in init and not re.search(r"\|PG_PASS=\$\(", init))

shutil.rmtree(box, ignore_errors=True)
print("\n" + "\n".join("FAILED: " + f for f in fails) + f"\n{len(fails)} failed" if fails else "\nall passed")
sys.exit(1 if fails else 0)
