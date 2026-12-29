#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2697 -- an installed role template gets the rules of its reverse link fields once.

  python3 backend/scripts/test_t2697_template_repair.py
"""
import json
import os
import sys
import tempfile
import threading

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
os.environ["EDABLO_DATA_ROOT"] = tempfile.mkdtemp()

from backend import access_audit                        # noqa: E402
from backend import template_reverse_repair as R        # noqa: E402
from backend.config_lock import config_write_lock       # noqa: E402

PASS, FAIL = 0, []


def check(label, cond, extra=None):
    global PASS
    if cond:
        PASS += 1
    else:
        FAIL.append(label + ('' if extra is None else f'  [{extra}]'))


TEMPLATE = {
    "roles": [{"key": "boss", "tables": {"jobs": "edit", "clients": "edit"}},
              {"key": "helper", "tables": {"jobs": "read", "clients": "edit"}}],
    "tables": [{"key": "jobs", "fields": [{"key": "client", "type": "link_row", "to": "clients", "name": {"en": "Client"}}]},
               {"key": "clients", "fields": []}],
}
RECORD = {"id": "a1", "templateId": "t", "roles": ["role1", "role2"], "tables": {"jobs": 1, "clients": 2}}
links = {1: {10: ("Client", 2, 20)}}

tmp = tempfile.mkdtemp()
STATE = {"applied": [dict(RECORD)]}
LOGGED = []
R.load_state = lambda tenant: json.loads(json.dumps(STATE))
R.save_state = lambda tenant, doc: STATE.update(doc)
R._field_meta_path = lambda tenant, tid: os.path.join(tmp, f"{tid}.json")
access_audit.log_change = lambda *a, **k: LOGGED.append(a)

added = R.repair("t1", {"t": TEMPLATE}, lambda tid: links.get(tid, {}))
meta = json.load(open(os.path.join(tmp, "2.json")))["fields"]
check("the reverse field gets the rule of the link", added == 1 and meta["field_20"].get("editRoles") == ["role1"], meta)
check("it says so in the access audit", len(LOGGED) == 1 and LOGGED[0][0] == "field_roles.set", LOGGED)
check("the install is marked", STATE["applied"][0].get(R.DONE) is True)
before = open(os.path.join(tmp, "2.json")).read()
check("a second run changes nothing", R.repair("t1", {"t": TEMPLATE}, lambda tid: links.get(tid, {})) == 0
      and open(os.path.join(tmp, "2.json")).read() == before and len(LOGGED) == 1)

with open(os.path.join(tmp, "2.json"), "w") as fh:
    json.dump({"fields": {"field_20": {"editRoles": ["role2"]}}}, fh)
STATE["applied"] = [dict(RECORD)]
added = R.repair("t1", {"t": TEMPLATE}, lambda tid: links.get(tid, {}))
meta = json.load(open(os.path.join(tmp, "2.json")))["fields"]
check("a rule somebody set stays", added == 0 and meta["field_20"]["editRoles"] == ["role2"], meta)


def broken(tid):
    raise RuntimeError("down")


STATE["applied"] = [dict(RECORD)]
R.repair("t1", {"t": TEMPLATE}, broken)
check("a failed look leaves it for the next start", not STATE["applied"][0].get(R.DONE))

# T2709: settings that will not read are left as they are
with open(os.path.join(tmp, "2.json"), "w") as fh:
    fh.write("{half a file")
STATE["applied"] = [dict(RECORD)]
added = R.repair("t1", {"t": TEMPLATE}, lambda tid: links.get(tid, {}))
check("a file that will not read is not written", added == 0
      and open(os.path.join(tmp, "2.json")).read() == "{half a file" and not STATE["applied"][0].get(R.DONE))
os.remove(os.path.join(tmp, "2.json"))

# the write waits for whoever holds the settings lock
STATE["applied"] = [dict(RECORD)]
worker = threading.Thread(target=R.repair, args=("t1", {"t": TEMPLATE}, lambda tid: links.get(tid, {})))
with config_write_lock(os.path.join(tmp, "2.json")):
    worker.start()
    worker.join(0.5)
    check("the write waits for the settings lock", not os.path.exists(os.path.join(tmp, "2.json")))
worker.join(5)
check("...and follows it", os.path.exists(os.path.join(tmp, "2.json")))

# a state that will not read for one install does not stop the next one
STATE["applied"] = [dict(RECORD), {**RECORD, "id": "a2"}]
good_load, calls = R.load_state, []


def flaky(tenant):
    calls.append(1)
    if len(calls) == 2:
        raise OSError("busy")
    return good_load(tenant)


R.load_state = flaky
R.repair("t1", {"t": TEMPLATE}, lambda tid: links.get(tid, {}))
R.load_state = good_load
check("the next install is still done", [r.get(R.DONE) for r in STATE["applied"]] == [None, True], STATE)


# a failed query does not spoil the next one
class Conn:
    made = []

    def __init__(self):
        Conn.made.append(self)
        self.closed = False

    def cursor(self):
        return self

    def close(self):
        self.closed = True


def look(cur, table_id):
    if cur is Conn.made[0]:
        raise RuntimeError("query failed")
    return links.get(table_id, {})


from backend import tenant_manager                      # noqa: E402
tenant_manager.list_all_tenants = lambda: [{"tenant_id": "t1"}, {"tenant_id": "t2"}]
R._pg, R._link_fields = Conn, look
R.at.load_all = lambda: [("t", TEMPLATE, None)]
STATE["applied"] = [dict(RECORD)]
R._run_all()
check("the next workspace gets a fresh connection", len(Conn.made) == 2 and all(c.closed for c in Conn.made)
      and STATE["applied"][0].get(R.DONE) is True, (len(Conn.made), STATE))

print(f'{PASS} passed, {len(FAIL)} failed')
for f in FAIL:
    print('FAIL: ' + f)
sys.exit(1 if FAIL else 0)
