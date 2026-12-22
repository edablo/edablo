# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/recordlayout_ids.py
# T2263: section ids and widget keys of one table's record layouts / forms are
# unique across the whole collection. Split out of recordlayout_schema.py (size
# cap); pure, reads nothing from that module.

# ---- T2263: section ids and widget keys are unique across the WHOLE collection ----
# Two layouts (or forms) of one table used to be able to share a section id or a
# widget key -- a copy made before T936 carried every inner id verbatim. Every
# server lookup that resolves loosely by id (record_layout_widgets for link filters
# and action buttons, the AI Builder's record_layout.section.save) then either
# answered for the twin or refused the op ("section occurs 2 times"). The panel's
# Duplicate mints fresh ids since T936; this is the server half: a write may not
# INTRODUCE a twin, and remint_duplicate_inner_ids repairs what is already stored.

# One composer zone of an item: (label, widgets-dict holder, widgets key, grid key).
def _inner_zones(item):
    if not isinstance(item, dict):
        return
    if isinstance(item.get("headerWidgets"), dict) or isinstance(item.get("headerGrid"), list):
        yield "header", item, "headerWidgets", "headerGrid"
    if isinstance(item.get("sections"), list):
        for si, sec in enumerate(item["sections"]):
            body = sec.get("body") if isinstance(sec, dict) else None
            if isinstance(body, dict):
                sid = sec.get("id") if isinstance(sec.get("id"), str) else f"sections[{si}]"
                yield sid, body, "widgets", "grid"
    elif isinstance(item.get("widgets"), dict) or isinstance(item.get("grid"), list):
        yield "body", item, "widgets", "grid"


def _item_label(item, idx, id_key):
    if not isinstance(item, dict):
        return f"[{idx}]"
    return str(item.get("name") or item.get(id_key) or f"[{idx}]")


def duplicate_inner_ids(cfg, coll_key, id_key):
    """({section_id: [where, ...]}, {widget_key: [where, ...]}) for every id that
    occurs more than once in the collection -- across items, and inside one item
    (a widget key in the header AND a section, or in two sections). `where` names
    the item (and, for a widget, its zone) so a message can say which ones."""
    secs, wids = {}, {}
    items = cfg.get(coll_key) if isinstance(cfg, dict) else None
    for li, it in enumerate(items if isinstance(items, list) else []):
        if not isinstance(it, dict):
            continue
        label = _item_label(it, li, id_key)
        for sec in (it.get("sections") if isinstance(it.get("sections"), list) else []):
            sid = sec.get("id") if isinstance(sec, dict) else None
            if isinstance(sid, str) and sid:
                secs.setdefault(sid, []).append(label)
        for zone, holder, wkey, _gkey in _inner_zones(it):
            for k in (holder.get(wkey) or {}):
                wids.setdefault(k, []).append(f"{label} / {zone}")
    return ({k: v for k, v in secs.items() if len(v) > 1},
            {k: v for k, v in wids.items() if len(v) > 1})


def new_duplicate_inner_id_errors(cfg, coll_key, id_key, stored=None, cap=12):
    """Error sentences for every section id / widget key that `cfg` shares between
    two places and `stored` did NOT already share. What is already on disk is not
    this caller's doing -- refusing over it would lock every designer of that table
    out (the same rule malformed_widget_buckets and T2164 follow); the stored twins
    are repaired by backend/scripts/fix_duplicate_record_ids.py instead."""
    dsec, dwid = duplicate_inner_ids(cfg, coll_key, id_key)
    if stored:
        osec, owid = duplicate_inner_ids(stored, coll_key, id_key)
        dsec = {k: v for k, v in dsec.items() if k not in osec}
        dwid = {k: v for k, v in dwid.items() if k not in owid}
    errs = []
    for kind, dups in (("section id", dsec), ("widget id", dwid)):
        for k, where in list(dups.items())[:cap]:
            errs.append(f"{coll_key}: {kind} '{k}' is used {len(where)} times ({'; '.join(where)}) "
                        f"-- every section and widget needs its own id; give the copy a new one")
        if len(dups) > cap:
            errs.append(f"{coll_key}: ... and {len(dups) - cap} more duplicated {kind}s")
    return errs


def _derived_id(prefix, item_id, old, used):
    """A new id DERIVED from (item, old id), not random: the same twin gets the
    same new id in draft and in live, and a second run is a no-op -- so a published
    section keeps one id in both namespaces (section_rules keys one map by it)."""
    import hashlib
    n = 0
    while True:
        h = hashlib.sha1(f"T2263:{item_id}:{old}:{n}".encode("utf-8")).hexdigest()[:8]
        new = prefix + h
        if new not in used:
            used.add(new)
            return new
        n += 1


def remint_duplicate_inner_ids(cfg, coll_key, id_key):
    """In place. The FIRST occurrence of an id (collection order, header before
    sections) keeps it -- every first-match lookup already resolves to it, so that
    item behaves exactly as before; each LATER occurrence gets a new `sec_` / `w_`
    id derived from (item id, old id) -- see _derived_id -- and the grid entries of
    the same zone follow their widget key. Nothing else
    is touched: config, buttons (buttonId may be named by an automation), views and
    geometry stay as they are. Returns [(item, kind, old, new)]."""
    changes = []
    items = cfg.get(coll_key) if isinstance(cfg, dict) else None
    if not isinstance(items, list):
        return changes
    used = set()
    for it in items:
        if not isinstance(it, dict):
            continue
        for sec in (it.get("sections") if isinstance(it.get("sections"), list) else []):
            if isinstance(sec, dict) and isinstance(sec.get("id"), str):
                used.add(sec["id"])
        for _z, holder, wkey, gkey in _inner_zones(it):
            used.update((holder.get(wkey) or {}).keys())
            for g in (holder.get(gkey) or []):
                if isinstance(g, dict) and g.get("i") is not None:
                    used.add(str(g["i"]))
    seen_sec, seen_wid = set(), set()
    for li, it in enumerate(items):
        if not isinstance(it, dict):
            continue
        label = _item_label(it, li, id_key)
        for sec in (it.get("sections") if isinstance(it.get("sections"), list) else []):
            if not isinstance(sec, dict) or not isinstance(sec.get("id"), str) or not sec["id"]:
                continue
            if sec["id"] in seen_sec:
                new = _derived_id("sec_", it.get(id_key) or label, sec["id"], used)
                changes.append((label, "section", sec["id"], new))
                sec["id"] = new
            seen_sec.add(sec["id"])
        for _z, holder, wkey, gkey in _inner_zones(it):
            widgets = holder.get(wkey)
            if not isinstance(widgets, dict):
                continue
            remap = {}
            for k in widgets:
                if k in seen_wid:
                    remap[k] = _derived_id("w_", f"{it.get(id_key) or label}/{_z}", k, used)
                    changes.append((label, "widget", k, remap[k]))
                seen_wid.add(remap.get(k, k))
            if not remap:
                continue
            holder[wkey] = {remap.get(k, k): v for k, v in widgets.items()}
            grid = holder.get(gkey)
            if isinstance(grid, list):
                for g in grid:
                    if isinstance(g, dict) and g.get("i") in remap:
                        g["i"] = remap[g["i"]]
    return changes
