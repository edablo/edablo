# SPDX-License-Identifier: AGPL-3.0-or-later
"""add_targets.py (T1535 S2)

Which tables can THIS caller create a record in, and through WHICH widget?

The question exists because the permission is per WIDGET, not per table. A
command-palette entry "New record in Zlecenia" is only honest if there is a
widget on a page this user can open where this user may create -- and the
palette has to know that WHILE BUILDING THE LIST (the maintainer's requirement), not
after the click, because an offer that the server will refuse is worse than no
offer at all.

TWO CONDITIONS, and both are needed:
  1. the widget OFFERS the action -- `allowCreateRecord` (or its legacy spelling)
     is switched on. This mirrors the affordance actually on screen; a table
     whose only widget has adding switched off would otherwise be offered here
     and lead to a page with no add button.
  2. the ROLE passes the widget's own op gate -- permissions.widget_op_allowed,
     the same predicate the write path uses (T1102/T1269).

⚠ WHAT THIS IS NOT. Nothing in this module ENFORCES anything: it decides what to
OFFER. Enforcement of a create lives on the write path, and the panel form path
(`/api/record-forms/{id}/submit`) does not ask the per-widget question at all --
measured, and raised as T1639 for a decision about the model. So this list is UI
CONSISTENCY -- do not show someone a thing they cannot do elsewhere -- and NOT a
security boundary. Anyone reading it as a gate would be relying on a promise the
server does not make.

`op_allowed` is INJECTED rather than imported so this module stays free of the
permissions/tenant machinery and can be exercised directly by its test.
"""

# Mirror of frontend/src/utils/addActions.js resolveAddActions. The two are
# checked against each other by backend/scripts/test_add_targets.py, which lifts
# the JS out of the source rather than trusting this comment -- a hand-kept twin
# of a legacy-mapping function is exactly what drifts.
def resolve_add_actions(cfg):
    """{'addRow': bool, 'createRecord': bool, 'formId': str} for a widget config."""
    c = cfg if isinstance(cfg, dict) else {}
    form_id = c.get('addFormId') if c.get('addFormId') and c.get('addFormId') != 'none' else ''
    if 'allowAddRow' in c or 'allowCreateRecord' in c:
        return {'addRow': c.get('allowAddRow') is True,
                'createRecord': c.get('allowCreateRecord') is True,
                'formId': form_id}
    on = c.get('allowAdd') is True
    blank = c.get('addFormId') == 'none' or c.get('addViaForm') is False
    return {'addRow': on and blank, 'createRecord': on and not blank, 'formId': form_id}


def _flat_config(w):
    """The config a data widget's add toggles live on.

    An enveloped ('data') widget keeps them per VIEW, in views[].typeConfig --
    the same flattening viewToFlat does on the client. The DEFAULT view is the
    one the page opens on, so it is the one whose affordance a palette entry
    would be promising; a toggle switched on only in a view the user has to
    switch to first is not an offer this list may make.
    """
    if not isinstance(w, dict):
        return {}
    views = w.get('views')
    if isinstance(views, list) and views:
        access = w.get('viewAccess') if isinstance(w.get('viewAccess'), dict) else {}
        want = access.get('defaultViewId')
        view = None
        for v in views:
            if isinstance(v, dict) and (want is None or v.get('viewId') == want):
                view = v
                break
        view = view or (views[0] if isinstance(views[0], dict) else {})
        tc = view.get('typeConfig')
        return tc if isinstance(tc, dict) else {}
    cfg = w.get('config')
    return cfg if isinstance(cfg, dict) else {}


def add_targets_from_config(cfg, roles, op_allowed, occurrences_fn):
    """[{tableId, widgetId, sectionId, pageViewId, widgetLabel, formId}] for the
    widgets in ONE page config where this caller may CREATE A RECORD.

    Only `createRecord` counts, not `addRow`. Appending a blank row is a gesture
    that makes sense next to the rows it appends to; fired from a palette it
    would drop an empty record somewhere off-screen and report success. What a
    palette can honestly offer is the FORM.

    The traversal is occurrences' own (injected as `occurrences_fn`), not a
    second copy of it: page shape, section gating and widget role gates are
    decided in exactly one place, and this module only adds the extra question.
    """
    # The predicate is the only place that sees the WIDGET; the traversal hands
    # back entries. So it records which form each accepted widget opens, keyed by
    # widget id. Deliberately not solved by adding `formId` to the occurrence
    # entry: that entry answers "where is this table seen" for every caller, and
    # an add-specific key on it would be one of those fields that exists for one
    # consumer and puzzles the rest.
    forms = {}

    def can_create(w):
        acts = resolve_add_actions(_flat_config(w))
        if not acts['createRecord']:
            return False
        if not op_allowed(w, 'allowCreateRecord', 'allowAdd'):
            return False
        forms[str(w.get('id') or w.get('widgetId') or '')] = acts['formId']
        return True

    out = []
    for occ in occurrences_fn(cfg, None, roles, can_create):
        out.append({
            'tableId': occ.get('tableId'),
            'widgetId': occ.get('widgetId'),
            'sectionId': occ.get('sectionId'),
            'pageViewId': occ.get('pageViewId'),
            'widgetLabel': occ.get('widgetLabel'),
            # '' = the table's default form, synthesized when none is designed
            # (T286). Same vocabulary the widget's own add control uses.
            'formId': forms.get(str(occ.get('widgetId') or ''), ''),
        })
    return out
