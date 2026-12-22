#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_proposal_contract.py
# T1754 S1 -- the Proposal allowlist, checked from both sides.
# Run from repo root:  python3 backend/scripts/test_proposal_contract.py
#
# Two halves, and the second is the one that keeps the first honest:
#
#   A. NOTHING OFF THE LIST GETS THROUGH. An op naming a route nobody allowed
#      is refused -- the check the ticket asks for, plus the shapes an attacker
#      or a confused model actually produces (absolute URLs, traversal, a
#      neighbouring route that differs by one segment).
#   B. NOTHING ON THE LIST IS FICTION. Every allowlisted (method, path) is
#      matched against the app's OWN routing table. An allowlist entry for a
#      route that does not exist is not a harmless leftover: it reads exactly
#      like a working one, and the feature standing on it fails at runtime with
#      no clue pointing back here. Rename a route and this test names it.
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend.scripts.skip_policy import skip_import          # noqa: E402
from backend.proposal import (                               # noqa: E402
    ALLOWED_OPS, OpError, endpoint_allowed, validate_op, validate_proposal,
)

try:
    from backend.main import app
except Exception as e:                                       # pragma: no cover
    skip_import("test_proposal_contract", e)

FAILS = []


def check(name, cond):
    print(('PASS ' if cond else 'FAIL ') + name)
    if not cond:
        FAILS.append(name)


def refused(op):
    """Did validate_op refuse this op? Returns the message, or None if it passed."""
    try:
        validate_op(op)
        return None
    except OpError as e:
        return str(e)


def good_op(**over):
    op = {"kind": "row.update", "method": "PATCH",
          "endpoint": "/api/baserow/tables/{table_id}/data/{row_id}",
          "target": {"tableId": 938, "rowId": 7},
          "payload": {"field_1": "x"}}
    op.update(over)
    return op


# ════════════════════════════════════════════════════════════════
# A. the allowlist refuses
# ════════════════════════════════════════════════════════════════
check('a well-formed allowlisted op passes', refused(good_op()) is None)

# The ticket's own acceptance case.
off_list = refused(good_op(endpoint="/api/baserow/tables/{table_id}/rows/bulk-delete"))
check('an op naming a route that is NOT on the list is refused', off_list is not None)
check('the refusal names the route and the kind',
      off_list and 'bulk-delete' in off_list and 'row.update' in off_list)

check('a route allowed for ANOTHER kind is still refused for this one',
      refused(good_op(endpoint="/api/page-config/{page_id}", method="POST")) is not None)
check('the right route with the WRONG method is refused',
      refused(good_op(method="POST")) is not None)
check('an unknown kind is refused',
      refused(good_op(kind="row.obliterate")) is not None)
check('an empty kind is refused', refused(good_op(kind="")) is not None)

# Shapes that a confused model or a tampered payload actually produces.
for bad, why in [
    ("https://evil.example/api/baserow/tables/1/data/2", "absolute URL"),
    ("//evil.example/api/page-config/x", "protocol-relative URL"),
    ("/api/baserow/tables/{table_id}/data/{row_id}/../../rows/bulk-delete", "traversal"),
    ("/api/baserow/tables/{table_id}/data/{row_id}?x=1", "query string"),
    ("/api/baserow/tables/{table_id}/data/{row_id} ", "trailing space"),
    ("/api/baserow/tables/{table_id}/data/{row_id}/", "trailing slash"),
    ("/API/baserow/tables/{table_id}/data/{row_id}", "case-shifted path"),
    ("", "empty path"),
]:
    check('refused: %s' % why, refused(good_op(endpoint=bad)) is not None)

check('a prefix of an allowed route is not allowed',
      refused(good_op(kind="row.create", method="POST",
                      endpoint="/api/baserow/tables/{table_id}")) is not None)
check('an op without a target is refused (nothing says WHAT it acts on)',
      refused(good_op(target=None)) is not None)
check('an op with an empty target is refused', refused(good_op(target={})) is not None)
check('a payload that is not an object or list is refused',
      refused(good_op(payload="field_1=x")) is not None)
check('an absent payload is fine (a DELETE-shaped op carries none)',
      refused(good_op(payload=None)) is None)

# Publishing an automation is deliberately NOT reachable -- "never auto-publish"
# survives by the route being absent from the list, so assert the absence.
check('automation PUBLISH is on no list (never auto-publish)',
      not any(endpoint_allowed(k, "POST", "/api/automations/{wf_id}/publish")
              for k in ALLOWED_OPS))
check('bulk-delete is on no list at all',
      not any(endpoint_allowed(k, "POST", "/api/baserow/tables/{table_id}/rows/bulk-delete")
              for k in ALLOWED_OPS))

# ---- whole proposals --------------------------------------------------------
def refused_prop(p):
    try:
        validate_proposal(p)
        return None
    except OpError as e:
        return str(e)


ok_prop = {"id": "p1", "source": "fill-fields", "summary": "Fill 2 fields",
           "risk": "low", "ops": [good_op(), good_op()]}
check('a whole valid proposal passes', refused_prop(ok_prop) is None)
check('ONE bad op poisons the whole proposal -- no partial acceptance',
      refused_prop({**ok_prop, "ops": [good_op(), good_op(endpoint="/api/nope")]}) is not None)
check('the refusal names WHICH op failed',
      'ops[1]' in refused_prop({**ok_prop, "ops": [good_op(), good_op(endpoint="/api/nope")]}))
check('an empty ops list is refused', refused_prop({**ok_prop, "ops": []}) is not None)
check('a non-list ops is refused', refused_prop({**ok_prop, "ops": "everything"}) is not None)
check('an unknown risk is refused', refused_prop({**ok_prop, "risk": "spicy"}) is not None)
check('the op ceiling holds', refused_prop({**ok_prop, "ops": [good_op()] * 51}) is not None)
check('normalisation keeps the ops in order and drops nothing',
      len(validate_proposal(ok_prop)["ops"]) == 2)

# NEGATIVE CONTROL, as the ticket requires -- and RUN, not asserted in the
# abstract. Measured 2026-09-19: replacing the comparison in
# proposal.endpoint_allowed with `return True` turned TWELVE assertions above
# red, including "automation PUBLISH is on no list (never auto-publish)".
# Restoring it turned them green again. A gate nobody has seen fail is a gate
# nobody has tested; the two checks below are the cheap canary that keeps that
# property between runs -- if endpoint_allowed ever starts saying True for
# something absent, every refusal above becomes vacuous and these fire first.
check('NEGATIVE CONTROL: endpoint_allowed says False for an absent route',
      endpoint_allowed("row.update", "DELETE", "/api/baserow/tables/{table_id}/data/{row_id}") is False)
check('NEGATIVE CONTROL: endpoint_allowed says True for a present one',
      endpoint_allowed("row.update", "PATCH", "/api/baserow/tables/{table_id}/data/{row_id}") is True)

# ════════════════════════════════════════════════════════════════
# B. every allowlisted route really exists
# ════════════════════════════════════════════════════════════════
registered = set()
for r in app.routes:
    path = getattr(r, "path", "")
    for m in (getattr(r, "methods", None) or ()):
        registered.add((m, path))

print("-- %d (method, path) pairs registered --" % len(registered))
missing = []
for kind, entries in sorted(ALLOWED_OPS.items()):
    for method, path in entries:
        ok = (method, path) in registered
        check('route exists: %-6s %-52s [%s]' % (method, path, kind), ok)
        if not ok:
            missing.append((kind, method, path))

if missing:
    print()
    print('  An allowlist entry names a route the app does not serve. Either the')
    print('  route was renamed (update backend/proposal.py in that commit) or the')
    print('  entry was a guess. A stale allowlist refuses everything while looking')
    print('  exactly like a working one.')
    for kind, method, path in missing:
        print('    %-18s %s %s' % (kind, method, path))

print()
if FAILS:
    print('FAILED %d:' % len(FAILS))
    for f in FAILS:
        print('  - ' + f)
    sys.exit(1)
print('proposal contract OK (%d kinds, %d allowlisted routes)'
      % (len(ALLOWED_OPS), sum(len(v) for v in ALLOWED_OPS.values())))
