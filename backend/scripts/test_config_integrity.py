#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Headless regression test for the T68 config referential-integrity resolver
(backend/config_integrity.py). Pure stdlib + a fake psycopg2 cursor -- no DB, no
FastAPI -- so it runs anywhere python3 does and proves the detection core
(C1-C4) across every reference site: filter conditions (S1/S2), sort / group /
aggregation field refs (S3/S3b) and view-type-specific refs (S4: kanban stackBy,
calendar date / colour / title, chart x / series / measure).

The resolver only hits the cursor for two domain reads (select options for C3,
rating max for C4); everything else is decided from the in-memory field map the
caller passes, so a tiny fake cursor is enough for full coverage.

Run: python3 backend/scripts/test_config_integrity.py   (exit 0 = all passed).
"""
import os
import sys

_REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _REPO not in sys.path:
    sys.path.insert(0, _REPO)

import backend.config_integrity as ci  # noqa: E402


# --- fake cursor: serves only the two domain queries the resolver issues ------
class FakeCursor:
    """Minimal cursor. options = {fid: [label, ...]} backs database_selectoption
    (C3); ratings = {fid: max_value} backs database_ratingfield (C4); formulas =
    {fid: (formula_type, array_formula_type)} backs database_formulafield (the
    result-type detection _live_fields does for formulafield rows). Any other
    query returns empty so an unexpected read degrades to 'no domain' (skips the
    value check) rather than raising -- matching the resolver's own fallbacks."""

    def __init__(self, options=None, ratings=None, fieldrows=None, formulas=None):
        self._options = options or {}
        self._ratings = ratings or {}
        self._fieldrows = fieldrows or []   # (id, name, model) for _live_fields
        self._formulas = formulas or {}     # fid -> (formula_type, array_formula_type)
        self._mode = None
        self._fid = None

    def execute(self, sql, params=None):
        s = " ".join(sql.split())
        self._fid = params[0] if params else None
        if "database_formulafield" in s:
            self._mode = "formulas"   # _live_fields result-type detection
        elif "database_selectoption" in s:
            self._mode = "options"
        elif "database_ratingfield" in s:
            self._mode = "rating"
        elif "database_field" in s:
            self._mode = "fields"   # _live_fields schema fetch
        else:
            self._mode = None

    def fetchall(self):
        if self._mode == "options":
            # T1347: schema_lookup.select_options reads (id, value, color)
            return [(i, v, '') for i, v in enumerate(self._options.get(self._fid, []), 1)]
        if self._mode == "fields":
            return list(self._fieldrows)
        if self._mode == "formulas":
            wanted = set(self._fid or [])
            return [(fid, ft, aft) for fid, (ft, aft) in self._formulas.items() if fid in wanted]
        return []

    def fetchone(self):
        if self._mode == "rating":
            mx = self._ratings.get(self._fid)
            return (mx,) if mx is not None else None
        return None


# --- builders -----------------------------------------------------------------
def fields(*specs):
    """Build the {fid: {name, model, kind}} map the resolver expects.
    Each spec = (fid, name, baserow_model); kind is derived like _live_fields."""
    out = {}
    for fid, name, model in specs:
        out[fid] = {"name": name, "model": model, "kind": ci._MODEL_KIND.get(model)}
    return out


def cond(field, operator, value="", cid="c1"):
    return {"id": cid, "field": field, "operator": operator, "value": value}


def tree(*conditions):
    return {"logicalOperator": "and", "conditions": list(conditions)}


def ref(field, role, **kw):
    r = {"field": field, "role": role}
    r.update(kw)
    return r


def status_of(issues):
    """The single issue's status, or None when the list is empty (= valid)."""
    return issues[0]["status"] if issues else None


# --- tiny assert harness (mirrors the frontend test_*.cjs style) --------------
_passed = 0
_failed = 0


def check(label, got, want):
    global _passed, _failed
    if got == want:
        _passed += 1
        print("PASS  " + label)
    else:
        _failed += 1
        print("FAIL  " + label + "  got=%r want=%r" % (got, want))


def main():
    # One schema shared by the filter + ref tests.
    F = fields(
        (10, "Status",   "singleselectfield"),
        (11, "Tags",     "multipleselectfield"),
        (12, "Score",    "ratingfield"),
        (13, "Notes",    "textfield"),
        (14, "Amount",   "numberfield"),
        (15, "Due",      "datefield"),
        (16, "Created",  "createdonfield"),
        (17, "CalcDate", "formulafield"),
        (18, "RollupN",  "rollupfield"),
        (19, "Secret",   "passwordfield"),
        (20, "Parent",   "linkrowfield"),   # T1443: the link-based roles need one
    )
    _ROWS = [(fid, m["name"], m["model"]) for fid, m in F.items()]
    cur = FakeCursor(options={10: ["urgent", "low"], 11: ["a", "b"]}, ratings={12: 5}, fieldrows=_ROWS)
    V = lambda t: status_of(ci.validate_filter_tree(cur, 1, t, F))            # noqa: E731
    R = lambda r: status_of(ci.validate_field_refs(cur, 1, [r], F))          # noqa: E731

    # ---- filter conditions: C1-C4 (S1/S2) ----
    print("=== filter conditions (C1-C4) ===")
    check("C1 deleted field", V(tree(cond("field_999", "equal", "x"))), "field_deleted")
    check("C2 select op on text field", V(tree(cond("field_13", "single_select_is_any_of", "x"))), "type_incompatible")
    check("C3 dead select option", V(tree(cond("field_10", "single_select_is_any_of", "done,urgent"))), "option_removed")
    check("C3 surviving option valid", V(tree(cond("field_10", "single_select_is_any_of", "urgent"))), None)
    check("C4 rating operand above max", V(tree(cond("field_12", "higher_than", "6"))), "value_out_of_domain")
    check("C4 rating operand in range valid", V(tree(cond("field_12", "higher_than", "4"))), None)
    check("valid text equal", V(tree(cond("field_13", "equal", "hi"))), None)
    check("no-value op (text empty) valid", V(tree(cond("field_13", "empty", ""))), None)
    check("C2 op invalid after type change (rating + empty)", V(tree(cond("field_12", "empty", ""))), "type_incompatible")
    grp = {"type": "group", "logicalOperator": "or", "conditions": [cond("field_999", "equal", "x")]}
    check("nested group surfaces dead condition", V(tree(grp)), "field_deleted")

    # ---- sort / group / aggregation refs (S3/S3b) ----
    print("=== sort / group / aggregation refs ===")
    check("sort deleted field", R(ref("field_999", "sort")), "field_deleted")
    check("sort live field valid", R(ref("field_13", "sort")), None)
    # T876 narrowed _UNGROUPABLE_MODELS to passwordfield alone: grouping happens
    # client-side on already-fetched rows, so a formula/rollup groups like any
    # other value. These two used to assert the old blacklist and kept CI red
    # after the narrowing landed -- the code was right, the expectations stale.
    check("group on formula valid", R(ref("field_17", "group")), None)
    check("group on rollup valid", R(ref("field_18", "group")), None)
    check("group ungroupable (password)", R(ref("field_19", "group")), "type_incompatible")
    check("group on single-select valid", R(ref("field_10", "group")), None)
    check("aggregate numeric on text -> bad", R(ref("field_13", "aggregate", requires="numeric")), "type_incompatible")
    check("aggregate numeric on number valid", R(ref("field_14", "aggregate", requires="numeric")), None)
    check("aggregate numeric on rating valid", R(ref("field_12", "aggregate", requires="numeric")), None)
    check("aggregate distinct (no requires) on text valid", R(ref("field_13", "aggregate")), None)

    # ---- T1443: the five view types that had no reference checking at all ----
    # Every rule here mirrors what the WIDGET demands in its own setupIssue line,
    # so the warning and the widget can never disagree about the same field.
    print("=== T1443: timeline / tree / scheduler / matrix / route roles ===")
    check("scheduler_start on date valid",        R(ref("field_15", "scheduler_start")), None)
    check("scheduler_start on formula valid",     R(ref("field_17", "scheduler_start")), None)
    check("scheduler_start on text -> wrong type", R(ref("field_13", "scheduler_start")), "type_incompatible")
    check("scheduler_end on text -> wrong type",  R(ref("field_13", "scheduler_end")), "type_incompatible")
    check("timeline_start on date valid",         R(ref("field_15", "timeline_start")), None)
    check("timeline_end on text -> wrong type",   R(ref("field_13", "timeline_end")), "type_incompatible")
    # "a single select or a link" -- the Scheduler's own words.
    check("scheduler_resource on select valid",   R(ref("field_10", "scheduler_resource")), None)
    check("scheduler_resource on link valid",     R(ref("field_20", "scheduler_resource")), None)
    check("scheduler_resource on text -> wrong",  R(ref("field_13", "scheduler_resource")), "type_incompatible")
    check("matrix_row on link valid",             R(ref("field_20", "matrix_row")), None)
    check("matrix_row on text -> wrong type",     R(ref("field_13", "matrix_row")), "type_incompatible")
    # The COLUMN axis is stricter than the row axis, because the widget is:
    # "Choose the column field (a single select)".
    check("matrix_col on select valid",           R(ref("field_10", "matrix_col")), None)
    check("matrix_col on link -> wrong type",     R(ref("field_20", "matrix_col")), "type_incompatible")
    check("tree_parent on link valid",            R(ref("field_20", "tree_parent")), None)
    check("tree_parent on select -> wrong type",  R(ref("field_10", "tree_parent")), "type_incompatible")
    # route_location has NO type rule on purpose: the map geocodes an address, so
    # any field whose text can be geocoded is legitimate. Asserted so the absence
    # stays a decision -- a rule added later would warn about fields that work.
    check("route_location on text valid (C1 only)", R(ref("field_13", "route_location")), None)
    check("route_location on number valid (C1 only)", R(ref("field_14", "route_location")), None)
    # C1 reaches every new role for free, which is the symptom the ticket names:
    # an empty view whose cause is a deleted column.
    check("scheduler_start deleted field",        R(ref("field_999", "scheduler_start")), "field_deleted")
    check("tree_parent deleted field",            R(ref("field_999", "tree_parent")), "field_deleted")
    check("route_location deleted field",         R(ref("field_999", "route_location")), "field_deleted")
    check("aggregate date on number -> bad", R(ref("field_14", "aggregate", requires="date")), "type_incompatible")

    # ---- view-type-specific refs (S4) ----
    print("=== view-type refs (S4) ===")
    check("kanban_stack on single-select valid", R(ref("field_10", "kanban_stack")), None)
    check("kanban_stack on text -> wrong type", R(ref("field_13", "kanban_stack")), "type_incompatible")
    check("kanban_stack deleted field", R(ref("field_999", "kanban_stack")), "field_deleted")
    check("calendar_color on text -> wrong type", R(ref("field_13", "calendar_color")), "type_incompatible")
    check("calendar_color on single-select valid", R(ref("field_10", "calendar_color")), None)
    check("calendar_date on date valid", R(ref("field_15", "calendar_date")), None)
    check("calendar_date on created-on valid", R(ref("field_16", "calendar_date")), None)
    check("calendar_date on FORMULA valid (not mis-flagged)", R(ref("field_17", "calendar_date")), None)
    check("calendar_date on text -> wrong type", R(ref("field_13", "calendar_date")), "type_incompatible")
    check("calendar_title on text valid (C1 only)", R(ref("field_13", "calendar_title")), None)
    check("calendar_title deleted field", R(ref("field_999", "calendar_title")), "field_deleted")
    check("chart_x on text valid (C1 only)", R(ref("field_13", "chart_x")), None)
    check("chart_x deleted field", R(ref("field_999", "chart_x")), "field_deleted")
    check("chart_series on number valid (C1 only)", R(ref("field_14", "chart_series")), None)
    check("chart_series deleted field", R(ref("field_999", "chart_series")), "field_deleted")
    check("synthetic 'nr' column ignored", ci.validate_field_refs(cur, 1, [ref("nr", "sort")], F), [])

    # ---- source tagging + multi-tree pass ----
    print("=== source tagging ===")
    trees = [
        {"source": "developer", "tree": tree(cond("field_999", "equal", "x"))},
        {"source": "tab:Mine",  "tree": tree(cond("field_13", "equal", "ok"))},
    ]
    out = ci.validate_trees(cur, 1, trees)
    check("validate_trees flags only the dead tree", len(out), 1)
    check("validate_trees tags the source", (out[0].get("source") if out else None), "developer")

    # ---- select-token parsing shapes ----
    print("=== select token parsing ===")
    check("comma-joined labels", ci._select_tokens("done, urgent"), ["done", "urgent"])
    check("json array of objects", ci._select_tokens('[{"label":"x"},{"value":"y"}]'), ["x", "y"])
    check("empty -> none", ci._select_tokens(""), [])

    # ---- _live_fields: dynamic formula result-type detection ----
    # Regression for the false-positive C2 reported live: a Formula field
    # returning a NUMBER was hard-coded to kind "formula_text" (no live DB
    # read), so lower_than/higher_than got rejected as type_incompatible even
    # though the formula's actual result is numeric. _live_fields now reads
    # database_formulafield.formula_type/array_formula_type per field, same as
    # router_baserow.py already does for rendering.
    print("=== _live_fields formula result-type detection ===")
    _FROWS = [
        (20, "NumFormula",  "formulafield"),
        (21, "TextFormula", "formulafield"),
        (22, "DateFormula", "formulafield"),
    ]
    cur2 = FakeCursor(
        fieldrows=_FROWS,
        formulas={20: ("number", ""), 21: ("text", ""), 22: ("date", "")},
    )
    live = ci._live_fields(cur2, 1)
    check("numeric formula -> kind formula_number", live[20]["kind"], "formula_number")
    check("text formula -> kind formula_text (default)", live[21]["kind"], "formula_text")
    check("date formula -> kind date", live[22]["kind"], "date")
    check("numeric formula: lower_than now valid",
          status_of(ci.validate_filter_tree(cur2, 1, tree(cond("field_20", "lower_than", "10")))),
          None)
    check("text formula: lower_than still rejected (no over-broadening)",
          status_of(ci.validate_filter_tree(cur2, 1, tree(cond("field_21", "lower_than", "10")))),
          "type_incompatible")
    check("numeric formula: aggregate(numeric) now valid",
          status_of(ci.validate_field_refs(cur2, 1, [ref("field_20", "aggregate", requires="numeric")])),
          None)
    check("text formula: aggregate(numeric) still rejected",
          status_of(ci.validate_field_refs(cur2, 1, [ref("field_21", "aggregate", requires="numeric")])),
          "type_incompatible")

    # ---- S6: simulated pending change (proactive impact) ----
    # simulate_change seeds the SAME validators with a hypothetical schema, so
    # the assertions below prove "would break" detection for every change kind
    # without any new detection logic existing to drift out of sync.
    print("=== S6 simulate_change (proactive impact) ===")
    aft, s, r = ci.simulate_change(cur, 1, {"fieldId": 10, "kind": "retype", "newType": "text"}, F)
    check("retype flips the simulated kind", aft[10]["kind"], "text")
    check("retype would break a select op",
          status_of(ci.validate_filter_tree(cur, 1, tree(cond("field_10", "single_select_is_any_of", "urgent")), aft, s, r)),
          "type_incompatible")
    check("retype leaves other fields alone",
          status_of(ci.validate_filter_tree(cur, 1, tree(cond("field_13", "equal", "hi")), aft, s, r)),
          None)
    aft, s, r = ci.simulate_change(cur, 1, {"fieldId": 10, "kind": "options_removed", "removed": ["urgent"]}, F)
    check("option removal would break its condition",
          status_of(ci.validate_filter_tree(cur, 1, tree(cond("field_10", "single_select_is_any_of", "urgent")), aft, s, r)),
          "option_removed")
    check("option removal spares surviving labels",
          status_of(ci.validate_filter_tree(cur, 1, tree(cond("field_10", "single_select_is_any_of", "low")), aft, s, r)),
          None)
    aft, s, r = ci.simulate_change(cur, 1, {"fieldId": 12, "kind": "rating_max", "newMax": 3}, F)
    check("lowered rating max would break the operand",
          status_of(ci.validate_filter_tree(cur, 1, tree(cond("field_12", "higher_than", "4")), aft, s, r)),
          "value_out_of_domain")
    check("lowered rating max keeps in-range operands",
          status_of(ci.validate_filter_tree(cur, 1, tree(cond("field_12", "higher_than", "2")), aft, s, r)),
          None)
    aft, s, r = ci.simulate_change(cur, 1, {"fieldId": 13, "kind": "delete"}, F)
    check("delete simulation -> field_deleted",
          status_of(ci.validate_filter_tree(cur, 1, tree(cond("field_13", "equal", "x")), aft, s, r)),
          "field_deleted")
    check("Baserow type -> model is mechanical (single_select)",
          ci._model_for_type("single_select"), "singleselectfield")
    check("Baserow type -> model is mechanical (last_modified_by)",
          ci._model_for_type("last_modified_by"), "lastmodifiedbyfield")
    live = ci.validate_filter_tree(cur, 1, tree(cond("field_999", "equal", "x")), F)
    sim = ci.validate_filter_tree(cur, 1, tree(cond("field_999", "equal", "x")), aft, s, r)
    check("issue_key: pre-existing break diffs to empty",
          [i for i in sim if ci.issue_key(i) not in {ci.issue_key(x) for x in live}], [])

    # ---- S6: stored-config condition-tree discovery ----
    print("=== S6 find_condition_trees ===")
    blob = {
        "widgets": [{
            "shared": {"tableId": "861", "developerFilter": tree(cond("field_10", "equal", "x"))},
            "views": [{"typeConfig": {"quick": tree(cond("field_12", "equal", "2"))}}],
        }],
        "loose": tree(cond("field_13", "equal", "y")),
    }
    found = ci.find_condition_trees(blob)
    check("finder harvests every tree", len(found), 3)
    check("shared tree gets its own tableId", found[0][0], 861)
    check("per-view tree inherits the widget's shared tableId", found[1][0], 861)
    check("context-free tree stays None", found[2][0], None)
    found2 = ci.find_condition_trees({"layouts": [{"filters": tree(cond("field_13", "equal", "y"))}]},
                                     default_table="857")
    check("filename-implied table seeds the context", found2[0][0], 857)

    print("")
    print("RESULT: %d passed, %d failed" % (_passed, _failed))
    return 0 if _failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
