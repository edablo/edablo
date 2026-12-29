#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2476 (follow-up of T2473 R2-41, the maintainer's decision): the stage workflow of a field
(`transitions`: which move, by which roles) is set by a person in the panel -- never by a
proposal (field settings have no draft: it lands on LIVE at once) and never by a token.

Run: python3 backend/scripts/test_t2476_pat_transitions.py
"""
import atexit
import json
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
os.environ.setdefault("SESSION_FILE", os.path.join(os.path.dirname(__file__), "_t2476_never_written.json"))

from fastapi import HTTPException  # noqa: E402
from backend import router_recordform as RF, pat_inverse_guard as G  # noqa: E402
from backend.field_meta_schema import HUMAN_ONLY_KEYS  # noqa: E402
from backend.proposal import OpError, validate_proposal  # noqa: E402

FAILS = []


def check(name, cond):
    print(("  ok   " if cond else "  FAIL ") + name)
    if not cond:
        FAILS.append(name)


RULES = [{"from": "*", "to": "Done", "roles": ["role1"]}]


def proposal(payload):
    return {"summary": "Open the Done stage", "risk": "low", "ops": [
        {"kind": "field_meta.save", "method": "PUT", "endpoint": "/api/field-meta/{table_id}",
         "target": {"tableId": 100, "fieldId": 501}, "payload": payload}]}


print("the proposal")
for val in (RULES, None):
    try:
        validate_proposal(proposal({"displayLabel": "A", "transitions": val}))
        got = ""
    except OpError as e:
        got = str(e)
    check("transitions = %s refused, by name" % ("null" if val is None else "rules"), "transitions" in got)
check("an ordinary setting still passes", bool(validate_proposal(proposal({"required": True}))))
check("transitions is on the human-only list", "transitions" in HUMAN_ONLY_KEYS)

print("the route")
_DIR = tempfile.mkdtemp(prefix="t2476_")
atexit.register(shutil.rmtree, _DIR, ignore_errors=True)
PATH = os.path.join(_DIR, "100.json")
RF._fm_path = lambda tid, tenant: PATH
RF.require_table_in_tenant = lambda *a, **k: None
G.guard_field_meta_put = lambda *a, **k: None      # the proposal guard is judged by its own test
START = {"_v": 1, "tableId": 100, "fields": {"field_501": {
    "displayLabel": "A", "transitions": [{"from": "New", "to": "Done", "roles": ["role2"]}]}}}


def put(entry, pat, role="owner"):
    with open(PATH, "w", encoding="utf-8") as f:
        json.dump(START, f)
    sess = {"login": "o@example.com"}
    if pat:
        sess.update(pat="abc", pat_scope="designer")
    user = {"user": {"role": role, "roles": [role]}, "role": role, "tenant_id": "t", "session": sess,
            "designer": True}
    try:
        RF.put_field_meta("100", {"_v": 1, "tableId": 100, "fields": {"field_501": entry}}, user=user)
        return 200
    except HTTPException as e:
        return e.status_code


BASE = START["fields"]["field_501"]
check("owner's token changes transitions -> 403", put(dict(BASE, transitions=RULES), True) == 403)
check("owner's token drops transitions -> 403", put({"displayLabel": "A"}, True) == 403)
check("...the owner in the panel -> 200", put(dict(BASE, transitions=RULES), False) == 200)
check("token changes the label, transitions carried along -> 200", put(dict(BASE, displayLabel="B"), True) == 200)

print("FAILED: %d" % len(FAILS) if FAILS else "all ok")
sys.exit(1 if FAILS else 0)
