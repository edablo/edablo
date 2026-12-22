#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_update_row_core_contract.py -- T1071 S1.
#
# The write path to an EXISTING row lived inline in patch_table_record, so
# everything a row update owes the rest of the system -- the blocked-field gate,
# validate_write, the PG snapshot audit and the assignee notifier diff against,
# AI-provenance clearing, the recompute hook, the audit entry -- existed exactly
# once, in a place no second caller could reach. Upsert (T1071 S3) needs that
# same path from the form endpoint, and a copy of it would be a second version
# of the truth: the copy that forgets notify, or logs "create" on an update.
#
# So S1 carves out update_row_core with NO behaviour change, and this pins the
# contract the later slices lean on.
#
# The security bit is not decoration. create_row_core is called with
# skip_edit_roles=True from the form path, because _enforce_form has already
# stripped the role's blocked free input into a FRESH row. On an update the
# matched row is somebody else's existing data, so that exemption must not ride
# along by default (T1071 decision 4). A default flipped to True here would be
# invisible in review and would let a form write fields the role may not edit.
#
#   python3 backend/scripts/test_update_row_core_contract.py
import ast
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)

SRC = "backend/router_baserow_write.py"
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


def _calls(fn):
    """Names called anywhere inside fn, in source order."""
    out = []
    for node in ast.walk(fn):
        if isinstance(node, ast.Call):
            f = node.func
            nm = getattr(f, "id", None) or getattr(f, "attr", None)
            if nm:
                out.append((getattr(node, "lineno", 0), nm))
    return [nm for _, nm in sorted(out)]


core = _fn(SRC, "update_row_core")
route = _fn(SRC, "patch_table_record")

print("-- the core exists and keeps the create_row_core shape --")
check("update_row_core is present", core is not None)
check("patch_table_record is present", route is not None)

if core:
    args = [a.arg for a in core.args.args]
    check("signature starts (tid, row_id, body, current)",
          args[:4] == ["tid", "row_id", "body", "current"], str(args))
    check("carries pageId / widgetId / skip_edit_roles",
          {"pageId", "widgetId", "skip_edit_roles"} <= set(args), str(args))

    # T832's lesson, applied before it can bite a second time: a shared core
    # whose callers read fields out of the result must hand back a mapping.
    wrapped = []
    for node in ast.walk(core):
        if isinstance(node, ast.Return) and isinstance(node.value, ast.Call):
            f = node.value.func
            nm = getattr(f, "id", None) or getattr(f, "attr", None)
            if nm in ("JSONResponse", "Response", "ORJSONResponse", "PlainTextResponse"):
                wrapped.append((node.lineno, nm))
    check("returns a mapping, not a Response", not wrapped, str(wrapped))

    # Default of the security flag (T1071 decision 4).
    defaults = {}
    for a, d in zip(core.args.args[-len(core.args.defaults):] if core.args.defaults else [],
                    core.args.defaults):
        defaults[a.arg] = d
    sk = defaults.get("skip_edit_roles")
    check("skip_edit_roles defaults to False",
          isinstance(sk, ast.Constant) and sk.value is False,
          ast.dump(sk) if sk is not None else "no default")

    names = _calls(core)
    for want in ("_reject_hidden_write", "validate_write", "_br_as_user",
                 "log_change", "_strip_blocked_row"):
        check("core still performs {}".format(want), want in names, str(names))

    # Order matters: the gate and the validator run BEFORE the row is written,
    # and the audit snapshot is taken before the PATCH (that is what makes the
    # "old" values true).
    def first(n):
        return names.index(n) if n in names else 10 ** 6
    check("gate runs before validate_write",
          first("_reject_hidden_write") < first("validate_write"))
    check("validate_write runs before the Baserow PATCH",
          first("validate_write") < first("_br_as_user"))
    check("the audit entry is written after the PATCH",
          first("_br_as_user") < first("log_change"))
    check("audit logs an UPDATE, not a create",
          any(isinstance(n, ast.Constant) and n.value == "update"
              for c in ast.walk(core) if isinstance(c, ast.Call)
              and (getattr(c.func, "id", None) == "log_change")
              for n in c.args[:1]),
          "log_change's first argument is not the literal 'update'")

print("-- the route delegates and keeps auth on its own side --")
if route:
    rnames = _calls(route)
    check("route calls update_row_core", "update_row_core" in rnames, str(rnames))
    check("route keeps the tenant guard", "require_table_in_tenant" in rnames, str(rnames))
    # T1367: the gate moved into the shared `_require_widget_access` helper (it
    # was nine byte-identical copies). Accept EITHER spelling -- what this
    # asserts is that the route still gates, not which line it is written on;
    # naming only the inlined form would have gone red for a pure extraction and
    # green for an actual deletion, which is backwards.
    check("route keeps the widget-access gate",
          "_perm_is_widget_accessible" in rnames or "_require_widget_access" in rnames,
          str(rnames))
    # The write itself must NOT have been left behind in the handler.
    check("route no longer writes to Baserow itself",
          "_br_as_user" not in rnames, str(rnames))
    check("route no longer logs the audit entry itself",
          "log_change" not in rnames, str(rnames))

print("\n{} passed, {} failed".format(PASS, FAIL))
sys.exit(1 if FAIL else 0)
