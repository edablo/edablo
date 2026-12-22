#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T1763 -- the write identity's token is scoped to the tenant's WORKSPACE.

Why a guard at all: the narrow scope was DELIBERATE and read as a security
measure, so the next reader who meets `permissions: True` has every reason to
"tighten" it back to one database. That edit is invisible in review (four
characters), silent at runtime (the token still works on the primary base), and
the symptom lands somewhere else entirely -- a tenant adds a second database
weeks later and its rows will not save. This file is the sentence that stops it,
and the docstring of `mint_scoped_token` is the argument.

It exercises the REAL function with the transport replaced, so it fails if the
body changes shape, not merely if a constant moves.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend import baserow_identity as BI            # noqa: E402

PASS, FAIL = 0, []


def check(label, cond, extra=None):
    global PASS
    if cond:
        PASS += 1
    else:
        FAIL.append(f'{label}' + (f'  [{extra}]' if extra is not None else ''))


def mint(**kw):
    """Run the real mint against a recording transport; return the calls."""
    calls = []

    def fake_pub(method, path, payload=None, jwt=None):
        calls.append((method, path, payload))
        return 200, {"key": "tok-key", "id": 77}

    orig, BI._pub = BI._pub, fake_pub
    try:
        out = BI.mint_scoped_token("jwt", 163, **kw)
    finally:
        BI._pub = orig
    return out, calls


(key, tokid), calls = mint(database_id=319, name="panel:sandbox:someone")

check('the mint returns (key, id) -- the id is what a future re-scope would need',
      (key, tokid) == ("tok-key", 77), (key, tokid))
check('two calls: create the token, then set its permissions',
      len(calls) == 2, calls)

create = calls[0]
check('the token is created IN the workspace (tenant boundary, T53)',
      create[0] == "POST" and create[2].get("workspace") == 163, create)

perms = calls[1][2].get("permissions")
check('permissions are PATCHed onto the freshly minted token id',
      calls[1][0] == "PATCH" and calls[1][1].endswith("/77/"), calls[1])
check('⚠ all four verbs are workspace-wide `True`, NOT a list of databases -- a '
      'list here is the T1763 bug returning, and it breaks only the bases added LATER',
      perms == {"create": True, "read": True, "update": True, "delete": True}, perms)
for verb in ("create", "read", "update", "delete"):
    check(f'{verb}: True, not a [["database", id]] scope',
          perms.get(verb) is True, perms.get(verb))

# The parameter still exists because every caller passes it; what must be true is
# that it CANNOT reach the wire. If someone reconnects it, this is where it shows.
_ignored, calls_b = mint(database_id=999999)
check('database_id is accepted and IGNORED -- the payloads do not mention it',
      '999999' not in repr(calls_b), calls_b)
check('...and the resulting scope is identical whichever database is passed',
      calls_b[1][2] == calls[1][2], (calls_b[1][2], calls[1][2]))

# Negative control: the check above must be able to fail. Feed it the OLD shape.
old_shape = {"create": [["database", 319]], "read": [["database", 319]],
             "update": [["database", 319]], "delete": [["database", 319]]}
check('negative control -- the old per-database shape would NOT satisfy the assertion',
      old_shape != {"create": True, "read": True, "update": True, "delete": True})

print(f'{PASS} passed, {len(FAIL)} failed')
for f in FAIL:
    print('FAIL: ' + f)
sys.exit(1 if FAIL else 0)
