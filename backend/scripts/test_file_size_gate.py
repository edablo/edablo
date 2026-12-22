#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""test_file_size_gate.py -- guard for check_file_size.py (T1179 S8).

Fixture-based, in the shape of test_storage_gate.py: a throwaway tree with its
own baseline, so the gate's BEHAVIOUR is asserted rather than its output on the
real repo (which changes with every split).

Two cases carry this file:

  - the path spelling. edablo-lint does `cd frontend` and hands the ratchets
    paths relative to THAT, while a human types them from the repo root. A gate
    that resolves only against --root misses os.path.isfile and skips the
    argument in SILENCE -- printing nothing, exiting 0, having opened no file.
    That exact bug shipped once already (T1177) and is the reason both spellings
    are asserted here.
  - a file that has just crossed the watch threshold. Its cap is the threshold,
    not "whatever it is now": otherwise the first commit to push a file past 900
    lines would silently set the new normal, which is the regrowth this gate
    exists to stop.

  python3 backend/scripts/test_file_size_gate.py
"""
import os
from gate_fixture import copy_gate   # T1675
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
GATE = os.path.join(ROOT, "backend/scripts/check_file_size.py")
WATCH, RED = 900, 1500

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
    # T1675: the gate AND every backend/scripts module it imports, transitively.
    # T1674 copied the gate alone, the gate gained `import gate_root`, and 27 of 36
    # assertions went red on a ModuleNotFoundError -- reading as a gate defect rather
    # than an absent file. Hand-copying the one import fixed that day; this fixes the
    # class, and the next import needs no edit here.
    copy_gate(ROOT, tmp, GATE)
    for rel, n in files.items():
        ap = os.path.join(tmp, rel)
        os.makedirs(os.path.dirname(ap), exist_ok=True)
        with open(ap, "w", encoding="utf-8") as fh:
            fh.write("\n".join("line %d" % i for i in range(n)) + "\n")
    with open(os.path.join(tmp, "backend/scripts/file_size_baseline.txt"), "w",
              encoding="utf-8") as fh:
        fh.write("# fixture\n")
        for rel, n in baseline.items():
            fh.write("%d %s\n" % (n, rel))
    return tmp


def run(tmp, *args, cwd=None):
    return subprocess.run([sys.executable,
                           os.path.join(tmp, "backend/scripts/check_file_size.py"),
                           "--root", tmp] + list(args),
                          capture_output=True, text=True, cwd=cwd or tmp)


BIG = "frontend/src/components/Big.jsx"
SMALL = "frontend/src/components/Small.jsx"
PY = "backend/router_thing.py"

# ── at or under the cap: quiet ─────────────────────────────────────────────
with tempfile.TemporaryDirectory() as tmp:
    world(tmp, {BIG: 1200, SMALL: 120}, {BIG: 1200})
    r = run(tmp, BIG)
    check("a file exactly at its baseline passes", r.returncode == 0, r.stdout)
    r = run(tmp, SMALL)
    # T1608: the old form of this assertion was `not r.stdout.strip()` -- it
    # required SILENCE, which is precisely the behaviour that let
    # `check_file_size --root .` pass having checked nothing. The contract it was
    # protecting is that a small file draws no COMPLAINT, not that the run says
    # nothing at all; the run now always reports what it looked at.
    check("a small file is not bookkept at all",
          r.returncode == 0 and SMALL not in r.stdout and 'cap' not in r.stdout,
          r.stdout)

# ── one line over: fails, and says by how much ─────────────────────────────
with tempfile.TemporaryDirectory() as tmp:
    world(tmp, {BIG: 1201}, {BIG: 1200})
    r = run(tmp, BIG)
    check("one line over the baseline fails", r.returncode == 1, r.returncode)
    check("the failure states the overshoot", "(+1)" in r.stdout, r.stdout)
    check("...and says it may shrink but never grow", "never grow" in r.stdout, r.stdout)

# ── THE REGRESSION: the path spelling edablo-lint uses ─────────────────────
with tempfile.TemporaryDirectory() as tmp:
    world(tmp, {BIG: 1201}, {BIG: 1200})
    r = run(tmp, "src/components/Big.jsx", cwd=os.path.join(tmp, "frontend"))
    check("a path relative to frontend/ (how edablo-lint calls it) still fails",
          r.returncode == 1, (r.returncode, r.stdout))
    r = run(tmp, os.path.join(tmp, BIG))
    check("an absolute path fails too", r.returncode == 1, r.returncode)

# ── crossing the watch threshold is capped AT the threshold ────────────────
with tempfile.TemporaryDirectory() as tmp:
    world(tmp, {SMALL: WATCH + 1}, {})
    r = run(tmp, SMALL)
    check("a file that just crossed the threshold is refused, not normalised",
          r.returncode == 1, r.stdout)
    check("...and is told to split it or record the size deliberately",
          "deliberately" in r.stdout, r.stdout)

with tempfile.TemporaryDirectory() as tmp:
    world(tmp, {SMALL: WATCH}, {})
    check("a file exactly AT the threshold is fine", run(tmp, SMALL).returncode == 0)

# ── shrinking is free, and reported so it can be locked in ─────────────────
with tempfile.TemporaryDirectory() as tmp:
    world(tmp, {BIG: 1000}, {BIG: 1200})
    r = run(tmp, BIG)
    check("shrinking below the baseline passes", r.returncode == 0, r.returncode)
    check("...and suggests locking the progress in", "--regen" in r.stdout, r.stdout)

# ── backend files are covered too, gates and guards are not ───────────────
with tempfile.TemporaryDirectory() as tmp:
    world(tmp, {PY: 1201, "backend/scripts/test_huge.py": 5000}, {PY: 1200})
    check("a backend module is covered", run(tmp, PY).returncode == 1)
    check("backend/scripts is excluded -- a long guard is thorough, not debt",
          run(tmp, "backend/scripts/test_huge.py").returncode == 0)

# ── T2070: a data file under backend/ is outside scope when NAMED, too ─────
# The push gate names every file a commit carries. The loop checked directory and
# SKIP_DIRS but not the extension, so backend/ai_docs/examples.json (1142 lines)
# was capped while --regen refused to record it -- no way out but --no-gates.
with tempfile.TemporaryDirectory() as tmp:
    world(tmp, {"backend/ai_docs/examples.json": 1200, PY: 1201}, {PY: 1200})
    check("a named .json under backend/ is not capped",
          run(tmp, "backend/ai_docs/examples.json").returncode == 0)
    check("...while a named backend module next to it still is",
          run(tmp, "backend/ai_docs/examples.json", PY).returncode == 1)

# ── --regen writes what is there, and names what is still RED ─────────────
with tempfile.TemporaryDirectory() as tmp:
    world(tmp, {BIG: 1700, SMALL: 100, PY: 1000}, {BIG: 9999})
    r = run(tmp, "--regen")
    body = open(os.path.join(tmp, "backend/scripts/file_size_baseline.txt"),
                encoding="utf-8").read()
    rows = sorted(l for l in body.split("\n") if l and not l.startswith("#"))
    check("--regen records the real numbers, not the stale ones",
          rows == ["1000 " + PY, "1700 " + BIG], rows)
    check("--regen leaves small files out", SMALL not in body, body)
    check("--regen names what is still RED", "still RED" in r.stdout and "1700" in r.stdout,
          r.stdout)
    check("--regen keeps the not-a-fix warning",
          "walking around the gate" in body.lower(), body[:300])
    check("--regen says the cap is necessary, not sufficient",
          "not sufficient" in body.lower(), body[:400])

# ── CONTROL: defeat the comparison and the failing case goes green ────────
with tempfile.TemporaryDirectory() as tmp:
    world(tmp, {BIG: 1201}, {BIG: 1200})
    gp = os.path.join(tmp, "backend/scripts/check_file_size.py")
    src = open(gp, encoding="utf-8").read()
    weak = src.replace("        if n > cap:", "        if False:")
    assert weak != src
    open(gp, "w", encoding="utf-8").write(weak)
    check("CONTROL: defeat the ratchet and the over-cap case goes green",
          run(tmp, BIG).returncode == 0)

    # T1608: THE FORM THAT CHECKED NOTHING. `--root <tree>` with no file
    # arguments used to iterate an empty list and exit 0 in silence -- a green
    # that had looked at nothing, and a commit reported it as "check_file_size
    # OK" while the file it was about had grown by 26 lines. The honest reading
    # of "check the root" is the whole root, so that is what it does; and it says
    # how many files that was, because a green with no count cannot be told apart
    # from a green that checked nothing (T1597).
    world(tmp, {BIG: 1200, SMALL: 120}, {BIG: 1200})
    r = run(tmp)
    check("no file arguments checks the WHOLE tree, not nothing",
          r.returncode == 0 and 'file(s) checked' in r.stdout and 'whole tree' in r.stdout, r.stdout)
    check("...and the count is more than the one file a caller might have named",
          any(tok.isdigit() and int(tok) >= 2
              for tok in r.stdout.replace('(', ' ').split()), r.stdout)
    world(tmp, {BIG: 1400, SMALL: 120}, {BIG: 1200})
    r = run(tmp)
    check("CONTROL: a breach is red in the no-argument form too, not only when named",
          r.returncode == 1 and BIG in r.stdout, r.stdout)


# ── T1622: --regen must touch only the rows it was asked about ───────────────
#
# The pathspec was ACCEPTED and then ignored: main() called regen() before ever
# reading args.files, and regen() had no parameter for them, so `--regen my_file`
# rewrote every row in the tree. Measured on 2026-09-07: a session ran it for one
# file, got "20 file(s)", and found eight changed rows of which SEVEN were other
# sessions' shrinkage, frozen into their commit. When one of those numbers later
# proves wrong the red lands on the committer, not on whoever changed it, and
# there is nothing in the diff to say where it came from.
#
# So the assertion is not "regen runs". It is that the rows NOBODY NAMED are
# byte-identical afterwards -- which is the only form that can tell the fix from
# the bug.

def baseline_rows(tmp):
    out = {}
    with open(os.path.join(tmp, "backend/scripts/file_size_baseline.txt"),
              encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line and not line.startswith("#"):
                n, rel = line.split(None, 1)
                out[rel] = int(n)
    return out


OTHER = "backend/router_other.py"

with tempfile.TemporaryDirectory() as tmp:
    # BIG and OTHER both shrank; only BIG is named.
    world(tmp, {BIG: 1000, OTHER: 1000, SMALL: 120}, {BIG: 1200, OTHER: 1300})
    before = baseline_rows(tmp)
    r = run(tmp, "--regen", BIG)
    after = baseline_rows(tmp)
    check("--regen <file> rebuilds the row it was given", after.get(BIG) == 1000,
          (before.get(BIG), after.get(BIG)))
    check("...and leaves a row nobody named EXACTLY as it was, even though that file "
          "shrank too -- this is the whole ticket",
          after.get(OTHER) == before.get(OTHER) == 1300, (before, after))
    check("...and says how many files it was given", "1 file(s) named" in r.stdout, r.stdout)
    check("...and exits 0", r.returncode == 0, r.returncode)

with tempfile.TemporaryDirectory() as tmp:
    world(tmp, {BIG: 1000, OTHER: 1000}, {BIG: 1200, OTHER: 1300})
    r = run(tmp, "--regen")
    after = baseline_rows(tmp)
    check("a bare --regen still rebuilds everything -- the blanket form stays legitimate",
          after == {BIG: 1000, OTHER: 1000}, after)
    check("...but SAYS it froze the whole tree, so nobody does it by accident",
          "WHOLE TREE" in r.stdout and "Name the file you shrank" in r.stdout, r.stdout)

with tempfile.TemporaryDirectory() as tmp:
    world(tmp, {BIG: 1000, OTHER: 1000}, {BIG: 1200, OTHER: 1300})
    before = baseline_rows(tmp)
    r = run(tmp, "--regen", "backend/scripts/check_file_size.py")
    check("a path this gate does not bookkeep is REFUSED, not silently widened to the "
          "whole tree -- an empty selection meant 'everything', so a typo rewrote all of it",
          r.returncode == 2, (r.returncode, r.stdout, r.stderr))
    check("...and the baseline is untouched by the refusal",
          baseline_rows(tmp) == before, baseline_rows(tmp))
    check("...and it names the path it rejected",
          "check_file_size.py" in (r.stdout + r.stderr), r.stdout + r.stderr)

with tempfile.TemporaryDirectory() as tmp:
    world(tmp, {BIG: 1000, OTHER: 1000}, {BIG: 1200, OTHER: 1300})
    r = run(tmp, "--regen", BIG, "backend/scripts/check_file_size.py")
    after = baseline_rows(tmp)
    check("a mixed list uses the paths in scope and says it ignored the rest",
          after.get(BIG) == 1000 and after.get(OTHER) == 1300 and "ignoring" in r.stdout,
          (after, r.stdout))

with tempfile.TemporaryDirectory() as tmp:
    world(tmp, {BIG: 1000, SMALL: 120}, {BIG: 1200})
    r = run(tmp, BIG)
    check("the shrink advice NAMES the file to regen -- the message taught the blanket "
          "form, which is how the whole thing happened",
          ("--regen " + BIG) in r.stdout, r.stdout)

with tempfile.TemporaryDirectory() as tmp:
    world(tmp, {BIG: 1000}, {BIG: 1200})
    r = run(tmp, "--regen", BIG)
    # T1625: the exit code used to be discarded here. A regen that DIED would
    # then surface as a traceback from the open() below -- rc=1 with no named
    # FAIL -- instead of saying which step failed. Assert the step, then read
    # what it wrote.
    check("the regen this block depends on actually ran", r.returncode == 0,
          (r.returncode, (r.stdout + r.stderr)[:200]))
    with open(os.path.join(tmp, "backend/scripts/file_size_baseline.txt"),
              encoding="utf-8") as fh:
        head = fh.read()
    check("the header regen WRITES teaches the per-file form -- it is regenerated every "
          "time, so a wrong instruction there outlives any fix to the messages",
          "--regen <the file" in head and "NAME THE FILE" in head, head[:400])

print()
print("%d passed, %d failed%s" % (PASS, len(FAIL), (": " + ", ".join(FAIL)) if FAIL else ""))
sys.exit(1 if FAIL else 0)
