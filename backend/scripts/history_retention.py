#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Retention sweep for ORPHANED page-config history (T1623).

the maintainer's decision, 2026-09-07, chosen from three options (delete together with
the page / keep 30 days / leave as is): an orphaned `.history` entry -- one
whose page no longer exists -- lives 30 days from its newest snapshot, then a
cron removes it.

WHAT IS ORPHANED, AND WHY THE PREDICATE IS TWO CONDITIONS, NEVER ONE.
`page_configs/.history/` holds two DIFFERENT things, written by two different
code paths, and this sweep treats both:

  DIR    `.history/<pageId>/<epoch_ms>.json`
         The Designer's rotational save history (router_pageconfig.py:164) --
         the last N saves of a page. While the page EXISTS this is live undo and
         is none of this script's business, however old it gets: rotation
         belongs to save_page_config. It becomes leftover only once the page is
         gone.

  LOOSE  `.history/<pageId>.<epoch>.json`
         The backup taken when a page is DELETED (unlinked_pages.py:185). Panel
         config has no trash, so in that path's own words "the backup file IS
         the undo" -- without it, deleting a page would be the one irreversible
         delete in the product. So: this file expiring is not housekeeping, it
         is the undo window closing. Thirty days IS that window, deliberately,
         which is exactly why the maintainer rejected "delete together with the page"
         (window zero) and "leave as is" (no window, no promise either).

So an entry is swept only when BOTH hold:
  (a) `page_configs/<pageId>.json` does not exist, AND
  (b) the entry's NEWEST file is older than --days.
Newest, not oldest and not the directory's own mtime: a dir holding one ancient
and one fresh snapshot is alive, and either of the other two readings would take
the fresh one with it.

`versions/` and `.publish_meta.json` are a different mechanism and are not
touched here.

DRY RUN IS THE DEFAULT. Nothing is removed without --apply -- the sweep deletes
the last copy of somebody's deleted page, so the harmless invocation is the one
you get by typing less.

Exit: 0 ok, 2 inconclusive (no history examined -- same rule as the rest of this
family: "I looked at nothing" must never read as "everything is fine").
"""
import argparse
import json
import os
import re
import shutil
import sys
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)                       # -> check_pageconfig_ids

# Reuse, do not re-derive: the same multi-volume resolution the pageId gate uses
# (LIVE volume + the volume DEV actually serves from + the worktree case). A
# second copy of that logic is how one volume ends up unswept in silence.
from check_pageconfig_ids import _resolve_roots, NAMESPACES   # noqa: E402

# `<pageId>.<epoch>.json`. The epoch is anchored to the END so a page id that
# itself contains a dot keeps all of it -- the id is whatever precedes the
# final numeric segment.
_LOOSE_RE = re.compile(r'^(?P<pid>.+)\.(?P<epoch>\d{9,13})\.json$')

DEFAULT_DAYS = 30


def _newest_mtime(paths):
    best = None
    for p in paths:
        try:
            m = os.path.getmtime(p)
        except OSError:
            continue
        if best is None or m > best:
            best = m
    return best


def scan(explicit_roots=None, days=DEFAULT_DAYS, now=None,
         only_after=None, tenants=None):
    """Every history entry, with the verdict for each. Returns (entries, examined).

    `now` is injectable so the test can age a fixture without touching mtimes it
    does not own.

    `only_after` (epoch seconds) and `tenants` exist because the retention
    NUMBER and the retention SCOPE are separate decisions, and the second one
    was still open when this was written. Measured 2026-09-07: with a plain
    30-day window the FIRST run deletes six directories and every one of them
    belongs to the client tenant `northwind`, while the whole sandbox -- the thing a
    retention policy sounds like it is for -- is younger than the window and
    survives untouched. So the cron line has to be able to say "only entries
    created from today onward" (`--only-after`) or "sandbox only" (`--tenant`)
    without anyone editing this file under time pressure."""
    now = time.time() if now is None else now
    cutoff = days * 86400.0
    entries, examined = [], 0
    for root in _resolve_roots(explicit_roots):
        for tenant in sorted(os.listdir(root)):
            if tenant.startswith('.') or not os.path.isdir(os.path.join(root, tenant)):
                continue
            if tenants and tenant not in tenants:
                continue
            for ns in NAMESPACES:
                pc = os.path.join(root, tenant, ns, 'page_configs')
                hist = os.path.join(pc, '.history')
                if not os.path.isdir(hist):
                    continue
                live = {n[:-5] for n in os.listdir(pc) if n.endswith('.json')}
                for name in sorted(os.listdir(hist)):
                    path = os.path.join(hist, name)
                    if os.path.isdir(path):
                        kind, page_id = 'dir', name
                        files = [os.path.join(path, f) for f in os.listdir(path)]
                    elif name.endswith('.json'):
                        m = _LOOSE_RE.match(name)
                        kind, page_id = 'loose', (m.group('pid') if m else name[:-5])
                        files = [path]
                    else:
                        continue
                    if not files:
                        continue          # an empty dir is not evidence of anything
                    examined += 1
                    mt = _newest_mtime(files)
                    if mt is None:
                        continue
                    age = (now - mt) / 86400.0
                    orphan = page_id not in live
                    entries.append({
                        'path': path, 'kind': kind, 'tenant': tenant, 'ns': ns,
                        'page_id': page_id, 'files': len(files),
                        'bytes': sum((os.path.getsize(f) for f in files
                                      if os.path.exists(f)), 0),
                        'age_days': round(age, 1),
                        'orphan': orphan,
                        'expired': bool(orphan and (now - mt) > cutoff
                                        and (only_after is None or mt >= only_after)),
                    })
    return entries, examined


def remove(entry):
    if entry['kind'] == 'dir':
        shutil.rmtree(entry['path'])
    else:
        os.remove(entry['path'])


def main():
    ap = argparse.ArgumentParser(
        description='Sweep orphaned page-config history older than --days (dry-run by default).')
    ap.add_argument('--data-root', action='append', default=None,
                    help='explicit data volume; repeatable (default: auto-detect)')
    ap.add_argument('--days', type=int, default=DEFAULT_DAYS,
                    help='retention in days from the newest snapshot (default 30)')
    ap.add_argument('--only-after', metavar='YYYY-MM-DD', default=None,
                    help='exempt everything whose newest snapshot predates this date '
                         '(policy counts from arming: nothing already on disk is swept)')
    ap.add_argument('--tenant', action='append', default=None,
                    help='restrict to these tenants; repeatable (default: all)')
    ap.add_argument('--apply', action='store_true',
                    help='actually delete; without it nothing is removed')
    ap.add_argument('--json', action='store_true', help='machine-readable output')
    ap.add_argument('-q', '--quiet', action='store_true',
                    help='print nothing when there is nothing to sweep')
    args = ap.parse_args()

    only_after = None
    if args.only_after:
        try:
            only_after = time.mktime(time.strptime(args.only_after, '%Y-%m-%d'))
        except ValueError:
            print('--only-after must be YYYY-MM-DD', file=sys.stderr)
            return 2

    entries, examined = scan(args.data_root, args.days,
                             only_after=only_after,
                             tenants=set(args.tenant) if args.tenant else None)
    doomed = [e for e in entries if e['expired']]

    if args.apply:
        for e in doomed:
            try:
                remove(e)
                e['removed'] = True
            except OSError as exc:
                # Report and keep going: one unreadable entry must not stop the
                # sweep, and a silent skip is what this codebase's gates exist
                # to prevent.
                e['removed'] = False
                e['error'] = str(exc)
                print('FAILED %s (%s)' % (e['path'], exc), file=sys.stderr)

    if args.json:
        print(json.dumps({'examined': examined, 'days': args.days,
                          'applied': args.apply, 'entries': entries}, indent=2))
        return 2 if examined == 0 else 0

    if examined == 0:
        print('INCONCLUSIVE: no page-config history found.', file=sys.stderr)
        print('Pass --data-root or set PANEL_DATA_DIR.', file=sys.stderr)
        return 2

    if doomed:
        verb = 'removed' if args.apply else 'would remove'
        for e in doomed:
            print('%s %-5s %s/%s %s  age=%sd files=%d bytes=%d'
                  % (verb, e['kind'], e['tenant'], e['ns'], e['page_id'],
                     e['age_days'], e['files'], e['bytes']))
        print('%s %d entr%s, %d files, %d bytes (examined %d, retention %dd)'
              % (verb, len(doomed), 'y' if len(doomed) == 1 else 'ies',
                 sum(e['files'] for e in doomed), sum(e['bytes'] for e in doomed),
                 examined, args.days))
        if not args.apply:
            print('DRY RUN -- nothing deleted. Re-run with --apply.')
    elif not args.quiet:
        orphans = sum(1 for e in entries if e['orphan'])
        # Say WHY nothing went, so "0 removed" is never mistaken for "0 eligible":
        # with --only-after in play the exemption is usually what saved them.
        why = ('none past %dd' % args.days if only_after is None
               else 'none past %dd and dated after %s' % (args.days, args.only_after))
        print('nothing to sweep: %d entries examined, %d orphaned, %s'
              % (examined, orphans, why))
    return 0


if __name__ == '__main__':
    sys.exit(main())
