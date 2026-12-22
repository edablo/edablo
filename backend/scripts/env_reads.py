#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2357: every environment variable EDABLO reads, found in the code itself.

  python3 backend/scripts/env_reads.py          NAME  first place that reads it, sorted
  python3 backend/scripts/env_reads.py --md     the same as a Markdown table

Used by test_env_example.py (each name must be described in selfhosted/.env.example).
Python is read with `ast`, not with a regular expression, because a name is often not next
to os.environ: it sits in a module constant (ENV_KEY), in a tuple that is looped over, or is
passed to a small helper (`_env("X")`). A read whose name cannot be found that way is
returned as unresolved, so it is looked at instead of being missed."""
import ast
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_NAME = re.compile(r"^[A-Z][A-Z0-9_]{2,}$")


def _is_environ(n):
    return (isinstance(n, ast.Attribute) and n.attr == "environ") or (isinstance(n, ast.Name) and n.id == "environ")


def _key_node(n):
    """The expression naming the variable when `n` reads the environment, else None."""
    if isinstance(n, ast.Call) and n.args and isinstance(n.func, (ast.Attribute, ast.Name)):
        f = n.func
        if (f.attr if isinstance(f, ast.Attribute) else f.id) == "getenv":
            return n.args[0]
        if isinstance(f, ast.Attribute) and f.attr in ("get", "setdefault", "pop") and _is_environ(f.value):
            return n.args[0]
    if isinstance(n, ast.Subscript) and _is_environ(n.value):
        return n.slice
    if isinstance(n, ast.Compare) and len(n.comparators) == 1 and _is_environ(n.comparators[0]):
        return n.left
    return None


def _strings(n):
    """Every string a constant expression holds (a literal, or a tuple/list/set of them)."""
    if isinstance(n, ast.Constant) and isinstance(n.value, str):
        return [n.value]
    if isinstance(n, (ast.Tuple, ast.List, ast.Set)):
        return [s for e in n.elts for s in _strings(e)]
    return []


def python_reads(src):
    """(names {NAME: line}, prefixes {PREFIX: line}, unresolved [line]) of one module."""
    tree = ast.parse(src)
    consts = {}
    for n in tree.body:
        if isinstance(n, ast.Assign):
            for t in n.targets:
                if isinstance(t, ast.Name) and _strings(n.value):
                    consts[t.id] = _strings(n.value)
    names, prefixes, unresolved, helpers = {}, {}, [], {}

    def resolve(key, line, fn, loops):
        got = _strings(key)
        if not got and isinstance(key, ast.Name):
            got = loops.get(key.id) or consts.get(key.id) or []
            if not got and fn is not None:
                params = [a.arg for a in fn.args.args + fn.args.kwonlyargs]
                if key.id in params:
                    helpers[fn.name] = params.index(key.id)
                    return
        if not got and isinstance(key, ast.BinOp) and _strings(key.left):
            prefixes.setdefault(_strings(key.left)[0], line)
            return
        for g in got:
            names.setdefault(g, line)
        if not got:
            unresolved.append(line)

    def walk(n, fn, loops, visit):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            fn = n
        loops = dict(loops)
        pairs = [(n.target, n.iter)] if isinstance(n, ast.For) else \
            [(g.target, g.iter) for g in getattr(n, "generators", [])]
        for target, it in pairs:
            if not isinstance(target, ast.Name):
                # `for name, why in (("X", "..."), ...)`: the first element is the name
                first = target.elts[0] if isinstance(target, ast.Tuple) and target.elts else None
                rows = it.elts if isinstance(it, (ast.Tuple, ast.List)) else []
                if isinstance(first, ast.Name):
                    loops[first.id] = [s for r in rows if isinstance(r, ast.Tuple) and r.elts for s in _strings(r.elts[0])]
                continue
            loops[target.id] = _strings(it) or (consts.get(it.id) if isinstance(it, ast.Name) else None) or []
        visit(n, fn, loops)
        for c in ast.iter_child_nodes(n):
            walk(c, fn, loops, visit)

    def direct(n, fn, loops):
        key = _key_node(n)
        if key is not None:
            resolve(key, n.lineno, fn, loops)

    def through_helper(n, fn, loops):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in helpers:
            i = helpers[n.func.id]
            if i < len(n.args):
                resolve(n.args[i], n.lineno, fn, loops)

    walk(tree, None, {}, direct)
    before = -1
    while before != len(helpers):      # a helper may call a helper
        before = len(helpers)
        walk(tree, None, {}, through_helper)
    return ({k: v for k, v in names.items() if _NAME.match(k)}, prefixes, sorted(set(unresolved)))


def _read(p):
    with open(os.path.join(ROOT, p), encoding="utf-8") as f:
        return f.read()


def shipped_python():
    """The Python the image carries: auth.py, config.py, backend/ and the scripts that
    .dockerignore lets in. The rest of backend/scripts is developer tooling."""
    allowed = set(re.findall(r"^!backend/scripts/(\S+\.py)$", _read(".dockerignore"), re.M))
    out = ["auth.py", "config.py"]
    for d, dirs, fs in os.walk(os.path.join(ROOT, "backend")):
        dirs[:] = [x for x in dirs if x not in ("__pycache__", "node_modules")]
        rel = os.path.relpath(d, ROOT)
        for f in fs:
            if f.endswith(".py") and (not rel.startswith("backend/scripts") or f in allowed):
                out.append(os.path.join(rel, f))
    return sorted(out)


def shell_reads(src):
    return re.findall(r"(?<!\$)\$\{([A-Z][A-Z0-9_]+)[:}\-?]", src)


def collect():
    """({NAME: "file:line"}, ["file:line" that could not be resolved])."""
    found, odd = {}, []
    for p in shipped_python():
        names, prefixes, unresolved = python_reads(_read(p))
        for k, line in {**names, **prefixes}.items():
            found.setdefault(k, f"{p}:{line}")
        odd += [f"{p}:{line}" for line in unresolved]
    for p in ("selfhosted/docker-compose.yml", "selfhosted/entrypoint.sh"):
        for n, line in enumerate(_read(p).split("\n"), 1):
            if not line.lstrip().startswith("#"):
                for k in shell_reads(line):
                    found.setdefault(k, f"{p}:{n}")
    front = ["frontend/vite.config.js"]
    for d, _, fs in os.walk(os.path.join(ROOT, "frontend/src")):
        front += [os.path.relpath(os.path.join(d, f), ROOT) for f in fs if f.endswith((".js", ".jsx"))]
    for p in sorted(front):
        for n, line in enumerate(_read(p).split("\n"), 1):
            for k in re.findall(r"(?:import\.meta\.env\??|process\.env)\.([A-Z][A-Z0-9_]+)", line):
                found.setdefault(k, f"{p}:{n}")
    return found, odd


if __name__ == "__main__":
    reads, left = collect()
    for name in sorted(reads):
        print(f"| `{name}` | {reads[name]} |" if "--md" in sys.argv else f"{name:34} {reads[name]}")
    for place in left:
        print("UNRESOLVED", place, file=sys.stderr)
    sys.exit(1 if left else 0)
