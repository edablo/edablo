#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Behaviour test for the icon-size gate (T956 S4).

The gate is what keeps the chrome scale closed, so its rules need pinning --
otherwise the cheapest way past a red build is to widen ON_SCALE or drop the
illustration cutoff, and nobody notices until the topbar starts vibrating again.

Six properties are pinned here:

  1. the scale passes (12 / 14 / 16) and everything between 8 and 17 fails,
  2. illustrations (>= 18) are out of scope entirely -- 18, 36, 64 all pass,
     which is the difference between this gate and a naive "one size" rule,
  3. sub-12 sizes are still counted once, but reported as ILLEGIBLE so the
     nineteen meaning-carrying 9/10 px icons read as the debt they are,
  4. the ratchet still ratchets: at baseline pass, one more fail,
  5. the allow marker exempts its own line and does not leak to the next --
     this is the escape hatch for the label rule the gate cannot see,
  6. a non-numeric size is skipped rather than guessed, and comments are not
     code.

Run: python3 backend/scripts/test_icon_sizes_gate.py
"""

import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
GATE = os.path.join(HERE, 'check_icon_sizes.py')

failures = []


def build_root(tmp, sources, baseline=''):
    os.makedirs(os.path.join(tmp, 'backend', 'scripts'), exist_ok=True)
    for rel, body in sources.items():
        full = os.path.join(tmp, 'frontend', rel)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, 'w', encoding='utf-8') as fh:
            fh.write(body)
    with open(os.path.join(tmp, 'backend', 'scripts',
                           'icon_sizes_baseline.txt'), 'w',
              encoding='utf-8') as fh:
        fh.write(baseline)


def run_gate(root, *files):
    proc = subprocess.run(
        [sys.executable, GATE, '--root', root] + list(files),
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    return proc.returncode, proc.stdout.decode()


def check(label, cond, detail=''):
    if cond:
        print('  ok   %s' % label)
    else:
        print('  FAIL %s %s' % (label, detail))
        failures.append(label)


def case(label, body, baseline='', expect_fail=True, expect_in_output=None,
         path='src/Probe.jsx'):
    tmp = tempfile.mkdtemp()
    try:
        build_root(tmp, {path: body}, baseline)
        code, out = run_gate(tmp, path)
        check(label, (code == 1) == expect_fail, '(exit %d)\n%s' % (code, out))
        if expect_in_output:
            check('%s -- output names %s' % (label, expect_in_output),
                  expect_in_output in out, '\n%s' % out)
    finally:
        shutil.rmtree(tmp)


def icon(n):
    return 'export default () => <Search size={%d} />;\n' % n


print('test_icon_sizes_gate: the chrome scale passes')
for n in (12, 14, 16):
    case('size={%d} passes' % n, icon(n), expect_fail=False)

print('test_icon_sizes_gate: everything else in the chrome band fails')
for n in (11, 13, 15, 17):
    case('size={%d} fails' % n, icon(n))

print('test_icon_sizes_gate: illustrations are out of scope')
for n in (18, 20, 26, 36, 48, 64):
    case('size={%d} is an illustration and passes' % n, icon(n),
         expect_fail=False)
case('an illustration next to an off-scale chrome icon does not hide it',
     'export default () => (\n'
     '  <><Img size={64} /><Search size={13} /></>\n'
     ');\n')

print('test_icon_sizes_gate: the truly small are called out, not just counted')
case('size={9} is reported as illegible', icon(9),
     expect_in_output='ILLEGIBLE')
case('size={10} is reported as illegible', icon(10),
     expect_in_output='ILLEGIBLE')
case('size={11} is off-scale but NOT called illegible -- it is 1px out', icon(11))
case('size={13} is off-scale but NOT called illegible', icon(13))
case('11 and 13 report their value without the illegible label',
     icon(11) + icon(13), expect_in_output='size={11')
case('a small size still counts exactly once against the baseline',
     icon(9), baseline='1 src/Probe.jsx\n', expect_fail=False)

print('test_icon_sizes_gate: the ratchet still ratchets')
TWO = icon(13) + icon(15)
case('at baseline: passes', TWO, baseline='2 src/Probe.jsx\n',
     expect_fail=False)
case('over baseline: fails', TWO, baseline='1 src/Probe.jsx\n')

print('test_icon_sizes_gate: the marker is the label-rule escape hatch')
case('marker exempts its own line',
     'export default () => <MonitorUp size={13} />; // edablo-lint-allow-icon-size: next to text-[11px]\n',
     expect_fail=False)
case('marker does NOT cover the next line',
     'export default () => (\n'
     '  <><A size={13} /> {/* edablo-lint-allow-icon-size */}\n'
     '  <B size={13} /></>\n'
     ');\n')

print('test_icon_sizes_gate: spelling is not a hiding place')
case('a variable size is skipped, not guessed',
     'export default () => <Search size={iconSize} />;\n', expect_fail=False)
case('multi-line JSX is still read (the tag is on another line)',
     'export default () => (\n'
     '  <SvgIcon\n'
     '    id="x"\n'
     '    size={13}\n'
     '  />\n'
     ');\n')
case('a commented-out size is ignored',
     'export default () => <b />; // <Search size={13} />\n',
     expect_fail=False)
case('a block comment mentioning a size is ignored',
     '/* the old chip used size={9} */\nexport default () => <b />;\n',
     expect_fail=False)

print('')
if failures:
    print('test_icon_sizes_gate: %d FAILURE(S)' % len(failures))
    sys.exit(1)
print('test_icon_sizes_gate: all checks passed')
