#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""check_cjs_syntax.py -- T1658: the 188 gate files nobody was checking.

WHAT IT ASKS: does every `.cjs` in the two script trees parse? Nothing more.

WHY IT EXISTS. `frontend/scripts` and `backend/scripts` hold the regression
harnesses and the gates themselves -- 188 files as of 2026-09-12. Until now
NOTHING looked at them: `frontend/eslint.config.js` ignores `scripts/**` (a
deliberate exclusion, they run under node globals rather than the browser's),
and the pre-commit syntax step named `.js/.jsx` only. A harness with a syntax
error does not fail an assertion -- it fails to RUN, and a run that never
happened is easy to read as a run that passed.

⚠ WHAT IT DOES NOT DO, and this matters more than what it does: `node --check`
parses. It does not resolve names. It will NOT catch a ghost reference left by a
refactor (`no-undef`), a dead binding (`no-unused-vars`), or anything else that
needs scope analysis. Syntax, and only syntax.

⚠ UPDATED 2026-09-13 (T1677): the ghost half now HAS an owner --
`check_harness_no_undef.py`, wired next to this gate in edablo-lint and ci.yml.
This paragraph used to end "anyone reading a green run here should not conclude
the harnesses are linted -- they are not", and that sentence is retired rather
than deleted, because it was true for one day and someone may remember it. What
remains true: a green run HERE still says nothing about names. It says the file
parses. The two gates are a pair and neither substitutes for the other -- a file
that does not parse cannot be scope-analysed either, which is why this one runs
first. Dead bindings and style are still nobody's job, on purpose.

WHY NOT ESLINT -- SUPERSEDED, AND WORTH READING FOR HOW IT WAS SUPERSEDED. The
decision below (the maintainer, 2026-09-12) was reopened by the maintainer on 2026-09-13 and the
harnesses ARE linted now, by the sibling gate named above. ⚠ It was not reversed
because it was wrong -- it was reversed because its EVIDENCE aged. "Zero genuine
ghosts across 188 files" was true when measured; file 189
(smoke/verify_label_sheet.cjs) arrived hours later carrying three. And the cost
that argued against linting turned out to be an artefact: all five false
positives came from the probe's own globals list, and with the globals written
out there are none. The question went back in that exact form -- "the number it
stood on now has a counterexample; do you want to return to it" -- rather than as
"this was a mistake". Left standing below because a decision that was re-put on
new evidence is worth more to a later reader than a decision quietly overwritten.

The original reasoning, 2026-09-12. The question was put to him with
a measurement rather than an intuition: a node-environment eslint carrying only
the silent-failure rules was run over all 188 files first.
    no-undef .......... 0 genuine. Five hits, every one an artefact of the
                        probe's own globals list: 3x `setImmediate` (a node
                        global the list omitted) and 2x `document`, inside a
                        harness that ships code to a browser via page.evaluate.
    no-unused-vars .... 12 dead bindings. Real, and mild.
    no-self-compare ... 1, and FALSE: `f([]) === f([])` is a determinism
                        assertion -- two calls, not a variable compared to
                        itself. The rule cannot tell those apart.
So the class that motivates linting harnesses -- the ghost that survives a
refactor -- did not occur once in 188 files, while the configuration needed to
look for it already produced false positives requiring per-file exceptions. The
exclusion in eslint.config.js therefore stops being "(if ever)" and becomes a
decision with a reason; this gate covers the half that costs nothing.

USAGE. With file arguments, only those are checked (the pre-commit shape: you
pay for what you touched). With none, the whole tree is swept -- the same rule
the file and function ratchets follow, because skipping the gate when the list
is empty is the same hole as answering "nothing changed".
"""
import argparse
import gate_root   # T1674
import os
import subprocess
import sys

ROOTS = ('frontend/scripts', 'backend/scripts')


def cjs_files(root):
    out = []
    for sub in ROOTS:
        base = os.path.join(root, sub)
        for dirpath, _dirs, names in os.walk(base):
            if 'node_modules' in dirpath:
                continue
            for n in names:
                if n.endswith('.cjs'):
                    out.append(os.path.join(dirpath, n))
    return sorted(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', required=True)
    ap.add_argument('files', nargs='*')
    a = ap.parse_args()
    root = os.path.abspath(a.root)

    if a.files:
        targets = [os.path.abspath(f) for f in a.files if f.endswith('.cjs')]
        if not targets:
            # T1674: it used to return 0 in SILENCE, which reads as a pass to
            # anyone watching edablo-lint scroll by. The caller chose this set,
            # so an empty result is a real answer -- it just has to be said.
            print('check_cjs_syntax: no .cjs among the paths given -- nothing checked')
            return 0
    else:
        targets = cjs_files(root)
        if not targets:
            # T1674: a SWEEP that finds nothing is a wrong root, not a clean tree.
            return gate_root.nothing_to_check(
                'check_cjs_syntax', root, 'no .cjs file',
                'A sweep of this repo reaches 197 of them; zero means the root is',
                'not a checkout. "OK (0 .cjs file(s) parse)" would be a green',
                'verdict about a tree this gate never opened.')

    bad = []
    for f in targets:
        r = subprocess.run(['node', '--check', f], capture_output=True, text=True)
        if r.returncode != 0:
            first = (r.stderr or '').strip().split('\n')
            # node prints the offending line, a caret, then the message; the
            # message is the useful half for a reviewer scanning a CI log.
            msg = next((l for l in first if 'Error' in l or 'error' in l), first[-1] if first else '?')
            bad.append((os.path.relpath(f, root), msg.strip()))

    if bad:
        print(f'check_cjs_syntax: FAIL -- {len(bad)} of {len(targets)} .cjs file(s) do not parse')
        for rel, msg in bad:
            print(f'    {rel}: {msg}')
        print('    A harness that does not parse does not fail an assertion -- it')
        print('    never runs, and a run that never happened reads like a pass.')
        return 1

    print(f'check_cjs_syntax: OK ({len(targets)} .cjs file(s) parse)')
    return 0


if __name__ == '__main__':
    sys.exit(main())
