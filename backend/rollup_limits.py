# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2695 -- what one conditional rollup may hold and compile to. Far above what the
editor produces."""
MAX_AGG_CHARS = 10_000
MAX_CONDITIONS = 500
MAX_VALUE_CHARS = 50_000           # all condition values of one rollup together
MAX_FORMULA_CHARS = 1_000_000


def _filter_size(node):
    """(conditions, characters of their values) of a filter tree."""
    n = chars = 0
    todo = [node]
    while todo:
        item = todo.pop()
        if not isinstance(item, dict):
            continue
        if isinstance(item.get("conditions"), list):
            todo.extend(item["conditions"])
        else:
            n += 1
            chars += len(str(item.get("value", "")))
    return n, chars


def too_large(i, rollup):
    """The sentences for rollup number `i` of a saved config; [] when it fits."""
    errs = []
    conditions, chars = _filter_size(rollup.get("filter"))
    if conditions > MAX_CONDITIONS or chars > MAX_VALUE_CHARS:
        errs.append("rollups[%d] the filter is too large (up to %d conditions and %d characters of values)"
                    % (i, MAX_CONDITIONS, MAX_VALUE_CHARS))
    if len(str(rollup.get("aggFormula") or "")) > MAX_AGG_CHARS:
        errs.append("rollups[%d] the aggregation formula is longer than %d characters" % (i, MAX_AGG_CHARS))
    return errs
