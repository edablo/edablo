#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2694: access settings follow a schema change, without a database.

  1. a table copy that outlives its request still gets the owner-only entry
  2. a field made again by a structure restore keeps its settings; if it cannot, it is removed
  3. a field change forgets the dependency graph at once

Run: python3 backend/scripts/test_copy_restore_cache_t2694.py
"""
import json
import os
import shutil
import sys
import tempfile

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
_TMP = tempfile.mkdtemp(prefix="t2694_")
os.environ["PANEL_DATA_DIR"] = _TMP

_STRICT = os.environ.get("EDABLO_STRICT_IMPORTS") == "1"
try:
    from backend import access_audit, permissions_fields as PF, rawdata_common, router_rawdata as RD
    from backend import schema_restore as SR
    from backend.tenant_paths import field_meta_dir
except Exception as e:                                  # noqa: BLE001
    print(f"{'FAIL' if _STRICT else 'SKIP'} test_copy_restore_cache_t2694: backend import unavailable ({e})")
    sys.exit(1 if _STRICT else 0)

FAILS = []


def check(name, cond, detail=""):
    print(("  ok   " if cond else "  FAIL ") + name + ("" if cond else " " + str(detail)))
    if not cond:
        FAILS.append(name)


access_audit.log_change = lambda *a, **k: None

print("[1] a copy that ends later")
answers = [RuntimeError("no answer"), {"state": "started"},
           {"state": "finished", "duplicated_table": {"id": 77, "name": "Pay 2"}}]


def job(path, *a, **k):
    got = answers.pop(0)
    if isinstance(got, Exception):
        raise got
    return got


closed, logged = [], []
RD._br_j = job
RD._born_owner_only = lambda user, tid: closed.append(tid)
RD._schema_audit = lambda *a, **k: logged.append(a)
RD.close_copy_when_done({"tenant_id": "acme"}, 5, 70, step_s=0.001, for_s=5).join(10)
check("one bad answer and a slow job: the copy is closed when it ends", closed == [77] and len(logged) == 1, closed)
answers[:] = [{"state": "failed"}]
closed.clear()
RD.close_copy_when_done({"tenant_id": "acme"}, 6, 70, step_s=0.001, for_s=5).join(10)
check("a failed job: nothing to close", closed == [] and not answers, closed)

print("[2] a field made again")
os.makedirs(field_meta_dir("acme"), exist_ok=True)
path = os.path.join(field_meta_dir("acme"), "12.json")
with open(path, "w") as f:
    json.dump({"fields": {"field_100": {"roleAccess": ["owner"], "editRoles": ["owner"]}}}, f)
actions = [{"op": "created", "field_id": 200, "table_id": 12, "old_field_id": 100}]
SR.keep_field_settings("acme", actions, "ann", SR._br_j)
with open(path) as f:
    saved = json.load(f)["fields"]
check("the new id has the old one's roles", saved.get("field_200", {}).get("roleAccess") == ["owner"]
      and saved["field_200"].get("editRoles") == ["owner"] and len(actions) == 1, saved)
check("the new field is blocked for another role", "field_200" in PF.field_edit_blocked_cols(12, {"role1"}, "acme"))
deleted = []
SR._br_j = lambda url, **k: deleted.append((url, k.get("method")))
with open(path, "w") as f:
    f.write("{broken")
actions = [{"op": "created", "field_id": 201, "table_id": 12, "old_field_id": 100}]
try:
    SR.keep_field_settings("acme", actions, "ann", SR._br_j)
    raised = False
except ValueError:
    raised = True
check("settings that cannot be read: the new field is removed and the step fails",
      raised and actions == [] and deleted == [("/api/database/fields/201/", "DELETE")], deleted)

print("[3] the dependency graph")
PF._DEP_CACHE.update(at=10**12, edges={}, table_of={}, by_table={})
rawdata_common.invalidate_schema_cache(12)
check("a field change forgets it", PF._DEP_CACHE["edges"] is None)
PF._pg_reachable = lambda: False
try:
    PF._dependency_graph()
    refused = False
except Exception as e:                                  # noqa: BLE001
    refused = type(e).__name__ == "FieldMetaUnreadable"
check("...and the old one is not answered from when the database does not answer", refused)

shutil.rmtree(_TMP, ignore_errors=True)
print(f"\n{'FAILED: ' + str(FAILS) if FAILS else 'all passed'}")
sys.exit(1 if FAILS else 0)
