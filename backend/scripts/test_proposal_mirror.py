#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T1754: the Proposal allowlist exists TWICE, so make the mirror provable.

backend/proposal.py validates a proposal when the server issues it;
frontend/src/state/proposalOps.js checks it again in the client, immediately
before the client makes the write calls. Both copies are wanted -- the client is
the thing doing the writing and must not trust a payload arriving over the wire,
even one the server just produced.

What is NOT wanted is the usual consequence of two copies. T1756 (2026-09-19)
found the field-transition rule implemented twice and disagreeing in two places
-- the server honoured `to: '*'` and the panel did not; the server gave the
owner a bypass and the panel did not -- with NEITHER side looking wrong on its
own. That is the mechanism, not bad luck: copies drift where no single side can
see it, so the drift surfaces only when somebody deliberately puts them side by
side. This test is that somebody.

Proven red in BOTH directions before being trusted (2026-09-19): adding
bulk-delete to the JS alone reported `HOLE: the client would run POST
.../rows/bulk-delete -- the server allows no such op` and also tripped the
bulk-delete absence check; adding page-config/duplicate to the Python alone
reported `BROKEN: the server may issue ... -- the client would refuse it`.
Each message names the DIRECTION of the drift, because the two directions
have different consequences and different fixes.

The invariant here is stricter than the T1021 operator mirror, and deliberately
SYMMETRIC:
  * a route in the JS that is not in the Python is a HOLE -- the client would
    execute an op the server would have refused;
  * a route in the Python that is not in the JS silently BREAKS a feature -- the
    server issues a proposal the client then declines to run, and the user sees
    a button that does nothing.
Neither is acceptable, so the two sets must be EQUAL. There is no allowlist of
permitted differences, on purpose: the moment one exists, it is where the next
difference goes.

Pure stdlib -- no FastAPI, no node. The Python side is read with `ast` (the
module imports relatively and cannot be imported flat here); the JS side is
parsed with a small reader for the literal this file is required to keep in a
plain, quoted, two-element-array shape.

Run: python3 backend/scripts/test_proposal_mirror.py   (exit 0 = all passed).
"""
import ast
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PY = os.path.join(ROOT, "backend", "proposal.py")
JS = os.path.join(ROOT, "frontend", "src", "state", "proposalOps.js")

FAILS = []


def check(name, cond):
    print(('PASS ' if cond else 'FAIL ') + name)
    if not cond:
        FAILS.append(name)


def py_allowlist():
    """ALLOWED_OPS out of proposal.py -> {kind: {(METHOD, path), ...}}."""
    tree = ast.parse(open(PY, encoding="utf-8").read(), filename=PY)
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        if not any(getattr(t, "id", None) == "ALLOWED_OPS" for t in node.targets):
            continue
        raw = ast.literal_eval(node.value)
        return {k: {(m.upper(), p) for m, p in v} for k, v in raw.items()}
    raise SystemExit("ALLOWED_OPS not found in %s -- did it move or get computed?" % PY)


# [a-z_.]: T2071 added record_layout.save / record_form.save -- the first kinds
# with an underscore. Without it the reader silently skipped them and reported
# the Python side as BROKEN for routes the JS plainly carried.
_JS_KIND = re.compile(r"'([a-z_.]+)'\s*:\s*\[(.*?)\]\s*,\s*\n\s*(?='|\})", re.S)
_JS_PAIR = re.compile(r"\[\s*'([A-Z]+)'\s*,\s*'([^']+)'\s*\]")


def js_allowlist():
    """ALLOWED_OPS out of proposalOps.js -> the same shape.

    Reads only the literal, never executes it. If the shape ever stops being
    plain quoted pairs this raises rather than silently matching nothing -- an
    empty parse would make the whole comparison pass vacuously, which is the
    one failure mode a mirror test must not have."""
    src = open(JS, encoding="utf-8").read()
    start = src.index("export const ALLOWED_OPS")
    body = src[start:src.index("\n};", start)]
    out = {}
    for kind, chunk in _JS_KIND.findall(body + "\n}"):
        pairs = {(m.upper(), p) for m, p in _JS_PAIR.findall(chunk)}
        if not pairs:
            raise SystemExit(
                "kind %r in %s parsed to ZERO routes -- the literal's shape changed.\n"
                "A mirror test that parses nothing passes everything; fix the reader "
                "or keep the literal as plain quoted ['METHOD', '/path'] pairs." % (kind, JS))
        out[kind] = pairs
    if not out:
        raise SystemExit("parsed ZERO kinds out of %s -- see the note above." % JS)
    return out


py = py_allowlist()
js = js_allowlist()

print("-- python: %d kinds / %d routes | js: %d kinds / %d routes --"
      % (len(py), sum(len(v) for v in py.values()),
         len(js), sum(len(v) for v in js.values())))

check('both sides parsed to something (a vacuous mirror passes everything)',
      bool(py) and bool(js))
check('the same op KINDS on both sides', set(py) == set(js))

for kind in sorted(set(py) | set(js)):
    p, j = py.get(kind, set()), js.get(kind, set())
    only_js = j - p
    only_py = p - j
    check('%-18s routes match exactly' % kind, p == j)
    for method, path in sorted(only_js):
        print('      HOLE: the client would run %s %s -- the server allows no such op'
              % (method, path))
    for method, path in sorted(only_py):
        print('      BROKEN: the server may issue %s %s -- the client would refuse it'
              % (method, path))

# The absences that are RULES, asserted on both sides so neither can quietly
# regain them (see test_proposal_contract.py for why they are absences at all).
# T2071 widened the list to every delete route and the LIVE publish: the build
# ops arrived with inverses that call DELETE, and the one place that must never
# learn those routes is the allowlist itself. T2113 then took field.delete and
# table.delete OFF this list the documented way (own kind, risk high, one op,
# typed name, backup) -- so they are asserted PRESENT on both sides below, with
# the shape that makes them safe asserted in test_proposal_build_ops.py.
for method, path, why in [
    ("POST", "/api/automations/{wf_id}/publish", "never auto-publish"),
    ("POST", "/api/interface/publish", "publish DEV->LIVE is never an op"),
    ("POST", "/api/baserow/tables/{table_id}/rows/bulk-delete", "AI never bulk-deletes"),
    ("DELETE", "/api/sidebar/unlinked-pages/{page_id}", "only ever an INVERSE, never an op"),
]:
    in_py = any((method, path) in v for v in py.values())
    in_js = any((method, path) in v for v in js.values())
    check('%s: absent from BOTH sides (%s)' % (path.rsplit('/', 1)[-1], why),
          not in_py and not in_js)

# T2113: the high-risk kinds exist on BOTH sides, each with exactly its routes.
for kind, routes in (
    # T2577: the data assistant's own two; row.trash took row DELETE off the list above
    # (alone, risk high, at most 20: test_ai_record_ops.py).
    ("row.duplicate", {("POST", "/api/baserow/tables/{table_id}/rows/{row_id}/duplicate")}),
    ("row.trash", {("DELETE", "/api/baserow/tables/{table_id}/rows/{row_id}")}),
    ("row.move", {("PATCH", "/api/baserow/tables/{table_id}/rows/{row_id}/move")}),   # T2580
    ("comment.create", {("POST", "/api/comments")}),   # T2578, the assistant's own too
    ("comment.resolve", {("POST", "/api/comments/{comment_id}/resolve")}),
    ("field.type_change", {("PATCH", "/api/raw/tables/{table_id}/fields/{field_id}"),
                           ("POST", "/api/raw/tables/{table_id}/fields/{field_id}/convert-relational-to-select")}),
    ("field.delete", {("DELETE", "/api/raw/tables/{table_id}/fields/{field_id}")}),
    ("table.delete", {("DELETE", "/api/raw/tables/{table_id}")}),
):
    check('T2113 high-risk kind %s present on both sides with its routes' % kind,
          py.get(kind) == routes and js.get(kind) == routes)

# T2578: what a step carries from the data is the same list on both sides
sys.path.insert(0, ROOT)
from backend import proposal_package as _pp   # noqa: E402
with open(os.path.join(ROOT, "frontend", "src", "state", "proposalPackage.js"), encoding="utf-8") as _f:
    _src = _f.read()
for _n in ("DATA_KINDS", "DATA_KEYS"):
    _m = re.search(r"const %s = \[([^\]]*)\]" % _n, _src)
    check('%s identical on both sides' % _n, bool(_m) and tuple(re.findall(r"'([^']+)'", _m.group(1))) == getattr(_pp, _n))

print()
if FAILS:
    print('FAILED %d:' % len(FAILS))
    for f in FAILS:
        print('  - ' + f)
    print()
    print('  The two copies of the Proposal allowlist have drifted. Edit BOTH')
    print('  (backend/proposal.py and frontend/src/state/proposalOps.js) in the')
    print('  same commit -- that is the whole reason this test exists.')
    sys.exit(1)
print('proposal allowlist mirror OK (%d kinds, %d routes, identical on both sides)'
      % (len(py), sum(len(v) for v in py.values())))
