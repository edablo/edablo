# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/recordlayout_views.py -- T684: tabs ("views") inside ONE record layout.
#
#   layout.views   = [{id, label, hidden?}]       the tabs, in order
#   section.viewId = the id of the tab it sits on
#
# `sections` stays ONE FLAT LIST, on purpose. Every reader that is not about tabs
# -- the role strip, the op gate, id uniqueness, history, copy, the section
# pickers -- walks layout['sections'] and keeps seeing EVERY section. With the
# sections moved inside views[] (the 2026-07 sketch) each of those readers would
# silently see none, and for the two permission readers "none" means "no rule".
#
# No `views` = no tabs, exactly the layout as it was before T684.
import secrets

MAX_LABEL = 80


def normalize_views(cfg):
    """Every layout of a normalized envelope, in place. Returns the envelope."""
    for it in cfg['layouts']:
        _normalize_item(it)
    return cfg


def _normalize_item(item):
    """In place. After this either the item has no `views` and no section carries a
    viewId, or every section names an existing view."""
    secs = [s for s in (item.get('sections') or []) if isinstance(s, dict)]
    raw = item.get('views')
    views, seen = [], set()
    for v in (raw if isinstance(raw, list) else []):
        if not isinstance(v, dict):
            continue
        vid = v.get('id')
        if not isinstance(vid, str) or not vid:
            vid = 'v_' + secrets.token_hex(4)
        if vid in seen:
            continue                       # a second tab with one id could never be told apart
        seen.add(vid)
        out = {'id': vid, 'label': v['label'].strip()[:MAX_LABEL] if isinstance(v.get('label'), str) else ''}
        if v.get('hidden') is True:
            out['hidden'] = True
        views.append(out)
    if not views or not isinstance(item.get('sections'), list):
        item.pop('views', None)
        for s in secs:
            s.pop('viewId', None)
        return item
    if all(v.get('hidden') for v in views):
        # One tab always stays visible, HERE rather than as a reader-side exception: after
        # the role strip "every tab I got is hidden" can also mean the open one was withheld.
        views[0].pop('hidden')
    item['views'] = views
    for s in secs:
        # Explicit, never "absent = first": reordering the tabs must not move sections.
        if s.get('viewId') not in seen:
            s['viewId'] = views[0]['id']
    return item


def inherit_view_ids(cfg, stored):
    """A client that does not know tabs (a page opened before the release, a partial
    write) sends sections without viewId while the merge keeps the stored `views`:
    everything would land on the first tab. Such a section keeps its stored tab.
    `cfg` is the merged envelope; call before normalize. Returns cfg (new dicts)."""
    if not isinstance(cfg, dict) or not isinstance(stored, dict):
        return cfg
    old = {l.get('layoutId'): l for l in (stored.get('layouts') or [])
           if isinstance(l, dict) and isinstance(l.get('layoutId'), str) and l.get('views')}
    layouts = cfg.get('layouts')
    if not old or not isinstance(layouts, list):
        return cfg
    out = []
    for l in layouts:
        lid = l.get('layoutId') if isinstance(l, dict) else None
        prev = old.get(lid) if isinstance(lid, str) else None
        if prev and l.get('views') and isinstance(l.get('sections'), list):
            tab = {s.get('id'): s.get('viewId') for s in (prev.get('sections') or [])
                   if isinstance(s, dict) and isinstance(s.get('id'), str) and s.get('viewId')}
            l = {**l, 'sections': [
                {**s, 'viewId': tab[s['id']]}
                if isinstance(s, dict) and 'viewId' not in s
                and isinstance(s.get('id'), str) and s['id'] in tab else s
                for s in l['sections']]}
        out.append(l)
    return {**cfg, 'layouts': out}


def sections_to_show(layout, view_id=None):
    """The sections a reader can reach, tab by tab in the order of the tabs.
    `view_id` narrows to one tab; a hidden or unknown one is ignored (all tabs), so
    a request can never name its way into a hidden tab."""
    secs = [s for s in (layout.get('sections') or []) if isinstance(s, dict)]
    views = [v for v in (layout.get('views') or []) if isinstance(v, dict) and v.get('id')]
    if not views:
        return secs
    shown = [v['id'] for v in views if not v.get('hidden')]
    if view_id in shown:
        shown = [view_id]
    first, known = views[0]['id'], {v['id'] for v in views}
    tab_of = [(s.get('viewId') if s.get('viewId') in known else first, s) for s in secs]
    return [s for vid in shown for t, s in tab_of if t == vid]


def drop_emptied_views(layout, before):
    """After the role strip: a tab whose sections were ALL withheld goes too -- its
    name alone would tell the reader what they may not see. In place."""
    views = layout.get('views')
    if not isinstance(views, list) or not views:
        return
    had = {s.get('viewId') for s in before if isinstance(s, dict)}
    left = {s.get('viewId') for s in (layout.get('sections') or []) if isinstance(s, dict)}
    layout['views'] = [v for v in views if not isinstance(v, dict)
                       or v.get('id') in left or v.get('id') not in had]
