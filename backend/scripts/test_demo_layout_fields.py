#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""test_demo_layout_fields.py -- T1807

Every field name a demo seed puts in a record layout -- or, since T1810, in a
record create-form and its `required` list -- must be a field that the SAME seed
declares on that table.

Why a gate rather than care: the seeds address fields by their Polish NAME and
`fk()` resolves the name against the live schema, so a typo -- "Wartosc netto"
for "Wartość netto", "Data" for "Data wydania" -- raises KeyError in the middle
of a production seed run, after tables and rows have already been written. The
names are long, accented and near-duplicates across six verticals, which is
exactly the shape that survives review and fails at runtime.

It is a STATIC check on purpose: it reads the seed sources with `ast` and needs
neither Baserow nor the data volume, so it runs in CI and on a development machine that
cannot reach the production host.

Not covered, and deliberately: whether the table in Baserow still carries the
field the seed declares. That is a question about live schema drift, and it has
an owner already -- `ensure_table` resolves against the live schema on every run.
"""
import ast
import glob
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SEEDS = os.path.join(ROOT, "backend", "scripts", "seed_demo_*.py")


def declared_fields(tree):
    """{table var: {field names}} from ensure_table(app, by, NAME, PRIMARY, [...]).

    The primary counts as a field: layouts put it first, and it is passed as its
    own argument rather than inside the list."""
    out = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign):
            continue
        call = node.value
        if not (isinstance(call, ast.Call) and getattr(call.func, "id", "") == "ensure_table"):
            continue
        target = node.targets[0]
        if not isinstance(target, ast.Tuple) or len(call.args) < 5:
            continue
        tvar = getattr(target.elts[0], "id", None)
        if not tvar:
            continue
        names = set()
        if isinstance(call.args[3], ast.Constant):
            names.add(call.args[3].value)
        if isinstance(call.args[4], (ast.List, ast.Tuple)):
            for entry in call.args[4].elts:
                if (isinstance(entry, ast.Tuple) and entry.elts
                        and isinstance(entry.elts[0], ast.Constant)):
                    names.add(entry.elts[0].value)
        out[tvar] = names
    out_by_name = named_table_fields(tree)
    for tname, names in out_by_name.items():
        out.setdefault(tname, set()).update(names)
    # T2350: a self-link cannot be in the list that creates its own table, so a seed
    # adds it afterwards: ensure_fields(t_x, [("Name", body), ...] + computed)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or len(node.args) < 2:
            continue
        if getattr(node.func, "attr", getattr(node.func, "id", "")) != "ensure_fields":
            continue
        specs = node.args[1]
        if isinstance(specs, ast.BinOp):
            specs = specs.left
        for entry in getattr(specs, "elts", []):
            if (isinstance(entry, ast.Tuple) and entry.elts
                    and isinstance(entry.elts[0], ast.Constant)):
                out.setdefault(getattr(node.args[0], "id", "?"), set()).add(entry.elts[0].value)
    return out


def _table_key(node, consts):
    """`T["Bookings"]` or `T[B]` (B bound to "Bookings") -> "Bookings"; anything else -> None."""
    if not isinstance(node, ast.Subscript):
        return None
    key = node.slice
    if isinstance(key, ast.Constant) and isinstance(key.value, str):
        return key.value
    if isinstance(key, ast.Name):
        return consts.get(key.id)
    return None


def name_constants(tree):
    """{NAME: "string"} from `B = "Bookings"` and `B, E = "Bookings", "Equipment"` (T2396)."""
    out = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        tgt, val = node.targets[0], node.value
        pairs = (zip(tgt.elts, val.elts) if isinstance(tgt, ast.Tuple) and isinstance(val, ast.Tuple)
                 else [(tgt, val)])
        for t, v in pairs:
            if isinstance(t, ast.Name) and isinstance(v, ast.Constant) and isinstance(v.value, str):
                out[t.id] = v.value
    return out


def named_table_fields(tree):
    """T2396: seeds that declare by table NAME (seed_demo_northfield) --
    tbl("Bookings", "Number", [(field, ...), ...]), computed(T["Bookings"], [(field, ...)]),
    own_text(T["Deliveries"], field) and L(T["A"], field, T["B"], reverse field).
    Keyed by the table name; a layout written as record_layout(T[B], ...) resolves to it."""
    consts, out = name_constants(tree), {}

    def add(tname, *names):
        if tname:
            out.setdefault(tname, set()).update(n for n in names if isinstance(n, str))

    def listed(node):
        return [e.elts[0].value for e in getattr(node, "elts", [])
                if isinstance(e, ast.Tuple) and e.elts and isinstance(e.elts[0], ast.Constant)]

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        fn, a = getattr(node.func, "id", ""), node.args
        const = lambda i: a[i].value if len(a) > i and isinstance(a[i], ast.Constant) else None
        if fn == "tbl" and len(a) >= 3 and const(0):
            add(const(0), const(1), *listed(a[2]))
        elif fn == "computed" and len(a) >= 2:
            add(_table_key(a[0], consts), *listed(a[1]))
        elif fn == "own_text" and len(a) >= 2:
            add(_table_key(a[0], consts), const(1))
        elif fn in ("L", "link_named") and len(a) >= 4:
            add(_table_key(a[0], consts), const(1))
            add(_table_key(a[2], consts), const(3))
    return out


def base_seeds(tree):
    """Other seed_demo_* modules this seed imports (T2024: seed_demo_ux builds on
    seed_demo_rental and takes its tables as `t_rez = T["rez"]`). Their
    declarations are the BASE for this seed's tables -- the check stays the same
    (every name must be declared), it just knows where an inherited table was
    declared instead of calling it "table not found"."""
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out += [a.name for a in node.names if a.name.startswith("seed_demo_")]
        elif isinstance(node, ast.ImportFrom) and (node.module or "").startswith("seed_demo_"):
            out.append(node.module)
    return out


def declared_with_bases(tree, seed_dir, _seen=None):
    """declared_fields of this seed merged over those of the seeds it imports
    (recursively; a cycle or a missing file contributes nothing)."""
    seen = set(_seen or ())
    merged = {}
    for mod in base_seeds(tree):
        path = os.path.join(seed_dir, mod + ".py")
        if mod in seen or not os.path.isfile(path):
            continue
        seen.add(mod)
        base = declared_with_bases(ast.parse(open(path, encoding="utf-8").read()), seed_dir, seen)
        for tvar, names in base.items():
            merged.setdefault(tvar, set()).update(names)
    for tvar, names in declared_fields(tree).items():
        merged.setdefault(tvar, set()).update(names)
    return merged


BUILDERS = ("record_layout", "record_form")   # T1810: a form has the layout shape


def layout_field_names(tree):
    """[(table var, field name)] from
    record_layout(t_x, f_x, [(section title, [(field name, width[, height]), ...])])
    and record_form(t_x, f_x, <same>, name, required=(field name, ...))"""
    uses, consts = [], name_constants(tree)
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and getattr(node.func, "id", "") in BUILDERS):
            continue
        if len(node.args) < 3:
            continue
        tvar = getattr(node.args[0], "id", None) or _table_key(node.args[0], consts) or "?"
        for section in getattr(node.args[2], "elts", []):
            if not (isinstance(section, ast.Tuple) and len(section.elts) == 2):
                continue
            for item in getattr(section.elts[1], "elts", []):
                if (isinstance(item, ast.Tuple) and item.elts
                        and isinstance(item.elts[0], ast.Constant)):
                    uses.append((tvar, item.elts[0].value))
        for kw in node.keywords:
            if kw.arg == "required":
                for el in getattr(kw.value, "elts", []):
                    if isinstance(el, ast.Constant):
                        uses.append((tvar, el.value))
    return uses


def main():
    paths = sorted(glob.glob(SEEDS))
    if not paths:
        print("FAIL  no seed_demo_*.py found under backend/scripts")
        return 1
    failed = 0
    checked = 0
    for path in paths:
        name = os.path.basename(path)
        tree = ast.parse(open(path, encoding="utf-8").read())
        fields = declared_with_bases(tree, os.path.dirname(path))
        uses = layout_field_names(tree)
        if not uses:
            print("ok    %-28s no record layout" % name)
            continue
        checked += 1
        missing = [(t, n) for t, n in uses if n not in fields.get(t, set())]
        if missing:
            failed += 1
            print("FAIL  %-28s %d field name(s) the seed never declares:" % (name, len(missing)))
            for tvar, fname in missing:
                known = ", ".join(sorted(fields.get(tvar, []))) or "(table not found)"
                print("        %s -> %r; declared: %s" % (tvar, fname, known))
        else:
            print("ok    %-28s %d field refs across %d table(s)"
                  % (name, len(uses), len({t for t, _ in uses})))
    print("\n%d passed, %d failed" % (checked - failed, failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
