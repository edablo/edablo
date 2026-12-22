#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2263: section ids and widget keys are unique across one table's record layouts
(and forms). Pure -- no server, no data dir.

    python3 backend/scripts/test_record_inner_id_unique.py
"""
import copy
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from backend import recordlayout_ids as R  # noqa: E402  (T2263 helpers)

FAILS = []


def check(cond, msg):
    print(("ok   " if cond else "FAIL ") + msg)
    if not cond:
        FAILS.append(msg)


def sec(sid, *keys):
    return {"id": sid, "header": {"visible": True, "title": sid, "allowedRoles": ["owner"]},
            "body": {"kind": "composer",
                     "grid": [{"i": k, "x": 0, "y": n, "w": 6, "h": 2} for n, k in enumerate(keys)],
                     "widgets": {k: {"type": "field", "config": {"fieldId": "field_1"}} for k in keys}}}


def layouts(*items):
    return {"_v": 1, "tableId": 860, "layouts": list(items)}


A = {"layoutId": "rl_a", "name": "Rodzic", "sections": [sec("sec_root", "w_1", "w_2"), sec("sec_x", "w_3")]}
B = {"layoutId": "rl_b", "name": "Podzespol",
     "headerWidgets": {"w_h": {"type": "field", "config": {}}}, "headerGrid": [{"i": "w_h", "x": 0, "y": 0, "w": 4, "h": 1}],
     "sections": [sec("sec_root", "w_1", "w_9"), sec("sec_y", "w_h")]}

cfg = layouts(copy.deepcopy(A), copy.deepcopy(B))

# -- detection -----------------------------------------------------------------
dsec, dwid = R.duplicate_inner_ids(cfg, "layouts", "layoutId")
check(set(dsec) == {"sec_root"}, "twin section across layouts found: %s" % sorted(dsec))
check(set(dwid) == {"w_1", "w_h"}, "twin widget across layouts AND header/section in one layout: %s" % sorted(dwid))
check(dsec["sec_root"] == ["Rodzic", "Podzespol"], "where names both layouts")

clean = layouts(copy.deepcopy(A))
check(R.duplicate_inner_ids(clean, "layouts", "layoutId") == ({}, {}), "one clean layout: nothing")

# -- write gate: only NEW twins are refused -------------------------------------
errs = R.new_duplicate_inner_id_errors(cfg, "layouts", "layoutId", stored=None)
check(len(errs) == 3 and all("used 2 times" in e for e in errs), "fresh twins -> 3 sentences: %s" % errs)
check(R.new_duplicate_inner_id_errors(cfg, "layouts", "layoutId", stored=copy.deepcopy(cfg)) == [],
      "twins already stored are not this write's doing")
more = copy.deepcopy(cfg)
more["layouts"][1]["sections"][1]["body"]["widgets"]["w_3"] = {"type": "field", "config": {}}
e2 = R.new_duplicate_inner_id_errors(more, "layouts", "layoutId", stored=copy.deepcopy(cfg))
check(len(e2) == 1 and "'w_3'" in e2[0], "a twin ADDED on top of stored ones is refused: %s" % e2)

# -- remint ----------------------------------------------------------------------
fixed = copy.deepcopy(cfg)
changes = R.remint_duplicate_inner_ids(fixed, "layouts", "layoutId")
check(R.duplicate_inner_ids(fixed, "layouts", "layoutId") == ({}, {}), "after remint: no duplicates")
check(len(changes) == 3, "3 ids re-minted: %s" % changes)
la, lb = fixed["layouts"]
check([s["id"] for s in la["sections"]] == ["sec_root", "sec_x"], "first layout keeps its section ids")
check(list(la["sections"][0]["body"]["widgets"]) == ["w_1", "w_2"], "first layout keeps its widget keys")
check("w_h" in lb["headerWidgets"], "header (first in its own layout) keeps w_h")
new_root = lb["sections"][0]["id"]
check(new_root != "sec_root" and new_root.startswith("sec_"), "second layout's root section re-minted: %s" % new_root)
bw = lb["sections"][0]["body"]
check("w_1" not in bw["widgets"] and "w_9" in bw["widgets"], "only the twin key moves, w_9 stays")
check(sorted(g["i"] for g in bw["grid"]) == sorted(bw["widgets"]), "grid entries follow their widget keys")
yw = lb["sections"][1]["body"]
check("w_h" not in yw["widgets"] and [g["i"] for g in yw["grid"]] == list(yw["widgets"]),
      "header/section twin inside one layout: section copy re-minted, grid follows")
check(lb["sections"][0]["header"]["allowedRoles"] == ["owner"], "section header (role allowlist) untouched")
check(list(bw["widgets"].values())[0] == B["sections"][0]["body"]["widgets"]["w_1"], "widget config untouched")

# -- deterministic: draft and live get the same new ids; a second run is a no-op --
other = copy.deepcopy(cfg)
R.remint_duplicate_inner_ids(other, "layouts", "layoutId")
check(other == fixed, "same input -> same new ids (draft and live stay in step)")
check(R.remint_duplicate_inner_ids(fixed, "layouts", "layoutId") == [], "second run changes nothing")

# -- forms share the machinery ----------------------------------------------------
forms = {"forms": [{"formId": "fm_1", "name": "F1", "sections": [sec("sec_f", "w_a")]},
                   {"formId": "fm_2", "name": "F2", "sections": [sec("sec_f", "w_a")]}]}
check(len(R.new_duplicate_inner_id_errors(forms, "forms", "formId")) == 2, "forms: twin section + widget refused")
R.remint_duplicate_inner_ids(forms, "forms", "formId")
check(R.duplicate_inner_ids(forms, "forms", "formId") == ({}, {}), "forms: repaired")

# -- legacy flat items ---------------------------------------------------------------
flat = {"layouts": [{"layoutId": "rl_1", "grid": [{"i": "w_z"}], "widgets": {"w_z": {"type": "field"}}},
                    {"layoutId": "rl_2", "grid": [{"i": "w_z"}], "widgets": {"w_z": {"type": "field"}}}]}
R.remint_duplicate_inner_ids(flat, "layouts", "layoutId")
check(flat["layouts"][1]["grid"][0]["i"] in flat["layouts"][1]["widgets"]
      and "w_z" not in flat["layouts"][1]["widgets"], "legacy flat: twin re-minted, grid follows")

# -- AI Builder preview says it before a human approves a dead proposal ----------
from types import SimpleNamespace  # noqa: E402
from backend import proposal as P  # noqa: E402


class _Ctx:
    def __init__(self, stored):
        self._s = stored

    def stored_table_config(self, skind, tid):
        return copy.deepcopy(self._s)


def _o(payload):
    return SimpleNamespace(where="ops[0] record_layout.save", kind="record_layout.save",
                           tid=860, target={"tableId": 860}, payload=payload, op={})


stored_clean = layouts(copy.deepcopy(A))
twin = {"layouts": [copy.deepcopy(A), dict(copy.deepcopy(A), layoutId="rl_copy", name="Kopia")]}
r = P._record_collection_reasons(_Ctx(stored_clean), _o(twin))
check(r and all(x.startswith("ops[0] record_layout.save: layouts:") for x in r) and any("'sec_root'" in x for x in r),
      "preview refuses a proposal that copies a layout with its ids: %d reason(s)" % len(r))
check(P._record_collection_reasons(_Ctx(cfg), _o({"layouts": [copy.deepcopy(B)]})) == [],
      "preview: a partial save over a table whose twins are ALREADY stored passes")
check(P._KIND_CHECKS.get("record_layout.save") is P._record_collection_reasons
      and P._KIND_CHECKS.get("record_form.save") is P._record_collection_reasons, "both kinds wired")

print("\n%d failure(s)" % len(FAILS))
sys.exit(1 if FAILS else 0)
