#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2717: AI fill's configured sources, and a field-list link after its author's rights change.

  python3 backend/scripts/test_fill_sources_and_field_links.py
"""
import os, sys
from types import SimpleNamespace

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
os.environ.setdefault("JWT_SECRET", "x" * 40)
from fastapi import HTTPException  # noqa: E402
from backend import ai_fill_guard as G, permissions, public_link_author as P  # noqa: E402
from backend import baserow_rows_common as C, table_reach as T  # noqa: E402

FAIL = []


def ok(label, cond):
    print(("PASS  " if cond else "FAIL  ") + label)
    if not cond:
        FAIL.append(label)


def status(fn):
    try:
        fn()
    except HTTPException as e:
        return e.status_code
    return 200


permissions._field_meta_fields = lambda tid, tenant: {
    "field_1": {"ai_fill": {"source": {"kind": "attachment", "field_id": "field_9"}}}}
req = SimpleNamespace(tableId=5, fieldIds=["field_1"])
G.unreadable_cols = lambda c, t: {"field_9"}
ok("a hidden source: 403", status(lambda: G.require_config_sources({"tenant_id": "t"}, req)) == 403)
G.unreadable_cols = lambda c, t: {"field_8"}
ok("a readable source: fill", status(lambda: G.require_config_sources({"tenant_id": "t"}, req)) == 200)

asked = []
T.hidden_for, T.unrestricted = lambda a: set(), lambda a: False
P.author_principal = lambda link: {}
P._files_of = lambda link: None
C._reject_hidden_write = lambda *a, skip_edit_roles=False: asked.append((a[4], skip_edit_roles))
P.author_write_gate({"form_id": None, "context_fields": ["Name"]})(5, ["Name", "Status"])
ok("a field list: edit rights of the written fields", (["Status"], False) in asked)
del asked[:]
P.author_write_gate({"form_id": "f1"})(5, ["Status"])
ok("a designed form: its own list decides", asked == [(["Status"], True)])
sys.exit(1 if FAIL else 0)
