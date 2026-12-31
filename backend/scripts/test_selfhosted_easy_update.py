#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2711: the one-line update of a one-file installation (selfhosted/easy/update.sh).

The real script and the real carry.py run against a fake `docker` that keeps images,
containers, volumes and a database as files. The compose files here are JSON (which is YAML),
so the fake can put variables into them the way compose does. The same on a real Docker:
.github/workflows/update-command.yml.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
SH = os.path.join(ROOT, "selfhosted")
IMG = "ghcr.io/edablo/edablo"
fails = []


def check(name, cond, detail=""):
    print(("ok    " if cond else "FAIL  ") + name + ("" if cond else f"\n      {detail}"))
    if not cond:
        fails.append(name)


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


# ── the fake docker ─────────────────────────────────────────────────────────
FAKE = r'''#!/usr/bin/env python3
import glob, io, json, os, re, shutil, subprocess, sys, tarfile
S = os.environ["STATE"]; FAIL = os.environ.get("FAIL", ""); a = sys.argv[1:]
def load():
    with open(S + "/state.json") as f: return json.load(f)
def save(d):
    with open(S + "/state.json", "w") as f: json.dump(d, f)
with open(S + "/log", "a") as f: f.write(" ".join(a) + "\n")
d = load()
def ref_id(r): return r if r in d["images"] else d["tags"].get(r)
def labels(c, k): return c["Config"]["Labels"].get(k, "")
def interpolate(text, env):
    def one(m):
        if m[0] == "$$": return "$$"
        return env.get(m[1]) or (interpolate(m[3], env) if m[3] is not None else "")
    return re.sub(r"\$\$|\$\{([A-Za-z_]\w*)(:-((?:[^{}]|\$\{[^{}]*\})*))?\}", one, text)
def envfile(path):
    env = {}
    if os.path.exists(path):
        for line in open(path).read().splitlines():
            m = re.match(r"([A-Za-z_]\w*)=(.*)", line)
            if m:
                v = m[2]
                env[m[1]] = v[1:-1].replace("\\'", "'") if v[:1] == "'" else v
    return env
def rendered(files, env):
    out = {"services": {}}
    for f in files:
        for name, svc in json.loads(interpolate(open(f).read(), env))["services"].items():
            cur = out["services"].setdefault(name, {})
            for k, v in svc.items():
                if k == "environment": cur.setdefault(k, {}).update(v)
                else: cur[k] = v
    profiles = env.get("COMPOSE_PROFILES", "").split(",")
    out["services"] = {n: s for n, s in out["services"].items() if not s.get("profiles") or set(s["profiles"]) & set(profiles)}
    return out
def container(project, name, svc, files, running=True, workdir="", envf=""):
    env = dict(svc.get("environment") or {})
    env["EDABLO_SELF_HOSTED"] = "1"
    return {"Id": project + "-" + name, "Image": ref_id(svc["image"]) or svc["image"], "State": {"Running": running},
            "Config": {"Image": svc["image"], "Env": [f"{k}={v.replace('$$', '$')}" for k, v in env.items()],
                       "Labels": {"com.docker.compose.project": project, "com.docker.compose.service": name,
                                  "com.docker.compose.oneoff": "False", "com.docker.compose.project.working_dir": workdir,
                                  "com.docker.compose.project.config_files": ",".join(files),
                                  "com.docker.compose.project.environment_file": envf}},
            "HostConfig": {"Memory": int(svc.get("mem_limit") or 0), "PortBindings": {
                f"{p['target']}/tcp": [{"HostPort": p["published"]}] for p in svc.get("ports") or []}},
            "Mounts": [{"Name": v.split(":")[0], "Destination": v.split(":")[1]} for v in svc.get("volumes") or []]}
def find(cid): return next(c for c in d["containers"] if c["Id"] == cid)

if a[0] == "info":
    if "--format" in a: print(S)
elif a[0] == "ps":
    want = [x.split("=", 2) for x in (a[i + 1] for i, v in enumerate(a) if v == "--filter")]
    for c in d["containers"]:
        if all(labels(c, k) == v for _, k, v in want): print(c["Id"])
elif a[0] == "inspect":
    if "--format" not in a:
        print(json.dumps([find(x) for x in a[1:]]))
    else:
        fmt, c = a[2], find(a[3])
        m = re.search(r'Labels "([^"]+)"', fmt)
        if m: print(labels(c, m[1]))
        elif "Config.Env" in fmt: print("\n".join(c["Config"]["Env"]))
        elif ".Mounts" in fmt:
            dest = re.search(r'\.Destination "([^"]+)"', fmt)[1]
            print("".join(m["Name"] for m in c["Mounts"] if m["Destination"] == dest))
        elif "State.Running" in fmt: print("true" if c["State"]["Running"] else "false")
        elif "Config.Image" in fmt: print(c["Config"]["Image"])
        else: print(c["Image"])
elif a[:2] == ["image", "ls"]:
    print("\n".join(t.rsplit(":", 1)[1] for t in d["tags"] if t.rsplit(":", 1)[0] == a[-1]))
elif a[:2] == ["image", "rm"]:
    del d["tags"][a[2]]; save(d)
elif a[:2] == ["image", "inspect"]:
    i = ref_id(a[-1])
    if not i: sys.exit(1)
    if "--format" in a and "image.version" in a[a.index("--format") + 1]:
        p = S + "/images/" + i + "/LABEL"
        print(open(p).read().strip() if os.path.exists(p) else "")
    elif "--format" in a: print(i)
elif a[0] == "pull":
    r = a[-1]
    if r not in d["registry"] and (FAIL == "others" or "edablo" in r): sys.exit(1)
    d["registry"].setdefault(r, "sha-" + r)
    d["tags"][r] = d["registry"][r]; save(d)
elif a[0] == "tag":
    i = ref_id(a[1])
    if not i: sys.exit(1)
    d["tags"][a[2]] = i; save(d)
elif a[0] in ("stop", "start"):
    for x in a[1:]: find(x)["State"]["Running"] = a[0] == "start"
    save(d)
elif a[0] == "run":
    vols = dict(reversed(x.split(":")[:2]) for x in (a[i + 1] for i, v in enumerate(a) if v == "-v"))
    at = a.index("--entrypoint"); prog, image, args = a[at + 1], a[at + 2], a[at + 3:]
    files = S + "/images/" + ref_id(image)
    if prog == "cat":
        for p in args:
            p = files + p.replace("/app", "", 1)
            if not os.path.exists(p): sys.exit(1)
            sys.stdout.write(open(p).read())
    elif prog == "python3":
        sys.exit(subprocess.run([sys.executable, files + "/selfhosted/easy/carry.py", args[1], vols["/w"]]).returncode)
    elif prog == "du": print("12\t/v")
    elif prog == "tar":
        if FAIL == "tar": sys.exit(2)
        b = io.BytesIO()
        with tarfile.open(fileobj=b, mode="w:gz") as t: t.add(S + "/volumes/" + vols["/v"], arcname=".")
        sys.stdout.buffer.write(b.getvalue())
    elif prog == "sh":
        dest = S + "/volumes/" + vols["/v"]
        shutil.rmtree(dest); os.makedirs(dest)
        with tarfile.open(fileobj=io.BytesIO(sys.stdin.buffer.read()), mode="r:gz") as t: t.extractall(dest, filter="fully_trusted")
elif a[0] == "exec":
    rest = a[2:] if a[1] == "-i" else a[1:]
    cmd = rest[1:]
    if cmd[0] == "edablo" and FAIL == "no-account": sys.exit(1)
    if cmd[0] == "pg_dump":
        if FAIL == "pg_dump": sys.exit(1)
        sys.stdout.write(open(S + "/db").read())
    elif cmd[0] == "pg_restore" and "-d" in cmd: open(S + "/db_new", "w").write(sys.stdin.read())
    elif cmd[0] == "psql" and "RENAME" in cmd[-1]: os.replace(S + "/db_new", S + "/db")
elif a[0] == "compose":
    if a[1] == "version": sys.exit(0)
    project, envf, files, rest = None, None, [], []
    i = 1
    while i < len(a):
        if a[i] == "-p": project = a[i + 1]; i += 2
        elif a[i] == "--env-file": envf = a[i + 1]; i += 2
        elif a[i] == "-f": files.append(a[i + 1]); i += 2
        elif a[i] == "--project-directory": workdir = a[i + 1]; i += 2
        else: rest.append(a[i]); i += 1
    env = envfile(envf)
    if rest[0] == "config":
        if "--format" in rest: print(json.dumps(rendered(files, env)))
        if "--images" in rest: print("\n".join(s["image"] for s in rendered(files, env)["services"].values()))
    elif rest[0] == "up":
        new = rendered(files, env)["services"]
        d["containers"] = [c for c in d["containers"] if labels(c, "com.docker.compose.project") != project] + [
            container(project, n, s, files, workdir=workdir) for n, s in new.items()]
        d["up_env"] = env
        if d["containers"] and ref_id(new["panel"]["image"]) == "sha-new":
            open(S + "/db", "a").write("changed by the new version\n")
        save(d)
    elif rest[0] == "exec":
        if FAIL == "start" or (FAIL == "no-account" and "healthcheck" in rest): sys.exit(1)
        panel = next(c for c in d["containers"] if c["Id"] == project + "-panel")
        if "cat" in rest: sys.stdout.write(open(S + "/images/" + panel["Image"] + "/VERSION").read())
'''

VOLS = [("baserow_data", "baserow", "/baserow/data"), ("panel_data", "panel", "/data"),
        ("secret_db", "postgres", "/run/secret-db"), ("secret_panel", "panel", "/run/secret-panel")]
PG = "${POSTGRES_IMAGE:-postgres:17.12}"
EDABLO = "${EDABLO_IMAGE:-ghcr.io/edablo/edablo}:${EDABLO_VERSION:-stable}"


def helpers():
    """The fake's own functions: the installations the tests start from are made with them."""
    g = {"re": re, "json": json, "os": os, "ref_id": lambda r: "sha-old" if "edablo" in r else None}
    exec(FAKE[FAKE.index("def labels"):FAKE.index("def find")], g)
    return g


def compose_file(extra_env=None):
    return json.dumps({"name": "edablo", "services": {
        "postgres": {"image": PG, "volumes": ["edablo_postgres_data:/var/lib/postgresql/data", "edablo_secret_db:/run/secret-db"]},
        "baserow": {"image": "${BASEROW_IMAGE:-baserow/baserow:2.4.1}", "volumes": ["edablo_baserow_data:/baserow/data"],
                    "environment": {"BASEROW_AMOUNT_OF_GUNICORN_WORKERS": "${BASEROW_WORKERS:-2}"}},
        "panel": {"image": EDABLO, "mem_limit": "${PANEL_MEMORY:-2147483648}",
                  "environment": {"EDABLO_SECRETS_DIR": "/run/secret-panel", "EDABLO_SETUP": "browser",
                                  "EDABLO_ADDRESS": "${EDABLO_ADDRESS:-}", "ANTHROPIC_API_KEY": "${ANTHROPIC_API_KEY:-}",
                                  **(extra_env or {})},
                  "volumes": ["edablo_panel_data:/data", "edablo_secret_panel:/run/secret-panel"]},
        "mcp": {"image": EDABLO, "profiles": ["mcp"], "environment": {"EDABLO_TOKEN": "${EDABLO_MCP_TOKEN:-}"}},
        "caddy": {"image": "${CADDY_IMAGE:-caddy:2.11.9}", "ports": [
            {"target": 80, "published": "${EDABLO_HTTP_PORT:-80}"}]},
    }}, indent=1)


OLD_FILE = compose_file()
NEW_FILE = compose_file({"EDABLO_NEW_SETTING": "on"})
SECRET = "sk-test-it's-$ecret"


class Box:
    """One server: a one-file installation of 1.3.0, and 1.4.0 as the newest `stable`."""

    def __init__(self, page=None, dotenv=None, text=OLD_FILE, reachable=True, projects=("shop",), version="stable",
                 made_with=None):
        self.dir = tempfile.mkdtemp(prefix="t2711-")
        self.state = os.path.join(self.dir, "docker")
        self.work = os.path.join(self.dir, "project")
        self.backups = os.path.join(self.dir, "backups")
        self.file = os.path.join(self.work, "docker-compose.yml")
        self.envfile = os.path.join(self.work, ".env")
        os.makedirs(self.work)
        if reachable:
            write(self.file, text)
        if dotenv is not None:
            write(self.envfile, dotenv)
        for sha, v, compose in (("sha-old", "1.3.0", OLD_FILE), ("sha-new", "1.4.0", NEW_FILE)):
            base = os.path.join(self.state, "images", sha)
            write(base + "/VERSION", v + "\n")
            write(base + "/CHANGELOG.md", "## [Unreleased]\n- not yet\n## [1.4.0]\n- four\n## [1.3.0]\n- old\n")
            # T2713: the new image says yes about itself; it is not the one that is asked
            write(base + "/selfhosted/verify.sh", '[ "$FAIL" != signature ]\n' if sha == "sha-old" else 'exit 0\n')
            shutil.copytree(os.path.join(SH, "easy"), base + "/selfhosted/easy")
            shutil.copy(os.path.join(SH, "env-read.sh"), base + "/selfhosted/env-read.sh")
            write(base + "/selfhosted/easy/docker-compose.yml", compose)
        env = {"EDABLO_VERSION": version, **(made_with or {}), **(page or {})}
        for k, v in re.findall(r"(?m)^(\w+)='?(.*?)'?$", dotenv or ""):
            env.setdefault(k, v)
        made = json.loads(text)["services"]
        g = helpers()
        containers = []
        for project in projects:
            path = self.file if reachable else "/data/compose/7/docker-compose.yml"
            tmp = os.path.join(self.dir, "made.json")
            write(tmp, json.dumps({"services": made}))
            services = g["rendered"]([tmp], env)["services"]
            containers += [g["container"](project, n, s, [path], workdir=self.work if reachable else "/data/compose/7")
                           for n, s in services.items()]
        tags = {f"{IMG}:{version}": "sha-old", f"{IMG}:stable": "sha-new"}   # the line pulled stable already
        write(os.path.join(self.state, "state.json"), json.dumps({
            "images": {"sha-old": 1, "sha-new": 1}, "tags": tags, "containers": containers,
            "registry": {f"{IMG}:stable": "sha-new", f"{IMG}:1.4.0": "sha-new"}}))
        for name, _, _ in VOLS:
            write(os.path.join(self.state, "volumes", "edablo_" + name, "file"), name + " before\n")
        write(os.path.join(self.state, "db"), "rows\n")
        write(os.path.join(self.state, "log"), "")
        fake = os.path.join(self.dir, "bin")
        write(fake + "/docker", FAKE)
        write(fake + "/df", '#!/bin/sh\necho head\necho "disk 0 0 ${FREE_KB:-99999999} 0% /"\n')
        for n in ("docker", "df"):
            os.chmod(f"{fake}/{n}", 0o755)
        self.env = {**os.environ, "PATH": fake + os.pathsep + os.environ["PATH"], "STATE": self.state,
                    "EDABLO_BACKUPS": self.backups, "EDABLO_UPDATE_WAIT": "0", "FAIL": ""}
        self.env.pop("SUDO_USER", None)

    def run(self, *args, script=None, **extra):
        # As the one line does it: env-read.sh and update.sh, given to sh as one text, from any folder.
        text = script or read(SH + "/env-read.sh") + read(SH + "/easy/update.sh")
        return subprocess.run(["sh", "-c", text, "update.sh", *args], cwd=self.dir, env={**self.env, **extra},
                              capture_output=True, text=True, stdin=subprocess.DEVNULL)

    def docker(self):
        return json.loads(read(self.state + "/state.json"))

    def panel(self):
        return next(c for c in self.docker()["containers"] if c["Id"].endswith("-panel"))

    def made(self):
        return sorted(os.listdir(self.backups)) if os.path.isdir(self.backups) else []

    def running(self):
        return all(c["State"]["Running"] for c in self.docker()["containers"])

    def untouched(self, text=OLD_FILE):
        d = self.docker()
        return (self.panel()["Image"] == "sha-old" and self.running() and d["tags"][f"{IMG}:stable"] == "sha-old"
                and (not os.path.exists(self.file) or read(self.file) == text))


def out(p):
    return p.stdout + p.stderr


# ── the ordinary update: variables only the provider's page knows ───────────
PAGE = {"EDABLO_ADDRESS": "panel.example.com", "ANTHROPIC_API_KEY": SECRET, "BASEROW_WORKERS": "3",
        "EDABLO_HTTP_PORT": "8080", "COMPOSE_PROFILES": "mcp", "EDABLO_MCP_TOKEN": "tok-1"}
b = Box(page=PAGE)
p = b.run("--yes")
env_after = dict(e.split("=", 1) for e in b.panel()["Config"]["Env"])
check("update: the new version runs with the newer compose file",
      p.returncode == 0 and b.panel()["Image"] == "sha-new" and read(b.file) == NEW_FILE
      and env_after.get("EDABLO_NEW_SETTING") == "on" and "edablo 1.4.0 is running" in p.stdout, out(p))
up = b.docker().get("up_env", {})
check("... every variable given by the page stays in force and is written beside the file",
      all(up.get(k) == v for k, v in PAGE.items()) and env_after.get("ANTHROPIC_API_KEY") == SECRET
      and os.path.exists(b.envfile) and "ANTHROPIC_API_KEY=" in read(b.envfile), str(sorted(up)) + out(p))
check("... no secret is printed", SECRET not in out(p) and "tok-1" not in out(p))
check("... the CHANGELOG lines between the two", "- four" in p.stdout and "- old" not in p.stdout
      and "not yet" not in p.stdout, p.stdout)
check("... a file nobody changed leaves no copy", not [n for n in os.listdir(b.work) if "before-update" in n])
made = b.made()
folder = os.path.join(b.backups, made[0]) if made else ""
files = sorted(os.listdir(folder)) if made else []
check("... one backup: database, both data volumes, both secret volumes, checksums",
      len(made) == 1 and all(f in files for f in ("db.dump", "update.sh", "SHA256SUMS"))
      and all(f"{n}.tar.gz" in files for n, _, _ in VOLS) and folder in p.stdout
      and subprocess.run(["sha256sum", "-c", "SHA256SUMS"], cwd=folder, capture_output=True).returncode == 0, str(files))
check("... private modes", made and not os.stat(folder).st_mode & 0o077
      and not [f for f in files if os.stat(os.path.join(folder, f)).st_mode & 0o077])
log = read(b.state + "/log")
check("... signature, then the backup, then the start",
      "verify.sh" in log and log.index("verify.sh") < log.index("pg_dump") < log.index(" up -d"), log[-2000:])

p = b.run("--yes")
check("update again: already newest, no second backup", p.returncode == 0 and "newest version" in p.stdout
      and len(b.made()) == 1, out(p))

# ── nothing changes ─────────────────────────────────────────────────────────
b = Box()
p = b.run("--check")
check("--check only tells", p.returncode == 0 and "1.4.0 is available" in p.stdout and b.untouched() and not b.made(), out(p))
p = b.run()
check("without a terminal and without --yes: nothing", p.returncode != 0 and "--yes" in p.stderr and b.untouched(), out(p))
for fail, words in (("signature", "signature was not confirmed"), ("pg_dump", "THE BACKUP FAILED"), ("tar", "THE BACKUP FAILED")):
    b = Box()
    p = b.run("--yes", FAIL=fail)
    check(f"{fail} fails: nothing is updated, the services run", p.returncode != 0 and words in out(p)
          and b.untouched() and not b.made() and not os.path.exists(b.backups + "/.partial"), out(p))
b = Box()
p = b.run("--yes", FAIL="others")
check("another image cannot be downloaded: nothing is updated", p.returncode != 0 and b.untouched()
      and "the download of the other services failed" in p.stderr and "--policy" not in read(b.state + "/log"), out(p))
b = Box()
os.remove(b.state + "/images/sha-old/selfhosted/verify.sh")
p = b.run("--yes", FAIL="signature")
check("an installed version without a checker: the one of the new image", p.returncode == 0, out(p))
b = Box(version="edge")
d = b.docker()
d["registry"][f"{IMG}:edge"] = "sha-new"
d["tags"][f"{IMG}:1.2.0-before-update"] = "sha-old"
write(b.state + "/state.json", json.dumps(d))
p = b.run("--yes")
tags = b.docker()["tags"]
check("a moving name without numbers: the old image keeps a name of its own, one of them", p.returncode == 0
      and tags.get(f"{IMG}:1.3.0-before-update") == "sha-old" and f"{IMG}:1.2.0-before-update" not in tags, out(p) + str(tags))
# T719: the beta channel and the way back. A beta and the finished version carry one number in the
# file VERSION; which beta an image is stands in its label.
def image(b, sha, label, *tags):
    if not os.path.exists(f"{b.state}/images/{sha}"):
        shutil.copytree(b.state + "/images/sha-new", f"{b.state}/images/{sha}")
    write(f"{b.state}/images/{sha}/LABEL", label + "\n")
    d = b.docker()
    d["images"][sha] = 1
    d["registry"].update({f"{IMG}:{t}": sha for t in tags})
    write(b.state + "/state.json", json.dumps(d))


b = Box()
number = read(b.state + "/images/sha-new/VERSION").strip()
image(b, "sha-new", number + "-beta.1", "beta")
d = b.docker()
d["registry"][f"{IMG}:stable"] = "sha-old"
write(b.state + "/state.json", json.dumps(d))
p = b.run("--yes", "beta")
check("beta: it runs, and the channel is written beside the file", p.returncode == 0 and b.panel()["Image"] == "sha-new"
      and b.panel()["Config"]["Image"] == f"{IMG}:beta" and "EDABLO_VERSION='beta'" in read(b.envfile), out(p))
p = b.run("--yes", "stable")
check("back to stable while stable is older: refused, the beta runs on", p.returncode != 0 and "older than" in p.stderr
      and b.panel()["Image"] == "sha-new", out(p))
image(b, "sha-beta2", number + "-beta.2", number + "-beta.2")
time.sleep(1.1)       # a backup's folder is named by the second
p = b.run("--yes", number + "-beta.2")
check("the next beta of the same number, by its number", p.returncode == 0 and b.panel()["Image"] == "sha-beta2", out(p))
image(b, "sha-beta3", number + "-beta.3", "beta")
time.sleep(1.1)
p = b.run("--yes", "beta")
check("... and by the channel", p.returncode == 0 and b.panel()["Image"] == "sha-beta3", out(p))
image(b, "sha-final", number, "stable")
p = b.run("--check", "stable")
check("--check names the beta that runs and the finished version", p.returncode == 0
      and f"edablo {number} is available; this installation runs {number}-beta.3." in p.stdout
      and b.panel()["Image"] == "sha-beta3", out(p))
time.sleep(1.1)
p = b.run("--yes", "stable")
check("... to the finished version of the same number", p.returncode == 0 and b.panel()["Image"] == "sha-final"
      and b.panel()["Config"]["Image"] == f"{IMG}:stable", out(p) + read(b.envfile))
for want in ("beta", number + "-beta.2"):
    p = b.run("--yes", want)
    check(f"from the finished version to its own beta ({want}): refused", p.returncode != 0 and "older than" in p.stderr
          and b.panel()["Image"] == "sha-final", out(p))
image(b, "sha-built2", number, "stable")
p = b.run("--check")
check("--check, the same version built again: one clear sentence", f"A newer build of edablo {number} is available." in p.stdout
      and "this installation runs" not in p.stdout, out(p))
b = Box()
p = b.run("--yes", FREE_KB="1000")
check("no room: stops before the download", p.returncode != 0 and "not enough free disk" in p.stderr
      and " pull " not in read(b.state + "/log"), out(p))
b = Box(projects=("shop", "other"))
p = b.run("--yes")
check("two installations: names both and how to choose, changes nothing", p.returncode != 0
      and "--project shop" in p.stdout and "--project other" in p.stdout and not b.made(), out(p))
p = b.run("--yes", "--project", "nope")
check("--project that is not there: nothing", p.returncode != 0 and "nope" in p.stderr and not b.made(), out(p))
b = Box()
d = b.docker()
for c in d["containers"]:
    c["Config"]["Env"] = [e for e in c["Config"]["Env"] if not e.startswith(("EDABLO_SECRETS_DIR", "EDABLO_SETUP"))]
write(b.state + "/state.json", json.dumps(d))
p = b.run("--yes")
check("the folder installation: names ./update.sh in its folder", p.returncode != 0
      and f"cd {b.work} && ./update.sh" in p.stdout and not b.made(), out(p))
write(b.state + "/state.json", json.dumps({**d, "containers": []}))
p = b.run("--yes")
check("no installation: says so", p.returncode != 0 and "no edablo installation" in p.stderr, out(p))

# ── the compose file is out of reach ────────────────────────────────────────
b = Box(reachable=False, page={"EDABLO_ADDRESS": "panel.example.com"})
p = b.run("--yes")
check("a file that cannot be reached: a backup, which button to press, exit code not 0",
      p.returncode == 2 and len(b.made()) == 1 and "pull the newest image" in p.stdout and b.untouched()
      and " up -d" not in read(b.state + "/log"), out(p))

# ── own .env, changed file, a setting that cannot be read back ──────────────
OWN = "# mine\nEDABLO_ADDRESS=own.example.com\nPANEL_MEMORY=3221225472\n"
b = Box(dotenv=OWN)
p = b.run("--yes")
env_after = dict(e.split("=", 1) for e in b.panel()["Config"]["Env"])
check("an .env beside the file stays as it is and in force", p.returncode == 0 and read(b.envfile) == OWN
      and env_after["EDABLO_ADDRESS"] == "own.example.com" and b.panel()["HostConfig"]["Memory"] == 3221225472, out(p))
mine = compose_file({"MY_OWN": "literal"})
b = Box(text=mine)
p = b.run("--yes")
copies = [n for n in os.listdir(b.work) if n.startswith("docker-compose.yml.before-update-")]
check("a changed compose file is kept beside the newer one, and it says so", p.returncode == 0 and len(copies) == 1
      and read(os.path.join(b.work, copies[0])) == mine and read(b.file) == NEW_FILE and copies[0] in p.stdout, out(p))
odd = compose_file({"ODD": "${SOMETHING_ELSE:-plain}"})
b = Box(text=odd, made_with={"SOMETHING_ELSE": "from a command line"})
p = b.run("--yes")
env_after = dict(e.split("=", 1) for e in b.panel()["Config"]["Env"])
check("a variable that cannot be read back: the file stays, only the version moves, the value stays",
      p.returncode == 0 and b.panel()["Image"] == "sha-new" and read(b.file) == odd
      and env_after.get("ODD") == "from a command line" and "panel ODD" in p.stdout
      and "from a command line" not in out(p), out(p))
b = Box(version="1.3.0")
p = b.run("--yes")
check("a fixed version: with --yes it asks for the number and changes nothing", p.returncode != 0
      and "--yes 1.4.0" in p.stderr and b.panel()["Image"] == "sha-old" and not b.made(), out(p))
p = b.run("--yes", "1.4.0")
check("... and with the number it is written beside the file", p.returncode == 0 and b.panel()["Image"] == "sha-new"
      and "EDABLO_VERSION='1.4.0'" in read(b.envfile), out(p))

# ── a start that fails, and the way back ────────────────────────────────────
b = Box(page=PAGE)
p = b.run("--yes", FAIL="start")
made = b.made()
folder = os.path.join(b.backups, made[0]) if made else ""
line = f"sh {folder}/update.sh --restore {folder}"
check("the new version does not answer: exit not 0, the command to go back, nothing restored by itself",
      p.returncode != 0 and "THE UPDATE DID NOT FINISH" in p.stdout and line in p.stdout
      and b.panel()["Image"] == "sha-new" and "changed by" in read(b.state + "/db"), out(p))
write(b.state + "/volumes/edablo_secret_panel/file", "something else\n")
back = b.run("--restore", folder, script=read(folder + "/update.sh"))
check("--restore without a terminal asks for --yes", back.returncode != 0 and "--yes" in back.stderr, out(back))
back = b.run("--restore", folder, "--yes", script=read(folder + "/update.sh"))
check("the way back: old version, old file, old data, old secrets, the page's variables",
      back.returncode == 0 and b.panel()["Image"] == "sha-old" and read(b.file) == OLD_FILE
      and read(b.state + "/db") == "rows\n" and not os.path.exists(b.envfile)
      and read(b.state + "/volumes/edablo_secret_panel/file") == "secret_panel before\n"
      and b.docker()["up_env"].get("ANTHROPIC_API_KEY") == SECRET and SECRET not in out(back), out(back))
with open(folder + "/db.dump", "a") as f:
    f.write("x")
back = b.run("--restore", folder, "--yes")
check("a damaged backup is refused", back.returncode != 0 and "damaged" in back.stderr, out(back))

b = Box()
p = b.run("--yes", FAIL="no-account")
check("before the first account the panel says 503: an answer of the new version is enough", p.returncode == 0
      and "edablo 1.4.0 is running" in p.stdout, out(p))

# ── the newest three ────────────────────────────────────────────────────────
b = Box()
for n in ("20200101-000000", "20200102-000000", "20200103-000000"):
    write(f"{b.backups}/{n}/SHA256SUMS", "")
    write(f"{b.backups}/{n}/update.sh", "")
write(b.backups + "/20190101-000000/mine", "")
p = b.run("--yes")
check("three of its own backups stay, another folder is left alone", p.returncode == 0 and len(b.made()) == 4
      and "20200101-000000" not in b.made() and "20190101-000000" in b.made(), str(b.made()) + out(p))

# ── the line in the documents is the one in the script ──────────────────────
line = re.search(r"(?m)^#   (\$\(command -v sudo\) sh -c .*)$", read(SH + "/easy/update.sh"))[1]
for doc in ("selfhosted/README.md", "docs/manual/en/own-server.md", "frontend/src/utils/updateCommand.js"):
    check(f"{doc} carries the same line", line in read(os.path.join(ROOT, doc)))

print(f"\n{len(fails)} failed" if fails else "\nall ok")
sys.exit(1 if fails else 0)
