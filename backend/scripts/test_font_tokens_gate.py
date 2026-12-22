#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Behaviour test for the lettering gate (T971 S4).

Pinned properties, mirroring the sibling gate tests:
  1. named size classes pass everywhere -- text-2xs above all, since the whole
     step exists so 11px has a NAME,
  2. arbitrary length classes fail: px, rem, em; a colour arbitrary value
     (text-[#fff]) is NOT a size and is ignored,
  3. inline numeric fontSize fails in plain / quoted / half-size spellings;
     a DYNAMIC value (fontSize: sz.font) is not a literal and passes,
  4. below-legible labelling: literals under 11px carry the burn-down label,
  5. the Chart/CadViewer path exclusion: inline fontSize there is a library
     option, not CSS -- ignored; the CLASS spelling is still checked there,
  6. the ratchet still ratchets,
  7. the allow marker exempts its own line only; comments are not code.

Run: python3 backend/scripts/test_font_tokens_gate.py
"""

import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
GATE = os.path.join(HERE, 'check_font_tokens.py')

failures = []


def build_root(tmp, sources, baseline=''):
    os.makedirs(os.path.join(tmp, 'backend', 'scripts'), exist_ok=True)
    for rel, body in sources.items():
        full = os.path.join(tmp, 'frontend', rel)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, 'w', encoding='utf-8') as fh:
            fh.write(body)
    with open(os.path.join(tmp, 'backend', 'scripts',
                           'font_tokens_baseline.txt'), 'w',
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


print('test_font_tokens_gate: the named scale passes')
for cls in ('text-2xs', 'text-xs', 'text-sm', 'text-base', 'text-lg', 'text-2xl'):
    case('%s passes' % cls, div(cls), expect_fail=False)

print('test_font_tokens_gate: arbitrary sizes fail; arbitrary colours are not sizes')
case('text-[11px] fails', div('text-[11px]'), expect_in_output='arbitrary size')
case('text-[1.2em] fails', div('text-[1.2em]'))
case('text-[0.8rem] fails', div('text-[0.8rem]'))
case('text-[#ffffff] is a colour, passes', div('text-[#ffffff]'), expect_fail=False)

print('test_font_tokens_gate: inline numeric fontSize')
case('fontSize: 12 fails',
     "export default () => <div style={{ fontSize: 12 }} />;\n")
case("fontSize: '11px' fails",
     "export default () => <div style={{ fontSize: '11px' }} />;\n")
case('fontSize: 12.5 (half-size) fails',
     "export default () => <div style={{ fontSize: 12.5 }} />;\n")
case('fontSize: sz.font (dynamic) passes',
     "export default ({sz}) => <div style={{ fontSize: sz.font }} />;\n",
     expect_fail=False)

print('test_font_tokens_gate: below-legible labelling')
case('text-[9px] carries the label', div('text-[9px]'),
     expect_in_output='below-legible')
case('fontSize: 10 carries the label',
     "export default () => <div style={{ fontSize: 10 }} />;\n",
     expect_in_output='below-legible')

print('test_font_tokens_gate: the Chart/CadViewer inline exclusion')
case('inline fontSize under widgets/Chart is a lib option, passes',
     "export const opts = { plugins: { legend: { labels: { fontSize: 11 } } } };\n",
     expect_fail=False, path='src/widgets/Chart/options.js')
case('the CLASS spelling under widgets/Chart is still checked',
     div('text-[10px]'), path='src/widgets/Chart/Legend.jsx')

print('test_font_tokens_gate: the ratchet still ratchets')
TWO = div('text-[10px]') + "export const s = { fontSize: 12 };\n"
case('at baseline: passes', TWO, baseline='2 src/Probe.jsx\n', expect_fail=False)
case('over baseline: fails', TWO, baseline='1 src/Probe.jsx\n')

print('test_font_tokens_gate: marker and comments')
case('marker exempts its own line',
     'export default () => <div className={"text-[10px]" /* edablo-lint-allow-font: micro badge */} />;\n',
     expect_fail=False)
case('marker does NOT cover the next line',
     'export default () => (\n'
     '  <><i className={"text-[10px]" /* edablo-lint-allow-font */} />\n'
     '  <b className="text-[10px]" /></>\n'
     ');\n')
case('a commented-out size is ignored',
     'export default () => <b />; // className="text-[9px]" fontSize: 8\n',
     expect_fail=False)

print('')
if failures:
    print('test_font_tokens_gate: %d FAILURE(S)' % len(failures))
    sys.exit(1)
print('test_font_tokens_gate: all checks passed')
