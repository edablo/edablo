#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_field_constraints.py
# E18-S4 -- panel-side field constraints in validate._validate_field:
#   negative-allowed (native Baserow number_negative), numeric range
#   (field_meta.range), required (field_meta.required / primary), unique
#   (field_meta.unique, panel-enforced because this Baserow build has no native
#   column). No credentials, no real DB: a tiny fake cursor stands in for the
#   unique probe so the logic is fully testable headless. Run from root:
#     python3 backend/scripts/test_field_constraints.py
# T34-S3 (i18n): _validate_field returns a structured {code, params} error
# payload (never a rendered English sentence); the frontend resolves the code
# via i18next. The range/negative assertions below check that contract.
import os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend.validate import _validate_field, _fmt_num, _UNIQUE_MODELS

PASS, FAIL = [], []
def check(name, cond, extra=''):
    (PASS if cond else FAIL).append(name)
    print(('  OK   ' if cond else '  FAIL ') + name + ((' -- ' + extra) if (extra and not cond) else ''))


def F(model='numberfield', primary=False, neg=True, max_value=None,
      include_time=False, link_target=None, rng=None, unique=False,
      required=False, fid=1, unique_loose=False):
    """Field meta mirroring validate._load_schema defaults."""
    return {
        'id': fid, 'model': model, 'primary': primary, 'max_value': max_value,
        'neg': neg, 'include_time': include_time, 'option_ids': set(),
        'option_values': set(), 'link_target': link_target, 'range': rng,
        'unique': unique, 'required': required, 'unique_loose': unique_loose,
    }


class FakeCur:
    """Stand-in cursor for the unique probe: fetchone() returns a hit row or
    None per `hit`; records the last SQL/params for assertions."""
    def __init__(self, hit=False):
        self.hit = hit; self.last = None
    def execute(self, sql, params=None):
        self.last = (sql, params)
    def fetchone(self):
        return (1,) if self.hit else None
    def fetchall(self):
        return []


NC = FakeCur()   # not used by the pure (non-unique) checks

print('E18-S4 field constraints:')

# --- negative-allowed ---
check('negative blocked when neg=False, val=-1',
      _validate_field(NC, F(neg=False), -1) is not None)
check('negative boundary: 0 ok when neg=False',
      _validate_field(NC, F(neg=False), 0) is None)
check('positive ok when neg=False',
      _validate_field(NC, F(neg=False), 5) is None)
check('negative ALLOWED when neg=True, val=-1',
      _validate_field(NC, F(neg=True), -1) is None)

# --- range ---
r = {'min': 0, 'max': 100}
check('range: below min -> error', _validate_field(NC, F(rng=r), -1) is not None)
check('range: above max -> error', _validate_field(NC, F(rng=r), 101) is not None)
check('range: min boundary ok',    _validate_field(NC, F(rng=r), 0) is None)
check('range: max boundary ok',    _validate_field(NC, F(rng=r), 100) is None)
check('range: inside ok',          _validate_field(NC, F(rng=r), 50) is None)
check('range: min-only blocks below', _validate_field(NC, F(rng={'min': 0}), -5) is not None)
check('range: min-only allows large', _validate_field(NC, F(rng={'min': 0}), 9999) is None)
check('range: max-only blocks above', _validate_field(NC, F(rng={'max': 10}), 11) is not None)
check('range: max-only allows below', _validate_field(NC, F(rng={'max': 10}), -50) is None)
# T2431: nan / inf are not numbers -- float('nan') compared False against both
# bounds, so it walked through the range; 'inf' crashed int() in the rating check.
for bad in ('nan', 'NaN', 'inf', '-Infinity', float('nan'), float('inf')):
    check('range: %r refused as not a number' % (bad,),
          (_validate_field(NC, F(rng=r), bad) or {}).get('code') == 'not_a_number',
          _validate_field(NC, F(rng=r), bad))
    check('rating: %r refused without crashing' % (bad,),
          _validate_field(NC, F(model='ratingfield', max_value=5), bad) is not None)
# T34-S3: error is a {code, params} payload (i18n), params carry the bounds as
# _fmt_num strings; both-bounds -> range_between, single-sided -> range_min/max.
m_between = _validate_field(NC, F(rng=r), 200)
check('range err: range_between names both bounds',
      m_between == {'code': 'range_between', 'params': {'min': '0', 'max': '100'}}, repr(m_between))
m_min = _validate_field(NC, F(rng={'min': 5}), 1)
check('range err: range_min carries min param',
      m_min == {'code': 'range_min', 'params': {'min': '5'}}, repr(m_min))
m_max = _validate_field(NC, F(rng={'max': 5}), 9)
check('range err: range_max carries max param',
      m_max == {'code': 'range_max', 'params': {'max': '5'}}, repr(m_max))
check('negative check precedes range',
      _validate_field(NC, F(neg=False, rng=r), -1) == {'code': 'negative_not_allowed', 'params': {}})
# --- T2141: decimal places, refused at validation instead of Baserow's 422 ---
def FD(dp):
    f = F(); f['decimals'] = dp
    return f
check('T2141 12.5 on a 0-decimal field -> too_many_decimals(max=0)',
      _validate_field(NC, FD(0), 12.5) == {'code': 'too_many_decimals', 'params': {'max': 0}})
check('T2141 "12.5" (string) on a 0-decimal field -> refused',
      (_validate_field(NC, FD(0), "12.5") or {}).get('code') == 'too_many_decimals')
check('T2141 12 passes a 0-decimal field', _validate_field(NC, FD(0), 12) is None)
check('T2141 12.25 passes a 2-decimal field, 12.255 does not',
      _validate_field(NC, FD(2), 12.25) is None
      and (_validate_field(NC, FD(2), 12.255) or {}).get('code') == 'too_many_decimals')
check('T2141 no decimals known (formula/legacy meta) -> no check', _validate_field(NC, F(), 1.23456) is None)
check('_fmt_num trims .0', _fmt_num(0) == '0' and _fmt_num(100.0) == '100' and _fmt_num(2.5) == '2.5')

# --- required (field_meta.required, non-primary) ---
check('required: empty string blocked',
      _validate_field(NC, F(model='textfield', required=True), '') is not None)
check('required: None blocked',
      _validate_field(NC, F(model='textfield', required=True), None) is not None)
check('required: non-empty ok',
      _validate_field(NC, F(model='textfield', required=True), 'x') is None)
check('not required: empty allowed',
      _validate_field(NC, F(model='textfield', required=False), '') is None)
check('primary empty blocked even without required flag',
      _validate_field(NC, F(model='textfield', primary=True), '') is not None)

# --- unique ---
check('unique models cover text+number+email',
      {'textfield', 'numberfield', 'emailfield'} <= _UNIQUE_MODELS)
HIT, MISS = FakeCur(hit=True), FakeCur(hit=False)
check('unique: duplicate -> error',
      _validate_field(HIT, F(model='textfield', unique=True), 'ABC', table_id=1) is not None)
check('unique: no duplicate -> ok',
      _validate_field(MISS, F(model='textfield', unique=True), 'ABC', table_id=1) is None)
check('unique: empty value exempt',
      _validate_field(HIT, F(model='textfield', unique=True), '', table_id=1) is None)
check('unique: not enforced when table_id missing',
      _validate_field(HIT, F(model='textfield', unique=True), 'ABC') is None)
check('unique: ignored for non-unique field',
      _validate_field(HIT, F(model='textfield', unique=False), 'ABC', table_id=1) is None)
# unique SQL shape: targets the field col, excludes the edited row, numeric compare
_validate_field(HIT, F(model='numberfield', unique=True, fid=42), 7, table_id=9, row_id=3)
_sql, _params = HIT.last
check('unique SQL targets field col + table', 'field_42' in _sql and 'database_table_9' in _sql, _sql)
check('unique SQL excludes the row', 'id <> %s' in _sql and 3 in (_params or []), repr((_sql, _params)))
check('unique number compares numerically', 7.0 in (_params or []), repr(_params))

# --- T2077: uniqueLoose (case + whitespace blind) ---
HIT2, MISS2 = FakeCur(hit=True), FakeCur(hit=False)
check('uniqueLoose alone enforces: duplicate -> not_unique',
      _validate_field(HIT2, F(model='textfield', unique_loose=True), 'P C V', table_id=1)
      == {'code': 'not_unique', 'params': {}})
check('uniqueLoose alone: no duplicate -> ok',
      _validate_field(MISS2, F(model='textfield', unique_loose=True), 'PCV', table_id=1) is None)
check('uniqueLoose: empty value exempt',
      _validate_field(HIT2, F(model='textfield', unique_loose=True), '  ', table_id=1) is None)
_validate_field(HIT2, F(model='textfield', unique_loose=True, fid=77), 'P C V', table_id=5, row_id=8)
_lsql, _lparams = HIT2.last
check('uniqueLoose SQL lowers + strips whitespace on BOTH sides',
      _lsql.count("regexp_replace(lower(") == 2 and _lsql.count("'\\s+', '', 'g'") == 2, _lsql)
check('uniqueLoose SQL targets the field col and excludes the row',
      '"field_77"' in _lsql and 'id <> %s' in _lsql and _lparams == ['P C V', 8], repr((_lsql, _lparams)))
_validate_field(HIT2, F(model='textfield', unique=True, fid=77), 'P C V', table_id=5)
check('plain unique stays an EXACT compare (no lowering)',
      'lower(' not in HIT2.last[0] and '::text = %s' in HIT2.last[0], HIT2.last[0])
_validate_field(HIT2, F(model='numberfield', unique_loose=True, fid=78), 7, table_id=5)
check('uniqueLoose on a number still compares numerically',
      'lower(' not in HIT2.last[0] and 7.0 in (HIT2.last[1] or []), repr(HIT2.last))
check('uniqueLoose ignored on a non-unique model (date)',
      _validate_field(HIT2, F(model='datefield', unique_loose=True), '2026-01-01', table_id=5) is None)

# --- T2687: length of an e-mail address ---
_EM = F(model='emailfield')
check('an ordinary address passes', _validate_field(NC, _EM, 'ala@example.com') is None)
check('320 characters pass', _validate_field(NC, _EM, 'a' * 308 + '@example.com') is None)
check('321 characters are refused',
      _validate_field(NC, _EM, 'a' * 309 + '@example.com') is not None)

print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
