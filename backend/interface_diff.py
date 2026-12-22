# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/interface_diff.py
# T2165 -- WHAT changed between two copies of a tenant's interface config.
#
# interface_versions.diff_draft_vs_live / _summarize_changes answer WHICH files
# differ ("Pages: A, B"). That is not enough to decide whether to publish: the
# designer cannot tell a moved widget from a rewritten filter. This module reads
# the two JSON documents of every changed file and names the change in the
# designer's own terms -- widgets, sections, tabs, navigation entries -- and, for
# the per-table files (record layout / form / card), which pages show that table,
# because those are the changes whose effect reaches beyond one page.
#
# Pure functions over two directory getters, so the SAME code describes
# draft-vs-live (the pre-publish card) and version-vs-previous-version (history).
# Read-only: nothing here writes, and nothing here decides what gets published --
# publish still promotes the whole draft (the maintainer, 2026-11-09: no selective publish).
#
# The description is a READING AID, not a contract: a change this module cannot
# name is reported as "Other settings changed", never dropped, and a file whose
# only difference is the save counter says so instead of inventing a change.

import json
import os

from .collation import sort_key as _label_key
from .pageconfig_schema import REV_KEY

_POS = ("x", "y", "w", "h")
_MAX_LINES = 14          # per item; the rest collapses into "+N more changes"
_MAX_NAMES = 3           # names listed in a "Moved or resized" line
_CHILD_KEYS = ("subs", "subsections", "children", "items")

# (subdir, kind) in display order: cross-page items first, pages last.
_TABLE_SUBDIRS = (("record_layouts", "layout"), ("record_forms", "form"),
                  ("record_miniatures", "card"))

# A change under one of these keys is named after the key wherever it sits in the
# path -- a renamed filter tab is a filter-tab change, not a "title" change.
_SCOPE_ASPECT = (
    ("userTabs", "filter tabs"), ("userTabsEnabled", "filter tabs"),
    ("defaultTabId", "filter tabs"),
    ("userDropdowns", "filter dropdowns"), ("userDropdownsEnabled", "filter dropdowns"),
    ("buttons", "buttons"), ("pdf", "print/PDF"),
)
# Otherwise the DEEPEST known key names the change (views > typeConfig > columns
# is a column change, not a "views" change).
_KEY_ASPECT = {
    "developerFilter": "filter", "userFilter": "filter", "filters": "filter",
    "filter": "filter", "conditions": "filter", "postFilter": "filter",
    "columns": "columns", "visibleFields": "columns",
    "sort": "sorting", "group": "grouping",
    "title": "title", "titleMode": "title", "label": "title", "name": "title",
    "description": "description", "descriptionMode": "description",
    "onClick": "click action",
    "visibleTo": "visibility", "ownerOnly": "visibility", "hideForOwner": "visibility", "hidden": "visibility",
    "roleAccess": "visibility", "permissions": "permissions",
    "viewAccess": "views", "views": "views",
    "tableId": "data source", "fieldId": "data source", "field": "data source",
    "databaseId": "data source",
    "print": "print/PDF",
    "bgColor": "appearance", "frameStyle": "appearance", "color": "appearance",
    "icon": "appearance", "textSize": "appearance", "align": "appearance",
    "size": "appearance",
}
_GROUP_WORD = {"tab": "page tab", "layout": "layout", "form": "form"}


def _s(v):
    return v.strip() if isinstance(v, str) else ""


def _read_bytes(path):
    try:
        with open(path, "rb") as f:
            return f.read()
    except OSError:
        return None


def _parse(raw):
    if raw is None:
        return None
    try:
        return json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None


def is_logo(fn):
    """The two logo files of a workspace (router_sidebar._logo_stem): published with the
    menu like its JSON, but they are pictures."""
    return os.path.splitext(fn)[0] in ("logo", "logo_dark")


def published_file(fn):
    """T2494: a file whose change is worth a Publish. The comparisons used to look at .json
    only, so a new logo alone read as "no unpublished changes" and could not be published."""
    return fn.endswith(".json") or is_logo(fn)


def _logo_lines(old_dir, new_dir):
    """What happened to the logos between two sidebar directories."""
    def logos(d):
        out = {}
        for fn in (sorted(os.listdir(d)) if os.path.isdir(d) else ()):
            if is_logo(fn):
                with open(os.path.join(d, fn), "rb") as f:
                    out[os.path.splitext(fn)[0]] = f.read()
        return out
    old, new, lines = logos(old_dir), logos(new_dir), []
    for stem, name in (("logo", "Logo"), ("logo_dark", "Dark logo")):
        if old.get(stem) != new.get(stem):
            lines.append(f"{name} " + ("added" if stem not in old else "removed" if stem not in new else "changed"))
    return lines


def _json_files(dir_path):
    """{filename: bytes} for the .json files of one flat directory ({} if absent)."""
    out = {}
    if not dir_path or not os.path.isdir(dir_path):
        return out
    for fn in sorted(os.listdir(dir_path)):
        if not fn.endswith(".json"):
            continue
        raw = _read_bytes(os.path.join(dir_path, fn))
        if raw is not None:
            out[fn] = raw
    return out


def _strip(doc):
    """The document without its save counter -- opening the Designer bumps it."""
    if isinstance(doc, dict):
        return {k: v for k, v in doc.items() if k != REV_KEY}
    return doc


def _diff_trails(a, b, trail, out):
    """Collect the key paths (tuples of dict keys) at which a and b differ."""
    if a == b:
        return
    if isinstance(a, dict) and isinstance(b, dict):
        for k in set(a) | set(b):
            _diff_trails(a.get(k), b.get(k), trail + (k,), out)
    elif isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        for x, y in zip(a, b):
            _diff_trails(x, y, trail, out)
    else:
        out.add(trail)


def _aspects(a, b, ignore=()):
    """Human names of what differs between two dicts, in a stable order."""
    trails = set()
    _diff_trails(a, b, (), trails)
    found = []
    for trail in sorted(trails, key=lambda t: tuple(str(k) for k in t)):
        if trail in ignore:
            continue
        name = next((asp for key, asp in _SCOPE_ASPECT if key in trail), None)
        if name is None:
            name = next((_KEY_ASPECT[k] for k in reversed(trail) if k in _KEY_ASPECT),
                        "settings")
        if name not in found:
            found.append(name)
    return found


def _widget_type(node):
    typ = _s(node.get("type")) or "widget"
    if typ == "data":
        views = node.get("views")
        first = views[0] if isinstance(views, list) and views and isinstance(views[0], dict) else {}
        cfg = node.get("config") if isinstance(node.get("config"), dict) else {}
        typ = _s(first.get("type")) or _s(cfg.get("_initViewType")) or "data"
    return typ


def _widget_label(node):
    cfg = node.get("config") if isinstance(node.get("config"), dict) else {}
    stat = cfg.get("stat") if isinstance(cfg.get("stat"), dict) else {}
    name = next((c for c in (_s(cfg.get("title")), _s(stat.get("title")), _s(cfg.get("label")),
                             _s(cfg.get("lastKnownTitle")), _s(node.get("title"))) if c), "")
    typ = _widget_type(node)
    return f'"{name}" ({typ})' if name else f"untitled {typ}"


def _index(doc):
    """Flatten one config document into its widgets, sections and containers.

    Two widget shapes exist: a page keeps a `layout` LIST of widgets that carry
    their own x/y/w/h; a record layout / form keeps a `widgets` MAP next to a
    `grid` list holding the positions. Both end up as
    {id: {node, pos, rest}} with `rest` = the widget minus its position."""
    widgets, sections, groups = {}, {}, {}

    def walk(node, key):
        if isinstance(node, list):
            for it in node:
                walk(it, key)
            return
        if not isinstance(node, dict):
            return
        nid = node.get("id")
        if key == "views" and nid and isinstance(node.get("sections"), list):
            groups[("tab", str(nid))] = {"name": _s(node.get("label")),
                                         "rest": {k: v for k, v in node.items() if k != "sections"}}
        elif key == "layouts" and node.get("layoutId"):
            groups[("layout", str(node["layoutId"]))] = {
                "name": _s(node.get("name")),
                "rest": {k: v for k, v in node.items() if k != "sections"}}
        elif key == "forms" and node.get("formId"):
            groups[("form", str(node["formId"]))] = {
                "name": _s(node.get("name")),
                "rest": {k: v for k, v in node.items() if k != "sections"}}
        elif key == "sections" and nid and isinstance(node.get("body"), dict):
            hdr = node.get("header") if isinstance(node.get("header"), dict) else {}
            sections[str(nid)] = {"title": _s(hdr.get("title")),
                                  "rest": {k: v for k, v in node.items() if k != "body"}}
        elif key == "layout" and nid and "type" in node:
            widgets[str(nid)] = {"node": node,
                                 "pos": tuple(node.get(k) for k in _POS),
                                 "rest": {k: v for k, v in node.items() if k not in _POS}}
        grid, ws = node.get("grid"), node.get("widgets")
        if isinstance(grid, list) and isinstance(ws, dict):
            pos = {str(g.get("i")): tuple(g.get(k) for k in _POS)
                   for g in grid if isinstance(g, dict)}
            for wid, w in ws.items():
                if isinstance(w, dict):
                    widgets[str(wid)] = {"node": w, "pos": pos.get(str(wid)), "rest": w}
        for k, v in node.items():
            walk(v, k)

    walk(doc, "")
    return widgets, sections, groups


def _cap(lines):
    if len(lines) <= _MAX_LINES:
        return lines
    return lines[:_MAX_LINES] + [f"+{len(lines) - _MAX_LINES} more changes"]


def _sec_name(title):
    return f'"{title}"' if title else "an untitled section"


def describe_doc(old, new):
    """Lines describing how one page / record layout / form / card document
    changed. Both arguments are parsed JSON (dict expected)."""
    old, new = _strip(old), _strip(new)
    if old == new:
        return ["Saved again, no content change"]
    if not isinstance(old, dict) or not isinstance(new, dict):
        return ["Other settings changed"]

    ow, osec, ogrp = _index(old)
    nw, nsec, ngrp = _index(new)
    lines = []

    for key in sorted(set(ogrp) | set(ngrp)):
        word = _GROUP_WORD[key[0]]
        o, n = ogrp.get(key), ngrp.get(key)
        if o is None:
            lines.append(f'Added {word}: "{n["name"] or key[1]}"')
        elif n is None:
            lines.append(f'Removed {word}: "{o["name"] or key[1]}"')
        else:
            if o["name"] != n["name"]:
                lines.append(f'Renamed {word}: "{o["name"]}" to "{n["name"]}"')
            asp = [a for a in _aspects(o["rest"], n["rest"], ignore={("label",), ("name",)})]
            if asp:
                lines.append(f'Changed {word} "{n["name"] or key[1]}": {", ".join(asp)}')

    for sid in sorted(set(osec) | set(nsec)):
        o, n = osec.get(sid), nsec.get(sid)
        if o is None:
            lines.append(f"Added section: {_sec_name(n['title'])}")
        elif n is None:
            lines.append(f"Removed section: {_sec_name(o['title'])}")
        else:
            if o["title"] != n["title"]:
                lines.append(f"Renamed section: {_sec_name(o['title'])} to {_sec_name(n['title'])}")
            asp = _aspects(o["rest"], n["rest"], ignore={("header", "title")})
            if asp:
                lines.append(f"Changed section {_sec_name(n['title'])}: {', '.join(asp)}")

    moved = []
    for wid in sorted(set(ow) | set(nw)):
        o, n = ow.get(wid), nw.get(wid)
        if o is None:
            lines.append(f"Added widget: {_widget_label(n['node'])}")
        elif n is None:
            lines.append(f"Removed widget: {_widget_label(o['node'])}")
        else:
            asp = _aspects(o["rest"], n["rest"])
            repositioned = (o["pos"] != n["pos"])
            if asp:
                if repositioned:
                    asp.append("position")
                lines.append(f"Changed widget {_widget_label(n['node'])}: {', '.join(asp)}")
            elif repositioned:
                moved.append(_widget_label(n["node"]))
    if moved:
        if len(moved) <= _MAX_NAMES:
            lines.append("Moved or resized: " + ", ".join(moved))
        else:
            lines.append(f"Moved or resized: {len(moved)} widgets")

    # Top-level keys that are not containers of the things named above.
    other = sorted(str(k) for k in (set(old) | set(new))
                   if k not in ("views", "layouts", "forms", "layout") and old.get(k) != new.get(k))
    if other:
        lines.append("Other settings changed: " + ", ".join(other))
    if not lines:
        lines.append("Other settings changed")
    return _cap(lines)


def _nav_nodes(doc):
    """{id: {label, parent, is_section, has_kids, rest}} plus {parent: [child ids]}."""
    nodes, order = {}, {}

    def walk(lst, parent):
        for n in lst or ():
            if not isinstance(n, dict) or not n.get("id"):
                continue
            nid = str(n["id"])
            kids = next((n[k] for k in _CHILD_KEYS if isinstance(n.get(k), list)), None)
            nodes[nid] = {"label": _s(n.get("label")) or nid, "parent": parent,
                          "is_section": parent is None, "has_kids": bool(kids),
                          "rest": {k: v for k, v in n.items()
                                   if k not in _CHILD_KEYS and k != "label"}}
            order.setdefault(parent, []).append(nid)
            if kids:
                walk(kids, nid)

    walk(doc.get("sections") if isinstance(doc, dict) else None, None)
    return nodes, order


def describe_nav(old, new):
    """Lines describing how the sidebar full_config changed."""
    old, new = _strip(old), _strip(new)
    if old == new:
        return ["Saved again, no content change"]
    if not isinstance(old, dict) or not isinstance(new, dict):
        return ["Navigation settings changed"]
    on, oorder = _nav_nodes(old)
    nn, norder = _nav_nodes(new)
    lines = []

    def word(n):
        return "section" if n["is_section"] else ("subsection" if n["has_kids"] else "entry")

    for nid in sorted(set(on) | set(nn)):
        o, n = on.get(nid), nn.get(nid)
        if o is None:
            lines.append(f'Added {word(n)}: "{n["label"]}"')
        elif n is None:
            lines.append(f'Removed {word(o)}: "{o["label"]}"')
        else:
            if o["label"] != n["label"]:
                lines.append(f'Renamed {word(n)}: "{o["label"]}" to "{n["label"]}"')
            if o["parent"] != n["parent"]:
                dest = nn.get(n["parent"], {}).get("label") if n["parent"] else None
                lines.append(f'Moved {word(n)}: "{n["label"]}"' + (f' to "{dest}"' if dest else " to the top level"))
            asp = _aspects(o["rest"], n["rest"])
            if asp:
                lines.append(f'Changed {word(n)} "{n["label"]}": {", ".join(asp)}')

    # Same children, different order, under any parent that exists on both sides.
    for parent in set(oorder) & set(norder):
        common_old = [i for i in oorder[parent] if i in nn and nn[i]["parent"] == parent]
        common_new = [i for i in norder[parent] if i in on and on[i]["parent"] == parent]
        if common_old != common_new:
            lines.append("Reordered entries")
            break

    other = sorted(str(k) for k in (set(old) | set(new))
                   if k != "sections" and old.get(k) != new.get(k))
    if other:
        lines.append("Appearance or role settings changed: " + ", ".join(other))
    if not lines:
        lines.append("Navigation settings changed")
    return _cap(lines)


def _tables_of(doc, out):
    """Every table id a page document reads (widget sources and section filters)."""
    if isinstance(doc, list):
        for it in doc:
            _tables_of(it, out)
    elif isinstance(doc, dict):
        for k, v in doc.items():
            if k in ("tableId", "filterTableId") and isinstance(v, (str, int)) and str(v).strip():
                out.add(str(v).strip())
            else:
                _tables_of(v, out)


def _pages_by_table(page_files, label_of, locale):
    """{table id: sorted page labels} over the NEWER side's page configs."""
    by_table = {}
    for fn, raw in page_files.items():
        doc = _parse(raw)
        if doc is None:
            continue
        tables = set()
        _tables_of(doc, tables)
        label = label_of(fn[:-5])
        for t in tables:
            by_table.setdefault(t, set()).add(label)
    return {t: sorted(v, key=lambda s: _label_key(s, locale)) for t, v in by_table.items()}


def describe_changes(old_dir_for, new_dir_for, label_of, locale=None):
    """The item list for one old -> new comparison.

    `old_dir_for(subdir)` / `new_dir_for(subdir)` return the directory holding that
    NAMESPACED_SUBDIR on each side (a missing directory reads as empty);
    `label_of(page_id)` names a page; `locale` is the reader's collation locale
    (page names are sorted the way the reader's alphabet runs). Returns,
    cross-page items first:

        [{kind: layout|form|card|nav|page, id, label, status: added|removed|changed,
          lines: [str], used_on: [page label]}]

    `label` is set for pages only -- layouts / forms / cards are keyed by table
    id and the caller names them (interface_versions.table_names_for)."""
    items = []
    old_pages = _json_files(old_dir_for("page_configs"))
    new_pages = _json_files(new_dir_for("page_configs"))
    used = None   # built on first need: only a per-table change asks for it

    for sub, kind in _TABLE_SUBDIRS:
        old_f, new_f = _json_files(old_dir_for(sub)), _json_files(new_dir_for(sub))
        for fn in sorted(set(old_f) | set(new_f)):
            if old_f.get(fn) == new_f.get(fn):
                continue
            stem = fn[:-5]
            if used is None:
                used = _pages_by_table(new_pages, label_of, locale)
            if fn not in old_f:
                status, lines = "added", []
            elif fn not in new_f:
                status, lines = "removed", []
            else:
                status, lines = "changed", describe_doc(_parse(old_f[fn]), _parse(new_f[fn]))
            items.append({"kind": kind, "id": stem, "label": None, "status": status,
                          "lines": lines, "used_on": used.get(stem, [])})

    old_s, new_s = _json_files(old_dir_for("sidebar_config")), _json_files(new_dir_for("sidebar_config"))
    nav_lines = []
    for fn in sorted(set(old_s) | set(new_s)):
        if old_s.get(fn) == new_s.get(fn):
            continue
        if fn == "full_config.json":
            nav_lines = describe_nav(_parse(old_s.get(fn)) or {}, _parse(new_s.get(fn)) or {}) + nav_lines
        else:
            nav_lines.append(f"{fn[:-5]} changed")
    nav_lines += _logo_lines(old_dir_for("sidebar_config"), new_dir_for("sidebar_config"))
    if nav_lines:
        items.append({"kind": "nav", "id": "sidebar", "label": None, "status": "changed",
                      "lines": _cap(nav_lines), "used_on": []})

    pages = []
    for fn in set(old_pages) | set(new_pages):
        if old_pages.get(fn) == new_pages.get(fn):
            continue
        stem = fn[:-5]
        if fn not in old_pages:
            doc = _parse(new_pages[fn])
            n = len(_index(doc)[0]) if isinstance(doc, dict) else 0
            status, lines = "added", [f"New page with {n} widget{'' if n == 1 else 's'}"]
        elif fn not in new_pages:
            status, lines = "removed", []
        else:
            status, lines = "changed", describe_doc(_parse(old_pages[fn]), _parse(new_pages[fn]))
        pages.append({"kind": "page", "id": stem, "label": label_of(stem), "status": status,
                      "lines": lines, "used_on": []})
    pages.sort(key=lambda p: (_label_key(p["label"], locale), p["id"]))
    return items + pages


# ── T2179: widgets that would go live without a data source ──────────────────
# A widget is born without a table and renders "Select a data source" until the
# designer picks one -- and publish used to carry it to users in that state. The
# dialog now WARNS (the maintainer's direction: a warning, not a block). These types
# render without any table, so they are never listed.
_NO_SOURCE_TYPES = frozenset({"text", "image", "section_header", "calculator", "activity"})


def sourceless_widgets(page_dir, label_of, locale=None):
    """[{id, label, widgets: [widget label]}] over every page config in
    `page_dir`: the widgets that read a table and have none set. Pages in
    reading order; [] when everything has a source."""
    out = []
    for fn, raw in _json_files(page_dir).items():
        doc = _parse(raw)
        if not isinstance(doc, dict):
            continue
        names = []
        for w in _index(doc)[0].values():
            node = w["node"]
            if _s(node.get("type")) in _NO_SOURCE_TYPES:
                continue
            tables = set()
            _tables_of(node, tables)
            if not tables:
                names.append(_widget_label(node))
        if names:
            stem = fn[:-5]
            out.append({"id": stem, "label": label_of(stem),
                        "widgets": sorted(names, key=lambda n: _label_key(n, locale))})
    out.sort(key=lambda p: (_label_key(p["label"], locale), p["id"]))
    return out
