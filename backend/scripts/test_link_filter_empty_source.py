#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What an EMPTY source-row read does to a link filter (T1571).

The question this answers is a direction, not a preference: when
`_source_row_values` cannot read the source row and hands back `{}`, does the
resulting filter let through MORE rows or FEWER? Everything else in T1571 --
whether that handler should substitute or refuse -- follows from the answer, and
guessing it in a permissions path would be worse than leaving the question open.

Measured here on the real resolver, no database: a dynamic condition whose value
comes from the source row resolves EMPTY, and `onEmpty` defaults to `skip`,
which DROPS the condition. A dropped condition is one fewer restriction. So an
unreadable source row WIDENS the filter -- the same direction as the two layout
reads T1422 changed to refuse, in this same file, for this same reason.

That is why the handler refuses instead of substituting, and this file exists so
the next person does not have to re-derive it.
"""
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
PASS = FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("  ok  %s" % name)
    else:
        FAIL += 1
        print("FAIL  %s%s" % (name, ("\n      " + detail) if detail else ""))


from backend.scripts.skip_policy import skip_import  # noqa: E402
try:
    from backend.permissions_linkfilter import _resolve_dynamic_filter_values as resolve
except Exception as e:                      # pragma: no cover - env-dependent
    skip_import("test_link_filter_empty_source", e)


def _leaf(f):
    """Every leaf condition in a resolved filter, at any depth."""
    out = []
    if isinstance(f, dict):
        if f.get("type") == "condition" or ("field" in f and "operator" in f):
            out.append(f)
        for k in ("conditions", "filters", "groups"):
            for c in f.get(k) or []:
                out.extend(_leaf(c))
    return out


# One dynamic condition: "the target's owner must equal the SOURCE row's owner".
FILTER = {"logicalOperator": "and", "conditions": [
    {"id": "c1", "type": "condition", "field": "field_9", "operator": "equal",
     "value": {"kind": "field", "fieldId": "field_5"}},
]}

print("-- with the source row READ --")
got = resolve(FILTER, {"field_5": 42}, None)
leaves = _leaf(got)
check("the condition survives", len(leaves) == 1, str(got))
check("...and carries the source row's value", leaves and leaves[0].get("value") == 42,
      str(leaves[:1]))

print("-- with the source row UNREADABLE ({} substituted) --")
empty = resolve(FILTER, {}, None)
leaves_empty = _leaf(empty)
check("the condition is DROPPED, not kept", not leaves_empty, str(empty))
check("so the filter restricts LESS than it should -- it WIDENS", not leaves_empty,
      "this is the direction the whole ticket turns on")

print("-- unless the filter's author asked for strict --")
# `onEmpty` lives on the dynamic VALUE, not on the condition -- my first probe put
# it on the condition and read as "strict does not work". It was the probe that was
# wrong, and the difference matters: a probe aimed at the wrong key would have had
# this file reporting a defect in a permissions resolver that has none.
strict = {"logicalOperator": "and", "conditions": [
    {"id": "c1", "type": "condition", "field": "field_9", "operator": "equal",
     "value": {"kind": "field", "fieldId": "field_5", "onEmpty": "strict"}}]}
got_strict = resolve(strict, {}, None)
sl = _leaf(got_strict)
check("onEmpty=strict keeps a condition instead of dropping it", bool(sl), str(got_strict))
check("...and a POSITIVE operator with an empty value matches NOTHING",
      sl and sl[0].get("operator") == "always_false", str(sl[:1]))
check("...which means the DEFAULT (skip) is the widening one",
      str((FILTER["conditions"][0]["value"]).get("onEmpty") or "skip") == "skip")

print("-- a plain literal filter is untouched either way --")
plain = {"logicalOperator": "and", "conditions": [
    {"id": "c2", "type": "condition", "field": "field_9", "operator": "equal", "value": 7}]}
check("a filter with no dynamic value survives an empty source row",
      len(_leaf(resolve(plain, {}, None))) == 1, str(resolve(plain, {}, None)))

# ── and therefore: an unreadable source row REFUSES, it does not substitute ──
from backend.permissions_linkfilter import _source_row_values   # noqa: E402
try:
    from fastapi import HTTPException                            # noqa: E402
except Exception as e:                                           # pragma: no cover
    skip_import("test_link_filter_empty_source", e)


class _Boom:
    """A cursor whose read fails -- and whose ROLLBACK fails too, which is the
    shape the handler actually guards (the rollback is why the older ratchet
    could not see this handler at all)."""
    def __init__(self):
        self.calls = 0
    def execute(self, *a, **k):
        self.calls += 1
        raise RuntimeError('connection lost')
    def fetchall(self):
        raise RuntimeError('connection lost')


try:
    _source_row_values(_Boom(), 7, 3, ['field_5'])
    check("an unreadable source row REFUSES instead of returning {}", False,
          "it returned instead of raising -- the filter would silently widen")
except HTTPException as exc:
    check("an unreadable source row REFUSES instead of returning {}", exc.status_code == 503,
          "status %s" % exc.status_code)
    check("...and says the rules were unavailable, not that access was denied",
          'unreadable' in str(exc.detail).lower(), str(exc.detail))
except Exception as exc:                                          # pragma: no cover
    check("an unreadable source row REFUSES instead of returning {}", False,
          "raised %s instead of HTTPException" % type(exc).__name__)

# The validated cases are NOT failures and must keep answering {}: there is
# genuinely nothing to read, and refusing those would turn a well-formed filter
# into a 503 for every request.
check("a non-numeric table id still answers {} (nothing to read is not a failure)",
      _source_row_values(_Boom(), 'abc', 3, ['field_5']) == {})
check("no valid field ids still answers {}",
      _source_row_values(_Boom(), 7, 3, ['not_a_field']) == {})

print("\n%d passed, %d failed" % (PASS, FAIL))
sys.exit(1 if FAIL else 0)
