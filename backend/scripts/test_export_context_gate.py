#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_export_context_gate.py -- regression suite for T838 S1.

WHAT WAS WRONG. permissions.is_widget_accessible opens with

    if not page_id or not widget_id:
        return True

and both values arrive FROM THE CLIENT (body keys on POST /api/export/table).
That is a reasonable default for a read -- field-level roleAccess still strips
blocked columns -- but on an EXPORT it meant omitting two body keys turned a
filtered grid into a full-table dump, because `filters` is passed through from
the client verbatim. Any per-operation check stacked on top would have inherited
the same bypass.

THE RULE NOW (the maintainer, 2026-08-04): the export must RESOLVE its context to one of
three known shapes, and refuses otherwise -- the same discipline the PDF renderer
already lives by ("no print state -> no rows", never rendered unfiltered).

  widget  the pair names a real widget    -> run the operation gate against it
  scoped  no widget, but an explicit row set (embedded linked-records grid)
  raw     the '__raw' sentinel AND a real owner (rawdata is an owner-only route)
  None    nothing identifies the request  -> 403

The sentinels matter: TableGrid falls back to String(tableId) when it has no
widget and ListPanel passes the literal '__linked__', so "did not resolve" is a
CLASSIFICATION, not an accident -- and sending '__raw' by hand buys a non-owner
nothing, because the owner half is checked against the REAL role.

_load_page_config is STUBBED here on purpose. tenant_paths derives the data root
from the CODE path, so a suite run from a worktree would read a directory that
does not exist, every lookup would miss, and the tests would pass while proving
nothing (Key learnings T310, and T830's "a gate that checked nothing must never
report OK").

Pure stdlib. Self-skips when the import chain is unavailable, never red.

    python3 backend/scripts/test_export_context_gate.py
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
    skip_import("test_export_context_gate", e)

FAILS = []


def check(name, cond, detail=""):
    if cond:
        print(f"  ok   {name}")
    else:
        print(f"  FAIL {name} {detail}")
        FAILS.append(name)


def user(*roles, **extra):
    # effective_roles reads current['user']['roles'] -- roles at the top level of
    # `current` are invisible to it, which silently makes every gate see an EMPTY
    # role set (and then "denied" for the wrong reason).
    u = {"tenant_id": "northwind", "user_id": 1, "user": {"roles": list(roles)}}
    u.update(extra)
    return u


# An enveloped data widget: the operation perms live in the ACTIVE view's
# typeConfig, exactly where viewToFlat reads them on the client.
WIDGET = {
    "id": "wgt_7a1b", "type": "data",
    "shared": {"tableId": 1234},
    "viewAccess": {"defaultViewId": "v_grid"},
    "views": [
        {"viewId": "v_grid", "type": "table", "typeConfig": {"title": "Orders"}},
        {"viewId": "v_locked", "type": "table",
         "typeConfig": {"allowExportPerms": {"visibleTo": ["role1"], "ownerOnly": False}}},
    ],
}

# `_v: 3` is load-bearing: pageconfig_schema.iter_widgets only descends into
# views[].sections[].body when is_v3(cfg), and permissions._find_widget delegates
# to it. Without the marker the fixture reads as a legacy flat config, the descent
# finds nothing, and every lookup below would "fail closed" for the wrong reason.
PAGE = {"_v": 3,
        "views": [{"id": "v1", "label": "View 1",
                   "sections": [{"id": "s1", "body": {"layout": [WIDGET]}}]}]}

_real_load = P._load_page_config
# T882: the real signature is (page_id, tenant_id=None, namespace=None) and the
# operation gate now passes the namespace positionally, so a two-parameter stub
# raises TypeError instead of standing in for it. A stub MIRRORS a signature --
# it does not get to be shorter than the thing it replaces.
P._load_page_config = lambda page_id, tenant_id=None, namespace=None: (
    PAGE if str(page_id) == "pg_orders" else None)

try:
    # Sanity: the stub plus the real descent must actually FIND the widget --
    # otherwise every "denied" below would be denied for the wrong reason.
    check("fixture widget is discoverable",
          P._find_widget(PAGE, "wgt_7a1b") is not None)

    # ── context classification ───────────────────────────────────────────────
    kind, w = P.resolve_op_context(user("role2"), "pg_orders", "wgt_7a1b")
    check("real pair -> widget", kind == "widget" and w is not None, f"got {kind!r}")

    kind, _w = P.resolve_op_context(user("role2"), None, None)
    check("no context at all -> refused", kind is None, f"got {kind!r}")

    kind, _w = P.resolve_op_context(user("role2"), "pg_orders", "1234")
    check("tableId as widgetId -> refused", kind is None, f"got {kind!r}")

    kind, _w = P.resolve_op_context(user("role2"), "pg_orders", "__linked__")
    check("'__linked__' unscoped -> refused", kind is None, f"got {kind!r}")

    kind, _w = P.resolve_op_context(user("role2"), "pg_orders", "__linked__", scoped=True)
    check("'__linked__' scoped -> scoped", kind == "scoped", f"got {kind!r}")

    kind, _w = P.resolve_op_context(user("role2"), None, None, scoped=True)
    check("scope alone is enough", kind == "scoped", f"got {kind!r}")

    kind, _w = P.resolve_op_context(user("owner"), "__raw", "1234")
    check("'__raw' as owner -> raw", kind == "raw", f"got {kind!r}")

    kind, _w = P.resolve_op_context(user("role2"), "__raw", "1234")
    check("'__raw' as non-owner -> refused", kind is None, f"got {kind!r}")

    kind, _w = P.resolve_op_context(user("role2"), "pg_missing", "wgt_7a1b")
    check("unknown page -> refused", kind is None, f"got {kind!r}")

    # ── the operation gate ───────────────────────────────────────────────────
    _k, w = P.resolve_op_context(user("role2"), "pg_orders", "wgt_7a1b")

    check("absent <op>Perms is not a restriction",
          P.widget_op_allowed(user("role2"), w, "allowExport") is True)

    check("restricted view denies a viewer",
          P.widget_op_allowed(user("role2"), w, "allowExport", view_id="v_locked") is False)

    check("restricted view allows the listed role",
          P.widget_op_allowed(user("role1"), w, "allowExport", view_id="v_locked") is True)

    check("owner always passes",
          P.widget_op_allowed(user("owner"), w, "allowExport", view_id="v_locked") is True)

    # No view_id -> the widget's DEFAULT view (v_grid, unrestricted), not the
    # first restricted one it can find. A gate that silently picked the strictest
    # view would deny exports the screen happily offers.
    check("no view_id falls back to the default view",
          P.widget_op_allowed(user("role2"), w, "allowExport") is True)

    # ── flat widgets and the fallback key ────────────────────────────────────
    flat = {"id": "wgt_flat", "type": "table",
            "config": {"allowExportPerms": {"visibleTo": ["role1"]}}}
    check("flat config perms are honoured",
          P.widget_op_allowed(user("role2"), flat, "allowExport") is False)
    check("flat config perms let the listed role through",
          P.widget_op_allowed(user("role1"), flat, "allowExport") is True)

    legacy = {"id": "wgt_legacy", "type": "table",
              "config": {"allowSharePerms": {"visibleTo": ["role1"]}}}
    check("fallback perm key is consulted",
          P.widget_op_allowed(user("role2"), legacy, "allowExport",
                              fallback_op_key="allowShare") is False)

    # An empty visibleTo means "everyone", exactly as on the client.
    empty = {"id": "w", "type": "table", "config": {"allowExportPerms": {"visibleTo": []}}}
    check("empty visibleTo means everyone",
          P.widget_op_allowed(user("role2"), empty, "allowExport") is True)
finally:
    P._load_page_config = _real_load

print()
if FAILS:
    print(f"FAILED ({len(FAILS)}): " + ", ".join(FAILS))
    sys.exit(1)
print("test_export_context_gate: all checks passed")
