#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Behaviour test for the elevation gate (T964 S4).

Pinned properties, mirroring the sibling gate tests:
  1. the scale passes (shadow-menu, shadow-modal) and the out-of-scope trio
     (sm, inner, none) plus arbitrary values pass everywhere,
  2. every raw elevation fails: bare `shadow`, md, lg, xl, 2xl,
  3. inline boxShadow: a var(--shadow-*) resolves, a literal is debt,
  4. the SURFACE rule is hard: bg-popover + raw class fails even at baseline;
     bg-popover + token passes; the rule does NOT extend to inline literals
     (documented asymmetry, they are rule-A debt),
  5. the ratchet still ratchets,
  6. the allow marker exempts its own line only; comments are not code.

Run: python3 backend/scripts/test_shadow_tokens_gate.py
"""

import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
GATE = os.path.join(HERE, 'check_shadow_tokens.py')

failures = []


def build_root(tmp, sources, baseline=''):
    os.makedirs(os.path.join(tmp, 'backend', 'scripts'), exist_ok=True)
    for rel, body in sources.items():
        full = os.path.join(tmp, 'frontend', rel)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, 'w', encoding='utf-8') as fh:
            fh.write(body)
    with open(os.path.join(tmp, 'backend', 'scripts',
                           'shadow_tokens_baseline.txt'), 'w',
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


def div(cls):
    return 'export default () => <div className="%s" />;\n' % cls


print('test_shadow_tokens_gate: the scale and the out-of-scope trio pass')
for cls in ('shadow-menu', 'shadow-modal', 'shadow-sm', 'shadow-inner',
            'shadow-none', 'shadow-[0_2px_4px_rgba(0,0,0,0.3)]'):
    case('%s passes' % cls, div(cls), expect_fail=False)

print('test_shadow_tokens_gate: every raw elevation fails')
case('bare shadow fails', div('shadow'), expect_in_output='bare `shadow`')
for cls in ('shadow-md', 'shadow-lg', 'shadow-xl', 'shadow-2xl'):
    case('%s fails' % cls, div(cls), expect_in_output=cls)

print('test_shadow_tokens_gate: inline spelling')
case('boxShadow var(--shadow-menu) passes',
     "export default () => <div style={{ boxShadow: 'var(--shadow-menu)' }} />;\n",
     expect_fail=False)
case('boxShadow var(--shadow-modal) passes',
     "export default () => <div style={{ boxShadow: 'var(--shadow-modal)' }} />;\n",
     expect_fail=False)
case("boxShadow 'none' passes",
     "export default () => <div style={{ boxShadow: 'none' }} />;\n",
     expect_fail=False)
case('an rgba literal is debt',
     "export default () => <div style={{ boxShadow: '0 8px 24px rgba(0,0,0,0.14)' }} />;\n",
     expect_in_output='inline literal')
case('a glow literal is a ring, not an elevation -- exempt',
     "export default () => <div style={{ boxShadow: '0 0 6px rgb(var(--accent-rgb) / 0.55)' }} />;\n",
     expect_fail=False)
case('an inset shadow is a recess, shadow-inner family -- exempt',
     "export default () => <div style={{ boxShadow: 'inset 0 0 0 2px var(--accent)' }} />;\n",
     expect_fail=False)

print('test_shadow_tokens_gate: the surface rule is hard, class spelling only')
case('bg-popover + shadow-lg fails', div('bg-popover shadow-lg'),
     expect_in_output='floating surface')
case('bg-popover + shadow-lg fails EVEN at baseline',
     div('bg-popover shadow-lg'), baseline='9 src/Probe.jsx\n')
case('bg-popover + shadow-menu passes', div('bg-popover shadow-menu'),
     expect_fail=False)
case('bg-popover + shadow-modal passes', div('bg-popover shadow-modal'),
     expect_fail=False)
case('bg-popover + shadow-sm passes (out of scope stays out)',
     div('bg-popover shadow-sm'), expect_fail=False)
case('inline literal next to var(--popover) is rule-A debt, not a surface hit',
     "export default () => <div style={{ background: 'var(--popover)', "
     "boxShadow: '0 4px 16px rgba(0,0,0,0.10)' }} />;\n",
     baseline='1 src/Probe.jsx\n', expect_fail=False)

print('test_shadow_tokens_gate: the ratchet still ratchets')
TWO = div('shadow-lg') + div('shadow-xl')
case('at baseline: passes', TWO, baseline='2 src/Probe.jsx\n',
     expect_fail=False)
case('over baseline: fails', TWO, baseline='1 src/Probe.jsx\n')

print('test_shadow_tokens_gate: marker and comments')
case('marker exempts its own line, surface rule included',
     'export default () => <div className={"bg-popover shadow-2xl" /* edablo-lint-allow-shadow: tool window */} />;\n',
     expect_fail=False)
case('marker does NOT cover the next line',
     'export default () => (\n'
     '  <><i className={"shadow-lg" /* edablo-lint-allow-shadow */} />\n'
     '  <b className="shadow-lg" /></>\n'
     ');\n')
case('a commented-out class is ignored',
     'export default () => <b />; // className="shadow-lg"\n',
     expect_fail=False)
case('the word shadow in prose is ignored',
     '/* the old card had a drop shadow */\nexport default () => <b />;\n',
     expect_fail=False)

print('')
if failures:
    print('test_shadow_tokens_gate: %d FAILURE(S)' % len(failures))
    sys.exit(1)
print('test_shadow_tokens_gate: all checks passed')
