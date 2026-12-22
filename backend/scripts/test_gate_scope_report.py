#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The six token gates must say WHAT THEY LOOKED AT, not just whether it was clean (T1597).

WHY THIS EXISTS. A gate is green exactly as far as it looked, and these six never
said how far that was: `check_color_tokens.py --root .` with no file list iterated
an empty list and exited 0 with no output, indistinguishable from a clean run over
300 files. That is the third return of KL-682, and the two earlier ones were about
the CALLER's discipline; this one needed no mistake by the caller at all.

Measured 2026-09-07 while writing T1496's mutation control: a tree-wide run of
check_radius_tokens returned 0, and that zero was used as evidence that a planted
mutation did NOT trip the gate. The gate had read nothing. A silent pass can be
worse than a false one -- it can become the control.

Three states, and this file pins that all six agree on all three:
  no files at all              -> exit 2, "no files given"   (NO DATA, not a pass)
  files, none of them frontend -> exit 0, "nothing checked"  (legitimate: edablo-lint
                                  hands every gate the same unfiltered list, so a
                                  backend-only commit arrives like this)
  real frontend files          -> exit 0, "OK (N file(s) checked"

and a fourth that guards the other direction: a planted violation must still FAIL.
Without it, "print a count" could be satisfied by a gate that stopped checking.

Run: python3 backend/scripts/test_gate_scope_report.py
"""

import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))

# gate -> (baseline file name, a source that violates THAT gate)
GATES = {
    'check_color_tokens':   ('color_tokens_baseline.txt',
                             "export default () => <div style={{ color: '#dc2626' }} />;\n"),
    'check_radius_tokens':  ('radius_tokens_baseline.txt',
                             "export default () => <div className=\"rounded-md\" />;\n"),
    'check_icon_sizes':     ('icon_sizes_baseline.txt',
                             "export default () => <Check size={13} />;\n"),
    'check_shadow_tokens':  ('shadow_tokens_baseline.txt',
                             "export default () => <div className=\"shadow-lg\" />;\n"),
    'check_font_tokens':    ('font_tokens_baseline.txt',
                             "export default () => <div className=\"text-[13px]\" />;\n"),
    'check_select_metrics': ('select_metrics_baseline.txt',
                             "export default () => <select className=\"h-8 px-3\" />;\n"),
}

failures = []


def check(name, cond, detail=''):
    print('  %s   %s%s' % ('ok ' if cond else 'FAIL', name,
                           '' if cond else '   -- ' + str(detail)))
    if not cond:
        failures.append(name)


def run(gate, root, *files):
    r = subprocess.run([sys.executable, os.path.join(HERE, gate + '.py'),
                        '--root', root] + list(files),
                       capture_output=True, text=True)
    return r.returncode, (r.stdout + r.stderr)


def make_root(tmp, baseline_name, sources):
    os.makedirs(os.path.join(tmp, 'backend', 'scripts'), exist_ok=True)
    os.makedirs(os.path.join(tmp, 'frontend', 'src'), exist_ok=True)
    open(os.path.join(tmp, 'backend', 'scripts', baseline_name), 'w').write('')
    for rel, body in sources.items():
        path = os.path.join(tmp, 'frontend', rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        open(path, 'w').write(body)


for gate, (baseline_name, bad_source) in sorted(GATES.items()):
    print('\n%s' % gate)
    with tempfile.TemporaryDirectory() as tmp:
        make_root(tmp, baseline_name, {
            'src/clean.jsx': "export default () => <div className=\"rounded-xl\" />;\n",
            'src/bad.jsx': bad_source,
        })
        py = os.path.join(tmp, 'backend', 'scripts', 'somefile.py')
        open(py, 'w').write('x = 1\n')

        rc, out = run(gate, tmp)
        check('no files at all is exit 2, not a pass', rc == 2, 'rc=%d' % rc)
        check('and it says so', 'no files given' in out, out.strip()[:90])

        rc, out = run(gate, tmp, py)
        check('a set with no frontend source passes', rc == 0, 'rc=%d' % rc)
        check('but says it checked nothing', 'nothing checked' in out, out.strip()[:90])

        rc, out = run(gate, tmp, os.path.join(tmp, 'frontend', 'src', 'clean.jsx'))
        check('a clean frontend file passes', rc == 0, 'rc=%d' % rc)
        check('and reports the scope it covered',
              'OK (1 file(s) checked' in out, out.strip()[:90])

        rc, out = run(gate, tmp, os.path.join(tmp, 'frontend', 'src', 'bad.jsx'))
        check('a planted violation still FAILS', rc == 1, 'rc=%d out=%s' % (rc, out.strip()[:70]))

print('')
if failures:
    print('test_gate_scope_report: %d FAILURE(S)' % len(failures))
    sys.exit(1)
print('test_gate_scope_report: all six gates agree on all four states')
