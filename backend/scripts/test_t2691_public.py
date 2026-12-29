#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2691 -- limits and answers of the surfaces a person without an account reaches.

  python3 backend/scripts/test_t2691_public.py
"""
import contextlib
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from fastapi import HTTPException                       # noqa: E402
from backend import form_visibility as V               # noqa: E402
from backend import public_form_guard as G             # noqa: E402
from backend import public_form_uses as U              # noqa: E402
from backend import router_public_form as R            # noqa: E402
from backend import upsert                             # noqa: E402

PASS, FAIL = 0, []


def check(label, cond, extra=None):
    global PASS
    if cond:
        PASS += 1
    else:
        FAIL.append(label + ('' if extra is None else f'  [{extra}]'))


def status(fn):
    try:
        fn()
        return 200
    except HTTPException as e:
        return e.status_code


# ── the size of one answer ──────────────────────────────────────────────────
check('a long list is refused', status(lambda: G.refuse_long_text({'a': [1] * 5000})) == 422)
check('many long texts in one answer are refused', status(lambda: G.refuse_long_text({'a': ['x' * 9000] * 50})) == 422)
check('deep nesting is measured, not a crash',
      status(lambda: G.refuse_long_text({'a': json.loads('[' * 900 + ']' * 900)})) in (200, 422))
check('an ordinary submission passes', status(lambda: G.refuse_long_text(
    {'a': 'x' * 10_000, 'b': [1, 2, 3], 'c': [{'name': 'n' * 80, 'visible_name': 'v.jpg'}] * 20})) == 200)


class _Unprintable(list):
    def __str__(self):
        raise AssertionError('a list was turned into text')
    __repr__ = __str__


real_dumps = V.json.dumps
V.json.dumps = lambda *a, **k: (_ for _ in ()).throw(AssertionError('serialised'))
try:
    got = [V.eval_leaf({'field': 1, 'operator': op, 'value': '1'}, _Unprintable([1, 2]))
           for op in ('not_empty', 'multiple_select_has', 'link_row_contains', 'boolean')]
    check('rules that read a list entry by entry do not print it', got == [True, True, True, True], got)
except AssertionError as exc:
    check('rules that read a list entry by entry do not print it', False, exc)
V.json.dumps = real_dumps
check('text rules on a list are unchanged', V.eval_leaf({'field': 1, 'operator': 'contains', 'value': '2'}, [1, 2]) is True
      and V.eval_leaf({'field': 1, 'operator': 'higher_than', 'value': '1'}, [5]) is False)

# ── a link that updates matching rows answers both cases alike ──────────────
R.author_write_gate = lambda link: (lambda tid, keys: None)
R._load_form = lambda *a, **kw: {'upsertKeyFieldId': 'field_3'}
upsert.resolve_key_field = lambda tid, fid: {'fid': 3}
upsert.key_lock = lambda tid, fld: contextlib.nullcontext()
R._public_patch_row = lambda *a: None
R._log_public_create = lambda *a: None
import backend.router_baserow_write as W                 # noqa: E402

LINK = {'id': 5, 'tenant_id': 't', 'allow_upsert': True, 'form_id': 'f'}


def answer(matched, errors, link=LINK):
    upsert.match_ids = lambda *a, **kw: [42] if matched else []
    R.validate_write = lambda *a, **kw: dict(errors)

    def create(*a, **kw):
        if errors:
            raise HTTPException(422, dict(errors))
        return {'id': 1}
    W.create_row_core = create
    try:
        R._public_create_or_update(10, link, {'upsertKey': 'Mail'}, {'Mail': 'a@b.c', 'S': 'x'},
                                   {'Mail': 'a@b.c', 'S': 'x'}, {})
        return None
    except HTTPException as e:
        return e.detail


move = {'S': {'code': 'transition_not_allowed', 'params': {'from': 'Rejected', 'allowed': 'Won'}}}
check('a refused stage says nothing of the matched row', answer(True, move) == R._GENERIC_SAVE_FAIL, answer(True, move))
check('...and the same for a key nobody holds', answer(False, move) == answer(True, move))
shape = {'S': {'code': 'max', 'params': {'max': 5}}}
check('a shape error still names its field', answer(True, shape) == shape and answer(False, shape) == shape)
plain = dict(LINK, allow_upsert=False)
check('a link that only adds is unchanged', answer(False, move, plain) == move)

# ── uploads of one link and day ─────────────────────────────────────────────
SEEN = []
U._run = lambda sql, args: SEEN.append(args) or (1,)
U.take_upload({'id': 7}, 100)
check('the ceiling of uploads per day', SEEN[-1] == (7, 100, 1000, 1000 * U.UPLOAD_BYTES_PER_FILE), SEEN)
U.take_upload({'id': 7, 'max_per_day': 1000}, 100)
check('...grows with Max per day', SEEN[-1][2] == 5000, SEEN[-1])
U._run = lambda sql, args: None
check('a full day answers 429', status(lambda: U.take_upload({'id': 7}, 100)) == 429)
src = open(os.path.join(ROOT, 'backend', 'router_public_upload.py'), encoding='utf-8').read()
check('counted before it is stored', src.index('_uses.take_upload') < src.index('/api/user-files/upload-file/'))


print(f'{PASS} passed, {len(FAIL)} failed')
for f in FAIL:
    print('FAIL: ' + f)
sys.exit(1 if FAIL else 0)
