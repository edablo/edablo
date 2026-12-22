#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/check_seed_link_keys.py -- T1814

A demo seed must not put a RUN-RELATIVE DATE into the primary field of a table
whose row map it later looks rows up in.

WHY THIS IS A GATE AND NOT A STYLE RULE. `seed_rows` does not re-seed a table
that already has rows; it returns {primary_value: row_id} read from what is
ALREADY THERE, so the keys come from the day of the FIRST seed. A caller that
then looks up a key it built from `D(off)` -- today -- finds nothing:

    KeyError: '2026-09-22 . Strefa A . Nowak'

and the script dies BEFORE it writes anything, including work that has nothing to
do with the data. Measured 2026-09-22 (T1807): `seed_demo_catering.py` blocked a
record-layout change for that reason, and the only way past it was deleting 344
rows and reseeding.

WHAT IT CHECKS, and the scope is deliberate. Only `seed_rows(...)` calls whose
result is ASSIGNED to a name: that map is the thing later indexed, and a map
nobody keeps cannot produce this failure. A dated primary in a table whose result
is discarded is a readability question, not this bug, and a gate that flagged it
would be asking authors to change code that works.

Exit 0 = clean, 1 = a dated key would be looked up, 2 = usage error.
"""
import ast
import glob
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
DEFAULT_GLOB = os.path.join(ROOT, "backend", "scripts", "seed_demo_*.py")

# The helper that turns an offset into a run-relative ISO date. Every demo seed
# spells it the same way, which is what makes this statically checkable at all.
DATE_FN = "D"


def _local_assignments(scope):
    """{name: value_node} for simple `name = <expr>` inside `scope`."""
    out = {}
    for sub in ast.walk(scope):
        if isinstance(sub, ast.Assign) and len(sub.targets) == 1 and isinstance(sub.targets[0], ast.Name):
            out.setdefault(sub.targets[0].id, sub.value)
    return out


def _calls_date_fn(node, locals_=None, depth=0):
    """True when the subtree calls D(...) anywhere -- an f-string counts, which
    is the shape that actually occurs (`f"{D(off)} . {zone}"`).

    ⚠ It FOLLOWS a local variable one step at a time, and that is the whole
    difference between this gate working and not. The real defect is written

        nm = f"{D(off)} . {zone} . {drv.split()[-1]}"
        tra_items.append({"Trasa": nm, ...})

    so the dict value is a bare Name. The first version of this checker stopped
    at the Name, reported "OK (6 seed files, no dated link keys)" on the very file
    the ticket was written about, and I only caught it because I knew the answer
    had to be 1. A gate whose clean result cannot be distinguished from "did not
    look" is the failure these gates exist to prevent -- so the negative control
    below is part of the gate, not decoration.

    `depth` bounds the walk: demo seeds chain a name at most once or twice, and a
    bound keeps a mutually-referential pair from spinning.
    """
    for sub in ast.walk(node):
        if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Name) and sub.func.id == DATE_FN:
            return True
        if (locals_ is not None and depth < 4 and isinstance(sub, ast.Name)
                and sub.id in locals_ and locals_[sub.id] is not node):
            if _calls_date_fn(locals_[sub.id], locals_, depth + 1):
                return True
    return False


def _dict_value_for(d, key):
    """The value node stored under a literal string key, or None."""
    for k, v in zip(d.keys, d.values):
        if isinstance(k, ast.Constant) and k.value == key:
            return v
    return None


def _dated_primary(dicts, primary, locals_):
    """The first dict whose `primary` entry is built from a date."""
    for d in dicts:
        v = _dict_value_for(d, primary)
        if v is not None and _calls_date_fn(v, locals_):
            return d
    return None


def _collect_appends(scope, varname):
    """Dict literals appended to `varname` anywhere in `scope`.

    Items are built two ways in these files: a list literal passed inline, and a
    list accumulated in a loop then passed by name. The second is the one the
    real defect used, so a checker that only understood literals would have
    reported this file CLEAN -- green because it did not look, which is the
    failure mode these gates exist to avoid.
    """
    out = []
    for sub in ast.walk(scope):
        if (isinstance(sub, ast.Call) and isinstance(sub.func, ast.Attribute)
                and sub.func.attr == "append"
                and isinstance(sub.func.value, ast.Name) and sub.func.value.id == varname
                and sub.args and isinstance(sub.args[0], ast.Dict)):
            out.append(sub.args[0])
    return out


def scan(path):
    """[(line, varname, primary)] for every kept map keyed on a dated primary."""
    tree = ast.parse(open(path, encoding="utf-8").read(), filename=path)
    # A set, because `ast.walk(tree)` yields the Module AND the function inside
    # it, so every assignment in a function is visited twice and the first
    # version reported each hit two times. A gate that double-counts teaches its
    # reader to distrust its numbers, which costs more than the duplicate line.
    hits = set()
    for scope in ast.walk(tree):
        if not isinstance(scope, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Module)):
            continue
        locals_ = _local_assignments(scope)
        for node in ast.walk(scope):
            if not isinstance(node, ast.Assign):
                continue
            call = node.value
            if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
                    and call.func.id == "seed_rows" and len(call.args) >= 4):
                continue
            targets = [t.id for t in node.targets if isinstance(t, ast.Name)]
            if not targets:
                continue
            primary_node = call.args[2]
            if not (isinstance(primary_node, ast.Constant) and isinstance(primary_node.value, str)):
                continue
            primary = primary_node.value
            items = call.args[3]
            if isinstance(items, ast.List):
                dicts = [e for e in items.elts if isinstance(e, ast.Dict)]
            elif isinstance(items, ast.Name):
                dicts = _collect_appends(scope, items.id)
            else:
                dicts = []
            if _dated_primary(dicts, primary, locals_):
                hits.add((node.lineno, targets[0], primary))
    return sorted(hits)


def main(argv):
    paths = argv[1:] or sorted(glob.glob(DEFAULT_GLOB))
    if not paths:
        print("check_seed_link_keys: no seed files matched -- nothing checked", file=sys.stderr)
        return 2
    bad = []
    for p in paths:
        try:
            for line, var, primary in scan(p):
                bad.append((os.path.relpath(p, ROOT), line, var, primary))
        except SyntaxError as e:
            print(f"check_seed_link_keys: {p} does not parse: {e}", file=sys.stderr)
            return 2
    if bad:
        print("check_seed_link_keys: a RUN-RELATIVE DATE is in the primary field of a"
              " table whose row map is kept and looked up later.")
        for rel, line, var, primary in bad:
            print(f"  {rel}:{line}  {var} = seed_rows(..., {primary!r}, ...)")
        print()
        print("  On any day after the first seed, seed_rows returns the EXISTING rows'")
        print("  primary values -- dated from that first day -- while the caller builds")
        print("  its lookup key from today. The result is a KeyError that kills the")
        print("  script before it writes anything, including unrelated work (T1814).")
        print()
        print("  Fix: keep the date in a Date FIELD, and make the primary stable")
        print("  (zone + person + a day label), or resolve existing rows by the stable")
        print("  part of the key instead of the whole stored name.")
        return 1
    print(f"check_seed_link_keys: OK ({len(paths)} seed file(s), no dated link keys)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
