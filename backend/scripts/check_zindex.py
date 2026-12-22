#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Ratchet against new hand-picked z-index values in the frontend (T1488).

WHY THIS EXISTS. Layer order is a GLOBAL relation -- menu below modal below
dialog below inspector below toast -- and until now it existed only in people's
heads and in one KL entry. Measured 2026-09-07: 50 distinct z-index values
across 120 files, from 1 to 100000, including the ad-hoc ladders 9000/9001,
9990/9991/9998/9999 and 10000/10001/10010/10050/10200/10300. Nobody chose those
numbers against a scale; each author read a neighbour and added one. The maintainer's
rule from T964 is the opposite: a value that multiplies globally lives in
tailwind.config.js, not in the component.

WHAT THIS GATE DOES AND, MORE IMPORTANTLY, DOES NOT DO. It does NOT migrate the
120 files -- that is a separate, collision-heavy job and this gate does not
pretend to have done it. It freezes what exists and refuses MORE. A file may
carry fewer hand-picked values than its baseline (that is the debt being paid)
and may never carry more. A file with no baseline entry may carry none at all,
so the next component written picks a NAME from the scale instead of guessing a
number, which is the whole point.

WHERE THE LINE IS DRAWN, and it is not where the ticket assumed. Counting every
z-index literal gives 217 hits in 92 files -- but 158 of those are values 1..99,
and they are not layer choices at all: a chip over a row, a drag handle over a
cell, a header above the body. Those live inside a component's own stacking
context and the app-wide scale has nothing to say about them; ratcheting them
would fight legitimate code and teach people to add the marker reflexively.
Split at 100, the picture is sharp: 59 hits in 33 files, 21 distinct values, and
they are EXACTLY the ad-hoc ladder the ticket is about -- 1000/1001/1100/1200,
9000/9001, 9600/9700, 9990/9991/9998/9999, 10000/10001/10010/10200/10300, 99999.
So this gate is about values >= 100. Below that, stack away.

WHAT COUNTS as a hand-picked value: `zIndex: <number>` in JS and the Tailwind
classes `z-<number>` / `z-[<number>]`, when the number is >= 100. What does NOT count: `Z.<name>` from
constants.js, the named Tailwind classes (`z-modal`, `z-popover`, ...), and a
line carrying the marker `edablo-lint-allow-zindex` with a reason -- an exception
is legal, but it has to be NAMED. Negative offsets (`-z-10`, `top: -9999`) are
not layer choices and are ignored.

Usage (invoked by edablo-lint and by CI, rarely by hand):
    check_zindex.py --root <repo-root> [files...]
    check_zindex.py --root <repo-root> --regen     # rebuild the baseline
    check_zindex.py --root <repo-root> --report    # the whole picture, worst first

Exit: 0 = nothing above baseline, 1 = at least one file grew, 2 = usage/setup.
"""

import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from check_color_tokens import strip_comments  # noqa: E402  -- one comment stripper, not two

BASELINE = "backend/scripts/zindex_baseline.txt"
MARKER = "edablo-lint-allow-zindex"

# `zIndex: 40` / `zIndex:40` in JS, and z-40 / z-[40] as Tailwind classes.
# The leading (?<![-\w]) keeps `-z-10` (a negative offset, not a layer) and
# identifiers like `foo-z-10` or `translate-z-[100px]` out.
#
# ⚠ The `\b` belongs INSIDE the bare-number branch, not after the alternation.
# The first version of this gate wrote `(?:\[(\d+)\]|(\d+))\b` and was therefore
# BLIND to every `z-[N]` -- after the closing bracket comes a space or a quote,
# two non-word characters, so there is no word boundary and the match was thrown
# away. The bare branch ends in a digit, so `z-100 ` matched and the gate looked
# healthy. It cost 32 values in 26 files, and they were the WORST 32: `z-[9999]`,
# `z-[10000]`, `z-[100]`, `z-[300]` -- i.e. the most common way a layer gets
# hand-written in this repo, and exactly the class the ratchet exists for. The
# docstring promised `z-[<number>]` the whole time. A gate whose promise and
# behaviour drift apart reports green for the wrong reason (KL-217's family).
_RE_JS = re.compile(r"\bzIndex\s*:\s*(\d+)")
_RE_CLS = re.compile(r"(?<![-\w])z-(?:\[(\d+)\]|(\d+)\b)")


# Below this, a number is local stacking inside one component, not a choice about
# where a thing sits in the application. See the docstring for the measurement
# that put the line here rather than at 0.
APP_LAYER_MIN = 100


def hits_in(text):
    """App-level z-index choices in this source, excluding marked lines.

    Comments are blanked first, because a sentence ABOUT a z-index is not one.
    Three of the 58 values this gate counted on 2026-09-07 were prose:
    a comment explaining that one dialog is z-100 and another
    z-10000, and `FieldWidget.jsx` describing a bug where z-[200] hid z-[80].
    The failure is the uncomfortable direction: a comment that DOCUMENTS an old
    bug raises the baseline, and deleting that comment then "pays off" a debt
    that never existed. Reported by `bar chart - horizontal` while migrating.

    `strip_comments` comes from check_color_tokens rather than a second copy --
    it already blanks // and /* */ while preserving line numbers, which is what
    the line numbers in the failure message depend on.
    """
    out = []
    lines = text.split("\n")
    for lineno, (raw, line) in enumerate(zip(lines, strip_comments(lines)), 1):
        if MARKER in raw:
            continue
        for m in _RE_JS.finditer(line):
            if int(m.group(1)) >= APP_LAYER_MIN:
                out.append((lineno, m.group(1)))
        for m in _RE_CLS.finditer(line):
            val = m.group(1) or m.group(2)
            if int(val) >= APP_LAYER_MIN:
                out.append((lineno, val))
    return out


def sources(root):
    src = os.path.join(root, "frontend", "src")
    for base, dirs, files in os.walk(src):
        dirs[:] = [d for d in dirs if d != "node_modules" and not d.startswith(".")]
        for f in files:
            if f.endswith((".js", ".jsx")):
                yield os.path.join(base, f)


def read_baseline(path):
    out = {}
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                rel, _, n = line.rpartition(" ")
                out[rel.strip()] = int(n)
    except FileNotFoundError:
        pass
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--regen", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("files", nargs="*")
    a = ap.parse_args()

    root = os.path.abspath(a.root)
    if not os.path.isdir(os.path.join(root, "frontend", "src")):
        print("check_zindex: %s/frontend/src not found (wrong --root?)" % root, file=sys.stderr)
        return 2

    counts, where = {}, {}
    for p in sources(root):
        try:
            text = open(p, encoding="utf-8").read()
        except OSError:
            continue
        h = hits_in(text)
        if h:
            rel = os.path.relpath(p, root)
            counts[rel] = len(h)
            where[rel] = h

    bpath = os.path.join(root, BASELINE)
    if a.regen:
        with open(bpath, "w", encoding="utf-8") as fh:
            fh.write(
                "# zindex_baseline.txt -- hand-picked z-index values per file that\n"
                "# existed when the scale landed (T1488). This list may SHRINK, never\n"
                "# grow: a new layer takes a NAME from `Z` in constants.js or from the\n"
                "# named Tailwind classes. Regenerate only after deliberately accepting\n"
                "# what is here.\n"
            )
            for rel in sorted(counts):
                fh.write("%s %d\n" % (rel, counts[rel]))
        print("check_zindex: baseline written (%d file(s), %d value(s))"
              % (len(counts), sum(counts.values())))
        return 0

    base = read_baseline(bpath)
    if a.report:
        distinct = sorted({v for h in where.values() for _, v in h}, key=int)
        print("check_zindex: %d file(s), %d hand-picked value(s), %d distinct: %s"
              % (len(counts), sum(counts.values()), len(distinct), ", ".join(distinct)))
        for rel in sorted(counts, key=lambda r: -counts[r])[:15]:
            print("  %-58s %3d  (baseline %s)" % (rel, counts[rel], base.get(rel, "-")))
        return 0

    wanted = None
    if a.files:
        wanted = {os.path.relpath(os.path.abspath(f), root) for f in a.files}

    grew = []
    for rel, n in sorted(counts.items()):
        cap = base.get(rel, 0)
        if n > cap and (wanted is None or rel in wanted):
            grew.append((rel, n, cap))

    if not grew:
        paid = sum(max(0, base.get(r, 0) - counts.get(r, 0)) for r in base)
        note = ", %d paid off" % paid if paid else ""
        print("check_zindex: OK (%d file(s), %d value(s) baselined%s) [tree %s]"
              % (len(base), sum(base.values()), note, root))
        return 0

    print("check_zindex: a NEW hand-picked z-index value.", file=sys.stderr)
    print("Layer order is global -- take a name from `Z` in frontend/src/constants.js", file=sys.stderr)
    print("or the named Tailwind classes (z-panel, z-modal, z-popover, z-dialog,", file=sys.stderr)
    print("z-inspector, z-toast). Guessing a number is how 50 of them happened.", file=sys.stderr)
    print("", file=sys.stderr)
    for rel, n, cap in grew:
        print("  %s: %d value(s), baseline %d" % (rel, n, cap), file=sys.stderr)
        for lineno, val in where[rel]:
            print("      line %-5s z-index %s" % (lineno, val), file=sys.stderr)
    print("", file=sys.stderr)
    print("A deliberate exception: put `%s: <reason>` on the line." % MARKER, file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
