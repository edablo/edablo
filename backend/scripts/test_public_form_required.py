#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T1742 -- `required` on the public form is a property of the FORM, not of the
payload the client chose to send.

The bug this pins down: `_required_errors` carried `if n in values and ...`, so a
required field was enforced only when the submitted body mentioned it. A POST
that simply OMITTED the key passed -- on the anonymous submit and on the designer
preview alike -- which is the one request a hostile client is most likely to make
and the one a browser never makes, so nothing on the happy path ever showed it.

The assertion that has to survive alongside it: a field hidden by a conditional
rule must STILL be exempt. That exemption used to be free, because the caller
stripped hidden fields out of `values` and `n in values` then read false. Iterate
the rule instead and the exemption has to be passed in explicitly -- get that
wrong and honest visitors are rejected over fields they were never shown, which
is a worse bug than the one being fixed.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend.public_form_visibility import _required_errors, _is_blank   # noqa: E402

PASS, FAIL = 0, []


def check(label, cond, extra=None):
    global PASS
    if cond:
        PASS += 1
    else:
        FAIL.append(label + (f'  [{extra}]' if extra is not None else ''))


def proj(required, editable=None):
    return {"required": set(required), "editable": list(editable or required)}


P = proj(["Email", "Name"])

# ── the fix itself ───────────────────────────────────────────────────────────
missing = _required_errors(P, {"Name": "Ada"})
check('⚠ a required key ABSENT from the body is rejected (the T1742 bug)',
      set(missing) == {"Email"}, missing)
check('...with the code validate_write uses, so one client renders both',
      missing.get("Email") == {"code": "required", "params": {}}, missing)
check('both missing -> both named, so the visitor fixes one round trip',
      set(_required_errors(P, {})) == {"Email", "Name"})
check('a full body passes', _required_errors(P, {"Email": "a@b.c", "Name": "Ada"}) == {})

# ── blank is blank however it arrives ────────────────────────────────────────
for val, why in ((None, 'null'), ('', 'empty string'), ('   ', 'whitespace only'), ([], 'empty list')):
    check(f'{why} counts as not filled in',
          set(_required_errors(P, {"Email": val, "Name": "Ada"})) == {"Email"}, val)

# ⚠ These are VALUES. A checkbox answered "no" and a number 0 are answers, and
# rejecting them would make a required checkbox impossible to satisfy with False.
for val, why in ((False, 'False (an unchecked required checkbox is still answered)'),
                 (0, 'zero'), ('0', 'the string zero')):
    check(f'{why} is a value, not a blank',
          _required_errors(P, {"Email": val, "Name": "Ada"}) == {}, val)

# ── the exemption that must survive the fix ──────────────────────────────────
check('⚠ a required field HIDDEN by a rule is exempt even though it is absent',
      _required_errors(P, {"Name": "Ada"}, hidden={"Email"}) == {})
check('...and hiding one field does not excuse the others',
      set(_required_errors(P, {}, hidden={"Email"})) == {"Name"})
check('hiding everything required leaves nothing to complain about',
      _required_errors(P, {}, hidden={"Email", "Name"}) == {})
check('a hidden field that WAS somehow submitted is still exempt (the strip may '
      'have run, but the rule is what decides)',
      _required_errors(P, {"Email": "", "Name": "Ada"}, hidden={"Email"}) == {})

# ── degenerate inputs must not throw on a public, unauthenticated path ───────
check('no projection (a field-list link) -> nothing required', _required_errors(None, {}) == {})
check('a form with no required fields -> nothing required', _required_errors(proj([]), {}) == {})

# ── the predicate is this module's own, deliberately ─────────────────────────
check('whitespace is blank HERE (router_recordform._is_blank says otherwise, and '
      'sharing it would have loosened every public form)', _is_blank('   ') is True)
check('False is not blank', _is_blank(False) is False)

print(f'{PASS} passed, {len(FAIL)} failed')
for f in FAIL:
    print('FAIL: ' + f)
sys.exit(1 if FAIL else 0)
