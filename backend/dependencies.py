# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/dependencies.py — EDEP: dependency-tracking core
# Extracted from router_rawdata.py (E12-display D3) so ONE engine + ONE cache
# serve all three surfaces: the per-field "Show dependencies" modal, the
# table-level Dependencies overview, and the delete-impact previews.
#
# Two dimensions, both READ-ONLY (callers gate access; nothing here mutates
# or audits):
#   (a) DATA   — Baserow's own authoritative dependency graph
#       (database_fielddependency: dependant_id depends on dependency_id via
#       via_id). It already captures formula field('…') references, lookup /
#       rollup / count target+through and link→primary edges, and Baserow
#       keeps it current across renames — so we REUSE it instead of
#       regex-parsing formulas (Zasada nadrzedna: existing engine > reinvention).
#         · used_by    = fields that depend on X (dependency_id = X)
#                        — "what breaks if I change/delete this field"
#         · references = fields X is computed from (dependant_id = X)
#         · link       = link_row target table + related field (if X is a link)
#   (b) CONFIG — where field_XXXX tokens and table ids appear across the
#       tenant's panel config (page_configs / record_layouts / record_forms /
#       record_miniatures / raw_views). Field-ID keying (D3) makes a structural
#       token scan exact and rename-proof; page usages are located in the
#       sidebar tree.
#
# EDEP upgrade over D3: instead of re-walking every config file per requested
# field, ONE traversal builds a REVERSE INDEX per tenant —
#   field_index: {"field_123": [usage entry, …]}   (same entry shape as D3)
#   table_index: {857: [usage entry, …]}           (Data source / Linked source)
# cached behind an mtime SIGNATURE (router_help pattern): every call cheap-
# stats the config dirs; any added / removed / touched file (or the sidebar
# config, which provides page labels) rebuilds. No invalidation hooks in any
# writer — zero coupling, always correct.
#
# Table-id matching caveat: page_configs store tableId as a STRING ("865"),
# record_layouts as a NUMBER, linkRowTableId as a NUMBER — values are
# normalised through _int_or_none so both forms hit the same index key.

import json
import logging
import os
import re
import threading

from .pg import pg_connect
from .schema_lookup import field_catalog_with_primary   # T1347
from .observability.swallow import swallow
from .scoped_cache import ScopedTTLCache   # T2448 p5
from .tenant_manager import tenant_app_ids  # T38: dependency scope = all tenant bases
from .tenant_paths import interface_dir, raw_views_dir, NS_DRAFT, NS_LIVE, BUILTIN_PAGE_LABELS
from .atomic_json import write_json_atomic
# T1281: the "where in words" family lives in its own module now -- see it
# for why. Imported by name so every call site here reads unchanged.
from .config_locations import _widget_label, _layout_locations, _page_locations


# ── small safe helpers ───────────────────────────────────────────

def _safe_listdir(dirpath):
    try:
        return os.listdir(dirpath)
    except OSError:
        return []


def _safe_load_json(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def _int_or_none(s):
    try:
        return int(s)
    except (TypeError, ValueError):
        return None


# T58: this dependency index is owner-only (Raw Data / delete-impact). Owners edit
# the DRAFT namespace and end-users read LIVE, so a field used in EITHER must count
# as "in use" -> scan the UNION of draft+live for namespaced subdirs. Northwind (flat)
# resolves both namespaces to the same path, so dedup collapses to a single scan
# -> zero regression. raw_views is deliberately NOT namespaced (flat dir).
def _index_dirs(tenant_id, subdir):
    """Unique on-disk dirs whose .json files feed the index for `subdir`:
    namespaced subdirs -> [draft, live] (one path for flat Northwind); raw_views -> the
    single flat dir. When the same logical item appears in several returned dirs,
    callers MERGE its field usages (see _build_index) so a draft/live pair is
    counted once, not twice."""
    if subdir == "raw_views":
        return [raw_views_dir(tenant_id)]
    seen = {}                       # dict = ordered dedup; a flat tenant collapses to 1 path
    for ns in (NS_DRAFT, NS_LIVE):
        seen[interface_dir(tenant_id, subdir, ns)] = None
    return list(seen)


def _index_dirs_ns(tenant_id, subdir):
    """T1282: the same dirs, each labelled with the namespace it IS.

    The index unions draft and live on purpose -- a widget living in only one of
    them is still in use -- but the union threw away WHICH one, and that is the
    difference between "fix this in the Designer" and "you already fixed it,
    press Publish". Designer edits DRAFT, so a row that survives only in the
    published copy sends the designer somewhere everything looks fine.

    A dir serving both namespaces (a flat tenant) is labelled with both, so its
    rows read as "everywhere" rather than silently picking one.
    """
    dirs = _index_dirs(tenant_id, subdir)          # THE seam -- see below
    if subdir == "raw_views":
        return [(d, (NS_DRAFT, NS_LIVE)) for d in dirs]
    by_ns = {}
    for ns in (NS_DRAFT, NS_LIVE):
        by_ns.setdefault(interface_dir(tenant_id, subdir, ns), []).append(ns)
    # Labelling is derived FROM _index_dirs rather than computed beside it, and
    # that is deliberate: _index_dirs is the seam the whole module (and the
    # tests) already treat as the single answer to "which dirs feed the index".
    # Computing the pairs independently created a SECOND seam, and
    # test_record_click_usage -- which substitutes _index_dirs for a temp
    # fixture -- silently read the real tenant instead, losing every usage it
    # had just written. A dir we cannot label (a flat tenant, a test fixture)
    # counts as BOTH namespaces: "everywhere" is the truthful reading of a store
    # that does not separate them, and never "neither".
    return [(d, tuple(by_ns.get(d) or (NS_DRAFT, NS_LIVE))) for d in dirs]


# ── (a) DATA dimension — Baserow dependency graph ────────────────

def field_meta(field_id: int):
    """(name, type_model, table_id, table_name, primary) for one field, or None."""
    conn = pg_connect()
    try:
        cur = conn.cursor()
        cur.execute("""
            SELECT f.name, ct.model, f.table_id, t.name, f."primary"
            FROM database_field f
            JOIN django_content_type ct ON ct.id = f.content_type_id
            JOIN database_table t ON t.id = f.table_id
            WHERE f.id = %s
        """, (field_id,))
        return cur.fetchone()
    finally:
        conn.close()


def field_row(fid, name, model, tbl_id, tbl_name, via_id, via_name, broken=None):
    """Shape one related-field row for the data dimension."""
    return {
        "field_id":   fid,
        "field_key":  f"field_{fid}" if fid is not None else None,
        "name":       name if name is not None else (broken or "(unknown)"),
        "type":       model,
        "table_id":   tbl_id,
        "table_name": tbl_name,
        "via":        ({"field_id": via_id, "name": via_name} if via_id else None),
        "broken":     bool(broken) if fid is None else False,
    }


def data_dependencies(field_id: int):
    """Query the Baserow dependency graph for both directions + link info.
    Dedups (field, via) pairs and drops self-edges. Returns
    {used_by:[…], references:[…], link:{…}|None}."""
    conn = pg_connect()
    try:
        cur = conn.cursor()

        # used_by: fields whose value depends on X (dependency_id = X)
        cur.execute("""
            SELECT fa.id, fa.name, ctA.model, fa.table_id, ta.name, d.via_id, fv.name
            FROM database_fielddependency d
            JOIN database_field fa ON fa.id = d.dependant_id AND fa.trashed = false
            JOIN django_content_type ctA ON ctA.id = fa.content_type_id
            JOIN database_table ta ON ta.id = fa.table_id AND ta.trashed = false
            LEFT JOIN database_field fv ON fv.id = d.via_id AND fv.trashed = false
            WHERE d.dependency_id = %s AND fa.id <> %s
            ORDER BY fa.table_id, fa."order" NULLS LAST, fa.id
        """, (field_id, field_id))
        used_by, seen = [], set()
        for fid, name, model, tbl_id, tbl_name, via_id, via_name in cur.fetchall():
            key = (fid, via_id)
            if key in seen:
                continue
            seen.add(key)
            used_by.append(field_row(fid, name, model, tbl_id, tbl_name, via_id, via_name))

        # references: fields X is computed from (dependant_id = X). NULL
        # dependency_id = a broken reference (name kept by Baserow).
        cur.execute("""
            SELECT d.dependency_id, fb.name, ctB.model, fb.table_id, tb.name,
                   d.via_id, fvb.name, d.broken_reference_field_name
            FROM database_fielddependency d
            LEFT JOIN database_field fb ON fb.id = d.dependency_id AND fb.trashed = false
            LEFT JOIN django_content_type ctB ON ctB.id = fb.content_type_id
            LEFT JOIN database_table tb ON tb.id = fb.table_id AND tb.trashed = false
            LEFT JOIN database_field fvb ON fvb.id = d.via_id AND fvb.trashed = false
            WHERE d.dependant_id = %s
            ORDER BY fb.table_id NULLS LAST, fb."order" NULLS LAST, d.dependency_id
        """, (field_id,))
        references, seen = [], set()
        for dep_id, name, model, tbl_id, tbl_name, via_id, via_name, broken in cur.fetchall():
            if dep_id is None and not broken:
                continue
            key = (dep_id, via_id, broken)
            if key in seen:
                continue
            seen.add(key)
            references.append(field_row(dep_id, name, model, tbl_id, tbl_name, via_id, via_name, broken))

        # link target (if X is a link_row field)
        link = None
        cur.execute("""
            SELECT lr.link_row_table_id, lt.name, lr.link_row_related_field_id, rf.name
            FROM database_linkrowfield lr
            LEFT JOIN database_table lt ON lt.id = lr.link_row_table_id
            LEFT JOIN database_field rf ON rf.id = lr.link_row_related_field_id AND rf.trashed = false
            WHERE lr.field_ptr_id = %s
        """, (field_id,))
        lrow = cur.fetchone()
        if lrow:
            link = {
                "target_table_id":   lrow[0],
                "target_table_name": lrow[1],
                "related_field": ({"field_id": lrow[2], "name": lrow[3]} if lrow[2] else None),
            }

        return {"used_by": used_by, "references": references, "link": link}
    finally:
        conn.close()


def cross_table_dependants(field_id: int, table_id: int, exclude_ids=()):
    """Transitive dependant closure of a field over Baserow's own
    database_fielddependency graph (followed through both dependency_id and
    via_id edges), reduced to LIVE fields OUTSIDE the field's table.

    Two consumers share this ONE implementation (moved here from
    router_rawdata_convert in the T89 follow-up):
      - router_rawdata_convert (T89 S5/S6): Baserow 2.2.2's update collector
        re-runs via-path UPDATE statements generated against the OLD typing,
        so a cross-table chain over a converted relation crashes the field
        PATCH server-side (`jsonb_array_elements(text) does not exist` --
        2026-07-11 empirics, field 8797). Any hit here therefore BLOCKS the
        relational type conversions. Same-table chains are safe.
      - router_rawdata_deps: the "Show dependencies" modal surfaces the SAME
        closure, so the "conversion is blocked / these chains would break"
        risk is visible while browsing, not only on Save.

    exclude_ids: extra field ids dropped from the result (e.g. a link field's
    reverse field, which disappears with the conversion anyway). Entries carry
    the content-type model as "type" so the modal can render type icons; the
    conversion guard only reads "name"/"table"."""
    conn = pg_connect()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(
                """
                WITH RECURSIVE closure(fid) AS (
                    SELECT %s::int
                    UNION
                    SELECT fd.dependant_id
                    FROM database_fielddependency fd
                    JOIN closure c ON fd.dependency_id = c.fid OR fd.via_id = c.fid
                )
                SELECT DISTINCT d.id, d.name, ct.model, d.table_id, t.name
                FROM closure c
                JOIN database_field d ON d.id = c.fid
                JOIN django_content_type ct ON ct.id = d.content_type_id
                JOIN database_table t ON t.id = d.table_id
                WHERE d.trashed = false AND d.table_id <> %s AND d.id <> ALL(%s)
                ORDER BY t.name, d.name
                """,
                (int(field_id), int(table_id),
                 [int(field_id)] + [int(i) for i in exclude_ids if i]),
            )
            return [{"id": r[0], "name": r[1], "type": r[2],
                     "table_id": r[3], "table": r[4]}
                    for r in cur.fetchall()]
    finally:
        conn.close()


# ── (b) CONFIG dimension — reverse index over panel configs ─────

# Path-key tokens -> human "kind" label (strong signals win regardless of depth)
_KIND_TOKENS = [
    ({"colorRules"},                                                          "Color rule"),
    ({"fieldFormats"},                                                        "Format"),
    ({"columns", "colOrder", "visibleFields", "colHidden", "colLocked",
      "colWidths", "colLabels"},                                             "Column"),
    ({"conditions", "developerFilter", "userFilter", "filters",
      "quickFilters"},                                                       "Filter"),
    ({"sort", "setupSort"},                                                   "Sort"),
    ({"group", "grouping"},                                                   "Group"),
    ({"x", "y", "y2"},                                                        "Chart axis"),
    ({"lines"},                                                               "Card field"),
    ({"photoFieldId"},                                                        "Card photo"),
    ({"stackFieldId"},                                                        "Kanban stack"),
    ({"tabs"},                                                                "Tab"),
]

_FIELD_KEY_RE = re.compile(r"^field_\d+$")

# Keys whose VALUE is a table id in panel configs (string or number — see
# header caveat). databaseId deliberately excluded (Baserow app, not table).
_TABLE_KEYS = {"tableId", "linkRowTableId", "link_row_table_id", "targetTableId"}


def _kind_for_path(path):
    """Resolve a usage 'kind' from the key path to a field_XXXX occurrence.
    Specific tokens win; a *FieldId / fieldId leaf is the weak fallback."""
    # T947: a conditional-visibility rule lives under visibleWhen.conditions[],
    # in both dialects (the pre-T947 flat one and the condition TREE). The token
    # loop below walks the path from the DEEPEST key outwards, so the generic
    # "conditions" would claim it and report a Filter -- which sends whoever is
    # deleting the field to the view filters, while the thing that actually
    # breaks is a form field that quietly stops appearing. The outer key wins.
    if "visibleWhen" in path:
        return "Visibility rule"
    for token in reversed(path):
        for toks, label in _KIND_TOKENS:
            if token in toks:
                return label
    if "tabs" in path:
        return "Tab"
    if "linked" in path:
        return "Linked source"
    for token in reversed(path):
        if isinstance(token, str) and (token == "fieldId" or token.endswith("FieldId")):
            return "Field"
    return "Reference"


def _table_kind(key, path):
    """Usage 'kind' for a table-id occurrence."""
    if key == "linkRowTableId" or "linked" in path:
        return "Linked source"
    return "Data source"


# T1052: a widget's column REGISTRY is not a list of the fields it uses.
# `columns` carries an entry for EVERY field of the widget's source table (northwind
# empirics 2026-08-17: 102 of 110 entries were a bare {"visible": false} on one
# page widget, 211 of 213 on another), `colOrder` mirrors that same registry as
# pure ordering, and a `colWidths` entry outlives the column that was resized
# (117 of 511 widths sit on a now-hidden column). Counting all three made "Used
# in the panel" a property of the TABLE rather than of the field: every field of
# Rejestr czasu pracy reported the SAME 9 places, so the one field that really
# was used looked no different from the 108 that were not -- worse than no list
# at all in front of a delete button. Only a column the widget actually RENDERS
# counts here; a hidden column that ALSO carries a filter, colour rule or format
# still surfaces through that token, so nothing that can break is lost.
_COLUMN_REGISTRY_KEYS = {"columns", "colOrder", "colWidths"}


def _hidden_cols(node):
    """field_XXXX keys this node's column registry marks visible: false.
    Empty when there is no `columns` map -- fail OPEN (keep counting) rather
    than hide a reference we cannot judge."""
    cols = node.get("columns")
    if not isinstance(cols, dict):
        return ()
    return {k for k, v in cols.items()
            if isinstance(k, str) and _FIELD_KEY_RE.match(k)
            and isinstance(v, dict) and v.get("visible") is False}


def _collect_registry(key, value, path, hidden, fields, tables):
    """The `columns` / `colOrder` / `colWidths` subtree of ONE widget: register
    only field keys whose column is actually rendered. Values are still walked
    in full, so a future shape nested under a column entry is never silently
    dropped."""
    if key == "colOrder":
        return                          # flat ordering registry, ids only
    if not isinstance(value, dict):
        _collect_all(value, path, fields, tables)
        return
    for k, v in value.items():
        if isinstance(k, str) and _FIELD_KEY_RE.match(k) and k not in hidden:
            fields.setdefault(k, set()).add(_kind_for_path(path + [k]))
        _collect_all(v, path + [k], fields, tables)


def _collect_all(node, path, fields, tables):
    """ONE traversal of a config node: every field_XXXX token (dict KEY or
    exact string VALUE) -> fields[field_key] kind set; every table id under a
    _TABLE_KEYS key -> tables[int_id] kind set. Exact-token match (field ids
    are globally unique + D3-keyed) => zero false positives. The one exception
    is the column registry, which lists fields it does not use -- see
    _collect_registry."""
    if isinstance(node, dict):
        hidden = _hidden_cols(node)
        for k, v in node.items():
            if k in _COLUMN_REGISTRY_KEYS:
                _collect_registry(k, v, path + [k], hidden, fields, tables)
                continue
            if isinstance(k, str) and _FIELD_KEY_RE.match(k):
                fields.setdefault(k, set()).add(_kind_for_path(path + [k]))
            if k in _TABLE_KEYS:
                tid = _int_or_none(v)
                if tid is not None:
                    tables.setdefault(tid, set()).add(_table_kind(k, path))
            _collect_all(v, path + [k], fields, tables)
    elif isinstance(node, list):
        for item in node:
            if isinstance(item, str) and _FIELD_KEY_RE.match(item):
                fields.setdefault(item, set()).add(_kind_for_path(path))
            else:
                _collect_all(item, path, fields, tables)
    elif isinstance(node, str):
        if _FIELD_KEY_RE.match(node):
            fields.setdefault(node, set()).add(_kind_for_path(path))


def sidebar_page_map(tenant_id):
    """pageId -> {section, subsection} from sidebar_config/full_config.json.
    Fail-safe empty on any error (config dimension still returns, just without
    sidebar localisation).

    T1084 S4: the built-in pages (home, default) are added too, because callers
    read an ABSENT entry as "this page hangs off no sidebar entry" and the S1
    filter then drops its usages entirely. Those two are reachable BY DESIGN
    without a nav entry -- `home` is what "/" resolves to -- so treating them
    like an orphan would silently hide real usages the moment anyone puts a
    widget on the start page. setdefault, never overwrite: if a tenant DOES
    give one of them a real sidebar entry, that entry's section wins."""
    out = {}
    # draft+live union (live applied last -> wins for a page present in both); for
    # flat Northwind the two namespaces collapse to a single file.
    for d in _index_dirs(tenant_id, "sidebar_config"):
        cfg = _safe_load_json(os.path.join(d, "full_config.json"))
        if not isinstance(cfg, dict):
            continue
        for sec in cfg.get("sections", []) or []:
            sec_label = sec.get("label") or sec.get("id")
            for sub in sec.get("subs", []) or []:
                sid = sub.get("id")
                if sid:
                    out[sid] = {"section": sec_label, "subsection": sub.get("label") or sid}
    for pid, label in BUILTIN_PAGE_LABELS.items():
        # subsection carries the label: _emit reads it as the row's display name,
        # so the row reads "Home" rather than a bare id.
        out.setdefault(pid, {"section": None, "subsection": label})
    return out


def tenant_table_names(tenant_id):
    """tableId -> name across ALL the tenant's bases (record_*/raw_view labels).
    T38-S3: the dependency-graph scope is the union of tables over every base the
    tenant owns (tenant_app_ids), not just the primary. The {id: name} contract is
    unchanged; a single-base tenant gets exactly the same map as before."""
    app_ids = tenant_app_ids(tenant_id)
    if not app_ids:
        return {}
    conn = pg_connect()
    try:
        cur = conn.cursor()
        cur.execute(
            "SELECT id, name FROM database_table WHERE database_id = ANY(%s) AND trashed = false",
            (app_ids,))
        return {r[0]: r[1] for r in cur.fetchall()}
    except Exception:
        swallow('dependencies.tenant_table_names')
        return {}
    finally:
        conn.close()


# Dirs whose .json files feed the index (relative to tenant data root).
_CONFIG_DIRS = ("page_configs", "record_layouts", "record_forms",
                "record_miniatures", "raw_views")


def _config_signature(tenant_id):
    """Cheap change detector: (path, mtime_ns, size) of every relevant config
    file + the sidebar config (page labels live there). Any add / remove /
    touch flips the tuple -> index rebuild. ~tens of stats per call."""
    sig = []
    # Stat exactly the dirs _build_index scans (draft+live per namespaced subdir,
    # flat raw_views) so the cache invalidates on any draft OR live change.
    for sub in _CONFIG_DIRS:
        for d in _index_dirs(tenant_id, sub):
            try:
                with os.scandir(d) as it:
                    for e in it:
                        if e.name.endswith(".json"):
                            try:
                                st = e.stat()
                                sig.append((e.path, st.st_mtime_ns, st.st_size))
                            except OSError:
                                pass
            except OSError:
                pass
    for d in _index_dirs(tenant_id, "sidebar_config"):
        sb = os.path.join(d, "full_config.json")
        try:
            st = os.stat(sb)
            sig.append((sb, st.st_mtime_ns, st.st_size))
        except OSError:
            pass
    return tuple(sorted(sig))


# ── T944: asset (record layout / form) reverse index ─────────────

# Config keys whose STRING value pins a record layout or form ("asset").
# recordSectionId is deliberately NOT an asset of its own: a section pin only
# means anything next to a recordLayoutId sibling in the same widget config,
# so it rides along on the layout's usage entry ("pinned_sections").
_ASSET_KIND = {
    "recordLayoutId":   "Record layout",
    "addFormId":        "Create form",
    "publicLinkFormId": "Public link form",
    "formId":           "Button form",    # button action {kind:'form'} (T902)
}

# The seeded per-table default layout carries the LITERAL id `rl_default`
# (recordlayout_schema.py) -- ten tables share it in northwind alone, so this id is
# NOT unique and its pins cannot be attributed to one table from config alone
# (the pin's table is resolved at runtime from the widget's data context).
# table_asset_usages marks such shared ids instead of pretending; the root fix
# (mint unique ids in the seeder + remint existing + rewrite pins) is its own
# ticket.
_ASSET_ID_RE = re.compile(r"^(?:rl|fm)_[A-Za-z0-9]+$")

# Keys naming the table a widget shows. Used ONLY within one widget unit (see
# _widget_tables) -- walking further up would pick the HOST's table, which is a
# different table for a linked view, and that mistake is exactly what made the
# nearest-ancestor guess unusable.
_WIDGET_TABLE_KEYS = ("tableId", "table_id", "linkedTableId", "sourceTableId")


def _widget_tables(node):
    """T944 (the maintainer 2026-08-08): the table ids named ANYWHERE inside one widget
    unit. A pin like `recordLayoutId: rl_default` means "the default layout of
    the table THIS widget shows", so the widget's own table is what makes such
    a pin attributable. Measured on live northwind configs: all 28 rl_default pins
    resolve to exactly one table this way (no ambiguity), while a
    nearest-ancestor walk returned the host table for linked views."""
    out, stack = set(), [node]
    while stack:
        n = stack.pop()
        if isinstance(n, dict):
            for k, v in n.items():
                if k in _WIDGET_TABLE_KEYS and isinstance(v, (int, str)):
                    tid = _int_or_none(v)
                    if tid is not None:
                        out.add(tid)
                stack.append(v)
        elif isinstance(n, list):
            stack.extend(n)
    return out


def _collect_assets(item, out, skip_self_key=None):
    """T944: ONE walk of a config item (page config / record layout / form /
    miniature / raw view) collecting every asset pin into
    out[asset_id] = [pin, ...] where each pin is
    {kind, loc, sec, host, wtabs} (accumulator-style so draft+live calls on the
    same logical item append into one list; emit-time grouping folds them).

    Location context is tracked on the way down, mirroring the schema facts
    _layout_locations / _page_locations document (T259 S1 / T946): a section's
    label is header.title -- a SIBLING of the body holding the widgets -- and
    page views wrap their sections one level higher. Noise control matches
    _page_locations: the view part joins only on multi-view pages, and a lone
    untitled section contributes nothing. A "widget" here is any nested dict
    carrying a dict `config` (record-layout composer values, page layout
    entries and full_bleed body.widget alike); a button (`buttonId`)
    contributes its label the same way, so a form pinned on a section-header
    button reads "<section> > <button label>". Widget labels come from the
    shared _widget_label (T946).

    skip_self_key: the item's OWN id key at its top level (a form's `formId`)
    -- a definition, not a usage. Only `formId` is both a definition and a
    pin key; layout / miniature id keys never collide with _ASSET_KIND.
    Fail-safe per item: the index build must never fail on one odd file."""
    n_views = len(item.get("views")) if isinstance(item.get("views"), list) else 0

    def _hit(aid, kind, ctx, sec_pin, vid=None, sid=None, wtabs=None):
        # One record PER PIN (not an aggregate): a single item can pin the same
        # sentinel id in several widgets showing DIFFERENT tables, and merging
        # them would pair one widget's location with another's table. Grouping
        # happens at emit time, keyed by the pin's own widget tables.
        out.setdefault(aid, []).append({
            "kind":   kind,
            "loc":    " › ".join(dict.fromkeys(p for p in ctx if p)),
            "sec":    sec_pin if isinstance(sec_pin, str) and sec_pin else None,
            "host":   (vid or "", sid) if isinstance(sid, str) and sid else None,
            "wtabs":  frozenset(wtabs or ()),
        })

    def _walk(node, ctx, depth, in_widget, vid=None, sid=None, wtabs=None):
        if isinstance(node, dict):
            if not in_widget and depth > 0:
                if isinstance(node.get("config"), dict):
                    ctx = ctx + [_widget_label(node)]
                    in_widget = True
                    # One scan per widget unit (not per pin): the tables this
                    # widget shows, which is what makes a sentinel pin
                    # attributable to a table.
                    wtabs = _widget_tables(node)
                elif "buttonId" in node:
                    bl = node.get("label")
                    ctx = ctx + [bl.strip() if isinstance(bl, str) and bl.strip() else "button"]
                    in_widget = True
            for k, v in node.items():
                if (k in _ASSET_KIND and isinstance(v, str) and _ASSET_ID_RE.match(v)
                        and not (depth == 0 and k == skip_self_key)):
                    sec_pin = node.get("recordSectionId") if k == "recordLayoutId" else None
                    _hit(v, _ASSET_KIND[k], ctx, sec_pin, vid, sid, wtabs)
                if k == "views" and depth == 0 and isinstance(v, list):
                    for vi, view in enumerate(v):
                        if isinstance(view, dict):
                            vl = view.get("label")
                            vl = vl.strip() if isinstance(vl, str) else ""
                            vpart = (vl or f"View {vi + 1}") if n_views > 1 else ""
                            nvid = view.get("id") if isinstance(view.get("id"), str) else None
                            _walk(view, ctx + [vpart], depth + 1, in_widget, nvid, None, wtabs)
                    continue
                if k == "sections" and not in_widget and isinstance(v, list):
                    secs = [s for s in v if isinstance(s, dict)]
                    lone = len(secs) == 1
                    for i, sec in enumerate(v):
                        if not isinstance(sec, dict):
                            continue
                        hdr = sec.get("header")
                        title = hdr.get("title") if isinstance(hdr, dict) else None
                        title = title.strip() if isinstance(title, str) else ""
                        spart = title or ("" if lone else f"Section {i + 1}")
                        # host section id: the section the pin sits in. Page
                        # sections (under a view) feed the T230 page reveal;
                        # an item's own sections feed the Designer's
                        # open-at-section (T248). Both are reveal targets.
                        nsid = sec.get("id") if isinstance(sec.get("id"), str) else sid
                        _walk(sec, ctx + [spart], depth + 1, in_widget, vid, nsid, wtabs)
                    continue
                if k == "headerWidgets" and not in_widget:
                    _walk(v, ctx + ["Header"], depth + 1, in_widget, vid, sid, wtabs)
                    continue
                _walk(v, ctx, depth + 1, in_widget, vid, sid, wtabs)
        elif isinstance(node, list):
            for x in node:
                _walk(x, ctx, depth + 1, in_widget, vid, sid, wtabs)

    try:
        _walk(item, [], 0, False, None, None, None)
    except Exception:
        # Fail-safe per item: one odd file must not break the whole index
        # build. But a bug in the walk USED to hide here silently and lose
        # every pin after the raise (a stale `slot[...]` line survived a
        # refactor and cost the form badges, T944 2026-08-08) -- so record it
        # loudly enough to be findable instead of vanishing.
        logging.exception("dependency asset walk failed for one config item")


def _build_index(tenant_id):
    """One pass over every config file -> (field_index, table_index,
    asset_index). Usage entries keep the exact D3 per-field shape: page_configs
    => one entry per page (localised in the sidebar); record_layouts/forms/
    miniatures => one entry per named item, labelled by its table; raw_views =>
    per view. T944: asset_index maps a record-layout / form id ("rl_*"/"fm_*")
    to the same entry shape, with "locations" ("page > section > widget"),
    optional "pinned_sections" (recordSectionId riding on a layout pin) and --
    on item-bound entries -- "item_id", so a pin found INSIDE the asset itself
    can be recognised (and dropped from delete impact) downstream."""
    field_index, table_index, asset_index = {}, {}, {}
    asset_owners = {}   # T944: asset id -> set of table names whose collections define it
    page_map = sidebar_page_map(tenant_id)
    table_names = tenant_table_names(tenant_id)

    def _emit(meta, fields, tables, locs=None, assets=None, kind_locs=None, ns_by_field=None):
        # T259 S1: locs (field_key -> set of human location strings) rides
        # along as "locations" on FIELD entries only -- additive, absent for
        # sources without a location concept (raw views / forms). T946 moved
        # pages OUT of that list: they carry locations now.
        for fk in sorted(fields):
            entry = {**meta, "kinds": sorted(fields[fk])}
            if locs and locs.get(fk):
                entry["locations"] = sorted(locs[fk])
            # T1281: additive. `kinds` and `locations` keep their exact shape,
            # so delete-impact and the Dependencies modal are untouched; only a
            # reader that must say "THIS kind, at THIS place" looks here.
            # T1282: draft / live / both. Additive like kind_locations.
            if ns_by_field and ns_by_field.get(fk):
                entry["namespaces"] = sorted(ns_by_field[fk])
            if kind_locs and kind_locs.get(fk):
                entry["kind_locations"] = [
                    {"loc": loc, "kind": kind, "section_id": sec, "view_id": view}
                    for loc, kind, sec, view in sorted(
                        kind_locs[fk], key=lambda p: tuple(x or "" for x in p))
                ]
            field_index.setdefault(fk, []).append(entry)
        for tid in sorted(tables):
            table_index.setdefault(tid, []).append({**meta, "kinds": sorted(tables[tid])})
        # T944: asset pins -> asset_index. Pins of one id inside one item are
        # grouped by the TABLES THEIR WIDGET SHOWS, so a sentinel id pinned in
        # several widgets of the same item yields one entry per table set, each
        # carrying only its own locations (mixing them would attribute one
        # widget's place to another widget's table).
        for aid in sorted(assets or {}):
            groups = {}
            for pin in assets[aid]:
                groups.setdefault(pin["wtabs"], []).append(pin)
            for wtabs in sorted(groups, key=lambda s: sorted(s)):
                pins = groups[wtabs]
                entry = {**meta, "kinds": sorted({p["kind"] for p in pins})}
                locs = sorted({p["loc"] for p in pins if p["loc"]})
                if locs:
                    entry["locations"] = locs
                secs = sorted({p["sec"] for p in pins if p["sec"]})
                if secs:
                    entry["pinned_sections"] = secs
                hosts = sorted({p["host"] for p in pins if p["host"]})
                if hosts:
                    entry["host_sections"] = [
                        {"view_id": v or None, "section_id": s} for v, s in hosts
                    ]
                if wtabs:
                    entry["widget_tables"] = sorted(wtabs)
                asset_index.setdefault(aid, []).append(entry)

    # page_configs: one entry per page. A page present in both draft and live is
    # the SAME logical page -> merge its field usages across the namespaces (union)
    # and emit once. (For flat Northwind _index_dirs yields a single dir.)
    pdirs = _index_dirs(tenant_id, "page_configs")
    page_files = sorted({fn for d in pdirs for fn in _safe_listdir(d) if fn.endswith(".json")})
    for fn in page_files:
        page_id = fn[:-5]
        fields, tables, locs, assets = {}, {}, {}, {}
        kind_locs = {}          # T1281: which kind is at which place
        ns_by_field = {}        # T1282: and which namespace it is broken in
        for d, dns in _index_dirs_ns(tenant_id, "page_configs"):
            cfg = _safe_load_json(os.path.join(d, fn))
            if cfg is not None:
                # T1282: collect into a SCRATCH map first, so we can tell which
                # namespace this file contributed, then fold it into the union.
                # Reading straight into `fields` would union it away, which is
                # exactly the information the maintainer needs back.
                here = {}
                _collect_all(cfg, [], here, tables)
                for fk, ks in here.items():
                    fields.setdefault(fk, set()).update(ks)
                    ns_by_field.setdefault(fk, set()).update(dns)
                # T946: locations merge across draft+live as a union, exactly
                # like kinds -- a widget may exist in one namespace only and
                # both namespaces count as "in use".
                _plocs, _pkl = _page_locations(cfg, table_names)
                for fk, ls in _plocs.items():
                    locs.setdefault(fk, set()).update(ls)
                for fk, ps in _pkl.items():
                    kind_locs.setdefault(fk, set()).update(ps)
                # T944: asset pins (record layout / form ids) the same way.
                if isinstance(cfg, dict):
                    _collect_assets(cfg, assets)
        if fields or tables or assets:
            meta = page_map.get(page_id, {})
            # T946: in_menu separates "no location info" from "this page hangs
            # off no sidebar entry at all". Empirics 2026-08-07 (northwind): 4 of 35
            # page files are such orphans -- pg_mapping.json cannot rescue them
            # (zero of its 67 legacy ids appear as a sidebar sub), so the UI has
            # to say so rather than print a bare id and look broken.
            _emit({
                "source":     "page",
                "page_id":    page_id,
                "section":    meta.get("section"),
                "subsection": meta.get("subsection"),
                "label":      meta.get("subsection") or page_id,
                "in_menu":    bool(meta),
            }, fields, tables, locs, assets, kind_locs, ns_by_field)

    # record_layouts / forms / miniatures: one entry per named item. The same
    # logical item can live in both draft and live (same {tableId}.json, same item
    # id) -> merge its field usages across the namespaces and emit once, keyed by
    # item id (or name). (For flat Northwind _index_dirs yields a single dir.)
    for source, dirname, coll, idk in (
        ("record_layout",    "record_layouts",    "layouts",    "layoutId"),
        ("record_form",      "record_forms",      "forms",      "formId"),
        ("record_miniature", "record_miniatures", "miniatures", "miniatureId"),
    ):
        ddirs_ns = _index_dirs_ns(tenant_id, dirname)
        ddirs = [d for d, _ in ddirs_ns]
        item_files = sorted({fn for d in ddirs for fn in _safe_listdir(d) if fn.endswith(".json")})
        for fn in item_files:
            tid = _int_or_none(fn[:-5])
            tname = table_names.get(tid)
            merged = {}             # item key -> {"label", "fields", "tables"}
            click_pins = set()      # T1009 S6: root clickLayoutId (layouts only)
            for d, dns in ddirs_ns:
                cfg = _safe_load_json(os.path.join(d, fn))
                if not isinstance(cfg, dict):
                    continue
                if source == "record_layout":
                    # T1009 S6: the per-table ROW-CLICK pin is a usage like any
                    # other pin, and has to be one -- a dangling pin is
                    # deliberately never auto-cleared (that would turn "missing"
                    # into "never set" and silently kill the click, the T913
                    # failure), so the delete confirm must be able to say "Row
                    # click" among the places that break. It lives on the
                    # envelope ROOT, which the item walk below never visits.
                    _cp = cfg.get("clickLayoutId")
                    if isinstance(_cp, str) and _cp.strip():
                        click_pins.add(_cp.strip())
                for it in (cfg.get(coll) or []):
                    if not isinstance(it, dict):
                        continue
                    key = it.get(idk) or it.get("name") or id(it)
                    # T944: which tables' collections DEFINE this asset id.
                    # More than one owner = the seeded shared-id class
                    # (rl_default); table_asset_usages flags those instead of
                    # attributing another table's pins here.
                    if source in ("record_layout", "record_form") and isinstance(key, str):
                        asset_owners.setdefault(key, set()).add(tname or f"Table {tid}")
                    slot = merged.setdefault(key, {
                        "label":  it.get("name") or it.get(idk) or "(unnamed)",
                        "fields": {}, "tables": {}, "locs": {}, "assets": {},
                    })
                    # T1282: same scratch-then-fold as the page loop -- the union
                    # is still what `fields` holds, but we keep WHICH namespace
                    # contributed, which is the difference between "fix it" and
                    # "publish it".
                    _here = {}
                    _collect_all(it, [], _here, slot["tables"])
                    for _fk, _ks in _here.items():
                        slot["fields"].setdefault(_fk, set()).update(_ks)
                        slot.setdefault("ns", {}).setdefault(_fk, set()).update(dns)
                    # T944: asset pins inside this item (a layout's linked view
                    # pinning another layout, a button action pinning a form).
                    # The item's own id key at its top level is a definition,
                    # never a usage.
                    _collect_assets(it, slot["assets"], skip_self_key=idk)
                    # T259 S1: record layouts additionally get a human
                    # location per field ("<section> › <widget>") so the
                    # Dependencies modal can say WHERE inside the layout a
                    # reference lives. Draft+live merge = union, like kinds.
                    if source == "record_layout":
                        _llocs, _lkl = _layout_locations(it, table_names)
                        for fk, ls in _llocs.items():
                            slot["locs"].setdefault(fk, set()).update(ls)
                        for fk, ps in _lkl.items():
                            slot.setdefault("kind_locs", {}).setdefault(fk, set()).update(ps)
            for key, slot in merged.items():
                if slot["fields"] or slot["tables"] or slot["assets"]:
                    _emit({
                        "source":     source,
                        "table_id":   tid,
                        "table_name": tname,
                        "label":      slot["label"],
                        # T944: lets table_asset_usages drop a pin that lives
                        # INSIDE the asset it points at (self-usage).
                        "item_id":    key,
                    }, slot["fields"], slot["tables"], slot["locs"], slot["assets"],
                       slot.get("kind_locs"), slot.get("ns"))
            for pin in sorted(click_pins):
                # widget_tables is set EXPLICITLY to this file's table. The pin
                # sits on the table's own envelope, so unlike a widget pin there
                # is nothing to infer -- and without it a sentinel id
                # (rl_default, shared across tables) would be counted as
                # `unattributed` on the one table that certainly owns it.
                _emit({
                    "source":     "record_click",
                    "table_id":   tid,
                    "table_name": tname,
                    "label":      "Row click",
                }, {}, {}, None, {pin: [{"kind": "Row click", "loc": "", "sec": "",
                                         "host": None, "wtabs": frozenset({tid} if tid is not None else ())}]})

    # raw_views: one entry per saved view (flat, never namespaced)
    rdir = raw_views_dir(tenant_id)
    for fn in sorted(_safe_listdir(rdir)):
        if not fn.endswith(".json"):
            continue
        cfg = _safe_load_json(os.path.join(rdir, fn))
        if not isinstance(cfg, dict):
            continue
        tid = _int_or_none(fn[:-5])
        tname = table_names.get(tid)
        for v in (cfg.get("views") or []):
            if not isinstance(v, dict):
                continue
            fields, tables, assets = {}, {}, {}
            _collect_all(v, [], fields, tables)
            _collect_assets(v, assets)
            if fields or tables or assets:
                _emit({
                    "source":     "raw_view",
                    "table_id":   tid,
                    "table_name": tname,
                    "label":      v.get("name") or "View",
                }, fields, tables, None, assets)

    return field_index, table_index, asset_index, asset_owners


_index_cache = ScopedTTLCache('dependencies_index', 3600, maxsize=500)   # T2448 p5: tenant_id -> {"sig", ...}; bounded, locked; the signature still decides freshness
_index_lock  = threading.Lock()


def _get_index(tenant_id):
    """mtime-cached reverse index for one tenant. Double-checked under a lock
    so concurrent first hits build once."""
    sig = _config_signature(tenant_id)
    ent = _index_cache.get(tenant_id)
    if ent and ent["sig"] == sig:
        return ent
    with _index_lock:
        ent = _index_cache.get(tenant_id)
        if ent and ent["sig"] == sig:
            return ent
        fields, tables, assets, owners = _build_index(tenant_id)
        ent = {"sig": sig, "fields": fields, "tables": tables, "assets": assets,
               "asset_owners": owners}
        return _index_cache.put(tenant_id, ent)


def scan_configs(tenant_id, field_key):
    """Every panel-config usage of one field_XXXX token (index lookup; the
    D3 per-field response shape is unchanged)."""
    return _get_index(tenant_id)["fields"].get(field_key, [])


def usage_reachable(u):
    """T1084: can a person GET to this usage from the panel? False for a usage
    that sits on a page hanging off no sidebar entry (in_menu False, T946):
    such a page cannot be opened, edited or deleted from any surface, so the
    row answers no question a reader can act on and it inflates every "used in
    N" count it enters. Only page usages carry in_menu at all -- every other
    source (raw view, record layout / form / miniature) passes through.

    ONE predicate, deliberately: T944 shipped this rule inline in
    table_asset_usages and T946 shipped the opposite for field dependencies a
    day apart. A second hand copy is exactly the drift T861 warns about.

    NOT applied at the index level: scan_configs -- the one entry point
    router_config_integrity imports -- and the raw index buckets the surfaces
    below read stay UNFILTERED, so the integrity scan still reaches orphan page
    files with broken references. Filtering is a presentation decision and
    belongs to the surfaces that answer "where will I see it"."""
    return not (u.get("source") == "page" and u.get("in_menu") is False)


def reachable_config_usages(usages):
    """usage_reachable over a list -- the shape every dependency surface
    renders."""
    return [u for u in (usages or []) if usage_reachable(u)]


def table_asset_usages(table_id: int, tenant_id):
    """T944: where-used summary for every record layout and form belonging to
    ONE table -- the data behind the "used in N" badges on the Forms / Layouts
    manager lists and the naming-the-places delete confirm. The table's asset
    ids come from its own collection files (draft+live union, same _index_dirs
    walk as the builder); usages are index lookups. A usage found INSIDE the
    asset itself (a layout whose own widget pins it) is dropped: it dies with
    the delete, so it carries no impact information. So is a usage on a page
    that hangs off NO sidebar entry (in_menu False, T946) -- the maintainer 2026-08-07:
    such a page cannot be opened, edited or deleted from any surface, so the
    pin is unactionable noise here; if the page ever returns to the menu with
    the asset gone, the T913 runtime answer (a dead pin opens nothing and says
    to re-pick) covers it. The raw index bucket keeps the complete list.
    Read-only.
    Returns {"assets": {asset_id: {kind, name, count, usages:[...],
    shared_id?}}}.

    SHARED IDS (the maintainer 2026-08-08). Record-layout ids are namespaced PER TABLE,
    not globally: resolveLayout() exact-matches a pinned id inside the layout
    collection OF THE WIDGET'S TABLE (utils/recordLayouts.js). The seeder gives
    every table's default layout the literal id `rl_default`
    (recordlayout_schema.py), so that one string is a de-facto sentinel --
    "this table's default" -- and each widget resolves it against whatever
    table IT shows. Pooling those pins under one key produced a false
    "used in 15" on one table's default layout.

    The fix is to ask the pin's OWN widget which table it shows
    (widget_tables, see _widget_tables): for a shared id we keep only the pins
    whose widget shows THIS table -- which is exactly what the runtime would
    resolve to this item. Pins whose widget names no table stay out of the
    count and are reported as `unattributed` so the number is never silently
    short. Unshared ids (everything you create and name yourself) are
    unaffected: their id identifies the item outright."""
    idx = _get_index(tenant_id)
    aidx = idx["assets"]
    owners_idx = idx.get("asset_owners") or {}
    out = {}
    fn = f"{int(table_id)}.json"
    for dirname, coll, idk, kind in (
        ("record_layouts", "layouts", "layoutId", "layout"),
        ("record_forms",   "forms",   "formId",   "form"),
    ):
        for d in _index_dirs(tenant_id, dirname):
            cfg = _safe_load_json(os.path.join(d, fn))
            if not isinstance(cfg, dict):
                continue
            for it in (cfg.get(coll) or []):
                if not isinstance(it, dict):
                    continue
                aid = it.get(idk)
                if not isinstance(aid, str) or not aid:
                    continue
                slot = out.setdefault(aid, {"kind": kind, "name": None, "usages": []})
                if not slot["name"] and isinstance(it.get("name"), str) and it["name"]:
                    slot["name"] = it["name"]
    for aid, slot in out.items():
        if not slot["name"]:
            slot["name"] = aid
        owners = sorted(owners_idx.get(aid) or [])
        shared = len(owners) > 1
        if shared:
            slot["shared_id"] = {"id": aid, "tables": owners}
        usages, unattributed = [], 0
        for u in aidx.get(aid, []):
            if u.get("item_id") == aid:
                continue
            if not usage_reachable(u):          # T1084: shared predicate
                continue
            if shared:
                # Sentinel id: keep only pins whose own widget shows THIS
                # table -- that is what the runtime resolves to this item.
                wt = u.get("widget_tables")
                if not wt:
                    unattributed += 1
                    continue
                if int(table_id) not in wt:
                    continue
            # the maintainer 2026-08-07 (T944 follow-up): a pin inside a record layout
            # answers "where is it STORED"; the question in the field is "where
            # will I SEE it". One transitive hop closes the gap: the in-menu
            # pages that pin THAT layout ride along as rendered_on ("Panel
            # pracownika" for a master-detail's detail layout). One index
            # lookup, no recursion -- deeper chains stay a click away via the
            # layout's own badge.
            if u.get("source") == "record_layout" and u.get("item_id"):
                pages = sorted({p.get("label") for p in aidx.get(u["item_id"], [])
                                if p.get("source") == "page"
                                and p.get("in_menu") is not False
                                and p.get("label")})
                if pages:
                    u = {**u, "rendered_on": pages}
            usages.append(u)
        slot["usages"] = usages
        slot["count"] = len(usages)
        if unattributed:
            slot["unattributed"] = unattributed
    return {"assets": out}


# ── EDEP: table-level overview ───────────────────────────────────

def orphan_config_refs(table_id: int, tenant_id):
    """T179 S3 (Layer B): panel-config references (filter / sort / conditional
    visibility / grouping / etc.) that point at a field which no longer exists,
    scoped to THIS table's own configs (raw views + record layouts / forms /
    miniatures; page configs are not table-bound, so excluded here). Reuses the
    mtime-cached reverse index; one query resolves which referenced field ids
    are dead. Returns [{field_key, field_id, usages:[{source, label, kinds}]}].
    The referenced field is deleted, so there is no live column to hang a header
    triangle on -- this is the list-only half of the broken-field feature."""
    fidx = _get_index(tenant_id)["fields"]          # field_key -> [usages]
    scoped = {}                                     # field_key -> [usages in this table]
    for fk, usages in fidx.items():
        hits = [u for u in usages if u.get("table_id") == table_id]
        if hits:
            scoped[fk] = hits
    ids = []
    for fk in scoped:
        try:
            ids.append(int(fk.split("_", 1)[1]))
        except (IndexError, ValueError):
            pass
    if not ids:
        return []
    conn = pg_connect()
    try:
        cur = conn.cursor()
        cur.execute("SELECT id FROM database_field WHERE trashed = false AND id = ANY(%s)", (ids,))
        live = {r[0] for r in cur.fetchall()}
    finally:
        conn.close()
    out = []
    for fk, hits in scoped.items():
        try:
            fid = int(fk.split("_", 1)[1])
        except (IndexError, ValueError):
            continue
        if fid in live:
            continue
        out.append({
            "field_key": fk,
            "field_id":  fid,
            "usages": [{"source": u.get("source"), "label": u.get("label"),
                        "table_id": u.get("table_id"), "kinds": u.get("kinds") or [],
                        "locations": u.get("locations") or []}   # T259 S1
                       for u in hits],
        })
    out.sort(key=lambda o: o["field_id"])
    return out


def table_dependencies(table_id: int, tenant_id):
    """Table-level dependency overview (Dependencies view + table-delete
    impact). Per-field usage is a SUMMARY only — counts via ONE grouped SQL
    over database_fielddependency (never N per-field queries) + index lookups;
    full detail stays on the per-field endpoint. Counts use DISTINCT dependant
    fields (a field depending via two links counts once — the honest number
    for a badge). Returns {fields, incoming_links, config}."""
    idx = _get_index(tenant_id)
    conn = pg_connect()
    try:
        cur = conn.cursor()
        # all live fields of the table, display order
        field_rows = field_catalog_with_primary(cur, table_id, every=True)   # T1347

        # used_by counts for ALL fields at once, split same/cross table;
        # self-edges excluded (mirrors data_dependencies).
        cur.execute("""
            SELECT d.dependency_id,
                   COUNT(DISTINCT fa.id) FILTER (WHERE fa.table_id = %s),
                   COUNT(DISTINCT fa.id) FILTER (WHERE fa.table_id <> %s)
            FROM database_fielddependency d
            JOIN database_field fx ON fx.id = d.dependency_id
            JOIN database_field fa ON fa.id = d.dependant_id
                 AND fa.trashed = false AND fa.id <> d.dependency_id
            JOIN database_table ta ON ta.id = fa.table_id AND ta.trashed = false
            WHERE fx.table_id = %s
            GROUP BY d.dependency_id
        """, (table_id, table_id, table_id))
        counts = {r[0]: (r[1] or 0, r[2] or 0) for r in cur.fetchall()}

        # incoming links: link_row fields ANYWHERE pointing at this table
        cur.execute("""
            SELECT f.id, f.name, f.table_id, t.name
            FROM database_linkrowfield lr
            JOIN database_field f ON f.id = lr.field_ptr_id AND f.trashed = false
            JOIN database_table t ON t.id = f.table_id AND t.trashed = false
            WHERE lr.link_row_table_id = %s
            ORDER BY t.name, f."order" NULLS LAST, f.id
        """, (table_id,))
        incoming = [{
            "field_id":   r[0],
            "field_key":  f"field_{r[0]}",
            "name":       r[1],
            "table_id":   r[2],
            "table_name": r[3],
            "same_table": r[2] == table_id,
        } for r in cur.fetchall()]

        # distinct CROSS-TABLE dependants over ALL fields of this table,
        # link_row excluded (those are listed separately as incoming_links;
        # they appear in the graph via link→primary edges) — the honest
        # "computed fields in other tables will break" number for the
        # table-delete impact preview. DISTINCT dependant => a field that
        # depends on two columns of this table counts once.
        cur.execute("""
            SELECT COUNT(DISTINCT fa.id)
            FROM database_fielddependency d
            JOIN database_field fx ON fx.id = d.dependency_id AND fx.table_id = %s
            JOIN database_field fa ON fa.id = d.dependant_id
                 AND fa.trashed = false AND fa.table_id <> %s
            JOIN django_content_type ct ON ct.id = fa.content_type_id
                 AND ct.model <> 'linkrowfield'
            JOIN database_table ta ON ta.id = fa.table_id AND ta.trashed = false
        """, (table_id, table_id))
        cross_dependants = cur.fetchone()[0] or 0

        # T179: DATA-broken fields -- Baserow keeps a dependency row with
        # broken_reference_field_name set when a formula / lookup / rollup /
        # count / link references a field that was deleted (the exact "invalid
        # field" the Airtable-style header triangle marks). One grouped scan
        # over this table's live fields; the last-known name(s) of the dead
        # target ride along for the tooltip. Rename-safe: straight from
        # Baserow's own dependency graph.
        cur.execute("""
            SELECT d.dependant_id,
                   array_agg(DISTINCT d.broken_reference_field_name)
            FROM database_fielddependency d
            JOIN database_field fa ON fa.id = d.dependant_id AND fa.trashed = false
            WHERE fa.table_id = %s AND d.broken_reference_field_name IS NOT NULL
            GROUP BY d.dependant_id
        """, (table_id,))
        broken_map = {r[0]: sorted(n for n in (r[1] or []) if n)
                      for r in cur.fetchall()}
    finally:
        conn.close()

    fields = []
    for fid, name, model, is_primary in field_rows:
        same, cross = counts.get(fid, (0, 0))
        # T1084: unreachable pages out -- config_count feeds a badge and the
        # delete-impact preview, both of which promise "places you can go".
        usages = reachable_config_usages(idx["fields"].get(f"field_{fid}", []))
        _broken_of = broken_map.get(fid, [])
        fields.append({
            "field_id":     fid,
            "field_key":    f"field_{fid}",
            "name":         name,
            "type":         model,
            "primary":      bool(is_primary),
            "broken":       bool(_broken_of),
            "broken_of":    _broken_of,
            "used_by_same":  same,
            "used_by_cross": cross,
            "config_count": len(usages),
            "config_kinds": sorted({k for u in usages for k in (u.get("kinds") or [])}),
        })

    return {
        "fields":           fields,
        "incoming_links":   incoming,
        "cross_dependants": cross_dependants,
        "config":           reachable_config_usages(idx["tables"].get(int(table_id), [])),  # T1084
        "orphan_config":    orphan_config_refs(table_id, tenant_id),   # T179 S3 (Layer B)
    }


# ── T259 S2: cleanup of cosmetic references to a deleted field ───

# Containers whose per-field entries are purely presentational column state
# (order / width / visibility / lock / label / per-column display config /
# value format). Stripping a DEAD field's entry from these can never change
# what renders -- the column does not exist. Semantic containers (filters,
# sort, grouping, chart axes, card lines, tabs, color rules) are deliberately
# NOT touched: removing those silently changes behaviour, so they stay listed
# under "Broken config references" until resolved by hand.
_CLEANUP_KEYS = {"columns", "colOrder", "visibleFields", "colHidden",
                 "colLocked", "colWidths", "colLabels", "fieldFormats"}


def _strip_dead_tokens(node, dead):
    """Remove entries for `dead` field keys from _CLEANUP_KEYS containers,
    anywhere in the tree: dict container -> dead KEYS dropped; list container
    -> dead STRING items dropped. List-of-dict containers are left alone
    (removing whole objects is beyond "cosmetic"). Mutates node; returns the
    number of entries removed."""
    removed = 0
    if isinstance(node, dict):
        for k in list(node.keys()):
            v = node[k]
            if k in _CLEANUP_KEYS and isinstance(v, dict):
                for fk in [x for x in list(v) if x in dead]:
                    del v[fk]
                    removed += 1
            elif k in _CLEANUP_KEYS and isinstance(v, list):
                kept = [x for x in v if not (isinstance(x, str) and x in dead)]
                removed += len(v) - len(kept)
                node[k] = kept
            else:
                removed += _strip_dead_tokens(v, dead)
    elif isinstance(node, list):
        for item in node:
            removed += _strip_dead_tokens(item, dead)
    return removed


def cleanup_orphan_refs(table_id: int, tenant_id, field_key: str):
    """T259 S2: strip every purely-cosmetic reference to ONE dead field from
    THIS table's own configs -- record layouts / forms / miniatures in BOTH
    namespaces plus the flat raw views (the same file set orphan_config_refs
    scans). Liveness guard mirrors orphan_config_refs (dead = no live row;
    trashed counts as dead), so the button can clean exactly what the list
    shows -- a later restore-from-trash merely loses cosmetic widths.
    Writing the LIVE namespace directly is a deliberate, narrow exception to
    "live is published-only" (T58): the stripped entries are proven dead and
    render nothing, so end-users cannot see a difference -- while a draft-only
    strip would keep the orphan listed (the index scans draft ∪ live) and make
    the cleanup look broken until the next publish. The rewrite bumps the
    files' mtime, so the cached reverse index refreshes on the next request.
    Returns {"removed": N, "files": ["<ns>/<subdir>/<file>", …]}."""
    if not _FIELD_KEY_RE.match(field_key or ""):
        raise ValueError("Invalid field key")
    fid = int(field_key.split("_", 1)[1])
    conn = pg_connect()
    try:
        cur = conn.cursor()
        cur.execute(
            "SELECT 1 FROM database_field WHERE trashed = false AND id = %s",
            (fid,))
        alive = cur.fetchone() is not None
    finally:
        conn.close()
    if alive:
        raise ValueError(
            "Field still exists -- refusing to strip a live field's config")
    dead = {field_key}
    removed, touched, seen = 0, [], set()
    dirs = []
    for sub in ("record_layouts", "record_forms", "record_miniatures",
                "raw_views"):
        dirs.extend(_index_dirs(tenant_id, sub))
    for d in dirs:
        if d in seen:
            continue
        seen.add(d)
        path = os.path.join(d, f"{table_id}.json")
        cfg = _safe_load_json(path)
        if cfg is None:
            continue
        n = _strip_dead_tokens(cfg, dead)
        if not n:
            continue
        write_json_atomic(path, cfg, ensure_ascii=False, indent=2)
        removed += n
        touched.append("/".join(path.split(os.sep)[-3:]))
    return {"removed": removed, "files": touched}
