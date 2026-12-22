# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/ai_filter_compile.py -- T2153: the filter vocabulary the model speaks and its
# compiler to the panel's filter tree, carved out of ai_data_tools.py (891/900 lines).
# Moved verbatim; ai_data_tools re-exports every name, so test_ai_tools_mirror.py
# (which reads MIRRORED through ai_data_tools) pins the same tables as before.
import datetime
import json
import re

from .ai_tool_base import ToolError, _norm, _field, _choices

# ---------------------------------------------------------------- the connector's
# vocabulary, verbatim (server.py T1997). Pinned by test_ai_tools_mirror.py [2g].
FILTER_OPS = ["=", "!=", ">", "<", ">=", "<=", "contains", "not_contains", "starts_with",
              "any_of", "none_of", "empty", "not_empty", "date_is", "date_is_not", "date_is_before",
              "date_is_after", "date_is_on_or_before", "date_is_on_or_after", "date_is_within"]
OP_ALIASES = {
    "==": "=", "eq": "=", "equal": "=", "is": "=",
    "<>": "!=", "neq": "!=", "not_equal": "!=", "is_not": "!=",
    "gt": ">", "higher_than": ">", "lt": "<", "lower_than": "<",
    "gte": ">=", "higher_than_or_equal": ">=", "lte": "<=", "lower_than_or_equal": "<=",
    "~": "contains", "like": "contains", "!~": "not_contains", "contains_not": "not_contains",
    "unlike": "not_contains", "not_like": "not_contains",
    "in": "any_of", "is_any_of": "any_of", "not_in": "none_of", "is_none_of": "none_of",
    "is_empty": "empty", "is_not_empty": "not_empty", "notempty": "not_empty",
}
_NOVAL = ("empty", "not_empty")
_CMP = {">": "higher_than", "<": "lower_than", ">=": "higher_than_or_equal", "<=": "lower_than_or_equal"}
_DATE_OPS = {"=": "date_is", "!=": "date_is_not", ">": "date_is_after", "<": "date_is_before",
             ">=": "date_is_on_or_after", "<=": "date_is_on_or_before",
             **{o: o for o in ("date_is", "date_is_not", "date_is_before", "date_is_after",
                               "date_is_on_or_before", "date_is_on_or_after", "date_is_within")}}
KIND_OPS = {
    "text": {"=": "equal", "!=": "not_equal", "contains": "contains", "not_contains": "contains_not",
             "starts_with": "starts_with", **_CMP, "empty": "empty", "not_empty": "not_empty"},
    "num": {"=": "equal", "!=": "not_equal", **_CMP, "contains": "contains",
            "not_contains": "contains_not", "starts_with": "starts_with", "empty": "empty", "not_empty": "not_empty"},
    "bool": {"=": "boolean", "!=": "boolean", "empty": "empty", "not_empty": "not_empty"},
    "date": {**_DATE_OPS, "contains": "contains", "not_contains": "contains_not",
             "empty": "empty", "not_empty": "not_empty"},
    "select": {"=": "equal", "!=": "not_equal", "any_of": "single_select_is_any_of",
               "none_of": "single_select_is_none_of", "contains": "contains", "not_contains": "contains_not",
               "starts_with": "starts_with", "empty": "empty", "not_empty": "not_empty"},
    "multi": {"=": "multiple_select_has", "!=": "multiple_select_has_not", "any_of": "multiple_select_has",
              "none_of": "multiple_select_has_not", "contains": "contains", "not_contains": "contains_not",
              "empty": "empty", "not_empty": "not_empty"},
    "link": {"=": "link_row_has", "!=": "link_row_has_not", "any_of": "link_row_has", "none_of": "link_row_has_not",
             "contains": "link_row_contains", "not_contains": "link_row_not_contains",
             "empty": "empty", "not_empty": "not_empty"},
    "lookup": {"=": "equal", "!=": "not_equal", "contains": "contains", "not_contains": "contains_not",
               ">": "has_value_higher", "<": "has_value_lower", ">=": "has_value_higher_or_equal",
               "<=": "has_value_lower_or_equal", "any_of": "single_select_is_any_of",
               "none_of": "single_select_is_none_of", "empty": "empty", "not_empty": "not_empty"},
    "lookup_bool": {"=": "boolean", "!=": "boolean", "empty": "empty", "not_empty": "not_empty"},
    "file": {"contains": "filename_contains", "empty": "empty", "not_empty": "not_empty"},
    "user": {"=": "user_is", "!=": "user_is_not", "empty": "empty", "not_empty": "not_empty"},
}
_KIND_UIDT = {
    "bool": {"Checkbox", "FormulaBoolean"},
    "date": {"Date", "DateTime", "CreatedTime", "LastModifiedTime", "FormulaDate"},
    "select": {"SingleSelect"}, "multi": {"MultiSelect"}, "link": {"LinkToAnotherRecord"},
    "lookup": {"Lookup"}, "file": {"Attachment"},
    "user": {"CreatedBy", "LastModifiedBy", "User", "Collaborator", "MultipleCollaborators"},
    "num": {"Number", "Decimal", "Currency", "Percent", "Rating", "AutoNumber", "Count",
            "FormulaNumber", "Rollup", "Duration"},
    None: {"FormulaButton", "Button"},
}
DATE_TOKENS = {"today", "yesterday", "tomorrow", "one_week_ago", "one_month_ago", "one_year_ago",
               "last_week", "this_week", "next_week", "last_month", "this_month", "next_month",
               "last_year", "this_year", "next_year"}
DATE_N_TOKENS = {"days_ago", "days_from_now", "weeks_ago", "weeks_from_now", "months_ago",
                 "months_from_now", "years_ago", "years_from_now"}
_TRUE = {"true", "1", "tak", "yes", "t", "y", "zaznaczone", "checked"}
_FALSE = {"false", "0", "nie", "no", "f", "n", "", "niezaznaczone", "unchecked"}
READ_ONLY_UIDT = {"Formula", "FormulaNumber", "FormulaDate", "FormulaText", "FormulaBoolean",
                  "Lookup", "Rollup", "Count", "CreatedBy", "LastModifiedBy", "CreatedTime",
                  "LastModifiedTime", "AutoNumber", "ID", "UUID"}
TEXT_UIDT = {"SingleLineText", "LongText", "Email", "PhoneNumber", "URL"}
# The names above that the mirror test compares with server.py, one for one.
MIRRORED = ("FILTER_OPS", "OP_ALIASES", "_NOVAL", "_CMP", "_DATE_OPS", "KIND_OPS", "_KIND_UIDT",
            "DATE_TOKENS", "DATE_N_TOKENS", "_TRUE", "_FALSE", "READ_ONLY_UIDT", "TEXT_UIDT")

# ---------------------------------------------------------------- filter compiler (server.py::_cond, verbatim logic)
def _fkind(f):
    u = f.get("uidt") or ""
    if f.get("base_uidt") == "Lookup" or u == "Lookup":
        return "lookup_bool" if u == "FormulaBoolean" else "lookup"
    for k, us in _KIND_UIDT.items():
        if u in us:
            return k
    return "text"


def _fop(c):
    raw = c.get("op") if c.get("op") is not None else c.get("operator")
    op = str(raw if raw is not None else "=").strip()
    low = op.lower()
    op = OP_ALIASES.get(low, low if low in FILTER_OPS else op)
    if op not in FILTER_OPS:
        raise ToolError("Unknown filter operator '%s'. Allowed: %s. Nothing was searched." % (raw, ", ".join(FILTER_OPS)))
    return op


def _fnum(f, op, v):
    if isinstance(v, bool) or v is None:
        raise ToolError("Field '%s': operator '%s' needs a number, got %r." % (f["title"], op, v))
    s = str(v).strip().replace(",", ".").replace(" ", "")
    try:
        float(s)
    except ValueError:
        raise ToolError("Field '%s': operator '%s' needs a number, got %r." % (f["title"], op, v))
    return s


def _fbool(f, v):
    if isinstance(v, bool):
        return v
    s = str(v).strip().lower() if v is not None else ""
    if s in _TRUE:
        return True
    if s in _FALSE and s != "":
        return False
    raise ToolError("Field '%s' is a yes/no field -- value: true or false (got %r)." % (f["title"], v))


def _fdate(f, v):
    s = str(v if v is not None else "").strip()
    if s.startswith("exact_date::"):
        s = s[len("exact_date::"):]
    if re.match(r"^\d{4}-\d{2}-\d{2}", s):
        try:
            datetime.date.fromisoformat(s[:10])
            return s[:10]
        except ValueError:
            pass
    tok, sep, n = s.partition("::")
    if tok in DATE_N_TOKENS and sep and n.strip().isdigit() and int(n) > 0:
        return "%s::%d" % (tok, int(n))
    if s in DATE_TOKENS:
        return s
    raise ToolError("Field '%s': date %r unreadable. Give YYYY-MM-DD or a token: %s or <%s>::N."
                    % (f["title"], v, ", ".join(sorted(DATE_TOKENS)), "|".join(sorted(DATE_N_TOKENS))))


def _flist(v):
    if isinstance(v, (list, tuple)):
        return [x for x in v]
    return [x.strip() for x in str(v).split(",") if x.strip()]


def _fchoices(f, values):
    ch = _choices(f)
    out = []
    for val in values:
        hit = [x for x in ch if _norm(x) == _norm(val)]
        if not hit:
            raise ToolError("Field '%s' has no option '%s'. Options: %s" % (f["title"], val, ", ".join(ch)))
        out.append(hit[0])
    return out


def _fids(f, v):
    items = v if isinstance(v, (list, tuple)) else [v]
    ids = []
    for x in items:
        if isinstance(x, dict):
            x = x.get("id")
        if isinstance(x, bool) or x is None:
            ids = None
            break
        if isinstance(x, int) or (isinstance(x, str) and x.strip().isdigit()):
            ids.append(int(x))
        else:
            ids = None
            break
    if not ids:
        raise ToolError("Field '%s' is a link: '=', '!=', any_of, none_of take record ids (a number or a list, "
                        "e.g. from edablo_search on the target table). By name: op 'contains'." % f["title"])
    return json.dumps([{"id": i} for i in ids])


def compile_condition(fields, c):
    """One {field, op, value} -> one leaf of the panel's filter tree. The same
    (field kind, operator) pairs the connector sends -- filters_sql DROPS a pair
    it cannot compile instead of refusing (the answer gets wider than the
    question), so the compiler refuses first, here, with the allowed list."""
    if not isinstance(c, dict):
        raise ToolError("A filter condition is an object {field, op, value}, got %r." % (c,))
    f = _field(fields, c.get("field"))
    op = _fop(c)
    kind = _fkind(f)
    if kind is None:
        raise ToolError("Field '%s' (%s) cannot be filtered on." % (f["title"], f.get("uidt")))
    api = KIND_OPS[kind].get(op)
    if api is None:
        raise ToolError("Operator '%s' does not work for field '%s' (%s). Allowed: %s. Nothing was searched."
                        % (op, f["title"], f.get("uidt"), ", ".join(KIND_OPS[kind])))
    uidt = "Lookup" if kind.startswith("lookup") else (f.get("uidt") or "")
    leaf = {"type": "condition", "field": f["id"], "fieldUidt": uidt, "operator": api}
    if op in _NOVAL:
        return leaf
    v = c.get("value")
    if v is None or (isinstance(v, str) and not v.strip()) or (isinstance(v, (list, tuple)) and not v):
        raise ToolError("Field '%s': operator '%s' needs a value (for an empty field: op 'empty')." % (f["title"], op))
    if kind in ("bool", "lookup_bool"):
        b = _fbool(f, v)
        leaf["value"] = "true" if (b if op == "=" else not b) else "false"
    elif kind == "date" and api.startswith("date_is"):
        leaf["value"] = _fdate(f, v)
    elif kind == "link" and api in ("link_row_has", "link_row_has_not"):
        leaf["value"] = _fids(f, v)
    elif kind in ("select", "multi") and op in ("=", "!=", "any_of", "none_of"):
        vals = _flist(v) if op in ("any_of", "none_of") or kind == "multi" else [str(v)]
        leaf["value"] = ",".join(_fchoices(f, [str(x) for x in vals]))
    elif kind == "lookup" and op in ("any_of", "none_of"):
        leaf["value"] = ",".join(str(x) for x in _flist(v))
    elif op in _CMP or (kind == "num" and op in ("=", "!=")):
        leaf["value"] = _fnum(f, op, v)
    elif isinstance(v, (list, tuple, dict)):
        raise ToolError("Field '%s': operator '%s' takes one value, got a list." % (f["title"], op))
    else:
        leaf["value"] = v if isinstance(v, str) else (str(v).lower() if isinstance(v, bool) else str(v))
    return leaf
