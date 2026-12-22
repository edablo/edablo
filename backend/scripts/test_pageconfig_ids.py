#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""test_pageconfig_ids: the page-config integrity gate is itself under test (T834 S3).

The gate (check_pageconfig_ids.py, T830 S2) exists because a file named
pg_A.json once carried "pageId": "pg_B"; the backend clobber-guard then refused
every save to that page for six weeks and nothing noticed. A gate nobody tests
is the same shape of problem, one level up -- so: fixtures in tmp, all verdicts.

Special attention to the INCONCLUSIVE contract: a scan that found nothing must
NOT report success. That rule earned its keep within an hour of being written --
the gate's first wiring into edablo-info scanned an empty volume, and had empty
meant OK it would have certified the whole system clean without reading a file.

Pure stdlib + tempfile: no data root, no DB, no tenant. Runs anywhere, which is
why it can live in CI where the real volumes do not exist.
"""
import contextlib
import io
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import check_pageconfig_ids as gate   # noqa: E402

PASSES, FAILS = [], []


def check(label, got, want):
    if got != want:
        FAILS.append(label)
        print('FAIL  %s: got %r, want %r' % (label, got, want))
    else:
        PASSES.append(label)


def write_cfg(root, tenant, ns, page_id, body):
    d = os.path.join(root, tenant, ns, 'page_configs')
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, page_id + '.json')
    with open(path, 'w', encoding='utf-8') as fh:
        if isinstance(body, str):
            fh.write(body)
        else:
            json.dump(body, fh)
    return path


def run_main(argv):
    """gate.main() under a fixed argv -> (exit_code, stdout, stderr)."""
    out, err, old = io.StringIO(), io.StringIO(), sys.argv
    sys.argv = ['check_pageconfig_ids.py'] + argv
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = gate.main()
    finally:
        sys.argv = old
    return code, out.getvalue(), err.getvalue()


with tempfile.TemporaryDirectory() as tmp:
    # --- a healthy volume -------------------------------------------------
    clean = os.path.join(tmp, 'clean-data')
    write_cfg(clean, 'northwind', 'draft', 'pg_aaa', {'pageId': 'pg_aaa', '_v': 3})
    write_cfg(clean, 'northwind', 'live', 'pg_aaa', {'pageId': 'pg_aaa', '_v': 3})
    # No pageId at all is legacy-legal: the server fails open on it, so must the gate.
    write_cfg(clean, 'northwind', 'draft', 'pg_legacy', {'_v': 3})
    # Publish archives are immutable history -- a historical mismatch there is
    # unrepairable, so scanning them would be permanent noise.
    varch = os.path.join(clean, 'northwind', 'versions', 'v1', 'page_configs')
    os.makedirs(varch)
    with open(os.path.join(varch, 'pg_ghost.json'), 'w', encoding='utf-8') as fh:
        json.dump({'pageId': 'pg_somewhere_else'}, fh)

    per_root, checked, findings = gate.scan([clean])
    check('clean volume: no findings', findings, [])
    check('clean volume: draft+live scanned, versions/ skipped', checked, 3)
    check('explicit --data-root is authoritative (no auto-detected volumes)',
          [r['root'] for r in per_root], [os.path.realpath(clean)])
    code, out, _ = run_main(['--data-root', clean])
    check('clean volume: exit 0', code, 0)
    check('clean volume: reports OK', 'page-config ids OK' in out, True)
    code, out, _ = run_main(['--data-root', clean, '-q'])
    check('quiet mode: silent when clean', out.strip(), '')

    # --- the incident, reconstructed --------------------------------------
    broken = os.path.join(tmp, 'broken-data')
    write_cfg(broken, 'northwind', 'draft', 'pg_f7d108', {'pageId': 'pg_8fa7c9'})
    write_cfg(broken, 'northwind', 'draft', 'pg_ok', {'pageId': 'pg_ok'})
    write_cfg(broken, 'northwind', 'live', 'pg_torn', '{"pageId": "pg_torn"')  # truncated write

    _roots, _checked, findings = gate.scan([broken])
    check('foreign id and unreadable file both reported',
          sorted(f['file_id'] for f in findings), ['pg_f7d108', 'pg_torn'])
    mism = [f for f in findings if f['file_id'] == 'pg_f7d108'][0]
    check('finding names the foreign page', mism['body_id'], 'pg_8fa7c9')
    check('finding carries a usable path', mism['path'].endswith('pg_f7d108.json'), True)
    check('healthy sibling in the same dir is not flagged',
          [f for f in findings if f['file_id'] == 'pg_ok'], [])
    torn = [f for f in findings if f['file_id'] == 'pg_torn'][0]
    check('unparseable file is a finding, not a crash', bool(torn['error']), True)
    code, out, _ = run_main(['--data-root', broken])
    check('mismatch: exit 1', code, 1)
    check('mismatch: output names the file', 'pg_f7d108.json' in out, True)

    # --- scanned nothing: the verdict that must never be OK ---------------
    empty = os.path.join(tmp, 'empty-data')
    os.makedirs(empty)
    code, out, err = run_main(['--data-root', empty])
    check('nothing scanned: exit 2, never 0', code, 2)
    check('nothing scanned: says INCONCLUSIVE', 'INCONCLUSIVE' in err, True)
    check('nothing scanned: no OK line on stdout', 'ids OK' in out, False)
    code, out, _ = run_main(['--data-root', os.path.join(tmp, 'does-not-exist')])
    check('missing volume: exit 2, not a traceback', code, 2)

    # --- machine-readable mode agrees with the human one ------------------
    code, out, _ = run_main(['--data-root', broken, '--json'])
    check('json mode: exit 1 on mismatch', code, 1)
    check('json mode: findings serialised', len(json.loads(out)['findings']), 2)
    code, _, _ = run_main(['--data-root', empty, '--json'])
    check('json mode: exit 2 when nothing scanned', code, 2)

print('\n%d passed, %d failed' % (len(PASSES), len(FAILS)))
sys.exit(1 if FAILS else 0)
