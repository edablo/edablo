#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_t2718_logs_lists.py -- alerts, log values, history entries and the key list.

Run: python3 backend/scripts/test_t2718_logs_lists.py
"""
import json
import os
import sqlite3
import sys
import tempfile

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from backend import audit                                # noqa: E402
from backend import router_automation_keys as AK         # noqa: E402
from backend import router_health as RH                  # noqa: E402
from backend import security_alerts as SA                # noqa: E402

FAILS = []


def check(name, cond, detail=""):
    print(f"  {'ok  ' if cond else 'FAIL'} {name} {'' if cond else detail}")
    if not cond:
        FAILS.append(name)


state = os.path.join(tempfile.mkdtemp(), "state.json")
SA._state_file = lambda: state
keys = []
alert = SA.alert
SA.alert = lambda kind, k, title, lines, **kw: keys.extend(k) or True
for tenant in ("a", "b"):
    for _ in range(SA.BURST_FAILS):
        SA.sign_in_failed(tenant, "", "8.8.8.8")
check("the address is throttled per tenant", {"ip:a:8.8.8.8", "ip:b:8.8.8.8"} <= set(keys), set(keys))

seen = []
SA.alert = lambda kind, keys, title, lines, **k: seen.extend(lines) or True
for _ in range(SA.BURST_FAILS):
    SA.sign_in_failed("t", "x\nforged line http://a.test " + "y" * 500, "9.9.9.9")
check("a typed name stays one short line in the message",
      seen and all("\n" not in l and "://a" not in l and len(l) < 250 for l in seen), seen[:2])

check("a log value holds no control characters", RH._plain("a\r\x1b[2Kb", 16) == "a  [2Kb")
entry = json.loads(audit._j({"name": "a\x00b", "l": ["\udc80"], "n": 1}))
check("a history entry is always storable", entry == {"name": "ab", "l": ["?"], "n": 1}, entry)


class Cur:
    def __init__(self, db):
        self.db = db

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, q, args=()):
        self.rows = self.db.execute(q.replace("%s", "?"), args).fetchall()

    def fetchall(self):
        return self.rows


class Conn:
    def __init__(self, db):
        self.db = db

    def cursor(self):
        return Cur(self.db)

    def close(self):
        pass


db = sqlite3.connect(":memory:")
db.execute("ATTACH ':memory:' AS panel")
db.execute("CREATE TABLE panel.automation_keys (id, tenant_id, token_prefix, label, created_by, created_at, "
           "revoked_at, last_used_at)")
db.execute("INSERT INTO panel.automation_keys VALUES (1, 't', 'k', 'old', 'a', NULL, NULL, NULL)")
for i in range(2, 80):
    db.execute("INSERT INTO panel.automation_keys VALUES (?, 't', 'k', 'gone', 'a', NULL, 'r', NULL)", (i,))
AK._require_owner_current = lambda c: None
AK._ensure_table = lambda: None
AK.pg_connect = lambda **k: Conn(db)
keys = AK.list_automation_keys(current={"tenant_id": "t"})["keys"]
check("a working key stays listed behind many newer revoked ones",
      any(k["id"] == 1 for k in keys) and len(keys) == 51, len(keys))

if FAILS:
    print(f"FAIL test_t2718_logs_lists: {len(FAILS)} failed")
    sys.exit(1)
print("PASS test_t2718_logs_lists")
