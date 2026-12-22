#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_ai_backup_gone.py -- T2122: a high-risk proposal whose target
# field / table is already GONE (applied -> trash, or deleted) is an EXPECTED state.
# Baserow's 404 must not count as a fallback (no swallow(), no GlitchTip issue, no
# "ciche bledy" in the perf report); any OTHER Baserow failure still must.
#
#   a. object_name(): 404 on the field / table -> None, nothing swallowed;
#   b. the route helper _object_name_or_none(): 404 -> None, nothing swallowed;
#      a 500 -> None AND router_ai_builder.object_name is counted;
#   c. impact(): 404 on the table / on the field -> missing=True, nothing swallowed;
#      a 500 on the field -> missing=True AND ai_backup.impact.field is counted.
#
# No database, no Baserow: the two definition reads are faked.
#
#   python3 backend/scripts/test_ai_backup_gone.py
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from fastapi import HTTPException  # noqa: E402

from backend import ai_backup, router_ai_builder as rb, router_rawdata  # noqa: E402
from backend.observability.swallow import swallow_counts  # noqa: E402

FAILS = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ((" -- " + str(detail)) if (detail and not cond) else ""))
    if not cond:
        FAILS.append(name)


GONE = HTTPException(502, 'Baserow 404: {"error":"ERROR_FIELD_DOES_NOT_EXIST","detail":"The requested field does not exist."}')
BROKEN = HTTPException(502, "Baserow 500: boom")

FIELD_OP = {"kind": "field.delete", "method": "DELETE", "endpoint": "/api/raw/tables/{table_id}/fields/{field_id}",
            "target": {"tableId": 10, "fieldId": 500}, "payload": None}
TABLE_OP = {"kind": "table.delete", "method": "DELETE", "endpoint": "/api/raw/tables/{table_id}",
            "target": {"tableId": 10}, "payload": None}
FIELD_PROP = {"id": "prp_000000000001", "ops": [FIELD_OP]}
TABLE_PROP = {"id": "prp_000000000002", "ops": [TABLE_OP]}

STATE = {"field": GONE, "table": {"name": "Orders"}}


def fake_field(fid):
    v = STATE["field"]
    if isinstance(v, Exception):
        raise v
    return v


def fake_table(tid):
    v = STATE["table"]
    if isinstance(v, Exception):
        raise v
    return v


ai_backup._field_def = fake_field
ai_backup._table_def = fake_table
router_rawdata._recent_snapshot_exists = lambda tenant: False


def count(where):
    return swallow_counts().get(where, 0)


# -- a. object_name ---------------------------------------------------------
STATE.update(field=GONE, table={"name": "Orders"})
check("a1. field gone -> object_name None", ai_backup.object_name(FIELD_PROP) is None)
STATE.update(field={"name": "Price"}, table=GONE)
check("a2. table gone -> object_name None", ai_backup.object_name(TABLE_PROP) is None)
STATE.update(field={"name": "Price"}, table={"name": "Orders"})
check("a3. alive -> the live name", ai_backup.object_name(FIELD_PROP) == "Price"
      and ai_backup.object_name(TABLE_PROP) == "Orders")
STATE.update(field=BROKEN)
try:
    ai_backup.object_name(FIELD_PROP)
    check("a4. a 500 still propagates", False, "no exception")
except HTTPException as e:
    check("a4. a 500 still propagates", e.status_code == 502 and "500" in str(e.detail))

# -- b. the route helper ----------------------------------------------------
STATE.update(field=GONE)
before = count("router_ai_builder.object_name")
check("b1. 404 -> None", rb._object_name_or_none(FIELD_PROP) is None)
check("b2. 404 is NOT counted as a fallback", count("router_ai_builder.object_name") == before,
      count("router_ai_builder.object_name") - before)
STATE.update(field=BROKEN)
check("b3. 500 -> None", rb._object_name_or_none(FIELD_PROP) is None)
check("b4. 500 IS counted", count("router_ai_builder.object_name") == before + 1)

# -- c. impact --------------------------------------------------------------
t0, f0 = count("ai_backup.impact.table"), count("ai_backup.impact.field")
STATE.update(field=GONE, table=GONE)
out = ai_backup.impact({"tenant_id": "sb"}, TABLE_PROP)
check("c1. table gone -> missing, not counted",
      out.get("missing") is True and count("ai_backup.impact.table") == t0, out)
STATE.update(field=GONE, table={"name": "Orders"})
out = ai_backup.impact({"tenant_id": "sb"}, FIELD_PROP)
check("c2. field gone -> missing, not counted",
      out.get("missing") is True and count("ai_backup.impact.field") == f0, out)
STATE.update(field=BROKEN, table={"name": "Orders"})
out = ai_backup.impact({"tenant_id": "sb"}, FIELD_PROP)
check("c3. field 500 -> missing AND counted",
      out.get("missing") is True and count("ai_backup.impact.field") == f0 + 1, out)

print("\n%d failed" % len(FAILS) if FAILS else "\nall passed")
sys.exit(1 if FAILS else 0)
