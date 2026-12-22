#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T1109 S5 -- a link DIMENSION may only be joined and filtered through the
shared module.

Grouping a widget by a linked record means: resolve the relation, join the
junction and the target table, role-gate the target's primary field, and (if
the designer set conditions on the linked table) compile a second filter tree
and inject it into the shared WHERE. That is four exacting steps, and before
T1109 the app carried four partial copies of them -- chart X inline, pivot
_dim_sql, pivot rows filter, pivot group filter -- while the chart, the widget
people reach for first, silently had no filter at all.

The copies were never the result of ignorance. They were written because
nothing connected a NEW grouping surface to the existing one: List Levels,
Timeline swimlanes and the Kanban secondary axis are all still waiting, and
each is one afternoon away from becoming copy five. This script is that
connection -- the same job check_collation.py does for sort_key/collatorCompare
and check_groupable_sync.py does for the groupable-uidt rule.

What it rejects, outside backend/link_dim_filter.py:

  A. the dimension-filter subquery shape
         <alias>.id IN (SELECT t.id FROM "database_table_...
     Hand-rolling it is how the alias, the trashed guard or the inner-`t`
     shadowing gets subtly wrong, and a filter that compiles but matches the
     wrong rows reads as a data bug, never as a missing helper call.

  B. building a JOIN onto a link junction table by string concatenation
         JOIN "' + jt + '" ...      /      JOIN "database_relation_...
     The junction's two id columns are NOT symmetric and a self-referential
     link names them from_/to_ instead -- junction_cols() exists because that
     asymmetry has bitten before.

Both patterns were verified to match NOTHING but the shared module at the time
this gate was written (2026-08-22), so a hit is a genuinely new copy, not a
pre-existing one grandfathered in. Reading a link relation for some OTHER
purpose -- counting link usage, snapshotting, resolving a picker's candidates
-- trips neither rule; those touch database_relation_* without joining a
dimension, and they are supposed to.

Escape hatch, on the offending line:  # noqa: link-dim
Use it when the join genuinely is not a grouping dimension. Explain why on the
line above; an unexplained hatch is the copy this script exists to prevent.

Pure text scan: no imports from the app, no DB, so it runs as a pre-eslint gate
exactly like its siblings.

    python3 backend/scripts/check_link_dim_filter.py     # exit 1 on a violation
"""
import re
import sys
from pathlib import Path

import gate_root   # T1561
ROOT = Path(gate_root.root_from_argv(Path(__file__).resolve().parents[2]))
BE = ROOT / 'backend'
OWNER = BE / 'link_dim_filter.py'

_NOQA = re.compile(r'noqa:\s*link-dim')

# A. the dimension-filter subquery, in either the f-string or the %-format
#    spelling. Deliberately anchored on `IN (SELECT t.id FROM "database_table_`
#    -- the inner alias `t` is the load-bearing part (it shadows the outer scan
#    so the filter compiler runs in its native world), so a copy that keeps the
#    shape keeps that substring.
_SUBQUERY = re.compile(r'IN\s*\(\s*SELECT\s+t\.id\s+FROM\s+"?database_table_')

# B. a JOIN whose target is a link junction -- either concatenated from a `jt`
#    variable (the historical spelling in router_chart / router_pivot) or
#    written out against database_relation_ directly.
_JUNCTION_JOIN = re.compile(r'JOIN\s+"?\s*(?:\'\s*\+\s*jt\b|\+\s*jt\b|database_relation_)')


def scan():
    bad = []
    for path in sorted(BE.rglob('*.py')):
        if path == OWNER or '__pycache__' in path.parts:
            continue
        if path.parts[-2:-1] == ('scripts',):
            continue          # this file and its siblings quote the patterns
        try:
            lines = path.read_text(encoding='utf-8').splitlines()
        except (OSError, UnicodeDecodeError):
            continue
        for n, line in enumerate(lines, 1):
            if _NOQA.search(line):
                continue
            if _SUBQUERY.search(line):
                bad.append((path, n, line.strip(),
                            'link-dimension filter subquery built by hand'))
            elif _JUNCTION_JOIN.search(line):
                bad.append((path, n, line.strip(),
                            'link junction JOIN built by hand'))
    return bad


def main():
    if not OWNER.exists():
        print('check_link_dim_filter: backend/link_dim_filter.py is missing -- '
              'the shared module this gate protects no longer exists.')
        return 1
    bad = scan()
    if not bad:
        print('check_link_dim_filter: OK (grouping dimensions go through link_dim_filter)' + gate_root.tag(ROOT))
        return 0
    print('Link dimensions may only be joined and filtered through '
          'backend/link_dim_filter.py:\n')
    for path, n, line, why in bad:
        print('  %s:%d  %s' % (path.relative_to(ROOT), n, why))
        print('      %s' % line[:120])
    print('\n  resolve_link_dim(cur, current, tid, fid, jalias, talias, what)')
    print('      -> (label_expr, join_sql, ltid)   [relation + JOINs + role gate]')
    print('  link_dim_filter_sql(cur, current, ltid, filter_str, talias, tenant_id, what)')
    print("      -> (' AND ...', params)           [conditions on the LINKED table]")
    print('\n  Not a grouping dimension? Mark the line: # noqa: link-dim')
    return 1


if __name__ == '__main__':
    sys.exit(main())
