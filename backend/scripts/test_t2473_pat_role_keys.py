#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2473 R2-41 (second Gemini audit, 2026-12-18): who may see, edit or add on a field,
AI fill and webhook silence are set by a person in the panel -- never by a proposal
(field_meta has no draft: it lands on LIVE at once) and never by a token.

Run: python3 backend/scripts/test_t2473_pat_role_keys.py
"""
import atexit
import json
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
os.environ.setdefault("SESSION_FILE", os.path.join(os.path.dirname(__file__), "_t2473_never_written.json"))

from fastapi import HTTPException  # noqa: E402
from backend import router_recordform as RF, pat_inverse_guard as G  # noqa: E402
from backend.proposal import OpError, validate_proposal  # noqa: E402

FAILS = []


def check(name, cond):
    print(("  ok   " if cond else "  FAIL ") + name)
    if not cond:
        FAILS.append(name)


KEYS = {"roleAccess": ["role1"], "editRoles": ["role1"], "addRoles": ["role1"],
        "ai_fill": {"enabled": True, "model": "opus", "prompt": "x", "source": {"kind": "fields"}},
        "webhookSilent": True}


def proposal(payload):
    return {"summary": "Update display", "risk": "low", "ops": [
        {"kind": "field_meta.save", "method": "PUT", "endpoint": "/api/field-meta/{table_id}",
         "target": {"tableId": 100, "fieldId": 501}, "payload": payload}]}


ROLE_KEYS = ("roleAccess", "editRoles", "addRoles")   # T2562: proposed alone; judged by proposal_field_access
print("the proposal")
for k, v in KEYS.items():
    for val in (v, None):
        try:
            validate_proposal(proposal({"displayLabel": "A", k: val}))
            got = ""
        except OpError as e:
            got = str(e)
        check("%s = %s refused, by name" % (k, "null" if val is None else "value"), k in got)
check("an ordinary setting still passes", bool(validate_proposal(proposal({"location": True, "required": True}))))

for k in ROLE_KEYS:
    check("%s alone in its op has the right shape" % k, bool(validate_proposal(proposal({k: ["role1"]}))))

print("the route")
REAL_GUARD = G.guard_field_meta_put
_DIR = tempfile.mkdtemp(prefix="t2473_")
atexit.register(shutil.rmtree, _DIR, ignore_errors=True)
PATH = os.path.join(_DIR, "100.json")
RF._fm_path = lambda tid, tenant: PATH
RF.require_table_in_tenant = lambda *a, **k: None
G.guard_field_meta_put = lambda *a, **k: None      # the proposal guard is judged by its own test
START = {"_v": 1, "tableId": 100, "fields": {"field_501": {"displayLabel": "A", "roleAccess": ["role2"], "webhookSilent": True}}}


def put(entry, pat, real=False):
    G.guard_field_meta_put = REAL_GUARD if real else (lambda *a, **k: None)
    with open(PATH, "w", encoding="utf-8") as f:
        json.dump(START, f)
    sess = {"login": "o@example.com"}
    if pat:
        sess.update(pat="abc", pat_scope="designer")
    user = {"user": {"role": "owner", "roles": ["owner"]}, "role": "owner", "tenant_id": "t", "session": sess}
    fields = {"field_501": entry} if entry is not None else {}
    try:
        RF.put_field_meta("100", {"_v": 1, "tableId": 100, "fields": fields}, user=user)
        return 200
    except HTTPException as e:
        return e.status_code


BASE = START["fields"]["field_501"]
for k, v in KEYS.items():
    new = dict(BASE, **{k: v}) if k != "webhookSilent" else {x: y for x, y in BASE.items() if x != k}
    check("owner's token changes %s -> 403" % k, put(new, True, real=k in ROLE_KEYS) == 403)
    check("...the owner in the panel -> 200", put(new, False) == 200)
check("token drops roleAccess -> 403", put({"displayLabel": "A", "webhookSilent": True}, True, real=True) == 403)
check("token drops the whole entry -> 403", put(None, True) == 403)
check("token changes the label, the rest carried along -> 200", put(dict(BASE, displayLabel="B"), True) == 200)

print("FAILED: %d" % len(FAILS) if FAILS else "all ok")
sys.exit(1 if FAILS else 0)
