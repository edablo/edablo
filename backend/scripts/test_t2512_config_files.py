#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2512 -- ids that become paths, and two people saving one settings file.

R3-10-01 / R3-11-01  a version id of "..", "../x" or "/etc" left the versions folder.
R3-12-01             the history folder of a page took the raw page id.
R3-03-04             two saves of table_access / row_scope at once: one was lost.
R3-03-01             a designer read and wrote forms of a table hidden from them.
Run: python3 backend/scripts/test_t2512_config_files.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

PASS, FAIL = 0, []


def check(label, cond, detail=None):
    global PASS
    if cond:
        PASS += 1
    else:
        FAIL.append(label + ("" if detail is None else f"  [{detail}]"))


def attempt(name, fn):
    """Run one block; an exception in it is a FAIL of that block, not of the file."""
    try:
        fn()
    except Exception as e:   # noqa: BLE001
        FAIL.append(f"{name}: {type(e).__name__}: {str(e)[:200]}")

import json   # noqa: E402
import tempfile   # noqa: E402
import threading   # noqa: E402
import time   # noqa: E402

TMP = tempfile.mkdtemp(prefix="t2512-")
os.environ["PANEL_DATA_DIR"] = TMP

from fastapi import HTTPException   # noqa: E402
from backend import interface_versions as IV   # noqa: E402
from backend import row_scope_store as RS   # noqa: E402
from backend import router_pageconfig as PC   # noqa: E402
from backend import router_recordform as RF   # noqa: E402
from backend import table_access as TA   # noqa: E402

T = "t-x"


# ── version ids ──────────────────────────────────────────────────────────────
def versions():
    root = IV.interface_versions_dir(T)
    good = os.path.join(root, "1700000000000")
    os.makedirs(good, exist_ok=True)
    with open(os.path.join(good, "meta.json"), "w") as f:
        json.dump({"version_id": "1700000000000", "title": "ok"}, f)
    outside = os.path.join(os.path.dirname(root), "elsewhere")
    os.makedirs(outside, exist_ok=True)
    with open(os.path.join(outside, "meta.json"), "w") as f:
        json.dump({"title": "OUTSIDE"}, f)
    for vid in ("..", "../elsewhere", outside, "1700000000000/../../elsewhere", "."):
        check(f"get_version({vid[-20:]!r}) is unknown", IV.get_version(T, vid) is None)
        check(f"_version_title({vid[-20:]!r}) reads nothing", IV._version_title(T, vid) == "", IV._version_title(T, vid))
    check("CONTROL a real id opens", (IV.get_version(T, "1700000000000") or {}).get("title") == "ok")
    # pruning: an index entry that points outside must not delete anything
    keep = os.path.join(outside, "keep.txt")
    open(keep, "w").close()
    IV._write_index(T, [{"version_id": str(1700000000100 + i)} for i in range(IV.MAX_VERSIONS - 1)] + [{"version_id": "../elsewhere"}])
    IV.record_publish_version(T, title="new")
    check("pruning deletes only a folder of a version", os.path.exists(keep))


attempt("versions", versions)


# ── page history ─────────────────────────────────────────────────────────────
def history():
    folder = os.path.join(TMP, "pages")
    os.makedirs(folder)
    path = os.path.join(folder, "abc.json")
    with open(path, "w") as f:
        f.write("{}")
    PC._backup_prev(path, "../../escaped")
    check("page history stays in its own folder", not os.path.exists(os.path.join(TMP, "escaped")), os.listdir(TMP))
    check("CONTROL the copy is made", os.path.isdir(os.path.join(folder, ".history", "escaped")), os.listdir(folder))


attempt("history", history)


# ── two saves at once ────────────────────────────────────────────────────────
def together(jobs):
    errs = []

    def run(j):
        try:
            j()
        except Exception as e:   # noqa: BLE001
            errs.append(repr(e))
    ts = [threading.Thread(target=run, args=(j,)) for j in jobs]
    [t.start() for t in ts]
    [t.join() for t in ts]
    return errs


def races():
    slow = TA.write_json_atomic

    def slow_write(*a, **k):          # the window between read and write, made wide
        time.sleep(0.03)
        return slow(*a, **k)
    TA.write_json_atomic = slow_write
    from backend import access_audit, table_reach
    access_audit.table_access_changed = lambda *a, **k: None
    table_reach.invalidate_access_caches = lambda *a, **k: None
    errs = together([lambda i=i: TA.set_table_roles(T, 100 + i, ["role1"]) for i in range(8)])
    TA._CACHE.clear()
    check("table access: eight saves at once are all kept", set(TA.load(T)) == {100 + i for i in range(8)} and not errs, (sorted(TA.load(T)), errs))
    RS.write_json_atomic = slow_write
    tree = {"conj": "and", "items": []}
    errs = together([lambda i=i: RS.set_rule(T, 200 + i, "role1", tree) for i in range(8)]
                    + [lambda: RS.set_identity_map(T, 5, "field_6")])
    RS._CACHE.clear()
    rules, ident = RS._load_doc(T)
    check("row rules: eight saves and the people table are all kept",
          len(rules) == 8 and ident == {"tableId": 5, "emailField": "field_6"} and not errs, (sorted(rules), ident, errs))


attempt("races", races)


def lock():
    from backend.config_lock import config_write_lock
    p = os.path.join(TMP, "one.json")
    with config_write_lock(p):
        try:
            with config_write_lock(p, wait=0.1):
                code = 200
        except HTTPException as e:
            code = e.status_code
    check("a lock held too long answers 409, not a hang", code == 409, code)
    with config_write_lock(p, wait=0.1):
        check("CONTROL a released lock is free", True)


attempt("lock", lock)


# ── forms and field settings of a table hidden from the designer ─────────────
def forms():
    def reach(user, tid):
        if user.get("who") == "designer":
            raise HTTPException(status_code=403, detail="This table is not available for your role")
    RF.require_table_reachable = reach
    RF.require_table_in_tenant = lambda *a, **k: None
    RF.can_design = lambda user: True

    class Reached(Exception):
        pass

    def stop(*a, **k):
        raise Reached()
    from backend import pat_inverse_guard
    pat_inverse_guard.guard_record_form_put = stop
    RF.normalize_field_meta_saved, RF.validate_field_meta = RF.normalize_field_meta, stop
    for name, fn in (("forms", RF.put_record_forms), ("field settings", RF.put_field_meta)):
        for who, want in (("designer", 403), ("owner", "reached")):
            try:
                fn("20", {"fields": {}}, user={"tenant_id": T, "who": who, "user": {"roles": ["owner"], "role": "owner"}})
                got = 200
            except HTTPException as e:
                got = e.status_code
            except Reached:
                got = "reached"
            check(f"{name}: {who} -> {want}", got == want, got)


attempt("forms", forms)


print(f"{PASS} passed, {len(FAIL)} failed")
for f in FAIL:
    print("FAIL  " + f)
sys.exit(1 if FAIL else 0)
