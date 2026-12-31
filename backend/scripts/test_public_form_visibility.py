#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""test_public_form_visibility.py -- T1533 slice 2.

Run: python3 backend/scripts/test_public_form_visibility.py   (plain python, no DB)

Conditional visibility on a PUBLIC form has two halves and they must agree. The
client decides what to draw; the server decides what may be written and what may
be demanded. If they disagree the failure is silent in both directions -- a value
the visitor typed is discarded, or a field they never saw blocks their submit.

The case this file exists for, and it is not the obvious one: a rule may point at
a controller the public form does NOT offer. That is "I cannot tell", and turning
it into False makes a dependent field vanish for a reason nobody can see.
Measured on the live engine before any of this was written: `equal` returned
False (field disappears) while `not_equal` and `empty` returned True -- so the
outcome depended on which operator the form's author picked for what is, to them,
the same question.
"""
import sys
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from backend.public_form_visibility import prune_to_offered, hidden_public_fields, _rules_payload   # noqa: E402

passed, failed = 0, []


def ok(name, cond, detail=None):
    global passed
    if cond:
        passed += 1
        print('  OK   ' + name)
    else:
        failed.append(name)
        print('  FAIL ' + name + ('  -- ' + repr(detail) if detail is not None else ''))


leaf = lambda fid, op, val=None: {"field": fid, "operator": op, **({"value": val} if val is not None else {})}
tree = lambda *cs, logic="and": {"logicalOperator": logic, "conditions": list(cs)}

print('=== pruning: a controller this form does not offer cannot decide anything ===')
ok('an offered controller survives',
   prune_to_offered(tree(leaf('field_1', 'equal', 'X')), {'field_1'}) is not None)
# The pair -- and the whole reason this module exists.
ok('an UNOFFERED controller is dropped, not falsified',
   prune_to_offered(tree(leaf('field_9', 'equal', 'X')), {'field_1'}) is None)
ok('a mixed rule keeps only what it can judge',
   len(prune_to_offered(tree(leaf('field_1', 'equal', 'X'), leaf('field_9', 'equal', 'Y')),
                        {'field_1'})['conditions']) == 1)
ok('a group emptied by pruning disappears with it',
   prune_to_offered(tree({"type": "group", "logicalOperator": "and",
                          "conditions": [leaf('field_9', 'equal', 'Y')]}), {'field_1'}) is None)
ok('a group that keeps something survives',
   prune_to_offered(tree({"type": "group", "logicalOperator": "and",
                          "conditions": [leaf('field_1', 'equal', 'Y')]}), {'field_1'}) is not None)

print('\n=== the hidden set: what the server will strip and stop demanding ===')
IDS = {'Kind': 'field_1', 'Detail': 'field_2'}
VW = {'Detail': tree(leaf('field_1', 'equal', 'other'))}
ok('the rule is met -> the field is NOT hidden',
   hidden_public_fields(VW, IDS, {'Kind': 'other'}) == set(),
   hidden_public_fields(VW, IDS, {'Kind': 'other'}))
# The pair.
ok('the rule is not met -> the field IS hidden',
   hidden_public_fields(VW, IDS, {'Kind': 'normal'}) == {'Detail'},
   hidden_public_fields(VW, IDS, {'Kind': 'normal'}))
ok('a field with no rule is never hidden',
   'Kind' not in hidden_public_fields(VW, IDS, {'Kind': 'normal'}))
ok('no rules at all -> nothing hidden', hidden_public_fields({}, IDS, {'Kind': 'x'}) == set())

print('\n=== "I cannot tell" stays visible, and this is the point ===')
VW_ABSENT = {'Detail': tree(leaf('field_77', 'equal', 'X'))}   # field_77 is not on this form
ok('a rule on an unoffered controller leaves the field VISIBLE',
   hidden_public_fields(VW_ABSENT, IDS, {}) == set(), hidden_public_fields(VW_ABSENT, IDS, {}))
# ...and the control: the same shape with an OFFERED controller does hide it, so
# the assertion above is not passing merely because nothing ever hides.
ok('control: the same rule on an OFFERED controller hides it',
   hidden_public_fields({'Detail': tree(leaf('field_1', 'equal', 'X'))}, IDS, {}) == {'Detail'})

# A SECOND way to reach "cannot tell", and the guard needs it: a rule that
# SURVIVES pruning (its controller is offered) but still evaluates to nothing,
# because the operator belongs to a newer build. Pruning cannot produce this
# case, so without it the "nothing evaluable == visible" line is never executed
# by the tests -- found by mutation: flipping that line kept the suite green.
VW_FUTURE = {'Detail': tree(leaf('field_1', 'operator_from_a_newer_build', 'X'))}
ok('an operator this build does not know leaves the field VISIBLE',
   hidden_public_fields(VW_FUTURE, IDS, {'Kind': 'anything'}) == set(),
   hidden_public_fields(VW_FUTURE, IDS, {'Kind': 'anything'}))

print('\n=== a hidden controller cascades, and OR can still rescue ===')
IDS3 = {'A': 'field_1', 'B': 'field_2', 'C': 'field_3'}
chain = {'B': tree(leaf('field_1', 'equal', 'go')),
         'C': tree(leaf('field_2', 'equal', 'go'))}
ok('B hidden -> C hidden too (and cascades)',
   hidden_public_fields(chain, IDS3, {'A': 'stop', 'B': 'go'}) == {'B', 'C'},
   hidden_public_fields(chain, IDS3, {'A': 'stop', 'B': 'go'}))
ok('control: A satisfied -> neither is hidden',
   hidden_public_fields(chain, IDS3, {'A': 'go', 'B': 'go'}) == set())
or_rule = {'C': tree(leaf('field_1', 'equal', 'go'), leaf('field_2', 'equal', 'go'), logic='or')}
ok('OR shows the field when the OTHER arm is satisfied',
   hidden_public_fields(or_rule, IDS3, {'A': 'stop', 'B': 'go'}) == set(),
   hidden_public_fields(or_rule, IDS3, {'A': 'stop', 'B': 'go'}))

print('\n=== steps: one per form SECTION, and what that does NOT decide ===')
router = (ROOT / 'backend' / 'router_public_form.py').read_text(encoding='utf-8')
ok('the projection carries steps', '"steps": []' in router and 'out["steps"]' in router)
ok('a step is built from the form SECTIONS, not the flat field list',
   '_sec_of' in router and 'form.get("sections")' in router)
_RULE = {'logicalOperator': 'and', 'conditions': [{'field': 'field_2', 'operator': 'equal', 'value': 'x'}]}
_shipped = _rules_payload({'steps': [1], 'visibleWhen': {'a': _RULE}, 'fieldIdByName': {'b': 'field_2'}, 'schemaMap': {'c': 3}})
ok('the payload ships them', _shipped['steps'] == [1])
body_src = (ROOT / 'frontend' / 'src' / 'components' / 'PublicFormBody.jsx').read_text(encoding='utf-8')
ok('fewer than two steps means no step bar', 'steps.length > 1' in body_src)
ok('the step bar is a toolbar (touch rule keys on it)', 'data-toolbar' in body_src)
ok('Next validates only the CURRENT step', 'missingHere' in body_src)
# T152, and the reason it is safe to copy: a hidden field is filtered OUT of
# `shown` before missingHere reads it, so it cannot be missing.
ok('a hidden field cannot block Next (it is not in the step at all)',
   'const all = form.fields.filter(f => !hidden.has(f.name));' in body_src)
ok('clearing the form returns to the first step', 'setStep(0)' in body_src)
# The note both sides must carry while the question is open -- if someone deletes
# it, this assertion says so, because without it two files look like a convention.
modal = (ROOT / 'frontend' / 'src' / 'components' / 'RecordFormModal.jsx').read_text(encoding='utf-8')
ok('the public side records that an empty step is an OPEN question',
   'NOT a considered choice' in body_src or 'NOT a considered' in body_src or 'not a considered choice' in body_src.lower())
ok('...and so does the panel side', 'OPEN QUESTION, NOT A RULE (T1533)' in modal)

print('\n=== the two halves are wired, not merely present ===')
router = (ROOT / 'backend' / 'router_public_form.py').read_text(encoding='utf-8')
ok('the submit path strips hidden values', 'hidden_public_fields(' in router and 'values.pop(' in router)
# T1742: the order used to be a property of ONE call site, repeated by hand and
# absent from the preview route. It is now a property of _apply_visibility, so
# assert it there -- and assert that BOTH submits go through it, which is the
# half that was actually missing.
_helper = router[router.index('def _apply_visibility'):router.index('def _merge_locks')]
ok('required is checked AFTER the strip, inside one helper',
   _helper.index('values.pop(') < _helper.index('_required_errors('))
ok('both submits go through that helper, not just the anonymous one',
   router.count('_apply_visibility(proj, values)') == 2)
ok('the payload ships the rules', _shipped['visibleWhen'] == {'a': _RULE})
ok('...and the id<->name bridge they need',
   _shipped['fieldIds'] == {'b': 'field_2'} and _shipped['schemaMap'] == {'c': 3})
body = (ROOT / 'frontend' / 'src' / 'components' / 'PublicFormBody.jsx').read_text(encoding='utf-8')
ok('the client hides the field', 'filter(f => !hidden.has(f.name))' in body)
ok('...and does not submit its value', 'if (hidden.has(f.name)) continue;' in body)
ok('the client prunes the SAME way the server does', 'function pruneToOffered' in body)

print()
print(f'{passed} passed, {len(failed)} failed' + (': ' + ', '.join(failed) if failed else ''))
sys.exit(1 if failed else 0)
