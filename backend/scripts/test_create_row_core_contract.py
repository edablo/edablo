#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_create_row_core_contract.py -- T832.
#
# create_row_core is a SHARED core with four callers. Two of them return its
# value straight to FastAPI; the other two read the new row's id out of it:
#
#   router_public_form.submit_public_form   new_id = result.get("id") ...
#   router_public_form.public_form_preview  new_id = result.get("id") ...
#
# While it returned JSONResponse those two raised
#   AttributeError: 'JSONResponse' object has no attribute 'get'
# AFTER create_row_core had already written the row - so an anonymous visitor
# filling a public form got a 500 for a submission that HAD succeeded, and the
# natural reaction (submit again) duplicates the row. Found 2026-08-25; the
# feature had been in verify for weeks with the crash on its main path.
#
# Nothing caught it because both shapes are valid to FastAPI at the two callers
# that merely return the value - the contract only breaks for the callers that
# read it. So the contract is what gets pinned here.
#
#   python3 backend/scripts/test_create_row_core_contract.py
import ast
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
PASS = 0
FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("  ok  {}".format(name))
    else:
        FAIL += 1
        print("FAIL  {}{}".format(name, ("\n      " + detail) if detail else ""))


def _fn(path, name):
    tree = ast.parse(open(os.path.join(ROOT, path), encoding="utf-8").read())
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    return None


print("-- create_row_core returns a mapping, not a Response --")
fn = _fn("backend/router_baserow_write.py", "create_row_core")
check("create_row_core is present", fn is not None)
if fn:
    wrapped = []
    for node in ast.walk(fn):
        if isinstance(node, ast.Return) and isinstance(node.value, ast.Call):
            f = node.value.func
            nm = getattr(f, "id", None) or getattr(f, "attr", None)
            if nm in ("JSONResponse", "Response", "ORJSONResponse", "PlainTextResponse"):
                wrapped.append(nm)
    check("it never returns a Response wrapper", not wrapped,
          "returns: {}".format(wrapped))

print("\n-- the callers that READ the result still do so --")
# If someone later reverts the core, these call sites are where it hurts; naming
# them keeps the reason for the contract attached to the contract.
src = open(os.path.join(ROOT, "backend/router_public_form.py"), encoding="utf-8").read()
check("public form submit reads the new row id from the result",
      'new_id = result.get("id")' in src)
check("public form preview reads it the same way",
      src.count('new_id = result.get("id")') >= 2,
      "found {} occurrence(s)".format(src.count('new_id = result.get("id")')))

print("\n{} passed, {} failed".format(PASS, FAIL))
sys.exit(1 if FAIL else 0)
