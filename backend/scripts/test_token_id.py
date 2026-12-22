#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_token_id.py -- T1766.

ONE DISCARDED INTEGER COST 22 PASSWORD RESETS. mint_scoped_token returns
(key, token_id); provision_write_identity wrote `key, _tokid = ...` and threw
the id away, so no stored write identity could be named afterwards. T1763 had
to reset 22 people's Baserow passwords to widen a scope, and left 22 superseded
tokens alive because nothing could address them.

⚠ AND HAVING THE ID IS NOT THE WHOLE FIX, which the ticket assumed it was.
Baserow's token API is per-owner: measured against the live instance, the ADMIN
jwt gets 404 ERROR_TOKEN_DOES_NOT_EXIST on another user's token and sees
exactly one token of its own. So re-scope and revoke still need the OWNER's
JWT. What the id buys is that the token is addressable at all -- and that a
re-scope replaces a RE-MINT, so the person keeps their existing key.

No database and no Baserow: the transport is stubbed, because what is being
pinned is which call is made with which arguments.

Run: python3 backend/scripts/test_token_id.py
"""
import os
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

_STRICT = os.environ.get("EDABLO_STRICT_IMPORTS") == "1"

try:
    from backend import baserow_identity as BI
except Exception as e:                                  # noqa: BLE001
    print(f"{'FAIL' if _STRICT else 'SKIP'} test_token_id: backend import unavailable ({e})")
    sys.exit(1 if _STRICT else 0)

FAILS = []


def check(name, cond, detail=""):
    if cond:
        print(f"  ok   {name}")
    else:
        print(f"  FAIL {name} {detail}")
        FAILS.append(name)


print("the column is addressed by a real field id")
check("_TOK_TOKID looks like a Baserow field",
      isinstance(BI._TOK_TOKID, str) and BI._TOK_TOKID.startswith("field_")
      and BI._TOK_TOKID[6:].isdigit(), BI._TOK_TOKID)
check("and it is not one of the columns that already existed",
      BI._TOK_TOKID not in {BI._TOK_REF, BI._TOK_TENANT, BI._TOK_USERKEY, BI._TOK_ENC,
                            BI._TOK_BR_USER, BI._TOK_WS, BI._TOK_BR_EMAIL,
                            BI._TOK_ACTIVE, BI._TOK_UPDATED})

print()
print("store_token carries the id -- and still works without it")
sent = {}


def fake_br_j(path, method=None, body=None, **kw):
    sent['path'], sent['method'], sent['body'] = path, method, body
    return {}


import backend.baserow_admin as BA                      # noqa: E402
_real_br_j, BA._br_j = BA._br_j, fake_br_j
_real_find, BI._find_row_id = BI._find_row_id, lambda t, u: 7
_real_enc, BI.crypto.encrypt = BI.crypto.encrypt, lambda p: "ENC(%s)" % p
try:
    BI.store_token("northwind", "a@b.c", "KEY", baserow_user_id=3, workspace_id=162,
                   baserow_email="a@b.c", baserow_token_id=65)
    check("the token id is written to its column", sent['body'].get(BI._TOK_TOKID) == 65,
          sent['body'].get(BI._TOK_TOKID))
    check("as an int, because the column is a number",
          isinstance(sent['body'].get(BI._TOK_TOKID), int))
    sent.clear()
    BI.store_token("northwind", "a@b.c", "KEY")
    check("omitting it writes NO key at all -- a row from before the column is "
          "left alone, not stamped with a wrong id",
          BI._TOK_TOKID not in sent['body'], sent['body'])
    check("the ciphertext still goes in", sent['body'].get(BI._TOK_ENC) == "ENC(KEY)")
finally:
    BA._br_j, BI._find_row_id, BI.crypto.encrypt = _real_br_j, _real_find, _real_enc

print()
print("re-scope and revoke address the token by id")
calls = []


def fake_pub(method, path, body=None, jwt=None, token=None):
    calls.append((method, path, body, jwt))
    return (200, {})


_real_pub, BI._pub = BI._pub, fake_pub
try:
    BI.rescope_token("JWT-OF-THE-OWNER", 65)
    m, path, body, jwt = calls[-1]
    check("re-scope is a PATCH on the token id", m == "PATCH" and path == "/api/database/tokens/65/",
          (m, path))
    check("it widens to the WHOLE workspace (the T1763 scope), not one database",
          body == {"permissions": {"create": True, "read": True, "update": True, "delete": True}}, body)
    check("and it goes out as the OWNER, because an admin jwt gets a 404 here",
          jwt == "JWT-OF-THE-OWNER")
    BI.delete_baserow_token("JWT-OF-THE-OWNER", 26)
    m, path, body, _ = calls[-1]
    check("revoke is a DELETE on the token id", m == "DELETE" and path == "/api/database/tokens/26/",
          (m, path))
    check("with no body", body is None)

    BI._pub = lambda *a, **k: (404, {"error": "ERROR_TOKEN_DOES_NOT_EXIST"})
    for fn, args in ((BI.rescope_token, ("J", 1)), (BI.delete_baserow_token, ("J", 1))):
        raised = False
        try:
            fn(*args)
        except RuntimeError:
            raised = True
        check("%s RAISES on a 404 instead of reporting success" % fn.__name__, raised)
finally:
    BI._pub = _real_pub

print()
print("the id is no longer discarded at the one place it was created")
import inspect                                          # noqa: E402
src = inspect.getsource(BI.provision_write_identity)
# Written first as `"_tokid" not in src` and it went red on the COMMENT that
# explains the change -- the same trap as T1764's refusal test. The claim is
# about an ASSIGNMENT, so strip the comments and look for the assignment.
code = "\n".join(l.split("#", 1)[0] for l in src.splitlines())
check("provision_write_identity no longer discards the id into `_tokid`",
      "_tokid" not in code, [l for l in code.splitlines() if "_tokid" in l])
check("...and passes the id into store_token", "baserow_token_id=tokid" in src)

print()
if FAILS:
    print(f"FAIL test_token_id: {len(FAILS)} check(s) failed: {', '.join(FAILS)}")
    sys.exit(1)
print("PASS test_token_id")
