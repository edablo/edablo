# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2430 -- what the filter compiler will not take from a client.

* the field TYPE: `fieldUidt` in a condition is a hint for fields whose result type
  the stored model does not say (formula / lookup / rollup / count). For any other
  field the server's own model decides -- a text field sent as "Checkbox" used to be
  compiled by the boolean builder against a text column;
* the SIZE: LIVE's biggest tree is 2 levels and 33 trees of 11 conditions (measured
  2026-12-17); eight levels and 500 conditions are far above that and far below a
  RecursionError or thousands of EXISTS on a shared database.
"""
from fastapi import HTTPException
from .filter_tree_shape import MAX_FILTER_DEPTH

MAX_FILTER_NODES = 500
_UIDT_HINT_MODELS = frozenset(("formulafield", "lookupfield", "rollupfield", "countfield"))
_UIDT_HINTS = frozenset(("Formula", "FormulaDate", "FormulaBoolean", "Lookup", "Rollup", "Count"))


def trusted_uidt(raw, fmodel):
    raw = raw if isinstance(raw, str) else ""
    return raw if (fmodel in _UIDT_HINT_MODELS and raw in _UIDT_HINTS) else ""


class FilterBudget:
    """One per compiled tree: `group(depth)` for every group, `leaf()` for every condition."""

    def __init__(self):
        self.nodes = 0

    def _spend(self, depth=1):
        self.nodes += 1
        if depth > MAX_FILTER_DEPTH or self.nodes > MAX_FILTER_NODES:
            raise HTTPException(400, "This filter is too large (limit %d levels, %d conditions)."
                                % (MAX_FILTER_DEPTH, MAX_FILTER_NODES))

    group = _spend

    def leaf(self):
        self._spend()
