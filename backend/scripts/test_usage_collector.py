#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_usage_collector.py -- T723 S1/S5: the pure parts of the
# hourly usage measurement (traffic window, month-to-date, hour key). No database.
#   python3 backend/scripts/test_usage_collector.py
import gzip
import json
import os
import sys
import tempfile
from datetime import datetime
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from backend import usage_traffic as ut  # noqa: E402
from backend import usage_collector as uc  # noqa: E402

PASS = 0
FAIL = 0


def check(name, cond):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ok  {name}")
    else:
        FAIL += 1
        print(f"FAIL  {name}")


def entry(ts, host, size=100, read=10):
    return json.dumps({"ts": ts, "request": {"host": host, "remote_ip": "203.0.113.9",
                                             "uri": "/secret?x=1"},
                       "size": size, "bytes_read": read, "status": 200})


SUBS = {"northwind": "northwind", "dev": "sandbox"}
d = tempfile.mkdtemp()
with gzip.open(os.path.join(d, "access-2026-10-24T08-00-00.000-size.log.gz"), "wt") as fh:
    fh.write(entry(1000, "northwind.example.com") + "\n" + entry(1500, "dev.example.com:443") + "\n")
os.utime(os.path.join(d, "access-2026-10-24T08-00-00.000-size.log.gz"), (1600, 1600))
old = os.path.join(d, "access-2026-10-01T00-00-00.000-size.log.gz")
with gzip.open(old, "wt") as fh:
    fh.write(entry(10, "northwind.example.com") + "\n")
os.utime(old, (20, 20))
with open(os.path.join(d, "access.log"), "w") as fh:
    fh.write("\n".join([entry(2000, "northwind.example.com", 1000, 0), entry(2500, "www.example.com"),
                        entry(2600, "baserow.example.com"), entry(9999, "northwind.example.com"),
                        "{not json", entry(1999, "Northwind.Example.COM")]) + "\n")

print("\n-- log files --")
files = ut.log_files(d, 900)
check("rotated file older than the window is not even opened", old not in files)
check("current log is always read", os.path.join(d, "access.log") in files)
check("missing directory -> no files, no crash", ut.log_files(os.path.join(d, "nope"), 0) == [])

print("\n-- window --")
w = ut.count_window(files, 1000, 3000, SUBS)
check("northwind: 3 requests in [1000, 3000) incl. one across a rotation",
      w["northwind"]["requests"] == 3)
check("bytes = response + request", w["northwind"]["bytes"] == 110 + 1000 + 110)
check("dev host counts for sandbox (registry subdomain, port stripped)",
      w["sandbox"]["requests"] == 1)
check("non-tenant hosts dropped", set(w) - {"_skipped"} == {"northwind", "sandbox"})
check("half-open window: an entry AT `since` counts, one at `until` does not",
      ut.count_window(files, 9999, 10000, SUBS).get("northwind") == {"requests": 1, "bytes": 110}
      and "northwind" not in ut.count_window(files, 3000, 9999, SUBS))
check("malformed line counted, never raised", w.get("_skipped") == 1)
check("rerun of the same window gives the same answer", ut.count_window(files, 1000, 3000, SUBS) == w)
check("nothing about the client survives aggregation",
      "203.0.113.9" not in json.dumps(w) and "secret" not in json.dumps(w))

print("\n-- root domain comes from tenant_context (T2153) --")
import subprocess  # noqa: E402
_probe = ("import sys; sys.path.insert(0, %r); from backend import usage_traffic as ut; "
          "print(ut.tenant_for_host('northwind.example.org', {'northwind': 'northwind'}), "
          "ut.tenant_for_host('northwind.example.com', {'northwind': 'northwind'}))") % os.path.abspath(
              os.path.join(os.path.dirname(__file__), "..", ".."))
_env = dict(os.environ, PANEL_ROOT_DOMAIN="example.org")
_out = subprocess.run([sys.executable, "-c", _probe], env=_env, capture_output=True, text=True).stdout.split()
check("PANEL_ROOT_DOMAIN=example.org: its hosts resolve, example.com hosts do not", _out == ["northwind", "None"])

print("\n-- month to date --")
s1 = uc.advance_traffic({}, w, 3000, "2026-10")
check("first window starts the month", s1["mtd"]["northwind"]["requests"] == 3 and s1["traffic_until"] == 3000)
s2 = uc.advance_traffic(s1, {"northwind": {"requests": 2, "bytes": 5}}, 4000, "2026-10")
check("next window adds", s2["mtd"]["northwind"] == {"requests": 5, "bytes": 1225})
check("the input state is not mutated", s1["mtd"]["northwind"]["requests"] == 3)
s3 = uc.advance_traffic(s2, {"northwind": {"requests": 1, "bytes": 1}}, 5000, "2026-11")
check("a new month starts from zero", s3["mtd"] == {"northwind": {"requests": 1, "bytes": 1}})
check("_skipped is not a tenant", "_skipped" not in s1["mtd"])

print("\n-- hour key / sizes --")
now = datetime(2026, 10, 24, 13, 47, tzinfo=ZoneInfo("Europe/Warsaw"))
check("one key per tenant per hour", uc.hour_key("northwind", now) == "northwind · 2026-10-24 13:00")
from decimal import Decimal  # noqa: E402
check("Decimal sums become JSON numbers", uc._mb(Decimal("9997100000")) == 9997.1
      and isinstance(uc._mb(Decimal("1")), float))

print("\n-- notify reaches the webhook without a mail recipient (T723 fix) --")
from backend import mailer  # noqa: E402
_sent = []


class _Resp:
    status_code = 200
    text = '{"delivered": true}'


os.environ["N8N_WEBHOOK_HOSTS"] = "hooks.example.com"
uc.ALERT_URL = "https://hooks.example.com/webhook/usage"
_orig_post = mailer.requests.post
mailer.requests.post = lambda url, json=None, headers=None, timeout=None, allow_redirects=True: (_sent.append((url, json)) or _Resp())
try:
    ok = uc.notify("x")
finally:
    mailer.requests.post = _orig_post
check("the alert is POSTed although it names no recipient", ok and len(_sent) == 1 and _sent[0][1] == {"text": "x"})
check("a MAIL still refuses an empty recipient",
      mailer.deliver_payload({"text": "x"}, url=uc.ALERT_URL)[0] == mailer.PERMANENT)

print("\n-- file totals: once a day, row counts every run (T2149) --")
check("first run of the day computes", uc.carried_files_mb({"files_day": "2026-11-05", "files_mb": {"a": 1.5}}, "a", "2026-11-06") is None)
check("later runs that day carry", uc.carried_files_mb({"files_day": "2026-11-06", "files_mb": {"a": 1.5}}, "a", "2026-11-06") == 1.5)
check("a measured zero is carried, not recomputed", uc.carried_files_mb({"files_day": "d", "files_mb": {"a": 0.0}}, "a", "d") == 0.0)
check("a tenant new today computes", uc.carried_files_mb({"files_day": "d", "files_mb": {}}, "b", "d") is None)
check("no state yet computes", uc.carried_files_mb({}, "a", "d") is None)


class _Cur:
    def __init__(self):
        self.sql, self._r = [], []

    def execute(self, sql, args=()):
        self.sql.append(sql)
        low = sql.lower()
        if "from database_table where" in low:
            self._r = [(7,)]
        elif "to_regclass" in low:
            self._r = [(True,)]
        elif "count(*)" in low:
            self._r = [(40,)]
        elif "pg_total_relation_size" in low:
            self._r = [(2_000_000,)]
        elif "filefield" in low:
            self._r = [(7, 9)]
        elif "coalesce(sum(s)" in low:
            self._r = [(5_000_000,)]
        else:
            self._r = []

    def fetchall(self):
        return self._r

    def fetchone(self):
        return self._r[0] if self._r else None


_orig_hidden = uc.hidden_table_ids
uc.hidden_table_ids = lambda t: set()
try:
    cur = _Cur()
    carried = uc.measure_tables(cur, "a", [1], files_mb=3.5)
    joined = " ".join(cur.sql)
    check("a carried run keeps the value", carried["storage_files_mb"] == 3.5)
    check("a carried run never walks the file JSON", "jsonb_array_elements" not in joined)
    check("a carried run still counts rows exactly", carried["records_total"] == 40 and "count(*)" in joined)
    cur = _Cur()
    computed = uc.measure_tables(cur, "a", [1])
    check("a full run sums the files", computed["storage_files_mb"] == 5.0 and "jsonb_array_elements" in " ".join(cur.sql))
finally:
    uc.hidden_table_ids = _orig_hidden

print("\n-- unreadable access log (T2160, GlitchTip #291) --")
import logging  # noqa: E402


class _Stop(Exception):
    pass


class _Rec(logging.Handler):
    def __init__(self):
        super().__init__()
        self.levels = []

    def emit(self, record):
        if "access log unreadable" in record.getMessage():
            self.levels.append(record.levelno)


def _denied(*a, **k):
    raise PermissionError(13, "Permission denied", ut.LOG_DIR)


def _stop(*a, **k):
    raise _Stop()


_saved = (ut.log_files, uc.pg_connect, uc.tm._load_tenants, os.environ.get("INVOCATION_ID"))
_h = _Rec()
uc.log.addHandler(_h)
try:
    ut.log_files, uc.pg_connect, uc.tm._load_tenants = _denied, _stop, (lambda: {})
    for inv, want, label in ((None, logging.WARNING, "a hand run (no INVOCATION_ID) only warns"),
                             ("abc", logging.ERROR, "the timer unit (INVOCATION_ID set) still errors")):
        os.environ.pop("INVOCATION_ID", None)
        if inv:
            os.environ["INVOCATION_ID"] = inv
        _h.levels.clear()
        try:
            uc.run(dry=True, state_path=os.path.join(tempfile.mkdtemp(), "s.json"))
        except _Stop:
            pass
        check(label, _h.levels == [want])
finally:
    ut.log_files, uc.pg_connect, uc.tm._load_tenants = _saved[0], _saved[1], _saved[2]
    os.environ.pop("INVOCATION_ID", None)
    if _saved[3] is not None:
        os.environ["INVOCATION_ID"] = _saved[3]
    uc.log.removeHandler(_h)

print(f"\n{PASS} passed, {FAIL} failed")
sys.exit(1 if FAIL else 0)
