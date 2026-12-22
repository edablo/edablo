#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_tenant_isolation.py
# E5 Slice 5 -- multi-tenant isolation tests on critical paths.
# No credentials, repeatable. Run from repo root:
#   python3 backend/scripts/test_tenant_isolation.py
# Covers: tenant->app resolution, require_table_in_tenant cross-app rejection,
# global-search per-tenant schema scoping, audit_log tenant_id threading.
import os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
envp = os.path.join(ROOT, '.env')
if os.path.exists(envp):
    for line in open(envp):
        line = line.strip()
        if line and not line.startswith('#') and '=' in line:
            k, v = line.split('=', 1)
            os.environ.setdefault(k, v.strip().strip(chr(34)).strip(chr(39)))
from fastapi import HTTPException
from backend.tenant_context import require_table_in_tenant, tenant_app_id, filter_table_ids_in_tenant
from backend.tenant_manager import get_tenant
from backend.audit import _tenant, log_change
from backend.router_search import _load_schema
from backend.pg import pg_conf
from backend.scripts.skip_policy import skip_env
import psycopg2

# This is a PostgreSQL + Baserow-catalogue INTEGRATION test: nearly every check
# below reads the live DB. Where no server is reachable (the zero-secret CI
# guardian has no server/PG), skip cleanly instead of erroring -- the full run
# happens under edablo-build-ok on the server. connect_timeout bounds the probe.
try:
    _probe = psycopg2.connect(**pg_conf(connect_timeout=3))
    _probe.close()
except Exception as _e:
    # T1343: skip_env, not skip_import -- strict mode is a claim about installed
    # PACKAGES, and a CI runner genuinely has no PostgreSQL to answer this with.
    skip_env('test_tenant_isolation',
             'needs PostgreSQL (integration test); runs under edablo-build-ok '
             'on the VPS. [%s]' % type(_e).__name__)
# Resolve fixtures dynamically so the test does not rot when an app/table id
# changes (e.g. the northwind base was re-provisioned 254 -> 266; the old hardcoded
# 254/821 silently broke this test). Source of truth: get_tenant('northwind') for the
# app id, the live Baserow catalogue for a concrete table id.
NORTHWIND_APP = (get_tenant('northwind') or {}).get('baserow_app_id')
def _first_table_of_app(app_id):
    """Lowest non-trashed Baserow table id under an app, or None."""
    if app_id is None:
        return None
    conn = psycopg2.connect(**pg_conf(connect_timeout=5))
    try:
        cur = conn.cursor()
        cur.execute(
            'SELECT id FROM database_table WHERE database_id=%s AND NOT trashed '
            'ORDER BY id LIMIT 1', (app_id,))
        row = cur.fetchone()
        return row[0] if row else None
    finally:
        conn.close()
NORTHWIND_TABLE = _first_table_of_app(NORTHWIND_APP)         # a real northwind table
FOREIGN_TABLE = 849    # 'tenants' table in master base app 257 (NOT northwind)
_fail = 0
def check(name, cond):
    global _fail
    ok = bool(cond)
    print(('PASS ' if ok else 'FAIL ') + name)
    if not ok:
        _fail += 1
def rejected(table_id, tenant):
    try:
        require_table_in_tenant(table_id, tenant)
        return False
    except HTTPException as e:
        return e.status_code == 404
    # silent-ok: the question is "was this rejected with 404"; anything else is no
    except Exception:
        return False
def admitted(table_id, tenant):
    try:
        require_table_in_tenant(table_id, tenant)
        return True
    # silent-ok: the question is "was this admitted"; any raise is a truthful no
    except Exception:
        return False
print('== fixtures ==')
check('northwind app id resolved (not None)', NORTHWIND_APP is not None)
check('northwind table id resolved (not None)', NORTHWIND_TABLE is not None)
print('   NORTHWIND_APP=%s NORTHWIND_TABLE=%s' % (NORTHWIND_APP, NORTHWIND_TABLE))
print('== tenant -> app resolution ==')
check('tenant_app_id(northwind)==NORTHWIND_APP', tenant_app_id('northwind') == NORTHWIND_APP)
check('tenant_app_id(test) is None', tenant_app_id('test') is None)
check('tenant_app_id(nope) is None', tenant_app_id('nope') is None)
check('get_tenant(northwind) active', (get_tenant('northwind') or {}).get('baserow_app_id') == NORTHWIND_APP)
check('get_tenant(nope) is None', get_tenant('nope') is None)
print('== require_table_in_tenant cross-app rejection ==')
check('northwind admits its own table', admitted(NORTHWIND_TABLE, 'northwind'))
check('northwind REJECTS foreign table 849 (app257)', rejected(FOREIGN_TABLE, 'northwind'))
check('test tenant REJECTS northwind table', rejected(NORTHWIND_TABLE, 'test'))
check('unknown tenant REJECTS northwind table', rejected(NORTHWIND_TABLE, 'nope'))
check('non-int table_id REJECTED', rejected('abc', 'northwind'))
print('== filter_table_ids_in_tenant (T139-S0 SSE tenant scoping) ==')
_filtered = filter_table_ids_in_tenant([str(NORTHWIND_TABLE), str(FOREIGN_TABLE), 'abc'], 'northwind')
check('own table id kept', str(NORTHWIND_TABLE) in _filtered)
check('foreign table id dropped', str(FOREIGN_TABLE) not in _filtered)
check('non-numeric id silently dropped (no raise)', 'abc' not in _filtered)
check('exactly one id survives the filter', len(_filtered) == 1)
check('unknown tenant -> empty list', filter_table_ids_in_tenant([str(NORTHWIND_TABLE)], 'nope') == [])
check('empty table_ids -> empty list', filter_table_ids_in_tenant([], 'northwind') == [])
print('== global search per-tenant schema scoping ==')
edablo_schema = _load_schema([NORTHWIND_APP])
fake_schema = _load_schema([999999])   # nonexistent app → expect []
check('northwind schema has tables (>0)', len(edablo_schema) > 0)
check('fake app schema is empty', fake_schema == [])
print('== audit _tenant() extraction ==')
check('_tenant top-level lowercased', _tenant({'tenant_id': 'Northwind'}) == 'northwind')
check('_tenant session fallback', _tenant({'session': {'tenant_id': 'test'}}) == 'test')
check('_tenant empty -> None', _tenant({}) is None)
check('_tenant None -> None', _tenant(None) is None)
print('== audit log_change writes tenant_id ==')
SENTINEL = 'e5slice5_isolation_test'
log_change('update', NORTHWIND_TABLE, 0, {'_probe': {'old': 0, 'new': 1}}, current={'tenant_id': 'northwind', 'session': {'login': SENTINEL}}, source=SENTINEL)
conn = psycopg2.connect(**pg_conf(connect_timeout=5))
try:
    cur = conn.cursor()
    cur.execute('SELECT tenant_id, actor FROM panel.audit_log WHERE source=%s ORDER BY id DESC LIMIT 1', (SENTINEL,))
    row = cur.fetchone()
    check('audit row written', row is not None)
    check('audit tenant_id == northwind', bool(row) and row[0] == 'northwind')
    check('audit actor == sentinel login', bool(row) and row[1] == SENTINEL)
    with conn:
        cur.execute('DELETE FROM panel.audit_log WHERE source=%s', (SENTINEL,))
    print('cleanup: removed %d sentinel audit row(s)' % cur.rowcount)
finally:
    conn.close()
print('')
print('%s (%d failure(s))' % ('ALL PASS' if _fail == 0 else 'FAILURES', _fail))
sys.exit(1 if _fail else 0)
