#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T1743 -- two small security defects that both come from a stored shortcut.

(1) An automation key was written to panel.automation_keys IN THE CLEAR, and the
    owner-only list re-read it on every call. It borrowed the T97 argument that
    re-surfacing a secret the owner minted is no new capability -- but T97 reads
    a key out of BASEROW's own plaintext column, because Baserow authenticates by
    exact match and the panel stores nothing. Here the PANEL is the verifier, so
    keeping a readable copy was a choice, not a fact being reported.

(2) The page-config GET stripped columns using ONE representative role from
    effective_role(), while the data endpoint judges the full role SET. For a
    user holding two roles the two disagreed -- a column could arrive in the data
    with no column in the config, or the reverse. effective_role's own docstring
    already warned that a representative cannot answer a membership question.

On (2), one claim checked and DISCARDED rather than shipped: it looked like
passing a set into `role == 'owner'` would start stripping the owner's columns.
Measured -- it does not. hidden_fields_for_role and field_role_blocked_cols each
exempt owner on their own, so the wrapper's test is a fast path and restoring the
scalar form leaves this file green. The owner assertions stay (the property
matters); the scary story about them does not.
"""
import hashlib
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend.router_automation_keys import _key_sha, _key_prefix, verify_automation_key  # noqa: E402
from backend.permissions import strip_hidden_columns_for_role                            # noqa: E402

PASS, FAIL = 0, []


def check(label, cond, extra=None):
    global PASS
    if cond:
        PASS += 1
    else:
        FAIL.append(label + (f'  [{extra}]' if extra is not None else ''))


# ── (1) the key is stored as a digest ────────────────────────────────────────
K = "edablok_TESTKEY_abcdefghijklmnop"
check('the digest is plain sha256 hex of the raw key',
      _key_sha(K) == hashlib.sha256(K.encode('utf-8')).hexdigest())
check('the digest does not contain the key', K not in _key_sha(K))
check('the prefix is short enough to be useless as a secret', len(_key_prefix(K)) == 14)
check('...and long enough to tell two keys apart',
      _key_prefix(K) != _key_prefix("edablok_OTHERKEY_zzzzzzzzzzzz"))
check('a key that differs only in its tail hashes differently',
      _key_sha(K) != _key_sha(K + "x"))
check('T1746 can verify a key without an HTTP request',
      callable(verify_automation_key) and
      verify_automation_key.__code__.co_varnames[:1] == ('raw',))

src = open(os.path.join(ROOT, 'backend', 'router_automation_keys.py'), encoding='utf-8').read()
# Asserted by INTENT, not by the literal column tuple: T1746 added a `scope`
# column and the old exact-match assertion failed on a change that was not the
# thing it guards. What must stay true is that the digest goes in and the
# plaintext does not.
import re as _re                                                        # noqa: E402
_ins = _re.search(r'INSERT INTO panel\.automation_keys\s*"?\s*"?\(([^)]*)\)', src)
_cols = [c.strip() for c in (_ins.group(1) if _ins else '').split(',')]
check('⚠ the INSERT writes the digest', 'token_sha256' in _cols, _cols)
check('⚠ ...and never the plaintext column', 'token' not in _cols, _cols)
check('there is exactly ONE place a key is born',
      src.count('INSERT INTO panel.automation_keys') == 1)
check('the list selects the prefix, never the key',
      'SELECT id, token_prefix,' in src and 'SELECT id, token,' not in src)
check('verification matches on the digest', 'WHERE token_sha256=%s' in src)

# T1743 also moved the table's DDL out of router_public_form and next to its only
# reader; assert it is HERE, so a later re-split cannot quietly leave the backfill
# behind in a module that no longer runs it.
ddl = src
check('the key table is created by the module that owns the key surface',
      'CREATE TABLE IF NOT EXISTS panel.automation_keys' in src)
check('...and the public-form module no longer carries that schema',
      'panel.automation_keys' not in
      open(os.path.join(ROOT, 'backend', 'router_public_form.py'), encoding='utf-8').read())
check('the backfill hashes existing keys so live keys keep working',
      "encode(sha256(token::bytea), 'hex')" in ddl)
check('...and then clears the plaintext, which is what removes the secret',
      'token        = NULL' in ddl)
check('the SQL digest and the Python digest are the same function',
      "sha256(token::bytea)" in ddl and 'hashlib.sha256' in src)

# ── (2) the config strip judges the ROLE SET ─────────────────────────────────
def cfg_with_secret():
    # The REAL envelope shape (views[].layout[]). Worth spelling out: the first
    # draft of this file used a plausible-looking {"widgets": {...}} and
    # iter_widgets yielded NOTHING from it, so the owner assertions passed
    # because no column was ever examined. A config the iterator cannot walk
    # makes every "nothing was stripped" assertion true for free.
    return {"views": [{"layout": [{"type": "table", "config": {
        "columns": {"field_1": {"visibleTo": ["role2"]}, "field_2": {}}}}]}]}


def cols(cfg):
    return set(cfg["views"][0]["layout"][0]["config"]["columns"].keys())


check('the fixture is one the widget iterator actually walks (else every '
      '"nothing stripped" assertion below would pass vacuously)',
      cols(strip_hidden_columns_for_role(cfg_with_secret(), {"role1"})) != 
      cols(strip_hidden_columns_for_role(cfg_with_secret(), {"role1", "role2"})))

check('⚠ a user holding role1 AND role2 KEEPS a role2-only column '
      '(the T1743 bug: one representative role answered for the set)',
      cols(strip_hidden_columns_for_role(cfg_with_secret(), {"role1", "role2"})) ==
      {"field_1", "field_2"})
check('a user holding only role1 loses it',
      cols(strip_hidden_columns_for_role(cfg_with_secret(), {"role1"})) == {"field_2"})
check('an unrestricted column survives either way',
      "field_2" in cols(strip_hidden_columns_for_role(cfg_with_secret(), {"role1"})))
# ⚠ Owner survives here through the INNER predicates, not through the wrapper's
# own early return -- measured: restoring `role == 'owner'` leaves this green.
# The assertion is kept because it is the property that matters; the claim that
# the wrapper line protects it would have been false, and is not made.
check('owner inside a SET is still owner',
      cols(strip_hidden_columns_for_role(cfg_with_secret(), {"owner"})) ==
      {"field_1", "field_2"})
check('owner alongside another role is still owner',
      cols(strip_hidden_columns_for_role(cfg_with_secret(), {"owner", "role1"})) ==
      {"field_1", "field_2"})
check('a bare string still works (back-compat: the coercion accepts a scalar)',
      cols(strip_hidden_columns_for_role(cfg_with_secret(), "role2")) ==
      {"field_1", "field_2"})
check('...including the scalar owner the old signature was built for',
      cols(strip_hidden_columns_for_role(cfg_with_secret(), "owner")) ==
      {"field_1", "field_2"})
check('no roles at all -> the restricted column is hidden, not revealed',
      cols(strip_hidden_columns_for_role(cfg_with_secret(), set())) == {"field_2"})

# T2494: a link column into a table closed to the role is blocked for readers that do not know
# better, but the list keeps it and shows "No access" (T2139). The config used to drop it.
import backend.permissions as _p                                                          # noqa: E402
_real = _p.field_role_blocked_cols, _p.masked_link_cols
try:
    _p.field_role_blocked_cols = lambda t, r, tenant=None: {"field_2", "field_3"}
    _p.masked_link_cols = lambda t, r, tenant=None: {"field_2"}

    def _linked():
        c = cfg_with_secret()
        w = c["views"][0]["layout"][0]["config"]
        w["tableId"] = 7
        w["columns"].update({"field_2": {}, "field_3": {}})
        return c
    check('a masked link column stays in the config, a blocked one goes',
          cols(strip_hidden_columns_for_role(_linked(), {"role2"})) == {"field_1", "field_2"},
          cols(strip_hidden_columns_for_role(_linked(), {"role2"})))
    check('...but a column the widget itself hides from the role goes, masked or not',
          "field_1" not in cols(strip_hidden_columns_for_role(_linked(), {"role1"})))
finally:
    _p.field_role_blocked_cols, _p.masked_link_cols = _real

pc = open(os.path.join(ROOT, 'backend', 'router_pageconfig.py'), encoding='utf-8').read()
check('the config GET passes the SET, the same one /data judges by',
      '_perm_strip_cols(cfg, _perm_gate_roles(user)' in pc)   # T1857: gate_roles (View-As narrows)
check('...and no longer reaches for the single representative role',
      '_perm_effective_role(' not in pc.replace('_perm_effective_roles(', ''))

print(f'{PASS} passed, {len(FAIL)} failed')
for f in FAIL:
    print('FAIL: ' + f)
sys.exit(1 if FAIL else 0)
