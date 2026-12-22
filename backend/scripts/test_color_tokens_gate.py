#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Behaviour test for the colour-literal gate (T813).

The gate itself is the thing that keeps the class closed, so its rules need a
test of their own -- otherwise the cheapest way past a red build is to quietly
narrow the regex or drop an entry from CHROME_HEX, and nobody notices until the
next white island shows up in dark mode.

Five properties are pinned here:

  1. a chrome hex in an inline style FAILS (the T813 blind spot),
  2. a semantic colour and a Baserow-ish option colour PASS (family 2 and the
     non-chrome part of family 3 -- values, not styles),
  3. shorthand and uppercase spellings are the same colour as the long form,
  4. the ratchet still ratchets: baseline count = pass, one more = fail, and the
     allow marker exempts a single line,
  5. the dark-by-design viewers are skipped rather than baselined, and the skip
     is exact enough that a neighbouring file does not inherit it.

Run: python3 backend/scripts/test_color_tokens_gate.py
"""

import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
GATE = os.path.join(HERE, 'check_color_tokens.py')

failures = []


def build_root(tmp, sources, baseline=''):
    """Lay out a throwaway repo: {rel path under frontend/: file body}."""
    os.makedirs(os.path.join(tmp, 'backend', 'scripts'), exist_ok=True)
    for rel, body in sources.items():
        full = os.path.join(tmp, 'frontend', rel)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, 'w', encoding='utf-8') as fh:
            fh.write(body)
    with open(os.path.join(tmp, 'backend', 'scripts',
                           'color_tokens_baseline.txt'), 'w',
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
        check(label, (code == 1) == expect_fail,
              '(exit %d)\n%s' % (code, out))
        if expect_in_output:
            check('%s -- output names %s' % (label, expect_in_output),
                  expect_in_output in out, '\n%s' % out)
    finally:
        shutil.rmtree(tmp)


print('test_color_tokens_gate: chrome hexes in inline styles')
case('flat white background is caught',
     "export default () => <div style={{ background: '#ffffff' }} />;\n",
     expect_in_output='var(--surface)')
case('surface-2 grey is caught',
     "export default () => <span style={{ background: '#f3f4f6' }} />;\n",
     expect_in_output='var(--surface-2)')
case('hoisted const is caught too (not just style={{}})',
     "const chipBg = '#e5e7eb';\nexport default () => <b style={{ chipBg }} />;\n",
     expect_in_output='var(--line)')
case('SVG fill attribute is caught',
     'export default () => <svg><path fill="#9ca3af" /></svg>;\n',
     expect_in_output='var(--fg-faint)')

# T1490 moved the SEMANTIC three out of "stays a literal" and into the map. The
# two cases below used to assert the opposite, and they were right when written:
# the rule then was "there is no token to point at". `--danger` arrived in June,
# `--warn` in T1112, `--success` in T1490 -- so the assertion, not the code, is
# what had to change. (An assertion that outlives its rule is the same shape as
# the `text-white` sentence T1494 deleted from this file's docstring.)
print('test_color_tokens_gate: the semantic three are tokens now (T1490)')
case('destructive red is caught',
     "export default () => <b style={{ color: '#dc2626' }} />;\n",
     expect_in_output='var(--danger)')
case('status green is caught',
     "export default () => <b style={{ color: '#16a34a' }} />;\n",
     expect_in_output='var(--success)')
case('the class spelling is caught as well',
     'export default () => <b className="text-red-500" />;\n',
     expect_in_output='text-danger')

print('test_color_tokens_gate: family 3 stays a literal, and family 2 keeps ONE exemption')
case('brand orange passes',
     "export default () => <b style={{ color: '#f47c20' }} />;\n",
     expect_fail=False)
case('dark surface token value passes',
     "export const navy = { surface2: '#1b2739' };\n",
     expect_fail=False)

print('test_color_tokens_gate: spelling is not a hiding place')
case('shorthand #fff is the same colour as #ffffff',
     "export default () => <i style={{ background: '#fff' }} />;\n")
case('uppercase #F3F4F6 is the same colour as #f3f4f6',
     "export default () => <i style={{ background: '#F3F4F6' }} />;\n")
case('8-digit #ffffff80 is still white',
     "export default () => <i style={{ background: '#ffffff80' }} />;\n")
case('a longer id-looking token is not a colour',
     "export const anchor = '#f3f4f6abc123';\n",
     expect_fail=False)

print('test_color_tokens_gate: the ratchet still ratchets')
BODY_TWO = ("export default () => (\n"
            "  <div style={{ background: '#ffffff', borderColor: '#e5e7eb' }} />\n"
            ");\n")
case('at baseline: passes', BODY_TWO,
     baseline='2 src/Probe.jsx\n', expect_fail=False)
case('over baseline: fails', BODY_TWO, baseline='1 src/Probe.jsx\n')
case('allow marker exempts its own line',
     "export default () => (\n"
     "  <div style={{ background: '#ffffff' }} /> // edablo-lint-allow-literal\n"
     ");\n",
     expect_fail=False)
case('class literals and hexes share one count',
     "export default () => (\n"
     "  <div className=\"bg-white\" style={{ borderColor: '#e5e7eb' }} />\n"
     ");\n",
     baseline='2 src/Probe.jsx\n', expect_fail=False)

print('test_color_tokens_gate: comments are not code')
case('a hex inside a // comment is ignored',
     "export default () => <b />; // was background: '#ffffff'\n",
     expect_fail=False)

print('test_color_tokens_gate: a token fallback is not a literal')
case('var(--line, #e5e7eb) passes',
     "export default () => <b style={{ borderColor: 'var(--line, #e5e7eb)' }} />;\n",
     expect_fail=False)
case('nested fallback passes too',
     "export default () => <b style={{ background: 'var(--surface, var(--canvas, #fff))' }} />;\n",
     expect_fail=False)
case('a bare hex on the same line as a fallback still fails',
     "export default () => (\n"
     "  <b style={{ borderColor: 'var(--line, #e5e7eb)', background: '#f3f4f6' }} />\n"
     ");\n",
     expect_in_output='var(--surface-2)')

print('test_color_tokens_gate: dark-by-design files are not debt')
DARK_BODY = ("export default () => (\n"
             "  <div style={{ background: '#111827', color: '#e5e7eb' }} />\n"
             ");\n")
case('the file preview lightbox is skipped, not baselined', DARK_BODY,
     expect_fail=False, path='src/components/FilePreviewModal.jsx',
     expect_in_output='dark by design')
case('the pdf viewer is skipped too', DARK_BODY,
     expect_fail=False, path='src/components/PdfViewer.jsx')
case('the CAD viewers are skipped by directory', DARK_BODY,
     expect_fail=False, path='src/widgets/CadViewer/StepView.jsx')
case('a lookalike outside the list is still guarded', DARK_BODY,
     path='src/components/FilePreviewModalFooter.jsx')

print('')
if failures:
    print('test_color_tokens_gate: %d FAILURE(S)' % len(failures))
    sys.exit(1)
print('test_color_tokens_gate: all checks passed')
