#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""test_history_retention: the sweep removes leftovers and nothing else (T1623).

The thing being guarded is asymmetric. A missed sweep costs 2 MB; a wrong sweep
deletes the LAST copy of somebody's deleted page -- for the loose shape it is
literally the product's undo ("the backup file IS the undo",
unlinked_pages.py). So the cases that matter most here are the ones where the
answer is KEEP.

Fixture only: a temp data root shaped like a real volume
(<root>/<tenant>/<ns>/page_configs/.history). No live data, nothing to skip on.
`now` is injected rather than backdating mtimes, so the ageing is exact and the
test does not depend on filesystem timestamp resolution.
"""
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import history_retention as hr   # noqa: E402

FAILS = []


def check(label, got, want):
    if got != want:
        FAILS.append(f"{label}: got {got!r}, want {want!r}")


DAY = 86400.0
NOW = time.time()


def touch(path, age_days):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as fh:
        fh.write('{}')
    t = NOW - age_days * DAY
    os.utime(path, (t, t))


root = tempfile.mkdtemp()
pc = os.path.join(root, 'acme', 'live', 'page_configs')
hist = os.path.join(pc, '.history')
os.makedirs(hist)

# -- pages that still exist -------------------------------------------------
touch(os.path.join(pc, 'pg_alive.json'), 1)
touch(os.path.join(pc, 'pg_backagain.json'), 1)

# 1. history of a LIVE page, ancient. Must survive: rotation is
#    save_page_config's job, not this sweep's, however old the snapshots are.
touch(os.path.join(hist, 'pg_alive', '1700000000000.json'), 400)

# 2. orphaned dir, fresh. Inside the window -> survives.
touch(os.path.join(hist, 'pg_fresh', '1700000000001.json'), 3)

# 3. orphaned dir, expired. Swept.
touch(os.path.join(hist, 'pg_old', '1700000000002.json'), 45)

# 4. orphaned dir, one ancient AND one fresh snapshot. Age is read from the
#    NEWEST file, so this survives -- the reading that takes the oldest (or the
#    directory's own mtime) would delete a fresh snapshot with it.
touch(os.path.join(hist, 'pg_mixed', '1700000000003.json'), 400)
touch(os.path.join(hist, 'pg_mixed', '1700000000004.json'), 2)

# 5. LOOSE deletion backup, expired -> swept; fresh -> kept.
touch(os.path.join(hist, 'pg_gone.1699999999.json'), 45)
touch(os.path.join(hist, 'pg_recent.1699999998.json'), 5)

# 6. LOOSE backup of a page that was RE-CREATED under the same id: not an
#    orphan any more, so it stays even though it is old.
touch(os.path.join(hist, 'pg_backagain.1699999997.json'), 90)

# 7. A page id containing a dot: the epoch is anchored to the END, so the id
#    keeps its dot and this orphan is recognised (and swept).
touch(os.path.join(hist, 'pg.dotted.1699999996.json'), 45)

# 8. An empty orphaned dir carries no evidence -- not counted, not swept.
os.makedirs(os.path.join(hist, 'pg_emptydir'))

entries, examined = hr.scan([root], days=30, now=NOW)
by_id = {(e['kind'], e['page_id']): e for e in entries}

check("examined the eight non-empty entries", examined, 8)
check("empty dir is not examined", ('dir', 'pg_emptydir') in by_id, False)

check("live page's ancient history is not orphaned", by_id[('dir', 'pg_alive')]['orphan'], False)
check("live page's ancient history is not expired", by_id[('dir', 'pg_alive')]['expired'], False)
check("fresh orphan dir kept", by_id[('dir', 'pg_fresh')]['expired'], False)
check("old orphan dir expired", by_id[('dir', 'pg_old')]['expired'], True)
check("mixed-age orphan dir kept (newest wins)", by_id[('dir', 'pg_mixed')]['expired'], False)
check("old loose backup expired", by_id[('loose', 'pg_gone')]['expired'], True)
check("fresh loose backup kept", by_id[('loose', 'pg_recent')]['expired'], False)
check("re-created page's backup is not an orphan", by_id[('loose', 'pg_backagain')]['orphan'], False)
check("dotted page id parsed whole", ('loose', 'pg.dotted') in by_id, True)
check("dotted orphan expired", by_id[('loose', 'pg.dotted')]['expired'], True)

# -- scope levers: the number and the scope are separate decisions -----------
# --only-after exempts everything already on disk (policy counts from arming),
# which is the variant that exists because a plain window would sweep only
# client data on its first run.
after, _ = hr.scan([root], days=30, now=NOW, only_after=NOW - 10 * DAY)
check("only-after exempts every pre-existing entry",
      [e['page_id'] for e in after if e['expired']], [])
only_sandbox, _ = hr.scan([root], days=30, now=NOW, tenants={'sandbox'})
check("tenant filter excludes everybody else", only_sandbox, [])

# -- dry run deletes nothing ------------------------------------------------
before = sorted(os.listdir(hist))
sys.argv = ['history_retention', '--data-root', root, '--json']
hr.main()
check("dry run left the directory untouched", sorted(os.listdir(hist)), before)

# -- apply deletes exactly the three expired orphans -------------------------
for e in entries:
    if e['expired']:
        hr.remove(e)
check("after sweep", sorted(os.listdir(hist)),
      ['pg_alive', 'pg_backagain.1699999997.json', 'pg_emptydir', 'pg_fresh',
       'pg_mixed', 'pg_recent.1699999998.json'])
check("live page config itself untouched", os.path.exists(os.path.join(pc, 'pg_alive.json')), True)

# -- a scan that examined nothing must not read as success -------------------
empty_root = tempfile.mkdtemp()
os.makedirs(os.path.join(empty_root, 'acme', 'live', 'page_configs'))
sys.argv = ['history_retention', '--data-root', empty_root]
check("empty scan is inconclusive, not clean", hr.main(), 2)

if FAILS:
    print("FAIL (%d)" % len(FAILS))
    for f in FAILS:
        print("  " + f)
    sys.exit(1)
print("test_history_retention: OK")
