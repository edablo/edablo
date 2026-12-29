#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2697 -- public and signed-in forms: what a match may write, what a refusal
says, files a public link took and no submission used.

  python3 backend/scripts/test_t2697_forms.py
"""
import contextlib
import datetime
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from fastapi import HTTPException                       # noqa: E402
from backend import router_baserow as RB                 # noqa: E402
from backend import form_match as M                    # noqa: E402
from backend import public_form_uses as U              # noqa: E402
from backend import router_public_form as R            # noqa: E402
from backend import unused_files as UF                 # noqa: E402
from backend import unused_files_cleanup as C          # noqa: E402
from backend import upsert                             # noqa: E402

PASS, FAIL = 0, []


def check(label, cond, extra=None):
    global PASS
    if cond:
        PASS += 1
    else:
        FAIL.append(label + ('' if extra is None else f'  [{extra}]'))


def detail(fn):
    try:
        fn()
        return None
    except HTTPException as e:
        return e.detail


# ── what a refusal says ──────────────────────────────────────────
taken = {'Mail': {'code': 'not_unique', 'params': {}}}
shape = {'Age': {'code': 'not_a_number', 'params': {}}}
check('"already exists" is the general sentence on a public link', R._public_refusal(taken) == R._GENERIC_SAVE_FAIL)
check('other field errors are unchanged', R._public_refusal(shape) == shape)


# ── a blank required box, whether a record matches or not ────────
def required(tid, values, tenant, row_id=None, roles=None, **kw):
    return {k: {'code': 'required', 'params': {}} for k, v in values.items() if k == 'Name' and v == ''}


M.validate_write = required
check('a blank required box is refused', list(M.blank_required(1, {'Name': '', 'Note': ''}, 't')) == ['Name'])
check('a box that was not sent is not judged', M.blank_required(1, {'Name': None, 'Note': 'x'}, 't') == {})

WRITTEN = []
R.author_write_gate = lambda link: (lambda tid, keys: None)
R._load_form = lambda *a, **kw: {'upsertKeyFieldId': 'field_3'}
upsert.resolve_key_field = lambda tid, fid: {'fid': 3}
upsert.key_lock = lambda tid, fld: contextlib.nullcontext()
upsert.match_ids = lambda *a, **kw: [42]
R._public_patch_row = lambda *a: WRITTEN.append(a[2])
R.validate_write = lambda *a, **kw: {}
LINK = {'id': 5, 'tenant_id': 't', 'allow_upsert': True, 'form_id': 'f'}
got = detail(lambda: R._public_create_or_update(10, LINK, {'upsertKey': 'Mail'}, {'Mail': 'a@b.c', 'Name': ''},
                                                {'Mail': 'a@b.c'}, {}))
check('public: blank required refused on a match, nothing written', bool(got) and 'Name' in got and not WRITTEN, got)

RB._br_read = lambda url: [{'id': 1, 'name': 'Name'}, {'id': 3, 'name': 'Mail'}, {'id': 9, 'name': 'Secret'}]
widgets = {'a': {'type': 'field', 'config': {'fieldId': 'field_1'}},
           'b': {'type': 'field', 'config': {'fieldId': 'field_3'}}, 'c': {'type': 'text'}}
check('only the fields placed on the form are written',
      M.placed_only(widgets, 1, {'Name': 'n', 'Mail': 'm', 'Secret': 's'}) == {'Name': 'n', 'Mail': 'm'})
check('a signed-in match refuses a blank required box', 'Name' in (detail(lambda: M.on_match(widgets, 1, {'Name': ''}, 't')) or {}))
RB._br_read = lambda url: (_ for _ in ()).throw(RuntimeError('down'))
check('fields that will not read refuse the save', detail(lambda: M.placed_only(widgets, 1, {'Name': 'n'})) is not None)


# ── the daily count of files ─────────────────────────────────────
RAN = []
U._run = lambda sql, args: RAN.append((sql, args)) or (datetime.date(2026, 1, 2),)
day = U.take_upload({'id': 7}, 100)
U.give_back_upload({'id': 7}, 100, day)
check('a file that was not stored gives its place back',
      'files - 1' in RAN[-1][0] and RAN[-1][1] == (100, 7, day), RAN[-1])
src = open(os.path.join(ROOT, 'backend', 'router_public_upload.py'), encoding='utf-8').read()
check('...also when storing fails', src.index('/api/user-files/upload-file/') < src.index('_uses.give_back_upload'))


# ── files no submission used ─────────────────────────────────────
def name(i):
    return str(i) * 32 + '_' + str(i) * 64


OLD = datetime.datetime(2026, 1, 1)
NOW = datetime.datetime.now()
files = [(name(1), 1, OLD, 'x'), (name(2), 1, OLD, 'x'), (name(3), 1, NOW, 'x'), (name(4), 1, OLD, 'x')]


class Conn:
    def close(self):
        pass


real_look, real_never = UF.look, C.never_sent
UF.look = lambda conn, folders: (files, {name(2)}, 0)        # 2 is used by a record
C.never_sent = lambda connect: {name(1), name(2), name(3)}   # 4 did not come through a link
ready = [f[0] for f in C._ready(Conn, [], {})[0]]
check('unused after a day: ready; still used, too new or not from a link: kept', ready == [name(1)], ready)
C.never_sent = real_never


class Broken(Conn):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def cursor(self):
        raise RuntimeError('no')


try:
    C._ready(Broken, [], {})
    refused = False
except UF.CannotLook:
    refused = True
check('a lookup that fails removes nothing', refused)
UF.look = real_look
check('the register of public uploads is not a use', C.PUBLIC_TABLE.split('.')[1] in UF._REGISTERS)

print(f'{PASS} passed, {len(FAIL)} failed')
for f in FAIL:
    print('FAIL: ' + f)
sys.exit(1 if FAIL else 0)
