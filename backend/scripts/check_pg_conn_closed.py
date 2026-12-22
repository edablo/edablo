#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2345: a connection taken from pg_connect() must be given back on EVERY path.

`conn = pg_connect(); ...execute...; conn.close()` leaks the connection the first
time execute raises: the slot stays checked out, in an aborted transaction, and
PG_POOL_MAX such errors turn the whole panel into 503.

Accepted shapes for a factory call (pg_connect, _conn, ...):
  with closing(pg_connect(...)) as conn:          # preferred
  conn = pg_connect(...)  +  try: ... finally: conn.close()
  return pg_connect(...)                          # the wrapper's caller owns it
`with pg_connect() as conn` is NOT one of them: it ends the transaction only.

A connection whose lifetime is deliberately longer than the function (a lock
holder) carries `# conn-ok: <reason>` on the line of the call.

  python3 backend/scripts/check_pg_conn_closed.py [--root DIR]
"""
import argparse, ast, pathlib, re, sys

FACTORIES = {"pg_connect", "_pg_connect", "_pgc", "_conn", "_connect", "_direct_connect"}
MARKER = re.compile(r"#\s*conn-ok:\s*\S")
SKIP = re.compile(r"(^|/)test_[^/]*\.py$")


def _name(func):
    return getattr(func, "id", getattr(func, "attr", None))


def _closes(stmts, var):
    for s in stmts:
        for n in ast.walk(s):
            if (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                    and n.func.attr == "close" and getattr(n.func.value, "id", None) == var):
                return True
    return False


def _only_leaves(node):
    """A try whose every handler leaves the function (acquire-or-bail)."""
    return (isinstance(node, ast.Try) and not node.finalbody and node.handlers and
            all(isinstance(h.body[-1], (ast.Return, ast.Raise, ast.Continue)) for h in node.handlers))


def _trivial(stmt, var):
    """`conn.autocommit = False` between the checkout and its try."""
    return (isinstance(stmt, ast.Assign) and isinstance(stmt.value, ast.Constant) and
            all(getattr(getattr(t, "value", None), "id", None) == var for t in stmt.targets))


def _guarded(assign, var, parents):
    node = assign
    while node in parents and not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        up = parents[node]
        if isinstance(node, ast.Try) and _closes(node.finalbody, var):
            return True
        for field in ("body", "orelse", "finalbody"):
            stmts = getattr(up, field, None)
            if not (isinstance(stmts, list) and node in stmts):
                continue
            acquired_here = node is assign or (_only_leaves(node) and node.body[-1] is assign)
            j = stmts.index(node) + 1
            while acquired_here and j < len(stmts) and _trivial(stmts[j], var):
                j += 1
            if acquired_here and j < len(stmts):
                nxt = stmts[j]
                if isinstance(nxt, ast.Try) and _closes(nxt.finalbody, var):
                    return True
        node = up
    return False


def violations(source, path="<src>"):
    tree = ast.parse(source, path)
    lines = source.split("\n")
    parents = {c: n for n in ast.walk(tree) for c in ast.iter_child_nodes(n)}
    out = []
    for call in ast.walk(tree):
        if not (isinstance(call, ast.Call) and _name(call.func) in FACTORIES):
            continue
        if MARKER.search(lines[call.lineno - 1]):
            continue
        up = parents[call]
        if isinstance(up, ast.Return) or (isinstance(up, ast.Call) and _name(up.func) == "closing"):
            continue
        if isinstance(up, (ast.IfExp, ast.BoolOp)):
            up = parents[up]
        if (isinstance(up, ast.Assign) and isinstance(up.targets[0], ast.Name)
                and _guarded(up, up.targets[0].id, parents)):
            continue
        out.append((call.lineno, lines[call.lineno - 1].strip()))
    return sorted(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(pathlib.Path(__file__).resolve().parents[2]))
    ap.add_argument("files", nargs="*", help="ignored: the whole backend is always scanned")
    root = pathlib.Path(ap.parse_args().root)
    paths = sorted(p for p in (root / "backend").rglob("*.py") if not SKIP.search(p.as_posix()))
    if not paths:
        print(f"check_pg_conn_closed: nothing to scan under {root}/backend", file=sys.stderr)
        return 2
    bad = 0
    for p in paths:
        for line, text in violations(p.read_text(encoding="utf-8"), str(p)):
            bad += 1
            print(f"{p.relative_to(root)}:{line}: connection not closed on the error path: {text}")
    if bad:
        print("Use `with closing(pg_connect(...)) as conn:` (T2345), or `# conn-ok: <reason>`.")
        return 1
    print(f"check_pg_conn_closed: OK ({len(paths)} files)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
