#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# T1319: the pure half of the timeline dependency shift -- closure, planning,
# date shifting. No DB, no HTTP: the endpoint wraps these with the real write core.
import os, sys
_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, _ROOT)
from backend.router_timeline import successors_of, dependents_closure, plan_shift, shift_ymd, MAX_CHAIN, check_days, check_root_patch, revert_applied, MAX_DAYS
from fastapi import HTTPException

passed = failed = 0
def eq(label, got, exp):
    global passed, failed
    ok = got == exp
    passed += ok; failed += (not ok)
    print(("PASS" if ok else "FAIL") + "  " + label + ("" if ok else f"  => {got!r}  expected {exp!r}"))

L = lambda *ids: [{'id': i, 'value': f'r{i}'} for i in ids]
# the T1316 bench: API(6) -> Frontend(7) -> Integration(9) -> UAT(11) -> Go-live(12); Integration also depends on API
rows = [
    {'id': 6,  'Start': '2026-08-28', 'End': '2026-09-14', 'Depends on': []},
    {'id': 7,  'Start': '2026-08-30', 'End': '2026-09-11', 'Depends on': L(6)},
    {'id': 9,  'Start': '2026-09-12', 'End': '2026-09-20', 'Depends on': L(6, 7)},
    {'id': 11, 'Start': '2026-09-21', 'End': '2026-09-28', 'Depends on': L(9)},
    {'id': 12, 'Start': '2026-09-30', 'End': None,         'Depends on': L(11)},   # milestone
    {'id': 13, 'Start': '2026-09-30', 'End': '2026-10-14', 'Depends on': []},      # unrelated
    {'id': 14, 'Start': None,         'End': None,         'Depends on': L(11)},   # undated dependent
]
succ = successors_of(rows, 'Depends on')
eq('successors: API feeds Frontend and Integration', sorted(succ[6]), [7, 9])
eq('closure from API is the whole ladder, each once, BFS order', dependents_closure(succ, 6), [7, 9, 11, 12, 14])
eq('closure from UAT', dependents_closure(succ, 11), [12, 14])
eq('closure from a leaf is empty', dependents_closure(succ, 12), [])
eq('closure ignores unrelated rows', 13 in dependents_closure(succ, 6), False)
cyc = successors_of([{'id': 1, 'D': L(2)}, {'id': 2, 'D': L(1)}, {'id': 3, 'D': L(2)}], 'D')
eq('a cycle does not loop', dependents_closure(cyc, 1), [2, 3])
big = {i: [i + 1] for i in range(1, 2000)}
eq('runaway chain is capped', len(dependents_closure(big, 1)), MAX_CHAIN)

eq('shift keeps a time suffix', shift_ymd('2026-09-30T08:00:00Z', 3), '2026-10-03T08:00:00Z')
eq('shift across a month end', shift_ymd('2026-09-29', 5), '2026-10-04')
eq('shift back', shift_ymd('2026-10-01', -1), '2026-09-30')
eq('shift non-date -> None', shift_ymd('abc', 1), None)

p = plan_shift(rows, 6, 3, 'push', 'Start', 'End', 'Depends on')
eq('push +3: four dated dependents move, the undated one is skipped', [s['rowId'] for s in p], [7, 9, 11, 12])
eq('push +3: Frontend keeps its length', p[0]['patch'], {'Start': '2026-09-02', 'End': '2026-09-14'})
eq('push +3: milestone moves Start only', p[3]['patch'], {'Start': '2026-10-03'})
eq('push +3: old values kept for undo', p[1]['old'], {'Start': '2026-09-12', 'End': '2026-09-20'})
eq('push -3: nothing moves (never pulled earlier)', plan_shift(rows, 6, -3, 'push', 'Start', 'End', 'Depends on'), [])
eq('rigid -3: the ladder follows', [s['patch']['Start'] for s in plan_shift(rows, 6, -3, 'rigid', 'Start', 'End', 'Depends on')], ['2026-08-27', '2026-09-09', '2026-09-18', '2026-09-27'])
eq('0 days: no plan', plan_shift(rows, 6, 0, 'rigid', 'Start', 'End', 'Depends on'), [])
eq('mode off: no plan', plan_shift(rows, 6, 5, 'off', 'Start', 'End', 'Depends on'), [])
eq('no end field: Start only', plan_shift(rows, 11, 2, 'push', 'Start', None, 'Depends on')[0]['patch'], {'Start': '2026-10-02'})

# --- T2427 ---
eq('a huge days value is None, not OverflowError', shift_ymd('2026-09-29', 10**9), None)
eq('year 9999 + 1 day is None, not OverflowError', shift_ymd('9999-12-31', 1), None)
def code(fn, *a):
    try:
        fn(*a)
        return None
    except HTTPException as e:
        return e.status_code
eq('days 3650 accepted', code(check_days, MAX_DAYS), None)
eq('days -3650 accepted', code(check_days, -MAX_DAYS), None)
eq('days 3651 -> 400', code(check_days, MAX_DAYS + 1), 400)
eq('days 10**12 -> 400', code(check_days, 10**12), 400)
eq('rootPatch with start/end only', code(check_root_patch, {'Start': 'x', 'End': 'y'}, 'Start', 'End'), None)
eq('rootPatch with another field -> 422', code(check_root_patch, {'Start': 'x', 'Owner': [{'id': 1}]}, 'Start', 'End'), 422)
eq('rootPatch not an object -> 422', code(check_root_patch, ['Start'], 'Start', 'End'), 422)
eq('rootPatch on End when there is no end field -> 422', code(check_root_patch, {'End': 'y'}, 'Start', None), 422)

calls = []
def upd(rid, old):
    calls.append(rid)
    if rid == 7:
        raise TimeoutError('baserow timed out')      # NOT an HTTPException
    if rid == 9:
        raise HTTPException(status_code=422, detail='rule refused')
eq('revert: a timeout and a refusal do not stop the rest, both are reported',
   revert_applied([(6, {}), (7, {}), (9, {}), (11, {})], upd), [9, 7])
eq('revert: runs newest first', calls, [11, 9, 7, 6])
eq('revert: nothing failed -> empty', revert_applied([(1, {})], lambda r, o: None), [])

print(f"\n=== {passed} passed, {failed} failed ===")
sys.exit(1 if failed else 0)
