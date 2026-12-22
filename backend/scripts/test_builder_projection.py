#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2093 (AI Builder D+): what the AI READS is what it may send BACK.

the maintainer 2026-10-30: the strict contract (T2069) is not loosened -- the read path
is shaped to it. builder_schema.project() turns a stored config into the
contract's shape; builder_schema.graft_internal() puts back, on the way in,
what project() cut, so a config read, changed in one place and proposed does
not delete the settings the contract does not describe. This test holds both:

  1. ROUND-TRIP. For every sample in backend/schemas/samples/ and for the same
     sample DIRTIED with what stored configs really carry (readOnly keys, the
     revision, the grid stamp, legacy leftovers, keys no schema describes):
     project(config) passes validate_strict UNCHANGED, and
     graft(project(config), config) == config, minus the root `_rev` only.
  2. GRAFT RULES. A contract key the AI removed stays removed; a widget moved
     to another section keeps its cut keys; condition ids repeated across
     widgets (each filter numbers its own) do not cross; a widget whose type
     changed takes nothing from its old self; the root revision never comes
     back (the executor stamps the pinned one, T2072).
  3. HONEST LIMITS. A widget type the contract does not cover passes WHOLE and
     is named in `blocking`; a stored value outside an enum is NOT changed by
     the projection (it is the user's) and is named in `blocking`.
  4. THE ROUTE. GET /api/ai-builder/config is on the designer token's
     allowlist, and create_proposal grafts before it stores.
  5. NEGATIVE CONTROL. Sections 1-3 run a second time with project() replaced
     by "strip nothing"; at least one round-trip check must FAIL then, or this
     test proves nothing.

Measured while writing it (2026-10-30, 214 draft configs of sandbox, northwind and
two demo tenants read from production): graft(project(c), c) == c for all 214;
150 project to a config strict validation accepts, 64 carry a widget/view type
or a stored value outside the contract (the list is in T2093).

Pure stdlib, no database. Run: python3 backend/scripts/test_builder_projection.py
"""
import copy
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend import builder_schema as b   # noqa: E402

SAMPLES = os.path.join(b.SCHEMA_DIR, "samples")
STRUCTURES = ("page", "sidebar_config", "record_layout", "record_form", "section")

FAILS = []


def check(name, cond, detail=None, out=None):
    out = FAILS if out is None else out
    if out is FAILS:
        print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        out.append(name)
        if detail and out is FAILS:
            for line in detail[:8]:
                print("      " + str(line))


def samples():
    for name in sorted(os.listdir(SAMPLES)):
        if name.endswith(".json"):
            with open(os.path.join(SAMPLES, name), encoding="utf-8") as fh:
                yield name[:-5], json.load(fh)["config"]


def no_root_rev(cfg):
    c = copy.deepcopy(cfg)
    if isinstance(c, dict):
        c.pop("_rev", None)
    return c


def dirty(kind, cfg):
    """The sample as a stored config really looks: bookkeeping and leftovers
    next to every key the contract knows."""
    c = copy.deepcopy(cfg)
    if kind in ("page", "record_layout", "record_form", "sidebar_config"):
        c["_rev"] = 7
    if kind in ("page", "record_layout", "record_form"):
        c["_gridRes"] = 2
    if kind == "sidebar_config":
        for sec in c.get("sections") or []:
            sec["system"] = False
    if kind in ("page", "section"):
        secs = [c] if kind == "section" else [s for v in c.get("views") or [] for s in v.get("sections") or []]
        if kind == "section":
            c.setdefault("body", {}).setdefault("layout", [])
        for sec in secs:
            for w in (sec.get("body") or {}).get("layout") or []:
                w["minH"] = 4
                if isinstance(w.get("config"), dict):
                    w["config"]["_initViewType"] = "table"
                for v in w.get("views") or []:
                    v["userFilter"] = {"logicalOperator": "and", "conditions": []}
                    v["visibleFields"] = ["field_1", "field_2"]
    if kind in ("record_layout", "record_form"):
        key = "layouts" if kind == "record_layout" else "forms"
        for lay in c.get(key) or []:
            lay["_rev"] = 3
            for sec in lay.get("sections") or []:
                for w in ((sec.get("body") or {}).get("widgets") or {}).values():
                    if isinstance(w.get("config"), dict):
                        w["config"]["lastKnownTitle"] = "Old title"
    if kind == "table":
        c["minH"] = 4
        for v in c.get("views") or []:
            v["userFilter"] = {}
    if kind in b.widget_kinds() and kind != "table":   # T2121: every widget with a config
        c["maxH"] = 40
    if kind == "map":        # T2121: the run the map saved itself
        c.setdefault("config", {})["plan"] = {"order": [3, 1, 2], "at": 1761900000000}
    if kind == "tree":       # T2121: pre-T1381 row content, still stored on old trees
        c.setdefault("config", {})["labelFieldId"] = "field_1"
    return c


# ── 1-3: run once for real, once as the negative control ──────────────────────
def run(project, out):
    for kind, cfg in samples():
        for label, stored in (("clean", cfg), ("dirtied", dirty(kind, cfg))):
            r = project(kind, stored)
            v = b.validate_strict(kind, r["config"])
            check("%s/%s: projection passes strict validation unchanged" % (kind, label),
                  v["ok"], v["errors"], out)
            check("%s/%s: nothing in `blocking`" % (kind, label), not r["blocking"], r["blocking"], out)
            g = b.graft_internal(kind, copy.deepcopy(r["config"]), stored)
            check("%s/%s: graft(project(c), c) == c without the root _rev" % (kind, label),
                  no_root_rev(g) == no_root_rev(stored), None, out)
            if label == "dirtied" and isinstance(stored, dict) and "_rev" in stored:
                check("%s: the root _rev is never grafted back" % kind, "_rev" not in g, None, out)
            if label == "dirtied":
                check("%s: `removed` names what was cut" % kind, bool(r["removed"]), None, out)


def identity(kind, value):
    return {"config": copy.deepcopy(value), "removed": [],
            "blocking": b.validate_strict(kind, value).get("errors") or []}


print("[1] round-trip over samples, clean and dirtied")
run(b.project, FAILS)

# ── 2: graft rules on a hand-built page ───────────────────────────────────────
print("[2] graft rules")


def page(*sections):
    return {"pageId": "x_t2093", "_v": 3, "_rev": 5, "_gridRes": 2,
            "views": [{"id": "v1", "label": "P", "sections": list(sections)}]}


def section(sid, *widgets):
    return {"id": sid, "header": {"visible": False},
            "body": {"kind": "composer", "layout": list(widgets)}}


def stat(wid, cond_id, label):
    return {"id": wid, "type": "stat", "x": 0, "y": 0, "w": 6, "h": 8, "minH": 4,
            "config": {"tableId": "938", "aggregation": "count_records", "title": wid,
                       "filters": {"logicalOperator": "and", "conditions": [
                           {"id": cond_id, "fieldId": "field_1", "operator": "is_not_empty",
                            "_fieldLabel": label}]}}}


stored = page(section("s1", stat("w_a", "c1", "Label A"), stat("w_b", "c1", "Label B")),
              section("s2"))
proj = b.project("page", stored)
check("hand-built page projects to the contract", not proj["blocking"], proj["blocking"])
check("the hand-built page round-trips", no_root_rev(b.graft_internal("page", proj["config"], stored))
      == no_root_rev(stored))

moved = copy.deepcopy(proj["config"])
w_b = moved["views"][0]["sections"][0]["body"]["layout"].pop(1)
moved["views"][0]["sections"][1]["body"]["layout"].append(w_b)
g = b.graft_internal("page", moved, stored)
gw = g["views"][0]["sections"][1]["body"]["layout"][0]
check("a widget moved to another section keeps its cut key (minH)", gw.get("minH") == 4, [gw])
check("repeated condition ids do not cross widgets: w_b keeps ITS label",
      gw["config"]["filters"]["conditions"][0].get("_fieldLabel") == "Label B",
      [gw["config"]["filters"]["conditions"][0]])
ga = g["views"][0]["sections"][0]["body"]["layout"][0]
check("... and w_a keeps its own", ga["config"]["filters"]["conditions"][0].get("_fieldLabel") == "Label A")

dropped = copy.deepcopy(proj["config"])
del dropped["views"][0]["sections"][0]["body"]["layout"][0]["config"]["title"]
g = b.graft_internal("page", dropped, stored)
check("a contract key the AI removed stays removed",
      "title" not in g["views"][0]["sections"][0]["body"]["layout"][0]["config"])

retyped = copy.deepcopy(proj["config"])
retyped["views"][0]["sections"][0]["body"]["layout"][0] = {
    "id": "w_a", "type": "chart", "x": 0, "y": 0, "w": 6, "h": 8, "config": {"tableId": "938"}}
g = b.graft_internal("page", retyped, stored)
check("a widget whose type changed takes nothing from its old self",
      "minH" not in g["views"][0]["sections"][0]["body"]["layout"][0])
check("graft leaves its arguments alone", "minH" not in moved["views"][0]["sections"][1]["body"]["layout"][0])
check("page-level cut keys come back (_gridRes)", g.get("_gridRes") == 2)
check("the root revision does not", "_rev" not in g)

# ── 3: honest limits ──────────────────────────────────────────────────────────
print("[3] what the projection does NOT do")
odd = page(section("s1", {"id": "w_t", "type": "section_header", "x": 0, "y": 0, "w": 6, "h": 8,
                          "config": {"anything": 1}, "minH": 2}))
r = b.project("page", odd)
kept = r["config"]["views"][0]["sections"][0]["body"]["layout"][0]
check("an uncovered widget type passes WHOLE", kept == odd["views"][0]["sections"][0]["body"]["layout"][0])
check("... and is named in `blocking`", any("'section_header' is not covered" in e for e in r["blocking"]), r["blocking"])
bad = page(section("s1", stat("w_a", "c1", "L")))
bad["views"][0]["sections"][0]["body"]["layout"][0]["config"]["aggregation"] = "count"
r = b.project("page", bad)
check("a stored value outside the enum is NOT rewritten",
      r["config"]["views"][0]["sections"][0]["body"]["layout"][0]["config"]["aggregation"] == "count")
check("... and is named in `blocking`", any("aggregation" in e for e in r["blocking"]), r["blocking"])
check("strip_internal (the T2069 mode) still keeps unknown keys outside legacy bags",
      "minH" not in b.strip_internal("page", page(section("s1", stat("w_a", "c1", "L"))))["views"][0]
      ["sections"][0]["body"]["layout"][0]
      and b.strip_internal("sidebar_config", {"sections": [], "invented": 1}).get("invented") == 1)

# ── 4: the route ──────────────────────────────────────────────────────────────
print("[4] route wiring")
from backend import personal_tokens as pt   # noqa: E402
check("GET /api/ai-builder/config is on the designer token's allowlist",
      pt.path_allowed("GET", "/api/ai-builder/config", "designer"))
check("... and NOT on the data token's", not pt.path_allowed("GET", "/api/ai-builder/config", "data"))
with open(os.path.join(ROOT, "backend", "router_ai_builder.py"), encoding="utf-8") as fh:
    src = fh.read()
create = src[src.index("async def create_proposal("):]
create = create[:create.index("\n@router.")]
check("create_proposal grafts the read keys back before it stores",
      create.index("await _graft_reads(") < create.index("ai_proposals.create("))
check("... and only after validation", create.index("validate_proposal_semantic(") < create.index("await _graft_reads("))

# ── 5: negative control ───────────────────────────────────────────────────────
print("[5] negative control: projection disabled")
neg = []
run(identity, neg)
check("with the projection disabled the round-trip FAILS (%d checks red)" % len(neg), len(neg) > 0)

print()
print("%d FAIL" % len(FAILS) if FAILS else "ALL PASS")
sys.exit(1 if FAILS else 0)
