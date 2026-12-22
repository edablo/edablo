#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Gate (T2513): a number that arrives in a request is not read with a bare int().

`int(table_id)` on "abc" raises ValueError, and the caller gets a 500 (and we get a
tracker issue) for what is a wrong request. tenant_ids.request_int answers 422.

Flagged: int(X) where X comes from a request, in a route handler or in any function
that takes a `body`, unless a `try` around it catches ValueError. "Comes from a
request" = a handler parameter that is not already a number and not Depends(), or a
local name built from one.

Not a request number after all? `# int-ok: <reason>` on the line or the one above.

  python3 backend/scripts/check_request_int.py [--root R] [files...]
With files named only those block; anything else is printed as context.
"""
import ast
import os
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
MARKER = "int-ok:"
_ROUTES = {"get", "post", "put", "patch", "delete", "api_route"}
_CATCH = {"ValueError", "Exception", "BaseException"}
_SAFE_TYPES = {"int", "float", "bool"}
# The only plain calls that hand their argument on as it came. Any other function (a
# database read, request_int itself) returns a value of its own.
_PASS_CALLS = {"str", "list", "set", "tuple", "dict", "sorted", "reversed", "enumerate", "zip", "getattr"}


def _is_route(fn):
    for d in fn.decorator_list:
        if isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.func.attr in _ROUTES:
            return True
    return False


def _call_name(node):
    return getattr(node.func, "id", None) or getattr(node.func, "attr", None)


def _models(tree):
    """{class: fields declared as a number} of the pydantic bodies in this file."""
    out = {}
    for c in ast.walk(tree):
        if isinstance(c, ast.ClassDef):
            out[c.name] = {a.target.id for a in c.body if isinstance(a, ast.AnnAssign)
                           and isinstance(a.target, ast.Name) and _is_number(ast.unparse(a.annotation))}
    return out


def _is_number(ann):
    parts = {p.strip() for p in ann.replace("Optional[", "").replace("List[", "").replace("list[", "")
             .replace("]", "").split("|")}
    return bool(parts - {"None"}) and parts <= _SAFE_TYPES | {"None"}


def _sources(fn, models):
    """Parameters that carry request text."""
    a = fn.args
    pos = a.posonlyargs + a.args
    pairs = list(zip(pos[len(pos) - len(a.defaults):], a.defaults)) + list(zip(a.kwonlyargs, a.kw_defaults))
    defaults = {p.arg: d for p, d in pairs}
    route, out = _is_route(fn), set()
    for p in pos + a.kwonlyargs:
        d = defaults.get(p.arg)
        if isinstance(d, ast.Call) and _call_name(d) == "Depends":
            continue
        ann = ast.unparse(p.annotation) if p.annotation else ""
        if ann and _is_number(ann):
            continue
        if ann in ("Request", "Response", "BackgroundTasks", "UploadFile"):
            continue
        if route or p.arg == "body":
            out.add(p.arg)
            out |= {"#%s.%s" % (p.arg, f) for f in models.get(ann, ())}
    return out


def _tainted(node, names):
    """Does this expression carry request text? `names` holds plain names and, for a
    pydantic body, "req.field" of the fields declared as numbers (those are checked)."""
    if isinstance(node, ast.Call):
        if isinstance(node.func, ast.Attribute):          # body.get(..), text.strip(): a method OF the value
            return _tainted(node.func.value, names)
        return _call_name(node) in _PASS_CALLS and any(_tainted(a, names) for a in node.args)
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) \
            and "#%s.%s" % (node.value.id, node.attr) in names:
        return False
    if isinstance(node, ast.Name):
        return node.id in names
    if isinstance(node, (ast.Compare, ast.Lambda)):
        return False
    return any(_tainted(c, names) for c in ast.iter_child_nodes(node))


def _targets(node):
    return {n.id for n in ast.walk(node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}


def _taint_names(fn, models):
    names = _sources(fn, models)
    if not names:
        return names
    while True:
        before = len(names)
        for n in ast.walk(fn):
            if isinstance(n, ast.Assign) and _tainted(n.value, names):
                for t in n.targets:
                    names |= _targets(t)
            elif isinstance(n, (ast.For, ast.comprehension)) and _tainted(n.iter, names):
                names |= _targets(n.target)
            elif isinstance(n, ast.NamedExpr) and _tainted(n.value, names):
                names |= _targets(n.target)
        if len(names) == before:
            return names


def _catches(handler):
    t = handler.type
    if t is None:
        return True
    return any(getattr(e, "id", "") in _CATCH for e in (t.elts if isinstance(t, ast.Tuple) else [t]))


def _guarded(fn):
    """Every node inside a try that turns a ValueError into something else."""
    out = set()
    for n in ast.walk(fn):
        if isinstance(n, ast.Try) and any(_catches(h) for h in n.handlers):
            for st in n.body:
                out |= {id(x) for x in ast.walk(st)}
    return out


def scan(source):
    """[(line, function, expression)]"""
    lines, hits, tree = source.splitlines(), {}, ast.parse(source)
    models = _models(tree)
    for fn in ast.walk(tree):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        names = _taint_names(fn, models)
        if not names:
            continue
        guarded = _guarded(fn)
        for n in ast.walk(fn):
            if not (isinstance(n, ast.Call) and getattr(n.func, "id", None) == "int" and n.args):
                continue
            if id(n) in guarded or not _tainted(n.args[0], names):
                continue
            near = " ".join(lines[max(0, n.lineno - 2):n.lineno])
            if MARKER not in near:
                hits[n.lineno, n.col_offset] = (n.lineno, fn.name, ast.unparse(n))
    return [hits[k] for k in sorted(hits)]


def main(argv):
    root = os.path.dirname(os.path.dirname(HERE))
    if "--root" in argv:
        i = argv.index("--root")
        root = os.path.realpath(argv[i + 1])
        del argv[i:i + 2]
    backend = os.path.join(root, "backend")
    if not os.path.isdir(backend):
        print("no backend/ under %s -- nothing checked" % root)
        return 2
    named = {os.path.realpath(f if os.path.isabs(f) else os.path.join(root, f)) for f in argv}
    files = sorted(f for f in os.listdir(backend) if f.endswith(".py"))
    if not files:
        print("check_request_int: no backend files under %s" % root)
        return 2
    bad = 0
    for f in files:
        path = os.path.join(backend, f)
        with open(path, encoding="utf-8") as fh:
            hits = scan(fh.read())
        for line, fn, expr in hits:
            blocks = not named or os.path.realpath(path) in named
            bad += blocks
            print("%s backend/%s:%d %s(): %s" % ("FAIL" if blocks else "note", f, line, fn, expr))
    if bad:
        print("check_request_int: %d bare int() on a request value -- a wrong number answers 500. Use "
              "tenant_ids.request_int (422), or `# int-ok: <reason>` when it cannot be text." % bad)
        return 1
    print("check_request_int: OK (%d files in %s)" % (len(files), backend))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
