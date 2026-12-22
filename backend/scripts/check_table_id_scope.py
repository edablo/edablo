#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Ratchet: every route that accepts a `table_id` reaches the tenant boundary (T1791).

WHY THIS EXISTS. The external audit of 2026-09-19 (P-20) put it exactly right and
then declined to over-react: multi-tenancy here rests on ONE function,
`require_table_in_tenant`, and the function itself is careful -- it answers 404
rather than 403 so the existence of another tenant's table is not disclosed.
What it cannot do is call itself. The whole isolation is one layer, so a single
new endpoint that takes a table id and forgets the call hands one client another
client's rows, and PostgreSQL will not object: the panel connects with ONE
account to the whole `baserow` database.

The audit's own proposal was a regression run that calls every such route with a
foreign tenant's table id and demands 404. This is the static half of that, and
it is the half that fits where the mistake is MADE: it runs from edablo-lint on
the file being edited, in well under a second, instead of twenty minutes later in
CI on the job that blocks everybody (rule 24). A runtime probe would need two
live tenants, credentials and a server; worth having, not worth blocking on.

WHAT IT DOES. Enumerates every FastAPI route handler under backend/router_*.py
whose signature takes `table_id` (or whose path carries `{table_id}`), then walks
from it through the functions it calls -- inside its own module and across
modules -- looking for one of the boundary entry points. Measured on the day it
was written: 84 such routes, and all 84 reach the boundary. The list is therefore
not a backlog; it is a tripwire for the 85th.

⚠ CROSS-MODULE RESOLUTION IS WHY THIS IS NOT A GREP. Two recovery routes
(`router_recovery.rows` / `diff`) look bare: they call `_require_owner` and hand
`current['tenant_id']` to a manager. A one-module scan reports them as holes --
it did, on the first run of this script -- and the truth is that the boundary sits
in `recovery_manager.recovery_rows` and `recovery_restore.diff_table`, two modules
away. A gate that cried wolf on those two would be muted within a week.

⚠ AMBIGUOUS NAMES RESOLVE TO NOTHING, ON PURPOSE. When a called name is defined in
more than one backend module, this script refuses to guess which one and treats
the route as unresolved. The failure direction matters for a gate about isolation:
guessing right silently blesses a route nobody checked, guessing wrong is noise.
Unresolved means "declare it below with a reason", which is a sentence a person
writes once.

Usage: check_table_id_scope.py --root DIR [files...]      (exit 1 on any failure)
"""
import argparse
import ast
import pathlib
import sys

BOUNDARY = (
    "require_table_in_tenant",
    "require_table_read",          # T2443 row_access: asks it first
    "require_tables_in_tenant",
    "require_table_for_schema_edit",   # calls require_table_in_tenant first (T2512)
    "filter_table_ids_in_tenant",
)

# Routes that do NOT reach the boundary and have a reason. Empty today, and that
# is the point -- every one of the 84 reaches it. An entry here is a promise that
# someone read the route and can say why; "it seemed fine" is how P-20's whole
# class of defect happens. Shape: ("router_x.py::handler", "reason in prose").
EXEMPT = {}

MAX_DEPTH = 4

ap = argparse.ArgumentParser()
ap.add_argument("--root", required=True)
ap.add_argument("files", nargs="*")
args = ap.parse_args()
ROOT = pathlib.Path(args.root).resolve()
BACKEND = ROOT / "backend"

# index every backend function by name; a name defined twice is AMBIGUOUS and
# deliberately resolves to nothing (see the header).
index, seen_twice = {}, set()
for path in sorted(BACKEND.rglob("*.py")):
    if "scripts/" in str(path.relative_to(BACKEND).as_posix()):
        continue
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except SyntaxError:
        continue
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name in index:
                seen_twice.add(node.name)
            index[node.name] = node
for name in seen_twice:
    index.pop(name, None)

if len(index) < 200:
    print(f"check_table_id_scope: FAILED -- the index holds only {len(index)} function(s), "
          f"so it is not reading the backend any more and every route below would pass for free",
          file=sys.stderr)
    sys.exit(1)


def reaches_boundary(fn, seen, depth=0):
    if depth > MAX_DEPTH or id(fn) in seen:
        return False
    seen.add(id(fn))
    src = ast.unparse(fn)
    if any(b in src for b in BOUNDARY):
        return True
    for node in ast.walk(fn):
        if not isinstance(node, ast.Call):
            continue
        f = node.func
        name = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", None)
        target = index.get(name)
        if target is not None and reaches_boundary(target, seen, depth + 1):
            return True
    return False


routes, unguarded = 0, []
for path in sorted(BACKEND.glob("router_*.py")):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        deco = " ".join(ast.unparse(d) for d in node.decorator_list)
        if "router." not in deco:
            continue
        a = node.args
        params = [p.arg for p in (a.posonlyargs + a.args + a.kwonlyargs)]
        if "table_id" not in params and "{table_id}" not in deco:
            continue
        routes += 1
        key = f"{path.name}::{node.name}"
        if reaches_boundary(node, set()) or key in EXEMPT:
            continue
        unguarded.append(key)

if unguarded:
    print("check_table_id_scope: FAILED", file=sys.stderr)
    for k in unguarded:
        print(f"  {k} takes a table_id and never reaches the tenant boundary.", file=sys.stderr)
    print(f"  Call one of {', '.join(BOUNDARY)} on the path that serves the row, or add the", file=sys.stderr)
    print("  route to EXEMPT in this file WITH A REASON saying why it is not a disclosure.", file=sys.stderr)
    print("  ⚠ The panel uses ONE database account for every tenant: nothing below the", file=sys.stderr)
    print("  application refuses a query for someone else's table (audit P-20).", file=sys.stderr)
    sys.exit(1)

print(f"check_table_id_scope: OK ({routes} route(s) taking table_id, all reach the tenant "
      f"boundary; {len(EXEMPT)} exempt) [tree {ROOT}]")
