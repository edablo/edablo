#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Behaviour test for the select-metrics gate (T968 S4).

Pinned properties:
  1. a string-literal className with metric utilities on a <select> fails,
     across the metric families (h-, px-, py-, text-<size>, min-h-,
     arbitrary px-[...]),
  2. expression classNames pass BY CONSTRUCTION: selectCls(...), a DENSITY
     template literal, a composed identifier, a {...spread} tag with no
     className at all -- these are exactly the runtime-exception spellings
     (PublicFormBody, FieldDisplay) so no marker is needed for them,
  3. a literal WITHOUT metrics ("appearance-none") passes -- cosmetics are
     not density,
  4. same-line neighbour immunity: an earlier element's literal className on
     the select's line is not read as the select's,
  5. multi-line tags are read across the window,
  6. the ratchet still ratchets; the marker exempts its tag line; a
     commented-out select is not code.

Run: python3 backend/scripts/test_select_metrics_gate.py
"""

import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
GATE = os.path.join(HERE, 'check_select_metrics.py')

failures = []


def build_root(tmp, sources, baseline=''):
    os.makedirs(os.path.join(tmp, 'backend', 'scripts'), exist_ok=True)
    for rel, body in sources.items():
        full = os.path.join(tmp, 'frontend', rel)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, 'w', encoding='utf-8') as fh:
            fh.write(body)
    with open(os.path.join(tmp, 'backend', 'scripts',
                           'select_metrics_baseline.txt'), 'w',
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


def case(label, body, baseline='', expect_fail=True, path='src/Probe.jsx'):
    tmp = tempfile.mkdtemp()
    try:
        build_root(tmp, {path: body}, baseline)
        code, out = run_gate(tmp, path)
        check(label, (code == 1) == expect_fail, '(exit %d)\n%s' % (code, out))
    finally:
        shutil.rmtree(tmp)


def sel(cls_attr):
    return 'export default () => (<select %s><option/></select>);\n' % cls_attr


print('test_select_metrics_gate: literal metrics fail')
case('text-sm px-2 literal fails', sel('className="text-sm px-2 py-1 border"'))
case('h- literal fails', sel('className="h-9 border"'))
case('min-h- literal fails', sel('className="min-h-[36px]"'))
case('arbitrary px-[...] literal fails', sel('className="px-[9px]"'))
case('text-2xs literal fails too (size is size)', sel('className="text-2xs"'))

print('test_select_metrics_gate: expressions pass by construction')
case('selectCls() passes', sel("className={selectCls('inline')}"), expect_fail=False)
case('DENSITY template passes',
     sel('className={`${DENSITY.inline.box} ${DENSITY.inline.text} rounded-lg`}'),
     expect_fail=False)
case('composed identifier passes', sel('className={inputCls + " bg-surface"}'),
     expect_fail=False)
case('spread tag with no className passes', sel('{...common}'),
     expect_fail=False)

print('test_select_metrics_gate: literals without metrics are cosmetics')
case('"appearance-none" literal passes', sel('className="appearance-none"'),
     expect_fail=False)

print('test_select_metrics_gate: neighbours and multi-line tags')
case('same-line neighbour literal is not the select\'s',
     'export default () => (<i><b className="text-xs">x</b>'
     '<select className={selectCls()}><option/></select></i>);\n',
     expect_fail=False)
case('multi-line tag literal is found',
     'export default () => (\n'
     '  <select\n'
     '    value="x"\n'
     '    className="text-sm px-2 py-1"\n'
     '  ><option/></select>\n'
     ');\n')

print('test_select_metrics_gate: ratchet, marker, comments')
case('at baseline passes', sel('className="text-sm px-2"'),
     baseline='1 src/Probe.jsx\n', expect_fail=False)
case('over baseline fails', sel('className="text-sm px-2"') +
     sel('className="h-7 px-2"'), baseline='1 src/Probe.jsx\n')
case('marker exempts the tag line',
     'export default () => (<select className="text-sm px-2" /* edablo-lint-allow-select: exotic embed */><option/></select>);\n',
     expect_fail=False)
case('a commented-out select is not code',
     'export default () => <b />; // <select className="text-sm px-2">\n',
     expect_fail=False)

print('')
if failures:
    print('test_select_metrics_gate: %d FAILURE(S)' % len(failures))
    sys.exit(1)
print('test_select_metrics_gate: all checks passed')
