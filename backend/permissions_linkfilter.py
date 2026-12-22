# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/permissions_linkfilter.py  (T101 / T111 / T868 / T948 / T1179 S3)
# The owner-set filter that narrows a record-link picker, in all the places it
# can be set, plus the resolution of its DYNAMIC values.
#
# Split out of permissions.py (T1179 S3). Two layers, AND-combined and never
# widening: a GLOBAL filter on the field (field_meta.linkFilter) and a LOCAL one
# per widget instance (canvas column, record-detail widget, create form, or a
# T868 filter dropdown). The local layer can only narrow the global one.
#
# The dynamic half (`_resolve_dynamic_filter_values` and friends) turns "a field
# of the source record" or "this record" into literals BEFORE the tree is
# compiled to SQL -- filters_sql never sees the dynamic variant, which is what
# keeps the compiler ignorant of request context.
import os
import json

from .schema_lookup import (link_meta_many as _link_meta_many,   # T1347
                            select_options_many as _select_options_many)   # T1486

from .permissions_common import refuse_unreadable   # T1422
from .tenant_paths import NS_LIVE
   # T1141: the v3 section cascade

from . import sql_ident as _sid   # T1347
from .permissions_common import (
    interface_namespace, _load_page_config, _find_widget, _field_meta_fields,
    _widget_column_maps_by_view, _find_section_by_id,
)
from .recordlayout_perms import _record_layout_widget, _layouts_in_scope, _forms_in_scope

def _link_filter_has_conditions(lf):
    return (isinstance(lf, dict) and isinstance(lf.get('conditions'), list)
            and len(lf.get('conditions')) > 0)

def _field_link_filter(table_id, field_col, tenant_id=None):
    """GLOBAL field-level record-link picker filter from the per-tenant
    field_meta overlay (T101): field_meta.fields[field_col].linkFilter. Returns
    a FilterControl-shaped dict carrying conditions, or None. This is the
    SUPERORDINATE layer (T101-S6, the maintainer 2026-07-02): a per-widget LOCAL filter
    may exist alongside it and is AND-combined on top -- it can only narrow
    this one, never replace or widen it (see link_filter_for_request)."""
    if not field_col or table_id is None:
        return None
    entry = _field_meta_fields(table_id, tenant_id).get(field_col)
    if not isinstance(entry, dict):
        return None
    lf = entry.get('linkFilter')
    return lf if _link_filter_has_conditions(lf) else None

def _placement_configs(current, page_id=None, widget_id=None,
                       table_id=None, layout_id=None, record_widget_id=None,
                       field_col=None, form_id=None, form_widget_id=None,
                       draft=0, view_id=None):
    """T2332: the config dict(s) of ONE placement of a link field, read from the
    server's own copy -- (surface, [config, ...]). Lifted out of
    _link_filter_local so that a second per-placement setting (the "+ New"
    override, add_linked_gate) resolves its placement through the SAME walk as
    the picker filter instead of a copy that would drift (the T101 failure).
    surface: 'form' | 'layout' | 'canvas' | None (nothing named / not found).
      form   -> record_forms[table].forms[form].widgets[fwid].config
      layout -> record_layouts[table].layouts[layout].widgets[rwid].config
      canvas -> every page_config column map entry of the widget for field_col;
                with view_id (T2334) only the map of THAT view -- when no map
                carries that id (a stale or invented id) every map stays in.
    An unreadable store refuses (refuse_unreadable), never reads as "no config"."""
    tenant_id = (current or {}).get('tenant_id')
    # create-form surface (T948). Form items carry the SAME widget zones as record
    # layouts (flat widgets / headerWidgets / sections[].body.widgets -- see
    # recordlayout_schema._iter_form_field_widgets), so _record_layout_widget is
    # the right lookup here too.
    if form_widget_id and table_id is not None:
        try:
            tid = int(table_id)
        except (TypeError, ValueError):
            return None, []
        from .tenant_paths import record_forms_dir
        from .recordlayout_schema import normalize_record_forms
        ns = interface_namespace(current, draft) if draft else NS_LIVE
        path = os.path.join(record_forms_dir(tenant_id, ns), '%d.json' % tid)
        if not os.path.exists(path):
            return None, []
        try:
            with open(path, encoding='utf-8') as f:
                cfg = normalize_record_forms(json.load(f), tid)
        except FileNotFoundError:
            return None, []   # vanished between the exists() check and the open
        except Exception:
            # T1422: `return None` here means "no link filter applies", which is
            # the widest possible answer -- the picker then offers every record
            # of the target table to every role. T1340 narrowed the two import
            # lines above for exactly this reason and left the read below with
            # the shape it was arguing against.
            refuse_unreadable('permissions_linkfilter._link_filter_local.forms',
                              tenant_id=tenant_id, tid=tid)
        out = []
        for form in _forms_in_scope(cfg.get('forms') or [], form_id):
            w = _record_layout_widget(form, form_widget_id)
            if isinstance(w, dict) and isinstance(w.get('config'), dict):
                out.append(w['config'])
        return 'form', out
    # record-detail surface
    if record_widget_id and table_id is not None:
        try:
            tid = int(table_id)
        except (TypeError, ValueError):
            return None, []
        from .tenant_paths import record_layouts_dir
        from .recordlayout_schema import normalize_record_layouts
        # T949: draft-aware, same rule as the create-form branch above and as
        # _link_filter_drop (T873). The designer edits the DRAFT layout and
        # renders a live picker for any field with editable:true, so reading
        # live here meant a filter set two clicks ago did nothing until Publish.
        # No fallback to live when the draft file is absent: that is exactly how
        # router_recordlayout.get_record_layouts answers (missing file -> the
        # default layout, never the published one), so the picker filters by the
        # layout the designer is actually looking at. interface_namespace is the
        # gate -- an end user cannot reach draft whatever the query says.
        ns = interface_namespace(current, draft) if draft else NS_LIVE
        path = os.path.join(record_layouts_dir(tenant_id, ns), '%d.json' % tid)
        if not os.path.exists(path):
            return None, []
        try:
            with open(path, encoding='utf-8') as f:
                cfg = normalize_record_layouts(json.load(f), tid)
        except FileNotFoundError:
            return None, []   # vanished between the exists() check and the open
        except Exception:
            refuse_unreadable('permissions_linkfilter._link_filter_local.layouts',
                              tenant_id=tenant_id, tid=tid)   # T1422
        layouts = cfg.get('layouts') or []
        # T937: every layout in scope contributes, AND-combined -- a local layer
        # may only narrow, so combining twins can never widen the candidate list.
        out = []
        for layout in _layouts_in_scope(layouts, layout_id):
            w = _record_layout_widget(layout, record_widget_id)
            if isinstance(w, dict) and isinstance(w.get('config'), dict):
                out.append(w['config'])
        return 'layout', out
    # canvas/table surface
    if page_id and widget_id and field_col:
        # T1154: draft-aware, the same rule and the same gate as the two branches
        # above and as _link_filter_drop (T873). Page-config WRITES always land in
        # draft, so a filter the designer set two clicks ago lives only there --
        # reading live here meant the picker answered from the published page
        # while the designer was looking at an unpublished one, with no third
        # state to tell the two apart. The namespace is given to THIS call rather
        # than to _load_page_config's default: the same loader serves role gates
        # and hidden-column resolution, where live-only is correct.
        # interface_namespace is the gate -- an end user cannot reach draft
        # whatever the query string says.
        ns = interface_namespace(current, draft) if draft else None
        cfg = _load_page_config(page_id, tenant_id, ns)
        if cfg is None:
            return None, []
        w = _find_widget(cfg, widget_id)
        if w is None:
            return None, []
        pairs = _widget_column_maps_by_view(w)
        if view_id:
            same = [p for p in pairs if p[0] is not None and str(p[0]) == str(view_id)]
            pairs = same or pairs   # T2334: unknown id -> all maps (the caller narrows)
        out = []
        for _vid, cmap in pairs:
            entry = cmap.get(field_col) if isinstance(cmap, dict) else None
            # A map with no entry for this field still counts as a placement
            # (it inherits everything) -- {} keeps it visible to add_linked_gate.
            out.append(entry if isinstance(entry, dict) else {})
        return 'canvas', out
    return None, []


def _link_filter_local(current, page_id=None, widget_id=None,
                       table_id=None, layout_id=None, record_widget_id=None,
                       field_col=None, form_id=None, form_widget_id=None,
                       draft=0):
    """PER-INSTANCE (local) record-link picker filter for one link_row field
    instance, or None. THREE surfaces:
      canvas/table  -> page_config widget columns[field_col].linkFilter
      record-detail -> record_layouts[table].layouts[layout].widgets[rwid].config.linkFilter
      create-form   -> record_forms[table].forms[form].widgets[fwid].config.linkFilter
    This is the LOCAL layer (T101-S6): it never replaces the global
    field_meta.linkFilter -- the two are AND-combined in
    link_filter_for_request, so a widget can only narrow the field default.

    T948 added the create-form surface: forms are a THIRD store (record_forms,
    router_recordform) that this resolver did not read at all, so a filter set on
    a form field was persisted and then ignored. T949 made the record-detail
    branch draft-aware too, on the same rule -- the designer edits a draft, so
    reading live there showed a filter the designer had not published yet.
    interface_namespace is the gate (a non-designer can never reach draft,
    whatever the query says).

    T1154 closes the last of the three: the canvas branch below used to read LIVE
    only, so a filter set on a table COLUMN did nothing until Publish while the
    popover already said "Filtered - 1". Measured on sandbox: the same config
    returned x-link-index-scope: static and all 16 candidates before publishing,
    'row' and the 2 correct ones after -- publishing was the only difference.
    All three surfaces now resolve the same way."""
    surface, cfgs = _placement_configs(
        current, page_id=page_id, widget_id=widget_id, table_id=table_id,
        layout_id=layout_id, record_widget_id=record_widget_id, field_col=field_col,
        form_id=form_id, form_widget_id=form_widget_id, draft=draft)
    out = None
    for c in cfgs:
        lf = c.get('linkFilter')
        if not _link_filter_has_conditions(lf):
            continue
        if surface == 'canvas':
            return lf   # first column map carrying a filter, as before T2332
        out = lf if out is None else _and_link_filters(out, lf)
    return out

def _widget_drop_entry(w, drop_id, fid_str, table_id=None):
    """T868: locate ONE runtime filter-dropdown definition on a widget by its
    id -- a `userDropdowns` entry (flat config, any top-level / config.views /
    config.envelope view's typeConfig) or, on a legacy section header, a
    `sectionFilters` entry. Same container walk as _widget_column_maps.
    fid_str (the numeric part of field_col) guards the lookup: the entry must
    be pinned to the SAME link field the request is resolving options for, so
    replaying another dropdown's id cannot smuggle in a filter written against
    a different target table.

    T1142: a SECTION's dropdowns are `userDropdowns` now, exactly like a
    widget's, and the table they are pinned to lives ONCE on the header as
    `filterTableId` instead of on every entry (D1: one source per section). The
    source guard therefore reads the entry first and falls back to the
    CONTAINER -- which keeps the check alive across both shapes. Getting this
    wrong is silent in the worst way: too loose and the guard stops protecting,
    too strict and it rejects every real entry and the options filter never
    applies (fail-closed, exactly the T871 failure).
    """
    if not isinstance(w, dict) or not drop_id:
        return None
    containers = []
    cfg = w.get('config')
    if isinstance(cfg, dict):
        containers.append(cfg)
    view_lists = []
    if isinstance(w.get('views'), list):
        view_lists.append(w['views'])
    if isinstance(cfg, dict):
        if isinstance(cfg.get('views'), list):
            view_lists.append(cfg['views'])
        env = cfg.get('envelope')
        if isinstance(env, dict) and isinstance(env.get('views'), list):
            view_lists.append(env['views'])
    for vl in view_lists:
        for v in vl:
            if isinstance(v, dict) and isinstance(v.get('typeConfig'), dict):
                containers.append(v['typeConfig'])
    for cont in containers:
        for key in ('userDropdowns', 'sectionFilters'):
            entries = cont.get(key)
            if not isinstance(entries, list):
                continue
            for entry in entries:
                if not isinstance(entry, dict):
                    continue
                if str(entry.get('id')) != str(drop_id):
                    continue
                # T871: the stored fieldId is a FIELD COL ('field_8970'), not a
                # bare numeric id -- comparing it against the bare id made this
                # guard reject every real entry (fail-closed: the filter silently
                # never applied). Normalise both sides instead.
                ent_fid = str(entry.get('fieldId') or '')
                if ent_fid.startswith('field_'):
                    ent_fid = ent_fid.split('_', 1)[1]
                if ent_fid != fid_str:
                    return None
                # T1142: entry-level tableId (legacy sectionFilters) or the
                # container's filterTableId (a section header). A WIDGET has
                # neither, so its entries stay unguarded on this axis exactly as
                # before -- its single source table is not in question.
                ent_tid = entry.get('tableId')
                if ent_tid in (None, ''):
                    ent_tid = cont.get('filterTableId')
                if ent_tid not in (None, '') and table_id is not None \
                        and str(ent_tid) != str(table_id):
                    return None
                return entry
    return None

def _link_filter_drop(current, page_id=None, widget_id=None, table_id=None,
                      layout_id=None, record_widget_id=None, drop_id=None,
                      field_col=None, draft=0):
    """T868: designer-set OPTIONS filter for one runtime filter-dropdown --
    narrows which linked-table rows that dropdown OFFERS. Same trust model as
    _link_filter_local: the client sends ids only (pageId/widgetId or
    layoutId/recordWidgetId, plus dropId) and the filter is read from the
    STORED config, so an end user cannot widen the candidate list by editing
    the request. Returns a FilterControl-shaped dict or None. NOTE: for a
    linked-view widget inside record detail the request's table_id is the
    LINKED table, not the layout's host table, so the record-detail branch
    below will simply miss and return None -- acceptable: that surface has no
    ctx wiring yet (see T868 ticket)."""
    if not drop_id or not field_col:
        return None
    try:
        fid_str = str(field_col).split('_', 1)[1]
    except IndexError:
        return None
    tenant_id = (current or {}).get('tenant_id')
    w = None
    if record_widget_id and table_id is not None:
        try:
            tid = int(table_id)
        except (TypeError, ValueError):
            return None
        from .tenant_paths import record_layouts_dir
        from .recordlayout_schema import normalize_record_layouts
        path = os.path.join(record_layouts_dir(tenant_id), '%d.json' % tid)
        if not os.path.exists(path):
            return None
        try:
            with open(path, encoding='utf-8') as f:
                cfg = normalize_record_layouts(json.load(f), tid)
        except FileNotFoundError:
            return None   # vanished between the exists() check and the open
        except Exception:
            refuse_unreadable('permissions_linkfilter._link_filter_drop.layouts',
                              tenant_id=tenant_id, tid=tid)   # T1422
        layouts = cfg.get('layouts') or []
        # T937: same scope rule as _link_filter_local, and the dropdown's own
        # optionsFilter layers the same narrowing way across any twins.
        out = None
        for layout in _layouts_in_scope(layouts, layout_id):
            cand = _record_layout_widget(layout, record_widget_id)
            entry = _widget_drop_entry(cand, drop_id, fid_str, table_id=table_id) if cand is not None else None
            lf = entry.get('optionsFilter') if isinstance(entry, dict) else None
            if _link_filter_has_conditions(lf):
                out = lf if out is None else _and_link_filters(out, lf)
        return out
    elif page_id and widget_id:
        # T873: page configs live in a draft/live namespace and WRITES always go
        # to draft -- so a filter the designer just set is invisible here until
        # the page is published. With draft=1 the owner's own editor/preview
        # reads its own draft, exactly like GET /api/page-config?draft=1.
        # interface_namespace is the gate: a non-owner can never reach draft,
        # whatever the query says, so end users keep seeing published config.
        ns = interface_namespace(current, draft) if draft else None
        cfg = _load_page_config(page_id, tenant_id, ns)
        w = _find_widget(cfg, widget_id) if cfg is not None else None
        if w is None and cfg is not None:
            # T1144: widget_id may name a SECTION (section-header dropdown),
            # not a canvas widget -- _find_widget only walks section BODIES
            # and never matches the section's own id, so every optionsFilter
            # saved on a section-header link_row dropdown was silently never
            # read. Wrap the section's header as {'config': header} so the
            # existing _widget_drop_entry container walk (which knows both
            # 'userDropdowns' and the legacy 'sectionFilters' key, and reads
            # the header's own filterTableId as the source guard) picks it up
            # unchanged.
            sec = _find_section_by_id(cfg, widget_id)
            if sec is not None and isinstance(sec.get('header'), dict):
                w = {'config': sec['header']}
    if w is None:
        return None
    entry = _widget_drop_entry(w, drop_id, fid_str, table_id=table_id)
    if entry is None:
        return None
    lf = entry.get('optionsFilter')
    return lf if _link_filter_has_conditions(lf) else None

def _and_link_filters(global_lf, local_lf):
    """Combine the GLOBAL (field_meta) and LOCAL (per-widget) picker filters
    (T101-S6). Both carrying conditions -> one AND envelope with each original
    tree wrapped as a nested group (own logicalOperator preserved;
    filters_sql.build_group recurses on type=='group'). One layer alone -> that
    layer as-is. Neither -> None. The global layer can therefore never be
    widened by a widget: local conditions only narrow further."""
    layers = [lf for lf in (global_lf, local_lf) if _link_filter_has_conditions(lf)]
    if not layers:
        return None
    if len(layers) == 1:
        return layers[0]

    def _grp(lf):
        return {'type': 'group',
                'logicalOperator': str(lf.get('logicalOperator') or lf.get('filter_type') or 'AND'),
                'conditions': lf.get('conditions')}

    return {'logicalOperator': 'AND',
            'conditions': [_grp(layers[0]), _grp(layers[1])]}

_NEGATIVE_OPS = frozenset((
    'neq', 'nanyof', 'link_row_has_not', 'link_row_not_contains',
    'unlike', 'unlike_word', 'not_empty', 'notempty', 'user_is_not',
))

def _resolve_dynamic_filter_values(filter_dict, source_row_values=None, self_row_id=None):
    """T111-S0: resolve dynamic condition VALUES to literals BEFORE filters_sql.

    A leaf condition's ``value`` may be an object variant instead of a literal:
      {"kind": "field", "fieldId": "field_123"} -> source_row_values[field_123]
      {"kind": "self"}                          -> self_row_id (current source row)
    A non-dict value, or a dict without a recognised ``kind``, is a LITERAL and
    is returned unchanged -> 100% backward compatible with every T101 filter
    already on production (absence of ``kind`` == today's behaviour, zero
    migration). Recurses through nested groups (children under 'conditions' |
    'filters' | 'groups'; a group is marked type=='group'). Returns a NEW dict
    and never mutates the input.

    An empty resolved value follows the condition's own ``onEmpty`` flag
    (T111-S4): ``skip`` (default) drops the condition -- and any group left
    empty by it -- so the picker widens rather than going mysteriously blank;
    ``strict`` rewrites it into an always_false / always_true literal condition
    that filters_sql compiles verbatim, so an empty source value genuinely
    blocks (positive op) instead of being silently ignored.
    Called per-layer (GLOBAL, LOCAL) in link_filter_for_request BEFORE
    _and_link_filters, so the two-layer AND model (T101-S6) is untouched and
    filters_sql.py never sees the dynamic variant."""
    if not isinstance(filter_dict, dict):
        return filter_dict
    src = source_row_values or {}

    _DROP = object()  # T111-S4: sentinel marking a skipped (empty dynamic) node

    def _is_empty(rv):
        return rv is None or (isinstance(rv, (list, tuple, str, dict)) and len(rv) == 0)

    def _resolve_value(v):
        if not isinstance(v, dict):
            return v                       # literal -> unchanged
        kind = v.get('kind')
        if kind == 'field':
            return src.get(v.get('fieldId'))
        if kind == 'self':
            # T1153: 'this record' is only ever offered on a LINKED-RECORD
            # condition (FilterControl/ConditionRow renders the literal /
            # from-field / this-record switch inside its `vt === 'linked'`
            # branch), and the LITERAL variant of that same condition carries a
            # JSON string of [{"id": N}] -- what the LinkedRecordPicker writes
            # and what the LinkToAnotherRecord branch of filters_sql parses.
            # Substituting the bare row id therefore produced a value NOTHING
            # could read: json.loads(42) raises, the ids list came out empty and
            # every id-based operator was skipped -- so the condition compiled to
            # no SQL at all and the picker WIDENED instead of narrowing (and
            # `is_exactly` / `has_only`, whose empty-ids branch means "has no
            # links at all", compiled to something actively wrong). Shape it here
            # the way _source_row_values already shapes a LINK source column
            # (T111-S3a-fix) -- the resolver is the one end that knows this is a
            # record reference, so it is the end that speaks the literal shape.
            # None (no host row yet -- a record still being composed) stays None
            # so the onEmpty contract below still sees it as empty.
            return json.dumps([{'id': self_row_id}]) if self_row_id is not None else None
        return v                           # dict w/o known kind -> leave as-is

    def _walk(node):
        if not isinstance(node, dict):
            return node
        out = dict(node)
        for key in ('conditions', 'filters', 'groups'):
            children = out.get(key)
            if isinstance(children, list):
                out[key] = [w for w in (_walk(c) if isinstance(c, dict) else c for c in children) if w is not _DROP]
        if out.get('type') != 'group' and 'value' in out:
            orig = out.get('value')
            is_dyn = isinstance(orig, dict) and orig.get('kind') in ('field', 'self')
            rv = _resolve_value(orig)
            if is_dyn and _is_empty(rv):
                if str(orig.get('onEmpty') or 'skip') != 'strict':
                    return _DROP            # skip (default): drop the condition
                # strict (T111-S4): an empty source value is EVALUATED, not
                # ignored. filters_sql silently omits a link/select condition
                # whose value list is empty -- which WIDENS the candidate list,
                # i.e. behaves exactly like skip -- so the condition is rewritten
                # here into an explicit boolean literal: a positive operator with
                # an empty right-hand side matches NOTHING, a negated one matches
                # EVERYTHING (set semantics of "has any of {}" / "has none of {}").
                oper = str(out.get('operator') or out.get('type') or '')
                return {'type': 'condition',
                        'field': out.get('field'),
                        'operator': 'always_true' if oper in _NEGATIVE_OPS else 'always_false',
                        'value': ''}
            out['value'] = rv
            return out
        if out.get('type') == 'group' and not any(
                isinstance(out.get(k), list) and out.get(k)
                for k in ('conditions', 'filters', 'groups')):
            return _DROP                    # T111-S4: drop now-empty group
        return out

    res = _walk(filter_dict)
    if res is _DROP:
        return {'logicalOperator': filter_dict.get('logicalOperator', 'and'),
                'conditions': []}
    return res

def _collect_dynamic_filter_refs(filter_dict):
    """T111-S1: scan a FilterControl tree for dynamic value references so the
    endpoint knows which source columns to fetch. Returns
    (field_ids:set, uses_self:bool): the source fieldIds referenced by
    {kind:'field',fieldId} leaf conditions and whether any {kind:'self'}
    appears. Pure; recurses conditions/filters/groups exactly like
    _resolve_dynamic_filter_values. A literal value contributes nothing, so a
    100%-literal T101 filter yields (empty set, False) and no fetch happens."""
    field_ids = set()
    seen_self = [False]

    def _walk(node):
        if not isinstance(node, dict):
            return
        for key in ('conditions', 'filters', 'groups'):
            children = node.get(key)
            if isinstance(children, list):
                for c in children:
                    _walk(c)
        if node.get('type') != 'group':
            v = node.get('value')
            if isinstance(v, dict):
                kind = v.get('kind')
                if kind == 'field' and v.get('fieldId'):
                    field_ids.add(v.get('fieldId'))
                elif kind == 'self':
                    seen_self[0] = True

    _walk(filter_dict)
    return field_ids, seen_self[0]

def _source_row_values(cur, table_id, row_id, needed_field_ids):
    """T111-S1: fetch ONLY the source-row columns a dynamic filter references,
    on the caller's already-open (snapshot-scoped) cursor. table_id -> physical
    Baserow table database_table_<id>; each needed id is a field column
    (field_<n>) on the SOURCE row being edited. Returns {field_col: value}, or
    {} when the row/columns are absent or the ids are invalid. Field ids are
    validated to field_<digits> before use as identifiers (defence-in-depth;
    they come from owner-authored filters, never end-user text). Isolated in a
    SAVEPOINT so a stray failure cannot poison the endpoint's read
    transaction."""
    try:
        tid = int(table_id)
        rid = int(row_id)
    except (TypeError, ValueError):
        return {}
    cols = [c for c in (needed_field_ids or ())
            if str(c).startswith('field_') and str(c)[6:].isdigit()]
    if not cols:
        return {}
    from psycopg2 import sql as _sql
    fnums = {c: int(str(c)[6:]) for c in cols}
    out = {}
    try:
        cur.execute('SAVEPOINT t111_src')
        # T111-S3a-fix (2026-07-03): a referenced source field may be a LINK
        # (link_row) field, which has NO scalar column on database_table_<tid>
        # -- its values live in the m2m relation table. Classify first, read the
        # scalar columns in one shot, then read each link field from its relation
        # table, returned in the literal link value shape ('[{"id":N},...]' JSON
        # string) that filters_sql expects for link_row_has / link_row_has_not.
        linkmap = {k: v[:3] for k, v in _link_meta_many(cur, list(fnums.values())).items()}   # T1347
        scalar_cols = [c for c, n in fnums.items() if n not in linkmap]
        if scalar_cols:
            q = _sql.SQL('SELECT {cols} FROM {tbl} WHERE id=%s AND NOT trashed').format(
                cols=_sql.SQL(', ').join(_sql.Identifier(c) for c in scalar_cols),
                tbl=_sql.Identifier('database_table_%d' % tid))
            cur.execute(q, (rid,))
            srow = cur.fetchone()
            if srow:
                for i, c in enumerate(scalar_cols):
                    out[c] = srow[i]
            # T111-S3b: a single-select column stores the OPTION ID, but
            # filters_sql matches a select condition by option TEXT
            # (_resolve_select -> database_selectoption.value). Translate here so
            # the rowId path feeds filters_sql the same shape as the ctx path
            # (the unsaved form sends the option label). Multi-select sources
            # live in their own m2m table and are NOT covered (link + scalar +
            # single-select only).
            optmap = {(fid, o[0]): o[1]                                   # T1486
                      for fid, rows in _select_options_many(
                          cur, [fnums[c] for c in scalar_cols]).items()
                      for o in rows}
            if optmap:
                for c in scalar_cols:
                    v = out.get(c)
                    if isinstance(v, int) and not isinstance(v, bool):
                        txt = optmap.get((fnums[c], v))
                        if txt is not None:
                            out[c] = txt
        for c, n in fnums.items():
            if n not in linkmap:
                continue
            rtid, rel_id, twin_fid = linkmap[n]
            if not rel_id or rtid is None:
                out[c] = '[]'
                continue
            rel = _sid.rel(rel_id)   # T1347
            # T1153: the self-referential from_/to_ rule (T111-fix 2026-07-03)
            # now lives in ONE place -- sql_ident.link_relation_cols. Read the
            # target side where the source side is this row.
            from .sql_ident import link_relation_cols as _link_cols
            src, dst = _link_cols(tid, rtid, n, twin_fid)
            lq = _sql.SQL('SELECT {dst} FROM {rel} WHERE {src}=%s').format(
                dst=_sql.Identifier(dst), rel=_sql.Identifier(rel),
                src=_sql.Identifier(src))
            cur.execute(lq, (rid,))
            out[c] = json.dumps([{'id': r[0]} for r in cur.fetchall()])
        cur.execute('RELEASE SAVEPOINT t111_src')
    except Exception:
        try:
            cur.execute('ROLLBACK TO SAVEPOINT t111_src')
        except Exception:
            pass
        # T1571: this used to substitute `{}` -- and the direction was MEASURED
        # rather than assumed (backend/scripts/test_link_filter_empty_source.py).
        # Every dynamic condition whose value comes from the source row then
        # resolves EMPTY, and `onEmpty` defaults to `skip`, which DROPS the
        # condition. A dropped condition is one restriction fewer, so an
        # unreadable source row WIDENS the link filter: the picker offers the
        # role records it should not see. That is the same direction, in the same
        # file, that T1422 refused for the two layout reads above.
        # `{}` stays the honest answer for the validated cases at the top of this
        # function -- bad ids, no columns to fetch, genuinely nothing to read.
        # This is not one of those: the read FAILED, and "no values" is then a
        # claim we cannot make.
        refuse_unreadable('permissions_linkfilter._source_row_values',
                          table_id=table_id, row_id=row_id,
                          fields=len(needed_field_ids or ()))
    return out

def link_filter_for_request(current, page_id=None, widget_id=None,
                            table_id=None, layout_id=None, record_widget_id=None,
                            field_col=None, source_row_values=None, self_row_id=None,
                            drop_id=None, draft=0, form_id=None, form_widget_id=None):
    """Owner-set filter that narrows the record-link picker candidate list for a
    link_row field. TWO LAYERS, AND-combined (T101-S6, the maintainer 2026-07-02):
      1. GLOBAL -- field_meta.fields[field_col].linkFilter (FieldEditorModal),
                   superordinate: applies to every instance of the field.
      2. LOCAL  -- per-widget: canvas columns[field_col].linkFilter,
                   record-detail widget config.linkFilter, or (T948) the
                   create-form widget config.linkFilter.
    Both carrying conditions -> (GLOBAL) AND (LOCAL): the local layer can only
    narrow the global one, never widen or replace it. One layer alone applies
    as-is. Returns a FilterControl-shaped dict
    ({logicalOperator, conditions:[...]}) or None.

    View-As is irrelevant here (data-scoping filter set by the owner, not a
    per-role gate). The server reads it authoritatively; the client cannot
    override it. The caller (router_links) applies it against the TARGET (linked)
    table."""
    tenant_id = (current or {}).get('tenant_id')
    glob = _field_link_filter(table_id, field_col, tenant_id)
    if drop_id:
        # T868: a dropId identifies a runtime FILTER-dropdown -- its designer
        # optionsFilter REPLACES the per-column edit-picker layer (editing and
        # filtering are different designer intents); GLOBAL stays superordinate
        # and is AND-combined exactly as for the picker.
        local = _link_filter_drop(
            current, page_id=page_id, widget_id=widget_id, table_id=table_id,
            layout_id=layout_id, record_widget_id=record_widget_id,
            drop_id=drop_id, field_col=field_col, draft=draft)
    else:
        local = _link_filter_local(
            current, page_id=page_id, widget_id=widget_id, table_id=table_id,
            layout_id=layout_id, record_widget_id=record_widget_id,
            field_col=field_col, form_id=form_id, form_widget_id=form_widget_id,
            draft=draft)
    # T111-S0: resolve dynamic values (field-of-record / self) to literals per
    # layer BEFORE _and_link_filters. Dormant until a caller supplies context
    # (S1: endpoint rowId/ctx) -> today, with no context passed, byte-identical
    # to T101. filters_sql never sees the dynamic variant.
    if source_row_values is not None or self_row_id is not None:
        if glob:
            glob = _resolve_dynamic_filter_values(glob, source_row_values, self_row_id)
        if local:
            local = _resolve_dynamic_filter_values(local, source_row_values, self_row_id)
    return _and_link_filters(glob, local)