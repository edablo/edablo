# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_page_widget_ids.py
# T2094: a widget id must be unique WITHIN A PAGE, across all of its views.
# Headless regression guard for the new rule in pageconfig_schema
# (widget_id_sites / duplicate_widget_ids / validate_page_config) and for the
# repair script (fix_duplicate_widget_ids.py). Pure stdlib, no framework --
# run by edablo-build-ok (test_*.py glob) and standalone:
#   python3 backend/scripts/test_page_widget_ids.py
#
# Why a whole file: the first duplicate reached production (northwind pg_3194f8, one
# id in seven views) through a write path OUTSIDE the editor, and every
# server-side lookup resolves a widget id by first match -- so six views were
# silently governed by the seventh's permissions. The rule has to hold on the
# validator every write path shares, and this file proves it does for BOTH
# config shapes and for the AI-proposal route (the same POST).

import copy
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
import backend.pageconfig_schema as S  # noqa: E402

_passed = 0
_failed = 0


def ok(cond, msg):
    global _passed, _failed
    if cond:
        _passed += 1
    else:
        _failed += 1
        print("FAIL:", msg)


def widget(wid, **cfg):
    return {"id": wid, "type": "data", "x": 0, "y": 0, "w": 6, "h": 4,
            "config": dict(cfg), "views": [{"viewId": "v_" + wid[2:], "type": "table"}]}


def v3_page(views):
    """views: list of (label, [widgets]) -> one composer section per view."""
    return {
        "pageId": "pg_t2094", "_v": 3,
        "views": [{
            "id": "v_%d" % i, "label": label,
            "sections": [{"id": "sec_%d" % i, "header": S.default_section_header(),
                          "body": {"kind": "composer", "layout": layout}}],
        } for i, (label, layout) in enumerate(views)],
    }


def legacy_page(views):
    return {"pageId": "pg_t2094", "_v": 2,
            "views": [{"id": "v_%d" % i, "label": label, "layout": layout}
                      for i, (label, layout) in enumerate(views)]}


# --- positive: distinct ids across views pass ------------------------------
clean = v3_page([("A", [widget("w_a1"), widget("w_a2")]), ("B", [widget("w_b1")])])
ok(S.validate_page_config(clean) == [], "v3 distinct ids validate clean: %r" % S.validate_page_config(clean))
ok(S.duplicate_widget_ids(clean) == {}, "duplicate_widget_ids empty on clean page")
sites = S.widget_id_sites(clean)
ok(sites == {"w_a1": ["A"], "w_a2": ["A"], "w_b1": ["B"]}, "widget_id_sites maps id -> view label: %r" % sites)

clean_legacy = legacy_page([("A", [widget("w_a1")]), ("B", [widget("w_b1")])])
ok(S.validate_page_config(clean_legacy) == [], "legacy distinct ids validate clean")

# --- negative: the northwind shape -- one id, once per view --------------------------
dup = v3_page([(lbl, [widget("w_mshag9v9wyu", title=lbl)])
               for lbl in ("Cięcie", "Wiercenie", "Spawanie", "Toczenie", "Malowanie", "Druk 3D", "Składanie")])
errs = S.validate_page_config(dup)
ok(len(errs) == 1, "one error per duplicated id, not per copy: %r" % errs)
ok(errs and "w_mshag9v9wyu" in errs[0], "error names the id")
ok(errs and "7 times" in errs[0], "error says how many copies")
ok(errs and "Spawanie" in errs[0] and "Składanie" in errs[0], "error lists the views that carry it")
ok(errs and "T2094" in errs[0], "error cites the ticket")
ok(S.duplicate_widget_ids(dup) == {"w_mshag9v9wyu": ["Cięcie", "Wiercenie", "Spawanie", "Toczenie", "Malowanie", "Druk 3D", "Składanie"]},
   "duplicate_widget_ids reports every site in view order")

# twice in ONE view is a duplicate too (the label repeats)
same_view = v3_page([("A", [widget("w_x"), widget("w_x")])])
e2 = S.validate_page_config(same_view)
ok(len(e2) == 1 and "views: A, A" in e2[0], "duplicate within one view is caught: %r" % e2)

# two different duplicated ids -> two errors
two = v3_page([("A", [widget("w_p"), widget("w_q")]), ("B", [widget("w_p"), widget("w_q")])])
ok(len(S.validate_page_config(two)) == 2, "two duplicated ids -> two errors")

# a duplicate does not mask the structural errors already reported
broken = copy.deepcopy(dup)
broken["views"][0]["sections"][0]["body"]["layout"][0].pop("type")
eb = S.validate_page_config(broken)
ok(any("missing string 'type'" in e for e in eb) and any("w_mshag9v9wyu" in e for e in eb),
   "structural errors and the duplicate are both reported: %r" % eb)

# legacy shape, including the flat widgets[] fallback
dup_legacy = legacy_page([("A", [widget("w_l")]), ("B", [widget("w_l")])])
el = S.validate_page_config(dup_legacy)
ok(len(el) == 1 and "w_l" in el[0] and "views: A, B" in el[0], "legacy duplicate across views is caught: %r" % el)
flat = {"pageId": "pg_f", "views": [{"id": "v_0", "label": "A", "layout": [widget("w_f")]}], "widgets": [widget("w_f")]}
ef = S.validate_page_config(flat)
ok(len(ef) == 1 and "views: A, ?" in ef[0], "legacy flat widgets[] fallback counts toward the page: %r" % ef)

# full_bleed widget participates
fb = v3_page([("A", [widget("w_fb")])])
fb["views"].append({"id": "v_fb", "label": "FB", "sections": [
    {"id": "sec_fb", "header": S.default_section_header(),
     "body": {"kind": "full_bleed", "widget": {"id": "w_fb", "type": "data"}}}]})
ok(S.duplicate_widget_ids(fb) == {"w_fb": ["A", "FB"]}, "full_bleed widget counts toward uniqueness")

# ids that are not strings / empty are the shape validator's business, not ours
odd = v3_page([("A", [{"id": "", "type": "data"}, {"id": "", "type": "data"}])])
ok(S.duplicate_widget_ids(odd) == {}, "empty ids are not reported as duplicates (shape validator owns them)")

# --- read path: warn once per (page, id), never repair -------------------------
import logging  # noqa: E402

class _Catch(logging.Handler):
    def __init__(self):
        super().__init__()
        self.records = []

    def emit(self, record):
        self.records.append(record.getMessage())

catch = _Catch()
log = logging.getLogger("backend.pageconfig_schema")
log.addHandler(catch)
log.setLevel(logging.WARNING)
S._DUP_WARNED.clear()
before = copy.deepcopy(dup)
S.normalize_page_config(copy.deepcopy(dup))
S.normalize_page_config(copy.deepcopy(dup))
log.removeHandler(catch)
ok(len(catch.records) == 1, "read path warns ONCE per process for the same (page, id): %r" % catch.records)
ok(catch.records and "w_mshag9v9wyu" in catch.records[0] and "pg_t2094" in catch.records[0],
   "warning names the id and the page")
ok(S.duplicate_widget_ids(S.normalize_page_config(copy.deepcopy(before))) != {},
   "normalize does NOT repair the duplicate (repair is an explicit script)")

# --- the AI-proposal route shares the validator ------------------------------
# page.save / page.create both target POST /api/page-config/{page_id}, which is
# the ONLY caller of validate_page_config on that route -- assert the contract
# (ALLOWED_OPS) still points there, so a future re-route cannot bypass the rule
# without this test turning red.
try:
    import backend.proposal as P
    saves = {ep for _m, ep in P.ALLOWED_OPS["page.save"]}
    creates = {ep for _m, ep in P.ALLOWED_OPS["page.create"]}
    ok(saves == {"/api/page-config/{page_id}"}, "page.save targets the designer's POST only: %r" % saves)
    ok("/api/page-config/{page_id}" in creates, "page.create goes through the same POST: %r" % creates)
except Exception as exc:  # proposal.py needs nothing beyond stdlib, so this is a real failure
    ok(False, "proposal.py import failed: %r" % (exc,))

# --- repair script --------------------------------------------------------------
import importlib.util  # noqa: E402
import json  # noqa: E402
import tempfile  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "fix_dup", os.path.join(os.path.dirname(os.path.abspath(__file__)), "fix_duplicate_widget_ids.py"))
F = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(F)

src = copy.deepcopy(dup)
for i, v in enumerate(src["views"]):
    w = v["sections"][0]["body"]["layout"][0]
    w["viewAccess"] = {"enabledTypes": ["table"], "defaultViewId": "v_4d5c1519", "allowUserSwitch": False}
    w["views"] = [{"viewId": "v_4d5c1519", "type": "table", "name": "Zlecenia pordukcyjne - %s" % v["label"]}]
fixed, changes = F.remint_duplicates(copy.deepcopy(src))
ok(S.duplicate_widget_ids(fixed) == {}, "remint leaves no duplicate widget id")
ok(S.validate_page_config(fixed) == [], "remint output validates clean: %r" % S.validate_page_config(fixed))
first = fixed["views"][0]["sections"][0]["body"]["layout"][0]
ok(first["id"] == "w_mshag9v9wyu" and first["views"][0]["viewId"] == "v_4d5c1519",
   "the FIRST copy keeps its id and its internal view id (server lookups already resolve to it)")
ok(len(changes) == 6, "six copies re-minted: %r" % changes)
rest = [v["sections"][0]["body"]["layout"][0] for v in fixed["views"][1:]]
ok(len({w["id"] for w in rest} | {first["id"]}) == 7, "every copy got a distinct id")
ok(all(w["views"][0]["viewId"] != "v_4d5c1519" for w in rest), "internal view ids of copies re-minted too")
ok(all(w["viewAccess"]["defaultViewId"] == w["views"][0]["viewId"] for w in rest),
   "viewAccess.defaultViewId follows the re-minted internal view id")
ok(all(w["config"]["title"] == src["views"][i + 1]["sections"][0]["body"]["layout"][0]["config"]["title"]
       for i, w in enumerate(rest)), "config of every copy is preserved byte for byte apart from ids")

renamed, n = F.rename_in_view_names(copy.deepcopy(fixed), "Zlecenia pordukcyjne", "Zlecenia produkcyjne")
ok(n == 7, "typo rename touches every table-view name: %d" % n)
ok(all("pordukcyjne" not in w["views"][0]["name"] for w in S.iter_widgets(renamed)), "typo gone from view names")
ok(F.rename_in_view_names(copy.deepcopy(renamed), "Zlecenia pordukcyjne", "Zlecenia produkcyjne")[1] == 0,
   "rename is idempotent")

# file-level: dry run writes nothing, apply writes + snapshot
with tempfile.TemporaryDirectory() as td:
    path = os.path.join(td, "pg_t2094.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(src, fh, ensure_ascii=False)
    rc = F.main([path])
    ok(rc == 0, "dry run exits 0")
    with open(path, encoding="utf-8") as fh:
        ok(json.load(fh) == src, "dry run leaves the file untouched")
    rc = F.main([path, "--apply", "--rename", "Zlecenia pordukcyjne=Zlecenia produkcyjne"])
    ok(rc == 0, "apply exits 0")
    with open(path, encoding="utf-8") as fh:
        after = json.load(fh)
    ok(S.duplicate_widget_ids(after) == {} and "pordukcyjne" not in json.dumps(after, ensure_ascii=False),
       "apply writes the repaired, renamed config")
    hist = os.path.join(td, ".history", "pg_t2094")
    ok(os.path.isdir(hist) and len(os.listdir(hist)) == 1, "apply leaves one .history snapshot of the pre-fix file")
    rc = F.main([path, "--apply"])
    ok(rc == 0 and len(os.listdir(hist)) == 1, "second apply on a clean file changes nothing and snapshots nothing")

print("test_page_widget_ids: %d passed, %d failed" % (_passed, _failed))
sys.exit(1 if _failed else 0)
