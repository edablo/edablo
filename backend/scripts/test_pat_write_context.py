# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_pat_write_context.py -- T1864.
#
# A personal API token (T1840) has no page and no widget. Until T1864 every
# add / delete / link it sent hit _require_widget_op's "This request does not
# say which widget it comes from" 403 -- for the owner too (measured on beta
# 2026-10-13). The fix names the case: a PAT principal that names NO widget is
# the 'api' context. Since T2473 (R2-42) a regular role is judged there by what the
# panel offers it on the table (op_reach; test_t2473_pat_op_gates.py has the cases) --
# here the answer is stubbed, and only the routing to it is checked.
#
# What each case guards:
#   * the hole that was closed must stay closed for COOKIE sessions -- a browser
#     request that simply omits pageId/widgetId must still be refused (T1269);
#   * a PAT that DOES name a widget is judged by that widget, like a session;
#   * the 'pat' marker is the only thing that opens the api context, and it is
#     set solely by personal_tokens._principal.
#
# ROLES ARE OPAQUE SLOTS (T65): role1..role20, never semantic names.
#
# Run: python3 backend/scripts/test_pat_write_context.py   (from the repo root)
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from fastapi import HTTPException            # noqa: E402
from backend import permissions as P         # noqa: E402
from backend.baserow_rows_common import _require_widget_op, _is_api_request   # noqa: E402

OFFICE = "role2"
TECH = "role1"
DELETE = [("allowDelete", None)]
ADD = [("allowAddRow", "allowAdd"), ("allowCreateRecord", "allowAdd")]

FAILS = []


def check(name, got, want):
    if got == want:
        print("  ok   %s" % name)
    else:
        print("  FAIL %s -- got %r, want %r" % (name, got, want))
        FAILS.append(name)


def principal(*roles, owner=False, pat=None):
    sess = {"login": "x@y.z", "tenant_id": "t_test"}
    if pat:
        sess["pat"] = pat
    return {"tenant_id": "t_test", "session": sess,
            "user": {"roles": (["owner"] if owner else []) + list(roles)}}


def refused(current, page=None, widget=None, ops=DELETE, table=1234):
    try:
        _require_widget_op(current, page, widget, ops, table_id=table)
        return False
    except HTTPException as e:
        return e.status_code == 403


def with_page(cfg, fn):
    """Stub the page loader so a named widget resolves ('widget' kind). Same
    shape and signature as test_export_context_gate.py -- a stub mirrors the real
    (page_id, tenant_id=None, namespace=None), never a shorter one."""
    real = P._load_page_config
    P._load_page_config = lambda page_id, tenant_id=None, namespace=None: (
        cfg if str(page_id) == "pg_orders" else None)
    try:
        return fn()
    finally:
        P._load_page_config = real


print("T1864 -- PAT writes without a widget context")

# --- the marker ------------------------------------------------------------
check("PAT, no widget -> api request", _is_api_request(principal(OFFICE, pat="abc"), None, None), True)
check("cookie session, no widget -> NOT api", _is_api_request(principal(OFFICE), None, None), False)
check("PAT naming a widget -> NOT api", _is_api_request(principal(OFFICE, pat="abc"), "pg_orders", "w1"), False)
check("PAT naming only a page -> NOT api", _is_api_request(principal(OFFICE, pat="abc"), "pg_orders", None), False)
check("empty pat id -> NOT api", _is_api_request(principal(OFFICE, pat=""), None, None), False)
check("no current at all -> NOT api", _is_api_request(None, None, None), False)

# --- the gate --------------------------------------------------------------
from backend import op_reach as OR          # noqa: E402
_real_may = OR.may_write_rows
for offered in (True, False):
    OR.may_write_rows = lambda current, table_id, ops: offered
    word = "allowed" if offered else "refused"
    check("PAT non-owner, no widget, delete, offered=%s -> %s" % (offered, word), refused(principal(OFFICE, pat="abc")), not offered)
    check("PAT non-owner, no widget, add, offered=%s -> %s" % (offered, word), refused(principal(OFFICE, pat="abc"), ops=ADD), not offered)
OR.may_write_rows = _real_may
check("PAT owner, no widget -> allowed", refused(principal(owner=True, pat="abc")), False)
check("cookie non-owner, no widget -> STILL refused (T1269)", refused(principal(OFFICE)), True)
check("cookie owner, no widget -> STILL refused (T1269)", refused(principal(owner=True)), True)

# --- a PAT that names a widget is judged by it -------------------------------
# `_v: 3` is load-bearing (see test_export_context_gate.py): without it the
# descent finds nothing and every "refused" below is refused for the wrong reason.
WIDGET = {"id": "w1", "type": "data", "shared": {"tableId": 1234},
          "viewAccess": {"defaultViewId": "v_grid"},
          "views": [{"viewId": "v_grid", "type": "table",
                     "typeConfig": {"allowDelete": True,
                                    "allowDeletePerms": {"visibleTo": [OFFICE], "ownerOnly": False}}}]}
PAGE = {"_v": 3, "views": [{"id": "v1", "label": "View 1",
                            "sections": [{"id": "s1", "body": {"layout": [WIDGET]}}]}]}
check("fixture widget is discoverable", with_page(PAGE, lambda: P._find_widget(PAGE, "w1") is not None), True)
check("PAT naming a widget that excludes the role -> refused",
      with_page(PAGE, lambda: refused(principal(TECH, pat="abc"), "pg_orders", "w1")), True)
check("PAT naming a widget that lists the role -> allowed",
      with_page(PAGE, lambda: refused(principal(OFFICE, pat="abc"), "pg_orders", "w1")), False)
check("T2444: ...for another table than the widget's -> refused",
      with_page(PAGE, lambda: refused(principal(OFFICE, pat="abc"), "pg_orders", "w1", table=999)), True)
check("PAT naming an unknown widget -> refused (not silently api)",
      with_page(PAGE, lambda: refused(principal(OFFICE, pat="abc"), "pg_orders", "w_nope")), True)

if FAILS:
    print("\n%d FAILED: %s" % (len(FAILS), ", ".join(FAILS)))
    sys.exit(1)
print("\nall passed")
