#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2388: the self-hosted backup/restore scripts must never lose data.

What can be tested without Docker, tested for real:
  1. selfhosted/env-read.sh reads .env as docker compose does (quotes, CRLF, comments,
     repeated names), under every awk a server may have (gawk, mawk, busybox).
  2. restore.sh's file swap (SWAP), its way back (BACK, also from halfway) and the
     unpacking (STAGE), run on real folders.
  3. backup.sh against a fake `docker`: a failure anywhere leaves no backup folder and no
     .partial folder, says so, exits non-zero and starts the services again.
  4. restore.sh's checks against a fake `docker`: a damaged dump, a dump from a newer
     Postgres or an unreadable PG_PASS stop it before anything is stopped or changed.
  5. compose and routes.sh: gotenberg on its own internal network, pinned images, the
     route merge without root and without network.
The whole thing in a real Docker (backup -> change -> restore, corrupt dump, full disk) is
the ticket's dind run; see T2388.
"""
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
SH = os.path.join(ROOT, "selfhosted")
fails = []


def check(name, cond, detail=""):
    print(("ok    " if cond else "FAIL  ") + name + ("" if cond else f"\n      {detail}"))
    if not cond:
        fails.append(name)


def read(p):
    with open(os.path.join(SH, p), encoding="utf-8") as f:
        return f.read()


# ── 1. env-read.sh ──────────────────────────────────────────────────────────
ENV = (
    "# a comment\r\n"
    "PG_PASS='first'\r\n"
    "A=plain\r\n"
    'B="dq \\"in\\" \\\\ x"\n'
    "C='sq $not # a comment'  # trailing\n"
    "D=value # comment\n"
    "E=a#b\n"
    "export F = spaced  \n"
    "  G=1\n"
    "G=2\n"
    'H="has $VAR"\n'
    "I=$HOME\n"
    "J=\n"
    "K=# only a comment\n"
    "L='open\n"
    'M="esc \\$ ok"\n'
    "N='it\\'s'\n"                       # T2492: each checked against docker compose 2.40
    "O='a\\\\'\n"
    "P='a\\nb'#c\n"
    "Q='x'y\n"
    'R="x" PG_PASS=z\n'
    'PG_PASS="dq-pass"\r\n'
)
WANT = {
    "PG_PASS": (0, "dq-pass"), "A": (0, "plain"), "B": (0, 'dq "in" \\ x'),
    "C": (0, "sq $not # a comment"), "D": (0, "value"), "E": (0, "a#b"), "F": (0, "spaced"),
    "G": (0, "2"), "H": (2, ""), "I": (2, ""), "J": (0, ""), "K": (0, ""), "L": (2, ""),
    "M": (0, "esc $ ok"), "N": (0, "it's"), "O": (0, "a\\\\"), "P": (0, "a\\nb"), "Q": (2, ""), "R": (2, ""), "NOPE": (1, ""),
}
box = tempfile.mkdtemp(prefix="t2388-")
envf = os.path.join(box, "test.env")
with open(envf, "w", encoding="utf-8", newline="") as f:
    f.write(ENV)

awks = [("awk", None)]
for name, cmd in (("mawk", ["mawk"]), ("gawk", ["gawk"]), ("busybox awk", ["busybox", "awk"])):
    if shutil.which(cmd[0]):
        d = os.path.join(box, "awk-" + name.replace(" ", "-"))
        os.makedirs(d)
        with open(os.path.join(d, "awk"), "w") as f:
            f.write("#!/bin/sh\nexec " + " ".join(cmd) + ' "$@"\n')
        os.chmod(os.path.join(d, "awk"), 0o755)
        awks.append((name, d))

shell = shutil.which("dash") or "sh"
for name, d in awks:
    env = dict(os.environ)
    if d:
        env["PATH"] = d + os.pathsep + env["PATH"]
    bad = []
    for key, (rc_want, val_want) in WANT.items():
        p = subprocess.run([shell, "-c", '. "$1"; env_get "$2" "$3"', "sh",
                            os.path.join(SH, "env-read.sh"), key, envf],
                           capture_output=True, text=True, env=env)
        if p.returncode != rc_want or (rc_want == 0 and p.stdout != val_want):
            bad.append(f"{key}: rc {p.returncode} {p.stdout!r} want rc {rc_want} {val_want!r} {p.stderr.strip()}")
        if rc_want == 2 and key not in p.stderr:
            bad.append(f"{key}: refusal does not name the setting: {p.stderr!r}")
    check(f"env-read.sh reads .env as compose does ({name})", not bad, "; ".join(bad))

for script in ("restore.sh", "routes.sh"):
    check(f"{script} reads .env through env-read.sh", "env-read.sh" in read(script))
check("no script in selfhosted/ parses .env with its own sed any more",
      not any(re.search(r"sed -n ['\"]s/\^(\$1|PG_PASS)=", read(s)) for s in ("restore.sh", "routes.sh", "backup.sh")))

# ── 2. restore.sh: the file swap and its way back ───────────────────────────
restore = read("restore.sh")
scripts = dict(re.findall(r"^(STAGE|SWAP|BACK|UNSTAGE)='(.*?)'$", restore, re.S | re.M))
check("restore.sh defines STAGE, SWAP, BACK and UNSTAGE", set(scripts) == {"STAGE", "SWAP", "BACK", "UNSTAGE"},
      sorted(scripts))


def vol(script, d, keep="", stdin=None):
    return subprocess.run(["sh", "-c", "set -eu; " + scripts[script], "sh", d, keep],
                          input=stdin, capture_output=True)


def tree(d):
    out = {}
    for base, dirs, files in os.walk(d):
        for n in files:
            p = os.path.join(base, n)
            with open(p, "rb") as f:
                out[os.path.relpath(p, d)] = f.read()
        for n in dirs:
            out.setdefault(os.path.relpath(os.path.join(base, n), d) + "/", b"")
    return out


def put(d, files):
    for rel, data in files.items():
        p = os.path.join(d, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(data)


def tarball(files):
    src = tempfile.mkdtemp(dir=box)
    put(src, files)
    return subprocess.run(["tar", "-C", src, "-czf", "-", "."], capture_output=True, check=True).stdout


OLD = {"media/a.jpg": b"old-a", "env": b"old-env", ".hidden": b"old-h", "backups/b1.dump": b"b1"}
NEW = {"media/n.jpg": b"new-n", "env": b"new-env", "backups/b2.dump": b"b2", "backups/b1.dump": b"b1-from-backup"}

for keep in ("", "backups"):
    d = tempfile.mkdtemp(dir=box)
    put(d, OLD)
    before = tree(d)
    r = vol("STAGE", d, keep, tarball(NEW))
    check(f"STAGE unpacks next to the data in use (keep={keep!r})",
          r.returncode == 0 and {k: v for k, v in tree(d).items() if not k.startswith(".restore-new")} == before,
          r.stderr)
    r = vol("SWAP", d, keep)
    got = tree(d)
    if keep:
        want_live = {"media/n.jpg": b"new-n", "env": b"new-env", "backups/b1.dump": b"b1", "backups/b2.dump": b"b2"}
    else:
        want_live = {"media/n.jpg": b"new-n", "env": b"new-env", "backups/b1.dump": b"b1-from-backup", "backups/b2.dump": b"b2"}
    live = {k: v for k, v in got.items() if not k.endswith("/") and not k.startswith(".restore-old")}
    check(f"SWAP puts the backup in place and keeps the old data aside (keep={keep!r})",
          r.returncode == 0 and live == want_live and got.get(".restore-old/media/a.jpg") == b"old-a"
          and ".restore-new/" not in got, f"{r.stderr} {sorted(got)}")
    if keep:
        check("SWAP leaves backups/ in place and adds the backup's copies without overwriting",
              got.get("backups/b1.dump") == b"b1" and got.get("backups/b2.dump") == b"b2")
    r = vol("SWAP", d, keep)
    check(f"a second SWAP refuses while the old data is still aside (keep={keep!r})", r.returncode != 0)
    r = vol("BACK", d, keep)
    after = {k: v for k, v in tree(d).items() if not (keep and k.startswith("backups/"))}
    want = {k: v for k, v in before.items() if not (keep and k.startswith("backups/"))}
    check(f"BACK after a whole SWAP gives the old data back, byte for byte (keep={keep!r})",
          r.returncode == 0 and after == want, f"{r.stderr} {sorted(after)} vs {sorted(want)}")

# halfway: the old data partly moved aside, nothing new in yet (a SWAP killed in its first half)
d = tempfile.mkdtemp(dir=box)
put(d, OLD)
before = tree(d)
vol("STAGE", d, "", tarball(NEW))
os.makedirs(os.path.join(d, ".restore-old"))
shutil.move(os.path.join(d, "media"), os.path.join(d, ".restore-old", "media"))
r = vol("BACK", d, "")
check("BACK after a SWAP stopped in its first half: old data back, unpacked copy gone",
      r.returncode == 0 and tree(d) == before, f"{r.stderr} {sorted(tree(d))}")

# halfway: all old data aside (mark set), part of the new moved in (killed in its second half)
d = tempfile.mkdtemp(dir=box)
put(d, OLD)
before = tree(d)
vol("STAGE", d, "", tarball(NEW))
os.makedirs(os.path.join(d, ".restore-old"))
for n in ("media", "env", ".hidden", "backups"):
    shutil.move(os.path.join(d, n), os.path.join(d, ".restore-old", n))
open(os.path.join(d, ".restore-old", ".all-moved"), "w").close()
shutil.move(os.path.join(d, ".restore-new", "media"), os.path.join(d, "media"))
r = vol("BACK", d, "")
check("BACK after a SWAP stopped in its second half: old data back, new data gone",
      r.returncode == 0 and tree(d) == before, f"{r.stderr} {sorted(tree(d))}")

d = tempfile.mkdtemp(dir=box)
put(d, OLD)
before = tree(d)
r = vol("STAGE", d, "", b"this is not a tar.gz")
vol("UNSTAGE", d, "")
check("a damaged archive fails STAGE and UNSTAGE leaves the data in use untouched",
      r.returncode != 0 and tree(d) == before)

# ── restore.sh, read: the order that keeps the old data ─────────────────────
pos = lambda s: restore.find(s)
check("restore.sh drops no database before the new one is in place", "dropdb" not in restore
      and "DROP DATABASE IF EXISTS $NEW_DB" in restore and "DROP DATABASE IF EXISTS $OLD_DB" in restore
      and pos("ALTER DATABASE baserow RENAME TO $OLD_DB") > 0)
check("restore.sh checks the dump and its version before it stops anything",
      0 < pos("pg_restore --list") < pos("dump_major") < pos("phase=prepare") < pos("stop_all_but_postgres\nsay"))
check("restore.sh makes the panel's database role before it loads the dump (T2451)",
      pos("stop_all_but_postgres\nsay") < pos("run --rm --no-deps -T db-setup") < pos('pg_restore -U baserow -d "$NEW_DB"'))
check("restore.sh loads the backup into a NEW database name, then swaps",
      pos('pg_restore -U baserow -d "$NEW_DB"') < pos("phase=swap") < pos("db_swap >/dev/null"))
check("restore.sh: .env.before-restore is readable only by the owner",
      "umask 077" in restore and "chmod 600 .env.before-restore" in restore)
check("restore.sh keeps the panel's own copies in /data/backups", 'vol panel /data "$1" backups' in restore)
check("restore.sh offers --undo and --forget", "--undo" in restore and "--forget" in restore)

# ── 3 + 4. backup.sh and restore.sh against a fake docker ───────────────────
FAKE = r'''#!/bin/sh
# docker, as far as backup.sh and restore.sh ask it
if [ "$*" = info ]; then       # NEEDS_ROOT: this user is not in the group docker (T2656)
  [ -z "${NEEDS_ROOT:-}" ] || [ "${AS_ROOT:-}" = 1 ] || { echo "permission denied while trying to connect to the docker API" >&2; exit 1; }
  exit 0
fi
[ -z "${NEEDS_ROOT:-}" ] || [ "${AS_ROOT:-}" = 1 ] || { echo "permission denied" >&2; exit 1; }
echo "$*" >> "$LOG"
if [ -n "${UPD:-}" ]; then     # update.sh (T2707): two images, their names kept in files under $UPD
  ref_id() { case $1 in sha-*) echo "$1" ;; *) cat "$UPD/tag.$(printf '%s' "$1" | tr '/:@' '___')" 2>/dev/null ;; esac; }
  set_tag() { echo "$2" > "$UPD/tag.$(printf '%s' "$1" | tr '/:@' '___')"; }
  case "$*" in
    "compose ps -a -q panel") echo cid-panel; exit 0 ;;
    "compose ps -a -q "*|"compose ps -q "*) exit 0 ;;
    "inspect --format {{.Image}} cid-panel") cat "$UPD/running"; exit 0 ;;
    "inspect --format {{.Config.Image}} cid-panel") cat "$UPD/running-as"; exit 0 ;;
    "image inspect --format {{.Id}} "*) ref_id "$5"; exit ;;
    "image inspect --format"*RepoDigests*) echo "ghcr.io/edablo/edablo@sha256:feed"; exit 0 ;;
    "image inspect --format"*image.version*) img=$(ref_id "$5") || exit 1; cat "$UPD/$img/LABEL" 2>/dev/null; exit 0 ;;
    "image inspect "*) ref_id "$3" >/dev/null; exit ;;
    *verify-attestation*) [ "${FAIL:-}" != signature ] || { echo "no matching attestations" >&2; exit 1; }; exit 0 ;;
    run*"--entrypoint python3"*"update_check"*) echo "${LATEST:-}"; exit 0 ;;
    run*"--entrypoint cat "*) while [ "$1" != cat ]; do shift; done; img=$(ref_id "$2") || exit 1
      cat "$UPD/$img/$(basename "$3")"; exit ;;
    run*"--entrypoint tar "*" -C /app/selfhosted "*) while [ "$1" != tar ]; do shift; done; img=$(ref_id "$2") || exit 1
      exec tar -C "$UPD/$img/selfhosted" -cf - . ;;
    "tag "*) set_tag "$3" "$2"; exit 0 ;;
    "compose pull panel"*) [ "${FAIL:-}" != pull ] || exit 1
      set_tag "$IMG:$EDABLO_VERSION" "${PULLS:-sha-new}"; exit 0 ;;
    "compose config -q") [ "${FAIL:-}" != config ]; exit ;;
    "compose config --images") printf '%s\n' "$IMG:$(sed -n 's/^EDABLO_VERSION=//p' .env | tail -n 1)" postgres:17.12; exit 0 ;;
    "pull postgres:17.12") [ "${FAIL:-}" != others ] || exit 1; set_tag postgres:17.12 sha-pg; exit 0 ;;
    "image ls "*) (cd "$UPD" && ls tag.*) | sed -n 's/.*edablo_//p'; exit 0 ;;
    "image rm "*) rm "$UPD/tag.$(printf '%s' "$3" | tr '/:@' '___')"; exit ;;
    "compose up -d") v=$(sed -n 's/^EDABLO_VERSION=//p' .env | tail -n 1); ref_id "$IMG:${v:-stable}" > "$UPD/running"; echo "$IMG:${v:-stable}" > "$UPD/running-as"; exit 0 ;;
    "compose exec -T panel edablo healthcheck") [ "${FAIL:-}" != start ]; exit ;;
    "compose exec -T panel cat /app/VERSION") cat "$UPD/$(cat "$UPD/running")/VERSION"; exit 0 ;;
  esac
fi
drain() { [ -t 0 ] || cat >/dev/null; }       # a terminal has no end to wait for
case "$*" in                       # the encryption is the real one, without the container
  *"-m backend.age_crypt"*) while [ "$1" != -m ]; do shift; done
     [ "${FAIL:-}" = age ] && { echo "no such image" >&2; exit 125; }
     cd "$REPO" && exec python3 "$@" ;;
esac
[ "$1" = compose ] || exit 0
shift
case "$*" in                       # restore.sh's archive check is the real one too
  *"--entrypoint python3 panel -c"*) while [ "$1" != -c ]; do shift; done; exec python3 "$@" ;;
  *"psql "*) printf '%s\n' "--stdin--" >> "$LOG.sql"; tee -a "$LOG.sql" | grep -q nothing-matches
     case "$*" in *"SHOW server_version_num"*) echo 170012 ;; esac; exit 0 ;;
esac
case "$*" in
  "ps --services --status running") printf 'postgres\npanel\njobs\nbaserow\n'; exit 0 ;;
  *pg_dump*) [ "${FAIL:-}" = pg_dump ] && { printf 'DUMP-HALF'; exit 1; }; [ "${FAIL:-}" = hup ] && { kill -HUP "$PPID"; sleep 0.2; }; printf 'DUMP-WHOLE'; exit 0 ;;
  *"pg_restore -f /dev/null"*) drain; [ "${FAIL:-}" != verify ]; exit $? ;;
  *"pg_restore --list"*) drain
     [ "${FAIL:-}" = list ] && { echo "pg_restore: error: input file does not appear to be a valid archive"; exit 1; }
     printf ';\n;     Dumped from database version: %s.3\n' "${DUMP_VER:-17}"; exit 0 ;;
  *"SHOW server_version_num"*) drain; echo 170012; exit 0 ;;
  *"FROM pg_database"*) drain; exit 0 ;;
  *"exec -T postgres"*|*"stop"*) drain; exit 0 ;;
  *"--entrypoint tar panel"*) [ "${FAIL:-}" = tar ] && { printf 'x'; exit 1; }; cat "$PLAIN_TAR"; exit 0 ;;
  *"--entrypoint tar baserow"*) cat "$PLAIN_TAR"; exit 0 ;;
  *"run --rm"*) drain; exit 0 ;;
esac
exit 0
'''
fake_dir = os.path.join(box, "fakebin")
os.makedirs(fake_dir)
with open(os.path.join(fake_dir, "docker"), "w") as f:
    f.write(FAKE)
os.chmod(os.path.join(fake_dir, "docker"), 0o755)


PLAIN_TAR = os.path.join(box, "plain.tar.gz")
with open(PLAIN_TAR, "wb") as f:
    f.write(tarball({"media/a.jpg": b"a"}))
ENV0 = "PG_PASS=old-pass\nEDABLO_IMAGE=edablo\n"


def install(name):
    d = tempfile.mkdtemp(dir=box, prefix=name + "-")
    for f in ("backup.sh", "restore.sh", "env-read.sh"):
        shutil.copy(os.path.join(SH, f), d)
    with open(os.path.join(d, ".env"), "w") as f:
        f.write(ENV0)
    return d


def run(d, args, fail="", stdin="", **extra):
    log = os.path.join(d, "docker.log")
    open(log, "w").close()
    env = dict(os.environ, PATH=fake_dir + os.pathsep + os.environ["PATH"], LOG=log, FAIL=fail, REPO=ROOT,
               PLAIN_TAR=PLAIN_TAR, **extra)
    p = subprocess.run(["sh"] + args, cwd=d, env=env, input=stdin, capture_output=True, text=True)
    with open(log) as f:
        return p, f.read()


def read_at(d, name):
    with open(os.path.join(d, name)) as f:
        return f.read()


inst = install("backup")
p, log = run(inst, ["./backup.sh"])
made = os.listdir(os.path.join(inst, "backups"))
ok_dir = os.path.join(inst, "backups", made[0]) if len(made) == 1 else ""
check("backup.sh: a good run leaves one whole folder with checksums and starts the services",
      p.returncode == 0 and len(made) == 1 and not made[0].startswith(".")
      and os.path.exists(os.path.join(ok_dir, "SHA256SUMS")) and "start baserow panel jobs" in log,
      p.stdout + p.stderr + str(made))
check("backup.sh: the copy of .env is readable only by the owner",
      bool(ok_dir) and stat.S_IMODE(os.stat(os.path.join(ok_dir, "env")).st_mode) == 0o600)

for fail, what in (("pg_dump", "the dump fails halfway"), ("verify", "the dump does not read back"),
                   ("tar", "the files fail (full disk)")):
    target = os.path.join(inst, "out-" + fail)
    p, log = run(inst, ["./backup.sh", target], fail=fail)
    left = [n for n in os.listdir(inst) if n.startswith(".out-") or n.startswith("out-")]
    check(f"backup.sh: {what} -> no folder, no .partial, an error, services started again",
          p.returncode != 0 and not left and "THE BACKUP FAILED" in p.stdout
          and "start baserow panel jobs" in log, p.stdout + p.stderr + str(left))

# T2344: the SSH connection is lost halfway (SIGHUP) -> cleaned up and started again, as above
target = os.path.join(inst, "out-hup")
p, log = run(inst, ["./backup.sh", target], fail="hup")
left = [n for n in os.listdir(inst) if "out-hup" in n]
check("backup.sh: a lost SSH connection (HUP) -> no .partial, services started again",
      p.returncode != 0 and not left and "start baserow panel jobs" in log, p.stdout + p.stderr + str(left))
check("restore.sh: handles HUP like INT and TERM", "trap 'exit 130' INT TERM HUP" in read("restore.sh"))

# a dated .partial nobody has written to for 12 hours goes away; a young one stays.
# Its own installation: a second backup within the same second would get a taken name.
aged = install("aged")
bk = os.path.join(aged, "backups")
for name, age in ((".20200101-000000.partial", 13 * 3600), (".20200102-000000.partial", 60)):
    os.makedirs(os.path.join(bk, name))
    os.utime(os.path.join(bk, name), (time.time() - age,) * 2)
p, log = run(aged, ["./backup.sh"])
check("backup.sh: clears an old dated .partial, leaves a young one",
      p.returncode == 0 and [n for n in os.listdir(bk) if n.endswith(".partial")] == [".20200102-000000.partial"],
      p.stdout + p.stderr + str(os.listdir(bk)))

# killed outright: the .partial stays, and the next backup clears it
target = os.path.join(inst, "out-killed")
os.makedirs(os.path.join(inst, ".out-killed.partial"))
p, log = run(inst, ["./backup.sh", target])
check("backup.sh: a .partial left by a killed backup is replaced by the next one",
      p.returncode == 0 and os.path.isdir(target) and not os.path.exists(os.path.join(inst, ".out-killed.partial")))

# restore.sh: the checks stop it before anything is stopped or changed
src = ok_dir
inst = install("restore")
env_before = open(os.path.join(inst, ".env")).read()
for fail, extra, what, says in (
        ("list", {}, "a damaged dump", "cannot be read"),
        ("", {"DUMP_VER": "18"}, "a dump from a newer Postgres", "Postgres 18"),
):
    p, log = run(inst, ["./restore.sh", "--yes", src], fail=fail, **extra)
    check(f"restore.sh: {what} stops it before anything is stopped, and says so",
          p.returncode != 0 and says in p.stdout and "Nothing changed." in p.stdout
          and " stop" not in log and "createdb" not in log and "RENAME" not in log
          and open(os.path.join(inst, ".env")).read() == env_before
          and not os.path.exists(os.path.join(inst, ".env.before-restore")), p.stdout + p.stderr + log)

bad_src = tempfile.mkdtemp(dir=box)
for n in os.listdir(src):
    shutil.copy(os.path.join(src, n), bad_src)
with open(os.path.join(bad_src, "env"), "w") as f:
    f.write('PG_PASS="pa$word"\n')
subprocess.run(["sh", "-c", "sha256sum db.dump baserow_data.tar.gz panel_data.tar.gz env > SHA256SUMS"],
               cwd=bad_src, check=True)
p, log = run(inst, ["./restore.sh", "--yes", bad_src])
check("restore.sh: a PG_PASS compose would read differently stops it before Docker is asked",
      p.returncode != 0 and "PG_PASS" in p.stderr and "Nothing changed." in p.stdout and log == "",
      p.stdout + p.stderr + log)

with open(os.path.join(bad_src, "env"), "w") as f:
    f.write('PG_PASS="double-quoted"\r\n')
p, log = run(inst, ["./restore.sh", "--yes", bad_src])
check("restore.sh: a damaged backup (checksums) changes nothing",
      p.returncode != 0 and "damaged" in p.stdout and log == "")

p, log = run(inst, ["./restore.sh", src], stdin="no\n")
check("restore.sh: answering anything but 'restore' changes nothing",
      p.returncode != 0 and " stop" not in log and "createdb" not in log)

# docker exec -T / run -T read stdin: the answer must still reach the question.
p, log = run(inst, ["./restore.sh", src], stdin="restore\n")
check("restore.sh: the typed answer reaches the question (docker does not eat it)",
      p.returncode == 0 and "Restored." in p.stdout and "createdb" in log, p.stdout + p.stderr)
check("restore.sh: after a restore .env is the backup's and .env.before-restore is 0600",
      open(os.path.join(inst, ".env")).read() == open(os.path.join(src, "env")).read()
      and os.path.exists(os.path.join(inst, ".env.before-restore"))
      and stat.S_IMODE(os.stat(os.path.join(inst, ".env.before-restore")).st_mode) == 0o600
      and open(os.path.join(inst, ".env.before-restore")).read() == env_before)

# ── T2492: what an archive may hold, and the password on its way to Postgres ──
import io
import tarfile


def crafted(*members, tail=None):
    """A tar.gz as an attacker would write it: tarfile keeps names GNU tar would clean."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        for name, kind, link, mode in members:
            m = tarfile.TarInfo(name)
            m.type, m.linkname, m.mode = kind, link, mode
            body = b"x" if kind == tarfile.REGTYPE else b""
            m.size = len(body)
            t.addfile(m, io.BytesIO(body))
    return buf.getvalue()[:tail]


REG, SYM, LNK, CHR, FIFO, DIR = (tarfile.REGTYPE, tarfile.SYMTYPE, tarfile.LNKTYPE, tarfile.CHRTYPE,
                                 tarfile.FIFOTYPE, tarfile.DIRTYPE)


def with_archive(data):
    d = tempfile.mkdtemp(dir=box)
    for n in os.listdir(src):
        shutil.copy(os.path.join(src, n), d)
    with open(os.path.join(d, "baserow_data.tar.gz"), "wb") as f:
        f.write(data)
    subprocess.run("sha256sum db.dump baserow_data.tar.gz panel_data.tar.gz env > SHA256SUMS",
                   shell=True, cwd=d, check=True)
    return d


for what, data in (
        ("a name with ..", crafted(("media/../../../etc/cron.d/x", REG, "", 0o644))),
        ("an absolute name", crafted(("/etc/cron.d/x", REG, "", 0o644))),
        ("a link out of the volume", crafted(("media", SYM, "/etc", 0o777))),
        ("a relative link out of the volume", crafted(("a/b", SYM, "../../../etc", 0o777))),
        ("a file placed through a link", crafted(("d", SYM, "media", 0o777), ("d/x", REG, "", 0o644))),
        ("a hard link out of the volume", crafted(("h", LNK, "../../etc/shadow", 0o644))),
        ("a device", crafted(("sda", CHR, "", 0o666))),
        ("a named pipe", crafted(("p", FIFO, "", 0o666))),
        ("a setuid program", crafted(("sh", REG, "", 0o4755))),
        ("gzip that is no tar", __import__("gzip").compress(b"b" * 2000))):
    inst = install("crafted")
    p, log = run(inst, ["./restore.sh", "--yes", with_archive(data)])
    check(f"restore.sh refuses {what} before anything is stopped",
          p.returncode != 0 and "Nothing changed." in p.stdout and "baserow_data.tar.gz is not an archive" in p.stdout
          and " stop" not in log and "createdb" not in log and read_at(inst, ".env") == ENV0, p.stdout + p.stderr)
inst = install("plain")
p, log = run(inst, ["./restore.sh", "--yes", with_archive(crafted(
    ("./", DIR, "", 0o2755), ("./media", DIR, "", 0o755), ("./media/a..b.jpg", REG, "", 0o644),
    ("./now", SYM, "media", 0o777), ("./abs", SYM, "/baserow/data/media", 0o777),
    ("./media/up", SYM, "../media/a..b.jpg", 0o777), ("./copy", LNK, "./media/a..b.jpg", 0o644)))])
check("restore.sh takes ordinary files, folders and links inside the volume", p.returncode == 0, p.stdout + p.stderr)

nasty = with_archive(open(PLAIN_TAR, "rb").read())
with open(os.path.join(nasty, "env"), "w") as f:
    f.write("PG_PASS=\"it's; \\\\ a :pw\"\nEDABLO_IMAGE=edablo\n")
subprocess.run("sha256sum db.dump baserow_data.tar.gz panel_data.tar.gz env > SHA256SUMS", shell=True, cwd=nasty, check=True)
inst = install("password")
p, log = run(inst, ["./restore.sh", "--yes", nasty])
sql = read_at(inst, "docker.log.sql")
check("restore.sh: the database password goes through stdin, quoted, and is on no command line",
      p.returncode == 0 and "PASSWORD 'it''s; \\ a :pw';" in sql and "a :pw" not in log and "pw=" not in log,
      p.stdout + p.stderr + sql)

inst = install("firstpw")
with open(os.path.join(inst, ".env"), "a") as f:
    f.write("EDABLO_ADMIN_PASSWORD='first pass#1'\nEDABLO_ADMIN_PASSWORD_HASH='$2b$12$abc'\nLAST=1\n")
p, log = run(inst, ["./backup.sh", "b"])
env_copy = read_at(os.path.join(inst, "b"), "env")
check("backup.sh leaves the owner's first password out, and nothing else", p.returncode == 0
      and env_copy == ENV0 + "EDABLO_ADMIN_PASSWORD=\nEDABLO_ADMIN_PASSWORD_HASH=\nLAST=1\n" and "first pass" in read_at(inst, ".env"), env_copy)

# T2451: an older backup restored into a newer installation keeps the image it runs now
# (the compose files and db-setup belong to it); everything else comes from the backup.
inst = install("keep")
with open(os.path.join(inst, ".env"), "a") as f:
    f.write("EDABLO_VERSION=1.1.0\n")
older = tempfile.mkdtemp(dir=box)
for n in os.listdir(src):
    shutil.copy(os.path.join(src, n), older)
with open(os.path.join(older, "env"), "w") as f:
    f.write("PG_PASS=from-backup\nEDABLO_IMAGE=edablo\nEDABLO_VERSION=1.0.0\nOTHER=from-backup\n")
subprocess.run("grep -v ' env$' SHA256SUMS > S.new; sha256sum env >> S.new; mv S.new SHA256SUMS",
               shell=True, cwd=older, check=True)
p, log = run(inst, ["./restore.sh", "--yes", older])
env_after = read_at(inst, ".env")
check("restore.sh: an older backup keeps this installation's EDABLO_VERSION, the rest is the backup's (T2451)",
      p.returncode == 0 and "EDABLO_VERSION=1.1.0\n" in env_after and "EDABLO_VERSION=1.0.0" not in env_after
      and "PG_PASS=from-backup\n" in env_after and "OTHER=from-backup\n" in env_after
      and "Kept from this installation: EDABLO_VERSION=1.1.0" in p.stdout
      and stat.S_IMODE(os.stat(os.path.join(inst, ".env")).st_mode) == 0o600, p.stdout + p.stderr + env_after)

# ── 4b. encrypted backups, the nightly one, how many stay (T2436) ────────────
inst = install("crypt")
key_file = os.path.join(inst, "key.txt")
p, log = run(inst, ["./backup.sh", "--new-key", "key.txt"])
env_now = read_at(inst, ".env")
key_text = read_at(inst, "key.txt")
check("backup.sh --new-key: the private key goes into the file, the public one into .env",
      p.returncode == 0 and "AGE-SECRET-KEY-1" in key_text and "EDABLO_BACKUP_KEY=age1" in env_now
      and "AGE-SECRET" not in env_now + p.stdout + p.stderr + log and "PG_PASS=old-pass" in env_now
      and stat.S_IMODE(os.stat(key_file).st_mode) == 0o600, p.stdout + p.stderr)
p, _ = run(inst, ["./backup.sh", "--new-key", "key.txt"])
check("backup.sh --new-key never writes over a key file", p.returncode != 0 and read_at(inst, "key.txt") == key_text)
p, log = run(inst, ["./backup.sh", "safe"])
safe = os.path.join(inst, "safe")
inside = b"".join(open(os.path.join(safe, n), "rb").read() for n in os.listdir(safe)) if os.path.isdir(safe) else b""
check("backup.sh with a key: every part is encrypted, nothing readable is left",
      p.returncode == 0 and sorted(os.listdir(safe)) == ["SHA256SUMS", "baserow_data.tar.gz.age", "db.dump.age", "env.age",
                                                         "image", "panel_data.tar.gz.age"]
      and b"DUMP-WHOLE" not in inside and b"old-pass" not in inside, p.stdout + p.stderr)
for fail, what in (("pg_dump", "the dump fails halfway"), ("tar", "the files fail"), ("age", "the encryption fails")):
    p, log = run(inst, ["./backup.sh", "broken"], fail=fail)
    check(f"backup.sh with a key: {what} -> no folder, an error",
          p.returncode != 0 and not [n for n in os.listdir(inst) if "broken" in n]
          and ("start baserow panel jobs" in log) == (" stop " in log), p.stdout + p.stderr)
with open(os.path.join(inst, ".env"), "a") as f:
    f.write("EDABLO_BACKUP_KEY=age1notakey\n")
p, log = run(inst, ["./backup.sh", "broken"])
check("backup.sh: a key that is not one stops it before the panel is stopped", p.returncode != 0 and " stop " not in log
      and "not a public key" in p.stdout, p.stdout + p.stderr)
with open(os.path.join(inst, ".env"), "w") as f:
    f.write(env_now)
p, log = run(inst, ["./backup.sh", "broken"], fail="age")
check("backup.sh: an image that cannot encrypt is named, the key is not blamed", p.returncode != 0 and " stop " not in log
      and "edablo:stable" in p.stdout and "not a public key" not in p.stdout, p.stdout + p.stderr)
with open(os.path.join(inst, ".env"), "w") as f:
    f.write(env_now.replace("EDABLO_IMAGE=edablo\n", ""))
for args in (["broken"], ["--new-key", "key2.txt"]):
    p, log = run(inst, ["./backup.sh", *args])
    check("backup.sh %s: says that EDABLO_IMAGE is missing" % args[0], p.returncode != 0 and log == ""
          and "EDABLO_IMAGE is not in .env" in p.stdout and not os.path.exists(os.path.join(inst, args[-1])), p.stdout + p.stderr)

inst2 = install("crypt-restore")
p, log = run(inst2, ["./restore.sh", "--yes", safe])
check("restore.sh: an encrypted backup without a key says what it needs, nothing changes",
      p.returncode != 0 and "--key" in p.stdout and " stop" not in log and read_at(inst2, ".env") == ENV0)
run(inst2, ["./backup.sh", "--new-key", "other.txt"])
env2 = read_at(inst2, ".env")
p, log = run(inst2, ["./restore.sh", "--yes", "--key", "other.txt", safe])
check("restore.sh: another key changes nothing", p.returncode != 0 and "another backup" in p.stdout and " stop" not in log
      and read_at(inst2, ".env") == env2, p.stdout + p.stderr)
p, log = run(inst2, ["./restore.sh", "--yes", "--key", key_file, safe])
check("restore.sh: with the key everything is put back, .env too", p.returncode == 0 and "Restored." in p.stdout
      and read_at(inst2, ".env") == env_now and "createdb" in log, p.stdout + p.stderr)
check("restore.sh: no key on any command line", "AGE-SECRET" not in log)
new = install("crypt-new")
os.remove(os.path.join(new, ".env"))
p, log = run(new, ["./restore.sh", "--yes", "--key", key_file, safe])
check("restore.sh: an encrypted backup on a new server without .env", p.returncode == 0 and read_at(new, ".env") == env_now,
      p.stdout + p.stderr)

# ── 4c. T2514: whose image opens a backup, and one script at a time ──────────
named = tempfile.mkdtemp(dir=box)
for n in os.listdir(safe):
    shutil.copy(os.path.join(safe, n), named)
with open(os.path.join(named, "image"), "w") as f:
    f.write("evil.example/x:1\n")
subprocess.run("sha256sum db.dump.age baserow_data.tar.gz.age panel_data.tar.gz.age env.age image > SHA256SUMS", shell=True,
               cwd=named, check=True)
own = install("own-image")
p, log = run(own, ["./restore.sh", "--key", key_file, named], stdin="no\n")
check("restore.sh: the installed image opens the backup, never the one the backup names",
      p.returncode != 0 and "edablo:stable" in log and "evil.example" not in log, p.stdout + p.stderr + log)
bare = install("bare")
os.remove(os.path.join(bare, ".env"))
p, log = run(bare, ["./restore.sh", "--key", key_file, named], stdin="no\n")
check("restore.sh on a new server: shows the backup's image and runs nothing before the answer",
      p.returncode != 0 and "evil.example/x:1" in p.stdout and log == "" and not os.path.exists(os.path.join(bare, ".env")),
      p.stdout + p.stderr + log)
# T2694: here the name shown first is not the one in the backup's settings, so that one is shown too.
p, log = run(bare, ["./restore.sh", "--key", key_file, named], stdin="restore\nrestore\n")
check("restore.sh on a new server: the image the settings name is shown and asked about too",
      p.returncode == 0 and "Restored." in p.stdout and "EDABLO_IMAGE=edablo:stable" in p.stdout
      and "evil.example/x:1" in log, p.stdout + p.stderr)
with open(os.path.join(named, "image"), "w") as f:
    f.write("--privileged\n")
subprocess.run("sha256sum db.dump.age baserow_data.tar.gz.age panel_data.tar.gz.age env.age image > SHA256SUMS", shell=True,
               cwd=named, check=True)
os.remove(os.path.join(bare, ".env"))
p, log = run(bare, ["./restore.sh", "--yes", "--key", key_file, named])
check("restore.sh: an image name that is an option of docker is refused", p.returncode != 0 and log == "", p.stdout + log)

import fcntl
busy = install("busy")
held = os.open(busy, os.O_RDONLY)
fcntl.flock(held, fcntl.LOCK_EX)
for cmd in (["./backup.sh"], ["./restore.sh", "--yes", src], ["./restore.sh", "--undo"], ["./restore.sh", "--forget"]):
    p, log = run(busy, cmd)
    check(" ".join(cmd[:2])[:24] + ": refused while another backup or restore works, nothing is stopped",
          p.returncode != 0 and "Another ./backup.sh or ./restore.sh" in p.stdout and log == ""
          and not os.path.exists(os.path.join(busy, "backups")), p.stdout + p.stderr + log)
os.close(held)
p, log = run(busy, ["./backup.sh"])
check("backup.sh: works again when the other one is done", p.returncode == 0, p.stdout + p.stderr)

with open(os.path.join(fake_dir, "crontab"), "w") as f:
    f.write('#!/bin/sh\n[ "$1" = -l ] && { cat "$CRON" 2>/dev/null; exit; }\ncat > "$CRON"\n')
os.chmod(os.path.join(fake_dir, "crontab"), 0o755)
cron = os.path.join(box, "cron")
with open(cron, "w") as f:
    f.write("5 4 * * * /home/me/other.sh\n")
inst = install("night")
run(inst, ["./backup.sh", "--nightly", "01:30"], CRON=cron)
p, _ = run(inst, ["./backup.sh", "--nightly", "03:05", "--keep", "2"], CRON=cron)
lines = open(cron).read().splitlines()
check("backup.sh --nightly: one line of ours, the others stay", p.returncode == 0 and len(lines) == 2
      and lines[0] == "5 4 * * * /home/me/other.sh" and lines[1].startswith("5 3 * * * cd ") and "--keep 2" in lines[1], lines)
check("backup.sh --nightly: says when backups are not encrypted", "NOT encrypted" in p.stdout)
for n in ("20260101-030000", "20260102-030000", "20260103-030000"):
    os.makedirs(os.path.join(inst, "backups", n))
    open(os.path.join(inst, "backups", n, "SHA256SUMS"), "w").close()
os.makedirs(os.path.join(inst, "backups", "20250101-030000"))             # not a whole backup of ours
os.makedirs(os.path.join(inst, "backups", "mine"))
command = lines[1].split("* * * ", 1)[1].split(" # ")[0].replace("PATH=/usr/local/bin:/usr/bin:/bin ", "")
p, _ = run(inst, ["-c", command], CRON=cron)
left = sorted(n for n in os.listdir(os.path.join(inst, "backups")) if n != "backup.log")
check("the nightly command works as written, keeps the 2 newest and what is not its own",
      p.returncode == 0 and len(left) == 4 and "20260103-030000" in left and "20260102-030000" not in left
      and {"mine", "20250101-030000"} <= set(left), str(left) + p.stdout + p.stderr)
p, _ = run(inst, ["./backup.sh", "--nightly", "off"], CRON=cron)
check("backup.sh --nightly off removes only its line", open(cron).read().split() == "5 4 * * * /home/me/other.sh".split())
for bad in (["--nightly", "25:00"], ["--nightly", "3"], ["--keep", "0"], ["--keep", "x"], ["--wat"]):
    p, log = run(inst, ["./backup.sh", *bad], CRON=cron)
    check("backup.sh refuses %s" % " ".join(bad), p.returncode != 0 and "Usage" in p.stdout and log == "")

# ── 4d. T2656: a user who is not in the group docker ─────────────────────────
# sudo, id and crontab answer from here; "root" is whatever runs below the stand-in for sudo.
sbin = os.path.join(box, "sbin")
os.makedirs(sbin)
for name, body in (
        ("sudo", 'echo "$*" >> "$SUDO_LOG"\n[ "${NO_SUDO:-}" != 1 ] || exit 1\nAS_ROOT=1 SUDO_USER=anna; export AS_ROOT SUDO_USER; exec "$@"'),
        ("id", '[ "$*" = -u ] || exec /usr/bin/id "$@"\n[ "${AS_ROOT:-}" = 1 ] && echo 0 || echo 1000'),
        ("chown", 'echo "$*" >> "$CHOWN_LOG"'),
        ("crontab", 'u=anna; [ "${AS_ROOT:-}" != 1 ] || u=root\n[ "$1" != -u ] || { u=$2; shift 2; }\n'
                    '[ "$1" != -l ] || { cat "$CRON.$u" 2>/dev/null; exit $?; }\ncat > "$CRON.$u.new"; mv "$CRON.$u.new" "$CRON.$u"')):
    with open(os.path.join(sbin, name), "w") as f:
        f.write("#!/bin/sh\n" + body + "\n")
    os.chmod(os.path.join(sbin, name), 0o755)


def as_anna(d, args, **extra):
    logs = {k: os.path.join(d, k.lower()) for k in ("SUDO_LOG", "CHOWN_LOG", "CRON")}
    for k in ("SUDO_LOG", "CHOWN_LOG"):
        open(logs[k], "w").close()
    extra = {"NEEDS_ROOT": "1", **logs, "PATH": os.pathsep.join((sbin, fake_dir, os.environ["PATH"])), **extra}
    env = dict(os.environ, LOG=os.path.join(d, "docker.log"), FAIL="", REPO=ROOT, PLAIN_TAR=PLAIN_TAR, **extra)
    env.pop("SUDO_USER", None)
    p = subprocess.run(["sh"] + args, cwd=d, env=env, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    return p, read_at(d, "sudo_log").splitlines(), read_at(d, "chown_log")


anna = install("anna")
p, sudo, chown = as_anna(anna, ["./backup.sh", "with space"])
check("backup.sh without the group: asks sudo once, at the start, and makes a whole backup",
      p.returncode == 0 and sudo == ["env sh ./backup.sh with space"] and os.path.exists(os.path.join(anna, "with space", "SHA256SUMS")),
      p.stdout + p.stderr + str(sudo))
check("... which goes to the owner of the folder", ".with space.partial" in chown, chown)
p, sudo, _ = as_anna(anna, ["./restore.sh", "--yes", "with space"])
check("restore.sh without the group: works, and says the command with sudo",
      p.returncode == 0 and len(sudo) == 1 and "sudo docker compose logs -f panel" in p.stdout, p.stdout + p.stderr)
p, sudo, chown = as_anna(anna, ["./backup.sh", "--new-key", "key.txt"])
check("backup.sh --new-key without the group: the key file and .env stay the owner's",
      p.returncode == 0 and "key.txt" in chown and ".env.new" in chown, p.stdout + p.stderr + chown)
if shutil.which("setfacl"):      # T2656: found on a real server: default ACLs win over the umask
    acl = install("acl")
    if subprocess.run(["setfacl", "-d", "-m", "u::rwx,g::rwx,o::r-x", acl], capture_output=True).returncode == 0:
        p, _ = run(acl, ["./backup.sh", "b"])
        p2, _ = run(acl, ["./backup.sh", "--new-key", "key.txt"])
        modes = {n: oct(stat.S_IMODE(os.stat(os.path.join(acl, n)).st_mode)) for n in ("b", "b/env", "key.txt", ".env")}
        check("a folder with default ACLs: the backup, the key and .env stay private", p.returncode == p2.returncode == 0
              and modes == {"b": "0o700", "b/env": "0o600", "key.txt": "0o600", ".env": "0o600"}, modes)
p, sudo, _ = as_anna(anna, ["./backup.sh", "x"], NEEDS_ROOT="")
check("backup.sh with the group: no sudo at all", p.returncode == 0 and sudo == [], p.stdout + p.stderr)
p, sudo, _ = as_anna(anna, ["./backup.sh", "y"], NO_SUDO="1")
check("backup.sh: a refused sudo changes nothing", p.returncode != 0 and not os.path.exists(os.path.join(anna, "y")), p.stdout)
cron = {u: os.path.join(anna, "cron." + u) for u in ("anna", "root")}
with open(cron["anna"], "w") as f:
    f.write("5 5 * * * mine\n")
p, sudo, _ = as_anna(anna, ["./backup.sh", "--nightly", "03:00"], NEEDS_ROOT="")
check("--nightly with the group: in the user's own crontab", p.returncode == 0 and "./backup.sh --keep 14" in open(cron["anna"]).read()
      and not os.path.exists(cron["root"]), p.stdout + p.stderr)
p, sudo, _ = as_anna(anna, ["./backup.sh", "--nightly", "04:00"])
check("--nightly after leaving the group: moves to root's crontab, says so, the user's other lines stay",
      p.returncode == 0 and open(cron["anna"]).read() == "5 5 * * * mine\n" and "0 4 * * * cd" in open(cron["root"]).read()
      and "root's crontab" in p.stdout, p.stdout + p.stderr)
p, sudo, _ = as_anna(anna, ["./backup.sh", "--nightly", "off"])
check("--nightly off without the group: out of root's crontab", p.returncode == 0 and "backup.sh" not in open(cron["root"]).read())
with open(cron["anna"], "w") as f:       # T2658: a member of the group before; now a typing error
    f.write("5 5 * * * mine\n0 3 * * * cd x && ./backup.sh # edablo-backup %s\n" % anna)
before = open(cron["anna"]).read()
for bad in ("3:00", "24:00", "03:00:00"):
    p, sudo, _ = as_anna(anna, ["./backup.sh", "--nightly", bad])
    check(f"--nightly {bad}: refused, the nightly backup that is there stays", p.returncode != 0
          and open(cron["anna"]).read() == before, open(cron["anna"]).read())
odd = os.path.join(box, "with space")
shutil.copytree(anna, odd)
with open(os.path.join(odd, "cron.anna"), "w") as f:
    f.write("0 3 * * * x # edablo-backup %s\n" % odd)
p, sudo, _ = as_anna(odd, ["./backup.sh", "--nightly", "03:00"])
check("--nightly in a folder cron cannot take: refused, the old line stays", p.returncode != 0
      and "characters cron does not take" in p.stdout and "edablo-backup" in open(os.path.join(odd, "cron.anna")).read(), p.stdout)

# ── 4e. T2658: a person at a terminal is offered a key ───────────────────────
import pty
import select


def on_terminal(d, args, answers, **extra):
    """backup.sh on a real terminal. An answer may be a function of the screen so far."""
    env = dict(os.environ, PATH=fake_dir + os.pathsep + os.environ["PATH"], LOG=os.path.join(d, "docker.log"), FAIL="",
               REPO=ROOT, PLAIN_TAR=PLAIN_TAR, CRON=os.path.join(d, "cron"))
    env.update(extra)
    pid, fd = pty.fork()
    if pid == 0:
        os.chdir(d)
        os.execvpe("sh", ["sh", *args], env)
    screen, seen, left = "", 0, list(answers)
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
        screen += part.decode(errors="replace")
        if left and left[0][0] in screen[seen:]:
            answer = left.pop(0)[1]
            seen = len(screen)
            os.write(fd, (answer(screen) if callable(answer) else answer).encode())
    return os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]), screen, left


OFFER, PROOF = "Encrypt the backups? [Y/n]", "last 6 characters of the key:"


def last_six(screen):
    return re.findall(r"AGE-SECRET-KEY-1[0-9A-Z]+", screen)[-1][-6:].lower() + "\n"


def parts(d):
    return sorted(n for r, _, names in os.walk(os.path.join(d, "backups")) for n in names)


d = install("offer")
c, out, left = on_terminal(d, ["./backup.sh"], [(OFFER, "\n"), (PROOF, "nonono\n"), (PROOF, last_six)])
key_text = read_at(d, "edablo-backup-key.txt") if c == 0 else ""
check("the first backup at a terminal: Enter = a key, shown, asked for, and the backup is encrypted",
      c == 0 and not left and "Those are not its last 6" in out and "EDABLO_BACKUP_KEY=age1" in read_at(d, ".env")
      and "db.dump.age" in parts(d) and "db.dump" not in parts(d), (c, left, out))
check("... the key on the screen is the one in the file, for its owner only",
      re.findall(r"AGE-SECRET-KEY-1[0-9A-Z]+", out)[:1] == re.findall(r"(?m)^AGE-SECRET-KEY-1[0-9A-Z]+", key_text)
      and stat.S_IMODE(os.stat(os.path.join(d, "edablo-backup-key.txt")).st_mode) == 0o600, out)
new = tempfile.mkdtemp(dir=box, prefix="offer-new-")
for n in ("restore.sh", "env-read.sh"):
    shutil.copy(os.path.join(SH, n), new)
with open(os.path.join(new, "copied.txt"), "w") as f:      # only the line somebody copied from the screen
    f.write(re.findall(r"AGE-SECRET-KEY-1[0-9A-Z]+", out)[0] + "\n")
made = os.path.join(d, "backups", os.listdir(os.path.join(d, "backups"))[0])
p, _ = run(new, ["./restore.sh", "--yes", "--key", "copied.txt", made])
check("... and a restore on a new server works with nothing but the line copied from the screen",
      p.returncode == 0 and "PG_PASS=old-pass" in read_at(new, ".env"), p.stdout + p.stderr)
c, out, left = on_terminal(d, ["./backup.sh", "--nightly", "03:00"], [])
check("with a key nothing is asked any more", c == 0 and OFFER not in out and "NOT encrypted" not in out, out)

for what, answers in (("three wrong answers", [(OFFER, "y\n")] + [(PROOF, "wrong\n")] * 3),
                      ("Ctrl+C at the key", [(OFFER, "y\n"), (PROOF, chr(3))]),
                      ("Ctrl+D at the key", [(OFFER, "y\n"), (PROOF, chr(4))]),
                      ("Ctrl+D at the question", [(OFFER, chr(4))])):
    for args in (["./backup.sh"], ["./backup.sh", "--nightly", "03:00"]):
        d = install("offer-no")
        with open(os.path.join(d, "cron"), "w") as f:
            f.write("0 1 * * * old # edablo-backup %s\n" % d)
        c, out, left = on_terminal(d, args, answers)
        check(f"{what} ({' '.join(args)}): no key, no backup, the crontab as it was", c != 0 and not left
              and read_at(d, ".env") == ENV0 and not os.path.exists(os.path.join(d, "edablo-backup-key.txt"))
              and not os.path.exists(os.path.join(d, "backups")) and " old # " in read_at(d, "cron"), (c, left, out))
d = install("offer-n")
c, out, left = on_terminal(d, ["./backup.sh"], [(OFFER, "n\n")])
check("no = a backup without encryption, as before", c == 0 and "db.dump" in parts(d) and read_at(d, ".env") == ENV0, out)
c, out, left = on_terminal(d, ["./backup.sh", "again"], [])
check("... and the next backup does not ask again", c == 0 and OFFER not in out, out)
c, out, left = on_terminal(d, ["./backup.sh", "--nightly", "03:00"], [(OFFER, "\n"), (PROOF, last_six)])
check("--nightly asks: yes = the key, then the line", c == 0 and not left and "EDABLO_BACKUP_KEY=age1" in read_at(d, ".env")
      and "0 3 * * * cd" in read_at(d, "cron") and "NOT encrypted" not in out, (c, left, out))
d = install("offer-old")
c, out, left = on_terminal(d, ["./backup.sh"], [(OFFER, "\n")], FAIL="age")
check("an image that cannot make a key: stops, nothing changed", c != 0 and "The key was not made" in out
      and read_at(d, ".env") == ENV0 and not os.path.exists(os.path.join(d, "edablo-backup-key.txt")), out)
shutil.copy(os.path.join(SH, "recovery.sh"), anna)
p, sudo, _ = as_anna(anna, ["./recovery.sh"])
check("recovery.sh without the group: goes on with sudo", p.returncode == 0 and len(sudo) == 1 and "Recovery in the panel: off" in p.stdout,
      p.stdout + p.stderr)

# Every place that names the way into the group says what it means, right there.
WARN = "Whoever is in the group docker has full control of the server."
places = ["site/install.sh", "CHANGELOG.md"]
for top in ("selfhosted", "docs/manual", "site", "docs_site"):
    for at, _, names in os.walk(os.path.join(ROOT, top)):
        places += [os.path.relpath(os.path.join(at, n), ROOT) for n in names if n.endswith((".md", ".sh", ".html", ".yml", ".example"))]
found = []
for place in sorted(set(places)):
    lines = open(os.path.join(ROOT, place), encoding="utf-8").read().splitlines()
    for i, l in enumerate(lines):
        if re.search(r"(usermod|adduser|gpasswd -a)\b.*docker", l):
            near = " ".join(" ".join(lines[max(0, i - 6):i + 7]).replace("`", "").replace('say "', "").replace('"', "").split())
            found.append((place, WARN in near))
check("usermod stands only next to the warning", found and all(ok for _, ok in found)
      and {p for p, _ in found} == {"site/install.sh", "selfhosted/README.md"}, found)

# ── 5. compose and routes.sh ─────────────────────────────────────────────────
compose = read("docker-compose.yml")


def service(name):
    m = re.search(rf"^  {name}:\n(.*?)(?=^  \w|^networks:|^volumes:)", compose, re.S | re.M)
    return m.group(1) if m else ""


def nets(name):
    m = re.search(r"^    networks: \[([^\]]*)\]", service(name), re.M)
    return {x.strip() for x in m.group(1).split(",")} if m else {"default"}


names = re.findall(r"^  ([\w-]+):\n(?:    #.*\n)*    (?:image|<<)", compose[compose.index("\nservices:"):], re.M)
check("the services were found", {"postgres", "baserow", "panel", "jobs", "mcp", "gotenberg", "print-gate", "caddy",
                                  "office", "office-gate", "cad", "cad-gate", "osrm", "db-setup", "clean-up",
                                  "recovery"} == set(names), names)
xpanel = compose[compose.index("x-panel:"):compose.index("\nservices:")]
check("jobs is on the default and the database network", "networks: [default, db]" in xpanel and "networks:" not in service("jobs"))
where = {n: nets(n) for n in names if n != "jobs"} | {"jobs": {"default", "db"}}
meets = lambda a: {b for b in where if b != a and where[a] & where[b]}
check("gotenberg meets print-gate and nobody else (T2492)", meets("gotenberg") == {"print-gate"}, meets("gotenberg"))
check("print-gate meets only the panel and gotenberg", meets("print-gate") == {"panel", "gotenberg"}, meets("print-gate"))
# T2531: what opens files from anybody stands alone behind its gate.
check("office meets office-gate and nobody else", meets("office") == {"office-gate"}, meets("office"))
check("office-gate meets only the panel and office", meets("office-gate") == {"panel", "office"}, meets("office-gate"))
check("cad meets cad-gate and nobody else", meets("cad") == {"cad-gate"}, meets("cad"))
# T2642: the recovery worker is on the database network alone: no way out, nobody else's network.
check("recovery is on the internal database network only", nets("recovery") == {"db"}, nets("recovery"))
for n in ("postgres", "baserow"):
    check(f"only the panel, jobs, db-setup, cad-gate, clean-up, recovery (T2642) and each other reach {n}",
          meets(n) == {"postgres", "baserow", "panel", "jobs", "db-setup", "cad-gate", "clean-up", "recovery"} - {n}, meets(n))
gate = service("cad-gate")
check("cad-gate hands out uploaded files and nothing else", re.search(
    r"@file \{\s+method GET\s+path /media/user_files/\*\s+\}\s+handle @file \{\s+reverse_proxy baserow:80", gate)
    and re.search(r"handle \{\s+respond 404", gate) and gate.count("reverse_proxy") == 1)
check("office: no Chromium, no webhooks, no downloads", all(
    x in service("office") for x in ("--chromium-disable-routes", "--webhook-disable", "--api-disable-download-from")))
check("cad sees its own volume only, and may not swap", re.findall(r"^      - (\S+)$", service("cad"), re.M) == ["cad_data:/cad"]
      and "mem_limit: ${CAD_MEMORY:-2g}\n    memswap_limit: ${CAD_MEMORY:-2g}" in service("cad"))
check("the panel keeps cad_data outside /data, which restore.sh moves", "- cad_data:/cad\n" in xpanel)
check("both are off in a new installation", not {"office", "cad"} & set(
    re.search(r"^COMPOSE_PROFILES=(.*)$", read(".env.example"), re.M).group(1).split(",")))
for net in ("db", "print", "render", "office", "office_render", "cad"):
    check(f"the network {net} is internal (no internet)",
          re.search(rf"^networks:\n(?:.*\n)*?  {net}:.*\n    internal: true", compose, re.M) is not None)
got = service("gotenberg")
deny = re.search(r"--chromium-deny-list=([^\"]+)\"", got)
check("gotenberg may load the page and what is inside it, nothing else", bool(deny) and not any(
          re.search(deny.group(1), u) for u in ("file:///tmp/x/index.html", "data:image/png;base64,AA", "about:blank"))
      and all(re.search(deny.group(1), u) for u in ("http://panel:8080/", "https://example.com/a.png", "file:///etc/passwd",
                                                     "http://169.254.169.254/")), got)
check("gotenberg: no JavaScript, no LibreOffice, no webhooks, no downloads", all(
    x in got for x in ("--chromium-disable-javascript", "--libreoffice-disable-routes", "--webhook-disable", "--api-disable-download-from")))
for n in names:
    b = service(n) + (xpanel if "*panel" in service(n) else "")
    check(f"{n} cannot gain rights, and has a limit on processes",
          ("*hardened" in b or "no-new-privileges:true" in b) and "cap_drop" in b + compose[:compose.index("x-panel:")]
          and ("pids_limit" in b or n == "db-setup"))
for n in ("panel", "jobs", "mcp", "gotenberg", "print-gate", "office", "office-gate", "cad", "cad-gate", "caddy"):
    check(f"{n} has a memory ceiling", "mem_limit" in service(n) + (xpanel if "*panel" in service(n) else ""))
check("the panel does not get the MCP server's token and secret",
      'EDABLO_MCP_TOKEN: ""' in xpanel and 'EDABLO_MCP_SECRET: ""' in xpanel)
floating = [m for m in re.findall(r"image: \$\{(?!EDABLO_CAD_IMAGE)\w+:-([^}]+)\}", compose)   # ours follows EDABLO_VERSION
            if not re.search(r":v?\d+\.\d+(\.\d+)?(-[\w.]+)?$", m)]
check("every service image is pinned to a tested minor version", not floating, floating)
example = read(".env.example")
check(".env.example names the same pinned versions",
      all(t in example for t in ("postgres:17.12", "gotenberg/gotenberg:8.40.0", "caddy:2.11.9")))

routes = read("routes.sh")
join = routes[routes.find('step "Joining'):routes.find('step "Joining') + 200]
check("routes.sh: joining areas installs nothing on the fly", "apt-get" not in join)
check("routes.sh: joining areas runs without network and as the user",
      re.search(r"net=none; peak=0\n    step \"Joining", routes) is not None and "user=0:0" not in routes)
check("routes.sh: the join image is built once from a pinned Debian",
      re.search(r"^MERGE_BASE=debian:\d+\.\d+-slim@sha256:[0-9a-f]{64}$", routes, re.M) is not None and "docker build" in routes)

# ── T2492: routes.sh as it runs, with a docker and a curl that answer from here ──
FAKE_ROUTES = r"""#!/bin/sh
[ "$*" != info ] || exit 0
echo "docker $*" >> "$LOG"
case "$*" in
  "port "*) [ "${FAIL:-}" = port ] || echo 127.0.0.1:5999 ;;
  "inspect -f {{.State.Running}}"*) echo true ;;
esac
exit 0
"""
FAKE_CURL = r"""#!/bin/sh
echo "curl $*" >> "$LOG"
case "$*" in
  */nearest/*) printf '{"code":"Ok","location":[1.0,2.0]}' ;;
  */route/*) printf '{"code":"Ok"}' ;;
  *.md5) echo "<html>login" ;;
  *-fsIL*) printf 'content-length: 1000000\n' ;;
esac
exit 0
"""
rbin = os.path.join(box, "rbin")
os.makedirs(rbin)
for fname, body in (("docker", FAKE_ROUTES), ("curl", FAKE_CURL)):
    with open(os.path.join(rbin, fname), "w") as f:
        f.write(body)
    os.chmod(os.path.join(rbin, fname), 0o755)
RENV = "S='trial'\nCOMPOSE_PROFILES=pdf,x\\ty\nOSRM_URL=http://osrm:5000\n"


def routes_box(env_text=RENV):
    d = tempfile.mkdtemp(dir=box, prefix="routes-")
    for n in ("routes.sh", "env-read.sh", "docker-compose.yml"):
        shutil.copy(os.path.join(SH, n), d)
    with open(os.path.join(d, ".env"), "w") as f:
        f.write(env_text)
    os.chmod(os.path.join(d, ".env"), 0o600)
    return d


def routes_run(d, *args, path="", **extra):
    log = os.path.join(d, "log")
    open(log, "w").close()
    p = subprocess.run(["bash", os.path.join(d, "routes.sh"), *args], capture_output=True, text=True, cwd=d, timeout=60,
                       env=dict(os.environ, LOG=log, PATH=(path + os.pathsep if path else "") + rbin + os.pathsep + os.environ["PATH"], **extra))
    return p, open(log).read()


osrm = re.search(r"\$\{OSRM_IMAGE:-([^}]*)\}", read("docker-compose.yml")).group(1)


def map_tar(d, name, *members):
    p = os.path.join(d, name)
    with tarfile.open(p, "w") as t:
        for n, kind, link, mode in (("./", DIR, "", 0o755), ("./INFO", REG, "", 0o644), ("./map.osrm", REG, "", 0o644), *members):
            m = tarfile.TarInfo(n)
            m.type, m.linkname, m.mode = kind, link, mode
            body = ("image=%s\nareas=a\nbuilt=b\n" % osrm).encode() if n == "./INFO" else b"x" if kind == REG else b""
            m.size = len(body)
            t.addfile(m, io.BytesIO(body))
    return p


for what, member in (("..", ("../../x", REG, "", 0o644)), ("an absolute name", ("/tmp/x", REG, "", 0o644)),
                     ("a link", ("./map.osrm.names", SYM, "/etc/passwd", 0o777)), ("a hard link", ("./h", LNK, "./INFO", 0o644)),
                     ("a device", ("./d", CHR, "", 0o666)), ("a setuid file", ("./s", REG, "", 0o4755)),
                     ("a folder", ("./sub/x", REG, "", 0o644))):
    d = routes_box()
    p, log = routes_run(d, "import", map_tar(d, "m.tar", member))
    check(f"routes.sh import refuses {what} before unpacking", p.returncode != 0 and "nothing changed" in p.stderr
          and not os.listdir(os.path.join(d, "osrm-data", "new")) and "docker run" not in log and read_at(d, ".env") == RENV, p.stderr)
d = routes_box()
p, log = routes_run(d, "import", map_tar(d, "map 10:30.tar"))
check("routes.sh import takes a map, and .env keeps everything else as it was", p.returncode == 0
      and read_at(d, ".env") == RENV.replace("pdf,x\\ty", "pdf,x\\ty,routes")
      and stat.S_IMODE(os.stat(os.path.join(d, ".env")).st_mode) == 0o600, p.stdout + p.stderr + read_at(d, ".env"))
probe = next((x for x in log.splitlines() if x.startswith("docker run") and "osrm-routed" in x), "")
check("routes.sh tests a map without rights, read-only, with limits", all(x in probe for x in (
      "--user ", "--read-only", "--cap-drop ALL", "no-new-privileges", "--pids-limit", "--memory=")), probe)
# T2658: root under umask 077 unpacks files that only root reads; the test runs as the folder's owner
src = read("routes.sh")
body = src[src.index("cmd_import() {"):]
body = body[:body.index("\n}\n")]
check("routes.sh import: the new map goes to the owner of the folder before the test reads it",
      0 < body.find('--no-same-permissions') < body.find('mine "$root/new"') < body.find('probe "$root/new"'), body)
p, _ = routes_run(d, "export", "out 10:30.tar")
check("routes.sh export: a colon in the name is no other computer", p.returncode == 0 and os.path.exists(os.path.join(d, "out 10:30.tar")), p.stderr)
d = routes_box()
p, log = routes_run(d, "import", map_tar(d, "m.tar"), FAIL="port")
check("routes.sh stops at once when the test server does not start", p.returncode != 0 and "did not start" in p.stderr
      and "curl" not in log and read_at(d, ".env") == RENV, p.stderr)
d = routes_box()
half = os.path.join(d, "half")
os.makedirs(half)
with open(os.path.join(half, "awk"), "w") as f:
    f.write('#!/bin/sh\n[ -z "${ENV_N:-}" ] || { echo half; exit 1; }\ncase "$*" in *"n="*"v="*) exit 1 ;; esac\nexec %s "$@"\n' % shutil.which("awk"))
os.chmod(os.path.join(half, "awk"), 0o755)
p, _ = routes_run(d, "off", path=half)
check("routes.sh: a failed write leaves .env as it was and no copy of it", p.returncode != 0 and read_at(d, ".env") == RENV
      and not [n for n in os.listdir(d) if n.startswith(".env.")], os.listdir(d))
os.makedirs(os.path.join(d, "osrm-data"), exist_ok=True)
import fcntl
with open(os.path.join(d, "osrm-data", ".lock"), "w") as held:
    fcntl.flock(held, fcntl.LOCK_EX)
    got = [routes_run(d, c)[0] for c in ("off", "on")]
check("routes.sh on/off wait for nobody: refused while another one works", all(
      g.returncode != 0 and "Another ./routes.sh" in g.stderr for g in got) and read_at(d, ".env") == RENV, [g.stderr for g in got])
p, log = routes_run(d, "list", GEOFABRIK_URL="http://mirror.example")
check("routes.sh: a mirror without https is refused", p.returncode != 0 and "https://" in p.stderr and "curl" not in log, p.stderr)
with open(os.path.join(d, "routes.sh"), "r+") as f:      # whether THIS computer has room is not the question
    body = f.read()
    f.seek(0)
    f.write(body.replace("\nfits() {", "\nfits() { return 0; }\nreal_fits() {", 1))
p, log = routes_run(d, "build", "--only", "europe/monaco")
check("routes.sh: an answer that is no checksum is named as such", p.returncode != 0
      and "did not send a checksum" in p.stderr, p.stdout[-300:] + p.stderr)

# ── T2492: Caddyfile, the patch build, entrypoint.sh ─────────────────────────
caddyfile = read("Caddyfile")
sites = dict(re.findall(r"^(\S*\{\$EDABLO_DOMAIN\}) \{\n(.*?)^\}", caddyfile, re.S | re.M))
check("Caddyfile: /mcp only on the main address, not on the companies' addresses",
      "import mcp" in sites.get("{$EDABLO_DOMAIN}", "") and "import mcp" not in sites.get("*.{$EDABLO_DOMAIN}", "import mcp")
      and "mcp:8090" not in re.search(r"^\(edablo\) \{\n(.*?)^\}", caddyfile, re.S | re.M).group(1))
check("Caddyfile: the secrets of /mcp/<secret> and /api/webhooks/<secret> are cut from the log",
      'request>uri regexp "(/mcp|/api/webhooks)/[^/?]+" "${1}/[hidden]"' in caddyfile)
check("Caddyfile: form-action and Permissions-Policy, camera and position stay usable; frame-src keeps blob: for printing",
      "form-action 'self'" in caddyfile and "camera=(self), geolocation=(self)" in caddyfile and "frame-src 'self' blob:" in caddyfile)
# T2518: without the type a browser may show the page as raw text (with nosniff it does), and the
# CSP refuses an inline script, so the way back must be a plain refresh. Both kinds of address import (edablo).
reconnect = re.search(r"^\thandle_errors 502 503 504 \{\n(.*?)^\t\}", re.search(
    r"^\(edablo\) \{\n(.*?)^\}", caddyfile, re.S | re.M).group(1), re.S | re.M)
reconnect = reconnect.group(1) if reconnect else ""
check("Caddyfile: the Reconnecting page has a type, is not stored, comes back by itself and has no script",
      'header @page Content-Type "text/html; charset=utf-8"' in reconnect
      and 'header @page Cache-Control "no-store"' in reconnect and "respond @page `<!DOCTYPE html>" in reconnect
      and '<meta http-equiv="refresh" content="3">' in reconnect and "Reconnecting" in reconnect
      and "<script" not in reconnect, reconnect[:300])
check("Caddyfile: programs (/api, /mcp) get the bare status, not the page",
      "@page not path /api/* /mcp /mcp/*" in reconnect)
check("Caddyfile: the page is there on the main address and on the companies' addresses",
      len(sites) == 2 and all("import edablo" in b for b in sites.values()))
check("the https profile does not start without a domain", '[ -z "$$EDABLO_DOMAIN" ]' in service("caddy")
      and "EDABLO_DOMAIN:-localhost" not in compose)
check("baserow-patch checks SHA-256 and pins its base", "md5sum" not in read("baserow-patch/Dockerfile")
      and re.search(r"^FROM alpine:\d+\.\d+\.\d+ ", read("baserow-patch/Dockerfile"), re.M) is not None)

# `docker compose stop` sends TERM to entrypoint.sh: a running scan must get it, at once.
import signal
import time
work = tempfile.mkdtemp(dir=box)
stub = os.path.join(work, "bin")
os.makedirs(stub)
with open(os.path.join(stub, "python3"), "w") as f:
    f.write('#!/bin/sh\n[ "$1" = - ] && exit 0\necho "$*" >> "$WORK/started"\n'
            'trap \'echo got-term >> "$WORK/started"; exit 143\' TERM\nsleep 20 & wait\n')
os.chmod(os.path.join(stub, "python3"), 0o755)
with open(os.path.join(work, "entry.sh"), "w") as f:
    f.write(read("entrypoint.sh").replace("cd /app || exit 1", 'cd "$WORK" || exit 1'))
proc = subprocess.Popen(["bash", os.path.join(work, "entry.sh"), "jobs"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                        text=True, start_new_session=True,
                        env=dict(os.environ, WORK=work, PATH=stub + os.pathsep + os.environ["PATH"]))
started = os.path.join(work, "started")
for _ in range(100):
    if os.path.exists(started):
        break
    time.sleep(0.05)
t0 = time.time()
proc.send_signal(signal.SIGTERM)
try:
    out, _ = proc.communicate(timeout=10)
except subprocess.TimeoutExpired:
    out = "still running after 10 s"
took = time.time() - t0
try:
    os.killpg(proc.pid, signal.SIGKILL)
except ProcessLookupError:
    pass
seen = open(started).read() if os.path.exists(started) else ""
check("entrypoint.sh: a stop reaches the running scan and ends the container at once",
      "automation_alert_scan" in seen and "got-term" in seen and took < 5 and seen.count("scripts/") == 1, f"{took:.1f}s {seen} {out}")

for s in ("backup.sh", "restore.sh"):
    r = subprocess.run(["sh", "-n", os.path.join(SH, s)], capture_output=True, text=True)
    check(f"{s} parses", r.returncode == 0, r.stderr)
r = subprocess.run(["bash", "-n", os.path.join(SH, "routes.sh")], capture_output=True, text=True)
check("routes.sh parses", r.returncode == 0, r.stderr)

# T2554: after the one-command install there is no folder "selfhosted": the README lies in
# the installation folder, so every message that names it says where it really is.
with open(os.path.join(ROOT, "site", "install.sh"), encoding="utf-8") as f:
    printed = [l.strip() for l in f if "README.md, " in l or "README.md section" in l]
printed = [l for l in printed if not l.startswith("#")]
check("install.sh: the messages name the README in the installation folder",
      len(printed) == 3 and all("$DIR/README.md" in l for l in printed), "\n      ".join(printed))

# T2658, measured on the public 1.2.0: a nightly line made without sudo by a user outside the group
# docker never ran, and the update does not repair it. Both texts name the two commands.
with open(os.path.join(SH, "README.md"), encoding="utf-8") as f:
    steps = f.read().split("\n## 6. Update\n")[1].split("\n## 7. ")[0]
with open(os.path.join(ROOT, "CHANGELOG.md"), encoding="utf-8") as f:
    entry = f.read().split("\n## [1.2.0]")[1].split("\n## [")[0]
again = re.compile(r"^ +cd ~/edablo\n +\./backup\.sh --nightly 03:00$", re.M)
check("update from 1.1.0: README and CHANGELOG say how to switch the nightly backup on again",
      again.search(steps) and again.search(entry), "")
check("update from 1.1.0: step 2 of the README names sudo ./backup.sh",
      "`sudo ./backup.sh`" in steps.split("\n3. ")[0], steps[:600])

# ── T2694: what a backup's .env may decide, and what is data only ────────────
def with_env(text):
    """A copy of the good backup whose .env is `text`, checksums and all."""
    d = tempfile.mkdtemp(dir=box)
    for n in os.listdir(ok_dir):
        shutil.copy(os.path.join(ok_dir, n), d)
    with open(os.path.join(d, "env"), "w") as f:
        f.write(text)
    subprocess.run(["sh", "-c", "sha256sum db.dump baserow_data.tar.gz panel_data.tar.gz env > SHA256SUMS"],
                   cwd=d, check=True)
    return d


mine = ENV0 + "POSTGRES_IMAGE=postgres:17.12\nCOMPOSE_PROJECT_NAME=here\nSMTP_HOST=old.example\n"
theirs = ("PG_PASS=new-pass\nEDABLO_IMAGE=edablo\nPOSTGRES_IMAGE=other/pg:1\n"
          "export BASEROW_IMAGE = other/baserow:1\nCADDY_IMAGE: x\n")
keep = install("keep")
with open(os.path.join(keep, ".env"), "w") as f:
    f.write(mine)
p, log = run(keep, ["./restore.sh", "--yes", with_env(theirs)])
check("restore.sh: a line that is not NAME=value stops it before Docker is asked",
      p.returncode != 0 and "Line 5 " in p.stdout and log == "" and read_at(keep, ".env") == mine, p.stdout + p.stderr)
theirs = theirs.replace("CADDY_IMAGE: x\n", 'COMPOSE_FILE="docker-compose.yml:extra.yml"\nDOCKER_HOST=tcp://x:1\n'
                        "COMPOSE_PROFILES=pdf\nSMTP_HOST='new.example'  # their mail\n")
p, log = run(keep, ["./restore.sh", "--yes", with_env(theirs)])
got = read_at(keep, ".env").splitlines()
check("restore.sh: images and Compose's own settings stay this installation's",
      p.returncode == 0 and "POSTGRES_IMAGE=postgres:17.12" in got and "COMPOSE_PROJECT_NAME=here" in got
      and not [l for l in got if "other/" in l or "COMPOSE_FILE" in l or "DOCKER_HOST" in l],
      p.stdout + p.stderr + str(got))
check("restore.sh: the other settings come from the backup",
      "PG_PASS=new-pass" in got and "COMPOSE_PROFILES=pdf" in got and "SMTP_HOST='new.example'  # their mail" in got, got)
for text, what in (('A="x" COMPOSE_FILE=y\n', "a second setting after a quoted value"),
                   ("A='x\nCOMPOSE_FILE=y'\n", "a value over two lines"),
                   ("A='x\\'\n", "an escaped closing quote")):
    p, log = run(keep, ["./restore.sh", "--yes", with_env("PG_PASS=p\n" + text)])
    check(f"restore.sh: {what} is refused", p.returncode != 0 and "is not one NAME=value" in p.stdout and log == "",
          p.stdout + p.stderr)
fresh = install("fresh-server")
os.remove(os.path.join(fresh, ".env"))
odd = with_env("PG_PASS=p\nEDABLO_IMAGE=edablo\nPOSTGRES_IMAGE=other/pg:1\nCOMPOSE_FILE=extra.yml\n")
p, log = run(fresh, ["./restore.sh", odd], stdin="restore\nno\n")
check("restore.sh on a new server: other images are shown and asked about before anything runs",
      p.returncode != 0 and "POSTGRES_IMAGE=other/pg:1" in p.stdout and log == ""
      and not os.path.exists(os.path.join(fresh, ".env")), p.stdout + p.stderr + log)
p, log = run(fresh, ["./restore.sh", "--yes", odd])
check("restore.sh on a new server: Compose's own settings are not taken from the backup",
      p.returncode == 0 and "COMPOSE_FILE" not in read_at(fresh, ".env")
      and "POSTGRES_IMAGE=other/pg:1" in read_at(fresh, ".env"), p.stdout + p.stderr)

# The map server's size header is a number or nothing.
size = re.search(r"^size_of\(\) \{.*?^\}$", read("routes.sh"), re.S | re.M).group(0)
ran = os.path.join(box, "ran")
for header, want in ((f"x[$(touch {ran})]", None), ("1+1", None), ("2500000", "3"), ("008000000", "9")):
    r = subprocess.run(["bash", "-c", 'die() { exit 1; }; url_of() { :; }; MIRROR=m\n'
                        'fetch() { printf "Content-Length: %s\\n" "$HEAD"; }\n' + size + "\nsize_of x"],
                       env=dict(os.environ, HEAD=header), capture_output=True, text=True)
    check(f"routes.sh: size header {header[:12]!r}",
          (r.returncode != 0 if want is None else r.returncode == 0 and r.stdout == want) and not os.path.exists(ran),
          f"{r.returncode} {r.stdout} {r.stderr}")

# recovery.sh: what the panel's tables hold is read as its role and never worked out as code.
rec = read("recovery.sh")
helpers = "\n".join(l for l in rec.splitlines() if re.match(r"(panel_sql|digits)\(\)", l))
r = subprocess.run(["bash", "-c", helpers + f"\ndb=$(digits 'a[$(touch {ran})]5'); printf %s $(( 2 * db ))"],
                   capture_output=True, text=True)
check("recovery.sh: a number from the database keeps its digits only", not os.path.exists(ran) and r.returncode == 0,
      r.stdout + r.stderr)
check("recovery.sh: the panel's tables are never read or changed as the superuser",
      not re.search(r'(?<![_\w])sql "[^"]*\bpanel\.', rec) and "-U edablo_panel" in helpers
      and "db=$(digits" in rec)
check("db-setup.sh and the recovery worker look for tables in public only",
      "ALTER ROLE CURRENT_USER SET search_path = public;" in read("db-setup.sh")
      and "export PGOPTIONS='-c search_path=pg_catalog,public'" in read("db-setup.sh")
      and 'PGOPTIONS="$PATH_OPT" psql' in read("recovery-worker.sh"))

# ── 6. update.sh: one command, with a backup first (T2707) ──────────────────
IMG = "ghcr.io/edablo/edablo"
CHANGES = ("# Changelog\n\n## [Unreleased]\n- not yet\n\n## [1.4.0]\n- four\n\n## [1.3.5]\n- three and a half\n\n"
           "## [1.3.0]\n- installed already\n")
updbin = os.path.join(box, "updbin")          # plenty of room, whatever this machine has
os.makedirs(updbin)
with open(os.path.join(updbin, "df"), "w") as f:
    f.write('#!/bin/sh\necho head\necho "disk 0 0 ${FREE_KB:-99999999} 0% /"\n')
os.chmod(os.path.join(updbin, "df"), 0o755)


def upd(name, env_version="stable", image=IMG):
    """An installation of 1.3.0, and the images 1.3.0 and 1.4.0 behind the fake docker."""
    d = tempfile.mkdtemp(dir=box, prefix=name + "-")
    state = tempfile.mkdtemp(dir=box, prefix="images-")
    shipped = {n: read(n).encode() for n in ("backup.sh", "env-read.sh", "verify.sh")}
    old = {**shipped, "docker-compose.yml": b"old compose\n", "Caddyfile": b"old caddy\n"}
    new = {**shipped, "docker-compose.yml": b"new compose\n", "Caddyfile": b"new caddy\n",
           "update.sh": read("update.sh").encode(), "added.txt": b"new file\n"}
    for sha, version, files in (("sha-old", "1.3.0", old), ("sha-new", "1.4.0", new)):
        put(os.path.join(state, sha), {"VERSION": (version + "\n").encode(), "CHANGELOG.md": CHANGES.encode()})
        put(os.path.join(state, sha, "selfhosted"), files)
    put(d, {**old, "update.sh": read("update.sh").encode(),
            ".env": f"PG_PASS=x\nEDABLO_IMAGE={image}\nEDABLO_VERSION={env_version}\n".encode()})
    with open(os.path.join(state, "running"), "w") as f:
        f.write("sha-old\n")
    with open(os.path.join(state, "running-as"), "w") as f:
        f.write(f"{image}:{env_version}\n")
    tag = os.path.join(state, "tag." + re.sub(r"[/:@]", "_", f"{image}:{env_version}"))
    with open(tag, "w") as f:
        f.write("sha-old\n")
    extra = {"UPD": state, "IMG": image, "LATEST": "1.4.0", "EDABLO_UPDATE_WAIT": "0",
             "PATH": os.pathsep.join((updbin, fake_dir, os.environ["PATH"]))}
    return d, extra, lambda: (open(os.path.join(state, "running")).read().strip(), open(tag).read().strip())


def update(d, extra, *args, **more):
    log = os.path.join(d, "docker.log")
    open(log, "w").close()
    env = {**os.environ, "LOG": log, "FAIL": "", "REPO": ROOT, "PLAIN_TAR": PLAIN_TAR, **extra, **more}
    p = subprocess.run(["sh", "./update.sh", *args], cwd=d, env=env, capture_output=True, text=True,
                       stdin=subprocess.DEVNULL)
    return p, read_at(d, "docker.log")


def files_of(d):
    return {k: v for k, v in tree(d).items() if k != "docker.log"}


def backups(d):
    b = os.path.join(d, "backups")
    return [n for n in os.listdir(b) if re.fullmatch(r"\d{8}-\d{6}", n)] if os.path.isdir(b) else []


d, extra, state = upd("normal")
p, log = update(d, extra, "--yes")
made = backups(d)
check("update.sh --yes: the new version runs, with a backup made before it",
      p.returncode == 0 and state() == ("sha-new", "sha-new") and len(made) == 1 and "edablo 1.4.0 is running" in p.stdout
      and f"backups/{made[0]}" in p.stdout and log.index("pg_dump") < log.index("compose up -d\n"), p.stdout + p.stderr)
check("... the CHANGELOG lines between the two versions, no others", "- four" in p.stdout and "- three and a half" in p.stdout
      and "installed already" not in p.stdout and "not yet" not in p.stdout, p.stdout)
check("... the signature is checked before anything out of the new image runs",
      0 <= log.find("verify-attestation") < log.find("sha-new /app/VERSION"), log)
check("... the files are the new ones, .env is as before", read_at(d, "docker-compose.yml") == "new compose\n"
      and read_at(d, "added.txt") == "new file\n" and read_at(d, ".env").endswith("EDABLO_VERSION=stable\n")
      and "before-update" not in " ".join(os.listdir(d)), str(os.listdir(d)))
p, log = update(d, extra, "--yes")
check("update.sh again: already newest, nothing downloaded, backed up or changed",
      p.returncode == 0 and "1.4.0 is the newest" in p.stdout and "pull" not in log and "pg_dump" not in log
      and len(backups(d)) == 1, p.stdout + p.stderr)
d, extra, state = upd("samestable")
before = files_of(d)
p, log = update(d, extra, "--yes", LATEST="", PULLS="sha-old")
check("update.sh, registry list not answering and stable unchanged: nothing changed",
      p.returncode == 0 and "newest version" in p.stdout and files_of(d) == before, p.stdout + p.stderr)

d, extra, state = upd("checkonly")
before = files_of(d)
p, log = update(d, extra, "--check")
p2, _ = update(d, extra, "--check", LATEST="1.3.0")
check("update.sh --check: only tells", p.returncode == p2.returncode == 0 and "1.4.0 is available" in p.stdout
      and "1.3.0 is the newest" in p2.stdout and "pull" not in log and files_of(d) == before, p.stdout + p2.stdout)

for fail, words in (("pg_dump", "the backup failed"), ("signature", "signature was not confirmed"),
                    ("pull", "the download failed"), ("config", "does not accept this .env"),
                    ("others", "the download of the other services failed")):
    d, extra, state = upd("fail-" + fail)
    before = {k: v for k, v in files_of(d).items() if not k.startswith("backups")}
    p, log = update(d, extra, "--yes", FAIL=fail)
    after = {k: v for k, v in files_of(d).items() if not k.startswith("backups")}
    check(f"update.sh, {fail} fails: the old version runs and owns its name, the files are as before",
          p.returncode != 0 and words in p.stdout + p.stderr and "Nothing changed" in p.stdout
          and state() == ("sha-old", "sha-old") and after == before and "compose up -d\n" not in log,
          p.stdout + p.stderr + str(state()) + str(sorted(set(after) ^ set(before))))

d, extra, state = upd("fail-start")
p, log = update(d, extra, "--yes", FAIL="start")
check("update.sh, the new version does not answer: exit non-zero, the commands to go back, no restore by itself",
      p.returncode != 0 and "THE UPDATE DID NOT FINISH" in p.stdout and "EDABLO_VERSION=%s\\n' '1.3.0' >> .env" in p.stdout
      and f"./restore.sh backups/{backups(d)[0]}" in p.stdout and "cp -a backups/update-" in p.stdout
      and state()[0] == "sha-new" and "ALTER DATABASE" not in log, p.stdout + p.stderr)
kept = [n for n in os.listdir(os.path.join(d, "backups")) if n.endswith("-files")]
check("... and the earlier files are kept for that", kept and read_at(d, f"backups/{kept[0]}/docker-compose.yml") == "old compose\n")

check("... no option that Compose 2.20 does not know (T2713)", "--policy" not in log and "pull postgres:17.12" in log, log)

# T2713: another moving name may have no number in its registry: the old image keeps a name of its own.
for name, image, moving in (("edge", IMG, "edge"), ("mirror", "registry.example.com/copy/edablo", "stable")):
    d, extra, state = upd("way-" + name, moving, image)
    earlier = os.path.join(extra["UPD"], "tag." + re.sub(r"[/:@]", "_", f"{image}:1.2.0-before-update"))
    put(extra["UPD"], {os.path.basename(earlier): b"sha-older\n"})
    p, log = update(d, extra, "--yes", FAIL="start")
    own = os.path.join(extra["UPD"], "tag." + re.sub(r"[/:@]", "_", f"{image}:1.3.0-before-update"))
    check(f"update.sh, {name}: the way back names an image that is on this server, and downloads nothing",
          p.returncode != 0 and "EDABLO_VERSION=%s\\n' '1.3.0-before-update' >> .env" in p.stdout
          and "compose pull\n" not in p.stdout and os.path.exists(own) and open(own).read() == "sha-old\n", p.stdout + p.stderr)
    check("... the name of the update before it is gone", not os.path.exists(earlier))

# T2713: /tmp is full while .env is copied: what is cut there never comes back as .env.
d, extra, state = upd("cut", "1.3.0")
before = read_at(d, ".env")
cutbin = tempfile.mkdtemp(dir=box)
put(cutbin, {"cp": b'#!/bin/sh\n[ "$1" != .env ] || { head -c 5 .env > "$2"; echo "No space left on device" >&2; exit 1; }\nexec /bin/cp "$@"\n'})
os.chmod(os.path.join(cutbin, "cp"), 0o755)
p, log = update(d, extra, "--yes", "1.4.0", PATH=cutbin + os.pathsep + extra["PATH"])
check("update.sh, .env cannot be copied: it stays whole and the old version runs", p.returncode != 0
      and "No space left" in p.stderr and "Nothing changed" in p.stdout and read_at(d, ".env") == before
      and state()[0] == "sha-old", p.stdout + p.stderr)

d, extra, state = upd("changed")
put(d, {"Caddyfile": b"my own caddy\n"})
p, log = update(d, extra, "--yes")
copies = [n for n in os.listdir(d) if n.startswith("Caddyfile.before-update-")]
check("update.sh: a changed Caddyfile is kept beside the new one, and it says so", p.returncode == 0 and len(copies) == 1
      and read_at(d, copies[0]) == "my own caddy\n" and read_at(d, "Caddyfile") == "new caddy\n" and copies[0] in p.stdout
      and "docker-compose.yml.before" not in " ".join(os.listdir(d)), p.stdout + p.stderr + str(copies))

d, extra, state = upd("pinned", "1.3.0")
before = files_of(d)
p, log = update(d, extra, "--yes")
check("update.sh --yes with a fixed number in .env: says so and changes nothing", p.returncode != 0
      and "fixed at 1.3.0" in p.stdout and "./update.sh --yes 1.4.0" in p.stderr and files_of(d) == before, p.stdout + p.stderr)
p, log = update(d, extra, "--yes", "1.2.0")
check("update.sh to an older number: refused", p.returncode != 0 and "older than" in p.stderr and files_of(d) == before, p.stderr)
p, log = update(d, extra, "--yes", "1.4.0")
check("update.sh 1.4.0: writes that one line into .env and starts it", p.returncode == 0
      and read_at(d, ".env") == f"PG_PASS=x\nEDABLO_IMAGE={IMG}\nEDABLO_VERSION=1.4.0\n" and "1.4.0 is running" in p.stdout,
      p.stdout + p.stderr + read_at(d, ".env"))

# T719: the beta channel and the way back. A beta and the finished version carry one number.
# Which beta an image is stands in its label; the file VERSION names the finished version.
def ids(extra, sha, label="1.4.0"):
    p = os.path.join(extra["UPD"], sha)
    shutil.copytree(os.path.join(extra["UPD"], "sha-new"), p, dirs_exist_ok=True)
    put(p, {"LABEL": (label + "\n").encode()})
    return sha


d, extra, state = upd("beta")
put(extra["UPD"], {"sha-new/LABEL": b"1.4.0-beta.1\n"})
p, log = update(d, extra, "--yes", "beta", LATEST="1.3.0")
check("update.sh beta: the beta runs, although no newer finished version exists, and .env follows it", p.returncode == 0
      and state()[0] == "sha-new" and read_at(d, ".env").endswith("EDABLO_VERSION=beta\n") and "verify-attestation" in log
      and len(backups(d)) == 1, p.stdout + p.stderr)
time.sleep(1.1)       # a backup's folder is named by the second
p, log = update(d, extra, "--yes", LATEST="1.3.0", PULLS=ids(extra, "sha-beta2", "1.4.0-beta.2"))
check("... the next beta of the same number is taken", p.returncode == 0 and state()[0] == "sha-beta2"
      and "Installed: 1.4.0-beta.1    New: 1.4.0-beta.2" in p.stdout, p.stdout + p.stderr)
time.sleep(1.1)
p, log = update(d, extra, "--yes", "1.4.0-beta.3", LATEST="1.3.0", PULLS=ids(extra, "sha-beta3", "1.4.0-beta.3"))
check("... the next beta by its number, from the channel beta", p.returncode == 0 and state()[0] == "sha-beta3"
      and read_at(d, ".env").endswith("EDABLO_VERSION=1.4.0-beta.3\n"), p.stdout + p.stderr)
p, log = update(d, extra, "--yes", "1.4.0-beta.2", LATEST="1.3.0", PULLS="sha-beta2")
check("... an earlier beta by its number: refused before the download", p.returncode != 0 and "is older than" in p.stderr
      and " pull " not in log and state()[0] == "sha-beta3", p.stdout + p.stderr)
time.sleep(1.1)
p, log = update(d, extra, "--yes", "beta", LATEST="1.3.0", PULLS=ids(extra, "sha-beta2", "1.4.0-beta.4"))
check("... and to the channel again", p.returncode == 0 and state()[0] == "sha-beta2", p.stdout + p.stderr)
p, log = update(d, extra, "--check", LATEST="1.3.0")
check("--check on a beta: names it, and no finished version is newer", p.returncode == 0
      and "runs edablo 1.4.0-beta.4; no finished version is newer" in p.stdout, p.stdout + p.stderr)
p, log = update(d, extra, "--check", LATEST="1.4.0")
check("--check on a beta when the finished version of its number is out: says how to get it", p.returncode == 0
      and "edablo 1.4.0 is available; this installation runs 1.4.0-beta.4. To update: ./update.sh stable" in p.stdout,
      p.stdout + p.stderr)
p, log = update(d, extra, "--yes", LATEST="1.3.0", PULLS="sha-beta2")
check("... the same beta once more: nothing to do", p.returncode == 0 and "newest version" in p.stdout, p.stdout + p.stderr)
p, log = update(d, extra, "--yes", "stable", PULLS="sha-old", LATEST="1.3.0")
check("... back to stable while stable is older: refused, the beta runs on", p.returncode != 0 and "older than" in p.stderr
      and state()[0] == "sha-beta2" and read_at(d, ".env").endswith("EDABLO_VERSION=beta\n"), p.stdout + p.stderr)
time.sleep(1.1)       # a backup's folder is named by the second
p, log = update(d, extra, "--yes", "stable", PULLS=ids(extra, "sha-final"))
check("... to the finished version of the same number", p.returncode == 0 and state()[0] == "sha-final"
      and read_at(d, ".env").endswith("EDABLO_VERSION=stable\n"), p.stdout + p.stderr)
for want in ("beta", "1.4.0-beta.9"):
    p, log = update(d, extra, "--yes", want, PULLS=ids(extra, "sha-beta9", "1.4.0-beta.9"))
    check(f"... from the finished version to its own beta ({want}): refused", p.returncode != 0 and "older than" in p.stderr
          and state()[0] == "sha-final" and read_at(d, ".env").endswith("EDABLO_VERSION=stable\n"), p.stdout + p.stderr)
d, extra, state = upd("edited", "beta")
put(d, {".env": f"PG_PASS=x\nEDABLO_IMAGE={IMG}\nEDABLO_VERSION=stable\n".encode()})
put(extra["UPD"], {"sha-old/VERSION": b"1.4.0\n"})
p, log = update(d, extra, "--check")
check("update.sh --check, .env names another channel than the one that runs: says so", p.returncode == 0
      and "The panel runs" in p.stdout and "edablo:beta" in p.stdout, p.stdout + p.stderr)
p, log = update(d, extra, "--yes")
check("update.sh follows .env from beta to stable, also with the same number", p.returncode == 0 and state()[0] == "sha-new",
      p.stdout + p.stderr)
for a, b, want in (("2.0.0", "2.0.0-beta.1", True), ("2.0.0-beta.1", "2.0.0", False), ("2.0.0-beta.2", "2.0.0-beta.1", True),
                   ("2.0.0-beta.10", "2.0.0-beta.9", True), ("2.0.0-beta.1", "1.4.0", True), ("1.4.0", "2.0.0-beta.1", False),
                   ("1.4.0@sha256:aa", "1.4.0", False), ("1.10.0", "1.9.0", True)):
    r = subprocess.run(["sh", "-c", '. ./env-read.sh; newer "$1" "$2"', "x", a, b], cwd=SH)
    check(f"newer {a} {b}: {want}", (r.returncode == 0) == want)

d, extra, state = upd("local", "local", "edablo")
before = files_of(d)
p, log = update(d, extra, "--yes")
check("update.sh with an image built here: says what to do instead", p.returncode != 0 and "git pull" in p.stderr
      and "pull" not in log and files_of(d) == before, p.stderr)
d, extra, state = upd("full")
before = files_of(d)
p, log = update(d, extra, "--yes", FREE_KB="1000")
check("update.sh without room for it: stops before the download", p.returncode != 0 and "not enough free disk" in p.stderr
      and "pull" not in log and files_of(d) == before, p.stderr)
p, log = update(d, extra)
check("update.sh in a script without --yes: asks nothing, changes nothing", p.returncode != 0 and "--yes" in p.stderr
      and files_of(d) == before, p.stderr)
easy = tempfile.mkdtemp(dir=box)
put(easy, {"update.sh": read("update.sh").encode(), "docker-compose.yml": b"EDABLO_SECRETS_DIR: /x\n"})
p, log = update(easy, extra, "--yes")
check("update.sh beside the one-file installation: names its own way", p.returncode != 0 and "one-file" in p.stderr, p.stderr)
if shutil.which("flock"):
    d, extra, state = upd("busy")
    holder = subprocess.Popen(["flock", d, "sh", "-c", "echo; sleep 30"], stdout=subprocess.PIPE)
    holder.stdout.readline()
    p, log = update(d, extra, "--yes")
    holder.kill()
    check("update.sh while a backup or restore runs: stops", p.returncode != 0 and "is working in this folder" in p.stdout
          and "pull" not in log, p.stdout + p.stderr)
for answer, runs in (("n\n", "sha-old"), ("\n", "sha-new")):
    d, extra, state = upd("ask")
    code, screen, _ = on_terminal(d, ["./update.sh"], [("now? [Y/n]", answer)], **extra)
    check(f"update.sh asks once; {answer.strip() or 'Enter'}", state() == (runs, runs) and (code == 0) == (runs == "sha-new")
          and screen.count("[Y/n]") == 1, screen)

shutil.rmtree(box, ignore_errors=True)
# Repeated at the end: CI shows only the last lines of a failed test.
print("\n" + "\n".join("FAILED: " + f for f in fails) + f"\n{len(fails)} failed" if fails else "\nall passed")
sys.exit(1 if fails else 0)
