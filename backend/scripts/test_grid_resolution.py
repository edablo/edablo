# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_grid_resolution.py
# Headless regression guard for T94 (half vertical grid step: ROW_HEIGHT 20->6
# with a backend read-scaler that doubles every stored grid item y/h once -> res-2).
# Pure stdlib, no framework -- run by edablo-build-ok (test_*.py glob) and
# standalone: `python3 backend/scripts/test_grid_resolution.py`.
#
# Exercises the REAL scalers (NO reimplementation) by importing the actual modules
# the GET/PUT paths use:
#   pageconfig_schema.scale_grid_item / scale_grid_vertical   (page configs)
#   recordlayout_schema.scale_grid_vertical_records           (record layouts + forms)
# and reads the REAL ROW_HEIGHT / MARGIN straight out of frontend/src/constants.js,
# so the pixel-identity proof tracks the value actually shipped (not a copy).
#
# Asserts:
#   1. scale_grid_item contract    -- y/h/minH/maxH x GRID_RES; x/w/minW/maxW + bools
#                                     + non-numbers + non-dict left untouched.
#   2. scale_grid_vertical (page)  -- v3 composer + full-bleed + legacy/v2 zones doubled,
#                                     stamped _gridRes, idempotent, res-2 passthrough.
#   3. scale_grid_vertical_records -- all 3 record zones (grid / sections.body.grid /
#                                     headerGrid) across layouts AND forms; stamped;
#                                     idempotent; default builders stamped res-2.
#   4. PIXEL IDENTITY              -- a res-1 layout authored at the pre-T94 20px row
#                                     renders byte-for-byte identically once doubled to
#                                     res-2 at the CURRENT ROW_HEIGHT, via react-grid-
#                                     layout's own top/height geometry. Active only while
#                                     ROW_HEIGHT keeps the pixel-preserving pitch
#                                     (legacy_pitch == current_pitch * GRID_RES, i.e.
#                                     ROW_HEIGHT 6). Turning the vertical-zoom dial
#                                     deactivates this sub-check by design (the scaler
#                                     contract + idempotency above stay enforced).
# Exit 0 = all pass, 1 = any fail.

import os
import re
import sys
import copy

_REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, _REPO)
from backend import pageconfig_schema as P        # noqa: E402
from backend import recordlayout_schema as R       # noqa: E402

GRID_RES = P.GRID_RES

_passed = 0
_failed = 0


def ok(cond, msg):
    global _passed, _failed
    if cond:
        _passed += 1
    else:
        _failed += 1
        print("FAIL:", msg)


def eq(msg, got, want):
    ok(got == want, "%s (got %r, want %r)" % (msg, got, want))


def same(msg, a, b):
    # dict/structure comparison -- skip the repr dump so a FAIL line stays readable
    ok(a == b, msg)


# --- REAL constants pulled from the frontend source ------------------------
_const_src = open(os.path.join(_REPO, "frontend", "src", "constants.js"), encoding="utf-8").read()
_m_rh = re.search(r"export\s+const\s+ROW_HEIGHT\s*=\s*(\d+)", _const_src)
_m_mg = re.search(r"export\s+const\s+MARGIN\s*=\s*\[\s*\d+\s*,\s*(\d+)\s*\]", _const_src)
ok(_m_rh is not None, "ROW_HEIGHT found in constants.js")
ok(_m_mg is not None, "MARGIN vertical found in constants.js")
ROW_HEIGHT = int(_m_rh.group(1)) if _m_rh else 6
MARGIN_V = int(_m_mg.group(1)) if _m_mg else 8

# Immutable pre-T94 geometry every stored res-1 layout was authored against.
# MARGIN was NOT touched by T94, so the legacy vertical margin == current MARGIN_V.
LEGACY_ROW_HEIGHT = 20


# react-grid-layout's own placement math (calcGridItemPosition). containerPadding is
# a constant offset, identical on the canvas before and after the migration, so it
# cancels in the pre/post comparison and is omitted on both sides.
def rgl_top(y, row_h, margin_v):
    return (row_h + margin_v) * y


def rgl_height(h, row_h, margin_v):
    return row_h * h + max(0, h - 1) * margin_v


# === 1. scale_grid_item contract ===========================================
_item = {"i": "w_1", "x": 3, "y": 5, "w": 8, "h": 7, "minH": 2, "maxH": 40,
         "minW": 2, "maxW": 24, "static": True}
_orig = copy.deepcopy(_item)
P.scale_grid_item(_item)
eq("item y x GRID_RES", _item["y"], _orig["y"] * GRID_RES)
eq("item h x GRID_RES", _item["h"], _orig["h"] * GRID_RES)
eq("item minH x GRID_RES", _item["minH"], _orig["minH"] * GRID_RES)
eq("item maxH x GRID_RES", _item["maxH"], _orig["maxH"] * GRID_RES)
eq("item x preserved", _item["x"], _orig["x"])
eq("item w preserved", _item["w"], _orig["w"])
eq("item minW preserved", _item["minW"], _orig["minW"])
eq("item maxW preserved", _item["maxW"], _orig["maxW"])
eq("item bool static untouched (isinstance(True,int) trap)", _item["static"], True)
eq("item string id untouched", _item["i"], "w_1")
eq("scale_grid_item non-dict passthrough", P.scale_grid_item(None), None)

# === 2. scale_grid_vertical (page config) ==================================
# Build from the REAL default (guaranteed iter_widgets-traversable v3), populate a
# composer section + a full-bleed section, drop the res stamp to mimic legacy res-1.
_page = P.default_v3_page("pg_x")
_hdr = copy.deepcopy(_page["views"][0]["sections"][0]["header"])
_page["views"][0]["sections"][0]["body"]["layout"] = [
    {"i": "a", "x": 0, "y": 2, "w": 6, "h": 4, "minH": 1, "maxH": 20},
    {"i": "b", "x": 6, "y": 6, "w": 6, "h": 8},
]
_page["views"][0]["sections"].append({
    "id": "s2", "header": _hdr,
    "body": {"kind": "full_bleed", "widget": {"i": "c", "x": 0, "y": 0, "w": 24, "h": 12}},
})
_page.pop("_gridRes", None)
P.scale_grid_vertical(_page)
eq("page stamped res-2", _page.get("_gridRes"), GRID_RES)
_la = _page["views"][0]["sections"][0]["body"]["layout"]
eq("composer a.y doubled", _la[0]["y"], 2 * GRID_RES)
eq("composer a.h doubled", _la[0]["h"], 4 * GRID_RES)
eq("composer a.minH doubled", _la[0]["minH"], 1 * GRID_RES)
eq("composer a.maxH doubled", _la[0]["maxH"], 20 * GRID_RES)
eq("composer a.x preserved", _la[0]["x"], 0)
eq("composer a.w preserved", _la[0]["w"], 6)
eq("composer b.h doubled", _la[1]["h"], 8 * GRID_RES)
_fb = _page["views"][0]["sections"][1]["body"]["widget"]
eq("full_bleed c.h doubled", _fb["h"], 12 * GRID_RES)
eq("full_bleed c.w preserved", _fb["w"], 24)
_snap = copy.deepcopy(_page)
P.scale_grid_vertical(_page)
same("page scale idempotent (second pass no-op)", _page, _snap)

# legacy/v2 page branch: views[].layout[] + flat widgets[]
_legacy = {"_v": 2,
           "views": [{"layout": [{"i": "x", "x": 1, "y": 3, "w": 4, "h": 5}]}],
           "widgets": [{"i": "y", "x": 0, "y": 7, "w": 2, "h": 2}]}
P.scale_grid_vertical(_legacy)
eq("legacy view layout y doubled", _legacy["views"][0]["layout"][0]["y"], 3 * GRID_RES)
eq("legacy flat widget h doubled", _legacy["widgets"][0]["h"], 2 * GRID_RES)
eq("legacy stamped res-2", _legacy.get("_gridRes"), GRID_RES)

# res-2 passthrough: an already-scaled config (e.g. a published DEV->LIVE copy) must
# NOT be doubled a second time -- the stamp is the only guard.
_already = {"_v": 2, "_gridRes": GRID_RES,
            "views": [{"layout": [{"i": "z", "x": 0, "y": 9, "w": 3, "h": 3}]}]}
_asnap = copy.deepcopy(_already)
P.scale_grid_vertical(_already)
same("res-2 page passthrough (no re-double)", _already, _asnap)
eq("scale_grid_vertical non-dict passthrough", P.scale_grid_vertical(7), 7)
eq("default_v3_page stamped res-2", P.default_v3_page("pg").get("_gridRes"), GRID_RES)

# === 3. scale_grid_vertical_records (3 zones x layouts+forms) ===============
_rec = {"layouts": [{
    "layoutId": "rl_1",
    "grid": [{"i": "g1", "x": 0, "y": 1, "w": 6, "h": 3}],
    "sections": [{"id": "s", "body": {"kind": "composer",
                                      "grid": [{"i": "g2", "x": 2, "y": 4, "w": 6, "h": 5}],
                                      "widgets": {}}}],
    "headerGrid": [{"i": "hg", "x": 0, "y": 0, "w": 4, "h": 2}],
}]}
R.scale_grid_vertical_records(_rec)
_L = _rec["layouts"][0]
eq("rec legacy grid h doubled", _L["grid"][0]["h"], 3 * GRID_RES)
eq("rec section body grid h doubled", _L["sections"][0]["body"]["grid"][0]["h"], 5 * GRID_RES)
eq("rec section body grid x preserved", _L["sections"][0]["body"]["grid"][0]["x"], 2)
eq("rec headerGrid h doubled", _L["headerGrid"][0]["h"], 2 * GRID_RES)
eq("rec headerGrid x preserved", _L["headerGrid"][0]["x"], 0)
eq("rec stamped res-2", _rec.get("_gridRes"), GRID_RES)
_rsnap = copy.deepcopy(_rec)
R.scale_grid_vertical_records(_rec)
same("rec scale idempotent (second pass no-op)", _rec, _rsnap)

_form = {"forms": [{"formId": "fm_1", "grid": [{"i": "f", "x": 0, "y": 2, "w": 6, "h": 4}]}]}
R.scale_grid_vertical_records(_form)
eq("form grid h doubled", _form["forms"][0]["grid"][0]["h"], 4 * GRID_RES)
eq("form stamped res-2", _form.get("_gridRes"), GRID_RES)
eq("rec non-dict passthrough", R.scale_grid_vertical_records(None), None)
eq("default_record_layouts stamped res-2", R.default_record_layouts("851").get("_gridRes"), GRID_RES)

# === 4. PIXEL IDENTITY (res-1 @ pre-T94 20px == res-2 @ current ROW_HEIGHT) ===
LEGACY_PITCH = LEGACY_ROW_HEIGHT + MARGIN_V          # 28, fixed forever (res-1 baseline)
CURRENT_PITCH = ROW_HEIGHT + MARGIN_V                # 14 at ROW_HEIGHT 6
_identity = (LEGACY_PITCH == CURRENT_PITCH * GRID_RES)
if _identity:
    for (y, h) in [(0, 1), (0, 4), (1, 2), (2, 3), (5, 8), (10, 12), (7, 20)]:
        eq("pixel top identity y=%d" % y,
           rgl_top(y, LEGACY_ROW_HEIGHT, MARGIN_V),
           rgl_top(y * GRID_RES, ROW_HEIGHT, MARGIN_V))
        eq("pixel height identity h=%d" % h,
           rgl_height(h, LEGACY_ROW_HEIGHT, MARGIN_V),
           rgl_height(h * GRID_RES, ROW_HEIGHT, MARGIN_V))
else:
    print("SKIP: pixel-identity guard inactive -- ROW_HEIGHT=%d is a deliberate vertical "
          "zoom (legacy pitch %d != current pitch %d * GRID_RES %d). Scaler contract + "
          "idempotency above stay enforced."
          % (ROW_HEIGHT, LEGACY_PITCH, CURRENT_PITCH, GRID_RES))

print("\nRESULT: %d passed, %d failed" % (_passed, _failed))
sys.exit(1 if _failed else 0)
