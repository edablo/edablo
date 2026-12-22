#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""gate_fixture.py -- copy a gate into a synthetic tree WITH the modules it imports.

T1675. A harness that tests a gate typically builds a small fake repo in a temp
directory and copies the gate into it. That works until the gate grows an import,
and then it fails in a way that reads like a broken gate:

    ModuleNotFoundError: No module named 'gate_root'
      File "/tmp/tmp.../backend/scripts/check_file_size.py", line 41, in <module>

Measured 2026-09-12 (T1674): adding `import gate_root` to check_file_size.py turned
27 of 36 assertions in its harness red and put `dev` red for the whole fleet, because
`world()` copied the gate alone. The gate was correct in every tree except the one
that tests it.

⚠ WHY THE EXISTING RULES DO NOT COVER THIS. "A module and its first import belong in
the same commit" (INSTRUKCJA) is about reachability in the REAL tree, and here both
files were already in it -- the import is satisfied everywhere in the repo and
unsatisfied only inside a tree somebody rebuilt by hand. Nothing about the commit
looks split and `check_import_cycles` has no orphan to report.

⚠ AND THE FAILURE IS NOT EVEN RELIABLY LOUD: nine of those 36 assertions PASSED --
"the baseline is untouched by the refusal", "it names the path it rejected" -- because
a process that dies at import touches no baseline and does exit non-zero. A negative
assertion is satisfied by the absence of execution, so a harness can be green for the
very reason the code is broken (KL-924, KL-926).

TWO THINGS, NOT ONE. Copying alone would go quiet when a dependency cannot be copied;
refusing alone would leave every harness author work to do on each new import, which
is enforcement by discipline and the thing that keeps coming back (KL-182). So this
copies what it can and NAMES what it cannot.

TRANSITIVELY, not one level. Measured the same day across every backend/scripts gate:
18 import `gate_root` (which imports only os and sys, so those are flat), but
`check_zindex.py` imports `check_color_tokens.py` -- a gate importing another gate.
Depth stops at 2 today only because that one imports no sibling, which is luck about
a number rather than a property. Two harnesses already carried their own one-level,
regex-based version of this (test_learn_helper.py, test_precommit_hook.py); both now
call here instead, so the rule lives once.

    from gate_fixture import copy_gate
    copy_gate(ROOT, tmp, "backend/scripts/check_file_size.py")
"""
import ast
import importlib.util
import os
import shutil

SCRIPTS = os.path.join("backend", "scripts")


class MissingDependency(Exception):
    """An import the fixture can neither copy nor find on the interpreter path."""


def _sibling_imports(path, src_root):
    """Top-level module names this file imports that live beside it in backend/scripts.

    AST rather than a line regex: a regex matches `import x` inside a docstring or a
    comment and misses nothing in exchange. Both hand-rolled copies this replaces
    were regex-based.
    """
    with open(path, encoding="utf-8") as fh:
        tree = ast.parse(fh.read(), filename=path)
    names = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.extend(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names.append(node.module)
    return [n.split(".")[0] for n in names]


def copy_gate(src_root, dst_root, gate_rel):
    """Copy `gate_rel` into `dst_root`, plus every backend/scripts module it imports.

    `gate_rel` may be relative to `src_root` or absolute. Returns the sorted list of
    module FILENAMES placed in `dst_root/backend/scripts` (the gate included), so a
    caller that wants to assert on the set can.

    Raises MissingDependency for an import that is neither a sibling module nor
    importable from this interpreter -- the case where copying cannot help and
    silence would produce a tree of verdicts about a gate that never ran.
    """
    gate_abs = gate_rel if os.path.isabs(gate_rel) else os.path.join(src_root, gate_rel)
    dst_scripts = os.path.join(dst_root, SCRIPTS)
    os.makedirs(dst_scripts, exist_ok=True)

    copied, queue = set(), [gate_abs]
    while queue:
        cur = queue.pop()
        name = os.path.basename(cur)
        if name in copied:
            continue
        shutil.copy(cur, os.path.join(dst_scripts, name))
        copied.add(name)
        for mod in _sibling_imports(cur, src_root):
            sib = os.path.join(src_root, SCRIPTS, mod + ".py")
            if os.path.exists(sib):
                queue.append(sib)
                continue
            # Not a sibling. Fine when the interpreter can find it (stdlib, a
            # dependency); a hard stop when nothing can, because that is exactly
            # the ModuleNotFoundError this module exists to prevent -- except
            # named here, once, instead of arriving as N broken assertions.
            try:
                found = importlib.util.find_spec(mod) is not None
            except (ImportError, ValueError):
                found = False
            if not found:
                raise MissingDependency(
                    "gate_fixture: %s imports %r, which is neither a module in %s nor "
                    "importable here. The fixture cannot build a tree this gate can run "
                    "in; copying it anyway would give you assertions about a gate that "
                    "never executed (T1675)." % (name, mod, SCRIPTS))
    return sorted(copied)
