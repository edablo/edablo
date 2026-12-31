# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/occurrences.py
# T230 S1 -- "reveal in context": pure config -> occurrence extraction.
# Given a normalized page config, a target table id and the caller's role set,
# yield every widget sourced from that table that the caller is allowed to SEE
# (widget perms + v3 section-header perms / legacy governing section_header).
# CONFIG-LEVEL on purpose: the developer filter is NOT evaluated (toWhereString
# lives client-side only -- T45 decision); widgets with an active filter are
# flagged hasFilter so the UI can say "may hide this record".
# Stdlib-pure module (no fastapi/psycopg2 imports) so the unit test runs in CI.

try:
    from .permissions import can_access_widget, _widget_perms, _governing_section_perms, _governing_view_perms, _view_perms
    from .pageconfig_schema import is_v3, iter_widgets
except ImportError:  # script/test context (backend on sys.path as a package root)
    from backend.permissions import can_access_widget, _widget_perms, _governing_section_perms, _governing_view_perms, _view_perms
    from backend.pageconfig_schema import is_v3, iter_widgets


def _envelope(w):
    """The v2 data envelope a widget reads its rows through, or None.

    An enveloped data widget IS the envelope (top-level `shared`); master-detail
    NESTS one under config.envelope, because its own shell owns the left list +
    the detail pane. T700: reading only the top level made every master-detail
    placement invisible to "where is this record seen" -- the widget puts that
    table on screen, so it is an occurrence like any other.

    Perms deliberately do NOT follow this deeper level: they keep coming from
    permissions._widget_perms, the same function the serving gate uses, so an
    occurrence is listed exactly when the canvas would render it.
    """
    if isinstance(w.get('shared'), dict):
        return w
    cfg = w.get('config')
    env = cfg.get('envelope') if isinstance(cfg, dict) else None
    if isinstance(env, dict) and isinstance(env.get('shared'), dict):
        return env
    return None


def _widget_source(w):
    """(tableId, developerFilter) of a widget: enveloped data widgets carry
    shared.tableId + shared.developerFilter (master-detail one level down, see
    _envelope); flat widgets (stat, legacy) carry config.tableId +
    config.filters. (None, None) for non-data widgets."""
    env = _envelope(w)
    if env is not None and env['shared'].get('tableId') is not None:
        return env['shared'].get('tableId'), env['shared'].get('developerFilter')
    cfg = w.get('config')
    if isinstance(cfg, dict) and cfg.get('tableId') is not None:
        return cfg.get('tableId'), cfg.get('filters')
    return None, None


def _filter_active(dev_filter):
    """True when a developer filter carries at least one real condition. The
    filter envelope is {logic, conditions:[...]} with possibly nested groups;
    an empty conditions list (the _empty_filter() seed) is NOT active."""
    if not isinstance(dev_filter, dict):
        return False
    conds = dev_filter.get('conditions')
    if not isinstance(conds, list):
        return False
    for c in conds:
        if isinstance(c, dict) and (
                c.get('conditions') or c.get('fieldId') or c.get('field')):
            return True
    return False


def _widget_views(w):
    """The view list the widget renders from -- its own, or the nested
    envelope's (master-detail). [] when it has none."""
    views = w.get('views')
    if not isinstance(views, list):
        env = _envelope(w)
        views = env.get('views') if env is not None else None
    return views if isinstance(views, list) else []


def _widget_label(w):
    cfg = w.get('config') if isinstance(w.get('config'), dict) else {}
    lbl = cfg.get('label') or cfg.get('title')
    if lbl:
        return str(lbl)
    views = _widget_views(w)
    if views and isinstance(views[0], dict):
        nm = views[0].get('name')
        if nm:
            return str(nm)
    return str(w.get('type') or 'widget')


def _view_types(w):
    out = []
    for v in _widget_views(w):
        if isinstance(v, dict) and v.get('type') and v['type'] not in out:
            out.append(v['type'])
    if not out and w.get('type'):
        out.append(str(w['type']))
    return out


def _same_table(src, tid):
    try:
        return src is not None and int(src) == int(tid)
    except (TypeError, ValueError):
        return False


def _occ_entry(w, sec_id, sec_title, dev_filter, page_view_id='', table_id=None):
    return {
        # T1535 S2: which table this placement puts on screen. Was implicit while
        # every caller asked about ONE table; a sweep over all of them needs it
        # said. Additive -- existing consumers ignore an extra key.
        'tableId': table_id,
        # T700: the page VIEW the section lives under. A page is a stack of
        # views and only one is mounted at a time, so an address that stops at
        # the section cannot reach a placement parked in a non-default view --
        # the jump lands on view 1 and nothing scrolls. InterfacePage already
        # knows how to switch (T859, the StatTile jump); it just needs to be
        # told which one. '' for legacy flat pages, which have no views.
        'pageViewId': page_view_id,
        'sectionId': sec_id,
        'sectionTitle': sec_title,
        'widgetId': str(w.get('id') or w.get('widgetId') or ''),
        'widgetLabel': _widget_label(w),
        'viewTypes': _view_types(w),
        'hasFilter': _filter_active(dev_filter),
    }


def occurrences_from_config(cfg, table_id, roles, predicate=None):
    """List of occurrence dicts (section + widget granularity, no page metadata)
    for widgets sourced from table_id that pass role gates. Fail-closed: a
    section header or widget the roles cannot see yields nothing.

    T1535 S2: `table_id=None` means EVERY table -- one traversal answers "where
    is table X" and "where can anything be created", instead of a second copy of
    the descent that would drift from this one. `predicate(w)` is an extra test
    applied AFTER the role gate, never instead of it.
    """
    out = []
    if not isinstance(cfg, dict):
        return out
    if is_v3(cfg):
        for v in cfg.get('views') or []:
            if not isinstance(v, dict) or not can_access_widget(roles, _view_perms(v)):
                continue
            for sec in v.get('sections') or []:
                if not isinstance(sec, dict) or not isinstance(sec.get('body'), dict):
                    continue
                header = sec.get('header') if isinstance(sec.get('header'), dict) else {}
                # v3 absorbed the old section_header widget: its ownerOnly /
                # visibleTo keys live directly on the header dict (F8 cascade).
                if not can_access_widget(roles, header):
                    continue
                body = sec['body']
                widgets = ([body.get('widget')] if body.get('kind') == 'full_bleed'
                           else (body.get('layout') or []))
                sec_id = str(sec.get('id') or '')
                sec_title = ''
                if isinstance(header, dict):
                    sec_title = str(header.get('title') or '')
                for w in widgets:
                    if not isinstance(w, dict):
                        continue
                    src, devf = _widget_source(w)
                    if src is None or (table_id is not None and not _same_table(src, table_id)):
                        continue
                    if not can_access_widget(roles, _widget_perms(w)):
                        continue
                    if predicate is not None and not predicate(w):
                        continue
                    out.append(_occ_entry(w, sec_id, sec_title, devf,
                                          str(v.get('id') or ''), src))
        return out
    # Legacy v2/flat pages: iter_widgets + the governing section_header gate.
    for w in iter_widgets(cfg):
        if not isinstance(w, dict):
            continue
        src, devf = _widget_source(w)
        if src is None or (table_id is not None and not _same_table(src, table_id)):
            continue
        if not can_access_widget(roles, _widget_perms(w)):
            continue
        wid = w.get('id') or w.get('widgetId') or ''
        sec = _governing_section_perms(cfg, wid)
        if sec is not None and not can_access_widget(roles, sec):
            continue
        view = _governing_view_perms(cfg, wid)
        if view is not None and not can_access_widget(roles, view):
            continue
        if predicate is not None and not predicate(w):
            continue
        out.append(_occ_entry(w, '', '', devf, '', src))
    return out


def menu_pages_for_roles(full_config, roles):
    """[{pageId, pageLabel, menuSection, url}] from a sidebar full_config for
    the given role set. Mirrors router_menu's hidden + visibleTo gating but on
    the T56 role SET (any-overlap, owner bypass) via can_access_widget -- the
    same semantics the widget gates use, so occurrence visibility is at least
    as strict as the serving-side widget gate."""
    out = []
    if not isinstance(full_config, dict):
        return out
    for sec in full_config.get('sections') or []:
        if not isinstance(sec, dict) or sec.get('hidden'):
            continue
        if not can_access_widget(roles, {'visibleTo': sec.get('visibleTo'),
                                         'ownerOnly': bool(sec.get('ownerOnly'))}):   # T918
            continue
        for sub in sec.get('subs') or []:
            if not isinstance(sub, dict) or sub.get('hidden'):
                continue
            if not can_access_widget(roles, {'visibleTo': sub.get('visibleTo'),
                                             'ownerOnly': bool(sub.get('ownerOnly'))}):   # T918
                continue
            pid = sub.get('id')
            if not pid:
                continue
            out.append({
                'pageId': str(pid),
                'pageLabel': str(sub.get('label') or pid),
                'menuSection': str(sec.get('label') or sec.get('id') or ''),
                'url': str(sub.get('url') or ('/' + str(pid))),
            })
    return out
