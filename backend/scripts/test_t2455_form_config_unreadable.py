#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_t2455_form_config_unreadable.py -- T2455, R2-04.

submit_record_form read the table's form config with `except Exception: cfg = {}`.
An empty config is the one case that is still a plain create, so a file that
would not read switched off every rule of the form (locked values, required
fields, the server-side currentUser, the upsert key). It refuses now (503).

    python3 backend/scripts/test_t2455_form_config_unreadable.py
"""
import json
import os
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)
from backend.scripts.skip_policy import skip_import  # noqa: E402

try:
    from fastapi import HTTPException
    from backend import router_baserow as RB
    from backend import router_recordform as RF
except Exception as e:   # noqa: BLE001 -- a missing dependency is a skip, not a failure
    skip_import("test_t2455_form_config_unreadable", e)

FAILS = []
DIR = tempfile.mkdtemp(prefix="t2455c-")
FILE = os.path.join(DIR, "10.json")
USER = {"tenant_id": "tst", "session": {"login": "x@x"}, "user": {"roles": ["role1"]}}


def check(name, got, want):
    ok = got == want
    print(("  ok   " if ok else "  FAIL ") + name + ("" if ok else " -- got %r, want %r" % (got, want)))
    if not ok:
        FAILS.append(name)


CREATED = []
RF.require_table_in_tenant = lambda tid, tenant: None
RF.add_linked_allowed = lambda *a, **k: False
RF._require_widget_access = RF._require_widget_op = RF._require_write_table = lambda *a, **k: None
RF._path = lambda tid, tenant, ns: FILE
RF._enforce_form = lambda *a, **k: {}
RF._tag_created = lambda resp, skipped: resp
RB.create_row_core = lambda tid, data, user, *a, **k: CREATED.append(dict(data)) or "created"


def submit(form_id=None):
    del CREATED[:]
    try:
        return RF.submit_record_form("10", {"formId": form_id, "data": {"Status": "Approved"}}, USER,
                                     pageId="pg", widgetId="w", recordTableId=None)
    except HTTPException as e:
        return e.status_code


def write(text):
    with open(FILE, "w", encoding="utf-8") as f:
        f.write(text)


FORM = {"formId": "f1", "name": "F", "widgets": {}, "grid": []}
check("CONTROL a table with no form file is a plain create", submit(), "created")
write(json.dumps({"_v": 1, "tableId": 10, "forms": [FORM]}))
check("CONTROL a readable form is enforced and creates", submit("f1"), "created")
check("CONTROL a submit naming no form while the table has one -> 422", submit(), 422)
write("{ not json")
check("AUDIT PAYLOAD a form file that will not parse -> 503", submit(), 503)
check("...and nothing was written", CREATED, [])
check("...also when a form is named", submit("f1"), 503)
write("[]")
check("a form file that is not an object -> 503", submit(), 503)
os.remove(FILE)
os.mkdir(FILE)       # there, but open() fails
check("a form file that cannot be opened -> 503", submit(), 503)

print()
if FAILS:
    print("FAILED (%d): %s" % (len(FAILS), ", ".join(FAILS)))
    sys.exit(1)
print("test_t2455_form_config_unreadable: all checks passed")
