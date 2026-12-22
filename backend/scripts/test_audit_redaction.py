#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_audit_redaction.py
# T20-S2 + T85-S1/S3 -- Activity (audit log) role-based value redaction. Unit
# tests for the pure router_audit._redact_changes(changes, blocked_cols,
# blocked_titles). No credentials, no network, repeatable. Run from root:
#   python3 backend/scripts/test_audit_redaction.py
# Covers both audit shapes (update {key:{old,new}} + create/delete {"row":{...}}),
# the two key formats -- post-T85 id keys ('field_<id>', matched against
# blocked_cols, rename-proof) and legacy title keys (matched against
# blocked_titles) -- plus per-field format independence, owner identity, non-dict
# passthrough, input non-mutation, and the {"redacted":True} sentinel.
import os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend.router_audit import _redact_changes, _REDACTED, _preview_roles

PASS = []
FAIL = []

def check(name, cond, extra=''):
    (PASS if cond else FAIL).append(name)
    print(('  OK   ' if cond else '  FAIL ') + name + ((' -- ' + extra) if (extra and not cond) else ''))

R = {'redacted': True}

print('audit redaction -- post-T85 id-keyed (rename-proof) tests:')

# 1. update shape, id key blocked -> sentinel; other id key untouched.
chg = {'field_8472': {'old': 100, 'new': 200}, 'field_8400': {'old': 'a', 'new': 'b'}}
out = _redact_changes(chg, {'field_8472'}, set())
check('update id: blocked id -> sentinel', out['field_8472'] == R, repr(out))
check('update id: non-blocked id untouched', out['field_8400'] == {'old': 'a', 'new': 'b'}, repr(out))

# 2. rename-proof: redaction keys on the stable id, independent of any title.
#    blocked_titles is EMPTY (the field was renamed; current title irrelevant) yet
#    the id-keyed value is still masked -- exactly the T20-S5 leak this fix closes.
out_rn = _redact_changes({'field_8472': {'old': 1, 'new': 2}}, {'field_8472'}, set())
check('rename-proof: id blocked even with empty blocked_titles', out_rn['field_8472'] == R, repr(out_rn))

# 3. create/duplicate nested row, id keys; extras preserved.
crt = {'row': {'field_8472': 999, 'field_8400': 'Widget', 'field_8501': 5}, 'duplicated_from': 42}
out3 = _redact_changes(crt, {'field_8472'}, set())
check('create id: nested blocked id -> sentinel', out3['row']['field_8472'] == R, repr(out3))
check('create id: nested non-blocked kept', out3['row']['field_8400'] == 'Widget' and out3['row']['field_8501'] == 5, repr(out3))
check('create id: duplicated_from preserved', out3.get('duplicated_from') == 42, repr(out3))

# 4. delete snapshot, multiple blocked ids.
dele = {'row': {'field_8472': 12, 'field_8501': 7, 'field_8400': 'x'}}
out4 = _redact_changes(dele, {'field_8472', 'field_8501'}, set())
check('delete id: multiple blocked redacted',
      out4['row']['field_8472'] == R and out4['row']['field_8501'] == R, repr(out4))
check('delete id: untouched field survives', out4['row']['field_8400'] == 'x', repr(out4))

print()
print('legacy title-keyed (pre-T85) passthrough tests:')

# 5. legacy update shape, title key matched against blocked_titles.
lchg = {'Price': {'old': 1, 'new': 2}, 'Name': {'old': 'a', 'new': 'b'}}
lout = _redact_changes(lchg, set(), {'Price'})
check('legacy update: blocked title -> sentinel', lout['Price'] == R, repr(lout))
check('legacy update: non-blocked title untouched', lout['Name'] == {'old': 'a', 'new': 'b'}, repr(lout))

# 6. legacy create/delete nested row, title keys.
lcrt = {'row': {'Price': 999, 'Name': 'Widget'}}
lout2 = _redact_changes(lcrt, set(), {'Price'})
check('legacy create: nested blocked title -> sentinel', lout2['row']['Price'] == R, repr(lout2))
check('legacy create: nested non-blocked kept', lout2['row']['Name'] == 'Widget', repr(lout2))

# 7. per-field format independence within ONE row: id key (blocked_cols) and
#    title key (blocked_titles) coexist; each masked via its own set; a key in the
#    WRONG set is NOT masked.
mix = {'row': {'field_8472': 1, 'Price': 2, 'field_8400': 3, 'Name': 4}}
mout = _redact_changes(mix, {'field_8472'}, {'Price'})
check('mixed: id key masked via blocked_cols', mout['row']['field_8472'] == R, repr(mout))
check('mixed: title key masked via blocked_titles', mout['row']['Price'] == R, repr(mout))
check('mixed: unblocked id kept', mout['row']['field_8400'] == 3, repr(mout))
check('mixed: unblocked title kept', mout['row']['Name'] == 4, repr(mout))
# a title sitting in blocked_cols (wrong set) must NOT mask, and vice-versa.
wrong = _redact_changes({'Price': {'old': 1, 'new': 2}, 'field_8472': {'old': 3, 'new': 4}},
                        {'Price'}, {'field_8472'})
check('wrong-set: title in blocked_cols does NOT mask', wrong['Price'] == {'old': 1, 'new': 2}, repr(wrong))
check('wrong-set: id in blocked_titles does NOT mask', wrong['field_8472'] == {'old': 3, 'new': 4}, repr(wrong))

print()
print('owner / edge / non-mutation tests:')

# 8. owner / no restriction: both sets empty -> identity (same object back).
chg2 = {'field_8472': {'old': 1, 'new': 2}}
out2 = _redact_changes(chg2, set(), set())
check('owner: empty sets -> unchanged value', out2 == chg2)
check('owner: empty sets -> same object (no copy)', out2 is chg2)

# 9. non-dict changes -> passthrough unchanged.
check('non-dict (None) passthrough', _redact_changes(None, {'field_8472'}, {'Price'}) is None)
check('non-dict (str) passthrough', _redact_changes('boom', {'field_8472'}, {'Price'}) == 'boom')

# 10. input is NOT mutated (function returns a new structure).
src = {'field_8472': {'old': 1, 'new': 2}, 'row': {'field_8501': 9}}
_ = _redact_changes(src, {'field_8472', 'field_8501'}, set())
check('input not mutated (top level)', src['field_8472'] == {'old': 1, 'new': 2}, repr(src))
check('input not mutated (nested row)', src['row'] == {'field_8501': 9}, repr(src))

# 11. blocked key absent from changes -> no-op, no spurious keys.
chg7 = {'field_8400': {'old': 'a', 'new': 'b'}}
out7 = _redact_changes(chg7, {'field_8472'}, set())
check('absent blocked id -> no change, no new keys', out7 == chg7 and 'field_8472' not in out7, repr(out7))

# 12. sentinel shape sanity.
check('sentinel shape is {"redacted":True}', _REDACTED == {'redacted': True})

# --- T20-S6: View-As preview-role clamp (only owners may preview; never widens) ---
print()
print('view-as preview-role clamp (T20-S6):')
check('owner + view_as list -> that list',
      _preview_roles({'user': {'role': 'owner'}, 'session': {'view_as': ['role3', 'role5']}}) == ['role3', 'role5'])
check('owner + view_as string -> single-item list',
      _preview_roles({'user': {'role': 'owner'}, 'session': {'view_as': 'role3'}}) == ['role3'])
check('owner + no view_as -> empty',
      _preview_roles({'user': {'role': 'owner'}, 'session': {}}) == [])
check('owner + view_as None -> empty',
      _preview_roles({'user': {'role': 'owner'}, 'session': {'view_as': None}}) == [])
check('NON-owner + view_as set -> empty (clamp: real role enforced, no preview)',
      _preview_roles({'user': {'role': 'technik'}, 'session': {'view_as': ['role3']}}) == [])
check('missing session -> empty', _preview_roles({'user': {'role': 'owner'}}) == [])
check('empty ctx -> empty', _preview_roles({}) == [])
check('None ctx -> empty', _preview_roles(None) == [])

print()
print('%d passed, %d failed' % (len(PASS), len(FAIL)))
if FAIL:
    print('FAILED: ' + ', '.join(FAIL))
    sys.exit(1)
print('all green')
