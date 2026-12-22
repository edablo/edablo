#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_raw_table_from_file.py -- T2440 S3
# "New table -> From file" sends POST /api/raw/tables {name, fields:[...]}. The
# names become the table's columns verbatim, so the list is validated BEFORE
# Baserow sees it: a duplicate or reserved name must be a 422 that names it,
# never a table with a column silently renamed. And the route itself must still
# refuse a caller without the schema-edit capability before anything is read.
# No credentials, no network. Run from root:
#   python3 backend/scripts/test_raw_table_from_file.py
import os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from fastapi import HTTPException
import backend.router_rawdata as rr

PASS, FAIL = [], []


def check(name, cond, extra=''):
    (PASS if cond else FAIL).append(name)
    print(('  OK   ' if cond else '  FAIL ') + name + ((' -- ' + str(extra)) if (extra and not cond) else ''))


def refuses(name, raw, code):
    try:
        rr._initial_field_names(raw)
        check(name, False, 'no HTTPException')
    except HTTPException as e:
        got = (e.detail or {}).get('code') if isinstance(e.detail, dict) else e.detail
        check(name, e.status_code == 422 and got == code, (e.status_code, got))


check('absent fields = the classic empty table', rr._initial_field_names(None) is None)
check('names are trimmed, order kept', rr._initial_field_names([' Name ', 'Kwota', 'Data']) == ['Name', 'Kwota', 'Data'])
refuses('empty list refused', [], 'table_fields_invalid')
refuses('not a list refused', 'Name', 'table_fields_invalid')
refuses('blank name refused', ['Name', '  '], 'table_field_name_invalid')
refuses('non-string name refused', ['Name', 3], 'table_field_name_invalid')
refuses('name over 255 chars refused', ['x' * 256], 'table_field_name_invalid')
refuses('case-insensitive duplicate refused', ['Status', 'status'], 'table_field_name_taken')
refuses('reserved Baserow name refused', ['id'], 'table_field_name_taken')
refuses('more than the cap refused', ['f%d' % i for i in range(rr._INITIAL_FIELDS_MAX + 1)], 'table_fields_too_many')
check('exactly the cap accepted', len(rr._initial_field_names(['f%d' % i for i in range(rr._INITIAL_FIELDS_MAX)])) == rr._INITIAL_FIELDS_MAX)

# The permission gate runs FIRST: a caller without schema edit is refused before
# the body (and the field list) is even looked at -- the import's "create table"
# rides the same check as the plain New table button.
calls = []
_orig = rr._require_schema_edit
def _deny(user):
    calls.append(user)
    raise HTTPException(403, 'Schema edit access required')
rr._require_schema_edit = _deny
try:
    try:
        rr.create_raw_table({'name': 'T', 'fields': ['a', 'a']}, _user={'tenant_id': 'x', 'role': 'tech'})
        check('no schema edit -> 403 before validation', False, 'no exception')
    except HTTPException as e:
        check('no schema edit -> 403 before validation', e.status_code == 403 and len(calls) == 1, e.status_code)
finally:
    rr._require_schema_edit = _orig

# Undo's "has anyone touched it since the import?" (changes-since): the same
# schema-edit gate runs before any database read, and bad input is a 422.
import backend.router_rawdata_usage as ru
calls.clear()
_orig2 = ru._require_schema_edit
_pg = ru.pg_connect
ru._require_schema_edit = _deny
ru.pg_connect = lambda: (_ for _ in ()).throw(AssertionError('database read before the gate'))
try:
    try:
        ru.changes_since(5, since=None, fields=None, _user={'tenant_id': 'x'})
        check('changes-since: no schema edit -> 403', False, 'no exception')
    except HTTPException as e:
        check('changes-since: no schema edit -> 403 before any read', e.status_code == 403 and len(calls) == 1, e.status_code)
finally:
    ru._require_schema_edit = _orig2
    ru.pg_connect = _pg

def refuses2(name, fn, code):
    try:
        fn(); check(name, False, 'no HTTPException')
    except HTTPException as e:
        check(name, e.status_code == 422 and (e.detail or {}).get('code') == code, (e.status_code, e.detail))

check('since: absent = baseline', ru._parse_since(None) is None and ru._parse_since('') is None)
check('since: ISO with Z accepted', ru._parse_since('2026-12-17T12:00:00Z').tzinfo is not None)
check('since: ISO with offset accepted', ru._parse_since('2026-12-17T12:00:00.123+01:00').tzinfo is not None)
refuses2('since: junk refused', lambda: ru._parse_since('yesterday'), 'since_invalid')
check('fields: ids parsed', ru._parse_ids('3,4, 5') == [3, 4, 5] and ru._parse_ids(None) == [])
refuses2('fields: non-number refused (no SQL from input)', lambda: ru._parse_ids('3,field_4'), 'fields_invalid')
refuses2('fields: over the cap refused', lambda: ru._parse_ids(','.join(str(i) for i in range(ru._ID_LIST_MAX + 1))), 'fields_too_many')

print('\n%d passed, %d failed' % (len(PASS), len(FAIL)))
sys.exit(1 if FAIL else 0)
