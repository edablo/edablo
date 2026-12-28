#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_import_links_gate.py
"""T2626: the links between the rows of an import may be written without Bulk edit --
those links, of the caller's own import, and nothing more.

Real page file, real permission code and the real route up to the write itself; the
database, the job row and Baserow are stubbed.
    python3 backend/scripts/test_import_links_gate.py
"""
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
os.environ["PANEL_DATA_DIR"] = tempfile.mkdtemp(prefix="t2626-")

from backend.scripts.skip_policy import skip_import   # noqa: E402

try:
    from fastapi import HTTPException
    from backend import baserow_rows_common as C
    from backend import import_links as G
    from backend import router_baserow_write as W
    from backend import table_reach as TR
    from backend import tenant_paths as TP
except ImportError as e:
    skip_import("test_import_links_gate", e)

T, FAILS = "tst", []
PARTS, OTHER = 10, 20
FIELDS = [(1, "Name", "textfield"), (2, "Belongs to", "linkrowfield"), (3, "Material", "linkrowfield"), (4, "Price", "numberfield")]
LINKS = {2: (PARTS, 1, 9), 3: (OTHER, 2, 8)}      # field -> (linked table, relation, related field)


def check(name, got, want):
    print(("  ok   " if got == want else "  FAIL ") + name + ("" if got == want else " -- got %r, want %r" % (got, want)))
    if got != want:
        FAILS.append(name)


def who(*roles, **kw):
    return {"tenant_id": T, "session": dict({"login": "x@x"}, **kw), "user": {"roles": list(roles)}}


def grid(wid, tid, *tcs):
    return {"id": wid, "type": "data", "shared": {"tableId": str(tid)}, "viewAccess": {"defaultViewId": "v0"},
            "views": [{"viewId": "v%d" % i, "type": "table", "typeConfig": tc} for i, tc in enumerate(tcs)]}


# Bulk edit is closed for everybody but role9; importing is open for role1 and role9
NO_BULK = {"allowBulkEditPerms": {"visibleTo": ["role9"]}, "allowExcelImport": True}
path = os.path.join(TP.page_configs_dir(T, TP.NS_LIVE), "pg.json")
os.makedirs(os.path.dirname(path), exist_ok=True)
with open(path, "w", encoding="utf-8") as f:
    json.dump({"_v": 3, "views": [{"id": "t", "label": "V", "sections": [{"id": "s", "header": {}, "body": {"layout": [
        grid("W", PARTS, {**NO_BULK, "allowImportPerms": {"visibleTo": ["role1", "role9"]}}),
        grid("W_far", OTHER, {**NO_BULK, "allowImportPerms": {"visibleTo": ["role1"]}}),
    ]}}]}]}, f)

no_edit = set()
TR.nav_page_blocked = lambda cur, pid: False
TR.require_table_reachable = lambda cur, tid: None
C._perm_field_blocked = lambda cur, tid: set()
C._perm_edit_blocked = lambda cur, tid: set(no_edit)
C._perm_hidden_cols = lambda cur, p, w: set()


class _Conn:
    def cursor(self):
        return None

    def close(self):
        pass


C._pg = G._pg = _Conn
G.field_catalog = lambda cur, tid: FIELDS
G.link_meta_many = lambda cur, fids: {f: LINKS[f] for f in fids}
C.field_name_map = lambda cur, tid: {n: "field_%d" % i for i, n, _m in FIELDS}
W._field_title_to_col = lambda tid: {n: "field_%d" % i for i, n, _m in FIELDS}
W.require_table_in_tenant = lambda tid, tenant: None
W._require_widget_access = lambda cur, p, w: None
W._refuse_unknown_keys = lambda *a, **k: None
W.validate_write = lambda *a, **k: None
W.LinkCheck.errors = lambda *a, **k: {}   # T2673: its own test is test_link_check.py
W._pg_rows_raw = lambda tid, ids: {}
W._bulk_patch_after_hooks = lambda *a, **k: None
W._strip_blocked_row = lambda cur, tid, r, p, w: r




def _scope(cur, tid, ids):
    if 99 in ids:
        raise HTTPException(404, "no such row")


W._require_rows_in_scope = _scope
W._orders_rows = lambda *a, **k: False          # test_manual_order_gate.py has that one
written = []


def _write(tid, norm, olds, t2c, cur, **kw):
    written.append(norm)
    return [], [], len(norm), False


W._run_bulk_patch = _write
R1, R2, R9 = who("role1"), who("role2"), who("role9")


def ago(minutes):
    return (datetime.now(timezone.utc) - timedelta(minutes=minutes)).isoformat()


RUN = {"kind": "bulk-create", "table_id": PARTS, "created_by": G._actor(R1), "finished_at": ago(1),
       "result": {"created_ids": [1, 2, 99], "updated_ids": [3]}}
job = {}
G.write_jobs.get_job = lambda jid, tenant=None: {**RUN, **job} if (jid, tenant) == (5, T) else None
LINK = [{"id": 1, "Belongs to": [2]}, {"id": 3, "Belongs to": [1]}]


def send(cur, items=LINK, run=5, wid="W", page="pg", **changed):
    written.clear()
    job.clear()
    job.update(changed)
    try:
        W.bulk_patch_table_rows(str(PARTS), {"items": items, **({"importJob": run} if run is not None else {})},
                                pageId=page, widgetId=wid, recordTableId=None, current=cur)
    except HTTPException as e:
        return e.status_code if not written else "WRITTEN AND REFUSED"
    return 200 if written else "nothing written"


print("[1] who may")
check("may import, no Bulk edit: the links of the own import are written", send(R1), 200)
check("...added and updated rows alike", send(R1, [{"id": 3, "Belongs to": [2]}]), 200)
check("a run that was stopped half way", send(R1, status="cancelled"), 200)
check("Bulk edit still opens every field, with or without a run", (send(R9, [{"id": 1, "Price": 5}], None), send(R9, [{"id": 7, "Price": 5}])), (200, 200))
check("no Import, no Bulk edit", send(R2, created_by=G._actor(R2)), 403)

check("Import allowed on a widget of ANOTHER table", send(R1, wid="W_far"), 403)
check("no widget named", send(R1, wid=None), 403)

OWNER = who("owner")
check("the owner in Raw Data, named as such", send(OWNER, wid="__raw", page="__raw", created_by=G._actor(OWNER)), 200)
check("Raw Data without its name (the browser then sends neither page nor widget) is refused, the owner too", send(OWNER, wid=None, page=None, created_by=G._actor(OWNER)), 403)
check("a role that calls itself Raw Data", send(R1, wid="__raw", page="__raw"), 403)

print("[2] nothing more than those links")
check("without naming a run", send(R1, run=None), 403)
check("a run that does not exist", send(R1, run=6), 403)
check("a run named as text or true", (send(R1, run="5"), send(R1, run=True)), (403, 403))
check("a row the import did not write", send(R1, [{"id": 7, "Belongs to": [1]}]), 403)
check("...beside one it did", send(R1, LINK + [{"id": 7, "Belongs to": [1]}]), 403)
check("another field", send(R1, [{"id": 1, "Price": 5}]), 403)
check("another field beside the link", send(R1, [{"id": 1, "Belongs to": [2], "Price": 5}]), 403)
check("a link to another table", send(R1, [{"id": 1, "Material": [4]}]), 403)

check("an id that is no whole number", [send(R1, [{"id": x, "Belongs to": [2]}]) for x in ([1], {"a": 1}, "1", 1.0, None, True)], [422] * 6)
check("...also beside a good one, and for a role with Bulk edit", (send(R1, LINK + [{"id": [1], "Belongs to": [2]}]), send(R9, [{"id": [1], "Belongs to": [2]}])), (422, 422))

print("[3] only the caller's own, fresh import into this table")
check("somebody else's run", send(R1, created_by="other@x"), 403)
check("a run without a name on it", send(R1, created_by=""), 403)
check("a run into another table", send(R1, table_id=OTHER), 403)
check("another kind of run", send(R1, kind="bulk-delete"), 403)
check("a run from an hour ago", send(R1, finished_at=ago(60)), 403)
check("a run that is still going", send(R1, finished_at=None), 403)
check("an API token keeps asking for Bulk edit", G.grants(who("role1", pat={"id": 1}), "pg", "W", PARTS, LINK, 5), False)

print("[4] the other gates stay")
no_edit.add("field_2")
check("the link field is read-only for the role", send(R1), 403)
no_edit.clear()
check("a row outside the caller's rows", send(R1, [{"id": 99, "Belongs to": [1]}]), 404)

print("ALL PASS" if not FAILS else "%d FAILED: %s" % (len(FAILS), FAILS))
sys.exit(1 if FAILS else 0)
