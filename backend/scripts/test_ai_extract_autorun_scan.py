#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_ai_extract_autorun_scan.py
# T713 -- the Auto-run DETECTION layer of AI Extract (router_ai_fill).
#
# Two regressions, both measured on the sandbox while verifying T713, both
# invisible to every gate because the code compiled and the manual path worked:
#
#   1. _view_extract_specs walked cfg["widgets"] only -- the LEGACY FLAT page
#      list. Every page created since T44 starts as v3 (views[].sections[]
#      .body.layout[]), so an aiExtract with auto=true on a page authored today
#      contributed NOTHING and Auto-run could never fire. The identical config
#      block yielded 0 specs in a v3 page and 1 in a flat one.
#   2. The hook was started on a bare threading.Thread, which begins with an
#      EMPTY contextvar context -- so channel_ctx's per-request data-root
#      override (T84-S5) did not travel, and the scan read the serving tree's
#      own DATA_ROOT instead of the tenant's.
#
# Pure: no DB, no model call, no network. Run from repo root:
#   python3 backend/scripts/test_ai_extract_autorun_scan.py
import json, os, sys, tempfile, threading

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
for envp in (os.path.join(ROOT, '.env'), '/srv/edablo-src/.env'):
    if os.path.exists(envp):
        for line in open(envp):
            line = line.strip()
            if line and not line.startswith('#') and '=' in line:
                k, v = line.split('=', 1)
                os.environ.setdefault(k, v)
        break

from backend import router_ai_fill as R                       # noqa: E402
from backend import tenant_paths                              # noqa: E402
from backend import channel_ctx                               # noqa: E402

FAILS = []


def check(name, cond):
    print(('  ok   ' if cond else '  FAIL ') + name)
    if not cond:
        FAILS.append(name)


AX = {
    "sourceKind": "attachment",
    "sourceFieldId": "field_14610",
    "contextFieldIds": [],
    "mapping": [{"label": "invoice number", "fieldId": "field_14611"},
                {"label": "total amount", "fieldId": "field_14613"}],
    "model": "sonnet",
    "auto": True,
}
TID = 1160


def _view(ax):
    return {"viewId": "v_grid", "name": "Grid", "type": "table",
            "typeConfig": {"aiExtract": ax}}


def v3_page(table_id=TID, ax=None, master_detail=False):
    """A page in the shape router_pageconfig hands out for anything new."""
    env = {"_v": 2, "shared": {"databaseId": "baserow", "tableId": str(table_id)},
           "views": [_view(ax if ax is not None else AX)]}
    widget = ({"id": "w_md", "type": "master_detail", "config": {"envelope": env}}
              if master_detail else
              dict(id="w_tab", type="data", config={"title": "Invoices"}, **env))
    return {"pageId": "x_v3", "_v": 3, "views": [{
        "id": "v_one", "label": "Invoices", "sections": [{
            "id": "sec", "header": {"visible": True, "title": "Invoices"},
            "body": {"kind": "composer", "layout": [widget]}}]}]}


def flat_page(table_id=TID, ax=None):
    """The legacy shape the scanner used to understand -- must keep working."""
    return {"pageId": "x_flat", "widgets": [{
        "id": "w_flat", "type": "data", "tableId": table_id,
        "views": [_view(ax if ax is not None else AX)]}]}


def full_bleed_page(table_id=TID):
    p = v3_page(table_id)
    sec = p["views"][0]["sections"][0]
    sec["body"] = {"kind": "full_bleed", "widget": sec["body"]["layout"][0]}
    return p


def scan(pages, tid=TID, tenant="t713"):
    """Run _view_extract_specs over a throwaway page_configs dir."""
    with tempfile.TemporaryDirectory() as d:
        for name, cfg in pages.items():
            with open(os.path.join(d, name + ".json"), "w", encoding="utf-8") as f:
                json.dump(cfg, f)
        orig = tenant_paths.page_configs_dir
        tenant_paths.page_configs_dir = lambda *a, **k: d
        R._view_spec_cache.clear()
        try:
            return R._view_extract_specs(tenant, tid)
        finally:
            tenant_paths.page_configs_dir = orig
            R._view_spec_cache.clear()


print("T713 -- Auto-run spec scan")

# --- the regression itself -------------------------------------------------
s = scan({"p": v3_page()})
check("v3 page with auto=true yields a spec (the T713 regression)", len(s) == 1)
if s:
    check("v3 spec carries the attachment source field",
          s[0]["kind"] == "attachment" and s[0]["src_fid"] == "field_14610")
    check("v3 spec carries the mapping", len(s[0]["mapping"]) == 2)
    check("v3 spec carries the model", s[0]["model"] == "sonnet")
    check("v3 spec signature names page/widget/view",
          s[0]["sig"] == "viewx|p|w_tab|v_grid")

# --- the shape that already worked must keep working -----------------------
check("legacy flat page still yields a spec", len(scan({"p": flat_page()})) == 1)
check("v3 and flat side by side yield one spec each",
      len(scan({"a": v3_page(), "b": flat_page()})) == 2)

# --- other v3 body shapes --------------------------------------------------
check("full-bleed section body is scanned", len(scan({"p": full_bleed_page()})) == 1)
check("master-detail envelope (config.envelope) is scanned",
      len(scan({"p": v3_page(master_detail=True)})) == 1)

# --- the gates that must still say no --------------------------------------
check("auto=false yields nothing",
      len(scan({"p": v3_page(ax=dict(AX, auto=False))})) == 0)
check("another table yields nothing", len(scan({"p": v3_page(table_id=999)})) == 0)
check("empty mapping yields nothing",
      len(scan({"p": v3_page(ax=dict(AX, mapping=[]))})) == 0)
check("mapping row without a label yields nothing",
      len(scan({"p": v3_page(ax=dict(AX, mapping=[{"label": " ", "fieldId": "field_1"}]))})) == 0)
check("attachment source with no source field yields nothing",
      len(scan({"p": v3_page(ax=dict(AX, sourceFieldId=""))})) == 0)
check("sourceKind=fields with no context fields yields nothing",
      len(scan({"p": v3_page(ax=dict(AX, sourceKind="fields", contextFieldIds=[]))})) == 0)
check("sourceKind=fields WITH context fields yields a spec",
      len(scan({"p": v3_page(ax=dict(AX, sourceKind="fields",
                                     contextFieldIds=["field_1"]))})) == 1)

# --- T2494: Auto-run just published counts at once --------------------------
with tempfile.TemporaryDirectory() as d:
    from backend.atomic_json import write_json_atomic                 # noqa: E402
    from backend.router_interface_publish import _atomic_swap_dir     # noqa: E402
    live, draft = os.path.join(d, "live", "page_configs"), os.path.join(d, "draft", "page_configs")
    for folder, auto in ((live, False), (draft, True)):
        os.makedirs(folder)
        with open(os.path.join(folder, "p.json"), "w", encoding="utf-8") as f:
            json.dump(v3_page(ax=dict(AX, auto=auto)), f)
    orig = tenant_paths.page_configs_dir
    tenant_paths.page_configs_dir = lambda *a, **k: live
    R._view_spec_cache.clear()
    try:
        check("Auto-run off: nothing, and the answer is remembered",
              R._view_extract_specs("t2494", TID) == [] and len(R._view_spec_cache) == 1)
        _atomic_swap_dir(draft, live)
        check("Publish with Auto-run on: the next upload is read",
              len(R._view_extract_specs("t2494", TID)) == 1)
        write_json_atomic(os.path.join(live, "p.json"), v3_page(ax=dict(AX, auto=False)))
        check("a page saved with Auto-run off stops it at once",
              R._view_extract_specs("t2494", TID) == [])
    finally:
        tenant_paths.page_configs_dir = orig
        R._view_spec_cache.clear()

# --- the data root must travel with the thread -----------------------------
print("T713 -- data-root override crosses the thread boundary")
seen = {}
done = threading.Event()


def _fake_hook(current, tid, row_id, titles):
    seen["root"] = channel_ctx.get_data_root_override()
    seen["args"] = (tid, row_id, tuple(titles or ()))
    done.set()


_orig_hook = R.maybe_recompute_on_source_change
R.maybe_recompute_on_source_change = _fake_hook
try:
    token = channel_ctx.set_data_root_override("/tmp/t713-live-root")
    try:
        R.spawn_recompute({"tenant_id": "t713"}, TID, 7, ["PDF"])
        done.wait(5)
    finally:
        channel_ctx.reset_data_root_override(token)
    check("spawn_recompute carries the data-root override into the thread",
          seen.get("root") == "/tmp/t713-live-root")
    check("spawn_recompute passes table/row/fields through",
          seen.get("args") == (TID, 7, ("PDF",)))

    # ...and a plain Thread does NOT -- the control that makes the line above mean
    # something. Without it the assertion would pass on a default of None too.
    seen.clear(); done.clear()
    token = channel_ctx.set_data_root_override("/tmp/t713-live-root")
    try:
        threading.Thread(target=_fake_hook,
                         args=({"tenant_id": "t713"}, TID, 7, ["PDF"]), daemon=True).start()
        done.wait(5)
    finally:
        channel_ctx.reset_data_root_override(token)
    check("CONTROL: a bare Thread loses it (this is the bug being fixed)",
          seen.get("root") is None)

    seen.clear(); done.clear()
    R.spawn_recompute_many({"tenant_id": "t713"}, TID, [(7, ["PDF"])])
    done.wait(5)
    check("spawn_recompute_many runs the batch (no override set -> None)",
          done.is_set() and seen.get("root") is None)
finally:
    R.maybe_recompute_on_source_change = _orig_hook

print()
if FAILS:
    print("FAILED (%d): %s" % (len(FAILS), "; ".join(FAILS)))
    sys.exit(1)
print("ALL PASS")
