#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2264 S5 (brief B7): read every stored config of a tenant the way the designer
connector reads it, send it back unchanged, and nothing the panel stored may be lost.

the maintainer 2026-11-22: "nie chce miec zadnych, ale to zadnych miejsc, ktorych nie moge
zmienic". The symptom that started T2264 was `edablo_pages` listing
slot2Fields[0].numberDisplay / barColor / progressMax under `removed` for
pg_c146c5: keys the panel stored and the contract did not describe, so the AI
could neither read nor set them.

WHAT `removed` MEANS, and why the test does not demand an empty list. project()
cuts three kinds of key, and only one of them is a parity gap:
  readOnly  server bookkeeping (`_fieldLabel` caches, `_gridRes`, a view's
            seeded `userFilter`) -- not a setting; an AI may not write it, the
            write path grafts it back. NOT a gap.
  legacy    a key on an x-legacyBag node the contract knows to be a leftover
            of an older shape. Allowed only when it is on that node's
            LEGACY_ALLOW list below, each with the reason nothing reads it.
  closed    a key on a closed object (additionalProperties false) the contract
            does not describe. ALWAYS a gap: the panel stored it, the AI cannot
            see it. This is what pg_c146c5 was.
So the assertion is: zero `closed` cuts, zero `legacy` cuts outside the allow
list, and graft_internal(project(x)) == x (send back unchanged = stored unchanged).

DATA. Reads, never writes. Default root: /path/to/edablo-data (the development machine's
copy, carried until 2026-10-31); production data lives on the production host and is
read there with --root. Missing root = SKIP (exit 0, says so) -- CI has no tenant
data; the probe runs where the data is.
Kinds: page_configs/*.json -> page, record_layouts/*.json -> record_layout,
record_forms/*.json -> record_form, sidebar_config.json -> sidebar_config.

Run: python3 backend/scripts/test_builder_roundtrip_data.py [--root DIR]
     [--tenant northwind] [--ns draft] [--report FILE.md]
"""
import argparse
import copy
import glob
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend import builder_schema as b   # noqa: E402

# Leftovers NOTHING reads any more, by generic path suffix. One line each, with the
# reason, each checked in the code on 2026-11-22 (T2264 audit) -- a key that turns
# out to be READ must leave this list and go into the schema instead. A key the
# renderer still reads (labelFieldId of a tree, allowAdd, numberDisplay...) is NOT
# here: it is in the schema, described as legacy, so the connector shows and sets it.
LEFTOVER_ALLOW = {
    # pre-envelope copies on a table widget's config; the schema's config node says so
    # (x-legacyBag "the envelope path never writes them again") and the Table renderer
    # reads title / allow* / columns / pdf from views[].typeConfig (viewToFlat), never here
    ".body.layout[].config.title": "pre-envelope copy; the title is views[].typeConfig.title",
    ".body.layout[].config.titleMode": "pre-envelope copy; typeConfig.titleMode is read",
    ".body.layout[].config.columns": "pre-envelope copy; typeConfig.columns is read",
    ".body.layout[].config.pdf": "pre-envelope copy (demo seed); typeConfig.pdf is read",
    ".body.layout[].config.allowCopy": "pre-envelope copy; typeConfig.allowCopy is read",
    ".body.layout[].config.allowDelete": "pre-envelope copy; typeConfig.allowDelete is read",
    ".body.layout[].config.allowDragEdit": "pre-envelope copy; typeConfig.allowDragEdit is read",
    ".body.layout[].config.allowOpenRecord": "pre-envelope copy; typeConfig.allowOpenRecord is read",
    # per-column picker card before 2026-06-09 (107fd8914): since then the table reads
    # columns[col].linkMiniatureConfig (TableGrid -> LinkedRecordPicker); `miniatureConfig`
    # survives only as the PICKER's prop name. No write, no read of a column's
    # miniatureConfig anywhere; the schema's columns node names it a leftover (T2254) and
    # test_builder_schema asserts it is cut. Found on production, northwind draft, record_layouts
    # 860 / 875 (60x, chat run 2026-11-22) -- the development machine copy of 31.10 had none.
    ".columns.*.miniatureConfig": "pre-2026-06-09 column picker card; read as linkMiniatureConfig since",
    # T2264 second pass, production, all tenants draft+live (chat run 2026-11-22 15:25), each
    # checked in the code -- nothing writes or reads these:
    # a column's `editable`: column editability comes from the field (type, locked);
    # no table code reads columns[col].editable (the schema's columns node already names
    # it an AI invention). northwind record_layouts/857 w_pp_dok.
    ".columns.*.editable": "invented column key; editability comes from the field, nothing reads it",
    # header.filters: the shape of DESIGN_sections.md (an empty list in the design
    # sketch); sections filter through userTabs / userDropdowns (+ legacy sectionFilters),
    # no code reads header.filters. northwind pg_t2066pr.
    ".header.filters": "DESIGN_sections.md sketch shape; sections filter via userTabs / userDropdowns",
    # a pre-envelope column order on a data widget's config, like config.columns above
    ".body.layout[].config.colOrder": "pre-envelope copy; typeConfig.colOrder is read",
    # attachDisplay on a record field widget: no code anywhere reads or writes it; the
    # attachment look is attachDisplayMode (sandbox record_forms/938, hand-made probe)
    ".config.attachDisplay": "no reader or writer anywhere; the attachment look is attachDisplayMode",
    # config.text on a record `text` widget: widgets/Text reads description (legacy
    # content), never text (sandbox record_layouts/938 w_t2001txt, hand-made probe)
    ".widgets.*.config.text": "the text widget reads description / legacy content, never text",
    # typeConfig.lanes on a view of type gantt_t2224: no such view type (viewRenderers
    # has none), the T2224 partial-read probe; nothing reads typeConfig.lanes
    ".typeConfig.lanes": "view of a non-existent type (T2224 probe); nothing reads typeConfig.lanes",
    # template shape before fc3b6e7d7 (T1740, 2026-09-19): counters and charts declared as
    # a data widget holding a view of type stat / chart, which ViewRouter cannot draw
    # ("View type not available"), and the sort in typeConfig instead of views[].sort.
    # The templates were rebuilt; these are the test-t1739 pages applied before that.
    ".typeConfig.agg": "pre-fc3b6e7d7 template stat VIEW; ViewRouter draws no stat view",
    ".typeConfig.label": "pre-fc3b6e7d7 template stat VIEW; ViewRouter draws no stat view",
    ".typeConfig.chartType": "pre-fc3b6e7d7 template chart VIEW in a page data widget",
    ".typeConfig.x": "pre-fc3b6e7d7 template chart VIEW in a page data widget",
    ".typeConfig.y": "pre-fc3b6e7d7 template chart VIEW in a page data widget",
    ".typeConfig.sort": "pre-fc3b6e7d7 template: the sort lives in views[].sort, nothing reads typeConfig.sort",
    # view-type keys of shapes before the card slots; grep of frontend/src finds no reader
    ".typeConfig.enableTrash": "no reader in frontend/src or backend",
    ".typeConfig.cardFields": "pre-slot card shape; the card reads slot1FieldId / slot2Fields",
    ".typeConfig.titleField": "pre-slot card shape; the card reads slot1FieldId",
    ".typeConfig.startFieldLabel": "label cache of a retired key; the timeline reads startFieldId",
    ".typeConfig.labelFieldLabel": "at the ROOT of typeConfig a stray cache; CalendarSpecialDaysCfg keeps it inside specialDays",
    # group items: the panel writes {fieldId, fieldName, desc, defaultCollapsed}; useGroupCollapse
    # and GroupSortTabs read fieldId only. {id, desc} / {fieldId, dir} came from seed scripts
    # (seed_demo_catering) and hand-made sandbox probes, and group by nothing.
    ".group[].id": "seed shape; grouping reads group[].fieldId (demo tenants: grouping is inert)",
    ".group[].dir": "hand-made probe shape; grouping reads group[].desc",
    # hand-made sandbox probes in shapes no panel version wrote (x_t1141ver, x_mstje8nzzv4)
    ".body.layout[].config.stat": "sandbox probe: a page stat keeps its keys flat in config",
    ".body.layout[]._v": "sandbox probe: an envelope hung on a pivot item; pivot reads config",
    ".body.layout[].shared": "sandbox probe: an envelope hung on a pivot item; pivot reads config",
    ".body.layout[].views": "sandbox probe: an envelope hung on a pivot item; pivot reads config",
}


def _suffix_hit(generic, suf):
    """generic ends with suf; a `*` segment in suf matches one key (columns.<field>)."""
    if "*" not in suf:
        return generic.endswith(suf)
    return re.search(re.escape(suf).replace(r"\*", r"[^.\[]+") + "$", generic) is not None


def _allowed(generic):
    return next((r for suf, r in LEFTOVER_ALLOW.items() if _suffix_hit(generic, suf)), None)


def classify(kind, value):
    """[(path, key, reason)] for every key project() cuts -- the same walk as
    builder_schema._strip(closed=True), with the reason kept."""
    out = []

    def walk(v, schema, p):
        if not isinstance(schema, dict):
            return
        if schema.get("x-dispatch") and isinstance(v, dict):
            k = b._WIDGET_ALIASES.get(str(v.get("type") or ""), str(v.get("type") or ""))
            if k in b.widget_kinds():
                walk(v, b.load_schema(k), p)
            return
        if isinstance(v, dict) and isinstance(schema.get("x-values"), dict):
            for key, el in v.items():
                walk(el, schema["x-values"], "%s.%s" % (p, key))
            return
        if isinstance(v, dict):
            props = schema.get("properties") or {}
            for key, child in v.items():
                sub = props.get(key)
                path = "%s.%s" % (p, key)
                if isinstance(sub, dict) and sub.get("readOnly"):
                    out.append((path, key, "readOnly"))
                    continue
                if sub is None and schema.get("x-legacyBag"):
                    out.append((path, key, "legacy"))
                    continue
                if sub is None and schema.get("additionalProperties") is False:
                    out.append((path, key, "closed"))
                    continue
                if isinstance(sub, dict):
                    walk(child, sub, path)
        elif isinstance(v, list) and isinstance(schema.get("items"), dict):
            for i, el in enumerate(v):
                walk(el, schema["items"], "%s[%d]" % (p, i))

    walk(value, b.load_schema(kind), "$")
    return out


def served(kind, cfg, name):
    """The config as the connector's read path gets it: router_ai_builder._served
    calls the designer's own GET handlers, which normalise the stored file first
    (legacy page shapes, header.sectionFilters, grid resolution, revisions). The
    same pure functions, in the same order -- a raw file is NOT what the AI sees."""
    from backend import pageconfig_schema as pc, recordlayout_schema as rl
    if kind == "page":
        cfg = pc.normalize_page_id(cfg, name)
        cfg = pc.normalize_page_config(cfg)
        cfg = pc.normalize_legacy_full_bleed(cfg)
        cfg = pc.normalize_legacy_section_filters(cfg)
        cfg = pc.scale_grid_vertical(cfg)
        return pc.normalize_page_rev(cfg)
    if kind == "record_layout":
        return rl.scale_grid_vertical_records(rl.normalize_record_layouts(cfg, name))
    if kind == "record_form":
        from backend.router_recordform import normalize_record_forms
        return rl.scale_grid_vertical_records(normalize_record_forms(cfg, name))
    return cfg


def files(root, tenant, ns):
    base = os.path.join(root, tenant, ns)
    for p in sorted(glob.glob(os.path.join(base, "page_configs", "*.json"))):
        yield "page", p
    for p in sorted(glob.glob(os.path.join(base, "record_layouts", "*.json"))):
        yield "record_layout", p
    for p in sorted(glob.glob(os.path.join(base, "record_forms", "*.json"))):
        yield "record_form", p
    sc = os.path.join(base, "sidebar_config.json")
    if os.path.isfile(sc):
        yield "sidebar_config", sc


def _generic(path):
    """$.views[0].sections[3].body... -> $.views[].sections[].body... (one row per shape)."""
    import re
    return re.sub(r"\[\d+\]", "[]", path)


def run(root, tenants, ns):
    gaps, legacy, lost, readonly, checked, broken = {}, {}, [], 0, 0, []
    stubs, allowed_seen = 0, set()
    for tenant in tenants:
        for kind, path in files(root, tenant, ns):
            try:
                stored = json.load(open(path, encoding="utf-8"))
            except ValueError as e:
                broken.append("%s: %s" % (path, e))
                continue
            if not isinstance(stored, dict):
                continue
            if kind == "page" and "views" not in stored and "view" in stored:
                # the tenant-creation stub page_configs/default.json ({slug, name, layout,
                # view}): no tab, no section, nothing a designer edits; not a page config
                stubs += 1
                continue
            try:
                stored = served(kind, stored, os.path.splitext(os.path.basename(path))[0])
            except Exception as e:   # silent-ok: reported as a finding, the scan goes on
                broken.append("%s: the read path's normaliser fails: %s" % (path, e))
                continue
            checked += 1
            label = "%s/%s" % (tenant, os.path.relpath(path, os.path.join(root, tenant, ns)))
            cut = classify(kind, stored)
            proj = b.project(kind, stored)
            if sorted(p for p, _k, _r in cut) != sorted(proj["removed"]):
                broken.append("%s: the classifier and project() disagree -- fix classify()" % label)
            for p, key, reason in cut:
                if reason == "readOnly":
                    readonly += 1
                elif _allowed(_generic(p)):
                    allowed_seen.add(next(suf for suf in LEFTOVER_ALLOW if _suffix_hit(_generic(p), suf)))
                elif reason == "legacy":
                    legacy.setdefault(_generic(p) + "  [" + kind + "]", []).append(label)
                elif reason == "closed":
                    gaps.setdefault(_generic(p) + "  [" + kind + "]", []).append(label)
            back = b.graft_internal(kind, copy.deepcopy(proj["config"]), stored)
            # the root _rev is the write layer's: the executor stamps the revision the
            # proposal was pinned to, graft never restores it (builder_schema._NEVER_GRAFT_ROOT)
            if {k: v for k, v in back.items() if k not in b._NEVER_GRAFT_ROOT} != \
                    {k: v for k, v in stored.items() if k not in b._NEVER_GRAFT_ROOT}:
                lost.append(label)
    return dict(gaps=gaps, legacy=legacy, lost=lost, readonly=readonly, checked=checked, broken=broken,
                stubs=stubs, allowed=sorted(allowed_seen))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="/srv/edablo-data")
    ap.add_argument("--tenant", action="append", help="default: northwind")
    ap.add_argument("--ns", action="append", help="default: draft")
    ap.add_argument("--report", help="write the findings as a markdown table here")
    a = ap.parse_args()
    tenants = a.tenant or ["northwind"]
    if tenants == ["all"]:
        tenants = sorted(t for t in os.listdir(a.root) if not t.startswith("_") and os.path.isdir(os.path.join(a.root, t)))
    nss = a.ns or ["draft"]
    if not any(os.path.isdir(os.path.join(a.root, t, n)) for t in tenants for n in nss):
        print("SKIP: no tenant data under %s (CI has none; run where the data is)" % a.root)
        return 0
    r = {}
    for n in nss:
        part = run(a.root, tenants, n)
        for k, v in part.items():
            if isinstance(v, dict):
                for kk, vv in v.items():
                    r.setdefault(k, {}).setdefault(kk, []).extend("%s:%s" % (n, x) for x in vv)
            elif k == "allowed":
                r.setdefault(k, []).extend(v)
            elif isinstance(v, list):
                r.setdefault(k, []).extend("%s:%s" % (n, x) for x in v)
            else:
                r[k] = r.get(k, 0) + v
    for k in ("gaps", "legacy"):
        r.setdefault(k, {})
    for k in ("lost", "broken"):
        r.setdefault(k, [])
    a.ns = ",".join(nss)
    fails = 0

    def report(name, items):
        nonlocal fails
        print(("PASS " if not items else "FAIL ") + name)
        if items:
            fails += 1
            for k in (sorted(items) if isinstance(items, dict) else items)[:60]:
                where = items[k] if isinstance(items, dict) else None
                print("      %s%s" % (k, ("  (%d: %s)" % (len(where), ", ".join(where[:3]))) if where else ""))

    print("checked %d stored configs (%s, %s); readOnly bookkeeping cut and grafted back: %d"
          % (r["checked"], ",".join(tenants), a.ns, r["readonly"]))
    report("no key a closed contract object does not describe (the pg_c146c5 class)", r["gaps"])
    report("no legacy leftover outside LEFTOVER_ALLOW", r["legacy"])
    print("      (skipped %d tenant-creation stubs; LEFTOVER_ALLOW entries met: %d of %d)"
          % (r.get("stubs", 0), len(set(r.get("allowed", []))), len(LEFTOVER_ALLOW)))
    report("read -> send back unchanged -> stored unchanged (graft_internal)", r["lost"])
    report("every file reads", r["broken"])
    if a.report:
        with open(a.report, "w", encoding="utf-8") as fh:
            fh.write("| reason | path (generic) [kind] | files |\n|---|---|---|\n")
            for reason, items in (("closed", r["gaps"]), ("legacy", r["legacy"])):
                for k in sorted(items):
                    fh.write("| %s | `%s` | %d (%s) |\n" % (reason, k, len(items[k]), ", ".join(items[k][:3])))
    if r["checked"] < 1:
        print("FAIL nothing checked")
        return 1
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
