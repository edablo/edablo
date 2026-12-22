#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_import_gate_scope.py -- regression suite for T853 S4.

Import has no endpoint of its own. ExcelImportModal calls bulk-create, the same
route ordinary row creation uses, so the server cannot tell an import from any
other mass-add unless the caller says which widget it is acting for. That left
the Import role chip hiding a button while the request still went through -- the
gap T838 exists to close.

The fix is deliberately ASYMMETRIC to the export gate, and this suite pins that
asymmetry down, because the obvious "make it consistent" refactor would break
things:

  * WITH widget context  -> allowImportPerms is enforced.
  * WITHOUT context      -> allowed, exactly as before. Row duplication, Raw Data
    and every other mass-add path call bulk-create with no page/widget, and their
    boundary is the write permission (editRoles / _reject_hidden_write) as it
    always was. Refusing here would break them for no security gain.

Contrast with the EXPORT gate (T838 S1), where no context means REFUSE: an export
without context is a full-table dump, while a write without context is still
subject to every field-level write rule.

_load_page_config is stubbed -- from a worktree the real one reads a data root
derived from the CODE path, so every lookup would miss and the suite would pass
while proving nothing (T310).

    python3 backend/scripts/test_import_gate_scope.py
"""

import os
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from backend.scripts.skip_policy import skip_import  # noqa: E402
try:
    from backend import permissions as P
except Exception as e:                                  # noqa: BLE001
    skip_import("test_import_gate_scope", e)

FAILS = []


def check(name, cond, detail=""):
    if cond:
        print(f"  ok   {name}")
    else:
        print(f"  FAIL {name} {detail}")
        FAILS.append(name)


def user(*roles):
    return {"tenant_id": "northwind", "user_id": 1, "user": {"roles": list(roles)}}


WIDGET = {
    "id": "wgt_imp", "type": "data",
    "shared": {"tableId": 4321},
    "viewAccess": {"defaultViewId": "v_grid"},
    "views": [{"viewId": "v_grid", "type": "table",
               "typeConfig": {"allowExcelImport": True,
                              "allowImportPerms": {"visibleTo": ["role1"], "ownerOnly": False}}}],
}
PAGE = {"_v": 3, "views": [{"id": "v1", "sections": [{"id": "s1", "body": {"layout": [WIDGET]}}]}]}

_real = P._load_page_config
# T882: mirror the real signature (page_id, tenant_id=None, namespace=None) --
# the operation gate passes the namespace positionally since the draft fix.
P._load_page_config = lambda page_id, tenant_id=None, namespace=None: (PAGE if str(page_id) == "pg_imp" else None)


def gate(current, page_id, widget_id):
    """Mirrors the branch in router_baserow_write.bulk_create_table_rows."""
    kind, w = P.resolve_op_context(current, page_id, widget_id)
    if kind == "widget" and not P.widget_op_allowed(current, w, "allowImport"):
        return False
    return True


try:
    check("fixture widget is discoverable", P._find_widget(PAGE, "wgt_imp") is not None)

    # With context, the chip is a real permission.
    check("excluded role is refused", gate(user("role2"), "pg_imp", "wgt_imp") is False)
    check("listed role is allowed", gate(user("role1"), "pg_imp", "wgt_imp") is True)
    check("owner is allowed", gate(user("owner"), "pg_imp", "wgt_imp") is True)

    # Without context, nothing changes -- the whole point of the narrow gate.
    check("no context: excluded role still allowed",
          gate(user("role2"), None, None) is True)
    check("tableId-as-widgetId does not resolve, so no refusal",
          gate(user("role2"), "pg_imp", "4321") is True)
    check("unknown page does not refuse", gate(user("role2"), "pg_gone", "wgt_imp") is True)

    # And a widget with no allowImportPerms is unrestricted, so existing configs
    # keep importing exactly as they do today.
    plain = {"id": "w2", "type": "table", "config": {"allowExcelImport": True}}
    page2 = {"_v": 3, "views": [{"id": "v1", "sections": [{"id": "s1", "body": {"layout": [plain]}}]}]}
    P._load_page_config = lambda page_id, tenant_id=None, namespace=None: page2
    check("absent allowImportPerms is not a restriction",
          gate(user("role2"), "pg_any", "w2") is True)
finally:
    P._load_page_config = _real

print()
if FAILS:
    print(f"FAILED ({len(FAILS)}): " + ", ".join(FAILS))
    sys.exit(1)
print("test_import_gate_scope: all checks passed")
