#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2642: Recovery as an option of a self-hosted installation (level "nightly").

No docker, no Postgres: the worker's answers are faked, the files are read as text.

  1. the level: off when unset or unknown, never read on our servers;
  2. the panel refuses to open a night, with a sentence, when the worker is silent, the
     disk or the memory is short, or the night is gone -- and opens it otherwise;
  3. sizes of the server's disk reach the installation's admin only;
  4. opening writes a request (a job row with the company's bases) and starts NOTHING;
  5. the compose file: the panel has no docker socket and no new mount; the service
     `recovery` is behind a profile, limited, on the internal network only;
  6. db-setup.sh: the role is made only when the level is on, is never a superuser,
     and cannot log in once the level is off;
  7. the scripts parse, and the image carries them.

  python3 backend/scripts/test_recovery_selfhosted.py
"""
import os
import re
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)

from backend import edablo_mode as M              # noqa: E402
from backend import recovery_selfhosted as rs     # noqa: E402

PASS = FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("  ok  " + name)
    else:
        FAIL += 1
        print("FAIL  " + name + ("\n      " + str(detail) if detail else ""))


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return fh.read()


GB = 1024 ** 3
_real_self_hosted = M.is_self_hosted


def installation(self_hosted, value):
    M.is_self_hosted = lambda: self_hosted
    if value is None:
        os.environ.pop(rs.ENV_VAR, None)
    else:
        os.environ[rs.ENV_VAR] = value


print("[1] the level")
for value, want in ((None, "off"), ("", "off"), ("off", "off"), ("nightly", "nightly"),
                    (" Nightly ", "nightly"), ("minute", "minute"), ("MINUTE", "minute"),
                    ("second", "off"), ("1", "off")):
    installation(True, value)
    check(f"self-hosted, EDABLO_RECOVERY={value!r} -> {want}", rs.level() == want, rs.level())
installation(False, "off")
check("our servers: the variable is not read (platform), Recovery stays on", rs.level() == "platform"
      and not rs.active())
try:
    rs.require_recovery()
    check("our servers: the gate lets every request through", True)
except Exception as e:
    check("our servers: the gate lets every request through", False, e)
installation(True, None)
try:
    rs.require_recovery()
    check("self-hosted, off: the gate answers 404", False)
except Exception as e:
    check("self-hosted, off: the gate answers 404", getattr(e, "status_code", 0) == 404, e)

print("[2] refusals before anything is written")
installation(True, "nightly")


def worker(**over):
    w = {"age": 5.0, "free": 50 * GB, "used": GB, "db": 2 * GB, "mem_avail": 4 * GB,
         "mem_limit": GB, "last_backup_at": None, "backup_error": "", "keep": 7, "at": "02:30",
         "h_from": None, "h_to": None, "h_bytes": 0, "h_error": "", "keep_days": 0, "cluster": 0,
         "h_to_age": None, "level": "nightly"}
    w.update(over)
    return w


POINTS = [{"id": "20261227_0230", "ts": 1.0, "bytes": 300 * 1024 ** 2, "db_bytes": 2 * GB},
          {"id": "20261226_0230", "ts": 0.5, "bytes": 290 * 1024 ** 2, "db_bytes": 2 * GB}]


def refusal(w, point="20261227_0230", points=POINTS):
    rs._read = lambda: (w, list(points))
    try:
        rs.check_can_open(point)
        return ""
    except ValueError as e:
        return str(e)


check("a healthy server opens the night", refusal(worker()) == "", refusal(worker()))
check("the worker never ran: said, with the command", "./recovery.sh nightly" in refusal(None))
check("the worker went silent: said", "not running" in refusal(worker(age=600)))
msg = refusal(worker(free=4 * GB))
check("disk: 2 x database + 1 GB must be free, and the sentence names both numbers",
      "5.0 GB" in msg and "4.0 GB" in msg and "disk" in msg, msg)
check("disk: exactly enough is enough", refusal(worker(free=5 * GB)) == "")
check("disk: the night's own size counts when the database has shrunk since",
      "disk" in refusal(worker(db=GB // 10, free=4 * GB)))
msg = refusal(worker(mem_avail=100 * 1024 ** 2))
check("memory: under 300 MB available is refused, in words", "memory" in msg and "300 MB" in msg, msg)
check("a night that is gone is refused", "no longer" in refusal(worker(), point="20200101_0000"))

rs._read = lambda: (worker(free=4 * GB), list(POINTS))
pts = rs.list_points()
check("the list carries the reason on every night that cannot be opened now",
      len(pts) == 2 and all("disk" in p["refused"] for p in pts) and pts[0]["label"] == "2026-12-27 02:30", pts)

print("[3] who sees the server's disk")
rs._read = lambda: (worker(backup_error="not enough free disk (about 1500 MB needed, 200 MB free)"), list(POINTS))
company, admin = rs.status(False), rs.status(True)
check("a company's owner gets the level and the warnings, no sizes",
      company["level"] == "nightly" and company["running"] and "free_bytes" not in company
      and "database_bytes" not in company and any("not made" in w for w in company["warnings"]), company)
check("the installation's admin gets the sizes too",
      admin["free_bytes"] == 50 * GB and admin["backups_bytes"] == GB and admin["open_needs_bytes"] == 5 * GB
      and admin["keep_nights"] == 7, admin)
rs._read = lambda: (worker(), [])
check("no night yet: said", any("no backup yet" in w for w in rs.status(False)["warnings"]))

print("[4] opening writes a request and starts nothing")
from backend import recovery_manager as rm        # noqa: E402

SQL = []


class Cur:
    def execute(self, q, args=None):
        SQL.append((" ".join(str(q).split()), args))
        self._one = (41,) if "RETURNING id" in str(q) else None

    def fetchone(self):
        return self._one

    def fetchall(self):
        return []

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Conn:
    def cursor(self):
        return Cur()

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


started = []
rm._conn = lambda: Conn()
rm._ensure_registry = lambda cur: None
rm._expire_dead_jobs = lambda cur: []
rm.tenant_app_ids = lambda t: [12, 13]
rm._tenant_born_at = lambda ids: None
rm._spawn_helper = lambda *a, **k: started.append(a)
from backend import tenant_manager as _tm         # noqa: E402
_tm.tenant_identity_table_id = lambda t: 7
rs._read = lambda: (worker(), list(POINTS))
out = rm.open_point("acme", "nightly", "20261227_0230", {"user": {"email": "o@example.com"}})
ins = [s for s in SQL if s[0].startswith("INSERT INTO panel.recovery_jobs")]
check("one job row, queued, with the company's bases and the table to leave out",
      len(ins) == 1 and "queued" in ins[0][1] and '"app_ids": "12,13"' in ins[0][1][-1]
      and '"exclude": 7' in ins[0][1][-1] and out["job_id"] == 41, ins)
check("the panel starts no helper, no unit, no container", started == [], started)
try:
    rm.open_point("acme", "pitr", "", {}, target_time="2026-12-27T10:00")
    check("point in time is refused at this level", False)
except ValueError:
    check("point in time is refused at this level", True)
rs._read = lambda: (worker(free=GB), list(POINTS))
n = len([s for s in SQL if s[0].startswith("INSERT")])
try:
    rm.open_point("acme", "nightly", "20261227_0230", {})
    check("a refused night writes no row", False)
except ValueError:
    check("a refused night writes no row", len([s for s in SQL if s[0].startswith("INSERT")]) == n)
from backend import recovery_pitr as rp           # noqa: E402
rp._pgbackrest_info = lambda: (_ for _ in ()).throw(AssertionError("docker asked"))
check("the point-in-time window is not asked of docker", rp.pitr_window() == {"available": False})
installation(False, None)
M.is_self_hosted = _real_self_hosted

print("[5] docker-compose.yml")
compose = read("selfhosted/docker-compose.yml")
check("no docker socket anywhere in the installation", "docker.sock" not in compose
      and "/var/run/docker" not in compose and "DOCKER_HOST" not in compose)
xpanel = re.search(r"^x-panel:.*?(?=^services:)", compose, re.S | re.M).group(0)
mounts = re.findall(r"^\s+- (\S+:\S+)$", re.search(r"  volumes:\n(.*?)(?=^  \w)", xpanel, re.S | re.M).group(1), re.M)
check("the panel's mounts are the four it had (data, cad, tmp, its own password)",
      mounts == ["panel_data:/data", "cad_data:/cad", "panel_tmp:/tmp", "db_secret:/run/edablo-db:ro"], mounts)
check("the panel is told the level, off by default", "EDABLO_RECOVERY: ${EDABLO_RECOVERY:-off}" in xpanel)
svc = re.search(r"^  recovery:\n(.*?)(?=^  # |^  \w)", compose, re.S | re.M)
block = svc.group(1) if svc else ""
check("the service recovery is behind its profile, so off starts nothing", "profiles: [recovery]" in block)
check("...on the internal network only, with no published port",
      "networks: [db]" in block and "ports:" not in block and re.search(r"^  db:.*\n    internal: true", compose, re.M))
check("...limited in memory (no swap), processes and processor share",
      "mem_limit: ${RECOVERY_MEMORY:-1g}" in block and "memswap_limit: ${RECOVERY_MEMORY:-1g}" in block
      and "pids_limit:" in block and "cpu_shares:" in block)
check("...hardened like the rest, and without the superuser's password",
      "<<: *hardened" in block and "PG_PASS" not in block and "privileged" not in block)
check("...with its own volume, the script read-only, and no data of the panel or of Baserow",
      "recovery_data:/recovery" in block and "./recovery-worker.sh:/recovery-worker.sh:ro" in block
      and "panel_data" not in block and "baserow_data" not in block and "postgres_data" not in block)

print("[6] db-setup.sh")
setup = read("selfhosted/db-setup.sh")
GATE = 'if [ "$recovery" = nightly ] || [ "$recovery" = minute ]; then'
check("the role is made only when the level is nightly or minute", setup.count(GATE) == 2
      and setup.rindex(GATE) < setup.index("CREATE ROLE edablo_recovery"))
check("never a superuser, and that is checked",
      "ALTER ROLE edablo_recovery WITH LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE" in setup
      and "RAISE EXCEPTION 'edablo_recovery has a server-wide right" in setup)
check("exactly two memberships: read everything, act as the panel",
      "GRANT pg_read_all_data, edablo_panel TO edablo_recovery" in setup
      and "REVOKE %s FROM edablo_recovery" in setup)
check("the panel gains nothing through it", "edablo_panel is a member of edablo_recovery" in setup)
check("switched off, the role cannot log in", "ALTER ROLE edablo_recovery WITH NOLOGIN" in setup)
check("the password never passes a command line or the log",
      "\\set pw `cat /secret/recovery-password`" in setup and "echo \"$rsecret" not in setup)

print("[7] the scripts and the image")
worker_sh = read("selfhosted/recovery-worker.sh")
for f, shell in (("recovery-worker.sh", "bash"), ("recovery.sh", "sh"), ("db-setup.sh", "sh")):
    r = subprocess.run([shell, "-n", os.path.join(ROOT, "selfhosted", f)], capture_output=True, text=True)
    check(f"{f} parses", r.returncode == 0, r.stderr)
check("the worker drops root before anything else", 'exec gosu postgres bash "$0" "$@"' in worker_sh)
check("the throwaway has no network", "listen_addresses=''" in worker_sh)
check("every part of a request is checked before it reaches SQL",
      "^snap_[a-z0-9_]+$" in worker_sh and "^[0-9]{8}_[0-9]{4}$" in worker_sh and "^[0-9]+(,[0-9]+)*$" in worker_sh)
check("the worker writes to the sandbox as the panel's role", "role=edablo_panel" in worker_sh)
check("a killed run is cleaned up at the next start", "was restarted while it opened this backup" in worker_sh)
ignore = read(".dockerignore")
check("the image carries both scripts", "!selfhosted/recovery-worker.sh\n" in ignore and "!selfhosted/recovery.sh\n" in ignore)
example = read("selfhosted/.env.example")
check(".env.example: off by default", re.search(r"^EDABLO_RECOVERY=off$", example, re.M) is not None)
check("the README says what it costs and that it is not the backup of the server",
      "### Recovery in the panel" in read("selfhosted/README.md") and "not the backup of the server" in read("selfhosted/README.md"))

print("[8] level minute")
import time as _time                              # noqa: E402
from datetime import datetime as _dt              # noqa: E402

installation(True, "minute")
NOW = _time.time()


def minute(**over):
    w = worker(level="minute", h_from=NOW - 86400, h_to=NOW - 5, h_to_age=5.0, h_bytes=3 * GB,
               keep_days=3, cluster=2 * GB)
    w.update(over)
    return w


check("minute is a level of its own, and Recovery is on", rs.level() == "minute" and rs.active() and rs.keeps_history())
rs._read = lambda: (minute(), list(POINTS))
win = rs.window()
check("the window: from the first base copy to now, with what opening needs",
      win["available"] and not win["stalled"] and abs(_dt.fromisoformat(win["earliest"]).timestamp() - (NOW - 86400)) < 1
      and abs(_dt.fromisoformat(win["latest"]).timestamp() - _time.time()) < 5
      and win["need_bytes"] == 5 * GB and win["enough_disk"] is True, win)
rs._read = lambda: (minute(free=4 * GB), list(POINTS))
check("the window says when the disk is too short to open a minute", rs.window()["enough_disk"] is False)
rs._read = lambda: (minute(h_from=None, h_to=None, h_to_age=None), list(POINTS))
win = rs.window()
check("no base copy yet: not available, said without a promise of minutes",
      win["available"] is False and win["pending"] and "first base copy" in win["reason"]
      and "few minutes" not in win["reason"], win)
rs._read = lambda: (minute(age=900), list(POINTS))
check("the worker is silent: said with the command", "not running" in rs.window().get("reason", ""))
rs._read = lambda: (minute(level="nightly"), list(POINTS))
check("the worker still runs the old level: said", "docker compose up -d" in rs.window().get("reason", ""))
stalled = minute(h_to=NOW - 7200, h_to_age=7200.0, h_error="the disk of the server is nearly full (800 MB free); free some space")
rs._read = lambda: (stalled, list(POINTS))
win = rs.window()
check("the record stands still: the window ends where the record ends, with the reason",
      win["available"] and win["stalled"] and abs(_dt.fromisoformat(win["latest"]).timestamp() - (NOW - 7200)) < 1
      and "stands still" in win["reason"] and "nearly full" in win["reason"]
      and "live database is not affected" in win["reason"], win)
st = rs.status(True)
check("... and the screen's status carries the same warning and the sizes",
      any("stands still" in w for w in st["warnings"]) and st["history_bytes"] == 3 * GB
      and st["history_to"] and st["keep_days"] == 3 and st["open_minute_needs_bytes"] == 5 * GB, st)
check("a company's owner sees the window and the warning, not the sizes",
      "history_from" in rs.status(False) and "history_bytes" not in rs.status(False))
rs._read = lambda: (minute(h_error="it is starting", h_to=None, h_from=NOW - 30), list(POINTS))
check("stands still with nothing to open: not available, with the reason",
      rs.window()["available"] is False and "stands still" in rs.window()["reason"])


def opened(when, w=None):
    rs._read = lambda: (w or minute(), list(POINTS))
    n0 = len([q for q in SQL if q[0].startswith("INSERT INTO panel.recovery_jobs")])
    try:
        out = rm.open_point("acme", "pitr", "", {"user": {"email": "o@example.com"}},
                            target_time=_dt.fromtimestamp(when).strftime("%Y-%m-%dT%H:%M:%S"))
    except ValueError as e:
        made = len([q for q in SQL if q[0].startswith("INSERT INTO panel.recovery_jobs")]) - n0
        return "REFUSED" + ("+ROW" if made else "") + ": " + str(e)
    return out


started.clear()
out = opened(NOW - 3600)
row = [q for q in SQL if q[0].startswith("INSERT INTO panel.recovery_jobs")][-1]
check("a minute inside the window: one queued row with the second, no folder of ours, nothing started",
      isinstance(out, dict) and row[1][2] == "pitr" and '"target": %d' % int(NOW - 3600) in row[1][-1]
      and '"app_ids": "12,13"' in row[1][-1] and row[1][-2] == "" and started == [], (out, row))
check("a minute before the window is refused, no row", str(opened(NOW - 3 * 86400)).startswith("REFUSED: "))
check("a minute in the future is refused, no row", str(opened(NOW + 3600)).startswith("REFUSED: "))
msg = str(opened(NOW - 600, stalled))
check("a minute after the record stood still is refused with the reason, no row",
      msg.startswith("REFUSED: ") and "stands still" in msg, msg)
check("... one before it is opened", isinstance(opened(NOW - 4 * 3600, stalled), dict))
msg = str(opened(NOW - 3600, minute(free=4 * GB)))
check("disk too short for a second copy: refused in words, no row", msg.startswith("REFUSED: ") and "disk" in msg, msg)
msg = str(opened(NOW - 3600, minute(mem_avail=100 * 1024 ** 2)))
check("memory too short: refused in words, no row", msg.startswith("REFUSED: ") and "memory" in msg, msg)
rs._read = lambda: (minute(), list(POINTS))
pl = rs.plan(_dt.fromtimestamp(NOW - 3600).astimezone())
check("the plan of a minute: covered, from this server", pl == {"available": True, "covered": True, "offsite": False, "estimate_sec": 0}, pl)
check("... not covered before the window", rs.plan(_dt.fromtimestamp(NOW - 9 * 86400).astimezone())["covered"] is False)
installation(True, "nightly")
msg = str(opened(NOW - 3600))
check("at level nightly a minute is refused with the command that switches it on",
      msg.startswith("REFUSED: ") and "./recovery.sh minute" in msg, msg)
installation(False, None)
M.is_self_hosted = _real_self_hosted

check("the record of changes uses no replication slot and no archive_mode",
      "pg_receivewal" in worker_sh and "--slot" not in worker_sh and " -S " not in worker_sh
      and "create-slot" not in worker_sh and "archive_mode=on" not in worker_sh)
pg_service = re.search(r"^  postgres:\n(.*?)(?=^  \S)", compose, re.S | re.M).group(1)
check("the recorder writes the stream as it comes (packing happens afterwards, at low priority)",
      re.search(r"pg_receivewal -D \"\$WAL\" --no-loop", worker_sh) is not None
      and "pg_receivewal -D \"$WAL\" --compress" not in worker_sh and 'nice -n 15 gzip -1 -f "$WAL/$line"' in worker_sh)
check("the worker waits until the throwaway has reached the second before it reads it",
      'kill -0 "$(head -1 "$pg/postmaster.pid")"' in worker_sh)
check("the database keeps a fixed 1 GB of its last changes at level minute, set and taken back without a restart",
      "ALTER SYSTEM SET wal_keep_size = '1024MB'" in setup and "ALTER SYSTEM RESET wal_keep_size" in setup
      and ":'kept' = '1024MB'" in setup and "pg_reload_conf()" in setup)
check("nothing is set or mounted on the live database for it",
      "archive" not in pg_service and "recovery" not in pg_service and "command:" not in pg_service
      and re.findall(r"^\s+- (\S+)$", pg_service, re.M) == ["postgres_data:/var/lib/postgresql/data"], pg_service)
check("the throwaway of a minute: no network, no standby, small",
      "hot_standby=off" in worker_sh and worker_sh.count("listen_addresses=''") == 2
      and "local all all trust" in worker_sh and worker_sh.count("shared_buffers=32MB") == 2)
check("the second of a request is digits only before it is used", "^[0-9]{9,11}$" in worker_sh)
check("the role may follow the changes only at level minute, and loses it otherwise",
      "ALTER ROLE edablo_recovery WITH REPLICATION;" in setup and "NOLOGIN NOREPLICATION" in setup
      and "REVOKE EXECUTE ON FUNCTION pg_switch_wal() FROM edablo_recovery" in setup
      and len(re.findall(r"^\s+hba_line remove$", setup, re.M)) == 2
      and len(re.findall(r"^\s+hba_line add$", setup, re.M)) == 1)
check("the line in pg_hba.conf names this role and nothing wider",
      "host replication edablo_recovery all scram-sha-256" in setup and "host replication all" not in setup)
rec_sh = read("selfhosted/recovery.sh")
check("./recovery.sh minute asks, and without a terminal refuses unless --yes",
      "Switch it on? [y/N]" in rec_sh and "[ -t 0 ]" in rec_sh and "--yes" in rec_sh
      and "NOT restarted" in rec_sh)

print("[9] image and files that do not fit")
check("./recovery.sh checks both before it writes anything, for both levels",
      "fits nightly NIGHTLY" in rec_sh and "fits minute MINUTE" in rec_sh
      and rec_sh.index("fits nightly NIGHTLY") < rec_sh.index("if switch_on nightly")
      and rec_sh.count("Nothing was changed.") >= 2)
check("... the names it looks for exist in the panel's module and in the folder's files",
      re.search(r"^NIGHTLY = ", read("backend/recovery_selfhosted.py"), re.M) is not None
      and re.search(r"^MINUTE = ", read("backend/recovery_selfhosted.py"), re.M) is not None
      and "receive" in worker_sh and "pg_dump" in worker_sh and "minute" in setup and "nightly" in setup
      and re.search(r"^  recovery:$", compose, re.M) is not None)
check("the panel's sentence for a silent service names the files too", "unpack the files of this version" in rs._NOT_RUNNING)
check("the README says both cases", "The image and the files of this folder travel separately" in read("selfhosted/README.md"))

print(f"\n{PASS} passed, {FAIL} failed")
sys.exit(1 if FAIL else 0)
