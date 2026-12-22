# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/filter_drops.py -- T2301: what a skipped filter condition did to the answer.
#
# filters_sql leaves out a leaf it cannot build (unknown operator for the field
# type, unreadable operand, unknown field) and the answer changes. Since T1999 an
# API caller gets 422 for ANY such leaf. The panel stays on 200 (a widget must not
# go blank over one stale condition) but, since T2301, is told about the leaves
# that made its answer WIDER than the saved filter, so the widget can show a marker.
#
# Which drops widen is a property of the filter TREE, not of the leaf:
#   * a leaf in an AND chain        -> one restriction fewer: WIDER;
#   * a leaf in an OR group that keeps another alternative -> one alternative
#     fewer: NARROWER (the all-columns search is exactly this shape -- an OR of
#     `contains` over every column; a column it cannot search narrows nothing
#     the reader would miss, so it gets no marker);
#   * a group left with NO part vanishes -- its parent sees no condition: WIDER
#     (an OR parent with another alternative re-marks it NARROWER, as above);
#   * a kept child keeps its own marks (a wider alternative widens the union).


class GroupDrops:
    """Drop bookkeeping for ONE group of filters_sql.build_group. `sink` is the
    caller's `dropped` list (or None): every leaf lands there once, as the API
    has always seen it; `widens` on the same dict is settled when the group ends."""

    def __init__(self, sink):
        self.sink, self.own, self.gone, self.kept = sink, [], [], []

    def drop(self, entry):
        entry["widens"] = True
        self.own.append(entry)
        if self.sink is not None:
            self.sink.append(entry)

    def child(self, built, drops):
        (self.kept if built else self.gone).extend(drops)

    def settle(self, op, has_parts):
        """-> every drop under this group, `widens` decided for THIS group's answer."""
        alln = self.own + self.gone + self.kept
        if not has_parts:
            for e in alln:
                e["widens"] = True
        else:
            for e in self.own + self.gone:
                e["widens"] = (op == "AND")
        return alln


def drops_from_seen(seen, dropped):
    """router_stat's Python evaluator treats a leaf it cannot evaluate as TRUE --
    in an OR as well -- so every drop there widens. `seen` holds its per-request
    warn keys (field, operator, uidt, why)."""
    if dropped is None:
        return
    for f, oper, _uidt, why in sorted(seen):
        dropped.append({"field": f, "name": f, "operator": oper, "reason": why, "widens": True})


def panel_dropped(dropped):
    """-> [{field, name, operator, reason}] the panel signals: only the drops that
    made the answer WIDER, one per (field, operator, reason). Entries already in
    this shape (no `widens`) pass, so a merged list can be passed again."""
    out, seen = [], set()
    for e in dropped or ():
        if not isinstance(e, dict) or not e.get("widens", True):
            continue
        key = (str(e.get("field")), str(e.get("operator")), str(e.get("reason")))
        if key in seen:
            continue
        seen.add(key)
        out.append({"field": key[0], "name": str(e.get("name") or key[0]),
                    "operator": key[1], "reason": key[2]})
    return out


def with_drops(payload, dropped):
    """`payload` plus `dropped_conditions` when anything widened (dict, in place)."""
    d = panel_dropped(dropped)
    if d:
        payload["dropped_conditions"] = d
    return payload
