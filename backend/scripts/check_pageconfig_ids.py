#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Integrity gate: every page-config file must declare its OWN pageId (T830 S2).

Why this exists. A page-config file is named by its page id AND carries a
top-level `pageId` in the body. A save/navigate race once wrote page A's config
into page B's file, so B's file declared A's id. The divergence sat in the northwind
tenant for six weeks; the 409 clobber-guard (added a week AFTER the damage) then
refused every subsequent write to that page, making it silently unsaveable.
Nothing scanned for the condition -- it surfaced only because the frontend
happened to ship the 409 to GlitchTip. This closes that hole.

Multi-root by design: this box serves DEV out of <project>-serve-dev-data while
the beta channel reads the LIVE volume (edablo-data), so a single-root scan
would give a clean bill of health while a whole volume went unchecked.

`versions/` snapshots are deliberately EXCLUDED: immutable publish archives
where a historical mismatch is unrepairable and would be permanent noise.

Exit codes: 0 clean, 1 mismatch found, 2 inconclusive (nothing scanned).
"""
import argparse
import json
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_PROJECT_ROOT = os.path.dirname(os.path.dirname(_HERE))
NAMESPACES = ('draft', 'live')


def _volume_variants(tree):
    """Data volumes that can belong to a given tree. `<tree>-data` is the plain
    case, but a `*-dev` checkout shares the box with two more: the LIVE volume
    (`<base>-data`) and the volume DEV actually SERVES from
    (`<base>-serve-dev-data`, per PANEL_DIR). Anchoring only on the repo path
    finds neither -- run from /path/to/edablo it would scan the empty
    edablo-dev-data and report the whole system as unexamined."""
    yield tree + '-data'
    if tree.endswith('-dev'):
        base = tree[:-len('-dev')]
        yield base + '-data'
        yield base + '-serve-dev-data'


def _candidate_roots(explicit=None):
    """Every data volume this deployment might read from, order-preserving.
    Missing candidates are dropped later, so over-listing is safe and
    under-listing is not.

    An explicit --data-root is AUTHORITATIVE (T834 S3): auto-detection used to
    run alongside it, so a scan aimed at one volume still walked the machine's
    real ones. Harmless for a spot check, fatal for a fixture -- the verdict
    depended on which box the scan ran on, which is exactly the property a
    regression test cannot have."""
    if explicit:
        for e in explicit:
            yield e
        return
    if os.environ.get('PANEL_DATA_DIR'):
        yield os.environ['PANEL_DATA_DIR']
    for v in _volume_variants(_PROJECT_ROOT):
        yield v
    # Run from .worktrees/<tag>/ the tree-derived roots do not exist -- resolve
    # the main tree's volumes too, or this gate quietly scans nothing pre-commit.
    parts = _PROJECT_ROOT.split(os.sep)
    if len(parts) >= 3 and parts[-2] == '.worktrees':
        for v in _volume_variants(os.sep.join(parts[:-2])):
            yield v


def _resolve_roots(explicit=None):
    seen, roots = set(), []
    for cand in _candidate_roots(explicit):
        if not cand:
            continue
        real = os.path.realpath(cand)
        if real in seen or not os.path.isdir(real):
            continue
        seen.add(real)
        roots.append(real)
    return roots


def scan(explicit_roots=None):
    roots = _resolve_roots(explicit_roots)
    findings, per_root, checked = [], [], 0
    for root in roots:
        n = 0
        for tenant in sorted(os.listdir(root)):
            if tenant.startswith('.') or not os.path.isdir(os.path.join(root, tenant)):
                continue
            for ns in NAMESPACES:
                d = os.path.join(root, tenant, ns, 'page_configs')
                if not os.path.isdir(d):
                    continue
                for name in sorted(os.listdir(d)):
                    if not name.endswith('.json'):
                        continue
                    path, file_id = os.path.join(d, name), name[:-5]
                    n += 1
                    checked += 1
                    try:
                        with open(path, encoding='utf-8') as fh:
                            body = json.load(fh)
                    except Exception as exc:
                        findings.append({'path': path, 'file_id': file_id,
                                         'body_id': None, 'error': str(exc)})
                        continue
                    body_id = body.get('pageId') if isinstance(body, dict) else None
                    # An absent pageId is legacy-legal; the server fails open too.
                    if body_id and body_id != file_id:
                        findings.append({'path': path, 'file_id': file_id,
                                         'body_id': body_id, 'error': None})
        per_root.append({'root': root, 'files': n})
    return per_root, checked, findings


def main():
    ap = argparse.ArgumentParser(description='Check page-config pageId integrity (file name vs body).')
    ap.add_argument('--data-root', action='append', default=None,
                    help='explicit data volume; repeatable (default: auto-detect)')
    ap.add_argument('--json', action='store_true', help='machine-readable output')
    ap.add_argument('-q', '--quiet', action='store_true', help='print nothing when clean')
    args = ap.parse_args()

    per_root, checked, findings = scan(args.data_root)

    if args.json:
        print(json.dumps({'roots': per_root, 'checked': checked, 'findings': findings}, indent=2))
        return 1 if findings else (2 if checked == 0 else 0)

    # A gate that scanned nothing must NOT report success -- that silent-success
    # failure mode is the very thing this ticket exists to kill.
    if checked == 0:
        print('INCONCLUSIVE: no page-config files found.', file=sys.stderr)
        print('Roots tried: %s' % (', '.join(r['root'] for r in per_root) or 'none'), file=sys.stderr)
        print('Pass --data-root or set PANEL_DATA_DIR.', file=sys.stderr)
        return 2

    for f in findings:
        if f['error']:
            print('UNREADABLE %s (%s)' % (f['path'], f['error']))
        else:
            print('MISMATCH   %s  file=%s  body=%s' % (f['path'], f['file_id'], f['body_id']))
    if findings:
        print('%d page-config file(s) declare a foreign pageId -- every save to them will 409.'
              % len(findings))
        return 1
    if not args.quiet:
        print('page-config ids OK (%d files, %d roots: %s)'
              % (checked, len(per_root), ', '.join(os.path.basename(r['root']) for r in per_root)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
