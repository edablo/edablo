#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""No MODULE-LEVEL import cycle among backend modules. (T1767, KL-733)

WHY THIS CLASS NEEDS A GATE RATHER THAN A THIRD LEARNINGS ENTRY. A cycle here
does not fail honestly -- it fails BY IMPORT ORDER. Whichever of the two modules
loads first decides whether Python raises `partially initialized module`, so the
same commit is green in one process and red in another. Measured 2026-09-19
(T1767): a new `pageconfig_schema -> recordlayout_schema` import passed every
local suite (they import pageconfig_schema first) and killed five suites in CI
(which imports recordlayout_schema first). "I ran the gates tree-wide" was true
and still insufficient, which is exactly the shape that earns a gate.

WHY STATIC, NOT "import every module". The obvious check -- import each module in
a fresh interpreter -- is order-independent and complete, and it costs 55 s for
205 modules even 16-way parallel (measured). This reads the same graph with ast
in ~2 s, because the CYCLE is the condition; whether it raises is a detail of who
loaded first, and we do not want either answer.

WHY THERE IS NO BASELINE. Measured before writing a line: the backend has ZERO
module-level cycles today. So the honest gate is "none", and an empty allowlist
is a gate while a growing one is a second baseline nobody prunes
(check_import_cycles.cjs says the same thing about its own).

⚠ Only imports at COLUMN 0 count. An import inside a function is the ACCEPTED
FIX for this problem (public_form_mint, router_automations and now
pageconfig_schema all do it), so counting those would refuse the cure.

Usage: check_import_cycle_backend.py [--root DIR]      (exit 1 on any cycle)
"""
import argparse
import ast
import pathlib
import sys

ap = argparse.ArgumentParser()
ap.add_argument('--root', default=None)
args = ap.parse_args()
ROOT = pathlib.Path(args.root).resolve() if args.root else pathlib.Path(__file__).resolve().parents[2]

deps = {}
for path in sorted((ROOT / 'backend').rglob('*.py')):
    if 'scripts/' in str(path):
        continue
    name = str(path.relative_to(ROOT))[:-3].replace('/', '.')
    try:
        tree = ast.parse(path.read_text(encoding='utf-8'))
    except SyntaxError:
        continue
    edges = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and getattr(node, 'col_offset', 0) == 0 \
                and node.level and node.module:
            edges.add('backend.' + node.module)
    deps[name] = edges

# Tarjan: every strongly connected component with more than one module is a cycle.
index, low, stack, on_stack, cycles, counter = {}, {}, [], set(), [], [0]
sys.setrecursionlimit(10000)


def visit(v):
    index[v] = low[v] = counter[0]
    counter[0] += 1
    stack.append(v)
    on_stack.add(v)
    for w in deps.get(v, ()):
        if w not in deps:
            continue
        if w not in index:
            visit(w)
            low[v] = min(low[v], low[w])
        elif w in on_stack:
            low[v] = min(low[v], index[w])
    if low[v] == index[v]:
        comp = []
        while True:
            w = stack.pop()
            on_stack.discard(w)
            comp.append(w)
            if w == v:
                break
        if len(comp) > 1:
            cycles.append(sorted(comp))


for m in list(deps):
    if m not in index:
        visit(m)

if cycles:
    print('check_import_cycle_backend: FAILED -- module-level import cycle(s)')
    for c in cycles:
        print('  ' + ' <-> '.join(x.split('.')[-1] for x in c))
    print('\n  A cycle fails BY IMPORT ORDER, so it can be green locally and red in')
    print('  CI from the same code. The fix is to move ONE of the imports inside the')
    print('  function that needs it -- a deferred import is the accepted pattern here')
    print('  (public_form_mint, router_automations, pageconfig_schema all do it).')
    sys.exit(1)
print(f'check_import_cycle_backend: OK ({len(deps)} module(s), no module-level cycle)')
