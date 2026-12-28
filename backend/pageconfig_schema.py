# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/pageconfig_schema.py
# Pure, dependency-free schema helpers for page-config widgets.
#
# Multi-View epic, slice 1 (additive v2 envelope). Canonical multi-view shape
# (schema v2) is described in DESIGN_multi_view.md SS1. In slice 1 the
# normalizer is ADDITIVE and NON-BREAKING:
#   - it adds the v2 envelope (_v, shared, views, viewAccess) to data widgets,
#   - it KEEPS widget["type"] == "table" and the legacy flat widget["config"]
#     intact, so the current frontend renders/edits unchanged.
# The type:"table" -> type:"data" flip and the removal of the legacy flat
# config are deferred to slice 2 (ViewRouter) / slice 3 (WCP retarget), where
# the frontend learns to read the envelope.
#
# Reused by router_pageconfig.py (normalize on read, validate on write) and by
# the one-time backfill scripts/migrate_configs_v2.py. Idempotent via _v.
# No FastAPI / no relative imports -> importable standalone.

import logging
import re
import secrets

_log = logging.getLogger("edablo.pageconfig")

SCHEMA_VERSION = 2

# --- T44 sections (page-config envelope v3) -------------------------------
# Orthogonal to SCHEMA_VERSION (the per-widget multi-view envelope). A page
# config with top-level _v == PAGE_SCHEMA_VERSION uses the *sections* model:
# every page-level view holds `sections` (a vertical stack of containers) in
# place of the legacy flat `layout`. Each section owns a header (title /
# framing / filters / buttons / print) and a body that is either a composer
# grid (`layout`) or a single full-bleed page-class widget (`widget`). Data
# widgets *inside* a section body still carry the _v:2 envelope unchanged.
# See DESIGN_sections.md. No migrator: legacy (no top-level _v) configs keep
# the flat-layout shape and the legacy render path.
PAGE_SCHEMA_VERSION = 3

# T94: half vertical grid step. The frontend grid pitch was halved (ROW_HEIGHT
# 20 -> 6, MARGIN unchanged) so widget bottom edges snap in 14px increments
# instead of 28px. To keep EVERY existing stored layout pixel-identical, configs
# are normalized to "grid resolution 2" on read: each grid item's vertical
# coordinates (y/h/minH/maxH) are doubled exactly once, then the config is
# stamped `_gridRes = GRID_RES` so the scale is idempotent. Horizontal (x/w) and
# COLS are untouched. `_gridRes` is orthogonal to `_v` (the structural envelope
# version) -- a config can be any `_v` at either resolution. Writes also stamp
# `_gridRes` (pure stamp, NO re-scale -- the frontend already emits res-2 data)
# so a stale tab that drops the key can never trigger a catastrophic re-double.
GRID_RES = 2

# Widget types allowed as a full-bleed section body (page-class). "data" is the
# enveloped table discriminator (see normalize_widget); "table" is the pre-
# envelope legacy table. master_detail is full-bleed by nature.
# T1096: pivot joins as a STANDALONE widget (like master_detail), not as a view
# type -- a summary matrix is the one renderer besides the table that genuinely
# wants the whole viewport with an internal scroll under its sticky header.
# Chart stays out on purpose: it free-resizes to its box and gains nothing.
PAGE_CLASS_TYPES = {"table", "data", "gallery", "calendar", "kanban", "master_detail", "pivot"}

# Widget types that may NEVER appear inside a v3 section body: section_header is
# absorbed into the section header (its old config keys become header keys).
_V3_FORBIDDEN_WIDGET_TYPES = {"section_header"}

# Widget types that carry a data source and become multi-view "data" widgets.
# Only these get the v2 envelope. stat / section_header / text / grid and any
# other type are returned untouched.
_DATA_WIDGET_TYPES = {"table"}

# Keys hoisted OUT of the legacy flat config into the v2 envelope.
# Everything else in config -> views[0].typeConfig (type-specific settings).
_SHARED_KEYS = ("tableId", "filters", "ownerOnly", "visibleTo", "hideForOwner")
_VIEW_SORT_KEY = "setupSort"
_VIEW_GROUP_KEY = "grouping"
_HOISTED = set(_SHARED_KEYS) | {_VIEW_SORT_KEY, _VIEW_GROUP_KEY, "_initViewType"}


def _new_view_id():
    return "v_" + secrets.token_hex(4)


def _empty_filter():
    return {"logicalOperator": "and", "conditions": []}


def _visible_fields(cfg):
    """Ordered list of visible field ids derived from legacy columns/colOrder."""
    cols = cfg.get("columns") or {}
    order = cfg.get("colOrder") or []

    def is_vis(fid):
        c = cols.get(fid)
        if not isinstance(c, dict):
            return True  # legacy default: visible
        return c.get("visible", True)

    out = [fid for fid in order if fid in cols and is_vis(fid)]
    out += [fid for fid in cols if fid not in order and is_vis(fid)]
    return out


def _new_section_id():
    return "sec_" + secrets.token_hex(4)


def default_section_pdf():
    """T741 S1: per-section PDF export settings.

    Exporting one section becomes a PROPERTY OF THE SECTION rather than a button
    with an action (the maintainer, 2026-07-31): `enabled` puts the FileDown icon in the
    section header, `header` decides whether a record printout leads with the
    record's header block (ignored on pages, which have no record header), and the
    two print settings that stay meaningful per section.

    T763 added title/filename (empty string = inherit the section's name) and
    T824 the export-button role gate {visibleTo, ownerOnly} -- the full canon
    lives in frontend/src/utils/pdfConfig.js; this default mirrors it key for
    key so a fresh section and a normalized one share one shape.
    """
    return {"enabled": False, "header": False, "orientation": "auto", "colors": True,
            "title": "", "filename": "", "visibleTo": [], "ownerOnly": False}


def _norm_section_pdf(raw):
    """Normalize header.pdf, tolerating anything the client sends. ADDITIVE: a
    config saved before T741 simply gets the defaults (export off).

    T824 root-cause note: this used to REBUILD the object from a fixed key list
    -- the one non-additive spot of _norm_record_section. Every key the T755
    canon (frontend/src/utils/pdfConfig.js) gained afterwards was silently
    dropped on BOTH save and read of record sections: title/filename (T763) and
    visibleTo/ownerOnly (T824) toggled on screen, but the normalized draft
    equalled live, Publish never lit and a refetch reverted the panel. Page
    sections never normalize pdf, which is why the same controls persisted
    there. So: unknown keys now SURVIVE (the same policy as the rest of the
    section normalizer) and known keys are coerced -- a new canon key on the
    frontend no longer needs a twin edit here to stay alive.
    """
    p = dict(raw) if isinstance(raw, dict) else {}
    orient = p.get("orientation")
    vt = p.get("visibleTo")
    out = dict(p)   # additive: keys this normalizer does not know are kept
    out.update({
        "enabled": bool(p.get("enabled")),
        "header": bool(p.get("header")),
        "orientation": orient if orient in ("auto", "portrait", "landscape") else "auto",
        "colors": bool(p.get("colors", True)),
        # T763: empty string = inherit (the section's name / name + timestamp).
        "title": p.get("title") if isinstance(p.get("title"), str) else "",
        "filename": p.get("filename") if isinstance(p.get("filename"), str) else "",
        # T824: the export-button role gate, sanitized exactly like the frontend
        # resolver (strings only; [] = everyone; owner always passes the gate).
        "visibleTo": [r for r in vt if isinstance(r, str)] if isinstance(vt, list) else [],
        "ownerOnly": p.get("ownerOnly") is True,
    })
    return out


def default_section_header():
    """A fresh section header with chrome OFF (the invisible 'root' look).

    Shape mirrors the old section_header widget config (so section.header is
    consumed directly as that widget's `config`) plus two section-level flags:
    `visible` (render the header strip at all) and `print` (include in print).
    """
    return {
        "visible": False,
        "title": "",
        "frameStyle": "none",
        "bgColor": "none",
        "buttons": [],
        "print": True,
        "pdf": default_section_pdf(),     # T741 S1: per-section PDF export
    }


def default_section(kind="composer"):
    """A fresh section. composer -> empty 24-col grid; full_bleed -> empty body."""
    if kind == "full_bleed":
        body = {"kind": "full_bleed", "widget": None}
    else:
        body = {"kind": "composer", "layout": []}
    return {"id": _new_section_id(), "header": default_section_header(), "body": body}


def default_v3_view(label="View 1"):
    """A fresh page-level view holding a single (root) composer section."""
    return {"id": _new_view_id(), "label": label, "sections": [default_section()]}


def default_v3_page(page_id):
    """A blank v3 page: one view, one empty composer root section."""
    return {"pageId": page_id, "_v": PAGE_SCHEMA_VERSION, "_gridRes": GRID_RES,
            "views": [default_v3_view()]}


def is_v3(cfg):
    """True iff this page config uses the sections model (top-level _v == 3)."""
    return isinstance(cfg, dict) and cfg.get("_v") == PAGE_SCHEMA_VERSION


def iter_section_bodies(cfg):
    """Yield (section, body) for every section in a v3 page config (skips malformed)."""
    if not isinstance(cfg, dict):
        return
    for v in cfg.get("views") or []:
        if not isinstance(v, dict):
            continue
        for sec in v.get("sections") or []:
            if isinstance(sec, dict) and isinstance(sec.get("body"), dict):
                yield sec, sec["body"]


def iter_widgets(cfg):
    """Yield every widget dict in a page config, both shapes:

      - v3 (sections): views[].sections[].body.layout[]  (composer)
                       views[].sections[].body.widget     (full_bleed)
      - legacy/v2:     views[].layout[]  (+ flat widgets/items fallback)

    Single source of truth for widget descent -- permissions.strip_hidden_*
    and router_actions button resolution both delegate here so v3 section
    bodies are traversed correctly everywhere.
    """
    if not isinstance(cfg, dict):
        return
    if is_v3(cfg):
        for _sec, body in iter_section_bodies(cfg):
            if body.get("kind") == "full_bleed":
                w = body.get("widget")
                if isinstance(w, dict):
                    yield w
            else:
                for w in body.get("layout") or []:
                    if isinstance(w, dict):
                        yield w
        return
    pviews = cfg.get("views")
    if isinstance(pviews, list):
        for pv in pviews:
            if not isinstance(pv, dict):
                continue
            layout = pv.get("layout")
            if isinstance(layout, list):
                for w in layout:
                    if isinstance(w, dict):
                        yield w
    for key in ("widgets", "items"):
        arr = cfg.get(key)
        if isinstance(arr, list):
            for w in arr:
                if isinstance(w, dict):
                    yield w


_GRID_V_KEYS = ("y", "h", "minH", "maxH")


def scale_grid_item(it):
    """Double the vertical grid fields of one layout item in place (res-1 -> res-2).

    Touches only y/h/minH/maxH; x/w/minW/maxW and every other key are left as-is.
    Booleans are skipped (isinstance(True, int) is True in Python) and non-numbers
    are ignored, so malformed items pass through untouched. Returns the item.
    """
    if not isinstance(it, dict):
        return it
    for k in _GRID_V_KEYS:
        v = it.get(k)
        if isinstance(v, bool):
            continue
        if isinstance(v, (int, float)):
            it[k] = v * 2
    return it


def scale_grid_vertical(cfg):
    """Normalize a page config to grid resolution 2 (T94). Idempotent.

    If `cfg['_gridRes']` already == GRID_RES this is a no-op. Otherwise every grid
    widget (via iter_widgets -- v3 composer + full-bleed and legacy/v2 layouts)
    has its vertical coordinates doubled once and `_gridRes` is stamped. MUST run
    AFTER normalize_page_config so any defaults the normalizer injects (which are
    authored at res-1) are scaled along with the rest. Mutates and returns cfg.
    """
    if not isinstance(cfg, dict):
        return cfg
    if cfg.get("_gridRes") == GRID_RES:
        return cfg
    for w in iter_widgets(cfg):
        scale_grid_item(w)
    cfg["_gridRes"] = GRID_RES
    return cfg


def normalize_widget(w):
    """Legacy table widget -> v2 (additive). Idempotent via w['_v'].

    Non-data widgets and already-v2 widgets are returned unchanged. Mutates and
    returns the same dict (callers pass fresh dicts loaded from JSON).
    """
    if not isinstance(w, dict):
        return w
    if w.get("type") not in _DATA_WIDGET_TYPES:
        return w
    # slice 3a: flip the discriminator to "data" for ALL table widgets, incl.
    # those already enveloped additively in slice 1 (_v:2 but still type "table").
    # Idempotent: once type=="data" the first guard above returns it unchanged.
    if w.get("_v") == SCHEMA_VERSION:
        w["type"] = "data"
        return w

    cfg = w.get("config")
    if not isinstance(cfg, dict):
        cfg = {}

    permissions = {}
    if "ownerOnly" in cfg:
        permissions["ownerOnly"] = cfg.get("ownerOnly")
    if "visibleTo" in cfg:
        permissions["visibleTo"] = cfg.get("visibleTo")
    if "hideForOwner" in cfg:   # T697: the owner's Live-view preference, read by the client only
        permissions["hideForOwner"] = cfg.get("hideForOwner")

    shared = {
        "databaseId": "baserow",
        "tableId": cfg.get("tableId"),
        "developerFilter": cfg.get("filters") or _empty_filter(),
        "permissions": permissions,
    }

    _VIEW_SEED_NAMES = {
        "table": "Grid", "list": "Cards",
        "chart": "Chart", "calendar": "Calendar", "kanban": "Kanban",
        "timeline": "Timeline", "gallery": "Gallery",
        "tree": "Tree", "scheduler": "Scheduler", "matrix": "Matrix", "route": "Route map",   # T1373 S1/S2/S3/S4
        "record_detail": "Record Detail",
    }
    init_vt = cfg.get("_initViewType", "table")
    type_config = {k: v for k, v in cfg.items() if k not in _HOISTED}
    view = {
        "viewId": _new_view_id(),
        "name": _VIEW_SEED_NAMES.get(init_vt, "View 1"),
        "type": init_vt,
        "userFilter": {},
        "visibleFields": _visible_fields(cfg),
        "sort": cfg.get(_VIEW_SORT_KEY) or [],
        "group": cfg.get(_VIEW_GROUP_KEY) or [],
        "typeConfig": type_config,
    }

    view_access = {
        "enabledTypes": [init_vt],
        "defaultViewId": view["viewId"],
        "allowUserSwitch": False,
    }

    w["_v"] = SCHEMA_VERSION
    w["shared"] = shared
    w["views"] = [view]
    w["viewAccess"] = view_access
    # slice 3a: flip the widget discriminator to "data" so the frontend routes
    # through ViewRouter as a multi-view widget. The legacy flat widget["config"]
    # is intentionally KEPT (Variant B) -- ViewRouter passes it through for the
    # default view (byte-identical render) until renderer/WCP consume the
    # envelope natively. Idempotent: a widget already typed "data" is not in
    # _DATA_WIDGET_TYPES and returns unchanged above.
    w["type"] = "data"
    return w


def normalize_legacy_full_bleed(cfg):
    """T1136 S5: server-side twin of the beta load normalizer. Rewrites every
    legacy body.kind='full_bleed' section into a composer section whose sole
    full-width widget carries config.fillPage=True. Idempotent; applied on the
    GET serve path and on page duplication, so nothing downstream of the
    router sees the legacy shape. Tenant FILES stay legacy until the
    LIVE-release migration (_t1136_migrate.py); the read helpers below stay
    tolerant for the direct file readers (pdf_render, occurrences, deps)."""
    if not isinstance(cfg, dict) or not isinstance(cfg.get("views"), list):
        return cfg
    for v in cfg["views"]:
        if not isinstance(v, dict):
            continue
        for sec in (v.get("sections") or []):
            if not (isinstance(sec, dict) and isinstance(sec.get("body"), dict)
                    and sec["body"].get("kind") == "full_bleed"):
                continue
            w = sec["body"].get("widget")
            if isinstance(w, dict):
                w = dict(w)
                w["x"], w["y"], w["w"] = 0, 0, 24
                w["h"] = w.get("h") or 8
                wcfg = dict(w.get("config") or {})
                wcfg["fillPage"] = True
                w["config"] = wcfg
                sec["body"] = {"kind": "composer", "layout": [w]}
            else:
                sec["body"] = {"kind": "composer", "layout": []}
    return cfg


def normalize_legacy_section_filters(cfg):
    """T1142 S6: rewrite a legacy `header.sectionFilters` list into the shared
    curated-filter shape the section runtime now speaks -- `userDropdowns` plus
    ONE `filterTableId` for the whole block (D1).

    Same policy as normalize_legacy_full_bleed (T1136 S5), for the same reason:
    the serve path normalizes so nothing downstream of the router meets the old
    shape, while the tenant FILES stay legacy until they are next saved from the
    designer. Idempotent.

    The per-entry `tableId` collapses into the header. Measured before the shape
    was changed, not assumed: all 64 sections carrying a non-empty sectionFilters
    list live in the `sandbox` tenant and every one of them pins a single table,
    so the collapse is lossless. Should a hand-built config ever disagree, the
    FIRST entry's table wins and the entries keep their own `tableId` -- the
    permissions guard reads the entry first and the container second, so a
    stale mixture stays fail-closed rather than silently widening.
    """
    if not isinstance(cfg, dict) or not isinstance(cfg.get("views"), list):
        return cfg
    for v in cfg["views"]:
        if not isinstance(v, dict):
            continue
        for sec in (v.get("sections") or []):
            if not isinstance(sec, dict):
                continue
            hdr = sec.get("header")
            if not isinstance(hdr, dict) or "sectionFilters" not in hdr:
                continue
            legacy = hdr.pop("sectionFilters")
            if not isinstance(legacy, list) or not legacy:
                continue
            entries = [e for e in legacy if isinstance(e, dict)]
            if hdr.get("filterTableId") in (None, ""):
                for e in entries:
                    if e.get("tableId") not in (None, ""):
                        hdr["filterTableId"] = e["tableId"]
                        break
            src = hdr.get("filterTableId")
            merged = list(hdr.get("userDropdowns") or [])
            known = {str(d.get("id")) for d in merged if isinstance(d, dict)}
            for e in entries:
                if str(e.get("id")) in known:
                    continue
                e = dict(e)
                # Only drop the per-entry table when it AGREES with the header's;
                # a disagreeing one is kept so the guard can still reject it.
                if src not in (None, "") and str(e.get("tableId") or "") == str(src):
                    e.pop("tableId", None)
                merged.append(e)
            hdr["userDropdowns"] = merged
    return cfg


def normalize_page_id(cfg, page_id):
    """T1147: a page-config file must declare its OWN id. Serve it that way.

    The 409 identity guard on save (T830) is correct and does its job -- but it
    only guards the API path, and these files arrive by another one: a session
    building a sandbox test page copies an existing config ON DISK, replaces the
    content, and never touches `pageId`. Nothing on that path checks anything.

    The result is a page that renders perfectly and cannot be saved. The editor
    loads a body claiming page A, posts it to page B's URL, and is refused --
    every time, so the designer's work vanishes on reload, and the error says
    "conflict" rather than "this file is corrupt". Two confirmed occurrences
    (T830/T834 on northwind; x_t1131flt on sandbox), and the second one showed the
    shape is a HABIT rather than a slip: neither that page nor its sibling had a
    `.history/` dir at all, so neither had ever passed through save_page_config.

    Serving the file under its own id makes it saveable again, and the next save
    writes the corrected id to disk -- so the damage heals on use instead of
    waiting for someone to run the scanner. Deliberately LOUD: silently
    rewriting an identity field is exactly the "fake answer" class the swallow
    gate exists to stop, and the scanner still has to be able to find these
    files while they sit unrepaired on disk.

    Idempotent, and it touches nothing but that one field.
    """
    if not isinstance(cfg, dict) or not page_id:
        return cfg
    got = cfg.get("pageId")
    # An absent pageId is legacy-legal -- the save guard fails open on it too, so
    # stamping it here is a plain upgrade with nothing to report.
    if got in (None, ""):
        cfg["pageId"] = page_id
        return cfg
    if got != page_id:
        # ERROR level, so the Sentry LoggingIntegration raises a GlitchTip issue
        # exactly as swallow() would. NOT swallow() itself: that helper reports
        # the exception it was called under, and there is none here -- it would
        # print a bare "NoneType: None" where the traceback belongs.
        _log.error("page config declares a foreign pageId: file=%s body=%s "
                   "(serving under its own id; the next save repairs the file)",
                   page_id, got)
        cfg["pageId"] = page_id
    return cfg


def normalize_page_config(cfg):
    """Apply normalize_widget to every data widget in the page. In-place + returns.

    v3 (sections): descend each section body (composer layout[] or full_bleed
    widget). Legacy: each page-level view's flat layout[]. Idempotent via _v on
    each widget. The page-config envelope version (_v:3) is left untouched --
    there is no v2->v3 migrator (clean start, DESIGN_sections.md).
    """
    if not isinstance(cfg, dict):
        return cfg
    warn_duplicate_widget_ids(cfg)   # T2094 pt 3: a stored duplicate is logged once, never repaired here
    if is_v3(cfg):
        for _sec, body in iter_section_bodies(cfg):
            if body.get("kind") == "full_bleed":
                w = body.get("widget")
                if isinstance(w, dict):
                    body["widget"] = normalize_widget(w)
            else:
                layout = body.get("layout")
                if isinstance(layout, list):
                    body["layout"] = [normalize_widget(w) for w in layout]
        return cfg
    for view in cfg.get("views") or []:
        if not isinstance(view, dict):
            continue
        layout = view.get("layout")
        if isinstance(layout, list):
            view["layout"] = [normalize_widget(w) for w in layout]
    return cfg


# ── T2094: a widget id is unique WITHIN A PAGE, across all its views ─────────
# Every server-side lookup resolves a widget by id with the FIRST match
# (permissions_common._find_widget -> resolve_op_context, can_access_widget,
# hidden columns, _governing_view_perms). Two widgets sharing an id therefore
# share one set of permissions in the server's eyes -- the second one's own
# config is never consulted. Measured on northwind pg_3194f8 (2026-10-30): one id
# seven times, once per view, each copy with a different config; today their
# perms happen to be equal, so nothing shows -- the first change to one view's
# permissions would silently apply to the other six. Neither the editor nor the
# strict AI structure contract ever checked this, and the duplicate was written
# by a script outside the editor, so the rule lives HERE,
# on the one validator every write path shares (designer save, templates,
# proposal page.save / page.create via the same POST).

def widget_id_sites(cfg):
    """{widget_id: [view label, ...]} for every widget on the page, both shapes
    -- a label repeats when the same id sits twice in one view. The walk mirrors
    iter_widgets (v3 composer layout / full_bleed widget, legacy view layout);
    the flat `widgets`/`items` fallback of legacy configs is attributed to '?'."""
    sites = {}

    def _add(w, label):
        if isinstance(w, dict):
            wid = w.get("id")
            if isinstance(wid, str) and wid:
                sites.setdefault(wid, []).append(label)

    if not isinstance(cfg, dict):
        return sites
    views = cfg.get("views")
    if isinstance(views, list):
        for vi, view in enumerate(views):
            if not isinstance(view, dict):
                continue
            label = str(view.get("label") or view.get("id") or f"views[{vi}]")
            if is_v3(cfg):
                for sec in view.get("sections") or []:
                    body = sec.get("body") if isinstance(sec, dict) else None
                    if not isinstance(body, dict):
                        continue
                    if body.get("kind") == "full_bleed":
                        _add(body.get("widget"), label)
                    else:
                        for w in body.get("layout") or []:
                            _add(w, label)
            else:
                for w in view.get("layout") or []:
                    _add(w, label)
    if not is_v3(cfg):
        for key in ("widgets", "items"):
            for w in cfg.get(key) or []:
                _add(w, "?")
    return sites


def duplicate_widget_ids(cfg):
    """{widget_id: [view label, ...]} restricted to ids that occur more than once."""
    return {wid: labels for wid, labels in widget_id_sites(cfg).items() if len(labels) > 1}


def _validate_unique_widget_ids(cfg, errs):
    for wid, labels in duplicate_widget_ids(cfg).items():
        errs.append(
            f"widget id '{wid}' appears {len(labels)} times on this page "
            f"(views: {', '.join(labels)}); a widget id must be unique within a page -- "
            f"give each copy its own id (T2094)"
        )


_DUP_WARNED = set()


def warn_duplicate_widget_ids(cfg, page_id=None):
    """Read-path signal (T2094 pt 3): a stored page that already carries a
    duplicate is logged ONCE per process per (page, id) so a new case surfaces
    in journal/GlitchTip without flooding every GET."""
    dups = duplicate_widget_ids(cfg)
    if not dups:
        return dups
    pid = page_id or (cfg.get("pageId") if isinstance(cfg, dict) else None)
    for wid, labels in dups.items():
        key = (pid, wid)
        if key in _DUP_WARNED:
            continue
        _DUP_WARNED.add(key)
        logging.getLogger(__name__).warning(
            "T2094 duplicate widget id %r x%d on page %r (views: %s) -- server-side "
            "lookups resolve the FIRST copy only", wid, len(labels), pid, ", ".join(labels))
    return dups


def _validate_widget_shape(w, tag, errs, require_page_class=False):
    """Structural widget checks shared by v3 composer/full_bleed validation."""
    if not isinstance(w, dict):
        errs.append(f"{tag} must be an object")
        return
    wid = w.get("id")
    if not isinstance(wid, str) or not wid:
        errs.append(f"{tag} missing string 'id'")
    wt = w.get("type")
    if not isinstance(wt, str) or not wt:
        errs.append(f"{tag} missing string 'type'")
        return
    if wt in _V3_FORBIDDEN_WIDGET_TYPES:
        errs.append(f"{tag}.type '{wt}' is not allowed in v3 (absorbed into the section header)")
    elif require_page_class and wt not in PAGE_CLASS_TYPES:
        errs.append(
            f"{tag}.type '{wt}' is not a page-class widget; "
            f"full_bleed allows only {sorted(PAGE_CLASS_TYPES)}"
        )


def _also_tables_errors(hdr, tag):
    """T2168: the shape of `userDropdowns[].alsoTables` on a section header --
    the other tables a link dropdown filters, each as {table, fieldId}. The key
    is `table`, never `tableId`: table_reach counts every `tableId` in a page as
    a table the page leads to, and a filter mapping must not open a table to a
    role. Structure only; that the field is a link to the right table is checked
    where a tenant catalogue exists (the AI builder contract, x-sameLinkAs)."""
    errs = []
    drops = hdr.get("userDropdowns")
    for di, dd in enumerate(drops if isinstance(drops, list) else []):
        also = dd.get("alsoTables") if isinstance(dd, dict) else None
        if also is None:
            continue
        where = f"{tag}.userDropdowns[{di}].alsoTables"
        if not isinstance(also, list):
            errs.append(f"{where} must be a list")
            continue
        seen = set()
        for ei, e in enumerate(also):
            if not isinstance(e, dict) or set(e) - {"table", "fieldId"}:
                errs.append(f"{where}[{ei}] must be an object with only 'table' and 'fieldId'")
                continue
            tid = str(e.get("table") if e.get("table") is not None else "")
            if not tid.isdigit():
                errs.append(f"{where}[{ei}].table must be a table id")
            elif tid in seen:
                errs.append(f"{where}[{ei}].table {tid} is listed twice")
            elif tid == str(hdr.get("filterTableId") or ""):
                errs.append(f"{where}[{ei}].table is the section's own filter table")
            seen.add(tid)
            fid = e.get("fieldId")
            if fid is not None and not (isinstance(fid, str) and fid.startswith("field_") and fid[6:].isdigit()):
                errs.append(f"{where}[{ei}].fieldId must be 'field_<id>' or null")
    return errs


def _validate_v3(cfg):
    """Strict structural validation for the sections (v3) page config.

    Enforces the two model invariants from DESIGN_sections.md:
      - every page-level view has at least one section (the root always exists);
      - a full_bleed section is the ONLY section in its view.
    Returns a list of human-readable error strings (empty = ok).
    """
    errs = []
    views = cfg.get("views")
    if not isinstance(views, list):
        return ["v3 page config: 'views' must be a list"]
    if not views:
        return ["v3 page config: 'views' must contain at least one view"]
    for vi, view in enumerate(views):
        if not isinstance(view, dict):
            errs.append(f"views[{vi}] must be an object")
            continue
        secs = view.get("sections")
        if not isinstance(secs, list):
            errs.append(f"views[{vi}].sections must be a list")
            continue
        if not secs:
            errs.append(f"views[{vi}].sections must contain at least one (root) section")
            continue
        for si, sec in enumerate(secs):
            tag = f"views[{vi}].sections[{si}]"
            if not isinstance(sec, dict):
                errs.append(f"{tag} must be an object")
                continue
            sid = sec.get("id")
            if not isinstance(sid, str) or not sid:
                errs.append(f"{tag} missing string 'id'")
            hdr = sec.get("header")
            if hdr is not None and not isinstance(hdr, dict):
                errs.append(f"{tag}.header must be an object")
            elif isinstance(hdr, dict):
                # T1142 S6: the legacy filter shape is read-tolerated (the serve
                # path normalizes it, tenant files stay legacy until their next
                # save) but no longer WRITABLE -- the designer only ever produces
                # userDropdowns + filterTableId now, so a non-empty sectionFilters
                # arriving here is stale or hand-built. An EMPTY list passes: it
                # carries no configuration to lose and older writers still emit it.
                legacy = hdr.get("sectionFilters")
                if isinstance(legacy, list) and legacy:
                    errs.append(f"{tag}.header.sectionFilters is legacy (T1142): use header.userDropdowns + header.filterTableId")
                errs.extend(_also_tables_errors(hdr, f"{tag}.header"))   # T2168
            body = sec.get("body")
            if not isinstance(body, dict):
                errs.append(f"{tag}.body must be an object")
                continue
            kind = body.get("kind")
            if kind == "full_bleed":
                # T1136 S5: the legacy shape is read-tolerated (tenant files
                # are migrated at the LIVE release), but no longer WRITABLE -
                # beta normalizes it to composer + widget.config.fillPage at
                # load, so a full_bleed arriving here is stale or hand-built.
                errs.append(f"{tag}.body.kind 'full_bleed' is legacy (T1136): use a composer section whose sole widget carries config.fillPage")
                continue
            if kind != "composer":
                errs.append(f"{tag}.body.kind must be 'composer'")
                continue
            layout = body.get("layout")
            if not isinstance(layout, list):
                errs.append(f"{tag}.body.layout must be a list (composer)")
            else:
                for wi, w in enumerate(layout):
                    _validate_widget_shape(w, f"{tag}.body.layout[{wi}]", errs)
    return errs


# T2693: table ids are put into request paths by the browser.
_TABLE_REF_KEYS = ("tableId", "filterTableId", "linkRowTableId")
_PATH_CHARS = re.compile(r"[/\\?#%]|\.\.")


def table_ref_errors(cfg):
    """Errors for a stored table id that could change the path it is put into."""
    errs, todo = [], [cfg]
    while todo:
        node = todo.pop()
        if isinstance(node, list):
            todo.extend(node)
        elif isinstance(node, dict):
            for key, val in node.items():
                if key in _TABLE_REF_KEYS and isinstance(val, str) and _PATH_CHARS.search(val):
                    errs.append("%s is not a table id" % key)
                todo.append(val)
    return errs


def validate_page_config(cfg):
    """Structural validation for the POST write path.

    v3 (top-level _v == 3) -> strict sections validation (_validate_v3).
    Otherwise -> lenient legacy validation accepting both v1 (flat) and v2
    (enveloped) widget shapes. Returns a list of human-readable error strings
    (empty = ok). Only rejects clearly-broken structures, never config internals.
    """
    if not isinstance(cfg, dict):
        return ["page config must be a JSON object"]
    if cfg.get("_v") == PAGE_SCHEMA_VERSION:
        errs = _validate_v3(cfg)
        _validate_unique_widget_ids(cfg, errs)
        return errs + table_ref_errors(cfg)
    errs = table_ref_errors(cfg)
    views = cfg.get("views", [])
    if not isinstance(views, list):
        return ["'views' must be a list"]
    for vi, view in enumerate(views):
        if not isinstance(view, dict):
            errs.append(f"views[{vi}] must be an object")
            continue
        layout = view.get("layout", [])
        if not isinstance(layout, list):
            errs.append(f"views[{vi}].layout must be a list")
            continue
        for wi, w in enumerate(layout):
            if not isinstance(w, dict):
                errs.append(f"views[{vi}].layout[{wi}] must be an object")
                continue
            if not isinstance(w.get("id"), str) or not w.get("id"):
                errs.append(f"views[{vi}].layout[{wi}] missing string 'id'")
            if not isinstance(w.get("type"), str) or not w.get("type"):
                errs.append(f"views[{vi}].layout[{wi}] missing string 'type'")
    _validate_unique_widget_ids(cfg, errs)
    return errs

# ── T1767: optimistic concurrency for a page config ──────────────────────────
# `POST /api/page-config/{id}` writes the WHOLE config. Two designers on one
# page, or a designer and the Operator's `page.save` (T1755), overwrite each
# other silently -- last write wins, and the loser finds out when their work is
# simply not there. The record-layout collections solved this in T1025; this is
# that rule reaching the page.
#
# ⚠ THE PRIMITIVES ARE IMPORTED, NOT COPIED. `collection_rev`/`is_stale_write`
# in recordlayout_schema read a dict and a claimed base and know nothing about
# record forms, so a second implementation here would be two copies of one rule
# that drift the first time somebody fixes a bug in whichever file they opened
# (the house rule: two copies = debt, merge into one source). They are aliased on
# import because their names say "collection" and a page config is an ENVELOPE,
# not a collection -- renaming them would have dragged the record-form path into
# a ticket that is not about it.
# ⚠ THE PRIMITIVES ARE SHARED, AND THE IMPORT IS DEFERRED. `collection_rev` /
# `is_stale_write` in recordlayout_schema read a dict and a claimed base and know
# nothing about record forms, so a second implementation here would be two copies
# of one rule. But recordlayout_schema imports FROM THIS MODULE at its own top
# (GRID_RES, scale_grid_item), so a module-level import back is a CYCLE --
# and one that hides: whichever module is imported FIRST decides whether it
# raises. Measured the expensive way: the local tests import pageconfig_schema
# first and passed, CI imports recordlayout_schema first and five suites died on
# `partially initialized module`. So the call sites below import inside the
# function, which is what the rest of this codebase does at the same seam
# (public_form_mint, router_automations).
REV_KEY = "_rev"   # asserted equal to recordlayout_schema.REV_KEY in the T1767 test


def envelope_rev(cfg):
    """The stored revision of a page-config envelope, or None when it has none."""
    from .recordlayout_schema import collection_rev
    return collection_rev(cfg)


def is_stale_page_write(stored, base_rev):
    """True when the caller based its payload on a revision storage has moved
    past. False whenever staleness cannot be PROVEN -- see the shared helper."""
    from .recordlayout_schema import is_stale_write
    return is_stale_write(stored, base_rev)


def stamp_page_rev(cfg, stored):
    """Return `cfg` with its envelope revision bumped past the stored one.

    No per-item stamps: unlike a form collection, a page config is saved and read
    as ONE thing, so the only question a reader can ask is "has this page moved
    since I loaded it". Legacy files answer rev 0 and then count up from 1.
    """
    if not isinstance(cfg, dict):
        return cfg
    prev = envelope_rev(stored) if isinstance(stored, dict) else None
    out = dict(cfg)
    out[REV_KEY] = (prev if prev is not None else 0) + 1
    return out


def normalize_page_rev(cfg):
    """A config with no revision reads as rev 0 (S2) -- so a client that loaded a
    legacy page sends 0, the first save stamps 1, and every later stale write is
    caught. Without this the field is simply absent and the guard can never
    engage on a page nobody has saved since the feature landed."""
    if not isinstance(cfg, dict):
        return cfg
    if envelope_rev(cfg) is None:
        cfg[REV_KEY] = 0
    return cfg
