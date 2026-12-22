#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""test_storage_gate.py -- guard for check_storage_access.py (T1177).

Fixture-based, in the shape of test_import_cycle_gate.cjs: a throwaway tree with
a baseline and a handful of files, so the gate's BEHAVIOUR is asserted rather
than its output on the real repo (which changes under every burn-down).

The case that earns its keep is `paths as edablo-lint passes them`. edablo-lint
does `cd frontend` and hands the ratchets paths relative to THAT, while a human
types them from the repo root. The first version of this gate resolved only
against --root, so every edablo-lint argument missed os.path.isfile and was
skipped in silence: the gate printed nothing, exited 0, and had opened no file
at all. Green, and a complete no-op -- the T1091 shape. Both spellings are
asserted here so it cannot come back.

  python3 backend/scripts/test_storage_gate.py
"""
import os
from gate_fixture import copy_gate   # T1675
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
GATE = os.path.join(ROOT, "backend/scripts/check_storage_access.py")

PASS, FAIL = 0, []


def check(name, cond, detail=""):
    global PASS
    if cond:
        PASS += 1
        print("  ok  " + name)
    else:
        FAIL.append(name)
        print("  FAIL " + name + (("  -- " + str(detail)) if detail else ""))


def world(tmp, files, baseline):
    """A fake repo: frontend/src/<files> plus backend/scripts/<gate + baseline>."""
    # T1675: the gate AND its backend/scripts imports, transitively. check_storage_access
    # imports no sibling TODAY, so this changes nothing today -- and that is the point:
    # the day it gains one, this harness keeps working instead of turning 17 assertions
    # red on a ModuleNotFoundError (which is what T1674 did to check_file_size).
    copy_gate(ROOT, tmp, GATE)
    for rel, body in files.items():
        ap = os.path.join(tmp, "frontend/src", rel)
        os.makedirs(os.path.dirname(ap), exist_ok=True)
        with open(ap, "w", encoding="utf-8") as fh:
            fh.write(body)
    with open(os.path.join(tmp, "backend/scripts/storage_access_baseline.txt"), "w",
              encoding="utf-8") as fh:
        fh.write("# fixture\n")
        for rel, n in baseline.items():
            fh.write("%d src/%s\n" % (n, rel))
    return tmp


def run(tmp, *args, cwd=None):
    return subprocess.run(
        [sys.executable, os.path.join(tmp, "backend/scripts/check_storage_access.py"),
         "--root", tmp] + list(args),
        capture_output=True, text=True, cwd=cwd or tmp)


ONE = "export const a = () => { try { return localStorage.getItem('k'); } catch { return null; } };\n"
TWO = ONE + "export const b = () => sessionStorage.setItem('k', '1');\n"
CLEAN = "import { readRaw } from '../utils/storage';\nexport const a = () => readRaw('k');\n"
COMMENTED = "// localStorage.getItem is what this used to do\n/* sessionStorage.setItem too */\n" + CLEAN
MARKED = CLEAN + "export const b = () => localStorage.getItem('k'); // edablo-lint-allow-storage\n"

# ── at baseline: quiet ─────────────────────────────────────────────────────
with tempfile.TemporaryDirectory() as tmp:
    world(tmp, {"a.js": ONE}, {"a.js": 1})
    r = run(tmp, "frontend/src/a.js")
    check("a file exactly at its baseline passes", r.returncode == 0, r.stdout)

# ── over baseline: fails, and says where ───────────────────────────────────
with tempfile.TemporaryDirectory() as tmp:
    world(tmp, {"a.js": TWO}, {"a.js": 1})
    r = run(tmp, "frontend/src/a.js")
    check("one raw site over baseline fails", r.returncode == 1, r.returncode)
    check("the failure names the line number", "a.js:2" in r.stdout, r.stdout)
    check("the failure offers the helper", "readSessionRaw" in r.stdout, r.stdout[:200])

# ── THE REGRESSION: paths as edablo-lint passes them (cwd=frontend) ────────
with tempfile.TemporaryDirectory() as tmp:
    world(tmp, {"a.js": TWO}, {"a.js": 1})
    r = run(tmp, "src/a.js", cwd=os.path.join(tmp, "frontend"))
    check("a path relative to frontend/ (how edablo-lint calls it) still fails",
          r.returncode == 1, (r.returncode, r.stdout))
    r2 = run(tmp, os.path.join(tmp, "frontend/src/a.js"))
    check("an absolute path fails too", r2.returncode == 1, r2.returncode)

# ── a file with no entry has an implicit baseline of zero ──────────────────
with tempfile.TemporaryDirectory() as tmp:
    world(tmp, {"new.js": ONE}, {})
    r = run(tmp, "frontend/src/new.js")
    check("a NEW file may not add raw access at all", r.returncode == 1, r.stdout)

# ── conforming code is never nagged ────────────────────────────────────────
with tempfile.TemporaryDirectory() as tmp:
    world(tmp, {"clean.js": CLEAN, "prose.js": COMMENTED, "marked.js": MARKED},
          {})
    for f in ("clean.js", "prose.js", "marked.js"):
        r = run(tmp, "frontend/src/" + f)
        check("%s passes with no baseline entry" % f, r.returncode == 0, r.stdout)

# ── the helper itself is exempt ────────────────────────────────────────────
with tempfile.TemporaryDirectory() as tmp:
    world(tmp, {"utils/storage.js": TWO}, {})
    r = run(tmp, "frontend/src/utils/storage.js")
    check("utils/storage.js is exempt by definition", r.returncode == 0, r.stdout)

# ── progress is reported, not punished ─────────────────────────────────────
with tempfile.TemporaryDirectory() as tmp:
    world(tmp, {"a.js": ONE}, {"a.js": 3})
    r = run(tmp, "frontend/src/a.js")
    check("dropping below baseline passes", r.returncode == 0, r.returncode)
    check("...and suggests locking the progress in", "--regen" in r.stdout, r.stdout)

# ── --regen writes what is actually there ──────────────────────────────────
with tempfile.TemporaryDirectory() as tmp:
    world(tmp, {"a.js": TWO, "clean.js": CLEAN, "utils/storage.js": TWO}, {"a.js": 99})
    r = run(tmp, "--regen")
    body = open(os.path.join(tmp, "backend/scripts/storage_access_baseline.txt"),
                encoding="utf-8").read()
    rows = [l for l in body.split("\n") if l and not l.startswith("#")]
    check("--regen rebuilds from the tree", r.returncode == 0, r.stdout)
    check("--regen counts the real number, not the stale one", rows == ["2 src/a.js"], rows)
    check("--regen keeps the DEBT-not-permission warning", "not permission" in body.lower(), body[:200])

# ── CONTROL: with the counter defeated, the failing case would pass ────────
with tempfile.TemporaryDirectory() as tmp:
    world(tmp, {"a.js": TWO}, {"a.js": 1})
    gp = os.path.join(tmp, "backend/scripts/check_storage_access.py")
    src = open(gp, encoding="utf-8").read()
    weak = src.replace("if len(hits) > allowed:", "if False:")
    assert weak != src
    open(gp, "w", encoding="utf-8").write(weak)
    r = run(tmp, "frontend/src/a.js")
    check("CONTROL: defeat the ratchet and the over-baseline case goes green",
          r.returncode == 0, r.returncode)

print()
print("%d passed, %d failed%s" % (PASS, len(FAIL), (": " + ", ".join(FAIL)) if FAIL else ""))
sys.exit(1 if FAIL else 0)
