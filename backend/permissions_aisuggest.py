# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/permissions_aisuggest.py -- T1266 (extracted from permissions.py, T74/T937).
#
# ONE gate, living alone because its polarity is the opposite of everything it
# used to sit among. permissions.py is a fail-OPEN file: a rule it cannot resolve
# must not hide data, so an unreadable config means "no restriction". This one is
# fail-CLOSED -- it is the server-side COST guard for /api/ai/article-suggest, so
# missing context, an unreadable config and an absent flag all mean "off".
#
# Two opposite defaults in one module is how a reader takes the wrong one for
# granted. Keeping them apart is the point of the split; the 74 lines it takes
# off a file that had drifted 43 lines past the size gate are the occasion.
#
# No cycle: everything this needs lives one layer down (permissions_common,
# recordlayout_perms). permissions.py re-exports the name, so callers that import
# it from there -- router_ai_article -- keep working unchanged.
import json
import os

from .permissions_common import (
    _find_widget, _load_page_config, _widget_column_maps,
)
from .recordlayout_perms import _layouts_in_scope, _record_layout_widget


def ai_suggest_enabled_for_request(current, page_id=None, widget_id=None,
                                   table_id=None, layout_id=None,
                                   record_widget_id=None, field_col=None):
    """T74: True only when the requesting widget INSTANCE has the per-widget
    "AI suggest" toggle saved in its config. Fail-CLOSED: missing context,
    unreadable config or an absent flag all return False -- the feature is off
    by default and this gate is the server-side cost guard for
    /api/ai/article-suggest, so the polarity is the OPPOSITE of
    is_widget_accessible's fail-open. Same two surfaces as _link_filter_local:
      canvas/table  -> page_config widget columns[field_col].aiSuggest
      record-detail -> the named layout's widget config.aiSuggest; with no
                       layout_id, EVERY layout carrying that widget id must have
                       the flag on (T937 -- "first hit wins" let one layout's
                       toggle answer for a request naming another)"""
    tenant_id = (current or {}).get('tenant_id')
    # record-detail surface (LinkedViewWidget config)
    if record_widget_id and table_id is not None:
        try:
            tid = int(table_id)
        except (TypeError, ValueError):
            return False
        try:
            from .tenant_paths import record_layouts_dir
            from .recordlayout_schema import normalize_record_layouts
        except Exception:
            return False
        path = os.path.join(record_layouts_dir(tenant_id), '%d.json' % tid)
        if not os.path.exists(path):
            return False
        try:
            with open(path, encoding='utf-8') as f:
                cfg = normalize_record_layouts(json.load(f), tid)
        except Exception:
            return False
        layouts = cfg.get('layouts') or []
        # T937: the flag is an enable bit, so "first hit wins" across a
        # default-first scan was the widest possible read -- one layout with AI on
        # answered for a request that named a different one. Now: only the named
        # layout counts, and with none named EVERY layout carrying this widget id
        # must have it on (fail-closed, matching this gate's stated polarity).
        seen = False
        for layout in _layouts_in_scope(layouts, layout_id):
            w = _record_layout_widget(layout, record_widget_id)
            if isinstance(w, dict):
                if (w.get('config') or {}).get('aiSuggest') is not True:
                    return False
                seen = True
        return seen
    # canvas/table surface (per-column widget config)
    if page_id and widget_id and field_col:
        cfg = _load_page_config(page_id, tenant_id)
        if cfg is None:
            return False
        w = _find_widget(cfg, widget_id)
        if w is None:
            return False
        for cmap in _widget_column_maps(w):
            entry = cmap.get(field_col) if isinstance(cmap, dict) else None
            if isinstance(entry, dict) and entry.get('aiSuggest') is True:
                return True
        return False
    return False
