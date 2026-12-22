#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Behaviour test for the corner-radius gate (T958 S4).

The gate is what keeps the radius scale closed, so its own rules need pinning --
otherwise the cheapest way past a red build is to widen ON_SCALE or drop the
surface rule, and nobody notices until menus drift apart again.

Six properties are pinned here:

  1. the scale passes and everything off it fails (bare `rounded`, sm, md, 3xl),
  2. `full` and `none` are identity shapes and pass anywhere,
  3. the SURFACE rule is hard: bg-popover below xl fails even at baseline, and
     a nested pill inside a popover does NOT trip it,
  4. the ratchet still ratchets: at baseline pass, one more fail,
  5. the allow marker exempts its own line -- the drag-ghost escape hatch,
  6. spelling is not a hiding place: directional variants are read, and an
     arbitrary value is an explicit opt-out rather than a silent bare match.

Run: python3 backend/scripts/test_radius_tokens_gate.py
"""

import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
GATE = os.path.join(HERE, 'check_radius_tokens.py')

failures = []


def build_root(tmp, sources, baseline='', surface_baseline=''):
    os.makedirs(os.path.join(tmp, 'backend', 'scripts'), exist_ok=True)
    for rel, body in sources.items():
        full = os.path.join(tmp, 'frontend', rel)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, 'w', encoding='utf-8') as fh:
            fh.write(body)
    with open(os.path.join(tmp, 'backend', 'scripts',
                           'radius_tokens_baseline.txt'), 'w',
              encoding='utf-8') as fh:
        fh.write(baseline)
    # T1594: the shadow-surface rule has its OWN baseline file. An absent file
    # reads as an empty baseline, which is what most fixtures want -- a fixture
    # that needs a debt row passes `surface_baseline`.
    with open(os.path.join(tmp, 'backend', 'scripts',
                           'radius_surface_baseline.txt'), 'w',
              encoding='utf-8') as fh:
        fh.write(surface_baseline)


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
         path='src/Probe.jsx', surface_baseline=''):
    tmp = tempfile.mkdtemp()
    try:
        build_root(tmp, {path: body}, baseline, surface_baseline)
        code, out = run_gate(tmp, path)
        check(label, (code == 1) == expect_fail, '(exit %d)\n%s' % (code, out))
        if expect_in_output:
            check('%s -- output names %s' % (label, expect_in_output),
                  expect_in_output in out, '\n%s' % out)
    finally:
        shutil.rmtree(tmp)


def div(cls):
    return 'export default () => <div className="%s" />;\n' % cls


print('test_radius_tokens_gate: the scale passes')
for cls in ('rounded-lg', 'rounded-xl', 'rounded-2xl'):
    case('%s passes' % cls, div(cls), expect_fail=False)

print('test_radius_tokens_gate: identity shapes pass anywhere')
case('rounded-full passes', div('rounded-full'), expect_fail=False)
case('rounded-none passes', div('rounded-none'), expect_fail=False)
case('rounded-full on a popover passes', div('bg-popover rounded-full'),
     expect_fail=False)

print('test_radius_tokens_gate: everything off the scale fails')
case('bare rounded is 4px and fails', div('rounded'),
     expect_in_output='bare `rounded`')
case('rounded-sm fails', div('rounded-sm'), expect_in_output='2px')
case('rounded-md fails', div('rounded-md'), expect_in_output='6px')
case('rounded-3xl fails', div('rounded-3xl'), expect_in_output='24px')

print('test_radius_tokens_gate: the surface rule is hard, not ratcheted')
case('bg-popover + rounded-lg fails', div('bg-popover rounded-lg'),
     expect_in_output='floating surface')
case('bg-popover + rounded-md fails', div('bg-popover rounded-md'))
case('bg-popover + rounded-lg fails EVEN at baseline',
     div('bg-popover rounded-lg'), baseline='9 src/Probe.jsx\n')
case('bg-popover + rounded-xl passes', div('bg-popover rounded-xl'),
     expect_fail=False)
case('bg-popover + rounded-2xl passes', div('bg-popover rounded-2xl'),
     expect_fail=False)
case('a popover on one line, a small pill on another, passes',
     'export default () => (\n'
     '  <div className="bg-popover rounded-xl">\n'
     '    <span className="rounded-full px-2" />\n'
     '  </div>\n'
     ');\n', expect_fail=False)

print('test_radius_tokens_gate: the ratchet still ratchets')
TWO = div('rounded-md') + div('rounded-sm')
case('at baseline: passes', TWO, baseline='2 src/Probe.jsx\n',
     expect_fail=False)
case('over baseline: fails', TWO, baseline='1 src/Probe.jsx\n')

print('test_radius_tokens_gate: the allow marker is the drag-ghost escape hatch')
case('marker exempts an off-scale radius',
     'export default () => <div className={"rounded-md" /* edablo-lint-allow-radius */} />;\n',
     expect_fail=False)
case('marker exempts a surface violation too',
     'export default () => <div className={"bg-popover rounded-lg" /* edablo-lint-allow-radius: drag ghost */} />;\n',
     expect_fail=False)
case('marker does NOT cover the next line',
     'export default () => (\n'
     '  <><i className={"rounded-md" /* edablo-lint-allow-radius */} />\n'
     '  <b className="rounded-md" /></>\n'
     ');\n')

print('test_radius_tokens_gate: spelling is not a hiding place')
case('rounded-t-md is read as md', div('rounded-t-md'), expect_in_output='6px')
case('rounded-bl-sm is read as sm', div('rounded-bl-sm'), expect_in_output='2px')
case('rounded-t-xl is on the scale', div('rounded-t-xl'), expect_fail=False)
case('bare rounded-t is 4px and fails', div('rounded-t'),
     expect_in_output='bare `rounded`')
case('an arbitrary value is an explicit opt-out, not a bare match',
     div('rounded-[7px]'), expect_fail=False)

print('test_radius_tokens_gate: comments are not code')
case('the word rounded in prose is ignored',
     'export default () => <b />; // the old chip had rounded corners\n',
     expect_fail=False)
case('a commented-out class is ignored',
     'export default () => <b />; // className="rounded-md"\n',
     expect_fail=False)

print('test_radius_tokens_gate: the inline spelling is read too (T963 S3)')


def inline(px):
    return ("export default () => <div style={{ borderRadius: "
            "'calc(%spx * var(--radius-factor, 1))' }} />;\n" % px)


for px in (8, 12, 16):
    case('inline calc(%spx) is on the scale' % px, inline(px), expect_fail=False)
for px in (4, 6, 10, 20):
    case('inline calc(%spx) is off the scale' % px, inline(px),
         expect_in_output='calc(%spx)' % px)
case('an inline surface below 12px fails the SURFACE rule',
     "export default () => <div style={{ background: 'var(--popover)', "
     "borderRadius: 'calc(8px * var(--radius-factor, 1))' }} />;\n",
     expect_in_output='floating surface')
case('an inline surface at 12px passes',
     "export default () => <div style={{ background: 'var(--popover)', "
     "borderRadius: 'calc(12px * var(--radius-factor, 1))' }} />;\n",
     expect_fail=False)
case('an inline surface at 16px passes (a modal)',
     "export default () => <div style={{ background: 'var(--popover)', "
     "borderRadius: 'calc(16px * var(--radius-factor, 1))' }} />;\n",
     expect_fail=False)
case('a pill radius carries no calc() and is never matched',
     "export default () => <div style={{ background: 'var(--popover)', "
     "borderRadius: 999 }} />;\n", expect_fail=False)
case('the class spelling still fails next to an inline surface token',
     "export default () => <div className=\"rounded-lg\" "
     "style={{ background: 'var(--popover)' }} />;\n",
     expect_in_output='floating surface')

# --- T1496: the THIRD spelling. Until this ticket the gate read a class and it
# read `calc(Npx * var(--radius-factor))`, and a radius written as a BARE number
# matched neither -- so `borderRadius: 2` passed in silence while DESIGN_style
# asserted as measured fact that no such thing existed in the tree. One did,
# from 2026-09-02. The three cases below are one positive and two negatives,
# because a pattern that fires on everything would satisfy the first alone.
case('a BARE inline radius is off the slider and fails',
     "export default () => <div style={{ borderRadius: 2 }} />;\n",
     expect_in_output='bare 2')
case('a bare radius in string form fails too',
     "export default () => <div style={{ borderRadius: '3px' }} />;\n",
     expect_in_output='bare 3')
case('an identity pill (999) is still never matched',
     "export default () => <div style={{ borderRadius: 999 }} />;\n",
     expect_fail=False)
case('an identity circle (50%) is still never matched',
     "export default () => <div style={{ borderRadius: '50%' }} />;\n",
     expect_fail=False)
case('the marker exempts a bare radius on its own line',
     "export default () => <div style={{ borderRadius: 2 "
     "/* edablo-lint-allow-radius: micro-element */ }} />;\n",
     expect_fail=False)
case('a bare radius on the scale is still not the scale -- calc() is the point',
     "export default () => <div style={{ borderRadius: 8 }} />;\n",
     expect_in_output='bare 8')
case('the calc() spelling on the scale still passes (the old rule lives)',
     "export default () => <div style={{ "
     "borderRadius: 'calc(8px * var(--radius-factor, 1))' }} />;\n",
     expect_fail=False)

# --- T1594: shadow-menu is the SECOND marker of a floating surface -----------
# A menu drawn on `bg-surface` carries no popover token, so the surface rule was
# blind to it: widgets/Timeline/UnscheduledPanel.jsx sat at rounded-lg (8px)
# where the scale says xl (12) for a week, with this gate green the whole time.
# T1493 fixed that panel by hand; nothing stopped the next one.
#
# Unlike the popover half, this family is RATCHETED rather than hard, and the
# reason is a measurement, not a preference: the popover markers stand at ZERO
# violations and the shadow markers at 26 across 21 files. A hard rule would have
# stopped the fleet on its first push instead of guarding anything.
case('shadow-menu below xl fails when the file is not baselined',
     "export default () => <div className=\"bg-surface shadow-menu rounded-lg\" />;\n",
     expect_in_output='shadow-menu (T1594)')
case('the inline spelling var(--shadow-menu) is read too',
     "export default () => <div style={{ boxShadow: 'var(--shadow-menu)', "
     "borderRadius: 'calc(8px * var(--radius-factor, 1))' }} />;\n",
     expect_in_output='shadow-menu (T1594)')
case('shadow-menu AT xl passes',
     "export default () => <div className=\"bg-surface shadow-menu rounded-xl\" />;\n",
     expect_fail=False)
case('shadow-menu at 2xl passes (a modal is not less than a menu)',
     "export default () => <div className=\"bg-surface shadow-menu rounded-2xl\" />;\n",
     expect_fail=False)
case('a baselined file at its number passes -- this is DEBT, not a new failure',
     "export default () => <div className=\"bg-surface shadow-menu rounded-lg\" />;\n",
     surface_baseline='1 src/Probe.jsx\n', expect_fail=False)
case('one MORE than the baseline fails',
     "export default () => <><div className=\"shadow-menu rounded-lg\" />"
     "<div className=\"shadow-menu rounded-md\" /></>;\n",
     surface_baseline='1 src/Probe.jsx\n', expect_in_output='baseline 1')
case('paying one off is reported so it can be locked in',
     "export default () => <div className=\"bg-surface shadow-menu rounded-xl\" />;\n",
     surface_baseline='1 src/Probe.jsx\n', expect_fail=False,
     expect_in_output='is down to 0 floating surface')
case('the exception marker still releases the line',
     "export default () => <div className=\"bg-surface shadow-menu rounded-lg\" "
     "/>;   // edablo-lint-allow-radius: a card that lifts, not a menu\n",
     expect_fail=False)
# The negative that keeps the marker honest: shadow-menu is not a licence to
# widen the rest of the rule. A radius off the SCALE is still off the scale.
case('a shadow-menu surface at xl does not excuse an off-scale radius elsewhere',
     "export default () => <><div className=\"shadow-menu rounded-xl\" />"
     "<div className=\"rounded-md\" /></>;\n",
     expect_in_output='off-scale')
# And the popover half must stay HARD -- it has no baseline and must not gain one.
case('a popover below xl still fails even with a shadow baseline present',
     "export default () => <div className=\"bg-popover rounded-lg\" />;\n",
     surface_baseline='9 src/Probe.jsx\n', expect_in_output='floating surface')

print('')
if failures:
    print('test_radius_tokens_gate: %d FAILURE(S)' % len(failures))
    sys.exit(1)
print('test_radius_tokens_gate: all checks passed')
