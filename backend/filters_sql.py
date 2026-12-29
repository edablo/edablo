# SPDX-License-Identifier: AGPL-3.0-or-later
"""SQL WHERE builder for the FilterControl JSON envelope (AUD-12 extraction).

Single source of truth for translating a saved filter tree into a PostgreSQL
WHERE fragment. Imported by router_baserow (re-export kept for back-compat),
router_aggregate, router_chart, router_pivot, router_stat, router_links and
link_dim_filter -- i.e. every read of tabular data in the panel comes through
here.

T1173 -- WHY THIS IS A REGISTRY AND NOT AN IF/ELIF CHAIN
--------------------------------------------------------
Until T1173 the whole compiler was ONE function of 801 lines (the largest in the
repo) whose dispatch was a ladder of `if ... continue` blocks matched on the
field model and then on the operator name. Five separate bugs of the same shape
were filed against it -- T874, T883, T1031 S14, T1153, T1155 -- and every one
was the ladder failing to MATCH: a name nobody had written a branch for fell off
the end and compiled to an EMPTY WHERE, so the filter saved, reloaded, looked
right and quietly did nothing. Each was found months later by someone counting
rows by hand.

A ladder cannot be checked for completeness, and that is the whole problem: you
cannot ask an if/elif chain which operators it knows. A registry can be asked,
so `backend/scripts/test_filter_op_coverage.py` reads the operator list out of
`FilterControl/utils.js` and fails when the UI offers something no builder here
claims. The dispatch is TWO-dimensional -- (field kind, operator), never
operator alone -- because the same name means different SQL on different fields:
`empty` on a link is "the junction has no rows", on a multi-select "the option
junction has no rows", on a file "the jsonb array is []", on text "NULL or ''".

Reading order, and it is deliberate:
  _MATCHERS   -- field kind -> which registry, in the ladder's original order.
                 A matcher either CLAIMS its kind (an operator it does not know
                 is dropped, loudly) or claims only a listed set of operators
                 and otherwise falls through to the next matcher.
  _OPS_*      -- one dict per kind: canonical operator -> builder.
  builders    -- `f(c) -> (sql, params)` or None to drop. `c` is the _Cond
                 below, carrying the column, the value and the DB helpers.

Operator NAMES are canonicalized once, in `filter_ops`, before dispatch: three
vocabularies reach this compiler (FilterControl's, `toWhereString`'s wire names,
and Baserow's own filter types) and they overlap without being equal.
"""
import json
import logging
from . import sql_ident as _sid
from . import filter_patterns as _pat   # T2147: contains / starts with / contains word
from . import date_tokens as _dtok
from .filter_drops import GroupDrops, panel_dropped, drops_from_seen, with_drops  # noqa: F401 -- T2301; re-exported
from .filter_ops import split_named_operand, warn_dropped, parse_number_operand, is_blank_operand, number_text_answer
from .filters_user import _OPS_USER, user_ids as _user_ids_for   # T1565: moved out; filters_sql was at its size cap
from .option_names import option_ids_of_names   # T2697
from .filters_lookup import (   # T1999: moved out for the same cap; names re-exported
    array_result as _array_result, _OPS_LOOKUP, _OPS_LOOKUP_SELECT, _OPS_LOOKUP_DATE)
from .schema_lookup import primary_field as _primary_field, link_meta as _link_meta_row, SECRET_MODELS   # T1347
from .observability.swallow import swallow   # T1125: a fallback may be broad, never silent
from .filter_tree_shape import parse_filters   # T2430
from .filter_limits import FilterBudget, trusted_uidt   # T2430   # T2317

_log = logging.getLogger("edablo.filters_sql")

_JSB = "jsonb"


# T874 kept for back-compat: a few callers and tests import this name. The table
# itself now lives in `filter_ops.OP_ALIASES`, where all three vocabularies are
# described together instead of one file learning names another already knew.
from .filter_ops import OP_ALIASES as _OP_ALIASES   # noqa: E402,F401


_NUM_FORMULA_TYPES = ('number', 'decimal', 'int')


def _numeric_formula_result(cur, fid):
    """T1031 S14: a formula/rollup whose RESULT type is numeric belongs in the
    numeric comparison branch below; every other result type keeps falling
    through to its own branch (dates already route via uidt FormulaDate).
    Before this, higher_than on a numeric formula compiled to an EMPTY WHERE
    and the condition silently vanished (the T874 class, one branch further).
    One SELECT per formula condition per request -- no caching, so a field
    type change is honoured immediately."""
    try:
        cur.execute("SELECT formula_type, array_formula_type FROM database_formulafield WHERE field_ptr_id=%s", (int(fid),))
        r = cur.fetchone()
        rt = (r and ((r[1] or r[0]) or '')) or ''
        return str(rt).lower() in _NUM_FORMULA_TYPES
    except Exception:
        # T1125: falling back to "not numeric" sends the condition down the text
        # branch, where higher_than compiles to an EMPTY WHERE and vanishes --
        # the exact T874 class this function was written to close. The rows the
        # user gets back are wrong, not missing, so nothing downstream can tell.
        swallow("filters_sql._numeric_formula_result", field_id=fid)
        return False


def _link_ref_ids(val):
    """T1153: the record ids a LINK condition's value refers to.

    The canonical shape is what the LinkedRecordPicker writes and what the
    resolver hands back for a dynamic reference: a JSON string of
    [{"id": N}, ...]. This used to be parsed inline with a bare
    `except Exception: ids = []`, so ANY other shape silently became "no ids" --
    and empty ids does not mean "no filter": `link_row_has` then contributes no
    SQL (the picker WIDENS), while `link_row_is_exactly` / `link_row_has_only`
    take their empty branch and mean "has no links at all". A filter that
    disappears, or inverts, because a producer spelled the value differently is
    the failure T1153 was filed for.

    So accept every shape a record reference can honestly arrive in -- JSON
    string, a list of {"id": N} or of plain ids, a single id -- and when a
    NON-empty value still yields nothing, say so instead of falling back
    quietly. Callers that use `val` as TEXT (link_row_contains) are unaffected:
    they read `val`, not this.
    """
    def _one(item):
        if isinstance(item, dict):
            item = item.get("id")
        if isinstance(item, bool) or item is None:
            return None
        if isinstance(item, int):
            return item
        if isinstance(item, str) and item.strip().lstrip("-").isdigit():
            return int(item.strip())
        return None

    if val is None or val == "":
        return []
    raw = val
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except Exception:
            swallow("filters_sql._link_ref_ids.json", value_repr=repr(val)[:80])
            return []
    if not isinstance(raw, (list, tuple)):
        raw = [raw]
    ids = [i for i in (_one(x) for x in raw) if i is not None]
    if not ids and raw:
        # A value was given and none of it was a record id: the caller is about
        # to build a filter that means something other than what was written.
        _log.warning("[filters_sql] link condition value carries no record id: %s",
                     repr(val)[:120])
    return ids


# ── The condition under compilation ──────────────────────────────
class _Cond:
    """One filter leaf plus everything a builder needs to compile it.

    Deliberately a plain object and not a dict: a builder reads `c.col`, and a
    typo in that name is an AttributeError at the first test run rather than a
    KeyError buried in one arm nobody exercises."""
    __slots__ = ("cur", "tid", "tenant_id", "raw", "oper", "val", "uidt",
                 "fid", "fmodel", "col", "style", "_h")

    def __init__(self, helpers, cur, tid, tenant_id, raw, oper, val, uidt,
                 fid, fmodel, col, style):
        self._h, self.cur, self.tid, self.tenant_id = helpers, cur, tid, tenant_id
        self.raw, self.oper, self.val, self.uidt = raw, oper, val, uidt
        self.fid, self.fmodel, self.col, self.style = fid, fmodel, col, style

    # DB helpers, shared (and cached) across every condition in one tree.
    def link_meta(self):        return self._h["link_meta"](self.fid)
    def link_primary_col(self, rtid): return self._h["link_primary_col"](rtid)
    def select_ids(self, multi=False): return self._h["resolve_select"](self.fid, self.val, multi)
    def user_ids(self):         return self._h["user_ids"](self.val)

    # Value coercions every second builder needs.
    @property
    def sval(self):             return str(self.val)
    @property
    def csv(self):
        """Comma-separated operand -> list of non-empty items."""
        # each item once (T2695): a repeated one adds SQL and parameters and changes no answer
        return list(dict.fromkeys(v.strip() for v in self.sval.split(",") if v.strip())) if self.val else []

    def num(self, cast=float):   # T2298: a float operand reads "1,5" as 1.5, "1 000" as text (filter_ops)
        if cast is float: return parse_number_operand(self.val)   # noqa: E701
        try:
            return cast(self.sval.strip())
        except (ValueError, TypeError):
            return None

    def like_pat(self):         return _pat.contains(self.sval)   # T2147: a literal substring, see filter_patterns
    def prefix_pat(self):       return _pat.prefix(self.sval)
    def word_pat(self):         return _pat.word(self.sval)       # T2147: a word, not a regular expression


# ══════════════════════════════════════════════════════════════════
# Builders, grouped by field kind. Each returns (sql, params) or None.
# The SQL is a single boolean expression; the caller parenthesizes nothing, so
# a builder emitting a bare OR must bracket it itself.
# ══════════════════════════════════════════════════════════════════

# ── T985: formula field shown as a select ────────────────────────
def _style_set(c):
    """SQL for "the CHIP is (one of) `values`" on a formula field whose text
    result is displayed as a select (T981 selectStyle).

    The point of this branch: the FALLBACK option has no representation in the
    data. With a formula like IF(cond,'TAK',''), the chip 'NIE' is what an EMPTY
    result renders as -- so the obvious `col = 'NIE'` matches zero rows,
    silently, and the user is left staring at an empty table. Filtering has to
    answer the question the user actually asked, which is about what they SEE.

    Rules, derived from the overlay alone (no guessing which outputs are
    "real"), over v = COALESCE(col::text, ''):
      - a non-fallback option x  ->  v = x
      - the fallback option      ->  v NOT IN (every other option)
    The second rule is exactly resolveSelectChip's else-branch, so a formula that
    one day DOES emit the literal 'NIE' still lands where its chip says."""
    negate = c.oper in ("neq", "nanyof")
    values = c.csv if c.oper in ("anyof", "nanyof") else ([c.sval.strip()] if c.sval.strip() else [])
    opts = [str(o.get("value") or "") for o in c.style.get("options") or []
            if isinstance(o, dict) and str(o.get("value") or "").strip()]
    if not opts or not values:
        # No usable value -> same convention as the SingleSelect branch: a
        # positive operator matches nothing, a negated one everything.
        return ("false" if c.oper in ("eq", "anyof") else "true", [])
    fb = c.style.get("fallback")
    fb = fb.strip() if isinstance(fb, str) else None
    others = [o for o in opts if o != fb]
    v = "COALESCE(%s::text, '')" % c.col
    preds, params = [], []
    for x in values:
        if fb is not None and x == fb:
            if others:
                preds.append("%s NOT IN (%s)" % (v, ",".join(["%s"] * len(others))))
                params.extend(others)
            else:
                preds.append("true")   # fallback is the only option -> every row shows it
        else:
            preds.append("%s = %%s" % v)
            params.append(x)
    sql = " OR ".join(preds)
    return ("NOT (%s)" % sql if negate else "(%s)" % sql, params)


_OPS_STYLE = {op: _style_set for op in ("eq", "neq", "anyof", "nanyof")}


# ── MultiSelect: option junction (database_multipleselect_{fid}) ──
# T1155: this registry owns EVERY multi-select operator, not just the set/count
# family. T158's note that "existing has/has_not/contains are handled by their
# current path" was wrong: their path was the generic TEXT branch, and a Baserow
# multiple-select has no column on the row table (it is an M2M junction), so
# `contains` and `has any of` -- both spelled 'like' by toWhereString -- raised
# `column "field_N" does not exist`, i.e. a 500, while the raw
# `multiple_select_has` token compiled to nothing at all. Measured on a 9-row
# table: truth 1, `multiselect_has_all_of` 1, every other spelling either empty
# or a SQL error. Text operators match the option LABEL through the junction,
# which is what the chip on screen shows and the only thing there is to match.
def _ms_tbl(c):
    return ('database_multipleselect_%d' % c.fid,
            'table%dmodel_id' % c.tid,
            'multipleselectfield%dselectoption_id' % c.fid)


def _ms_exists(c, extra="", negate=False):
    mst, rowcol, _ = _ms_tbl(c)
    sql = 'EXISTS (SELECT 1 FROM "%s" r WHERE r."%s"=t.id%s)' % (mst, rowcol, extra)
    return ("NOT " + sql) if negate else sql


def _ms_empty(c):     return (_ms_exists(c, negate=True), [])
def _ms_not_empty(c): return (_ms_exists(c), [])


def _ms_text(c):
    if not c.sval.strip():
        return None
    mst, rowcol, optcol = _ms_tbl(c)
    pat = c.prefix_pat() if c.oper == "starts_with" else c.like_pat()
    sub = ('EXISTS (SELECT 1 FROM "%s" r WHERE r."%s"=t.id AND EXISTS '
           '(SELECT 1 FROM database_selectoption so WHERE so.id=r."%s" AND so.value ILIKE %%s))'
           % (mst, rowcol, optcol))
    return (("NOT " + sub) if c.oper in ("unlike", "unlike_word") else sub, [pat])


_MS_COUNT_SYM = {"multiselect_count_eq": "=", "multiselect_count_gt": ">",
                 "multiselect_count_lt": "<", "multiselect_count_gte": ">=",
                 "multiselect_count_lte": "<="}


def _ms_count(c):
    n = c.num(int)
    if n is None:
        return None
    mst, rowcol, _ = _ms_tbl(c)
    return ('((SELECT COUNT(*) FROM "%s" r WHERE r."%s"=t.id) %s %%s)'
            % (mst, rowcol, _MS_COUNT_SYM[c.oper]), [n])


def _ms_set(c):
    """The set operators, all of which need the option ids first. The empty-ids
    cases are NOT a shared "no value" default: for `is_not_exactly` and
    `has_none_of` an unresolvable operand means "no row carries it", i.e. every
    row passes, and falling into the `false` guard would empty the result."""
    mst, rowcol, optcol = _ms_tbl(c)
    ids = c.select_ids(multi=True)
    if not ids:
        if c.oper == "multiselect_is_not_exactly": return (_ms_exists(c), [])
        if c.oper == "multiselect_has_only":       return (_ms_exists(c, negate=True), [])
        if c.oper == "multiselect_has_none_of":    return ("true", [])
        return ("false", [])
    n = len(ids)
    ph = ",".join(["%s"] * n)
    cnt_all = '(SELECT COUNT(*) FROM "%s" r WHERE r."%s"=t.id)' % (mst, rowcol)
    cnt_in = ('(SELECT COUNT(*) FROM "%s" r WHERE r."%s"=t.id AND r."%s" IN (%s))'
              % (mst, rowcol, optcol, ph))
    if c.oper == "multiselect_has_all_of":
        return ('((SELECT COUNT(DISTINCT r."%s") FROM "%s" r WHERE r."%s"=t.id AND r."%s" IN (%s)) = %%s)'
                % (optcol, mst, rowcol, optcol, ph), [*ids, n])
    if c.oper in ("multiselect_is_exactly", "multiselect_is_not_exactly"):
        body = "(%s = %%s AND %s = %%s)" % (cnt_all, cnt_in)
        sql = ("NOT " + body) if c.oper == "multiselect_is_not_exactly" else body
        return (sql, [n, *ids, n])
    if c.oper == "multiselect_has_only":
        return ('NOT EXISTS (SELECT 1 FROM "%s" r WHERE r."%s"=t.id AND r."%s" NOT IN (%s))'
                % (mst, rowcol, optcol, ph), list(ids))
    # has_any_of / has_none_of
    neg = c.oper == "multiselect_has_none_of"
    return (_ms_exists(c, ' AND r."%s" IN (%s)' % (optcol, ph), negate=neg), list(ids))


_OPS_MULTISELECT = {
    "empty": _ms_empty, "not_empty": _ms_not_empty,
    "like": _ms_text, "unlike": _ms_text, "like_word": _ms_text,
    "unlike_word": _ms_text, "starts_with": _ms_text,
    **{op: _ms_count for op in _MS_COUNT_SYM},
    **{op: _ms_set for op in ("multiselect_has_all_of", "multiselect_is_exactly",
                              "multiselect_is_not_exactly", "multiselect_has_only",
                              "multiselect_has_any_of", "multiselect_has_none_of")},
}


# ── LinkToAnotherRecord: the relation junction ───────────────────
def _link_rel(c):
    """(relation table, source col, target col) or None when the field carries
    no link metadata.

    T1153: a SELF-referential link names its junction sides from_/to_, not
    table<id>model_id twice -- building the latter produced
    `column r.table938model_id does not exist`, i.e. a 500 on the one
    configuration the UI actually offers "this record" for."""
    meta = c.link_meta()
    if not meta:
        return None
    rtid, rel_id, twin_fid = meta
    src, dst = _sid.link_relation_cols(c.tid, rtid, c.fid, twin_fid)
    return (_sid.rel(rel_id), src, dst, rtid)   # T1347


def _link_exists(rel, src, extra="", negate=False):
    sql = 'EXISTS (SELECT 1 FROM "%s" r WHERE r."%s"=t.id%s)' % (rel, src, extra)
    return ("NOT " + sql) if negate else sql


def _link_set(c):
    r = _link_rel(c)
    if not r:
        return None
    rel, src, dst, _ = r
    ids = _link_ref_ids(c.val)
    ph = ",".join(["%s"] * len(ids))
    op = c.oper
    if op in ("eq", "anyof", "link_row_has"):
        return (_link_exists(rel, src, ' AND r."%s" IN (%s)' % (dst, ph)), list(ids)) if ids else None
    if op in ("neq", "nanyof", "link_row_has_not"):
        return (_link_exists(rel, src, ' AND r."%s" IN (%s)' % (dst, ph), negate=True), list(ids)) if ids else None
    if op == "link_row_has_all_of":
        if not ids:
            return None
        return ('((SELECT COUNT(DISTINCT r."%s") FROM "%s" r WHERE r."%s"=t.id AND r."%s" IN (%s)) = %%s)'
                % (dst, rel, src, dst, ph), [*ids, len(ids)])
    if op in ("link_row_is_exactly", "link_row_is_not_exactly"):
        if not ids:
            return (_link_exists(rel, src, negate=op == "link_row_is_exactly"), [])
        n = len(ids)
        body = ('((SELECT COUNT(*) FROM "%s" r WHERE r."%s"=t.id) = %%s'
                ' AND (SELECT COUNT(*) FROM "%s" r WHERE r."%s"=t.id AND r."%s" IN (%s)) = %%s)'
                % (rel, src, rel, src, dst, ph))
        sql = ("NOT " + body) if op == "link_row_is_not_exactly" else body
        return (sql, [n, *ids, n])
    if op == "link_row_has_only":
        if not ids:
            return (_link_exists(rel, src, negate=True), [])
        return ('NOT EXISTS (SELECT 1 FROM "%s" r WHERE r."%s"=t.id AND r."%s" NOT IN (%s))'
                % (rel, src, dst, ph), list(ids))
    return None


def _link_text(c):
    """Text search on the PRIMARY field of the linked table -- the label the
    chip on screen shows, and the only thing a "contains" can honestly match."""
    r = _link_rel(c)
    if not r or not c.val:
        return None
    rel, src, dst, rtid = r
    pf = c.link_primary_col(rtid)
    if not pf:
        return None
    sql = ('EXISTS (SELECT 1 FROM "%s" r JOIN "database_table_%d" lt ON lt.id=r."%s"'
           ' WHERE r."%s"=t.id AND lt."%s"::text ILIKE %%s)' % (rel, rtid, dst, src, pf))
    neg = c.oper in ("link_row_not_contains", "unlike_word", "unlike")
    return (("NOT " + sql) if neg else sql, [c.like_pat()])


_LINK_COUNT_SYM = {"link_count_eq": "=", "link_count_gt": ">", "link_count_lt": "<",
                   "link_count_gte": ">=", "link_count_lte": "<="}


def _link_count(c):
    n = c.num(int)
    r = _link_rel(c)
    if n is None or not r:
        return None
    rel, src, _, _ = r
    return ('((SELECT COUNT(*) FROM "%s" r WHERE r."%s"=t.id) %s %%s)'
            % (rel, src, _LINK_COUNT_SYM[c.oper]), [n])


def _link_presence(c):
    r = _link_rel(c)
    if not r:
        return None
    rel, src, dst, rtid = r   # T2432: a link to a trashed row is no value (_sid.live_link_target)
    return (_link_exists(rel, src, _sid.live_link_target("r", dst, rtid), negate=c.oper == "empty"), [])


_OPS_LINK = {
    **{op: _link_set for op in ("eq", "anyof", "link_row_has", "neq", "nanyof",
                                "link_row_has_not", "link_row_has_all_of",
                                "link_row_is_exactly", "link_row_is_not_exactly",
                                "link_row_has_only")},
    **{op: _link_text for op in ("link_row_contains", "like_word", "like",
                                 "link_row_not_contains", "unlike_word", "unlike")},
    **{op: _link_count for op in _LINK_COUNT_SYM},
    "empty": _link_presence, "not_empty": _link_presence,
}


# ── Checkbox / boolean ───────────────────────────────────────────
# T883: a scalar formula/rollup whose result type is boolean reaches the UI as
# uidt "FormulaBoolean", so FilterControl offers it the `boolean` operator -- but
# the old branch only knew the native Checkbox, so such a condition fell through
# to the generic text/number branch, which has no `boolean` arm at all, and
# compiled to NOTHING (same silent-empty-WHERE family as T874).
def _bool_off(c): return ("(%s IS NULL OR %s = false)" % (c.col, c.col), [])
def _bool_on(c):  return ("%s = true" % c.col, [])


def _bool_is(c):
    return _bool_on(c) if c.sval.lower() in ("true", "1") else _bool_off(c)


def _bool_eq(c, flip=False):
    """`eq` on a checkbox: "", "false" and "0" mean unchecked (legacy spellings). `flip`
    is `neq`, its negation -- T2040: it had no arm, so "is not <unchecked>" was DROPPED."""
    return _bool_off(c) if (c.val in ("", "false", "0")) != flip else _bool_on(c)


_OPS_BOOLEAN = {
    "boolean": _bool_is, "eq": _bool_eq, "neq": lambda c: _bool_eq(c, flip=True),
    "checked": _bool_on, "unchecked": _bool_off,
    "empty": _bool_off, "not_empty": _bool_on,
}


# ── Date ─────────────────────────────────────────────────────────
_DATE_CMP = {"eq": "=", "neq": "!=", "lt": "<", "lte": "<=", "gt": ">", "gte": ">="}




def _date_cmp(c):
    """A comparison operator with an already-resolved day. This is what
    `toWhereString` sends: the client resolves the token per request and rewrites
    the date operator into eq/lt/gte, so the wire normally carries a real date.
    A hand-written tree can still put a token here, so resolve first -- a
    non-token comes back unchanged and costs nothing.

    A value that is not a day after resolving is DROPPED, not passed through:
    `DATE(col) < 'this_month'` is not a wrong answer, it is
    `InvalidDatetimeFormat`, i.e. a 500 on the whole request. Measured live
    before T1173 on three tokens out of four."""
    day = _dtok.resolve_date_value(c.sval.strip() or "today")
    if not _dtok.is_day(day):   # T2147: shape AND calendar (2024-99-99 is not a day)
        return None
    return ("DATE(%s) %s %%s" % (c.col, _DATE_CMP[c.oper]), [day])


def _date_span(c, tmpl):
    """Shared body of the seven date operators: resolve the token to a span and
    emit one comparison per edge.

    A PERIOD token spans several days, so `date_is this_month` is not one
    comparison but two joined by AND, and `date_is_not this_month` is two joined
    by OR. `date_predicates` owns that reading, in the same module as the client's
    twin resolver, so the screen and the server cannot drift on it -- before
    T1173 this file aliased `date_is` to `eq` and compared against the FIRST day
    of the period, which is right on the 1st of the month and wrong on the other
    thirty."""
    pred = _dtok.date_predicates(c.oper, c.sval.strip())
    if not pred:
        return None
    join, cmps = pred
    if not all(_dtok.is_day(d) for _, d in cmps):
        return None            # unresolvable token -> drop, never a 500
    body = (" %s " % join).join(tmpl % (c.col, op) for op, _ in cmps) if join \
        else tmpl % (c.col, cmps[0][0])
    return (("(%s)" % body) if join else body, [d for _, d in cmps])


def _date_token(c):
    """A date operator with a TOKEN, which is what a SAVED tree carries (link
    filters, section rules, PDF render, StatTile) because nothing resolved it on
    the way in."""
    return _date_span(c, "DATE(%s) %s %%s")


def _txt_date(c):
    """The same seven operators on a field that is NOT a date column.

    Reachable two ways: a saved condition that outlived a field TYPE change, and
    a date-ish value kept in a text column. Compared as text because that is what
    the column is -- ISO days sort chronologically as strings, which is the whole
    reason the rest of this stack stores them that way. Before T1173 these names
    were aliased to `eq`/`lt` globally and landed here anyway; keeping the reach
    but resolving the token first is strictly less surprising than either
    dropping them or feeding a raw token to `::numeric`."""
    return _date_span(c, "%s::text %s %%s")


def _date_text(c):
    if c.oper in ("like", "like_word"):
        return ("%s::text ILIKE %%s" % c.col, [c.like_pat()])
    return ("(%s IS NULL OR %s::text NOT ILIKE %%s)" % (c.col, c.col), [c.like_pat()])


def _date_day_of_month(c):
    n = c.num(int)
    return ("EXTRACT(DAY FROM %s) = %%s" % c.col, [n]) if n is not None else None


_OPS_DATE = {
    **{op: _date_cmp for op in _DATE_CMP},
    **{op: _date_token for op in _dtok.DATE_OP_BASE},
    "like": _date_text, "like_word": _date_text,
    "unlike": _date_text, "unlike_word": _date_text,
    "empty": lambda c: ("%s IS NULL" % c.col, []),
    "not_empty": lambda c: ("%s IS NOT NULL" % c.col, []),
    "day_of_month": _date_day_of_month,
}


# ── SingleSelect (option id column) ──────────────────────────────
def _sel_set(c):
    ids = c.select_ids(multi=c.oper in ("anyof", "nanyof"))
    if not ids:
        return ("false" if c.oper in ("eq", "anyof") else "true", [])
    ph = ",".join(["%s"] * len(ids))
    if c.oper in ("anyof", "eq"):
        return ("%s IN (%s)" % (c.col, ph), list(ids))
    return ("(%s IS NULL OR %s NOT IN (%s))" % (c.col, c.col, ph), list(ids))


def _sel_text(c):
    """contains / starts-with on a single select match the option LABEL through
    a join -- the column itself holds an option id."""
    pat = c.prefix_pat() if c.oper == "starts_with" else c.like_pat()
    ex = ("EXISTS (SELECT 1 FROM database_selectoption so WHERE so.field_id=%%s"
          " AND so.id=%s AND so.value ILIKE %%s)" % c.col)
    if c.oper in ("unlike", "unlike_word"):
        return ("(NOT %s OR %s IS NULL)" % (ex, c.col), [c.fid, pat])
    return (ex, [c.fid, pat])


_OPS_SELECT = {
    **{op: _sel_set for op in ("anyof", "nanyof", "eq", "neq")},
    **{op: _sel_text for op in ("like", "like_word", "unlike", "unlike_word", "starts_with")},
    "empty": lambda c: ("%s IS NULL" % c.col, []),
    "not_empty": lambda c: ("%s IS NOT NULL" % c.col, []),
}


# ── File / attachment (jsonb array of objects) ───────────────────
_MIME_PREFIX = {"document": "application/", "video": "video/", "audio": "audio/"}


def _file_elems(c):
    return "%s_array_elements(COALESCE(%s, '[]'::%s)) elem" % (_JSB, c.col, _JSB)


def _file_empty(c):
    if c.oper == "empty":
        return ("(%s IS NULL OR %s = '[]'::%s)" % (c.col, c.col, _JSB), [])
    return ("(%s IS NOT NULL AND %s != '[]'::%s)" % (c.col, c.col, _JSB), [])


def _file_name(c):
    # T2267: search (utils/tabCounts.searchWhere) sends `like` on every column; the
    # grid matches a file by visible_name, so like == filename_contains, unlike = NOT.
    if not c.val:
        return None
    sql = "EXISTS (SELECT 1 FROM %s WHERE elem->>'visible_name' ILIKE %%s)" % _file_elems(c)
    return (("NOT " + sql) if c.oper == "unlike" else sql, [c.like_pat()])


def _file_type(c):
    if not c.val:
        return None
    if c.val == "image":
        return ("EXISTS (SELECT 1 FROM %s WHERE (elem->>'is_image')::boolean = true)"
                % _file_elems(c), [])
    prefix = _MIME_PREFIX.get(c.val)
    if not prefix:
        return None
    return ("EXISTS (SELECT 1 FROM %s WHERE elem->>'mime_type' ILIKE %%s)"
            % _file_elems(c), [prefix + "%"])


def _file_count(c):
    n = c.num(int) if c.val else None
    if n is None:
        return None
    return ("%s_array_length(COALESCE(%s, '[]'::%s)) < %%s" % (_JSB, c.col, _JSB), [n])


_OPS_FILE = {
    "empty": _file_empty, "not_empty": _file_empty,
    "filename_contains": _file_name, "like": _file_name, "unlike": _file_name, "has_file_type": _file_type,
    "files_lower_than": _file_count,
}


# ── Number (numeric comparison so 0 == 0.00, 9 == 9.000) ─────────
_NUM_SYM = {"eq": "=", "neq": "!=", "lt": "<", "lte": "<=", "gt": ">", "gte": ">="}


def _num_cmp(c):
    n = c.num()
    if n is None:   # T2298, Baserow: a TEXT operand matches no row, `neq` every row; BLANK = dropped
        return None if is_blank_operand(c.val) else ("TRUE" if number_text_answer(c.oper) else "FALSE", [])
    if c.oper == "neq":
        # T1173: the parentheses are NOT cosmetic. This arm used to emit a bare
        # `col IS NULL OR col::numeric != %s`, and the caller joins parts with
        # AND -- so a second condition beside it bound as
        # `(A AND col IS NULL) OR col != x` and the whole tree answered the
        # wrong question. Every other multi-predicate arm in this file brackets
        # itself; this one did not.
        return ("(%s IS NULL OR %s::numeric != %%s)" % (c.col, c.col), [n])
    return ("%s::numeric %s %%s" % (c.col, _NUM_SYM[c.oper]), [n])


def _num_text(c):
    if c.oper in ("like", "like_word"):
        return ("%s::text ILIKE %%s" % c.col, [c.like_pat()])
    if c.oper in ("unlike", "unlike_word"):
        return ("(%s IS NULL OR %s::text NOT ILIKE %%s)" % (c.col, c.col), [c.like_pat()])
    return ("%s::text ILIKE %%s" % c.col, [c.prefix_pat()])


def _numeric_of(sql):
    """`sql` as a number when it LOOKS like one, NULL otherwise (T1566).

    A straight `col::numeric` dies on the first word in the column (`invalid
    input syntax for type numeric: "Survey B"`) and takes the whole request with
    it. Reachable without a hand-made call: a saved "higher than 5" outlives the
    field being converted Number -> Text. Not dropped instead, because the cast
    WORKS on a text column of digits and dropping would take that answer away.
    CASE, not `col ~ '...' AND col::numeric` -- Postgres does not promise the
    order of AND operands, so the cast can still run first and raise. A non-number
    yields NULL and fails every comparison, which is what a reader expects."""
    return ("(CASE WHEN length(%s::text) <= 1000 AND %s::text ~ '^[[:space:]]*-?[0-9]+([.][0-9]+)?[[:space:]]*$'"
            " THEN %s::numeric END)" % (sql, sql, sql))


def _even_whole(c):
    num = _numeric_of(c.col)
    return ("(%s %% 2 = 0 AND %s = FLOOR(%s))" % (num, num, num), [])


_OPS_NUMBER = {
    **{op: _num_cmp for op in _NUM_SYM},
    "empty": lambda c: ("(%s IS NULL)" % c.col, []),
    "not_empty": lambda c: ("(%s IS NOT NULL)" % c.col, []),
    "is_even_and_whole": _even_whole,
    **{op: _num_text for op in ("like", "like_word", "unlike", "unlike_word", "starts_with")},
}


# ── Duration (PG `interval`) ─────────────────────────────────────
# T1565. A Duration field was claimed by NOBODY, so it fell through to the text
# fallback, where `lt/lte/gt/gte` compiled to `col::numeric` -- and Postgres
# refuses: `cannot cast type interval to numeric`, 502 with the SQL in the
# message. A TYPE bug, not one field: the compiler had no notion of `interval`
# at all. Reachable from the UI, not only from a hand-made request --
# FilterControl/utils.js getFieldKind() maps Duration to 'number', so the picker
# offers "higher than" and a designer can click it.
#
# Seconds is the right operand, not a formatted string: Duration IS seconds in
# the API (the Timer widget writes seconds into such a field), so "higher than
# 60" reads as "longer than a minute" with nothing to explain to anyone.
def _dur_cmp(c):
    n = c.num()
    if n is None:
        return None
    ex = "EXTRACT(EPOCH FROM %s)" % c.col
    if c.oper == "neq":
        # Bracketed for the same reason _num_cmp is: the caller joins parts with
        # AND, and a bare `x IS NULL OR y != z` re-binds the whole tree.
        return ("(%s IS NULL OR %s != %%s)" % (c.col, ex), [n])
    return ("%s %s %%s" % (ex, _NUM_SYM[c.oper]), [n])


_OPS_DURATION = {
    **{op: _dur_cmp for op in _NUM_SYM},
    "empty": lambda c: ("(%s IS NULL)" % c.col, []),
    "not_empty": lambda c: ("(%s IS NOT NULL)" % c.col, []),
    # Already worked through the text fallback and stay, so claiming the kind
    # takes nothing away.
    **{op: _num_text for op in ("like", "like_word", "unlike", "unlike_word", "starts_with")},
}


# ── CreatedBy / LastModifiedBy / Collaborators -> filters_user.py (T1565) ──


# ── Generic text / number fallback ───────────────────────────────
def _txt_eq(c):
    if c.oper == "eq":
        return ("%s::text = %%s" % c.col, [c.sval])
    return ("(%s IS NULL OR %s::text != %%s)" % (c.col, c.col), [c.sval])


def _txt_like(c):
    if c.oper == "like":
        return ("%s::text ILIKE %%s" % c.col, [c.like_pat()])
    return ("(%s IS NULL OR %s::text NOT ILIKE %%s)" % (c.col, c.col), [c.like_pat()])


def _txt_word(c):
    if c.oper == "like_word":
        return ("%s::text ~* %%s" % c.col, [c.word_pat()])
    return ("(%s IS NULL OR %s::text !~* %%s)" % (c.col, c.col), [c.word_pat()])


def _txt_length(c):
    n = c.num(int)
    if n is None:
        return None
    return ("CHAR_LENGTH(COALESCE(%s::text, '')) < %%s" % c.col, [n])


def _txt_day_of_month(c):
    n = c.num(int)
    if n is None:
        return None
    return ("substring(%%s::text from '%s')::int = %%%%s" % _pat.ISO_DAY % c.col, [n])


def _txt_cmp(c):
    # T1566: was `col::numeric` with the operand passed as raw text; both halves
    # are numbers now, or the condition is dropped exactly as _num_cmp drops it.
    n = c.num()
    if n is None:
        return None
    return ("%s %s %%s" % (_numeric_of(c.col), _NUM_SYM[c.oper]), [n])


_OPS_TEXT = {
    "eq": _txt_eq, "neq": _txt_eq,
    "like": _txt_like, "unlike": _txt_like,
    "like_word": _txt_word, "unlike_word": _txt_word,
    "starts_with": lambda c: ("%s::text ILIKE %%s" % c.col, [c.prefix_pat()]),
    "length_lt": _txt_length,
    "is_even_and_whole": _even_whole,
    "day_of_month": _txt_day_of_month,
    **{op: _txt_date for op in _dtok.DATE_OP_BASE},
    "empty": lambda c: ("(%s IS NULL OR %s::text = '')" % (c.col, c.col), []),
    "not_empty": lambda c: ("(%s IS NOT NULL AND %s::text != '')" % (c.col, c.col), []),
    **{op: _txt_cmp for op in ("lt", "lte", "gt", "gte")},
}


# ── Dispatch: which registry compiles this field ─────────────────
# ORDER IS THE OLD LADDER'S ORDER and must stay so -- a lookup of a select is
# also a lookup, a formula with a selectStyle overlay is also a formula.
# `ops=None` means the matcher CLAIMS the field kind: an operator its registry
# does not know is dropped (loudly) instead of falling through to a branch
# written for a different shape -- which is how `contains` on a multi-select
# used to reach the text branch and raise `column "field_N" does not exist`.
_MATCHERS = (
    # (name, predicate(c) -> bool, registry, ops it claims or None for the kind)
    ("selectStyle", lambda c: bool(c.style), _OPS_STYLE, frozenset(_OPS_STYLE)),
    ("multiSelect", lambda c: c.fmodel == "multipleselectfield" or c.uidt == "MultiSelect",
     _OPS_MULTISELECT, frozenset(_OPS_MULTISELECT)),
    ("link", lambda c: c.fmodel == "linkrowfield" or c.uidt == "LinkToAnotherRecord",
     _OPS_LINK, None),
    ("boolean", lambda c: (c.fmodel == "booleanfield" or c.uidt == "Checkbox"
                           or (c.uidt == "FormulaBoolean" and c.fmodel != "lookupfield")),
     _OPS_BOOLEAN, None),
    # T1999: a lookup of dates says uidt FormulaDate but stores a jsonb ARRAY --
    # the date arm below would compile DATE(jsonb), a 500 on the whole read.
    ("lookupDate", lambda c: c.uidt == "FormulaDate" and _array_result(c), _OPS_LOOKUP_DATE, None),
    ("date", lambda c: (c.fmodel in ("datefield", "createdonfield", "lastmodifiedfield")
                        or c.uidt in ("Date", "DateTime", "CreatedTime",
                                      "LastModifiedTime", "FormulaDate")),
     _OPS_DATE, None),
    ("singleSelect", lambda c: c.fmodel == "singleselectfield" or c.uidt == "SingleSelect",
     _OPS_SELECT, None),
    ("lookupSelect", lambda c: c.fmodel == "lookupfield", _OPS_LOOKUP_SELECT,
     frozenset(_OPS_LOOKUP_SELECT)),
    ("lookup", lambda c: c.fmodel == "lookupfield" or c.uidt == "Lookup", _OPS_LOOKUP, None),
    ("file", lambda c: c.fmodel == "filefield" or c.uidt == "Attachment", _OPS_FILE, None),
    # Before "number" only for reading order: nothing else claims a duration.
    # ops=None on purpose -- this registry CLAIMS the kind, so an operator it does
    # not implement (a date token, `is_even_and_whole`) is dropped loudly instead
    # of falling into the text branch and compiling `interval::numeric` again.
    ("duration", lambda c: c.fmodel == "durationfield" or c.uidt == "Duration",
     _OPS_DURATION, None),
    ("number", lambda c: c.fmodel in ("numberfield", "ratingfield", "autonumberfield",
                                      "countfield")
     or (c.fmodel in ("formulafield", "rollupfield")
         and _numeric_formula_result(c.cur, c.fid)),   # T1031 S14
     _OPS_NUMBER, None),
    ("user", lambda c: c.fmodel in ("createdbyfield", "lastmodifiedbyfield",
                                    "multiplecollaboratorsfield"), _OPS_USER, None),
)


def compile_condition_why(c):
    """Leaf -> ((sql, params) or None, why). T2298: a drop names its cause, not always "unknown operator"."""
    for _name, matches, ops, claimed in _MATCHERS:
        if matches(c) and (claimed is None or c.oper in claimed):
            builder = ops.get(c.oper)     # a claiming matcher decides; else ladder continues
            break
    else:
        builder = _OPS_TEXT.get(c.oper)   # text is the fallback registry
    built = builder(c) if builder else None
    why = None if built is not None else ("unknown operator" if builder is None else
                                          "operand %r is not usable here" % (str(c.val)[:40],))
    return built, why


def compile_condition(c):   # leaf -> (sql, params), or None on a DROP (the caller warns)
    return compile_condition_why(c)[0]


# ── Entry point ──────────────────────────────────────────────────
def _build_where_from_br_filters(cur, tid: int, filters: str, field_rows: list, tenant_id=None,
                                 dropped=None):
    """Build SQL WHERE fragment from a saved filter tree.
    Returns (sql_fragment, params) where sql_fragment starts with ' AND ...' or is ''.

    T985: `tenant_id` is optional and only used to resolve the field_meta overlay
    for a formula field carrying a T981 `selectStyle` (filter by the CHIP, not by
    the raw text). Omitting it costs nothing else -- every other branch is
    overlay-free -- but such a field then filters as plain text again, which is
    the pre-T985 behaviour, so callers should pass it.

    T1999: `dropped`, when a list, receives {field, operator} for every leaf the
    compiler could not build -- so an API caller can be told its answer would be
    WIDER than its question instead of having to read our logs.
    T2301: each entry also carries `widens` (see filter_drops.GroupDrops).
    """
    if not filters:
        return ("", [])
    try:
        fdata = parse_filters(filters)   # T2317: [] -> no filter; other non-tree -> 422
    except (ValueError, TypeError):   # T1300: malformed filter JSON -- a code defect must not read as "no filter"
        return ("", [])

    name_to_fid    = {fname: fid    for fid, fname, fmodel in field_rows}
    name_to_fmodel = {fname: fmodel for fid, fname, fmodel in field_rows}
    fid_to_fmodel  = {fid:   fmodel for fid, fname, fmodel in field_rows}
    _link_cache    = {}  # fid -> (rtid, lrow_rel_id, twin_fid)
    _pf_cache      = {}

    def _link_meta(fid):
        if fid not in _link_cache:
            _m = _link_meta_row(cur, fid)   # T1347: one read, one shape
            _link_cache[fid] = _m[:3] if _m else None
        return _link_cache[fid]

    def _link_primary_col(rtid):
        if rtid not in _pf_cache:
            _pid, _ = _primary_field(cur, rtid)   # T1347
            _pf_cache[rtid] = ('field_%d' % _pid) if _pid else None
        return _pf_cache[rtid]

    def _resolve_select(fid, value, multi=False):
        """Option IDs for the given text value(s). The operand is the option LABEL in
        every vocabulary that reaches this compiler (SelectPill stores titles,
        _eval_cond compares the row's label): a lookup by `value`, never by id."""
        values = list(dict.fromkeys(v.strip() for v in str(value).split(",") if v.strip())) if multi else [value]
        if not values: return []
        ph = ",".join(["%s"] * len(values))
        cur.execute("SELECT id FROM database_selectoption WHERE field_id=%%s AND value IN (%s)" % ph,
                    [fid] + values)
        ids = [r[0] for r in cur.fetchall()]
        joined = option_ids_of_names(cur, fid, value) if multi and len(ids) < len(values) else None   # T2697
        return ids if joined is None else joined

    _user_ids = lambda value: _user_ids_for(cur, tid, tenant_id, value)   # T2430: filters_user.user_ids

    helpers = {"link_meta": _link_meta, "link_primary_col": _link_primary_col,
               "resolve_select": _resolve_select, "user_ids": _user_ids}

    # T985: field_meta selectStyle overlays for THIS table, read once per WHERE
    # build (mtime-cached loader shared with permissions). {fid:int -> style}.
    _sel_styles = {}
    if tenant_id is not None:
        try:
            from .permissions import _field_meta_fields
            for _k, _e in (_field_meta_fields(tid, tenant_id) or {}).items():
                _st = (_e or {}).get("selectStyle")
                if isinstance(_st, dict) and _st.get("options"):
                    try:
                        _sel_styles[int(str(_k).split("_", 1)[1])] = _st
                    except (ValueError, IndexError):
                        pass
        except Exception:
            _sel_styles = {}

    budget = FilterBudget()

    def build_group(group: dict, _depth=1):
        budget.group(_depth)   # T2430: depth and size caps
        ft = group.get("filter_type") or group.get("logicalOperator", "AND")
        op = "AND" if str(ft).upper() != "OR" else "OR"
        parts, params = [], []
        gd = GroupDrops(dropped)   # T2301: what each skipped leaf did to THIS group
        def _child(sub):
            sub_sql, sub_params, sub_drops = build_group(sub, _depth + 1)
            if sub_sql:
                parts.append("(%s)" % sub_sql)
                params.extend(sub_params)
            gd.child(sub_sql, sub_drops)

        for cond in group.get("filters", group.get("conditions", [])):
            budget.leaf()
            if cond.get("type") == "group":
                _child(cond)
                continue

            fname = cond.get("field", "").strip()
            # FilterControl conditions carry {type:"condition", operator:<op>};
            # legacy/view filters put the op directly in `type`. Prefer the
            # explicit operator, else fall back to type (T111-fix 2026-07-03:
            # the old `type or operator` made the operator fallback dead code,
            # so link_row_has picker filters compiled to an empty WHERE).
            raw_op = cond.get("operator") or cond.get("type") or "eq"
            # T1155: `boolean_true` / `boolean_false` carry their operand in the
            # operator NAME, so a plain rename would turn "is unchecked" into
            # "is checked". `split_named_operand` unpacks both halves.
            oper, val = split_named_operand(raw_op, cond.get("value", ""))

            # T111-S4 (strict): the dynamic-value resolver rewrites a strict
            # condition whose SOURCE value resolved to empty into a boolean
            # literal -- positive operator => matches nothing, negated operator
            # => matches everything. No field lookup needed, so this stays ABOVE
            # the `fname` guard. Never produced by the UI, only by the resolver.
            if oper in ("always_false", "always_true"):
                parts.append("false" if oper == "always_false" else "true")
                continue

            if not fname:
                continue
            # fieldId-keyed ("field_8302") preferred; title fallback for legacy saved filters
            if fname.startswith("field_"):
                try:
                    fid = int(fname.split("_", 1)[1])
                except (ValueError, IndexError):
                    fid = None
                if fid not in fid_to_fmodel:
                    fid = None    # T1999: not this table's field -> unknown, never SQL on a missing column
                fmodel = fid_to_fmodel.get(fid)
            else:
                fid    = name_to_fid.get(fname)
                fmodel = name_to_fmodel.get(fname)
            if fid is None:   # T1999: an unknown field widens the answer too
                gd.drop({"field": fname, "operator": oper, "reason": "unknown field"})
                continue

            if fmodel in SECRET_MODELS and oper not in ("empty", "not_empty"):   # T2693
                gd.drop({"field": fname, "name": fname, "operator": oper, "reason": "operator not supported for this field type"})
                continue
            c = _Cond(helpers, cur, tid, tenant_id, cond, oper, val,
                      trusted_uidt(cond.get("fieldUidt", ""), fmodel), fid, fmodel,
                      '"field_%d"' % fid, _sel_styles.get(fid))
            built, why = compile_condition_why(c)
            if built is None:
                # T1155: a condition that matches no builder is DROPPED -- the
                # filter then means something WIDER than what was saved, and
                # before T1155 nothing anywhere said so. That silence is the
                # recurring mechanism behind T874, T883, T1031 S14, T1153 and
                # T1155 itself; each was found by someone counting rows by hand,
                # months later.
                warn_dropped(_log, "filters_sql", cond, oper, why=why)
                gd.drop({"field": fname, "name": next((n for f, n, _m in field_rows if f == fid), fname), "operator": oper,
                       "reason": why if why != "unknown operator" else "operator not supported for this field type"})
                continue
            sql, p = built
            parts.append(sql)
            params.extend(p)

        for sub in group.get("groups", []):
            _child(sub)

        return ((" %s " % op).join(parts), params, gd.settle(op, True)) if parts else ("", [], gd.settle(op, False))

    sql, params, _ = build_group(fdata)
    if not sql:
        return ("", [])
    return (" AND (%s)" % sql, params)
