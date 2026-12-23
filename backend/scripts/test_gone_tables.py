#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2550: the layouts of a deleted table are not offered by Publish, not promoted, and removable.

No database: the table list is a stub cursor.  Run: python3 backend/scripts/test_gone_tables.py
"""
import json
import os
import sys
import tempfile

os.environ["PANEL_DATA_DIR"] = tempfile.mkdtemp(prefix="t2550_")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from backend.scripts.skip_policy import skip_import  # noqa: E402

try:
    from fastapi import HTTPException
    from backend import gone_tables as gt, interface_versions as iv, router_interface_publish as rip, tenant_manager
    from backend.pg import PgError
    from backend.tenant_paths import NS_DRAFT, NS_LIVE, interface_dir
except Exception as e:                       # pragma: no cover - env-dependent
    skip_import("test_gone_tables", e)

FAILS = []
T = "acme"


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + ("" if cond else "  -> %s" % (detail,)))
    if not cond:
        FAILS.append(name)


def path(ns, sub, name):
    return os.path.join(interface_dir(T, sub, ns), name)


def put(ns, sub, name, obj):
    os.makedirs(os.path.dirname(path(ns, sub, name)), exist_ok=True)
    with open(path(ns, sub, name), "w") as f:
        json.dump(obj, f)


def read(ns, sub, name):
    try:
        with open(path(ns, sub, name)) as f:
            return json.load(f)
    except FileNotFoundError:
        return None


# id -> (name, trashed, database). The tenant lists database 1 only; 2 is a detached one.
# 30 is not here at all: deleted for good.
TABLES = {10: ("Orders", False, 1), 20: ("Old", True, 1), 40: ("Detached", False, 2), 50: ("Elsewhere", True, 2)}
DOWN = [False]


class Conn:
    def cursor(self):
        return self

    def execute(self, sql, args):
        self.ids = args[0]

    def fetchall(self):
        return [(i, *TABLES[i]) for i in self.ids if i in TABLES]

    def close(self):
        pass


def connect(**_kw):
    if DOWN[0]:
        raise PgError("down")
    return Conn()


gt.pg_connect = connect
tenant_manager.tenant_app_ids = lambda _t: [1]
rip.can_design = lambda _u: True
USER = {"tenant_id": T, "session": {}, "user": {}}

for tid in (10, 20, 30, 40):
    put(NS_DRAFT, "record_layouts", f"{tid}.json", {"v": "draft"})
put(NS_LIVE, "record_layouts", "20.json", {"v": "live"})
put(NS_LIVE, "record_layouts", "40.json", {"v": "live"})
put(NS_DRAFT, "record_miniatures", "50.json", {"v": "draft"})
put(NS_DRAFT, "record_forms", "20.json", {"v": "draft"})
put(NS_DRAFT, "manual_orders", "30.json", {"v": "draft"})
put(NS_DRAFT, "page_configs", "p.json", {"layout": []})

check("deleted = in the trash or gone; only a name from the tenant's own database is told",
      gt.gone_tables(T) == {"20": {"name": "Old", "kinds": ["form", "layout"]}, "30": {"name": None, "kinds": ["layout"]},
                            "50": {"name": None, "kinds": ["card"]}},
      gt.gone_tables(T))
d = iv.diff_draft_vs_live(T)
check("Publish offers the layout of the living table only",
      (d["layouts"], d["forms"], d["cards"]) == (["10"], [], []), d)
det = {(i["kind"], i["id"]) for i in iv.detail_draft_vs_live(T)}
check("...and so does the described list", ("layout", "10") in det and not {k for k in det if k[1] in ("20", "30", "40", "50")}, det)

rip.publish_interface(force=False, title="", comment="", current=USER)
check("published: the living table", read(NS_LIVE, "record_layouts", "10.json") == {"v": "draft"})
check("not published: the trashed table keeps its live layout", read(NS_LIVE, "record_layouts", "20.json") == {"v": "live"})
check("not published: a layout that was never live", read(NS_LIVE, "record_layouts", "30.json") is None)
check("not published: a detached database's table keeps its live layout", read(NS_LIVE, "record_layouts", "40.json") == {"v": "live"})
check("the drafts stay, for a restore", read(NS_DRAFT, "record_layouts", "20.json") == {"v": "draft"})

try:
    rip.remove_deleted_table_files(40, current=USER)
    check("Remove refuses a table of a detached database", False)
except HTTPException as e:
    check("Remove refuses a table of a detached database", e.status_code == 409, e.status_code)
check("...and both its files stay",
      (read(NS_DRAFT, "record_layouts", "40.json"), read(NS_LIVE, "record_layouts", "40.json")) == ({"v": "draft"}, {"v": "live"}))
tenant_manager.tenant_app_ids = lambda _t: [1, 2]
check("attached again: offered for Publish again", "40" in iv.diff_draft_vs_live(T)["layouts"], iv.diff_draft_vs_live(T))
tenant_manager.tenant_app_ids = lambda _t: [1]

TABLES[20] = ("Old", False, 1)
check("after a restore the layout is back and offered again", iv.diff_draft_vs_live(T)["layouts"] == ["20"], iv.diff_draft_vs_live(T))
for tid, why in ((20, "a restored table"), (10, "a living table"), (99, "an unknown id")):
    try:
        rip.remove_deleted_table_files(tid, current=USER)
        check("Remove refuses " + why, False)
    except HTTPException as e:
        check("Remove refuses " + why, e.status_code == 409, e.status_code)
check("...and nothing of it is lost", read(NS_DRAFT, "record_layouts", "20.json") is not None)

TABLES[20] = ("Old", True, 1)
DOWN[0] = True
check("database down: nothing counts as deleted", gt.gone_tables(T) == {})
DOWN[0] = False
rip.remove_deleted_table_files(20, current=USER)
check("Remove: draft and live files are gone",
      all(read(ns, s, "20.json") is None for ns in (NS_DRAFT, NS_LIVE) for s in ("record_layouts", "record_forms")))
check("...the other tables are untouched", read(NS_DRAFT, "record_layouts", "30.json") and read(NS_LIVE, "record_layouts", "10.json"))

rip.can_design = lambda _u: False
try:
    rip.remove_deleted_table_files(30, current=USER)
    check("Remove needs the designer right", False)
except HTTPException as e:
    check("Remove needs the designer right", e.status_code == 403, e.status_code)

print("%d failed" % len(FAILS))
sys.exit(1 if FAILS else 0)
