#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2697 -- an installed role template gets the rules of its reverse link fields once.

  python3 backend/scripts/test_t2697_template_repair.py
"""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
os.environ["EDABLO_DATA_ROOT"] = tempfile.mkdtemp()

from backend import access_audit                        # noqa: E402
from backend import template_reverse_repair as R        # noqa: E402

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

print(f'{PASS} passed, {len(FAIL)} failed')
for f in FAIL:
    print('FAIL: ' + f)
sys.exit(1 if FAIL else 0)
