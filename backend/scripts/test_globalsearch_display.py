#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_globalsearch_display.py
# T22 follow-up -- GlobalSearch (router_search.py) resolving a per-link
# displayFieldId override. Run from repo root:
#   python3 backend/scripts/test_globalsearch_display.py
#
# The aggregation rule (_pick_unambiguous) is pure and DB-free: a target
# table's search/label column is only overridden from primary when every
# inbound link_row field that HAS a T22 displayFieldId agrees on the same
# column. Zero overrides or 2+ conflicting ones -> omitted -> caller falls
# back to primary (unchanged behavior). This is the part most worth locking
# down, since it is the one design decision this feature made without an
# the maintainer sign-off (GlobalSearch has no single "calling link field" the way
# the chip/picker do, so ambiguity has no canonical resolution).
import os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
# .env is gitignored -- a worktree checkout (T126) has no copy of its own,
# so fall back to the main edit tree's, same secrets either way.
for envp in (os.path.join(ROOT, '.env'), '/srv/edablo-src/.env'):
    if os.path.exists(envp):
        for line in open(envp):
            line = line.strip()
            if line and not line.startswith('#') and '=' in line:
                k, v = line.split('=', 1)
                os.environ.setdefault(k, v.strip().strip(chr(34)).strip(chr(39)))
        break

from backend.router_search import _pick_unambiguous

fails = []
def check(label, got, want):
    ok = got == want
    if not ok:
        fails.append('%s: got %r want %r' % (label, got, want))
    print(('PASS' if ok else 'FAIL') + ' ' + label)

# ── Pure aggregation checks (no DB) ──────────────────────────────
check('no inbound links at all -> omitted',
      _pick_unambiguous({}), {})

check('one inbound link, no override (empty set) -> omitted',
      _pick_unambiguous({100: set()}), {})

check('one inbound link WITH override -> applied',
      _pick_unambiguous({100: {'field_501'}}), {100: 'field_501'})

check('two inbound links agreeing on same field -> applied',
      _pick_unambiguous({100: {'field_501'}}), {100: 'field_501'})  # same set = agreement, dup add is a no-op

check('two inbound links CONFLICTING -> omitted (no canonical choice)',
      _pick_unambiguous({100: {'field_501', 'field_502'}}), {})

check('mixed: one table unambiguous, one conflicting, one none',
      _pick_unambiguous({1: {'field_11'}, 2: {'field_21', 'field_22'}, 3: set()}),
      {1: 'field_11'})

check('multiple independent targets, all unambiguous, stay separate',
      _pick_unambiguous({1: {'field_11'}, 2: {'field_22'}}),
      {1: 'field_11', 2: 'field_22'})

# ── Integration smoke test (skips cleanly without PostgreSQL) ────
try:
    import psycopg2
    from backend.pg import pg_conf
    _probe = psycopg2.connect(**pg_conf(connect_timeout=3))
    _probe.close()
except Exception as _e:
    print('SKIP: integration smoke needs PostgreSQL; runs under edablo-build-ok on the VPS. [%s]' % type(_e).__name__)
else:
    from backend.tenant_manager import tenant_app_ids
    from backend.router_search import _resolve_display_cols, _load_schema
    app_ids = tenant_app_ids('northwind')
    if app_ids:
        dm = _resolve_display_cols(app_ids, 'northwind')
        schema = _load_schema(app_ids)
        schema_ids = {e['table_id'] for e in schema}
        # Every resolved override must point at a table actually in this
        # tenant's schema -- a leak here would mean scoping by app_ids broke.
        bad = [tid for tid in dm if tid not in schema_ids]
        check('every override target is in this tenant\'s own schema', bad, [])
        print('INFO: %d table(s) scanned, %d unambiguous override(s) found' % (len(schema), len(dm)))
    else:
        print('SKIP: tenant "northwind" not resolvable in this environment')

print()
if fails:
    print('FAILED (%d):' % len(fails))
    for f in fails:
        print(' -', f)
    sys.exit(1)
print('ALL PASS')
