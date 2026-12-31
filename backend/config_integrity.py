# SPDX-License-Identifier: AGPL-3.0-or-later
"""Config referential integrity resolver (T68 S1).

The interface config holds "soft foreign keys" into the data schema: field_XXXX
references, single/multi-select option labels, and literal rating operands that
must sit inside a field's domain. When the data model changes some of these
quietly dangle -- the widget still renders but filters/groups/sorts by something
that no longer exists, with no signal. This module is the ONE resolver every
reference site shares (filters first; sort/group/aggregations/view-specific
follow in later slices) so the detection logic is never duplicated per widget.

Dependency-light by design (mirrors filters_sql.py): stdlib + a psycopg2 cursor
passed in by the caller. No FastAPI, no pg.py import, no router coupling.

Per-reference status (valid references are omitted from the report):
  field_deleted       -- field_XXXX no longer on the table (trashed/purged).
  type_incompatible   -- field exists but the operator is meaningless for its
                         current kind (was SingleSelect 'has any of', now text).
  option_removed      -- a single/multi-select condition names an option label
                         that no longer exists in the field's live option set.
  value_out_of_domain -- a literal operand can no longer occur (rating operand
                         outside 1..max after the max was lowered).

Cross-language mirrors (kept minimal; cannot be imported from the JS UI layer):
  _MODEL_KIND   mirrors router_baserow._TYPE_MAP + FilterControl/utils.getFieldKind
  _ALLOWED_OPS  mirrors FilterControl/utils.OPERATORS (operator keys per kind)
"""
import json
from .schema_lookup import field_catalog, select_options   # T1347


# Baserow model -> FilterControl "kind" (the operator family the UI groups by).
# Unknown models map to None so the type/domain checks are skipped rather than
# guessed (C1 field-existence still works for them).
_MODEL_KIND = {
    "textfield": "text", "longtextfield": "text", "emailfield": "text",
    "urlfield": "text", "phonenumberfield": "text",
    "numberfield": "number", "durationfield": "number",
    "datefield": "date", "createdonfield": "date", "lastmodifiedfield": "date",
    "booleanfield": "boolean",
    "singleselectfield": "singleSelect",
    "multipleselectfield": "multiSelect",
    "linkrowfield": "links",
    "filefield": "file",
    "ratingfield": "rating",
    "autonumberfield": "autonumber",
    "uuidfield": "uuid",
    "passwordfield": "password",
    "multiplecollaboratorsfield": "collaborators",
    "createdbyfield": "userSingle", "lastmodifiedbyfield": "userSingle",
    "formulafield": "formula_text",   # fallback default; _live_fields() overrides
                                       # this per-field from database_formulafield's
                                       # actual formula_type/array_formula_type
    "lookupfield": "lookup",
    "countfield": "formula_number", "rollupfield": "formula_number",
}

# Operator keys valid per kind (the subset of FilterControl/utils.OPERATORS the
# config can persist). Used only for C2 (type_incompatible). No-value + boolean
# operators are included so they never false-positive as incompatible.
_ALLOWED_OPS = {
    "text": {"equal", "not_equal", "contains", "contains_not", "contains_word",
             "doesnt_contain_word", "starts_with", "length_is_lower_than",
             "empty", "not_empty"},
    "number": {"equal", "not_equal", "higher_than", "higher_than_or_equal",
               "lower_than", "lower_than_or_equal", "contains", "contains_not",
               "starts_with", "is_even_and_whole",
               "empty", "not_empty"},
    "date": {"date_is", "date_is_not", "date_is_before", "date_is_on_or_before",
             "date_is_after", "date_is_on_or_after", "date_is_within",
             "day_of_month_is", "contains", "contains_not", "empty", "not_empty"},
    "boolean": {"boolean", "empty", "not_empty"},
    "singleSelect": {"contains", "contains_not", "contains_word",
                     "doesnt_contain_word", "starts_with", "equal", "not_equal",
                     "single_select_is_any_of", "single_select_is_none_of",
                     "empty", "not_empty"},
    "multiSelect": {"contains", "contains_not", "contains_word",
                    "doesnt_contain_word", "multiple_select_has",
                    "multiple_select_has_not",
                    "multiselect_has_all_of", "multiselect_is_exactly", "multiselect_is_not_exactly",
                    "multiselect_has_only", "multiselect_count_eq", "multiselect_count_gt",
                    "multiselect_count_lt", "multiselect_count_gte", "multiselect_count_lte",
                    "empty", "not_empty"},
    "links": {"link_row_has", "link_row_has_all_of", "link_row_has_not",
              "link_row_is_exactly", "link_row_is_not_exactly", "link_row_has_only",
              "link_row_contains", "link_row_not_contains",
              "link_count_eq", "link_count_gt", "link_count_lt", "link_count_gte", "link_count_lte",
              "empty", "not_empty"},
    "rating": {"equal", "not_equal", "higher_than", "higher_than_or_equal",
               "lower_than", "lower_than_or_equal"},
    "uuid": {"equal", "not_equal"},
    "autonumber": {"equal", "not_equal", "contains", "contains_not",
                   "starts_with",
                   "higher_than", "higher_than_or_equal", "lower_than",
                   "lower_than_or_equal", "is_even_and_whole"},
    "password": {"empty", "not_empty"},
    "formula_text": {"equal", "not_equal", "contains", "contains_not",
                     "contains_word", "doesnt_contain_word", "starts_with",
                     "empty", "not_empty"},
    "formula_number": {"equal", "not_equal", "contains", "contains_not",
                       "starts_with",
                       "higher_than", "higher_than_or_equal", "lower_than",
                       "lower_than_or_equal", "is_even_and_whole",
                       "empty", "not_empty"},
    "lookup": {"has_empty_value", "has_not_empty_value", "has_value_equal",
               "has_not_value_equal", "has_value_contains",
               "has_not_value_contains", "has_value_contains_word",
               "has_not_value_contains_word", "has_value_length_is_lower_than",
               "has_value_higher", "has_value_higher_or_equal",
               "has_value_lower", "has_value_lower_or_equal",
               "has_not_value_higher", "has_not_value_higher_or_equal",
               "has_not_value_lower", "has_not_value_lower_or_equal",
               "has_date_equal", "has_date_before", "has_date_on_or_before",
               "has_date_after", "has_date_on_or_after", "has_date_within",
               "has_not_date_equal", "has_not_date_before", "has_not_date_on_or_before",
               "has_not_date_after", "has_not_date_on_or_after", "has_not_date_within",
               "has_any_select_option_equal", "has_not_select_option_equal",
               "empty", "not_empty"},
    "file": {"filename_contains", "has_file_type", "files_lower_than",
             "empty", "not_empty"},
    "collaborators": {"user_is", "user_is_not", "user_is_exactly",
                      "empty", "not_empty"},
    "userSingle": {"user_is", "user_is_not"},
}

# Operators carrying no field-domain operand -> skip the value checks (C3/C4).
_NOVALUE_OPS = {"empty", "not_empty", "is_even_and_whole", "boolean",
                "has_empty_value", "has_not_empty_value"}

# Exact-match select operators whose operand IS a set of option labels (C3).
_SELECT_EXACT_OPS = {"equal", "not_equal", "single_select_is_any_of",
                     "single_select_is_none_of", "multiple_select_has",
                     "multiple_select_has_not"}

# Numeric rating operators whose operand must sit in 1..max (C4).
_RATING_NUM_OPS = {"equal", "not_equal", "higher_than", "higher_than_or_equal",
                   "lower_than", "lower_than_or_equal"}


def _live_fields(cur, tid):
    """{fid:int -> {"name", "model", "kind"}} for the table's non-trashed fields.
    kind is None for models we do not map (type/domain checks then skip).

    Baserow 'formulafield' rows are result-type-dynamic: the same model backs
    text, number, date and boolean formulas. _MODEL_KIND's static "formula_text"
    is only the fallback for the unmapped/text case -- this mirrors the live
    detection router_baserow.py already does for rendering (formula_type /
    array_formula_type on database_formulafield) so a numeric formula gets kind
    "formula_number" and its C2 check accepts lower_than/higher_than instead of
    false-flagging every numeric operator as type_incompatible.

    T883: 'lookupfield' and 'rollupfield' inherit from database_formulafield and
    are result-type-dynamic in exactly the same way, but the refinement below used
    to run for 'formulafield' ONLY -- so a lookup of a Checkbox stayed kind
    "lookup" here while router_baserow_schema reported it to the UI as uidt
    "FormulaBoolean" (and a lookup of a Number as "FormulaNumber"). The picker
    therefore offered operators this checker then declared invalid: a filter the
    user built correctly came back as a type_incompatible tombstone. Both sides
    read the same two columns now; the operator UNION for lookups lives in
    _check_condition, because the has_* family stays valid for the same field."""
    rows = field_catalog(cur, tid, every=True)   # T1347; T2733: a button on a page is not a missing field

    formula_kind = {}
    formula_fids = [fid for fid, _name, model in rows
                    if model in ("formulafield", "lookupfield", "rollupfield")]
    if formula_fids:
        cur.execute(
            """
            SELECT field_ptr_id, formula_type, array_formula_type
            FROM database_formulafield
            WHERE field_ptr_id = ANY(%s)
            """,
            (formula_fids,),
        )
        for ffid, ftype, aftype in cur.fetchall():
            effective = aftype or ftype or ""
            if effective in ("number", "integer", "decimal", "duration"):
                formula_kind[ffid] = "formula_number"
            elif effective == "date":
                formula_kind[ffid] = "date"
            elif effective == "boolean":
                formula_kind[ffid] = "boolean"
            # else: leave unset -> falls back to the static "formula_text"

    out = {}
    for fid, name, model in rows:
        kind = formula_kind.get(fid, _MODEL_KIND.get(model))
        out[fid] = {"name": name, "model": model, "kind": kind}
    return out


def _select_domain(cur, fid, cache):
    """Live option labels (the database_selectoption.value strings) for a select."""
    if fid in cache:
        return cache[fid]
    labels = {v for _i, v, _c in select_options(cur, fid) if v is not None}   # T1347
    cache[fid] = labels
    return labels


def _rating_max(cur, fid, cache):
    """Rating field's max_value, or None if it cannot be read (skips C4)."""
    if fid in cache:
        return cache[fid]
    mx = None
    try:
        cur.execute(
            "SELECT max_value FROM database_ratingfield WHERE field_ptr_id = %s",
            (fid,),
        )
        r = cur.fetchone()
        if r and r[0] is not None:
            mx = int(r[0])
    except Exception:
        mx = None  # unexpected schema shape -> skip C4 rather than error the call
    cache[fid] = mx
    return mx


def _select_tokens(value):
    """Option labels referenced by a persisted select condition value.
    Live shape (SelectPill) = comma-joined option titles ("done,urgent").
    A JSON array shape is tolerated defensively for legacy/other authors."""
    if value is None:
        return []
    s = str(value).strip()
    if not s:
        return []
    if s.startswith("["):
        try:
            arr = json.loads(s)
        except Exception:
            arr = []
        out = []
        for el in arr if isinstance(arr, list) else []:
            if isinstance(el, dict):
                lbl = el.get("label") or el.get("title") or el.get("value")
                if isinstance(lbl, str) and lbl:
                    out.append(lbl)
            elif isinstance(el, str) and el:
                out.append(el)
        return out
    return [p.strip() for p in s.split(",") if p.strip()]


def _num(value):
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return None


def _parse_fid(fname, fields):
    """Resolve a condition.field token -> live fid (int) or None.
    Field-ID keyed ('field_8302') is canonical; legacy title fallback supported."""
    if fname.startswith("field_"):
        try:
            return int(fname.split("_", 1)[1])
        except (ValueError, IndexError):
            return None
    for fid, meta in fields.items():   # legacy title-keyed filters
        if meta["name"] == fname:
            return fid
    return None


def _check_condition(cond, fields, cur, sel_cache, rat_cache):
    """Return an issue dict for the worst problem found, or None if valid."""
    fname = (cond.get("field") or "").strip()
    if not fname:
        return None
    oper = cond.get("operator") or cond.get("type") or ""
    value = cond.get("value", "")
    cid = cond.get("id")
    stamped_label = cond.get("_fieldLabel")   # denormalized last-known label (S2)

    fid = _parse_fid(fname, fields)

    # C1 -- field deleted
    if fid is None or fid not in fields:
        return {
            "conditionId": cid, "field": fname, "status": "field_deleted",
            "lastKnownLabel": stamped_label, "operator": oper,
            "lastKnownValue": value if value not in (None, "") else None,
            "detail": "field no longer exists on this table",
        }

    meta = fields[fid]
    kind = meta["kind"]
    label = meta["name"]

    # C2 -- operator no longer valid for the field's current kind
    allowed = _ALLOWED_OPS.get(kind)
    # T883: a lookup speaks TWO operator vocabularies at once. Its kind is refined
    # by the ARRAY element type (a lookup of a Checkbox is offered the boolean
    # operator, of a Number the numeric ones -- see _live_fields), while the has_*
    # family stays valid for the very same field. Whichever of the two we picked as
    # `kind`, the other one must not read as incompatible, so both pass here.
    if allowed is not None and meta.get("model") == "lookupfield":
        allowed = allowed | _ALLOWED_OPS["lookup"]
    if allowed is not None and oper and oper not in allowed:
        return {
            "conditionId": cid, "field": fname, "status": "type_incompatible",
            "lastKnownLabel": label, "operator": oper,
            "lastKnownValue": value or None,
            "detail": "operator '%s' is not valid for a %s field" % (oper, kind),
        }

    if oper in _NOVALUE_OPS:
        return None

    # C3 -- select option label removed
    if kind in ("singleSelect", "multiSelect") and oper in _SELECT_EXACT_OPS:
        tokens = _select_tokens(value)
        if tokens:
            live = _select_domain(cur, fid, sel_cache)
            dead = [t for t in tokens if t not in live]
            if dead:
                return {
                    "conditionId": cid, "field": fname, "status": "option_removed",
                    "lastKnownLabel": label, "operator": oper,
                    "lastKnownValue": ", ".join(dead),
                    "detail": "option(s) no longer exist: " + ", ".join(dead),
                }

    # C4 -- rating operand outside the live 1..max domain
    if kind == "rating" and oper in _RATING_NUM_OPS:
        n = _num(value)
        mx = _rating_max(cur, fid, rat_cache)
        if n is not None and mx is not None and (n < 1 or n > mx):
            return {
                "conditionId": cid, "field": fname, "status": "value_out_of_domain",
                "lastKnownLabel": label, "operator": oper, "lastKnownValue": value,
                "detail": "rating operand %s is outside 1..%s" % (value, mx),
            }

    return None


def _walk(node, fields, cur, sel_cache, rat_cache, issues):
    if not isinstance(node, dict):
        return
    for cond in node.get("conditions", []) or []:
        if not isinstance(cond, dict):
            continue
        if cond.get("type") == "group":
            _walk(cond, fields, cur, sel_cache, rat_cache, issues)
        else:
            issue = _check_condition(cond, fields, cur, sel_cache, rat_cache)
            if issue:
                issues.append(issue)


def validate_filter_tree(cur, tid, tree, fields=None, sel_cache=None, rat_cache=None):
    """Validate one FilterControl condition tree against table `tid`.
    Returns a flat list of issue dicts (valid conditions omitted).
    T68 S6: `sel_cache` / `rat_cache` may be pre-seeded by the caller to
    validate against a HYPOTHETICAL domain (see simulate_change) -- a seeded
    entry short-circuits the SQL domain read for that field only; every other
    field still resolves live."""
    if not isinstance(tree, dict) or not tree.get("conditions"):
        return []
    if fields is None:
        fields = _live_fields(cur, tid)
    issues = []
    _walk(tree, fields, cur,
          sel_cache if sel_cache is not None else {},
          rat_cache if rat_cache is not None else {},
          issues)
    return issues


def validate_trees(cur, tid, trees):
    """Validate several named trees in one pass (one shared live-schema fetch +
    per-field domain caches). `trees` = [{"source": str, "tree": {...}}, ...].
    Returns issues each tagged with their source."""
    fields = _live_fields(cur, tid)
    sel_cache, rat_cache = {}, {}
    out = []
    for entry in trees or []:
        if not isinstance(entry, dict):
            continue
        tree = entry.get("tree")
        if not isinstance(tree, dict) or not tree.get("conditions"):
            continue
        bucket = []
        _walk(tree, fields, cur, sel_cache, rat_cache, bucket)
        src = entry.get("source")
        for issue in bucket:
            issue["source"] = src
            out.append(issue)
    return out


# --- T68 S3: sort / group-by field references -------------------------------
# Sort and group-by reference a field directly (no operator/value), so they get
# a lighter validator than filter conditions, run through the SAME live-schema
# fetch (_live_fields) so detection is never duplicated per reference site:
#   C1 (field_deleted)     -- every role; the field_XXXX no longer on the table.
#   C2 (type_incompatible) -- group-by only; the field's type carries no value to
#                             group by (T876: Password only -- see below).
# Sort has no C2 (Baserow sorts every field type, matching the SortTab picker,
# which offers all fields). Footer aggregations are intentionally NOT handled
# here -- they live in the browser (localStorage edablo_aggr_<table>), not the
# server-side interface config, so this resolver never sees them; StatTile
# aggregation (title-keyed, separate widget) is a distinct consumer left to its
# own wiring.
#
# Groupability mirrors frontend/src/utils/groupableFields.js UNGROUPABLE_UIDTS,
# resolved by Baserow MODEL because this resolver reads the DB, not the UI schema.
#
# T876 shrank this from 12 models to 1. The old set rested on "types Baserow
# cannot group on", which never applied: grouping is client-side
# (useTableSortGroup.buildGroupTree over already-fetched row values), so formulas,
# rollups, lookups, counts, autonumbers and system dates group like any other
# value. Blacklisting them here did not prevent anything -- it turned legitimate
# group-by rows into type_incompatible tombstones. Only Password stays: its value
# is never serialised to the client, so there is genuinely nothing to group by.
#
# backend/scripts/check_groupable_sync.py fails if this drifts from the JS set.
_UNGROUPABLE_MODELS = {
    "passwordfield",
    "buttonfield",
}

# Aggregation type-compatibility (T68 S3b). A numeric summary (sum / avg / min /
# max / range / std_dev) needs a numeric field; a date summary (earliest /
# latest / date range) needs a date field. The ref carries
# requires='numeric'|'date'|None; an unknown model kind (None) skips the check
# rather than guessing.
_NUMERIC_KINDS = {"number", "rating", "formula_number", "autonumber"}
_DATE_KINDS = {"date"}

# T68 S4 -- view-type-specific references resolve their date rule by Baserow
# MODEL (not the dynamic formula kind) so a formula that returns a date still
# counts as a valid calendar date field. Mirrors CalendarDisplayCfg CAL_DATE_UIDTS.
_DATE_CAPABLE_MODELS = {
    "datefield", "createdonfield", "lastmodifiedfield", "formulafield",
}

# T1443: roles whose field must be date-capable / choosable, grouped so a new
# view type joins by adding its role to a set rather than by growing the branch
# chain that let five types slip through unchecked in the first place.
_DATE_ROLES = {"scheduler_start", "scheduler_end", "timeline_start", "timeline_end"}
_SELECT_OR_LINK_ROLES = {"scheduler_resource", "matrix_row"}


def _check_field_ref(ref, fields):
    """Validate one {field, role, ...} reference. Returns an issue dict or None.
    Only field_XXXX tokens are checked -- a synthetic sort column ('nr' row
    number) or any non-field id is treated as valid (not a data-field ref)."""
    if not isinstance(ref, dict):
        return None
    fname = (ref.get("field") or "").strip()
    if not fname.startswith("field_"):
        return None  # 'nr' / synthetic column -> not a data-field reference
    role = ref.get("role") or ""
    last = ref.get("lastKnownLabel")
    rid = ref.get("refId", fname)

    try:
        fid = int(fname.split("_", 1)[1])
    except (ValueError, IndexError):
        return None

    # C1 -- field deleted
    if fid not in fields:
        return {
            "refId": rid, "field": fname, "role": role, "status": "field_deleted",
            "lastKnownLabel": last,
            "detail": "field no longer exists on this table",
        }

    # C2 -- field type can no longer be grouped on
    if role == "group" and fields[fid]["model"] in _UNGROUPABLE_MODELS:
        return {
            "refId": rid, "field": fname, "role": role,
            "status": "type_incompatible",
            "lastKnownLabel": fields[fid]["name"],
            "detail": "this field's type can no longer be grouped",
        }

    # C2 -- field type can no longer feed the chosen aggregation
    if role == "aggregate":
        req = ref.get("requires")
        kind = fields[fid]["kind"]   # live-resolved (formula result type aware)
        if kind is not None and (
            (req == "numeric" and kind not in _NUMERIC_KINDS)
            or (req == "date" and kind not in _DATE_KINDS)
        ):
            return {
                "refId": rid, "field": fname, "role": role,
                "status": "type_incompatible",
                "lastKnownLabel": fields[fid]["name"],
                "detail": "this field's type can no longer be used for this calculation",
            }

    # C2 -- view-type-specific type rules (T68 S4). Kanban stacks and the
    # calendar colour-by need a single-select; the calendar date field needs a
    # date-capable field. Resolved by Baserow MODEL (not kind) so a formula-date
    # is not mis-flagged. Chart x / series and the calendar title get C1 only (a
    # chart axis or event label can use many field types). Chart measures reuse
    # the 'aggregate' role above (requires='numeric').
    model = fields[fid]["model"]
    if role in ("kanban_stack", "calendar_color") and model != "singleselectfield":
        return {
            "refId": rid, "field": fname, "role": role,
            "status": "type_incompatible",
            "lastKnownLabel": fields[fid]["name"],
            "detail": "this field is no longer a single-select",
        }
    if role == "calendar_date" and model not in _DATE_CAPABLE_MODELS:
        return {
            "refId": rid, "field": fname, "role": role,
            "status": "type_incompatible",
            "lastKnownLabel": fields[fid]["name"],
            "detail": "this field is no longer a date field",
        }
    # T1443: the five view types added after T68 (timeline, tree, scheduler,
    # matrix, route) had no reference checking at all -- C1 now reaches them
    # because the front emits their refs, and these are their C2 rules.
    #
    # Every rule below is taken from what the WIDGET ITSELF demands in its own
    # setupIssue line ("Choose the resource field (a single select or a link)",
    # "a link to the same table", "the column field (a single select)"), so the
    # two never drift into disagreeing about the same field. Invented rules
    # would produce the worse failure here: a warning about a field that works.
    if role in _DATE_ROLES and model not in _DATE_CAPABLE_MODELS:
        return {
            "refId": rid, "field": fname, "role": role,
            "status": "type_incompatible",
            "lastKnownLabel": fields[fid]["name"],
            "detail": "this field is no longer a date field",
        }
    if role in _SELECT_OR_LINK_ROLES and model not in ("singleselectfield", "linkrowfield"):
        return {
            "refId": rid, "field": fname, "role": role,
            "status": "type_incompatible",
            "lastKnownLabel": fields[fid]["name"],
            "detail": "this field is no longer a single-select or a link",
        }
    if role == "matrix_col" and model != "singleselectfield":
        return {
            "refId": rid, "field": fname, "role": role,
            "status": "type_incompatible",
            "lastKnownLabel": fields[fid]["name"],
            "detail": "this field is no longer a single-select",
        }
    if role == "tree_parent" and model != "linkrowfield":
        return {
            "refId": rid, "field": fname, "role": role,
            "status": "type_incompatible",
            "lastKnownLabel": fields[fid]["name"],
            "detail": "this field is no longer a link",
        }
    # route_location deliberately gets C1 only: the route map geocodes an ADDRESS,
    # and the widget accepts any field whose text can be geocoded, so there is no
    # model to demand. A rule here would warn about fields that work.

    return None


def validate_field_refs(cur, tid, refs, fields=None):
    """Validate plain field references against table `tid`: sort / group-by /
    aggregation (S3/S3b) and view-type-specific refs -- kanban stackBy, calendar
    date / colour / title, chart x / series / measure (S4). Each ref carries a
    `role` that selects its C2 type rule (C1 field-existence is shared).
    `refs` = [{source, refId, field, role, lastKnownLabel, requires?}, ...].
    Returns a flat list of issue dicts (valid refs omitted), each tagged source."""
    if not refs:
        return []
    if fields is None:
        fields = _live_fields(cur, tid)
    out = []
    for ref in refs:
        issue = _check_field_ref(ref, fields)
        if issue:
            issue["source"] = ref.get("source") if isinstance(ref, dict) else None
            out.append(issue)
    return out


# --- T68 S6: proactive impact -- simulate a pending schema change ------------
# The reactive layers (S1-S4) diff configs against the LIVE schema after the
# fact. S6 runs the SAME validators against a hypothetical post-change schema
# BEFORE the change is applied, so the field editor can warn "this will break
# N conditions in M places" while cancelling is still free. Simulation is pure
# seeding: the validators already take a caller-supplied field map plus
# per-field domain caches, so "the world after the change" is just those three
# structures pre-filled -- zero new detection logic, zero duplication.

def _to_int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _model_for_type(btype):
    """Baserow REST field type -> django content-type model. Every model in
    _MODEL_KIND is its API type with the underscores stripped + 'field'
    ('single_select' -> 'singleselectfield'), so the mapping is mechanical."""
    t = "".join(str(btype or "").strip().lower().split("_"))
    return (t + "field") if t else None


def simulate_change(cur, tid, change, fields=None):
    """(fields_after, sel_cache, rat_cache) describing table `tid` AFTER the
    pending change. `change` = {"fieldId": int, "kind": one of
      "delete"          -- the field is removed;
      "retype"          -- + {"newType": Baserow REST type} the field changes type;
      "options_removed" -- + {"removed": [label, ...]} select labels that will
                           disappear. Option RENAMES are removals too: configs
                           store option labels, so a vanished label breaks a
                           condition exactly like a deleted option;
      "rating_max"      -- + {"newMax": int} the rating ceiling is lowered}.
    Only the changed field is overridden; every other field keeps resolving
    against the live schema/domain (cache miss -> SQL), matching the
    validators' contract."""
    if fields is None:
        fields = _live_fields(cur, tid)
    after = {fid: dict(meta) for fid, meta in fields.items()}
    sel_cache, rat_cache = {}, {}
    fid = _to_int(change.get("fieldId") if isinstance(change, dict) else None)
    if fid is None:
        return after, sel_cache, rat_cache
    kind = change.get("kind")
    if kind == "delete":
        after.pop(fid, None)
    elif kind == "retype":
        model = _model_for_type(change.get("newType"))
        if model and fid in after:
            after[fid] = {**after[fid], "model": model, "kind": _MODEL_KIND.get(model)}
    elif kind == "options_removed":
        removed = {str(x).strip() for x in (change.get("removed") or []) if str(x).strip()}
        live = _select_domain(cur, fid, {})
        sel_cache[fid] = {lbl for lbl in live if lbl not in removed}
    elif kind == "rating_max":
        mx = _to_int(change.get("newMax"))
        if mx is not None:
            rat_cache[fid] = mx
    return after, sel_cache, rat_cache


def issue_key(issue):
    """Stable identity of one issue for the sim-vs-live diff. Impact reports
    only NEW breaks (present after the change, absent before), so already
    broken references never inflate the warning."""
    return (issue.get("conditionId"), issue.get("field"), issue.get("status"))


# --- stored-config condition-tree discovery (impact scan) ---------------------
# Impact must find filter trees inside STORED config blobs. Instead of
# enumerating every widget shape (and silently missing the next one), trees are
# recognised by their stable structural signature -- a dict holding a
# `conditions` list whose items carry an `operator` (or are nested groups) --
# and the governing table resolves as the NEAREST-ANCESTOR data source: an
# explicit tableId / table_id on the node, or one carried by its shared /
# config child (the envelope convention: {shared:{tableId}, views:[...]} --
# per-view trees inherit the widget's source). A brand-new filter site is
# therefore covered automatically.

def _looks_like_tree(node):
    if not isinstance(node, dict):
        return False
    conds = node.get("conditions")
    if not isinstance(conds, list) or not conds:
        return False
    for c in conds:
        if isinstance(c, dict) and (c.get("operator") or c.get("type") == "group"):
            return True
    return False


def _node_table(node):
    """The data-source table a config node establishes for its subtree, if any."""
    tid = node.get("tableId", node.get("table_id"))
    if tid is None:
        sh = node.get("shared")
        if isinstance(sh, dict):
            tid = sh.get("tableId", sh.get("table_id"))
    if tid is None:
        cf = node.get("config")
        if isinstance(cf, dict):
            tid = cf.get("tableId", cf.get("table_id"))
    return _to_int(tid)


def find_condition_trees(node, default_table=None):
    """[(table_id | None, tree_dict), ...] for every condition tree in `node`.
    A matched tree stops the descent (nested groups belong to their root's
    validation). `default_table` seeds the context for files whose table is
    implied by the filename (record layouts / forms / raw views) rather than
    stored inside the blob."""
    out = []

    def rec(n, ctx):
        if isinstance(n, dict):
            ti = _node_table(n)
            if ti is not None:
                ctx = ti
            if _looks_like_tree(n):
                out.append((ctx, n))
                return
            for v in n.values():
                rec(v, ctx)
        elif isinstance(n, list):
            for item in n:
                rec(item, ctx)

    rec(node, _to_int(default_table))
    return out
