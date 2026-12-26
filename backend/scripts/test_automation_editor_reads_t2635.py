#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_automation_editor_reads_t2635.py -- T2635.
#
# The automation editor opened in 10 s: after one test run (or a publish) an automation's
# account owns a second integration, the one of the clone, and the panel went back to
# Baserow's list of ALL integrations, each with every table of the company. This test fails
# when opening an automation, making one, or saving an AI step asks for that list again.
# Pure: Baserow and the database are stubbed; the stub answers by what the SQL filters on.
#
#   python3 backend/scripts/test_automation_editor_reads_t2635.py
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from backend import pg as pgm  # noqa: E402
from backend import router_automations as ra  # noqa: E402

FAILS = []


def check(name, cond, info=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  {info}"))
    if not cond:
        FAILS.append(name)


BOT_UID = 900
# id, application, table, name, account. 500 / 600 = two companies; 501 = the clone a test run made.
ROWS = [
    (10, 500, "local", "Panel DB", 1), (41, 500, "local", "wf:7", BOT_UID), (42, 501, "local", "wf:7", BOT_UID),
    (55, 500, "ai", "edablo-ai", None), (56, 501, "ai", "edablo-ai", None),
    (60, 600, "local", "Panel DB", 1), (61, 600, "local", "wf:7", 901), (65, 600, "ai", "edablo-ai", None),
]
DB = {"down": False}
UPDATES = []


class Cur:
    rows = ()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, args=()):
        kind = "ai" if "integrations_aiintegration" in sql else "local"
        self.rows = []
        if sql.startswith("UPDATE"):
            UPDATES.append(args)
        elif "authorized_user_id = %s" in sql:          # by account alone: finds the clone too
            self.rows = [(r[0],) for r in ROWS if r[4] == args[0]]
        elif "i.application_id = %s" in sql:
            app, name = args[0], args[1]
            self.rows = [(r[0],) for r in ROWS if r[1] == app and r[2] == kind and name in (None, r[3])]

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return self.rows[0] if self.rows else None

    def close(self):
        pass


class Conn:
    def cursor(self):
        return Cur()

    def commit(self):
        pass

    def close(self):
        pass


def connect(*_a, **_k):
    if DB["down"]:
        raise pgm.PgError("down")
    return Conn()


LISTED, MADE = [], []


def br(path, method="GET", body=None, **_k):
    if path.endswith("/integrations/"):
        app = int(path.split("/")[3])
        if method == "GET":
            LISTED.append(path)
            return [{"id": r[0], "type": "ai" if r[2] == "ai" else "local_baserow", "name": r[3]}
                    for r in ROWS if r[1] == app]
        MADE.append((app, body))
        return {"id": 99}
    if path == "/api/workspaces/":
        return [{"id": 163, "generative_ai_models_enabled": {"anthropic": ["m1"]}},
                {"id": 164, "generative_ai_models_enabled": {}}]
    if path == "/api/applications/":
        return [{"id": 500, "type": "automation", "name": ra.AUTOMATION_APP_NAME, "workspace": {"id": 163}}]
    if path.startswith("/api/applications/"):
        return {"workspace": {"id": 163}}
    if path.endswith("/nodes/"):
        return []
    return {"id": 7}


CUR = {"tenant_id": "sandbox", "session": {"login": "o@x"}}
A = {"app_id": 500, "integration_id": 10, "workspace_id": 163}
B = {"app_id": 600, "integration_id": 60, "workspace_id": 164}
pgm.pg_connect = connect
ra._br_j = br
ra._require_workspace = lambda current: None
ra._assert_wf_in_tenant = lambda wf_id, app_id: {"id": wf_id, "name": "WF"}
ra._bid.ensure_automation_bot = lambda tenant, ws, wf_id, name: BOT_UID
keep_resolve = ra._resolve

# A. opening an automation that has been test-run
ra._resolve = lambda tid: dict(A)
got = ra.get_automation(7, current=CUR)
check("A the editor opens without Baserow's list of integrations", LISTED == [], LISTED)
check("A it names the automation's own integration, not the clone's", got["integrationId"] == 41, got["integrationId"])
check("A the AI models of this workspace", got["aiAvailable"] is True and got["aiModels"] == {"anthropic": ["m1"]}, got)

# B. another company gets its own answer
ra._resolve = lambda tid: dict(B)
other = ra.get_automation(7, current=CUR)
check("B another company: its own integration and its own models",
      (other["integrationId"], other["aiAvailable"], other["aiModels"]) == (61, False, {}), other)

# C. an AI step
LISTED.clear()
check("C the AI step finds its integration without the list, per company",
      [ra._aig._ai_integration(br, r) for r in (A, B)] == [55, 65] and not LISTED, LISTED)

# D. a new automation: none yet -> made once, handed to its account, still no list
MADE.clear()
UPDATES.clear()
iid = ra._wf_bot_integration(A, "sandbox", 8, "New")
check("D a new automation gets an integration without the list",
      iid == 99 and MADE == [(500, {"type": "local_baserow", "name": "wf:8"})] and not LISTED, (iid, MADE, LISTED))
check("D and it runs under the automation's own account", UPDATES == [(BOT_UID, 99, BOT_UID)], UPDATES)

# E. the first visit after a restart
ra._resolve = keep_resolve
ra._RESOLVE_CACHE.clear()
ra.tenant_app_id = lambda tid: 272
MADE.clear()
check("E the first visit finds the company's integration without the list",
      ra._resolve("sandbox")["integration_id"] == 10 and not LISTED and not MADE, (LISTED, MADE))

# F. database not readable: the old way still answers, and makes no second integration
DB["down"] = True
check("F database down -> the list, same answer",
      ra._aig.find(br, 500, "local_baserow", "wf:7") == 41 and ra._aig._ai_integration(br, A) == 55
      and len(LISTED) == 2 and not MADE, (LISTED, MADE))

print(f"\n{'ALL PASS' if not FAILS else 'FAILED'}: {len(FAILS)} failure(s)")
sys.exit(1 if FAILS else 0)
