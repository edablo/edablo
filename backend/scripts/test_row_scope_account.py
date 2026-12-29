#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2717: a row rule "person field is {{currentUser}}" means the caller's account.

  python3 backend/scripts/test_row_scope_account.py
"""
import os, sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
os.environ.setdefault("JWT_SECRET", "x" * 40)
from backend import row_scope as R  # noqa: E402

FAIL = []


def ok(label, cond):
    print(("PASS  " if cond else "FAIL  ") + label)
    if not cond:
        FAIL.append(label)


FIELDS = [(1, "Assigned", "multiplecollaboratorsfield"), (2, "Driver", "textfield")]
TREE = {"filters": [{"field": "field_1", "value": "{{currentUser}}"}, {"field": "field_2", "value": "{{currentUser}}"}]}
got = R.account_tokens(TREE, FIELDS, {"name": "Jan Kowalski", "email": "jan2@x.test"})
ok("a person field: the account's e-mail", got["filters"][0]["value"] == "jan2@x.test")
ok("a text field: still the name", got["filters"][1]["value"] == "{{currentUser}}")
ok("the stored rule is not changed", TREE["filters"][0]["value"] == "{{currentUser}}")
ok("no e-mail: as before", R.account_tokens(TREE, FIELDS, {"name": "Jan", "email": ""}) is TREE)
sys.exit(1 if FAIL else 0)
