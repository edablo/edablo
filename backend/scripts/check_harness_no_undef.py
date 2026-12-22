#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""check_harness_no_undef.py -- T1677: the SCOPE half of the .cjs gate.

WHAT IT ASKS: does every `.cjs` in the two script trees reference only symbols
that exist? `check_cjs_syntax.py` asks whether they PARSE; this asks whether the
names resolve. Those are different questions and the difference is not academic.

WHY IT EXISTS. `backend/scripts/smoke/verify_label_sheet.cjs` reached origin/dev
with NO require() at all -- the script that copied it out of /tmp ate the first
line, and that line carried all three imports. `node --check` returned 0, because
it parses and does not resolve names. check_harness_anchor passed too. Invoked as
its own Usage line said, the file threw ReferenceError on the FIRST statement:
nine assertions, none reached, the verdict handed back through an exit code
nobody consumed. A harness can be correctly built, correctly parsed, and dead.

WHY IT DID NOT EXIST UNTIL NOW, and why that was not an oversight. T1658 (the maintainer,
2026-09-12) deliberately kept harnesses out of eslint, on a measurement: a
node-environment run over all 188 files found ZERO genuine ghosts, while the
configuration needed to look for them already produced false positives requiring
per-file exceptions. That reasoning was sound. What aged was its EVIDENCE --
file 189 arrived hours later carrying three. The question went back to the maintainer in
that form ("the number it stood on now has a counterexample; do you want to
return to it, given the false-positive cost that argued against it") and he
reopened it on 2026-09-13. This gate is that decision.

⚠ THE FALSE POSITIVES THAT ARGUED AGAINST IT ARE GONE, and this is the load-
bearing half: all five were artefacts of the probe's own globals list -- three
`setImmediate` (a node global it omitted) and two `document` inside a harness
that ships code to a browser through page.evaluate. With the globals written out
in eslint.harness.config.mjs there are zero. Measured on the whole tree.

⚠ WHAT THIS GATE STILL DOES NOT DO: one rule, no-undef. Not no-unused-vars (the
T1658 sweep found 12 dead bindings -- real, mild, and every one would have to be
cleared before this could go green, which is how a gate arrives dead on day one).
Not style. A green run here means no ghost references; it means nothing else.

USAGE mirrors check_cjs_syntax.py exactly -- named files for the pre-commit
shape, whole-tree sweep with none -- because a caller should not have to
remember which of the two .cjs gates takes which form.
"""
import argparse
import gate_root   # T1674
import json
import os
import subprocess
import sys

ROOTS = ('frontend/scripts', 'backend/scripts')
CONFIG = 'backend/scripts/eslint.harness.config.mjs'
# The eslint binary lives under frontend/, but this gate must run from the REPO
# ROOT: backend/scripts is outside the frontend base path, and eslint SKIPS a
# file it cannot place, exiting 0 with "File ignored because outside of base
# path". Called from frontend/, this gate would have reported green over half a
# tree it never opened -- the ticket's author lost a measurement run to exactly
# that. So: explicit binary path, explicit config, cwd = root.
ESLINT = 'frontend/node_modules/.bin/eslint'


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
            print('check_harness_no_undef: no .cjs among the paths given -- nothing checked')
            return 0
    else:
        targets = cjs_files(root)
        if not targets:
            return gate_root.nothing_to_check(
                'check_harness_no_undef', root, 'no .cjs file',
                'A sweep of this repo reaches ~200 of them; zero means the root is',
                'not a checkout. "OK (0 .cjs file(s) resolve)" would be a green',
                'verdict about a tree this gate never opened.')

    binary = os.path.join(root, ESLINT)
    if not os.path.exists(binary):
        # Loud, not silent. A missing binary that returns 0 is the exact shape
        # this gate exists to catch, one level up.
        print(f'check_harness_no_undef: FAIL -- eslint not found at {ESLINT}')
        print('    Run `npm ci` in frontend/, or point this gate at the right root.')
        return 1

    r = subprocess.run(
        [binary, '--no-config-lookup', '--config', CONFIG, '--format', 'json', *targets],
        capture_output=True, text=True, cwd=root)
    try:
        report = json.loads(r.stdout or '[]')
    except json.JSONDecodeError:
        print('check_harness_no_undef: FAIL -- eslint produced no parsable report')
        print((r.stderr or r.stdout or '').strip()[:1500])
        return 1

    # ⚠ A file eslint declined to read is reported with zero messages, which is
    # indistinguishable from a clean one in the counts. Say it out loud rather
    # than letting it pass as coverage.
    skipped = [x for x in report
               if any('outside of base path' in (m.get('message') or '')
                      or 'ignored' in (m.get('message') or '').lower()
                      for m in x.get('messages', []))]
    bad = [(os.path.relpath(x['filePath'], root), m)
           for x in report
           for m in x.get('messages', [])
           if m.get('ruleId') == 'no-undef']

    if skipped:
        print(f'check_harness_no_undef: FAIL -- eslint SKIPPED {len(skipped)} file(s); '
              'a skipped file counts as unchecked, not as clean')
        for x in skipped[:10]:
            print(f'    {os.path.relpath(x["filePath"], root)}')
        return 1

    if bad:
        print(f'check_harness_no_undef: FAIL -- {len(bad)} ghost reference(s) '
              f'in {len({b[0] for b in bad})} of {len(targets)} .cjs file(s)')
        for rel, m in bad:
            print(f'    {rel}:{m.get("line")}: {m.get("message")}')
        print('    A harness referencing a symbol that does not exist throws on the')
        print('    first statement it reaches -- no assertion runs, and a run that')
        print('    never happened reads like a pass.')
        return 1

    print(f'check_harness_no_undef: OK ({len(targets)} .cjs file(s), no ghost references)')
    return 0


if __name__ == '__main__':
    sys.exit(main())
