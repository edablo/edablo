#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""test_health_unlinked_pages.py -- T1859 S1

Health's config domain (`health_scan._config_ref_issues`) promises, since T1280,
that everything on its list is something a designer can go and repair. A page
that hangs off no menu entry cannot be opened, so a dead reference inside it is
not repairable from Health -- it belongs to the Unlinked pages list, which offers
to delete the page.

Two rules, both measured here:
  * a page OUTSIDE the menu with a filter on a dead field yields NO issue;
  * the SAME page INSIDE the menu still yields one (regression guard -- the
    filter must not swallow real errors).
Membership is `dependencies.sidebar_page_map`, read from a synthetic tenant tree
under a temp PANEL_DATA_DIR. The reverse index and Postgres are stubbed, so this
belongs in CI.
"""
import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

DEAD_FIELD = 9001
TABLE = 77


def _write(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False)


class _Cur:
    def __init__(self):
        self._rows = []

    def execute(self, sql, params=None):
        # database_field: the referenced field is dead (no row back);
        # database_table: the table is alive.
        self._rows = [] if "database_field" in sql else [(TABLE,)]

    def fetchall(self):
        return self._rows

    def fetchone(self):
        return self._rows[0] if self._rows else None


class _Conn:
    def cursor(self):
        return _Cur()

    def close(self):
        pass


def _usage(page_id):
    return {"source": "page", "page_id": page_id, "table_id": TABLE,
            "table_name": "Test", "label": page_id, "kinds": ["Filter"],
            "locations": ["%s > Section 1 > Chart" % page_id],
            "namespaces": ["draft", "live"]}


def main():
    tmp = tempfile.mkdtemp(prefix="t1859-")
    os.environ["PANEL_DATA_DIR"] = tmp
    try:
        from backend import health_scan, dependencies

        # pg_menu in both menus; pg_liveonly = its section was deleted in the
        # draft, not yet published; pg_draftonly = a section added in the draft.
        menus = {"draft": ["pg_menu", "pg_draftonly"], "live": ["pg_menu", "pg_liveonly"]}
        for ns, ids in menus.items():
            _write(os.path.join(tmp, "t-h", ns, "sidebar_config", "full_config.json"),
                   {"sections": [{"id": "ops", "label": "Ops",
                                  "subs": [{"id": p, "label": p} for p in ids]}]})

        health_scan.pg_connect = lambda: _Conn()
        dependencies._get_index = lambda tenant_id: {
            "fields": {"field_%d" % DEAD_FIELD: [_usage(p) for p in
                       ("pg_menu", "pg_orphan", "pg_liveonly", "pg_draftonly")]}}

        failures = []
        issues = health_scan._config_ref_issues("t-h", [1])
        pages = sorted({(i.get("detail") or {}).get("page_id") for i in issues})
        if "pg_orphan" in pages:
            failures.append("page outside the menu still reported: %s" % pages)
        if "pg_menu" not in pages:
            failures.append("REGRESSION: page in the menu with a dead filter no longer "
                            "reported: %s" % pages)

        # The chip: a page is broken only in the layer whose MENU lists it.
        by = {(i.get("detail") or {}).get("page_id"): i.get("detail") or {} for i in issues}
        want = {"pg_menu": (["draft", "live"], "design"),
                "pg_liveonly": (["live"], "publish"),
                "pg_draftonly": (["draft"], "design")}
        for pid, (nss, fix) in want.items():
            got = (by.get(pid, {}).get("namespaces"), by.get(pid, {}).get("fix_by"))
            if got != (nss, fix):
                failures.append("%s: namespaces/fix_by %s, expected %s" % (pid, got, (nss, fix)))

        # Non-page sources keep the table rule only (no page_id to look up).
        lay = {"source": "record_layout", "table_id": TABLE, "item_id": "rl_x",
               "kinds": ["Filter"], "label": "Layout"}
        if not health_scan._usage_is_reachable(lay, {TABLE}, {}):
            failures.append("record layout dropped by the menu rule")

        if failures:
            for f in failures:
                print("FAIL:", f)
            return 1
        print("OK: test_health_unlinked_pages (%d issue(s), pages=%s)" % (len(issues), pages))
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
