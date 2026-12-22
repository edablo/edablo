#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2256 (audit 2026-11-04, S-2): a change to table access rules or to the role
keys of field_meta leaves who / tenant / table / field / before -> after in the
audit log. No database: log_change is captured, the tenant folders are temporary.

  python3 backend/scripts/test_access_audit.py
"""
import os, sys, tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)
PASS, FAIL = 0, []


def ok(label, cond, extra=""):
    global PASS
    if cond:
        PASS += 1; print("PASS  " + label)
    else:
        FAIL.append(label); print("FAIL  " + label + ("  => " + str(extra) if extra else ""))


from backend import access_audit, audit
from backend import router_recordform as rf
from backend import router_table_access as rta
from backend import table_access as ta

tmp = tempfile.mkdtemp()
ta.tenant_settings_dir = lambda t: os.path.join(tmp, str(t))
rf.field_meta_dir = lambda t: os.path.join(tmp, str(t), "field_meta")
rf.require_table_reachable = lambda *a: None   # T2512
rf.require_table_in_tenant = rta.require_table_in_tenant = lambda *a: None
rf.effective_role = lambda u: "owner"
rta.require_owner = lambda u: None
rta.load_tenant_roles = lambda t: {}
SEEN = []
access_audit.log_change = lambda action, tid, rid, changes, current=None, source="panel": SEEN.append(
    (action, tid, changes, audit._actor(current), audit._tenant(current)))

USER = {"tenant_id": "sandbox", "session": {"login": "o@example.com"}}

ok("both actions registered, out of row streams",
   {"table_access.set", "field_roles.set"} <= set(audit.excluded_actions()))

# -- table access: the owner's route
rta.put_table_access("869", {"roles": ["role8"]}, current=USER)
ok("table access set: actor, tenant, table, everyone -> role8", SEEN == [(
    "table_access.set", 869, {"table_id": 869, "roles": {"from": [], "to": ["role8"]}},
    "o@example.com", "sandbox")], SEEN)
SEEN.clear()
rta.put_table_access("869", {"roles": ["role8"]}, current=USER)
ok("same list again writes nothing", SEEN == [], SEEN)
rta.put_table_access("869", {"roles": []}, current=USER)
ok("cleared: role8 -> everyone", SEEN and SEEN[0][2]["roles"] == {"from": ["role8"], "to": []}, SEEN)
SEEN.clear()

# -- table access: the writers that are not the route
ta.born_owner_only("sandbox", 870, lambda: None, actor="d@example.com")
ok("a new table born owner-only is recorded with its maker", SEEN == [(
    "table_access.set", 870, {"table_id": 870, "roles": {"from": [], "to": ["owner"]}},
    "d@example.com", "sandbox")], SEEN)
SEEN.clear()

# -- field roles: the field-meta route
rf.put_field_meta("869", {"fields": {"field_1": {"editRoles": ["role8"], "displayLabel": "A"}}}, user=USER)
ok("field role added: table, field, none -> role8", SEEN == [(
    "field_roles.set", 869, {"table_id": 869, "fields": {"field_1": {"editRoles": {"from": None, "to": ["role8"]}}}},
    "o@example.com", "sandbox")], SEEN)
SEEN.clear()
rf.put_field_meta("869", {"fields": {"field_1": {"editRoles": ["role8"], "displayLabel": "B"}}}, user=USER)
ok("a label change alone writes nothing", SEEN == [], SEEN)
rf.put_field_meta("869", {"fields": {"field_2": {"roleAccess": ["role2"]}}}, user=USER)
ok("dropping one field's rule and adding another are both in one entry",
   len(SEEN) == 1 and SEEN[0][2]["fields"] == {
       "field_1": {"editRoles": {"from": ["role8"], "to": None}},
       "field_2": {"roleAccess": {"from": None, "to": ["role2"]}}}, SEEN)
SEEN.clear()

with open(rf._fm_path(869, "sandbox"), "w") as f:
    f.write("{not json")
rf.put_field_meta("869", {"fields": {"field_1": {"addRoles": ["role2"]}}}, user=USER)
ok("an unreadable previous file is said, not passed off as empty",
   len(SEEN) == 1 and SEEN[0][2].get("previousUnreadable") is True, SEEN)

print("\n%d passed, %d failed" % (PASS, len(FAIL)))
sys.exit(1 if FAIL else 0)
