#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_template_promises.py -- T1740: a template must not promise
# "yours" without the mechanism that makes it yours.
#   python3 backend/scripts/test_template_promises.py
#
# WHY THIS EXISTS, and why it guards the OPERATOR and not just the token.
# "Panel pracownika" shipped saying it shows what is assigned to me, with
# `userFilter: {}` on both of its widgets -- so it showed everybody everything
# while reading as a working panel. That is the failure the maintainer's T1542 rule names:
# a silent template is worse than an empty page. Templates ship to EVERY new
# customer, so the same wrong line is wrong in every tenant at once, and the
# people best placed to notice are the ones least able to tell a starter layout
# from a finished one.
#
# THE OPERATOR IS THE SHARP EDGE. Measured by the T1744 session against a stub of
# the real compiler, with {{currentUser}} resolving to a display NAME:
#     eq / anyof / link_row_has  -> the condition is DROPPED
#     link_row_contains / like   -> compiles, params=['%Jan Kowalski%']
# A dropped condition does not narrow to nothing -- it WIDENS: the filter meant to
# show "my tasks" shows everyone's, and nothing anywhere says so. So an operator
# that silently drops is worse here than one that matches nothing, and the check
# below is about which operators can carry a user token at all.
#
# `link_row_contains` compiles, but it is ILIKE '%value%' against the linked
# table's PRIMARY field: "Anna Kowal" matches "Anna Kowalska", and a template
# cannot know whether a customer's primary column is a surname or an address.
# Hence the standing decision (the maintainer via the coordinator, 2026-09-19): a template
# filters "mine" through a COLLABORATOR field with user_is -- an exact match on a
# real account. That is what this file pins.
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend.user_tokens import TOKEN_RE          # the ONE spelling authority
from backend.filters_user import _OPS_USER        # operators a user-shaped field accepts

TEMPLATES_DIR = os.path.join(ROOT, 'templates')
# Field models that name a real ACCOUNT. filters_sql dispatches exactly these to
# _OPS_USER, so a user token is resolvable against them and nothing else.
USER_MODELS = ('createdbyfield', 'lastmodifiedbyfield', 'multiplecollaboratorsfield')
# Widget types the panel has a renderer for. `data` covers the view-routed family
# (table, list, calendar...); `stat` and `chart` are widgets in their OWN right,
# not views inside a data widget -- getting that backwards is what made the
# counter draw "View type not available: stat".
RENDERABLE_WIDGETS = ('data', 'stat', 'chart')
# The view types a `data` widget may hold, read from the renderer registry itself
# rather than restated here: a list copied into this file would keep passing after
# the registry dropped an entry, which is the failure it is meant to catch.
_RENDERERS_JS = os.path.join(ROOT, 'frontend', 'src', 'widgets', 'viewRenderers.js')


def renderable_view_types():
    src = open(_RENDERERS_JS, encoding='utf-8').read()
    body = src[src.index('VIEW_RENDERERS'):]
    return set(re.findall(r'^\s{2}([a-z_]+):', body, re.M))


VIEW_TYPES = renderable_view_types()
# Wording that claims the page is about the reader personally.
PROMISE_RE = re.compile(r'\b(my|mine|your|yours|assigned to you|assigned to me)\b', re.I)

fails = []


def check(label, cond, detail=''):
    print(('  OK   ' if cond else '  FAIL ') + label + (('  -- ' + str(detail)[:200]) if not cond else ''))
    if not cond:
        fails.append(label)


def walk_widgets(cfg):
    """Every widget in a template's pageConfig."""
    for view in cfg.get('views', []):
        for sec in view.get('sections', []):
            for w in (sec.get('body', {}) or {}).get('layout', []):
                yield w


def designer_filter(w):
    """WHERE A TEMPLATE'S OWN FILTER LIVES, and it is not one place.

    A data widget keeps the designer's filter in `shared.developerFilter`
    (ViewRouter.viewToFlat turns it into the `filters` prop); a stat tile keeps
    it in `config.filters`. Neither is `view.userFilter` -- that key belongs to
    the END USER's session filter, and a condition parked there is read by
    nobody. This file exists because the first repair of T1740 put it there: the
    page config looked filtered, and the table still returned every row (measured
    on beta, 12 of 12). One wrong key, no error anywhere.
    """
    if w.get('type') == 'stat':
        return (w.get('config') or {}).get('filters') or {}
    return (w.get('shared') or {}).get('developerFilter') or {}


def conditions_of(user_filter):
    if not isinstance(user_filter, dict):
        return []
    return [c for c in (user_filter.get('conditions') or user_filter.get('filters') or [])
            if isinstance(c, dict) and c.get('type') != 'group']


templates = sorted(f for f in os.listdir(TEMPLATES_DIR) if f.endswith('.json'))
print('test_template_promises (T1740) -- %d template(s)' % len(templates))

for name in templates:
    tpl = json.load(open(os.path.join(TEMPLATES_DIR, name), encoding='utf-8'))
    tid = tpl.get('id', name)
    cfg = tpl.get('pageConfig') or {}
    reqs = {r.get('key'): r for r in tpl.get('requires', [])}
    widgets = list(walk_widgets(cfg))
    print('\n== %s ==' % tid)
    check('%s: declares at least one widget' % tid, bool(widgets), widgets)
    # A widget type nothing can render is a tile that draws "View type not
    # available" -- measured on beta for exactly this template's counter, which
    # was declared as a data widget holding a view of type 'stat'.
    for w in widgets:
        wt = w.get('type')
        check('%s/%s: widget type %r is one the panel renders' % (tid, w.get('id'), wt),
              wt in RENDERABLE_WIDGETS, 'known: %s' % sorted(RENDERABLE_WIDGETS))
        # ...and, for a view-routed widget, every view type it holds. A counter is
        # a WIDGET of type 'stat'; declaring a `data` widget with a view of type
        # 'stat' passes the check above and still draws "View type not available:
        # stat", because ViewRouter looks the VIEW type up in the registry.
        for v in w.get('views', []) if wt == 'data' else []:
            check('%s/%s: view type %r has a renderer' % (tid, w.get('id'), v.get('type')),
                  v.get('type') in VIEW_TYPES,
                  'registry has: %s' % sorted(VIEW_TYPES))

    # every human string in the file, so a promise cannot hide in a widget title
    text = ' '.join([tpl.get('label', ''), tpl.get('description', '')]
                    + [str((w.get('config') or {}).get('title', '')) for w in widgets]
                    + [str(v.get('name', '')) for w in widgets for v in w.get('views', [])]
                    + [str(v.get('typeConfig', {}).get('label', ''))
                       for w in widgets for v in w.get('views', [])]
                    + [str(vv.get('label', '')) for vv in cfg.get('views', [])])
    promises = bool(PROMISE_RE.search(text))

    # Only widgets that READ DATA can carry a filter; a note or a heading cannot.
    data_widgets = [w for w in widgets if (w.get('shared') or {}).get('tableId')
                    or (w.get('config') or {}).get('tableId')]
    tokened = [w for w in data_widgets
               if TOKEN_RE.search(json.dumps(designer_filter(w)))]

    if promises:
        # ALL of them, not some: a counter filtered differently from the table
        # beneath it is the same page telling two stories.
        check('%s: promises "yours", so EVERY data widget carries a user token' % tid,
              len(tokened) == len(data_widgets),
              '%d of %d: %s' % (len(tokened), len(data_widgets),
                                [w.get('id') for w in data_widgets]))
    else:
        check('%s: makes no personal promise, so no token is required' % tid, True)

    for w in tokened:
        wid = w.get('id')
        for cond in conditions_of(designer_filter(w)):
            if not TOKEN_RE.search(str(cond.get('value', ''))):
                continue
            op = cond.get('operator') or cond.get('type')
            fkey = re.match(r'^\{\{field:([A-Za-z0-9_]+)\}\}$', str(cond.get('field', '')))
            check('%s/%s: the token sits on a DECLARED field requirement' % (tid, wid),
                  bool(fkey) and fkey.group(1) in reqs, cond.get('field'))
            if not fkey or fkey.group(1) not in reqs:
                continue
            req = reqs[fkey.group(1)]
            # T1762: a requirement may accept SEVERAL field types, and then the
            # operator cannot be a constant -- it is a {{operator:<key>}}
            # placeholder that render() fills from the type the tenant actually
            # picked. So the check moves from "is this ONE pair safe" to "is
            # EVERY pair this requirement can produce safe", which is the same
            # question asked of a template that now has two shapes.
            models = req.get('fieldTypeAnyOf') or ([req['fieldType']] if req.get('fieldType') else [None])
            op_is_placeholder = bool(re.match(r'^\{\{operator:([A-Za-z0-9_]+)\}\}$', str(op or '')))
            for model in models:
                if model in USER_MODELS:
                    # The original pairing, unchanged: a real account, matched
                    # by filters_user._user_ids.
                    check('%s/%s: %s + its operator resolves to an account' % (tid, wid, model),
                          op_is_placeholder or op in _OPS_USER,
                          'not in filters_user._OPS_USER and not a per-type placeholder -- '
                          'it would be dropped or compiled against the wrong column; '
                          'known: %s' % sorted(_OPS_USER))
                elif model == 'linkrowfield':
                    # T1762. A link can carry an identity ONLY because the row
                    # id is resolved before compilation (people_map) -- so the
                    # token stops being a NAME on this path, which is what made
                    # eq/link_row_has drop and link_row_contains a substring.
                    # Two things have to hold, and neither is optional: the
                    # requirement must DEMAND the mapped people table, and the
                    # operator must be the id one.
                    check('%s/%s: a link assignee demands the mapped people table'
                          % (tid, wid), bool(req.get('linkMustBePeopleTable')),
                          'without linkMustBePeopleTable the link may point anywhere, and '
                          'the filter cannot mean "mine"')
                    check('%s/%s: a link assignee uses the row-id operator' % (tid, wid),
                          op_is_placeholder or op == 'link_row_has',
                          'on a link, eq/anyof/link_row_has with a NAME are DROPPED (the '
                          'filter WIDENS) and link_row_contains is a SUBSTRING; only the '
                          'id path is exact, and only via {{operator:<key>}} or '
                          'link_row_has')
                else:
                    check('%s/%s: the token sits on a field type that can name an account'
                          % (tid, wid), False,
                          'a user token on %r cannot resolve to an account; use a '
                          'Collaborator/CreatedBy field, or a link to the mapped people '
                          'table' % model)

print('\n%s' % ('FAILED: %d' % len(fails) if fails else 'ALL PASS'))
sys.exit(1 if fails else 0)
