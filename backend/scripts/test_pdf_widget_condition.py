#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T1334: the record PDF honours a WIDGET's own visibleWhen, and fails open on
a controller field the requester's role cannot read.

Pulls the real functions out of pdf_record -- a test that reimplemented the gate
would pass while the document stayed wrong (KL-364's shape).
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))
from backend.pdf_conditions import _widget_visible, _drop_unreadable   # noqa: E402
from backend.form_visibility import eval_node, upgrade_visible_when     # noqa: E402

FID = 101
TITLE = 'Rodzaj'


class Ctx:
    """Only what the gate reads. `record` is the ALREADY role-stripped row, which
    is the whole point: a masked field is ABSENT from it, never present-as-None."""
    def __init__(self, record):
        self.record = record
        self.fmap = {FID: (TITLE, 'single_select')}


def widget(op='equal', value='UW', **cfg):
    c = {'visibleWhen': {'conditions': [{'field': 'field_%d' % FID,
                                         'operator': op, 'value': value}]}}
    c.update(cfg)
    return {'id': 'w1', 'type': 'text', 'config': c}


passed = failed = 0


def check(label, got, want):
    global passed, failed
    if got == want:
        passed += 1
        print('  ok  %s' % label)
    else:
        failed += 1
        print('  FAIL %s -- got %r, want %r' % (label, got, want))


print('T1334 widget visibleWhen in the record PDF')

# The bug the maintainer reported: three variants, one row, all three printed.
check('condition met -> prints',
      _widget_visible(widget(value='UW'), Ctx({TITLE: 'UW'})), True)
check('condition NOT met -> does not print',
      _widget_visible(widget(value='UW'), Ctx({TITLE: 'OP'})), False)

# Control: with no rule at all the widget must print, or the gate would be
# hiding things it was never asked about.
check('no visibleWhen -> prints',
      _widget_visible({'id': 'w', 'type': 'text', 'config': {}}, Ctx({TITLE: 'OP'})), True)
check('visibleWhen not a dict -> prints',
      _widget_visible({'id': 'w', 'type': 'text', 'config': {'visibleWhen': []}},
                      Ctx({TITLE: 'OP'})), True)

# T1081 rule (b): fail-open must be IMPLEMENTED. The masked row has NO key.
check('controller masked by role (key absent) -> prints',
      _widget_visible(widget(value='UW'), Ctx({})), True)
check('controller masked, condition would have matched -> prints',
      _widget_visible(widget(value='UW'), Ctx({'Inne': 'UW'})), True)

# ...and the distinction that keeps the fail-open honest: PRESENT-but-empty is a
# real answer and must still evaluate, or every blank cell would show everything.
check('controller present but empty -> evaluates (does not print)',
      _widget_visible(widget(value='UW'), Ctx({TITLE: ''})), False)

check('no record at all -> prints', _widget_visible(widget(), Ctx(None)), True)

# The measurement that made the above necessary: eval_node alone answers a
# confident False for a masked field, so an outer `hit is None` never fires.
tree = upgrade_visible_when({'conditions': [{'field': 'field_%d' % FID,
                                             'operator': 'equal', 'value': 'UW'}]})
check('eval_node on a masked field answers False, not None (why pruning exists)',
      eval_node(tree, lambda f: None), False)
check('pruning that same tree leaves nothing -> None -> caller shows',
      _drop_unreadable(tree, set()), None)
check('pruning keeps a readable leaf',
      _drop_unreadable(tree, {'field_%d' % FID}) is not None, True)

# Groups: a group emptied by pruning must vanish rather than vote.
grp = upgrade_visible_when({'conditions': [
    {'type': 'group', 'conditions': [{'field': 'field_%d' % FID,
                                      'operator': 'equal', 'value': 'UW'}]}]})
check('group with only unreadable leaves prunes to None',
      _drop_unreadable(grp, set()), None)

print('\n%s: %d passed, %d failed' % ('PASS' if not failed else 'FAIL', passed, failed))
sys.exit(1 if failed else 0)
