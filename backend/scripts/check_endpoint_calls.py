#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T1111/T1117 + T1158 -- how a decorated route may NOT be called in-process.

Two rules, one scanner, because both need the same hard part: deciding that a
bare name really is the route, by IMPORT rather than by name.

  1. (T1111/T1117) It may not be called POSITIONALLY.
  2. (T1158) It may not be called with a parameter LEFT TO its FastAPI default.

Rule 2 is the quieter one. An omitted argument does not reach the function as
None -- it reaches it as the `Query(None)` OBJECT, which is truthy, so

    if hostTable and hostRow and linkField:      # true for every in-process call
        require_table_in_tenant(hostTable, ...)  # int(Query) -> TypeError

takes the wrong branch and blows up a floor below, in a place that looks
unrelated and is often swallowed into "no data". Measured three times: the pivot
export (T1111), the section stat rule (T1076) and every printed stat tile (T797,
where the screen showed the number and the PDF showed "Value unavailable").

WHY THE MATCHER IS THE FEATURE. T1158's audit matched 5 in-process calls by name
and 3 of them were wrong, each differently: `stream()` in router_webhook.py is a
local generator nested in a handler that happens to share an endpoint's name, and
`schema_diff` exists twice -- as a route in router_recovery.py and as an ordinary
helper in schema_restore.py, and it is the helper that gets called. A gate with
that false-alarm rate is silenced by its third run, so binding by import is not
an implementation detail, it is the condition for anyone trusting it.

KNOWN BLIND SPOT, deliberate: a call made through `**kwargs` is skipped, because
what it passes cannot be read from the source. `pdf_render.py` has one
(the T1076 section rule) -- it is covered at RUNTIME by
backend/scripts/test_stat_endpoint_call_signature.py, which drives the real entry
points with a stub that rejects any argument still carrying a Param object. The
two mechanisms are complementary; neither replaces the other.

Rule 1, in the words of the incident that produced it:

A decorated endpoint's parameter list is not an ordinary signature: it belongs to
FastAPI, which fills it from the request (Body, Depends, Request). Anyone may add
a parameter to it, at ANY position, because from the HTTP side the order carries
no meaning. Every in-process caller that passes arguments positionally is a bet
that nobody ever will.

That bet has already been lost once. T1101 inserted `request: Request` as the
SECOND parameter of pivot_aggregate and chart_aggregate to carry the reader's
collation locale. Three callers kept passing (table_id, body, current), so `body`
landed on the `request` slot and request.headers raised

    AttributeError: 'dict' object has no attribute 'headers'

which shipped as an HTTP 500 on pivot export and as a "Pivot could not be
rendered" placeholder in every PDF -- one edit, three broken features, none of
them visible in the diff that caused it.

T1111 shipped this gate narrowed to that exact failure: routes taking a Request.
T1117 removed the narrowing after clearing the inventory, because "has a Request
today" is not a property of the route -- it is a property of the last person who
edited it. The dangerous form is the positional call itself, so that is what is
checked now.

Two accepted fixes, and the choice is worth making case by case:

  a. Pass every argument by KEYWORD. Cheapest. A new required parameter then
     fails LOUDLY at the call site instead of shifting the rest along.

  b. Split the route: a plain `_thing(...)` holding the logic, the decorated
     route a thin skin that resolves request-scoped values and delegates.
     Worth it where the route genuinely needs request state (headers, client IP)
     an internal caller cannot supply.

        @router.post('/api/.../pivot-aggregate')
        def pivot_aggregate(table_id, request, body=Body(...), current=Depends(...)):
            return _pivot_aggregate(table_id, body, current, locale_from_headers(...))

        def _pivot_aggregate(table_id, body, current, loc):   # callers use this
            ...

WHAT COUNTS AS A CALL TO A ROUTE. Bare names only (`obj.method()` is somebody
else's method that happens to share a name), AND the name has to be BOUND to that
route in the calling module -- either the module defines the route itself, or it
imports the name from the module that does. Without that second half the wide run
is full of confident nonsense: `notif_email.get_prefs(tid, login)` is a plain
helper in its own file, unrelated to the `get_prefs` route in
router_notifications, and `router_rawdata` calls `list_snapshots` imported from
snapshot_manager, not the route of that name in router_snapshot. Four of the
twelve hits in T1117's first wide run were of this kind. A gate that demands
edits to correct code is a gate somebody comments out.

Escape hatch, on the call line:  # noqa: endpoint-call

Pure AST scan: no imports from the app, no DB, so it runs as a pre-eslint gate
exactly like check_collation and check_palette_sync.

    python3 backend/scripts/check_endpoint_calls.py            # exit 1 on a violation
    python3 backend/scripts/check_endpoint_calls.py <root>     # scan <root>/backend (tests)
"""
import ast
import re
import sys
from pathlib import Path

import gate_root   # T1561
ROOT = Path(gate_root.root_from_argv(Path(__file__).resolve().parents[2]))

_NOQA = re.compile(r'noqa:\s*endpoint-call')
_NOQA_DEFAULT = re.compile(r'noqa:\s*endpoint-default')

# T1158: the factories whose product is a fastapi.params.Param. A parameter left
# to one of these does NOT arrive as None in an in-process call -- it arrives as
# the Param OBJECT, which is truthy, so `if hostTable:` takes the wrong branch and
# the failure surfaces a floor below, often swallowed into "no data". Depends is
# deliberately absent: it is a different class, and a missing `current` fails
# loudly and immediately rather than silently.
_PARAM_FACTORIES = ('Query', 'Body', 'Path', 'Header', 'Cookie', 'Form', 'File')

# @router.post(...) / @app.get(...) / @some_router.put(...)
_HTTP_METHODS = ('get', 'post', 'put', 'patch', 'delete', 'head', 'options')


def _is_route_decorator(dec):
    """True for @<anything>.<http method>(...) -- the shape every route here uses.
    Deliberately not matched on the router's NAME: a new module is free to call
    its router something else, and a gate that misses it is worse than none."""
    call = dec.func if isinstance(dec, ast.Call) else dec
    return isinstance(call, ast.Attribute) and call.attr in _HTTP_METHODS


def _py_files(root):
    be = root / 'backend'
    for p in sorted(be.rglob('*.py')):
        if 'scripts' in p.relative_to(root).parts:
            continue
        yield p


def _param_defaults(node):
    """(ordered parameter names, {name: factory}) for the params of a route whose
    default is a FastAPI Param factory. Positional-only and *args/**kwargs are not
    part of the question: only named parameters can be silently omitted."""
    a = node.args
    names = [x.arg for x in (a.posonlyargs + a.args)] + [x.arg for x in a.kwonlyargs]
    param_defaults = {}
    plain = a.posonlyargs + a.args
    for arg, dflt in zip(plain[len(plain) - len(a.defaults):], a.defaults):
        f = dflt.func if isinstance(dflt, ast.Call) else None
        fname = f.id if isinstance(f, ast.Name) else (f.attr if isinstance(f, ast.Attribute) else None)
        if fname in _PARAM_FACTORIES:
            param_defaults[arg.arg] = fname
    for arg, dflt in zip(a.kwonlyargs, a.kw_defaults):
        f = dflt.func if isinstance(dflt, ast.Call) else None
        fname = f.id if isinstance(f, ast.Name) else (f.attr if isinstance(f, ast.Attribute) else None)
        if fname in _PARAM_FACTORIES:
            param_defaults[arg.arg] = fname
    return names, param_defaults


def _route_defs(trees, root):
    """name -> {module stem: (where, params, param_defaults)} for every decorated
    route in the tree.

    Keyed by module too, because the name alone does not identify a function:
    the resolution below has to know WHICH module a bare name would have to come
    from before it may call that name a call to a route."""
    found = {}
    for path, tree in trees:
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if any(_is_route_decorator(d) for d in node.decorator_list):
                    where = '%s:%d' % (path.relative_to(root), node.lineno)
                    names, pd = _param_defaults(node)
                    found.setdefault(node.name, {})[path.stem] = (where, names, pd)
    return found


def _route_bindings(path, tree, routes):
    """local name -> (where, params, param_defaults): routes THIS module can reach
    by bare name.

    Two ways a bare name reaches a route, and there is no third: the module
    defines the route itself, or it imports the name from the module that does
    (at module level or inside a function -- both are how this codebase breaks
    import cycles). Anything else with a matching name is a different function.
    """
    bound = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            rec = routes.get(node.name, {}).get(path.stem)
            if rec:
                bound[node.name] = rec
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            src = node.module.split('.')[-1]           # .router_stat / backend.router_stat
            for alias in node.names:
                rec = routes.get(alias.name, {}).get(src)
                if rec:
                    bound[alias.asname or alias.name] = rec
    return bound


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    # T1668: the positional argument is a ROOT, not a file -- and until now every
    # way of getting that wrong ended in a SILENT zero. Measured on this gate:
    #     check_endpoint_calls.py /nonexistent/path   -> rc 0, no output
    #     check_endpoint_calls.py --root /tmp         -> rc 0, no output
    #     check_endpoint_calls.py <a .py file>        -> rc 0, no output
    # while the two real callers (edablo-lint, ci.yml) pass no arguments at all,
    # so the production path was never wrong -- only every attempt to narrow or
    # re-point the gate was, and it answered "clean" each time. The finder hit
    # exactly that: a path handed in expecting a narrow mode came back in 0,13 s
    # instead of 5,17 s and was recorded as "it has a working narrow mode". The
    # gate was fast because it was BLIND.
    #
    # Refusal is rc 2, the convention gate_root already uses for a caller error
    # (`--root` with no path), and deliberately not rc 1: 1 means "I looked and
    # found problems", 2 means "I could not look". Collapsing those is how a
    # broken invocation reads as a clean tree.
    root = Path(argv[0]).resolve() if argv else ROOT
    if argv and Path(argv[0]).is_file():
        print('check_endpoint_calls: %s is a FILE; this gate takes a ROOT to scan '
              '(it walks <root>/backend). A file argument silently became the root '
              'before T1668.' % argv[0], file=sys.stderr)
        return 2
    if not (root / 'backend').is_dir():
        print('check_endpoint_calls: no backend/ under %s -- that is not a repo '
              'tree, so there is nothing to check. Refusing rather than reporting '
              'a clean run.' % root, file=sys.stderr)
        return 2

    trees, lines = [], {}
    for p in _py_files(root):
        text = p.read_text(encoding='utf-8', errors='replace')
        try:
            trees.append((p, ast.parse(text)))
        except SyntaxError as exc:                  # py_compile is the gate for this
            print('check_endpoint_calls: cannot parse %s: %s' % (p.relative_to(root), exc))
            return 1
        lines[p] = text.splitlines()

    routes = _route_defs(trees, root)
    if not routes:
        # T1668: this was `return 0`, in silence. "No routes under this root" and
        # "this tree is clean" are different answers and only one of them is
        # good news; a gate that cannot tell them apart is green for the wrong
        # reason. The root is named because that is almost always the mistake.
        print('check_endpoint_calls: found NO routes under %s -- is the root '
              'right? Refusing rather than reporting a clean run.' % root,
              file=sys.stderr)
        return 2

    problems = []      # positional calls (T1111/T1117)
    omissions = []     # T1158: parameters left to a Param default
    for path, tree in trees:
        bound = _route_bindings(path, tree, routes)
        if not bound:
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            if not isinstance(node.func, ast.Name) or node.func.id not in bound:
                continue
            where, params, param_defaults = bound[node.func.id]
            src = lines[path][node.lineno - 1] if node.lineno <= len(lines[path]) else ''
            if node.args and not _NOQA.search(src):
                problems.append((path, node.lineno, node.func.id, where))
            if not param_defaults or _NOQA_DEFAULT.search(src):
                continue
            # A **spread hides what is passed; a gate that guesses there would cry
            # wolf, and a gate people distrust is worse than none (T1158).
            if any(k.arg is None for k in node.keywords):
                continue
            passed = set(params[:len(node.args)]) | {k.arg for k in node.keywords if k.arg}
            missing = [p for p in params if p not in passed and p != 'current']
            hit = [(p, param_defaults[p]) for p in missing if p in param_defaults]
            if hit:
                omissions.append((path, node.lineno, node.func.id, where, hit))

    if not problems and not omissions:
        print('check_endpoint_calls: OK (no positional or defaulted in-process route calls)' + gate_root.tag(ROOT))
        return 0

    if problems:
        print('check_endpoint_calls: a route may not be called positionally in-process.')
        print('  Its parameter list belongs to FastAPI, so a parameter can appear at any')
        print('  position -- and the caller has no way to know when one does.')
        for path, n, name, where in sorted(problems, key=lambda t: (str(t[0]), t[1])):
            print('  %s:%d: positional call to %s(), a route defined at %s' % (path.relative_to(root), n, name, where))
            print('      -> pass every argument by keyword, or call a plain-function core')
            print('         (_%s), or mark the line # noqa: endpoint-call' % name)

    if omissions:
        print('check_endpoint_calls: an in-process call may not leave a FastAPI parameter to its default.')
        print('  The omitted argument does NOT arrive as None -- it arrives as the Query()/Body()')
        print('  OBJECT, which is truthy, so the wrong branch runs and the failure surfaces a')
        print('  floor below (T797 printed every stat tile as "Value unavailable" this way).')
        for path, n, name, where, hit in sorted(omissions, key=lambda t: (str(t[0]), t[1])):
            args = ', '.join('%s=%s(...)' % (p, f) for p, f in hit)
            print('  %s:%d: call to %s() leaves %s -- route defined at %s'
                  % (path.relative_to(root), n, name, args, where))
            print('      -> pass it explicitly (None is what you almost certainly mean), or call a')
            print('         plain-function core (_%s), or mark the line # noqa: endpoint-default' % name)
    return 1


if __name__ == '__main__':
    sys.exit(main())
