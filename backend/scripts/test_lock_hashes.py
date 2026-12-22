#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_lock_hashes.py -- T2496: the locks carry checksums, the gate
sees every way to lose them, and the readers of a lock still get plain versions.
No network, no pip run.
"""
import os
import re
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
import check_lock_hashes as gate  # noqa: E402
import check_osv  # noqa: E402
import release_gate  # noqa: E402

fails = 0
WORKFLOW = '.github/workflows/ci.yml'
FILES = ['Dockerfile', 'requirements.txt', 'mcp/requirements.txt',
         gate.LOCK_NAME, gate.MCP_LOCK, gate.PYICU_LOCK]


def check(what, ok, detail=''):
    global fails
    print('%s  %s%s' % ('ok  ' if ok else 'FAIL', what, '' if ok else '  -- %s' % (detail,)))
    fails += not ok


def broken(path, change):
    """Problems of a copy of the tree in which `change` rewrote one file."""
    with tempfile.TemporaryDirectory() as tmp:
        for f in FILES:
            os.makedirs(os.path.dirname(os.path.join(tmp, f)), exist_ok=True)
            shutil.copy(os.path.join(ROOT, f), os.path.join(tmp, f))
        p = os.path.join(tmp, path)
        if path == WORKFLOW:
            os.makedirs(os.path.dirname(p))
            with open(p, 'w', encoding='utf-8') as fh:
                fh.write('run: pip install --require-hashes -r mcp/requirements.lock\n')
        with open(p, encoding='utf-8') as fh:
            text = fh.read()
        new = change(text)
        assert new != text, 'the change did not apply to ' + path
        with open(p, 'w', encoding='utf-8') as fh:
            fh.write(new)
        return gate.problems(tmp, workflows=True)[0]


found, count = gate.problems(ROOT)
check('the tree itself is clean', not found, found)
check('all three locks were read', count > 70, count)

cases = [
    ('a pin without checksums', gate.LOCK_NAME, lambda t: t + 'zzz==1.0\n', 'no checksum'),
    ('a checksum that is too short', gate.MCP_LOCK, lambda t: t.replace('sha256:', 'sha256:0', 1), 'not a sha256'),
    ('md5 instead of sha256', gate.PYICU_LOCK, lambda t: t.replace('sha256:', 'md5:', 1), 'not a sha256'),
    ('a range instead of a version', gate.LOCK_NAME, lambda t: t.replace('fastapi==', 'fastapi>=', 1), 'not a pinned'),
    ('a new requirement without a new lock', 'requirements.txt', lambda t: t + '\nzzz>=1\n', 'does not have it'),
    ('a range the lock is outside of', 'mcp/requirements.txt', lambda t: t.replace('mcp==', 'mcp==9', 1), 'allows mcp'),
    ('the MCP lock on another version of a shared package', gate.MCP_LOCK,
     lambda t: t.replace('\nanyio==', '\nanyio==9', 1), 'disagree on anyio'),
    ('PyICU on another version than the gate says', gate.PYICU_LOCK,
     lambda t: t.replace('pyicu==2', 'pyicu==3', 1), 'PYICU_PINS'),
    ('the image installs without the flag', 'Dockerfile',
     lambda t: t.replace('--require-hashes --only', '--only', 1), 'without --require-hashes'),
    ('CI installs without the flag', WORKFLOW,
     lambda t: t.replace('--require-hashes ', ''), 'without --require-hashes'),
    ('CI installs the ranges', WORKFLOW,
     lambda t: t.replace('-r mcp/requirements.lock', '-r mcp/requirements.txt'), 'installs version ranges'),
]
for what, path, change, expect in cases:
    got = broken(path, change)
    check('refused: ' + what, any(expect in p for p in got), got)

pins = gate.read_pins('# x==9\na-b==1.2 \\\n    --hash=sha256:aa \\\n    --hash=sha256:bb\nC_d==3\n')
check('read_pins: with and without checksums', pins == {'a-b': ('1.2', ['aa', 'bb']), 'c-d': ('3', [])}, pins)

osv = check_osv.pypi_pins(ROOT)
want = set()
for lock in (gate.LOCK_NAME, gate.MCP_LOCK):           # T2501: the MCP lock ships in the image too
    with open(os.path.join(ROOT, lock), encoding='utf-8') as fh:
        want |= {(n, v) for n, (v, _h) in gate.read_pins(fh.read()).items()}
check('the advisory scan asks about plain versions, every package of both locks, once each',
      {(gate.norm(n), v) for _e, n, v in osv} == want and len(osv) == len(want), osv[:3])
with open(os.path.join(ROOT, '.github/workflows/security-scan.yml'), encoding='utf-8') as fh:
    scan = fh.read()
check('a push that changes a scanned lock starts the scan',
      all("- '%s'" % f in scan for f in (gate.LOCK_NAME, gate.MCP_LOCK, 'mcp/requirements.txt')))
check('and the release gate asks for a new scan after it',
      set(re.findall(r"^ +- '([^'*]+)'$", scan, re.M)) - {'20 4 * * *'} == set(release_gate.SCAN_PATHS_FALLBACK),
      release_gate.SCAN_PATHS_FALLBACK)

print('test_lock_hashes: %s' % ('FAILED %d' % fails if fails else 'OK'))
sys.exit(1 if fails else 0)
