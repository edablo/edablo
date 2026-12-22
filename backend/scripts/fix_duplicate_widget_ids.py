#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2094: repair a page config whose widget id occurs more than once.

    python3 backend/scripts/fix_duplicate_widget_ids.py <page.json> [...]        # dry run: report only
    python3 backend/scripts/fix_duplicate_widget_ids.py <page.json> --apply       # write, with a .history snapshot
    python3 backend/scripts/fix_duplicate_widget_ids.py <page.json> --apply --rename 'old=new'

The FIRST occurrence keeps its id -- every server-side lookup already resolves
to it (permissions_common._find_widget is first-match), so the page keeps
behaving exactly as it did; every LATER copy gets a fresh `w_` id, and its
internal table-view ids (widget.views[].viewId, viewAccess.defaultViewId,
config.defaultViewId) are re-minted with it, because the copies shared those
too. Nothing else in a widget is touched: config, filters, columns, position
stay byte for byte.

`--rename old=new` additionally rewrites that substring inside widget
views[].name (the table-view titles) -- for the "Zlecenia pordukcyjne" typo the
ticket bundles with the repair. It is a plain substring replace on view NAMES
only, nothing else in the file.

Writes go through the same atomic writer as the designer and leave the same
rotational snapshot (`.history/<pageId>/<epoch_ms>.json`) the POST path leaves,
so the pre-fix file is one `cp` away. Dry run is the default; `--apply` is the
only thing that writes. Draft files only -- publishing to live stays a human
decision (northwind: the maintainer's explicit request).
"""
import json
import os
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from backend import pageconfig_schema as S  # noqa: E402
from backend.atomic_json import write_json_atomic  # noqa: E402


def _new_widget_id():
    # same alphabet/shape as the editor's genId (usePageEditor.js): 'w_' + base36
    import random
    import string
    alphabet = string.digits + string.ascii_lowercase
    stamp = ""
    n = int(time.time() * 1000)
    while n:
        n, r = divmod(n, 36)
        stamp = alphabet[r] + stamp
    return "w_" + stamp + "".join(random.choice(alphabet) for _ in range(3))


def _remint_internal_views(w):
    """Give the widget's own table views fresh ids; return {old: new}."""
    mapping = {}
    for v in w.get("views") or []:
        if isinstance(v, dict) and isinstance(v.get("viewId"), str) and v["viewId"]:
            new = S._new_view_id()
            mapping[v["viewId"]] = new
            v["viewId"] = new
    va = w.get("viewAccess")
    if isinstance(va, dict) and va.get("defaultViewId") in mapping:
        va["defaultViewId"] = mapping[va["defaultViewId"]]
    cfg = w.get("config")
    if isinstance(cfg, dict) and cfg.get("defaultViewId") in mapping:
        cfg["defaultViewId"] = mapping[cfg["defaultViewId"]]
    return mapping


def remint_duplicates(cfg):
    """In place. Returns (cfg, changes) where changes = [(view_label, old_id, new_id)].
    Walks widgets in page order, so the first copy of an id is always the keeper."""
    seen = set()
    changes = []
    used = set(S.widget_id_sites(cfg))

    def _visit(w, label):
        wid = w.get("id")
        if not isinstance(wid, str) or not wid:
            return
        if wid not in seen:
            seen.add(wid)
            return
        new = _new_widget_id()
        while new in used:
            new = _new_widget_id()
        used.add(new)
        w["id"] = new
        _remint_internal_views(w)
        changes.append((label, wid, new))

    views = cfg.get("views") if isinstance(cfg, dict) else None
    for vi, view in enumerate(views or []):
        if not isinstance(view, dict):
            continue
        label = str(view.get("label") or view.get("id") or "views[%d]" % vi)
        if S.is_v3(cfg):
            for sec in view.get("sections") or []:
                body = sec.get("body") if isinstance(sec, dict) else None
                if not isinstance(body, dict):
                    continue
                if body.get("kind") == "full_bleed":
                    if isinstance(body.get("widget"), dict):
                        _visit(body["widget"], label)
                else:
                    for w in body.get("layout") or []:
                        if isinstance(w, dict):
                            _visit(w, label)
        else:
            for w in view.get("layout") or []:
                if isinstance(w, dict):
                    _visit(w, label)
    if not S.is_v3(cfg):
        for key in ("widgets", "items"):
            for w in cfg.get(key) or []:
                if isinstance(w, dict):
                    _visit(w, "?")
    return cfg, changes


def rename_in_view_names(cfg, old, new):
    """Substring replace inside widget views[].name only. Returns (cfg, count)."""
    n = 0
    for w in S.iter_widgets(cfg):
        for v in w.get("views") or []:
            name = v.get("name") if isinstance(v, dict) else None
            if isinstance(name, str) and old in name:
                v["name"] = name.replace(old, new)
                n += 1
    return cfg, n


def _snapshot(path, page_id):
    hist_dir = os.path.join(os.path.dirname(path), ".history", page_id)
    os.makedirs(hist_dir, exist_ok=True)
    snap = os.path.join(hist_dir, "%d.json" % int(time.time() * 1000))
    shutil.copy2(path, snap)
    return snap


def main(argv):
    apply = "--apply" in argv
    renames = []
    paths = []
    it = iter(argv)
    for a in it:
        if a == "--apply":
            continue
        if a == "--rename":
            spec = next(it, "")
            if "=" not in spec:
                print("--rename needs old=new", file=sys.stderr)
                return 2
            renames.append(tuple(spec.split("=", 1)))
            continue
        paths.append(a)
    if not paths:
        print(__doc__)
        return 2
    rc = 0
    for path in paths:
        with open(path, encoding="utf-8") as fh:
            cfg = json.load(fh)
        page_id = str(cfg.get("pageId") or os.path.splitext(os.path.basename(path))[0])
        before = S.duplicate_widget_ids(cfg)
        cfg, changes = remint_duplicates(cfg)
        renamed = 0
        for old, new in renames:
            cfg, k = rename_in_view_names(cfg, old, new)
            renamed += k
        print("%s: %d duplicate id(s) before -> %d copies re-minted, %d view name(s) renamed%s"
              % (path, len(before), len(changes), renamed, "" if apply else "  [dry run]"))
        for label, old, new in changes:
            print("   %-28s %s -> %s" % (label, old, new))
        errs = S.validate_page_config(cfg)
        if errs:
            print("   REFUSING: repaired config still fails validation:", errs, file=sys.stderr)
            rc = 1
            continue
        if not apply or (not changes and not renamed):
            continue
        snap = _snapshot(path, page_id)
        write_json_atomic(path, cfg, ensure_ascii=False, indent=2)
        print("   written; pre-fix snapshot:", snap)
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
