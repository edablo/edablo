# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_ai_nlfilter.py -- T81-S5 split: the F4 natural-language ->
# FilterControl tree endpoint (/api/ai/nl-filter) extracted verbatim from
# router_ai.py, with its operator/kind mirrors and the transform pipeline.
# Mounted by router_ai (which carries the /api/ai prefix) -- this router is
# prefix-less so the public paths stay identical.

import os
import json
import datetime as _dt

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from .ai_settings import MODEL_SONNET
from .anthropic_client import call_messages, cached_system, is_configured
from . import ai_output                      # T1753 S2: the one output parser
from .ai_today import today_line            # T2640
from .ai_gate import require_ai              # T1753 S4: the one permission gate

from .deps import get_current_user
from .pg import pg_connect
from . import date_tokens as _dtok   # T1173: one date-token vocabulary
from .tenant_context import require_table_in_tenant
from .table_reach import require_table_reachable   # T2428 p3
from .row_scope import row_scope_id_clause   # T1744
from .filter_patterns import contains, ilike_escape, search_text   # T2443

from .ai_common import _fetch_schema, _canon_option, visible_fields   # noqa: F401 -- shared schema cache + option canon (T81-S5); T1100 role strip


from .turn_gates import AI_CALL, turn
router = APIRouter()



_DEFAULT_MODEL = MODEL_SONNET
# T1753 S7 -- prompt version; bump it when the prompt text changes.
# Why, and what pins it: backend/scripts/test_ai_evals.py, section 1.
NL_FILTER_PROMPT_VERSION = 2

_MAX_TOKENS = 1024
_MAX_QUERY = 500

# ---- frontend operator table mirror (FilterControl/utils.js OPERATORS) -------
# kind -> { op_key: valueType }. valueType: None = plain text/number input;
# 'none' = no-value operator (empty/not_empty/...). Keys MUST match utils.js.
_OPS = {
    "text": {"equal": None, "not_equal": None, "contains": None, "contains_not": None,
             "contains_word": None, "doesnt_contain_word": None, "starts_with": None,
             "length_is_lower_than": "number",
             "empty": "none", "not_empty": "none"},
    "number": {"equal": None, "not_equal": None, "higher_than": None, "higher_than_or_equal": None,
               "lower_than": None, "lower_than_or_equal": None, "contains": None,
               "contains_not": None, "starts_with": None, "is_even_and_whole": "none",
               "empty": "none", "not_empty": "none"},
    "date": {"date_is": "date_sub", "date_is_not": "date_sub", "date_is_before": "date_sub",
             "date_is_on_or_before": "date_sub", "date_is_after": "date_sub",
             "date_is_on_or_after": "date_sub", "date_is_within": "date_sub",
             "day_of_month_is": "number", "contains": None, "contains_not": None,
             "empty": "none", "not_empty": "none"},
    "boolean": {"boolean": "boolean", "empty": "none", "not_empty": "none"},
    "singleSelect": {"contains": None, "contains_not": None, "contains_word": None,
                     "doesnt_contain_word": None, "starts_with": None,
                     "equal": "select_single", "not_equal": "select_single",
                     "single_select_is_any_of": "select_multi", "single_select_is_none_of": "select_multi",
                     "empty": "none", "not_empty": "none"},
    "multiSelect": {"contains": None, "contains_not": None, "contains_word": None,
                    "doesnt_contain_word": None, "multiple_select_has": "select_multi",
                    "multiple_select_has_not": "select_multi", "empty": "none", "not_empty": "none"},
    "links": {"link_row_has": "linked", "link_row_has_not": "linked", "link_row_is_exactly": "linked",
              "link_row_contains": None, "link_row_not_contains": None, "empty": "none", "not_empty": "none"},
    "rating": {"equal": None, "not_equal": None, "higher_than": None, "higher_than_or_equal": None,
               "lower_than": None, "lower_than_or_equal": None},
    "uuid": {"equal": None, "not_equal": None},
    "autonumber": {"equal": None, "not_equal": None, "contains": None, "contains_not": None,
                   "starts_with": None,
                   "higher_than": None, "higher_than_or_equal": None, "lower_than": None,
                   "lower_than_or_equal": None, "is_even_and_whole": "none"},
    "password": {"empty": "none", "not_empty": "none"},
    "formula_text": {"equal": None, "not_equal": None, "contains": None, "contains_not": None,
                     "contains_word": None, "doesnt_contain_word": None, "starts_with": None,
                     "empty": "none", "not_empty": "none"},
    "formula_number": {"equal": None, "not_equal": None, "contains": None, "contains_not": None,
                       "starts_with": None,
                       "higher_than": None, "higher_than_or_equal": None, "lower_than": None,
                       "lower_than_or_equal": None, "is_even_and_whole": "none", "empty": "none", "not_empty": "none"},
    "lookup": {"has_empty_value": "none", "has_not_empty_value": "none", "has_value_equal": None,
               "has_not_value_equal": None, "has_value_contains": None, "has_not_value_contains": None,
               "has_value_contains_word": None, "has_not_value_contains_word": None,
               "has_value_length_is_lower_than": "number",
               "has_value_higher": "number", "has_value_higher_or_equal": "number",
               "has_value_lower": "number", "has_value_lower_or_equal": "number",
               "has_not_value_higher": "number", "has_not_value_higher_or_equal": "number",
               "has_not_value_lower": "number", "has_not_value_lower_or_equal": "number",
               "has_date_equal": "date_sub", "has_not_date_equal": "date_sub",
               "has_date_before": "date_sub", "has_not_date_before": "date_sub",
               "has_date_on_or_before": "date_sub", "has_not_date_on_or_before": "date_sub",
               "has_date_after": "date_sub", "has_not_date_after": "date_sub",
               "has_date_on_or_after": "date_sub", "has_not_date_on_or_after": "date_sub",
               "has_date_within": "date_sub", "has_not_date_within": "date_sub",
               "empty": "none", "not_empty": "none"},
    # T1021: the twin of OPERATORS.lookup_select (T1019) -- a lookup whose target
    # is a select. Keys and valueTypes are asserted against utils.js by
    # backend/scripts/test_nlfilter_ops_mirror.py, so this stays a mirror rather
    # than a copy that quietly ages. The model gets ten operators with pickable
    # values instead of thirty it would have to type a label into.
    "lookup_select": {"has_any_select_option_equal": "select_multi",
                      "has_not_select_option_equal": "select_multi",
                      "has_value_equal": "select_single", "has_not_value_equal": "select_single",
                      "has_value_contains": None, "has_not_value_contains": None,
                      "has_empty_value": "none", "has_not_empty_value": "none",
                      "empty": "none", "not_empty": "none"},
    "file": {"filename_contains": None, "has_file_type": "file_type", "files_lower_than": "number",
             "empty": "none", "not_empty": "none"},
    "collaborators": {"user_is": "user", "user_is_not": "user", "user_is_exactly": "user",
                      "empty": "none", "not_empty": "none"},
    "userSingle": {"user_is": "user", "user_is_not": "user"},
}

# uidt -> kind (mirror FilterControl/utils.js getFieldKind)
_KIND = {
    "SingleLineText": "text", "LongText": "text", "Email": "text", "URL": "text", "PhoneNumber": "text",
    "Decimal": "number", "Number": "number", "Currency": "number", "Percent": "number", "Duration": "number",
    "Date": "date", "DateTime": "date", "CreatedTime": "date", "LastModifiedTime": "date",
    "Checkbox": "boolean", "SingleSelect": "singleSelect", "MultiSelect": "multiSelect",
    "Links": "links", "LinkToAnotherRecord": "links", "Attachment": "file", "file": "file",
    "Rating": "rating", "Formula": "formula_text", "FormulaNumber": "formula_number",
    "FormulaDate": "date", "FormulaBoolean": "boolean", "Lookup": "lookup",
    "Count": "formula_number", "Rollup": "formula_number", "AutoNumber": "autonumber",
    "UUID": "uuid", "Password": "password", "MultipleCollaborators": "collaborators",
    "CreatedBy": "userSingle", "LastModifiedBy": "userSingle",
}

# T1173: the token names come from `date_tokens`, the one place the date-sub
# vocabulary is written down. A private copy here is a copy the MODEL is told
# about -- it would keep offering a token the resolvers had dropped, or miss one
# they had learned, and the only symptom would be a filter that never matches.
_DATE_SUB_NAMED = {"today"} | set(_dtok.NAMED_OFFSETS) | set(_dtok.PERIOD_TOKENS)
_DATE_SUB_N = set(_dtok.N_TOKEN_UNITS)


def _kind_of(uidt):
    return _KIND.get(uidt, "text")


def _kind_for(field):
    """The vocabulary a FIELD gets, not just its uidt -- the server twin of
    getOperators(uidt, field) in FilterControl/utils.js (T1019). A lookup that
    carries option labels is a lookup OF a select, and gets select operators
    with a pickable value instead of thirty text/number/date ones the model
    would have to invent a string for."""
    kind = _kind_of(field.get("uidt", ""))
    if kind == "lookup" and field.get("lookup_options"):
        return "lookup_select"
    return kind


def _options_of(field):
    """Labels a value may be canonicalised against. A writable select keeps them
    in `options`; a select lookup in `lookup_options`, because it can be
    filtered by them but never set to them (ai_common._fetch_schema)."""
    return field.get("options") or field.get("lookup_options") or []



# ---- prompt construction ----------------------------------------------------
def _field_catalog(fields):
    lines = []
    for f in fields:
        kind = _kind_for(f)
        ops = _OPS.get(kind, _OPS["text"])
        line = '- ' + f["id"] + ' "' + f["title"] + '" [' + kind + '] ops: ' + ", ".join(ops.keys())
        _opts = _options_of(f)
        if _opts:
            line += " | options: " + ", ".join(_opts[:50])
        elif f["model"] == "linkrowfield":
            line += " | value = record name(s) from the linked table"
        lines.append(line)
    return "\n".join(lines)


def _system_prompt(table_name, fields, request=None):
    """System prompt as TWO blocks: the stable one (rules + this table's field
    catalogue) carries the cache breakpoint, today's date follows it.

    T1753 S6. The date used to be the second LINE, which is the one placement
    that guarantees a cache miss: prompt caching is a prefix match, so a prompt
    beginning "Today is 2026-09-19" shares no cached prefix with yesterday's and
    the entire catalogue behind it is re-billed every day. Moving it after the
    breakpoint keeps the expensive half stable. (A small table's prompt may
    still fall under the model's minimum cacheable prefix -- 1024-4096 tokens --
    and simply not cache; that is silent by design and costs nothing extra.)"""
    return cached_system(_stable_system_prompt(table_name, fields),
                         volatile=today_line(request))


def _stable_system_prompt(table_name, fields):
    return (
        'You convert a user request written in plain language (Polish or English) into '
        'filter conditions for the table "' + table_name + '".\n\n'
        "Respond with ONLY a JSON object, no prose and no markdown code fences:\n"
        '{ "logicalOperator": "and"|"or", "mode": "replace"|"append", "conditions": '
        '[ { "field": "field_XXXX", "operator": "<operator key>", "value": <value> } ] }\n\n'
        "Rules:\n"
        "- field MUST be one of the field ids listed below.\n"
        "- operator MUST be one of the operator keys listed for THAT field. Never invent one.\n"
        "- value depends on the operator:\n"
        "  * plain text / number operators: a string (numbers as a string).\n"
        '  * the boolean operator: "true" or "false".\n'
        "  * select_single operators (equal/not_equal on a single-select): exactly one option label from the list.\n"
        "  * select_multi operators (is any of / has any of / ...): a JSON array of option labels from the list.\n"
        "  * linked operators (link_row_has / ...): a JSON array of record names (human labels) to match in the linked table.\n"
        "  * date operators (date_is, date_is_before, ...): one relative token from "
        "[today, yesterday, tomorrow, one_week_ago, last_week, this_week, next_week, "
        "one_month_ago, last_month, this_month, next_month, one_year_ago, last_year, this_year, next_year]; "
        "last_week / last_month / last_year mean the PREVIOUS CALENDAR PERIOD in full "
        '("poprzedni miesiac", "ubiegly tydzien", "zeszly rok"), while one_week_ago / '
        "one_month_ago / one_year_ago mean the SINGLE DAY exactly one unit before today; "
        'for an N-based offset use "<token>::N" with token in '
        "[" + ", ".join(sorted(_DATE_SUB_N)) + "]; "
        'for a specific calendar date use "exact_date::YYYY-MM-DD".\n'
        '  * no-value operators (empty / not_empty / ...): use "".\n'
        "- Always use option/record LABELS, never numeric ids.\n"
        "- logicalOperator: use 'or' only when the request clearly means any-of; otherwise 'and'.\n"
        "- mode: 'append' ONLY if the request explicitly says to add to existing filters "
        '(e.g. "add to existing", "dodaj do istniejacych"); otherwise "replace".\n'
        "- If you cannot map the request to any field, return an empty conditions array.\n\n"
        "FIELDS:\n" + _field_catalog(fields)
    )


# ---- value coercion / validation --------------------------------------------
def _as_list(v):
    if isinstance(v, list):
        return v
    if v is None:
        return []
    s = str(v).strip()
    if not s:
        return []
    if s.startswith("["):
        try:
            p = json.loads(s)
            if isinstance(p, list):
                return p
        except Exception:
            pass
    return [x.strip() for x in s.split(",") if x.strip()]



def _valid_date_sub(v):
    s = str(v).strip()
    if s in _DATE_SUB_NAMED:
        return s
    if "::" in s:
        tok, _, n = s.partition("::")
        if tok in _DATE_SUB_N and n.strip().lstrip("-").isdigit():
            return tok + "::" + str(int(n))
        if tok == "exact_date":
            try:
                _dt.date.fromisoformat(n.strip())
                return "exact_date::" + n.strip()
            except ValueError:
                return None
    return None


def _resolve_link(cur, link_table_id, primary_col, names, scope_sql="", scope_params=()):
    """Name typed by the user -> the linked row it means.

    T1744: `scope_sql` is the row boundary on the LINK table, threaded from
    the caller. Weak channel but a real one -- without it a scoped user can
    confirm whether a row exists by typing its name and watching the filter
    resolve, which is enumeration one guess at a time."""
    out, seen = [], set()
    for nm in names:
        nm = search_text(nm)   # T2443
        if not nm:
            continue
        tbl = 'database_table_' + str(link_table_id)
        col = '"' + primary_col + '"'
        _q = ('SELECT id, ' + col + '::text FROM "' + tbl + '" WHERE NOT trashed AND '
              + col + '::text ILIKE %s' + scope_sql + ' ORDER BY "order" ASC LIMIT 1')
        cur.execute(_q, (ilike_escape(nm), *scope_params))
        r = cur.fetchone()
        if not r:
            cur.execute(_q, (contains(nm), *scope_params))
            r = cur.fetchone()
        if r and r[0] not in seen:
            seen.add(r[0])
            out.append({"id": r[0], "label": r[1] if r[1] is not None else str(r[0])})
    return out


def _transform(cur, raw_conditions, by_id, current=None):
    """Validate + coerce model conditions into editable FilterControl rows.
    Returns (conditions, dropped_notes)."""
    conditions, dropped = [], []
    n = 0
    for c in raw_conditions:
        if not isinstance(c, dict):
            continue
        fid = str(c.get("field", "")).strip()
        oper = str(c.get("operator", "")).strip()
        val = c.get("value", "")
        field = by_id.get(fid)
        if not field:
            dropped.append("unknown field " + fid)
            continue
        kind = _kind_for(field)
        ops = _OPS.get(kind, _OPS["text"])
        if oper not in ops:
            dropped.append('invalid operator "' + oper + '" for ' + field["title"])
            continue
        vt = ops[oper]
        out_val = ""
        if vt == "none":
            out_val = ""
        elif vt == "boolean":
            out_val = "true" if str(val).strip().lower() in ("true", "1", "yes", "tak") else "false"
        elif vt == "number":
            sv = str(val).strip()
            if sv == "":
                dropped.append("empty number for " + field["title"]); continue
            out_val = sv
        elif vt == "date_sub":
            dv = _valid_date_sub(val if val not in (None, "") else "today")
            if not dv:
                dropped.append("invalid date value for " + field["title"]); continue
            out_val = dv
        elif vt == "file_type":
            out_val = str(val).strip().lower() if str(val).strip().lower() in ("image", "document", "video", "audio") else "image"
        elif vt == "select_single":
            cand = _as_list(val)
            label = _canon_option(cand[0] if cand else val, _options_of(field))
            if not label:
                dropped.append('option not found for ' + field["title"]); continue
            out_val = label
        elif vt == "select_multi":
            labels = [x for x in (_canon_option(v, _options_of(field)) for v in _as_list(val)) if x]
            if not labels:
                dropped.append('no matching options for ' + field["title"]); continue
            out_val = ",".join(labels)
        elif vt == "linked":
            if not field.get("link_table_id") or not field.get("link_primary_col"):
                dropped.append("link target unresolved for " + field["title"]); continue
            # T2161 pt 3: resolving a typed NAME to a row id is what a link picker
            # does, so it reads like one (names of a table the role has no list of).
            from .widget_scope import picker_current
            from .permissions import blocked_cols_for_request
            if str(field["link_primary_col"]) in (blocked_cols_for_request(current, field["link_table_id"]) or ()):
                dropped.append("no matching records for " + field["title"]); continue   # T2428 p3: a hidden label is not guessable by name
            _rs_sql, _rs_par = row_scope_id_clause(cur, field["link_table_id"], picker_current(current))   # T1744
            recs = _resolve_link(cur, field["link_table_id"], field["link_primary_col"],
                                 _as_list(val), _rs_sql, _rs_par)
            if not recs:
                dropped.append('no matching records for ' + field["title"]); continue
            out_val = json.dumps(recs)
        elif vt == "user":
            names = [str(x).strip() for x in _as_list(val) if str(x).strip()]
            if not names:
                dropped.append("no user for " + field["title"]); continue
            out_val = ",".join(names)
        else:  # plain text / number operator (vt is None)
            out_val = str(val) if val is not None else ""
            if out_val == "":
                dropped.append("empty value for " + field["title"]); continue
        conditions.append({"id": "ai_" + str(n), "field": field["id"],
                           "fieldUidt": field["uidt"], "operator": oper, "value": out_val})
        n += 1
    return conditions, dropped


class NLFilterReq(BaseModel):
    tableId: int
    query: str


@router.post("/nl-filter", dependencies=[turn(AI_CALL)])
def nl_filter(req: NLFilterReq, request: Request = None, current=Depends(get_current_user)):
    require_table_in_tenant(req.tableId, current["tenant_id"])
    require_table_reachable(current, req.tableId)   # T2428 p3: names of a table the role has no list of
    q = (req.query or "").strip()
    if len(q) < 2:
        raise HTTPException(status_code=400, detail="Query too short")
    if len(q) > _MAX_QUERY:
        q = q[:_MAX_QUERY]
    require_ai(current, "nl-filter")          # T1753 S4/S5: role, kill-switch, daily budget
    if not is_configured():
        raise HTTPException(status_code=501, detail="AI not configured (ANTHROPIC_API_KEY missing)")
    table_name, fields = _fetch_schema(req.tableId)
    fields = visible_fields(fields, current, req.tableId)   # T1100: no role-blocked field in the prompt or the answer
    if not fields:
        return {"conditions": [], "logicalOperator": "and", "mode": "replace",
                "note": "No fields", "rawQuery": q}
    by_id = {f["id"]: f for f in fields}
    model = os.environ.get("NL_FILTER_MODEL", _DEFAULT_MODEL)
    text = call_messages(
        model, _system_prompt(table_name, fields, request),
        [{"role": "user", "content": q}],
        max_tokens=_MAX_TOKENS, service="AI",
        feature="nl-filter", current=current,          # T1753 S3: panel.ai_usage
    )
    # T1753 S2: fence strip + json.loads + outermost-{...} fallback used to be
    # inline here, one of five copies. ai_output.parse_json is that code, once.
    parsed = ai_output.parse_json(text, default={})
    raw_conds = parsed.get("conditions") if isinstance(parsed, dict) else None
    if not isinstance(raw_conds, list):
        raw_conds = []
    logical = "or" if str(parsed.get("logicalOperator", "and")).lower() == "or" else "and"
    mode = "append" if str(parsed.get("mode", "replace")).lower() == "append" else "replace"
    conn = pg_connect(connect_timeout=6)
    try:
        cur = conn.cursor()
        conditions, dropped = _transform(cur, raw_conds, by_id, current)
    finally:
        conn.close()
    out = {"conditions": conditions, "logicalOperator": logical, "mode": mode, "rawQuery": q}
    if dropped:
        out["dropped"] = dropped
    if not conditions:
        out["note"] = "Could not interpret that into filters"
    return out
