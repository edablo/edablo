#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""test_add_targets.py (T1535 S2)

Two questions, and the first one is why this file exists at all.

1. THE TWIN. `add_targets.resolve_add_actions` mirrors
   `frontend/src/utils/addActions.js resolveAddActions`, including its LEGACY
   mapping (one `allowAdd` toggle plus a mode sentinel). A hand-kept twin of
   legacy-mapping logic is the thing that drifts: nothing fails when it does,
   the two simply start answering differently for old configs, and the palette
   then offers an action a widget does not have (or hides one it does). So the
   JS is LIFTED FROM SOURCE and run against the same table of cases -- not
   retyped here, which would make this file a third copy.

2. THE SWEEP. Which widgets a caller may create through, and -- as loudly --
   which ones it must NOT return: `addRow` only, the role gate refusing, a
   widget for a table but with adding switched off.

Run: python3 backend/scripts/test_add_targets.py
"""
import json
import os
import re
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))
from backend.add_targets import resolve_add_actions, add_targets_from_config
from backend.occurrences import occurrences_from_config

_pass = 0
_fail = 0


def ok(label, cond, extra=''):
    global _pass, _fail
    if cond:
        _pass += 1
        print('PASS  ' + label)
    else:
        _fail += 1
        print('FAIL  ' + label + ('  => ' + str(extra)[:300] if extra != '' else ''))


# ---------------------------------------------------------------- 1. the twin
CASES = [
    {},                                              # nothing configured
    {'allowCreateRecord': True},                     # new model, form
    {'allowAddRow': True},                           # new model, blank row
    {'allowAddRow': True, 'allowCreateRecord': True},
    {'allowCreateRecord': True, 'addFormId': 'f1'},
    {'allowCreateRecord': True, 'addFormId': 'none'},  # sentinel is not a form id
    {'allowAdd': True},                              # legacy -> form
    {'allowAdd': True, 'addFormId': 'none'},         # legacy -> blank row
    {'allowAdd': True, 'addViaForm': False},         # legacy -> blank row
    {'allowAdd': True, 'addFormId': 'f2'},
    {'allowAdd': False, 'addFormId': 'f2'},
    # the pair that matters most: the new keys WIN over the legacy toggle, so a
    # half-migrated config must not be read through the old branch.
    {'allowAdd': True, 'allowCreateRecord': False},
    {'allowAdd': False, 'allowAddRow': True},
]

node = shutil.which('node')
if not node:
    ok('node is available to run the JS twin', False, 'no node on PATH -- the twin cannot be compared')
else:
    js_path = os.path.join(os.path.dirname(__file__), '..', '..',
                           'frontend', 'src', 'utils', 'addActions.js')
    src = open(js_path, encoding='utf-8').read()
    m = re.search(r'export function resolveAddActions[\s\S]*?\n\}', src)
    ok('resolveAddActions was lifted out of addActions.js', bool(m),
       'the JS function could not be located -- it was renamed or reshaped')
    if m:
        prog = (m.group(0).replace('export function', 'function')
                + '\nconst out = ' + json.dumps(CASES)
                + '.map(resolveAddActions);\nconsole.log(JSON.stringify(out));')
        js = json.loads(subprocess.run([node, '-e', prog], capture_output=True,
                                       text=True, check=True).stdout)
        py = [resolve_add_actions(c) for c in CASES]
        mismatches = [(CASES[i], js[i], py[i]) for i in range(len(CASES)) if js[i] != py[i]]
        ok('the Python twin answers exactly like the JS for every case '
           '(%d cases)' % len(CASES), not mismatches, mismatches)

# ------------------------------------------------------------- 2. the sweep
def page(*widgets):
    return {'_v': 3, 'views': [{'id': 'v_pg', 'sections': [
        {'id': 's1', 'header': {'visible': True, 'title': 'S'},
         'body': {'kind': 'composer', 'layout': list(widgets)}}]}]}


def data_widget(wid, table, tc):
    return {'id': wid, 'type': 'data', 'shared': {'tableId': table},
            'views': [{'viewId': 'a', 'typeConfig': tc}],
            'viewAccess': {'defaultViewId': 'a'}}


ALLOW = lambda w, op, fb: True
DENY = lambda w, op, fb: False
ROLES = {'role1'}

cfg = page(
    data_widget('w_form', 938, {'allowCreateRecord': True, 'addFormId': 'f1'}),
    data_widget('w_rowonly', 939, {'allowAddRow': True}),
    data_widget('w_off', 940, {}),
    {'id': 'w_legacy', 'type': 'table', 'config': {'tableId': 941, 'allowAdd': True}},
    {'id': 'w_notdata', 'type': 'text', 'config': {}},
)
got = add_targets_from_config(cfg, ROLES, ALLOW, occurrences_from_config)
ids = sorted(t['widgetId'] for t in got)
ok('a widget offering Create record is returned', 'w_form' in ids, ids)
ok('a LEGACY allowAdd widget is returned too (the twin decides, not the key name)',
   'w_legacy' in ids, ids)
ok('a widget offering only Add row is NOT -- a palette cannot honestly offer a blank row',
   'w_rowonly' not in ids, ids)
ok('a widget with adding switched off is NOT', 'w_off' not in ids, ids)
ok('a non-data widget is NOT', 'w_notdata' not in ids, ids)
ok('the table id travels with the entry',
   sorted(t['tableId'] for t in got) == [938, 941], got)
ok('so does the form the widget would open',
   {t['widgetId']: t['formId'] for t in got} == {'w_form': 'f1', 'w_legacy': ''}, got)

ok('the ROLE gate can refuse everything, and then nothing is offered',
   add_targets_from_config(cfg, ROLES, DENY, occurrences_from_config) == [], 'entries survived a refusing gate')

# The gate is asked PER WIDGET, so refusing one must not hide the other -- this
# is the whole reason the permission is not per table.
only_legacy = lambda w, op, fb: (w.get('id') != 'w_form')
ok('refusing ONE widget leaves the other (the permission is per widget, not per table)',
   [t['widgetId'] for t in add_targets_from_config(cfg, ROLES, only_legacy, occurrences_from_config)] == ['w_legacy'],
   add_targets_from_config(cfg, ROLES, only_legacy, occurrences_from_config))

# Fail-closed on the surrounding gates, which this module must not weaken.
# ⚠ WHERE the perms live differs by widget shape and getting it wrong makes this
# assertion pass for the wrong reason -- measured: a first version put visibleTo
# at the widget's TOP level, where nothing reads it, and the "gate bypassed"
# failure was the FIXTURE, not the sweep. permissions_common._widget_perms is the
# authority: an enveloped data widget carries shared.permissions; a flat widget
# carries config.{ownerOnly,visibleTo}. Both shapes are checked, because a sweep
# that honoured one and not the other would look correct in half the tests.
env_hidden = data_widget('w_hidden', 938, {'allowCreateRecord': True})
env_hidden['shared']['permissions'] = {'visibleTo': ['role9']}
ok('an ENVELOPED widget the roles cannot see is never an add target (shared.permissions)',
   add_targets_from_config(page(env_hidden), ROLES, ALLOW, occurrences_from_config) == [],
   'a role gate on the widget was bypassed by the add sweep')

flat_hidden = {'id': 'w_flat_hidden', 'type': 'table',
               'config': {'tableId': 942, 'allowAdd': True, 'visibleTo': ['role9']}}
ok('a FLAT widget the roles cannot see is never an add target either (config.visibleTo)',
   add_targets_from_config(page(flat_hidden), ROLES, ALLOW, occurrences_from_config) == [],
   'the flat perms shape was not consulted')

ok('...and the same widgets ARE returned once the role matches',
   len(add_targets_from_config(page(env_hidden, flat_hidden), {'role9'}, ALLOW, occurrences_from_config)) == 2,
   'the fixture hides them for a reason other than the role -- the assertion above proves nothing')

# ---------------------------------------------------------------------------
print('\n%d passed, %d failed' % (_pass, _fail))
sys.exit(1 if _fail else 0)
