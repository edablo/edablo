#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""test_publish_page_deletes.py -- T1859 S2

A nav delete may queue its pages for deletion WITH THE NEXT PUBLISH (the maintainer,
2026-10-12). Rules held here, against the real publish endpoint on a synthetic
tenant under a temp PANEL_DATA_DIR (no Baserow, so it belongs in CI):

  * queued, before Publish: the page file stays in draft AND live (live still
    serves it);
  * Publish deletes it from both, with a backup in .history, reports it as
    deleted, and empties the queue;
  * the version snapshot taken by that Publish does NOT contain the page
    (a snapshot with the page but without its menu entry would resurrect an
    orphan on rollback);
  * a page put back in the draft menu before Publish leaves the queue on the
    sidebar save (sync), so the list never promises a delete;
  * a page the guard refuses at Publish (back in the menu by a path that did not
    sync) is skipped with a reason and the Publish still succeeds;
  * the queue lives outside the swapped subdirs: Publish copies nothing of it
    into live or into versions/.
"""
import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)


def _write(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False)


def _nav(root, tenant, ns, pages):
    _write(os.path.join(root, tenant, ns, "sidebar_config", "full_config.json"),
           {"sections": [{"id": "ops", "label": "Ops",
                          "subs": [{"id": p, "label": p} for p in pages]}]})


def _page(root, tenant, ns, p):
    _write(os.path.join(root, tenant, ns, "page_configs", p + ".json"),
           {"pageId": p, "_v": 3, "views": []})


def _has(root, tenant, ns, p):
    return os.path.isfile(os.path.join(root, tenant, ns, "page_configs", p + ".json"))


def main():
    tmp = tempfile.mkdtemp(prefix="t1859s2-")
    os.environ["PANEL_DATA_DIR"] = tmp
    failures = []
    try:
        from backend import router_interface_publish as rip
        from backend.unlinked_pages import (sync_pending_page_deletes, read_pending_page_deletes,
                                            pending_page_deletes_path)
        from backend.tenant_paths import tenant_data_root
        rip.can_design = lambda current: True
        T = "t-pub"
        current = {"tenant_id": T, "session": {"login": "t@x"}, "user": {"name": "T"}}
        troot = tenant_data_root(T)
        if not troot.startswith(tmp):
            print("FAIL: tenant root %s outside temp dir" % troot)
            return 1

        # Initial state: both layers list keep, gone, back, sneaky.
        for ns in ("draft", "live"):
            _nav(tmp, T, ns, ["pg_keep", "pg_gone", "pg_back", "pg_sneaky"])
            for p in ("pg_keep", "pg_gone", "pg_back", "pg_sneaky"):
                _page(tmp, T, ns, p)

        # Designer deletes gone/back/sneaky from the draft menu and queues them.
        _nav(tmp, T, "draft", ["pg_keep"])
        q = sync_pending_page_deletes(T, add=["pg_gone", "pg_back", "pg_sneaky", "home", "../x"])
        if sorted(q) != ["pg_back", "pg_gone", "pg_sneaky"]:
            failures.append("queue after delete: %s (built-in / bad ids must be refused)" % q)
        for ns in ("draft", "live"):
            if not _has(tmp, T, ns, "pg_gone"):
                failures.append("pg_gone removed from %s BEFORE publish" % ns)

        # pg_back is restored (undo) -> a sidebar save syncs it out of the queue.
        _nav(tmp, T, "draft", ["pg_keep", "pg_back"])
        q = sync_pending_page_deletes(T)
        if "pg_back" in q:
            failures.append("pg_back still queued after returning to the draft menu: %s" % q)
        # pg_sneaky comes back WITHOUT a sync (some other writer) -> guard must refuse at publish.
        _nav(tmp, T, "draft", ["pg_keep", "pg_back", "pg_sneaky"])

        res = rip.publish_interface(force=False, title="", comment="", current=current)
        pd = res.get("page_deletes") or {}
        deleted = sorted(d["page_id"] for d in pd.get("deleted", []))
        skipped = sorted(s["page_id"] for s in pd.get("skipped", []))
        if deleted != ["pg_gone"]:
            failures.append("deleted: %s (expected ['pg_gone'])" % deleted)
        if skipped != ["pg_sneaky"]:
            failures.append("skipped: %s (expected ['pg_sneaky'])" % skipped)
        for ns in ("draft", "live"):
            if _has(tmp, T, ns, "pg_gone"):
                failures.append("pg_gone still in %s after publish" % ns)
            for p in ("pg_keep", "pg_back", "pg_sneaky"):
                if not _has(tmp, T, ns, p):
                    failures.append("%s lost from %s" % (p, ns))
            hist = os.path.join(tmp, T, ns, "page_configs", ".history")
            if not any(n.startswith("pg_gone.") for n in (os.listdir(hist) if os.path.isdir(hist) else [])):
                failures.append("no pg_gone backup in %s/.history" % ns)

        after = read_pending_page_deletes(T)
        if after["pending"]:
            failures.append("queue not cleared: %s" % after["pending"])
        if [s.get("page_id") for s in after["skipped"]] != ["pg_sneaky"]:
            failures.append("skipped record wrong: %s" % after["skipped"])

        vid = (res.get("version") or {}).get("version_id")
        vdir = os.path.join(troot, "versions", str(vid))
        if not vid or not os.path.isdir(vdir):
            failures.append("no version snapshot written")
        else:
            if os.path.isfile(os.path.join(vdir, "page_configs", "pg_gone.json")):
                failures.append("version snapshot still holds the deleted page")
            for dp, _, names in os.walk(vdir):
                if "pending_page_deletes.json" in names:
                    failures.append("queue copied into the version snapshot")
        for dp, _, names in os.walk(os.path.join(troot, "live")):
            if "pending_page_deletes.json" in names:
                failures.append("queue copied into live")
        if not pending_page_deletes_path(T).startswith(os.path.join(troot, "draft")):
            failures.append("queue not under draft/")

        # A publish with an empty queue reports nothing and touches nothing.
        res2 = rip.publish_interface(force=False, title="", comment="", current=current)
        if (res2.get("page_deletes") or {}).get("deleted"):
            failures.append("second publish deleted again: %s" % res2.get("page_deletes"))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    if failures:
        for f in failures:
            print("FAIL:", f)
        return 1
    print("OK: test_publish_page_deletes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
