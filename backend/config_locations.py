# SPDX-License-Identifier: AGPL-3.0-or-later
"""Human-readable PLACE names for a field reference inside one panel config.

T1281 carved this family out of dependencies.py -- not to move lines, but
because the size gate refused the module and this is its one real seam: five
functions that answer exactly one question ("where, in words, does this
reference live?"), used from exactly two call sites in the index builder, and
sharing two private helpers with nothing else in the tree.

`_collect_all` stays in dependencies (ten callers there) and is imported lazily
inside the two collectors -- the same idiom health_scan uses for `_get_index`,
and the reason there is no import cycle: dependencies imports THIS module at
module level, this one reaches back only when called.
"""

from .observability.swallow import swallow


def _first_view(container):
    """First view dict of a widget-ish container, or {} -- the two widget
    shapes both keep their captions under "views", just at different depths."""
    views = container.get("views") if isinstance(container, dict) else None
    if isinstance(views, list) and views and isinstance(views[0], dict):
        return views[0]
    return {}


def _widget_table_name(w, table_names):
    """T946: source table name of a widget, or "" -- the id sits in one of three
    places depending on the widget shape (empirics 2026-08-07, northwind: 24
    shared.tableId, 44 config.tableId, 31 config.envelope.shared.tableId). Ids
    are stored as strings here, hence _int_or_none before the lookup."""
    from .dependencies import _int_or_none      # lazy: see the module docstring
    if not table_names:
        return ""
    cfg = w.get("config")
    cfg = cfg if isinstance(cfg, dict) else {}
    env = cfg.get("envelope")
    env = env if isinstance(env, dict) else {}
    esh = env.get("shared")
    sh = w.get("shared")
    for src in (sh, cfg, esh if isinstance(esh, dict) else {}):
        if not isinstance(src, dict):
            continue
        tid = _int_or_none(src.get("tableId"))
        if tid is not None and table_names.get(tid):
            return table_names[tid]
    return ""


def _widget_label(w, table_names=None):
    """T946: ONE widget-title resolver for every surface a widget lives on.
    T259 grew this inside _layout_locations; pages would have grown a second
    copy and the two would have drifted, so it moved out here instead of being
    duplicated. Precedence: explicit config.title -> the envelope's first view
    caption (record layouts) -> the widget's own first view caption or name
    ("Grid", pages) -> "<type> widget".
    The last two rungs are GENERIC -- a panel is full of widgets called "Grid"
    or "data widget", and on a one-widget page that name adds nothing next to
    the page itself. So a generic label gets qualified with the widget's source
    table when table_names is supplied: "Grid (Kontrahenci)". Titles someone
    actually typed are never touched -- they already say more than a table name
    would."""
    cfg = w.get("config")
    cfg = cfg if isinstance(cfg, dict) else {}
    t = cfg.get("title")
    if isinstance(t, str) and t.strip():
        return t.strip()
    generic = ""
    for v0 in (_first_view(cfg.get("envelope")), _first_view(w)):
        tc = v0.get("typeConfig")
        t = tc.get("title") if isinstance(tc, dict) else None
        if isinstance(t, str) and t.strip():
            return t.strip()
        nm = v0.get("name")
        if not generic and isinstance(nm, str) and nm.strip():
            generic = nm.strip()
    if not generic:
        typ = w.get("type")
        generic = f"{typ} widget" if isinstance(typ, str) and typ else "widget"
    tname = _widget_table_name(w, table_names)
    return f"{generic} ({tname})" if tname and tname != generic else generic


def _layout_locations(item, table_names=None):
    """T259 S1: field_key -> set of human location strings inside ONE record
    layout ("<section title> › <widget title>"). Schema-aware on purpose: a
    section's label lives in header.title -- a SIBLING of the body that holds
    the widgets -- so a generic ancestor-label walk can never see it (it picks
    up view captions instead; empirics 2026-07-28, table 859). Widget labels
    come from the shared _widget_label -- T946 lifted it out of here so pages
    and layouts cannot drift apart. Untitled sections fall back to their 1-based
    position; headerWidgets get the pseudo-section "Header". Duplicate parts
    collapse (a widget titled exactly like its section reads once). Fail-safe
    {} on any structural surprise -- locations are additive info, never worth
    failing the index build."""
    locs = {}
    # T1281: this walk knows both halves at once -- the kinds for THIS widget and
    # WHERE this widget is -- and used to discard the pairing, leaving two flat
    # sets per (field, item). A reader could then name a place and a kind that
    # came from a different widget entirely.
    kind_locs = {}          # fk -> {(loc, kind)}

    def _scan(sec_label, widgets, sec_id=None):
        if not isinstance(widgets, dict):
            return
        for w in widgets.values():
            if not isinstance(w, dict):
                continue
            from .dependencies import _collect_all
            fields, tables = {}, {}
            _collect_all(w, [], fields, tables)
            if not fields:
                continue
            loc = " › ".join(dict.fromkeys(
                p for p in (sec_label, _widget_label(w, table_names)) if p))
            for fk, kinds in fields.items():
                locs.setdefault(fk, set()).add(loc)
                for k in kinds:
                    # T1284: the SECTION id rides along, because landing in front
                    # of a collapsed section is half a navigation (the maintainer). The
                    # open-at-section deep link already exists (T248); it only
                    # ever lacked someone to tell it which section.
                    kind_locs.setdefault(fk, set()).add((loc, k, sec_id, None))

    try:
        for i, sec in enumerate(item.get("sections") or []):
            if not isinstance(sec, dict):
                continue
            hdr = sec.get("header")
            title = hdr.get("title") if isinstance(hdr, dict) else None
            title = title.strip() if isinstance(title, str) else ""
            body = sec.get("body")
            _scan(title or f"Section {i + 1}",
                  body.get("widgets") if isinstance(body, dict) else None,
                  sec.get("id"))
        _scan("Header", item.get("headerWidgets"))
    except Exception:
        swallow('dependencies._layout_locations')
        return {}, {}
    return locs, kind_locs


def _page_locations(cfg, table_names=None):
    """T946: field_key -> set of human location strings inside ONE page config
    ("<view> › <section> › <widget>"). A SIBLING of _layout_locations, not a
    generalisation of it -- a page is views[] -> sections[] -> body, and the
    body keeps its widgets under TWO different keys: "layout" (a LIST, body kind
    "composer") and "widget" (a single dict, kind "full_bleed"). Empirics
    2026-08-07 over northwind: 68 composer vs 40 full_bleed sections, so a
    layout-only walk would silently miss better than a third of the panel.
    Noise control: the view part is dropped on single-view pages and the section
    part on a lone untitled section, because "View 1 › Section 1 › Grid" says
    less than "Grid" (52 of 70 page views are the default "View 1"; 86 of 108
    sections carry no header title). Untitled sections otherwise fall back to
    their 1-based position. Duplicate parts collapse. Fail-safe {} on any
    structural surprise -- locations are additive info, never worth failing the
    index build."""
    locs = {}
    kind_locs = {}          # T1281: (loc, kind) pairs -- see _layout_locations
    if not isinstance(cfg, dict):
        return {}, {}
    try:
        views = [v for v in (cfg.get("views") or []) if isinstance(v, dict)]
        multi_view = len(views) > 1
        for vi, view in enumerate(views):
            vlabel = view.get("label")
            vlabel = vlabel.strip() if isinstance(vlabel, str) else ""
            vpart = (vlabel or f"View {vi + 1}") if multi_view else ""
            sections = [s for s in (view.get("sections") or []) if isinstance(s, dict)]
            for si, sec in enumerate(sections):
                hdr = sec.get("header")
                title = hdr.get("title") if isinstance(hdr, dict) else None
                title = title.strip() if isinstance(title, str) else ""
                spart = title or ("" if len(sections) == 1 else f"Section {si + 1}")
                body = sec.get("body")
                body = body if isinstance(body, dict) else {}
                widgets = body.get("layout")
                widgets = list(widgets) if isinstance(widgets, list) else []
                lone = body.get("widget")            # full_bleed: one widget, no list
                if isinstance(lone, dict):
                    widgets.append(lone)
                for w in widgets:
                    if not isinstance(w, dict):
                        continue
                    from .dependencies import _collect_all
                    fields, tables = {}, {}
                    _collect_all(w, [], fields, tables)
                    if not fields:
                        continue
                    loc = " › ".join(dict.fromkeys(
                        p for p in (vpart, spart, _widget_label(w, table_names)) if p))
                    for fk, kinds in fields.items():
                        locs.setdefault(fk, set()).add(loc)
                        for k in kinds:
                            kind_locs.setdefault(fk, set()).add(
                                (loc, k, sec.get("id"), view.get("id")))
    except Exception:
        swallow('dependencies._page_locations')
        return {}, {}
    return locs, kind_locs
