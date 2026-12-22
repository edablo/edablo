#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2402 -- bulk row caps, bulk-create without a widget, the upload target.

  python3 backend/scripts/test_bulk_upload_gates.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from fastapi import HTTPException                       # noqa: E402
from backend import bulk_guard as B                     # noqa: E402
from backend import table_reach as TR                   # noqa: E402
from backend import router_files as F                   # noqa: E402

PASS, FAIL = 0, []


def check(label, cond, extra=None):
    global PASS
    if cond:
        PASS += 1
    else:
        FAIL.append(label + ('' if extra is None else f'  [{extra}]'))


def status(fn, *a):
    try:
        fn(*a)
        return 200
    except HTTPException as e:
        return e.status_code


sess = {'session': {'login': 'x@x'}}
pat = {'session': {'login': 'x@x', 'pat': True}}
check('session: cap is not 200 any more', status(B.bulk_guard, sess, {}, 5000) == 200)
check('session: over the cap is 422', status(B.bulk_guard, sess, {}, B.SESSION_BULK_MAX + 1) == 422)
check('duplicate has the lower cap', status(B.bulk_guard, sess, {}, B.SESSION_DUP_MAX + 1, B.SESSION_DUP_MAX) == 422)
check('token keeps its 200', status(B.bulk_guard, pat, {}, 201) == 422 and status(B.bulk_guard, pat, {}, 200) == 200)

TR.unrestricted = lambda current: bool(current.get('owner'))
check('no widget: ordinary role refused', B.create_open_without_widget(sess) is False)
check('no widget: owner / designer allowed', B.create_open_without_widget({'owner': True, 'session': {}}) is True)
check('no widget: API token allowed (own scopes)', B.create_open_without_widget(pat) is True)

# ── upload target ───────────────────────────────────────────────────────────
class _Conn:
    def cursor(self): return self
    def close(self): pass
import backend.pg as PG                                 # noqa: E402
import backend.schema_lookup as SL                      # noqa: E402
PG.pg_connect = lambda *a, **kw: _Conn()
SL.field_catalog = lambda cur, tid: [(1, 'Name', 'singlelinetextfield'), (2, 'Docs', 'filefield')]
check('file field: accepted', status(F._require_file_field, 10, 'Docs') == 200)
check('nonexistent field: 404', status(F._require_file_field, 10, '__nonexistent__') == 404)
check('existing field of another type: 404', status(F._require_file_field, 10, 'Name') == 404)

# whole upload right: reach is asked, then the field
class _Req:
    query_params = {'tableId': '10', 'field': '__nonexistent__'}
F.require_table_in_tenant = lambda tid, t: None
F._require_table_reach = lambda cur, tid: (_ for _ in ()).throw(HTTPException(403, 'no way'))
check('upload: unreachable table is 403 before anything else', status(F._require_upload_right, _Req(), {'tenant_id': 't'}) == 403)
F._require_table_reach = lambda cur, tid: None
check('upload: reachable table, bogus field is 404', status(F._require_upload_right, _Req(), {'tenant_id': 't'}) == 404)

# ── public upload no longer echoes the exception ────────────────────────────
src = open(os.path.join(ROOT, 'backend', 'router_public_upload.py')).read()
check('public upload: no exception text in the 502', 'f"Upload failed: {e}"' not in src)

print(f'{PASS} passed, {len(FAIL)} failed')
for f in FAIL:
    print('FAIL: ' + f)
sys.exit(1 if FAIL else 0)
