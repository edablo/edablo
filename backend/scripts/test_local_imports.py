#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Every name imported from another backend module exists there.

An import inside a function runs only when the function does, so a name that moved
to another module breaks one feature at run time and nothing at start: the pivot
XLSX export was dead for five days that way. Reads the source only, imports nothing.
  python3 backend/scripts/test_local_imports.py
"""
import ast
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def defined(tree):
    """Names a module binds anywhere, and whether the answer is open (star import, __getattr__)."""
    out, is_open = set(), False
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            out.add(n.name)
        elif isinstance(n, (ast.Import, ast.ImportFrom)):
            for a in n.names:
                is_open = is_open or a.name == '*'
                out.add((a.asname or a.name).split('.')[0])
        elif isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
            out.add(n.id)
    return out, is_open or '__getattr__' in out


def missing(sources):
    """{module: (tree, is_package)} -> ['module:line target.name', ...]"""
    bad, cache = [], {}
    for mod, (tree, pkg) in sorted(sources.items()):
        for n in ast.walk(tree):
            if not isinstance(n, ast.ImportFrom):
                continue
            target = n.module or ''
            if n.level:
                base = mod.split('.') if pkg else mod.split('.')[:-1]
                base = base[:len(base) - (n.level - 1)]
                target = '.'.join(base + ([n.module] if n.module else []))
            if target not in sources:
                continue
            if target not in cache:
                cache[target] = defined(sources[target][0])
            have, is_open = cache[target]
            bad += [f'{mod}:{n.lineno} {target}.{a.name}' for a in n.names
                    if a.name != '*' and not is_open and a.name not in have
                    and f'{target}.{a.name}' not in sources]
    return bad


def load():
    out = {}
    for base, dirs, files in os.walk(os.path.join(ROOT, 'backend')):
        dirs[:] = [d for d in dirs if not d.startswith(('.', '__pycache__'))]
        for f in files:
            if f.endswith('.py'):
                path = os.path.join(base, f)
                mod = os.path.relpath(path, ROOT)[:-3].replace(os.sep, '.')
                pkg = f == '__init__.py'
                with open(path, encoding='utf-8') as fh:
                    out[mod[:-len('.__init__')] if pkg else mod] = (ast.parse(fh.read()), pkg)
    return out


def main():
    fails = []
    lib = ast.parse('A = 1\ndef f(): pass\n')
    late = ast.parse('def g():\n    from .lib import A, f, GONE\n')
    got = missing({'backend.lib': (lib, False), 'backend.user': (late, False)})
    if got != ['backend.user:2 backend.lib.GONE']:
        fails.append(f'the check does not see a missing name inside a function: {got}')
    sources = load()
    if len(sources) < 300:
        fails.append(f'only {len(sources)} modules read')
    fails += [f'imported name does not exist: {b}' for b in missing(sources)]
    for f in fails:
        print('FAIL: ' + f)
    print(f'{len(sources)} modules, {len(fails)} failed')
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())
