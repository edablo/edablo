# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_stat.py
# GET /api/stat      — aggregated value from a Baserow table
# POST /api/widget-aggregate/multi — multi-source formula aggregation (the /api/stat/multi alias died in T1348)

import json, logging, math, os, urllib.request, urllib.parse
import threading
from datetime import date as _date
from concurrent.futures import ThreadPoolExecutor
from fastapi import APIRouter, Depends, Query, HTTPException, Body as _Body
from fastapi.responses import JSONResponse
from .public_errors import log_answer, public_text, upstream_error   # T2513
from .observability.swallow import swallow
from .permissions_common import refuse_unreadable   # T2464
from .table_reach import require_table_reachable   # T1953
from .row_access import require_host_row, require_table_read   # T2371
from .deps import get_current_user
from .permissions import (
    is_widget_accessible as _perm_is_widget_accessible,
    blocked_cols_for_request as _perm_field_blocked,
    _resolve_dynamic_filter_values as _dyn_resolve,
    _collect_dynamic_filter_refs as _dyn_collect,
    _source_row_values as _dyn_source_values,
)
from .tenant_context import require_table_in_tenant
from .tenant_ids import request_int   # T2513
from .pg import pg_connect, refuse_db   # T1565: a DB failure names its cause, not its SQL
from .schema_lookup import (field_catalog, primary_field, link_meta_many, link_meta,   # T1347
                            select_options_many, field_type, masked)   # T1486
from . import sql_ident as _sid
from .stat_link_labels import _populate_link_labels   # T1430
from .filters_sql import _build_where_from_br_filters, drops_from_seen, with_drops   # T2301: + the drop helpers
from .row_scope import narrow_ids, settle_me   # T1744: the row boundary, as an id set (see row_scope.row_scope_ids)
from .filter_field_gate import reject_blocked_filter_fields   # T1423, T1869
from .stat_filter_gate import gate_source, me_filter, require_stored_conditions, source_filters, stat_filters, stored_keys   # T2391
from . import date_tokens as _dt
from .number_format import fetch_number_formats   # T1188: one reader of a field's number format

from .turn_gates import HEAVY_READ, turn
router = APIRouter()

_log = logging.getLogger("edablo.router_stat")

BASEROW_TOKEN = os.environ.get("BASEROW_TOKEN", "")
# T1005: imported, not re-declared. This module used to carry its own hardcoded
# copy of the Baserow host; see baserow_client for why there is exactly one.
from .baserow_client import BASEROW_URL  # noqa: E402  (kept next to its old site)
MAX_ROWS      = 25_000

import time as _time
import contextvars as _contextvars
from .stat_formula import safe_formula_eval as _safe_formula_eval, check_multi_limits
from .scoped_cache import ScopedTTLCache   # T2404
_ROW_CACHE_TTL = 15    # seconds (poll interval is 30s, TTL must be < poll)
_ROW_CACHE = ScopedTTLCache("stat rows", _ROW_CACHE_TTL, maxsize=500)   # T2404: table_id -> rows

# In-flight fetch deduplication
_INFLIGHT: dict = {}  # table_id -> threading.Event
_INFLIGHT_LOCK = threading.Lock()

def _snapshot_mode() -> bool:
    """T2429: a snapshot read neither reads nor fills the shared caches."""
    from .snapshot_ctx import get_snapshot_schema
    return get_snapshot_schema() is not None


def _cache_get(table_id: str):
    if _snapshot_mode():
        return None
    return _ROW_CACHE.get(table_id)

def _cache_set(table_id: str, rows: list):
    if _snapshot_mode():
        return
    _ROW_CACHE.put(table_id, rows)

# ── Baserow REST ──────────────────────────────────────────────────
def _br(path: str, method: str = "GET", body: dict = None) -> dict:
    url  = f"{BASEROW_URL}{path}"
    data = json.dumps(body).encode() if body else None
    req  = urllib.request.Request(
        url, data=data, method=method,
        headers={"Authorization": f"Token {BASEROW_TOKEN}", "Content-Type": "application/json"},
    )
    try:
        raw = urllib.request.urlopen(req, timeout=30).read()
        return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        log_answer("router_stat._br", e.code, e.read().decode(errors="replace")); raise HTTPException(502, f"Baserow answered {e.code}")
    except HTTPException:
        raise                              # T1423: keep the refusal's own status
    except Exception as e:
        raise upstream_error(e, "Baserow error", "router_stat._br")

# ── Meta cache: table_id(int) -> {cols, ltar} ────────────────────
_META: dict = {}  # table_id -> (timestamp, meta_dict)
_META_TTL = 300   # seconds (5 min) -- auto-refresh schema on field add/remove

def _get_meta(table_id: str) -> dict:
    tid = int(table_id)
    snap = _snapshot_mode()
    entry = None if snap else _META.get(tid)
    if entry and (_time.time() - entry[0]) < _META_TTL:
        return entry[1]
    conn = pg_connect()
    try:
        cur = conn.cursor()
        cols = {}
        ltar = {}
        single_sel = {}  # {field_name: field_id}
        ltar_fids = {}  # fname -> fid for linkrowfields
        models = {}   # T2693: {field_name: model}, for the values handed out masked
        for fid, fname, fmodel in field_catalog(cur, tid):   # T1347
            cols[fname] = f"field_{fid}"
            models[fname] = fmodel
            if fmodel == "linkrowfield":
                ltar[fname] = {}
                ltar_fids[fname] = fid
            elif fmodel == "singleselectfield":
                single_sel[fname] = fid
        # Fetch ltar relation metadata
        if ltar_fids:
            rel_info = link_meta_many(cur, list(ltar_fids.values()))
            for fname, fid in ltar_fids.items():
                if fid in rel_info:
                    linked_tid, rel_id, twin_fid, _multi = rel_info[fid]
                    # T1347: the primary is a FLAG, not the lowest "order" -- the
                    # old `ORDER BY "order" LIMIT 1` relabelled every link chip
                    # after a column reorder (router_rawdata_fields writes "order"
                    # with no guard on primary). A self-link's junction names its
                    # columns from_/to_, so the pair comes from sql_ident (T1153)
                    # instead of the table{tid}model_id string that made the
                    # post-filter read every self-link as empty.
                    pf_id, _pf_name = primary_field(cur, linked_tid)
                    main_col, linked_col = _sid.link_relation_cols(tid, linked_tid, fid, twin_fid)
                    ltar[fname] = {
                        "rel_id": rel_id,
                        "linked_tid": linked_tid,
                        "main_col": main_col,
                        "linked_col": linked_col,
                        "pf_col": f"field_{pf_id}" if pf_id else None,
                    }
        meta_data = {"cols": cols, "ltar": ltar, "table_id": tid, "single_sel": single_sel, "models": models}
        if not snap:
            _META[tid] = (_time.time(), meta_data)
        return meta_data
    finally:
        conn.close()

def _fetch_all_pg(table_id: str) -> list:
    """Direct PostgreSQL fetch - one query, no REST pagination."""
    tid = int(table_id)
    meta = _get_meta(table_id)
    cols = meta["cols"]
    ltar = meta.get("ltar", {})
    single_sel = meta.get("single_sel", {})
    conn = pg_connect()
    try:
        cur = conn.cursor()
        cur.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_name = %s AND column_name LIKE 'field_%%' ORDER BY ordinal_position",
            (_sid.tbl(tid),)
        )
        existing_cols = {row[0] for row in cur.fetchall()}
        col_map = [
            (name, col, int(col.split("_")[1]))
            for name, col in cols.items()
            if col.startswith("field_") and name not in ltar and col in existing_cols
        ]
        ss_ids = [single_sel[name] for name, _, _ in col_map if name in single_sel]
        select_opts = {fid: {o[0]: o[1] for o in rows}                    # T1486
                       for fid, rows in select_options_many(cur, ss_ids).items()}
        if col_map:
            select_sql = '"id", ' + ", ".join('"' + col + '"' for _, col, _ in col_map)
        else:
            select_sql = '"id"'
        cur.execute(f'SELECT {select_sql} FROM "{_sid.tbl(tid)}" WHERE NOT trashed ORDER BY "order" ASC, id ASC')
        rows = []
        for raw in cur.fetchall():
            d = {"Id": raw[0]}
            for i, (fname, _, _fid) in enumerate(col_map):
                val = raw[i + 1]
                if fname in single_sel and val is not None:
                    d[fname] = {"id": val, "value": select_opts.get(single_sel[fname], {}).get(val, str(val))}
                else:
                    d[fname] = masked(meta.get("models", {}).get(fname), val)
            for lf in ltar:
                d.setdefault(lf, [])
            rows.append(d)
        # Populate LTAR fields from junction tables
        _populate_link_labels(cur, ltar, rows)
        return rows
    finally:
        conn.close()


def _fetch_all(table_id: str, field: str = "", where: str = "", extra_fields: list = None) -> list:
    table_id = str(int(table_id))   # one cache entry per table, however the id is spelled
    if _snapshot_mode():
        # T2429: no cache, no in-flight join, no (live) Baserow REST fallback.
        return _fetch_all_pg(table_id)
    cached = _cache_get(table_id)
    if cached is not None:
        return cached
    with _INFLIGHT_LOCK:
        if table_id in _INFLIGHT:
            ev = _INFLIGHT[table_id]
            is_leader = False
        else:
            ev = threading.Event()
            _INFLIGHT[table_id] = ev
            is_leader = True
    if not is_leader:
        ev.wait(timeout=30)
        return _cache_get(table_id) or []
    try:
        rows = _fetch_all_pg(table_id)
        _cache_set(table_id, rows)
        return rows
    except Exception:
        tid = int(table_id)
        all_rows = []
        page = 1
        while len(all_rows) < MAX_ROWS:
            qs = urllib.parse.urlencode({"page_size": 200, "page": page, "user_field_names": "true"})
            data = _br(f"/api/database/rows/table/{tid}/?{qs}")
            batch = data.get("results", [])
            if not batch:
                break
            for r in batch:
                r["Id"] = r.get("id")
            all_rows.extend(batch)
            if not data.get("next"):
                break
            page += 1
        _cache_set(table_id, all_rows)
        return all_rows
    finally:
        with _INFLIGHT_LOCK:
            _INFLIGHT.pop(table_id, None)
        ev.set()
def _br_count(table_id: str) -> int:
    """Fast count via direct PostgreSQL."""
    tid = int(table_id)
    conn = pg_connect()
    try:
        cur = conn.cursor()
        cur.execute(f'SELECT COUNT(*) FROM "{_sid.tbl(tid)}" WHERE NOT trashed')
        return cur.fetchone()[0]
    finally:
        conn.close()
# ── Operator vocabulary ──────────────────────────────────────────
# Audit 2026-08-26 K-1. `_eval_cond` below is the PYTHON half of the question
# `filters_sql` answers in SQL, and it was reading a THIRD, older vocabulary.
# The names FilterControl actually SAVES for a date condition -- `date_is`,
# `date_is_before`, `date_is_on_or_after`, ... -- were absent here (grep
# 'date_is' in this file returned 0), so every one of them fell out of the
# if/elif chains through a fail-open default: the condition vanished and the
# tile counted the whole table, confidently and wrongly. Measured on a demo
# tenant: 12/12 where the truth was 9/12.
#
# T1173: the alias table itself no longer lives here. It lives in
# `backend/filter_ops.py`, together with the two other vocabularies, because a
# private copy per consumer is the mechanism that produced K-1 in the first
# place: `filters_sql` learned `date_is_before` and this file did not, and
# nothing could notice. `OP_ALIAS` stays as a NAME so the tests and any caller
# reading it keep working -- it is now the shared table, not a second one.
from .filter_ops import (warn_dropped, OP_ALIASES as OP_ALIAS,   # noqa: E402,F401 -- OP_ALIAS is read as RS.OP_ALIAS by test_stat_operator_coverage / test_filter_op_coverage (T1173)
                         split_named_operand as _split_named, NUM_CMP_OPS, is_numeric_cell, number_cmp_hit)
from .filters_lookup import select_hit, lookup_text_hit, lookup_num_hit, LK_NUM_OPS   # noqa: E402 -- T2067, T2262

# What the if/elif chains in `_eval_cond` can actually decide. Spelled in the
# canonical vocabulary of `filter_ops`, so `unlike` and `not_empty` -- this file
# used to say `nlike`/`notempty`, a fourth spelling of two comparisons.
CANONICAL_OPS = frozenset({
    "eq", "neq", "gt", "gte", "lt", "lte",
    "like", "unlike", "anyof", "nanyof",
    "empty", "not_empty", "checked", "unchecked", "boolean",
    "multiselect_has_any_of", "multiselect_has_none_of",
    "link_row_has", "link_row_has_not", "link_row_contains", "link_row_not_contains",
    # T1173: the date family is canonical now rather than aliased onto lt/gt.
    # Collapsing it was lossy: a PERIOD token (`this_month`) names a SPAN, so
    # `date_is this_month` is "inside the month", not "equal to its first day"
    # -- which is what an alias to `eq` compared against, right on the 1st and
    # wrong on the other thirty. `date_tokens.date_predicates` owns the span.
    "date_is", "date_is_not", "date_is_within",
    "date_is_before", "date_is_on_or_before",
    "date_is_after", "date_is_on_or_after",
}) | LK_NUM_OPS   # T2262: lookup "SOME element is a number >/</>=/<= X"

# Operators this evaluator deliberately CANNOT decide -- set algebra, word
# boundaries, counts, spans, collaborators, attachments. Naming them is the
# point: they take the drop-with-warning branch instead of disappearing into a
# fail-open default, and the coverage test reads this set as "known gap, on
# purpose" rather than "forgotten".
UNSUPPORTED_OPS = frozenset({
    # text shapes with no substring equivalent
    "contains_word", "doesnt_contain_word", "like_word", "unlike_word",
    "starts_with", "length_is_lower_than", "length_lt", "is_even_and_whole",
    "has_value_contains_word", "has_not_value_contains_word",
    "has_value_length_is_lower_than",
    # calendar arithmetic. `date_is_within` LEFT this set in T1173: it is a
    # span, and a span is exactly what `date_tokens.resolve_within_range`
    # returns, so there is nothing left to be unable to decide.
    "day_of_month_is", "day_of_month",
    # multi-select set algebra and cardinality
    "multiselect_has_all_of", "multiselect_is_exactly",
    "multiselect_is_not_exactly", "multiselect_has_only",
    "multiselect_count_eq", "multiselect_count_gt", "multiselect_count_lt",
    "multiselect_count_gte", "multiselect_count_lte",
    # link set algebra and cardinality
    "link_row_is_exactly", "link_row_is_not_exactly", "link_row_has_all_of",
    "link_row_has_only",
    "link_count_eq", "link_count_gt", "link_count_lt",
    "link_count_gte", "link_count_lte",
    # collaborators: the row carries {id,name} dicts, so matching a name
    # against their repr would be right often enough to be trusted and wrong
    # without warning -- the exact shape of K-1.
    "user_is", "user_is_not", "user_is_exactly",
    "multiple_collaborators_has", "multiple_collaborators_has_not",
    # attachments
    "filename_contains", "has_file_type", "files_lower_than",
    # lookup: "SOME element ..." over a value-wrapped array
    "has_empty_value", "has_not_empty_value",
    "has_date_equal", "has_date_before", "has_date_on_or_before",
    "has_date_after", "has_date_on_or_after", "has_date_within",
    "has_not_date_equal", "has_not_date_before", "has_not_date_on_or_before",
    "has_not_date_after", "has_not_date_on_or_after", "has_not_date_within",
})

# Process-wide fallback dedup, used only when a caller does not thread a
# per-request set. `_eval_cond` runs once per ROW, so an undeduplicated warning
# prints up to MAX_ROWS times for ONE bad condition; bounded so a long-lived
# process cannot grow it without limit.
_WARNED_KEYS: set = set()
_WARNED_KEYS_MAX = 512


def _warn_wider(cond: dict, operator, why: str, seen=None) -> None:
    """T1155 pattern, ported from filters_sql: a condition that cannot be
    evaluated is still DROPPED -- the answer stays WIDER than what was saved,
    because the SQL half of this same endpoint drops it too and two policies
    for one tile would mean two different numbers for one question -- but the
    drop stops being invisible. One warning per (field, operator, uidt, why):
    pass `seen` (a set) to scope the dedup to one request, otherwise a bounded
    process-wide set is used."""
    key = (str(cond.get("field", "")), str(operator),
           str(cond.get("fieldUidt", "")), why)
    bucket = _WARNED_KEYS if seen is None else seen
    if key in bucket:
        return
    if bucket is _WARNED_KEYS and len(bucket) >= _WARNED_KEYS_MAX:
        bucket.clear()
    bucket.add(key)
    # T1510: the log FORMAT and the counter live in filter_ops.warn_dropped --
    # this function keeps only what is its own, the per-request dedup. Two copies
    # of one sentence drift; that is how the SQL half and this half came to say
    # the same thing differently in the first place.
    warn_dropped(_log, "router_stat", cond, operator, why)


# ── Date keyword resolver ─────────────────────────────────────────
def _resolve_date(v, on_unknown=None) -> _date:
    """A condition value (or a cell) -> a concrete day.

    Audit 2026-08-26 K-1: this used to know FIVE tokens and answer TODAY for
    everything else, silently -- so `months_ago::2`, `this_month`,
    `exact_date::2026-05-15` and every typo alike compared against today, and
    the tile still looked plausible. `date_tokens` (T1073) is the server-side
    twin of the client resolver and knows the whole vocabulary INCLUDING the
    five legacy spellings this dict carried (`today`, `yesterday`, `tomorrow`,
    `oneWeekAgo`, `oneWeekFromNow`), so it becomes the primary path and the
    local dict goes away rather than staying as a shadow copy that can drift.
    Only the point resolver is used: `_eval_cond` compares two single days, and
    a span operator (`date_is_within`) is classified unsupported instead of
    being flattened onto one edge.

    An unresolvable value still yields today -- callers compare against it and
    must not raise -- but `on_unknown` fires so the caller can say so out loud.
    """
    s = str(v)
    resolved = _dt.resolve_date_value(s)   # unknown token -> returned unchanged
    try:
        p = str(resolved)[:10].split("-")
        return _date(int(p[0]), int(p[1]), int(p[2]))
    except (TypeError, ValueError, IndexError):
        if on_unknown is not None:
            on_unknown(s)
        return _date.today()

# ── Python-side filter ───────────────────────────────────────────
def _eval_cond(row: dict, cond: dict, ltar: dict, seen=None) -> bool:
    """Evaluate a single filter condition against a row.

    Speaks every vocabulary that reaches it via OP_ALIAS (legacy eq/neq/gt...,
    the backend names filters_sql uses, and the FilterControl names saved into
    page configs). `seen`, when given, is a mutable set scoping the
    drop-warning dedup to ONE request -- this function runs per row, so without
    it a single unevaluable condition would log once per row.
    """
    if cond.get("type") == "group":
        sub_op  = cond.get("logicalOperator", "and")
        results = [_eval_cond(row, c, ltar, seen) for c in cond.get("conditions", [])]
        return (all(results) if sub_op != "or" else any(results)) if results else True

    field    = cond.get("field", "")
    uidt     = cond.get("fieldUidt", "")
    val      = row.get(field)

    # ── Normalise operator aliases (foreign -> canonical) ────────
    # T1173: `split_named_operand` also unpacks `boolean_true`/`boolean_false`,
    # the one pair whose operand hides in the operator NAME -- a plain rename
    # would turn "is unchecked" into "is checked".
    operator, value = _split_named(cond.get("operator", ""), cond.get("value", ""))

    # T111-S4 literals. The strict dynamic-value resolver rewrites a condition
    # whose source value came back empty into one of these, and this evaluator
    # is the ONLY consumer on the dynamic path (`had_dyn` skips the SQL
    # engine). Falling through as True made a "block everything" rewrite mean
    # "allow everything" -- the widest possible reading of the narrowest
    # possible instruction. filters_sql compiles them to false/true; so do we.
    if operator == "always_false": return False
    if operator == "always_true":  return True

    # An operator with no Python evaluation is dropped, WIDER, but out loud.
    if operator in UNSUPPORTED_OPS:
        _warn_wider(cond, operator, "operator has no Python evaluation", seen)
        return True

    # ── Link/LTAR fields ──────────────────────────────────────────
    if field in ltar:
        is_empty = not val or val == []
        if operator == "empty":    return is_empty
        if operator == "not_empty": return not is_empty
        labels = []
        if str(value).startswith("["):
            try:
                labels = [x.get("label", "") for x in json.loads(str(value)) if x.get("label")]
            except Exception:
                pass
        if not labels:
            labels = [v.strip() for v in str(value).split(",") if v.strip()]
        cur_labels = []
        if isinstance(val, list):
            cur_labels = [str(l.get("value") or l.get("label") or "") for l in val]
        # T1173: the link operators are canonical now instead of being aliased
        # onto anyof/like on the way in -- collapsing them lost the difference
        # between "has any of these records" and "the select equals this label",
        # which are the same alias target and not the same question.
        if operator in ("eq", "anyof", "link_row_has"):
            return any(lbl in cur_labels for lbl in labels)
        if operator in ("neq", "nanyof", "link_row_has_not"):
            return not any(lbl in cur_labels for lbl in labels)
        if operator in ("like", "link_row_contains"):
            return any(str(value).lower() in lbl.lower() for lbl in cur_labels)
        if operator in ("unlike", "link_row_not_contains"):
            return not any(str(value).lower() in lbl.lower() for lbl in cur_labels)
        _warn_wider(cond, operator, "link operator not evaluable", seen)
        return True

    # ── Common empty/notempty ─────────────────────────────────────
    def _is_empty(v):
        if v is None or v == "" or v == []: return True
        if isinstance(v, list):
            # Value-wrapped arrays (lookup / array-formula) wrap as [{value:..}] and
            # collapse to empty only when every wrapped value is empty. Attachment
            # (filefield) items are {name,url,visible_name,..} with NO "value" key,
            # and plain lists carry scalars -- both are non-empty once they hold any
            # item. Previously the "value" probe returned "" for file items, so a
            # non-empty attachment list read as empty (StatTile over-count bug).
            if v and all(isinstance(item, dict) and "value" in item for item in v):
                return all(item.get("value", "") == "" for item in v)
            return False
        return False
    if operator == "empty":    return _is_empty(val)
    if operator == "not_empty": return not _is_empty(val)

    # ── Boolean ───────────────────────────────────────────────────
    # T885: a LOOKUP of a checkbox arrives value-wrapped ([{"id":9,"value":true}]),
    # so the old scalar probe (`val is True or val == 1`) inspected the LIST and
    # reported "unchecked" for every row -- a stat tile filtered on such a field
    # counted zero. Some-element-is-true mirrors what filters_sql compiles for the
    # same operator (T883), so the tile and the grid below it agree.
    def _checked(v):
        if isinstance(v, list):
            return any(_checked(i.get("value") if isinstance(i, dict) else i) for i in v)
        return v is True or v == 1 or str(v).strip().lower() == "true"

    if operator == "checked":   return _checked(val)
    if operator == "unchecked": return not _checked(val)
    if operator == "boolean":
        return _checked(val) if str(value).lower() in ("true", "1") else not _checked(val)

    # ── anyof / nanyof (single- or multi-select) ──────────────────
    # T1173: the multi-select pair is canonical rather than aliased onto
    # anyof/nanyof, and lands here because over a row's chip LABELS the reading
    # is identical -- "some chip is one of these". The set-algebra and count
    # operators are a different question and stay in UNSUPPORTED_OPS.
    if operator in ("multiselect_has_any_of", "multiselect_has_none_of"):
        operator = "anyof" if operator == "multiselect_has_any_of" else "nanyof"
    if operator in ("anyof", "nanyof"):
        hit = select_hit(val, value)   # T2067: a lookup->select nests the option one level deeper
        return hit if operator == "anyof" else not hit
    lk = lookup_text_hit(operator, val, value)   # T2067: eq/neq/like/unlike per lookup element
    if lk is None and operator in LK_NUM_OPS:    # T2262: SOME number element, twin of filters_lookup._lk_num
        if (lk := lookup_num_hit(operator, val, value)) is None:   # None only for a BLANK operand (T2298)
            return _warn_wider(cond, operator, "operand is blank", seen) or True
    if lk is not None:
        return lk

    # ── Normalise single-select dict -> string ────────────────────
    if isinstance(val, dict):
        val = val.get("value") or val.get("id") or ""

    # ── Date comparison ───────────────────────────────────────────
    # T2396: an EMPTY cell of a date formula ("Inspection valid until" left blank
    # for machines without inspections) carried neither a Date uidt nor a date
    # shape, so `date_is_before today` fell through to "not evaluable" and passed
    # WIDER: the tile counted the whole table (58 of 58). A date operator only
    # means something on a date, so the operator itself marks the field as one.
    is_date_field = (uidt in ("Date", "DateTime", "FormulaDate") or operator in _dt.DATE_OP_BASE or
                     (isinstance(val, str) and len(str(val)) >= 10 and str(val)[4:5] == "-"))
    if is_date_field:
        # T1173: the seven date operators are evaluated against a SPAN, through
        # the same three functions the PDF renderer and the form evaluator use
        # (`date_tokens`), so one saved rule cannot mean one thing in a tile and
        # another in a document. Before this they were aliased onto lt/gt and
        # compared to a single day, which silently truncated every PERIOD token:
        # `date_is this_month` asked "is it the 1st?".
        base = _dt.DATE_OP_BASE.get(operator)
        if base:
            lo, hi = (_dt.resolve_within_range if operator == "date_is_within"
                      else _dt.resolve_date_range)(str(value) or "today")
            # An unknown token comes BACK from the resolver unchanged (that is
            # its contract), so a truthy `lo` proves nothing -- 'next_fortnight'
            # would sail through and then be compared to a real day as a string,
            # lexicographically, giving a confident wrong answer. The shape has
            # to be checked, not the presence.
            if not (_dt.is_day(lo) and _dt.is_day(hi)):   # T2147: one guard, shape AND calendar
                _warn_wider(cond, operator,
                            "date token %r not resolvable" % (value,), seen)
                return True
            day = _dt.cell_day(val)
            hit = _dt.date_hit(day, base, lo, hi)
            # "is not" on an empty cell stays FALSE rather than flipping to
            # true: an absent date is SQL NULL, and NULL fails a negation too.
            # Same rule as form_visibility, deliberately.
            return (bool(day) and not hit) if operator == "date_is_not" else hit
        try:
            def _unknown_token(tok):
                _warn_wider(cond, operator,
                            "date token %r not resolvable, compared against today" % tok, seen)
            vd = _resolve_date(str(value), _unknown_token)
            ad = _resolve_date(str(val)[:10]) if val else None
            if ad is None:
                return operator in ("empty",)
            res = {"eq": ad==vd, "neq": ad!=vd, "gt": ad>vd, "gte": ad>=vd,
                   "lt": ad<vd, "lte": ad<=vd}.get(operator)
            if res is None:
                _warn_wider(cond, operator, "date operator not evaluable", seen)
                return True
            return res
        except Exception:
            pass

    # ── String contains ───────────────────────────────────────────
    if operator == "like":  return str(value).lower() in str(val or "").lower()
    if operator == "unlike": return str(value).lower() not in str(val or "").lower()

    # ── Numeric comparison ────────────────────────────────────────
    if operator in NUM_CMP_OPS and is_numeric_cell(uidt, val):   # T2298: same reading as filters_sql._num_cmp
        h = number_cmp_hit(operator, val, value)   # None = BLANK operand -> dropped, like the SQL half
        return h if h is not None else (_warn_wider(cond, operator, "operand is blank", seen) or True)
    try:
        a, b = float(val), float(value)
        res = {"eq": a == b, "neq": a != b, "gt": a > b, "gte": a >= b, "lt": a < b, "lte": a <= b}.get(operator)
    except (TypeError, ValueError):
        pass                      # not a number on either side -> string fallback
    else:
        if res is None:
            _warn_wider(cond, operator, "numeric operator not evaluable", seen)
            return True
        return res

    # ── String comparison fallback ────────────────────────────────
    s = str(val or "")
    if operator == "eq":  return s == str(value)
    if operator == "neq": return s != str(value)
    _warn_wider(cond, operator, "operator not evaluable on this value", seen)
    return True

def _normalize_filter_fields(node: dict, fid_to_name: dict) -> dict:
    """Rewrite condition.field from 'field_XXXX' to the row key (field title).
    Legacy title-keyed conditions pass through unchanged. Non-destructive (copies)."""
    out = dict(node)
    conds = []
    for c in node.get("conditions", []):
        if c.get("type") == "group":
            conds.append(_normalize_filter_fields(c, fid_to_name))
        else:
            f = c.get("field", "")
            if isinstance(f, str) and f.startswith("field_") and f in fid_to_name:
                c = dict(c); c["field"] = fid_to_name[f]
            conds.append(c)
    out["conditions"] = conds
    return out


def _full_post_filter(rows: list, filters: dict, meta: dict, dropped=None) -> list:
    if not filters or not filters.get("conditions"):
        return rows
    ltar  = meta.get("ltar", {})
    # fieldId-keyed (field_XXXX) conditions -> resolve to row key (title) for evaluation
    filters = _normalize_filter_fields(filters, {col: name for name, col in meta.get("cols", {}).items()})
    op    = filters.get("logicalOperator", "and")
    conds = filters.get("conditions", [])
    result = []
    seen: set = set()          # drop-warning dedup, one filter run = one voice
    for row in rows:
        matches = [_eval_cond(row, c, ltar, seen) for c in conds]
        if (all(matches) if op != "or" else any(matches)):
            result.append(row)
    drops_from_seen(seen, dropped)   # T2301
    return result

def _sql_filter_ids(table_id: str, where_str: str, tenant_id=None, *, blocked_cols, exempt=None, dropped=None, current=None):
    """Return the set of row ids matching `where_str` using the SAME SQL engine
    the flat table / drill / Baserow use (_build_where_from_br_filters), so a
    StatTile count/aggregation can never diverge from the list it drills into.

    `where_str` is the toWhereString() JSON envelope (backend-operator form) that
    StatTile already sends alongside the raw `filters`. Returns None when it is
    absent or not a usable JSON envelope -> caller falls back to the Python
    post-filter (_full_post_filter)."""
    if not where_str:
        return None
    try:
        obj = json.loads(where_str)
    except Exception:
        return None
    if not isinstance(obj, dict):
        return None
    tid = int(table_id)
    conn = pg_connect()
    try:
        cur = conn.cursor()
        field_rows = field_catalog(cur, tid)   # T1347
        # T985 hotfix: `current` was referenced here without being in scope --
        # NameError on EVERY filtered call (single count tiles 502'd, multi
        # sources silently computed 0.0 via _compute_source's broad except).
        # The tenant is request state, so callers thread it in explicitly.
        # T1423: a count over `Stawka > 1000` reads a hidden value off the answer.
        reject_blocked_filter_fields(where_str, field_rows, blocked_cols, "filter", exempt=exempt)   # T1869
        # T1744: stat cannot use scoped_where (it needs an ID SET, not a WHERE it
        # owns); T2667: "me" goes through the same function scoped_where calls.
        frag, params = _build_where_from_br_filters(
            cur, tid, settle_me(cur, tid, where_str, current, field_rows), field_rows, tenant_id, dropped=dropped)   # T985: tenant -> selectStyle overlay; T2301
        cur.execute(
            f'SELECT id FROM "{_sid.tbl(tid)}" t WHERE NOT trashed{frag}',
            params,
        )
        return {r[0] for r in cur.fetchall()}
    finally:
        conn.close()

def _matching_ids(table_id, where_str, tree, had_dyn, tenant_id, *, blocked_cols, exempt=None, dropped=None, current=None):
    """The row ids the tile's filter admits, or None -> the caller's Python post-filter.
    The client's `where` first, unless the tree took values from the host record (T1032 S5).
    T2667: a tree that says "me" is compiled too, never judged in Python (me_filter). No
    field gate on that call: the tree was judged AS SENT, before host values went in."""
    ids = None if had_dyn else _sql_filter_ids(table_id, where_str, tenant_id, blocked_cols=blocked_cols, exempt=exempt, dropped=dropped, current=current)
    if ids is None and (mine := me_filter(tree)):
        ids = _sql_filter_ids(table_id, mine, tenant_id, blocked_cols=frozenset(), dropped=dropped, current=current)
    return ids

# ── /api/stat endpoint ────────────────────────────────────────────
def _resolve_field_to_name(table_id: str, field: str) -> str:
    """Translate a fieldId ('field_XXXX') to the row key (field title).
    Title-keyed values pass through unchanged."""
    if isinstance(field, str) and field.startswith("field_"):
        try:
            for name, col in _get_meta(table_id).get("cols", {}).items():
                if col == field:
                    return name
        except Exception:
            pass
    return field


def _field_col_of(table_id: str, field: str):
    """E18-S3: the field_XXXX col behind a stat 'field' param (which may be a
    fieldId or a legacy TITLE). None for a title the table does not have -- then no
    gate applies (an unknown field aggregates to nothing anyway). T2464: a schema
    that will not read is a 503; None there said "not a hidden field"."""
    if not field:
        return None
    if isinstance(field, str) and field.startswith("field_"):
        return field
    try:
        return _get_meta(table_id).get("cols", {}).get(field)
    except Exception:   # noqa: BLE001 -- whatever broke, whose field it is stays unknown
        refuse_unreadable("router_stat._field_col_of", table_id=table_id)


def _stat_field_blocked(current, table_id: str, field: str) -> bool:
    """E18-S3: True when the stat field is role-blocked for the caller's REAL
    role. Stat aggregates DISCLOSE values directly (min/max ARE values; the
    field param is client-supplied), so blocked fields must yield nothing."""
    _col = _field_col_of(table_id, field)
    return bool(_col) and _col in _perm_field_blocked(current, table_id)


_SEP_MAP = {
    'SPACE_PERIOD': 'space_period',
    'SPACE_COMMA':  'space_comma',
    'COMMA_PERIOD': 'comma_period',
}

def _fetch_number_field_meta(field_id_int: int):
    """The StatTile's number format for one field, or None.

    T1188: the READ moved to `number_format.fetch_number_formats` -- the single
    module that knows a number format lives in two tables. What stays here is
    the tile's own VOCABULARY (`decimalPlaces`, separator as a lowercase token),
    which is part of its contract with the front end, layered ON TOP of the
    shared read rather than being a second read of its own.

    Two divergences the old copy carried, both resolved deliberately:

    * It had NO gate on the formula's RESULT type, so a text or date formula
      came back carrying a made-up number format. The shared reader gates on it,
      so such a field now correctly yields None -- there is no number format to
      inherit from a field that is not a number.
    * Its default for a NULL `number_decimal_places` was 2, against 0 everywhere
      else. Measured on live data 2026-08-27: of 1808 formula fields with NULL
      decimals, exactly ZERO are numeric, and no `database_numberfield` row has
      NULL at all -- so for every field the shared reader returns, decimals come
      from the database and the two defaults never actually met. The 2 was only
      ever reachable through the missing type gate above, i.e. on fields that
      should have returned None in the first place.
    """
    try:
        conn = pg_connect()
        try:
            cur = conn.cursor()
            fmt = fetch_number_formats(cur, [field_id_int]).get(int(field_id_int))
            if not fmt:
                return None
            return {
                'prefix':        fmt['prefix'],
                'suffix':        fmt['suffix'],
                'decimalPlaces': int(fmt['decimals'] or 0),
                'separator':     _SEP_MAP.get(fmt['separator'] or '', 'no_formatting'),
            }
        finally:
            conn.close()
    except Exception:
        return None


# ── T1032: record-scoped aggregation (stat tile inside a record detail) ──────
# The tile's MASTER filter is the record being viewed: aggregate only the
# link-target rows related to {hostTable, hostRow} through linkField — a
# link_row field on the host table, or a lookup-of-link (the same two shapes
# LinkedViewWidget binds to). Resolution is server-side against the junction
# table(s): it works whether or not the reverse link field exists, carries no
# URL-length limit, and reads the relation itself (fresher than any client
# copy of the record). The per-table row cache is untouched — the scope is a
# post-filter over the cached rows, exactly like the Python filter path.
from .router_rawdata_fields import _link_relation_meta  # noqa: E402 (junction resolver, self-link aware)


def _parse_field_id(v) -> int:
    """Accept both 'field_123' and '123' (the two forms the frontend holds)."""
    try:
        return int(str(v).replace("field_", ""))
    except (TypeError, ValueError):
        raise HTTPException(422, "Invalid linkField id")


def _record_scope_ids(host_table, host_row, link_field, cur=None):
    """(target_table_id, set(row_ids)) of non-trashed target rows linked to
    host_row via link_field. link_field must live ON host_table (400 else).

    Shapes: linkrowfield = one junction hop; lookupfield over a link = the
    two-hop walk of router_rawdata_convert.lookup_link_target_rows (through
    link on the host, looked-up link on the intermediate). Trashed target
    rows are excluded — junction rows survive a soft delete. An injected
    `cur` makes the SQL walk unit-testable without a live database."""
    host_tid = int(host_table)
    row_id   = int(host_row)
    fid      = _parse_field_id(link_field)
    own  = cur is None
    conn = pg_connect() if own else None
    try:
        c = conn.cursor() if own else cur
        r = field_type(c, fid)                                            # T1486
        if not r or int(r[0]) != host_tid:
            raise HTTPException(400, "linkField does not belong to hostTable")
        model = r[1]
        if model == "linkrowfield":
            lr = link_meta(c, fid)   # T1347
            if not lr or lr[0] is None:
                raise HTTPException(400, "linkField has no target table")
            target_tid = int(lr[0])
            m = _link_relation_meta(c, host_tid, fid)
            if not m:
                return target_tid, set()
            rel_tbl, src_col, dst_col = m
            c.execute(
                f'SELECT DISTINCT j."{dst_col}" FROM "{rel_tbl}" j '
                f'JOIN "{_sid.tbl(target_tid)}" t ON t.id = j."{dst_col}" AND t.trashed = false '
                f'WHERE j."{src_col}" = %s',
                (row_id,),
            )
            return target_tid, {row[0] for row in c.fetchall()}
        if model == "lookupfield":
            c.execute("SELECT through_field_id, target_field_id FROM database_lookupfield WHERE field_ptr_id=%s", (fid,))
            lk = c.fetchone()
            if not lk or not lk[0] or not lk[1]:
                raise HTTPException(400, "Lookup is missing its through/target field")
            through_id, target_id = int(lk[0]), int(lk[1])
            th = link_meta(c, through_id)   # T1347
            if not th or th[0] is None:
                raise HTTPException(400, "The lookup's through field is not a linked-record field")
            inter_tid = int(th[0])
            tg = link_meta(c, target_id)   # T1347
            if not tg or tg[0] is None:
                raise HTTPException(400, "The looked-up field is not a linked-record field")
            target_tid = int(tg[0])
            m1 = _link_relation_meta(c, host_tid, through_id)
            m2 = _link_relation_meta(c, inter_tid, target_id)
            if not m1 or not m2:
                return target_tid, set()
            rel1, s1, d1 = m1
            rel2, s2, d2 = m2
            c.execute(
                f'SELECT DISTINCT j2."{d2}" FROM "{rel1}" j1 '
                f'JOIN "{rel2}" j2 ON j2."{s2}" = j1."{d1}" '
                f'JOIN "{_sid.tbl(target_tid)}" t ON t.id = j2."{d2}" AND t.trashed = false '
                f'WHERE j1."{s1}" = %s',
                (row_id,),
            )
            return target_tid, {row[0] for row in c.fetchall()}
        raise HTTPException(400, "linkField is not a link or lookup-of-link field")
    finally:
        if own and conn is not None:
            conn.close()


def _resolve_stat_filters(filters_obj, host_table, host_row):
    """T1032 S5: condition values in the T111 dynamic shape ({kind:'field'},
    {kind:'self'}) resolve against the HOST record BEFORE any evaluation, so
    every downstream evaluator (the SQL engine, _eval_cond) only ever sees
    literals — the T883/T885 class of per-evaluator drift cannot start here.
    Outside a record context the dynamic leaves resolve empty and follow their
    own onEmpty contract (default: skip), same as the link-picker path.
    Returns (tree, had_dynamic); had_dynamic also tells the caller to SKIP the
    client `where` envelope — it was serialized before substitution, so only
    the Python post-filter sees the resolved truth."""
    if not filters_obj:
        return filters_obj, False
    refs, has_self = _dyn_collect(filters_obj)
    if not refs and not has_self:
        return filters_obj, False
    src_vals = {}
    row_id = None
    if host_table and host_row:
        row_id = int(host_row)
        if refs:
            conn = pg_connect()
            try:
                src_vals = _dyn_source_values(conn.cursor(), host_table, row_id, sorted(refs))
            finally:
                conn.close()
    return _dyn_resolve(filters_obj, src_vals, row_id), True


@router.get("/api/widget-aggregate", dependencies=[turn(HEAVY_READ)])
@router.get("/api/stat")
def get_stat(
    tableId:     str = Query(...),
    aggregation: str = Query("count_records"),
    field:       str = Query(""),
    where:       str = Query(""),
    filters:     str = Query(""),
    pageId:      str = Query(None),
    widgetId:    str = Query(None),
    hostTable:   str = Query(None),
    hostRow:     str = Query(None),
    linkField:   str = Query(None),
    current=Depends(get_current_user),
):
    require_table_read(current, tableId, pageId, widgetId)
    agg = aggregation.lower()
    filters_obj, where = stat_filters(filters, where)   # T2429, T2659: 400 / 422

    # T1032: record scope — the master filter is the record being viewed.
    scope_ids = None
    require_host_row(current, hostTable, hostRow)   # T2371: tenant, table and row rule of the record itself
    if hostTable and hostRow and linkField:
        # The host link field is client-supplied; a role-blocked link discloses
        # the relation itself, so it yields nothing (mirror of _stat_field_blocked).
        if f"field_{_parse_field_id(linkField)}" in _perm_field_blocked(current, hostTable):
            return JSONResponse({"value": None})
        target_tid, scope_ids = _record_scope_ids(hostTable, hostRow, linkField)
        if request_int(tableId, "tableId") != target_tid:
            raise HTTPException(400, "tableId does not match the linkField target table")

    # T1744: the boundary joins the SAME id-set vocabulary the record scope uses,
    # which is what makes one line cover every branch below -- the unfiltered
    # count, the filtered count's intersection, and both aggregate paths.
    scope_ids = narrow_ids(scope_ids, tableId, current)

    # T1423, T2391: judged AS SENT, before any value is filled in. `where` may name
    # another field; _sql_filter_ids gates that one itself.
    _exempt = stored_keys(current, pageId, widgetId, hostTable, tableId) if filters_obj else set()
    if filters_obj:
        require_stored_conditions(current, filters_obj, _get_meta(tableId), _perm_field_blocked(current, tableId), hostTable, _exempt)
    # T1032 S5: dynamic values resolve against the HOST record.
    filters_obj, had_dyn = _resolve_stat_filters(filters_obj, hostTable, hostRow)

    _dropped = []   # T2301: conditions the tile's filter had to skip -> `dropped_conditions`
    if agg == "count_records":
        if scope_ids is not None and not filters_obj:
            return JSONResponse({"value": len(scope_ids)})
        if filters_obj:
            try:
                # Prefer the SQL engine (same as the flat table / drill list) via the
                # normalized `where` envelope; fall back to the Python post-filter
                # only when `where` is absent/legacy (or predates a dynamic-value
                # substitution — S5).
                idset = _matching_ids(tableId, where, filters_obj, had_dyn, current["tenant_id"], blocked_cols=_perm_field_blocked(current, tableId), exempt=_exempt, dropped=_dropped, current=current)
                if idset is not None:
                    if scope_ids is not None:
                        idset &= scope_ids
                    return JSONResponse(with_drops({"value": len(idset)}, _dropped))
                meta = _get_meta(tableId)
                rows = _fetch_all(tableId)
                if scope_ids is not None:
                    rows = [r for r in rows if r.get("Id") in scope_ids]
                rows = _full_post_filter(rows, filters_obj, meta, dropped=_dropped)
                return JSONResponse(with_drops({"value": len(rows)}, _dropped))
            except HTTPException:
                raise                      # T1423: a 403 refusal is an answer, not a 502
            except Exception as e:
                refuse_db("router_stat.get_stat.count_filtered", e, table_id=tableId)
        else:
            try:
                return JSONResponse({"value": _br_count(tableId)})
            except HTTPException:
                raise                      # T1423: a 403 refusal is an answer, not a 502
            except Exception as e:
                refuse_db("router_stat.get_stat.count_rows", e, table_id=tableId)

    if not field:
        return JSONResponse({"value": None, "error": "field required"})

    if _stat_field_blocked(current, tableId, field):   # E18-S3
        return JSONResponse({"value": None})

    field = _resolve_field_to_name(tableId, field)
    try:
        rows = _fetch_all(tableId, field)
        if scope_ids is not None:
            rows = [r for r in rows if r.get("Id") in scope_ids]
        if filters_obj:
            # SQL engine (parity with the table); fall back to the Python
            # post-filter when the normalized `where` envelope is unavailable
            # (or predates a dynamic-value substitution — S5).
            idset = _matching_ids(tableId, where, filters_obj, had_dyn, current["tenant_id"], blocked_cols=_perm_field_blocked(current, tableId), exempt=_exempt, dropped=_dropped, current=current)
            if idset is not None:
                rows = [r for r in rows if r.get("Id") in idset]
            else:
                meta = _get_meta(tableId)
                rows = _full_post_filter(rows, filters_obj, meta, dropped=_dropped)
    except HTTPException:
        raise                              # T1423: keep the refusal's own status
    except Exception as e:
        refuse_db("router_stat.get_stat.aggregate", e, table_id=tableId)

    def _parse_date(v):
        if not v: return None
        try:
            p = str(v)[:10].split("-")
            return _date(int(p[0]), int(p[1]), int(p[2]))
        except Exception:
            return None

    total = len(rows)
    nums, dates = [], []
    for r in rows:
        v = r.get(field)
        if v is not None and v != "":
            try:    nums.append(float(v))
            except (ValueError, TypeError): pass
            d = _parse_date(v)
            if d: dates.append(d)

    empty  = sum(1 for r in rows if r.get(field) in (None, ""))
    filled = total - empty
    unique = len({str(r.get(field, "")) for r in rows if r.get(field) not in (None, "")})

    def _median():
        if not nums: return None
        s = sorted(nums); n = len(s)
        return s[n//2] if n%2 else (s[n//2-1]+s[n//2])/2
    def _std_dev():
        if len(nums)<2: return None
        mean = sum(nums)/len(nums)
        return math.sqrt(sum((x-mean)**2 for x in nums)/(len(nums)-1))
    def _range_days():
        if len(dates)<2: return None
        return (max(dates)-min(dates)).days

    mapping = {
        "sum":            lambda: sum(nums) if nums else None,
        "avg":            lambda: (sum(nums)/len(nums)) if nums else None,
        "median":         _median,
        "min":            lambda: min(nums) if nums else None,
        "max":            lambda: max(nums) if nums else None,
        "range":          lambda: (max(nums)-min(nums)) if len(nums)>=2 else None,
        "std_dev":        _std_dev,
        "earliest_date":  lambda: str(min(dates)) if dates else None,
        "latest_date":    lambda: str(max(dates)) if dates else None,
        "date_range_days":    _range_days,
        "date_range_months":  lambda: (round(_range_days()/30.44,1) if _range_days() is not None else None),
        "count_empty":    lambda: empty,
        "count_filled":   lambda: filled,
        "count_not_empty":lambda: filled,
        "count_unique":   lambda: unique,
        "percent_empty":  lambda: round(empty/total*100,1) if total else 0,
        "percent_filled": lambda: round(filled/total*100,1) if total else 0,
        "percent_not_empty": lambda: round(filled/total*100,1) if total else 0,
        "percent_unique": lambda: round(unique/total*100,1) if total else 0,
    }
    fn    = mapping.get(agg)
    value = fn() if fn else total
    if isinstance(value, float) and value == int(value): value = int(value)
    elif isinstance(value, float): value = round(value, 2)
    field_meta = None
    try:
        fid_col = _get_meta(tableId).get("cols", {}).get(field)
        if fid_col:
            field_meta = _fetch_number_field_meta(int(fid_col.split("_")[1]))
    except Exception:
        pass
    return JSONResponse(with_drops({"value": value, "fieldMeta": field_meta}, _dropped))

# ── /api/widget-aggregate/batch ─────────────────────────────────────
# T984 S5: one POST for a page's worth of single-tile aggregate queries.
# Every single-mode StatTile used to fire its own GET (22 per screen in the
# 2026-08-10 incident window); the browser-side gate (T218 S1) kept the pool
# alive but still cost one HTTP round-trip and one threadpool thread each.
# Each item here runs the SAME code path as the single GET -- it literally
# calls get_stat() with the item's own pageId/widgetId, so per-widget role
# gating (E18) and per-field blocking behave EXACTLY as before; nothing is
# batched at the permission layer. Per-item failures come back as
# {"error", "status"} so one blocked/broken tile cannot fail its neighbours.
# Sequential on purpose: one threadpool thread per batch (not per tile), and
# the first item warms the 15s row cache for siblings on the same table.
_BATCH_MAX_QUERIES = 40


@router.post("/api/widget-aggregate/batch", dependencies=[turn(HEAVY_READ)])
def get_stat_batch(body: dict = _Body(...), current=Depends(get_current_user)):
    queries = body.get("queries") or []
    if not isinstance(queries, list) or not queries:
        return JSONResponse({"results": []})
    if len(queries) > _BATCH_MAX_QUERIES:
        raise HTTPException(400, f"too many queries (max {_BATCH_MAX_QUERIES})")
    results = []
    for q in queries:
        if not isinstance(q, dict):
            results.append({"error": "invalid query", "status": 400})
            continue
        try:
            resp = get_stat(
                tableId=str(q.get("tableId") or ""),
                aggregation=str(q.get("aggregation") or "count_records"),
                field=str(q.get("field") or ""),
                where=str(q.get("where") or ""),
                filters=str(q.get("filters") or ""),
                pageId=q.get("pageId"),
                widgetId=q.get("widgetId"),
                hostTable=q.get("hostTable"),
                hostRow=q.get("hostRow"),
                linkField=q.get("linkField"),
                current=current,
            )
            results.append(json.loads(resp.body))
        except HTTPException as e:
            results.append({"error": str(e.detail), "status": e.status_code})
        except Exception as e:
            results.append({"error": public_text(e, "This number could not be computed", "router_stat.get_stat_batch"), "status": 500})
    return JSONResponse({"results": results})


# ── /api/stat/multi ────────────────────────────────────────────────
class _SourceError(Exception):
    """One source of a multi-source tile could not be computed (T990)."""


def _compute_source(src: dict, tenant_id=None, *, blocked_cols, current=None, exempt=None) -> float:   # T1423; T1744 current -> row boundary; T1869 exempt
    table_id    = src.get("tableId", "")
    field       = src.get("field", "")
    fn          = (src.get("fn") or "sum").lower()
    filters_raw = src.get("filters")
    where_str   = src.get("where") or ""
    if not table_id:
        return 0.0
    host_table = src.get("hostTable")
    host_row   = src.get("hostRow")
    link_field = src.get("linkField")
    field = _resolve_field_to_name(table_id, field)
    try:
        # T1032 S3: an optional per-source record scope — the same triple the
        # single-tile path takes; a source without it aggregates globally.
        scope_ids = None
        if host_table and host_row and link_field:
            target_tid, scope_ids = _record_scope_ids(host_table, host_row, link_field)
            if int(table_id) != target_tid:
                raise ValueError("tableId does not match the linkField target table")
        # T1744: same narrowing as the single-tile path. A formula tile that
        # summed across a boundary would put the hidden rows' TOTAL on screen,
        # which discloses them just as surely as listing them.
        scope_ids = narrow_ids(scope_ids, table_id, current)
        rows = _fetch_all(table_id, field)
        if scope_ids is not None:
            rows = [r for r in rows if r.get("Id") in scope_ids]
        if where_str or filters_raw:
            # SQL engine (parity with the table) via the normalized `where`;
            # fall back to the Python post-filter on the raw `filters`.
            # T1032 S5: dynamic values resolve against the host first; the
            # client `where` predates that substitution, so it is skipped then.
            fobj = source_filters(src)
            fobj, had_dyn = _resolve_stat_filters(fobj, host_table, host_row)
            idset = _matching_ids(table_id, where_str, fobj, had_dyn, tenant_id, blocked_cols=blocked_cols, exempt=exempt, current=current)
            if idset is not None:
                rows = [r for r in rows if r.get("Id") in idset]
            elif fobj:
                meta = _get_meta(table_id)
                rows = _full_post_filter(rows, fobj, meta)
    except Exception as e:
        # T990: a source that FAILED is not a source that measured zero.
        # E18-S3 above already refuses to render a formula over silently
        # zeroed sources; this closes the same hole for a source that RAISED
        # (T985: a NameError in the filter engine made every filtered multi
        # tile render 0.0 as if it were the answer).
        swallow('router_stat._compute_source', table_id=table_id, field=field)
        raise _SourceError(f'source {table_id!r} failed') from e   # T1565: swallow() above kept the driver text; the tile does not need it
    if fn == "count":
        return float(len(rows))
    nums = []
    for r in rows:
        v = r.get(field)
        if v is not None and v != "":
            try: nums.append(float(v))
            except: pass
    if fn == "sum": return sum(nums) if nums else 0.0
    if fn == "avg": return (sum(nums)/len(nums)) if nums else 0.0
    if fn == "min": return min(nums) if nums else 0.0
    if fn == "max": return max(nums) if nums else 0.0
    return sum(nums) if nums else 0.0


@router.post("/api/widget-aggregate/multi", dependencies=[turn(HEAVY_READ)])
def get_stat_multi(body: dict = _Body(...), current=Depends(get_current_user)):
    if not _perm_is_widget_accessible(current, body.get("pageId"), body.get("widgetId")):
        raise HTTPException(status_code=403, detail="Your role is not allowed to access this widget")
    sources = body.get("sources", {})
    formula = (body.get("formula") or "A").upper()
    if not sources:
        return JSONResponse({"value": None, "error": "no sources"})
    check_multi_limits(sources, formula)   # T2429: 400 past the caps
    keys = list(sources.keys())
    _exempt = {}
    for _k in keys:
        _stid = sources[_k].get("tableId")
        if _stid:
            require_table_in_tenant(_stid, current["tenant_id"])
            require_table_reachable(current, _stid)   # T1953: no visible page/card leads here -> 403
            # E18-S3: any role-blocked source field voids the whole tile --
            # partial formulas over silently-zeroed sources would mislead.
            if _stat_field_blocked(current, _stid, sources[_k].get("field", "")):
                return JSONResponse({"value": None})
            # T1032 S3: a record-scoped source — void the tile on a role-blocked
            # host link (the relation itself discloses which rows belong to it).
            _hst = sources[_k].get("hostTable")
            require_host_row(current, _hst, sources[_k].get("hostRow"))   # T2371
            if _hst and sources[_k].get("linkField"):
                if f"field_{_parse_field_id(sources[_k]['linkField'])}" in _perm_field_blocked(current, _hst):
                    return JSONResponse({"value": None})
            if sources[_k].get("filters") or sources[_k].get("where"):   # T1423, T2391
                _exempt[_k] = gate_source(current, body, sources[_k], _get_meta(_stid), _perm_field_blocked(current, _stid), _stid)
    # T218 S1: cap the per-request fan-out. max_workers=len(keys) let a single
    # multi-source tile check out len(keys) pooled PG connections at once --
    # with the DEV pool (PG_POOL_MAX was 6, raised to 12 in T229) one 6+-source
    # tile could exhaust it by itself. 4 keeps the parallelism win for typical
    # 2-4 source formulas while bounding the worst case; the per-table row cache
    # (_ROW_CACHE) makes the queued sources cheap once the first ones have
    # warmed it.
    with ThreadPoolExecutor(max_workers=max(1, min(len(keys), 4))) as ex:
        # T2429: a bare submit drops contextvars -> snapshot tiles read live.
        futures = {k: ex.submit(_contextvars.copy_context().run, _compute_source, sources[k], current["tenant_id"],
                                blocked_cols=_perm_field_blocked(current, sources[k].get("tableId")),   # T1423
                                current=current, exempt=_exempt.get(k)) for k in keys}   # T1744: the row boundary needs the caller, not just the tenant
    try:
        ns = {k: f.result() for k, f in futures.items()}
    except _SourceError as e:
        # Same status the single-tile path returns for the same failure, so
        # the tile shows its error instead of a plausible-looking number.
        raise HTTPException(502, str(e))
    try:
        result = _safe_formula_eval(formula, ns)
        if isinstance(result, float):
            result = int(result) if result == int(result) else round(result, 2)
    except Exception as e:
        return JSONResponse({"value": None, "error": "Formula error: " + ("division by zero" if isinstance(e, ZeroDivisionError) else public_text(e, "it could not be computed", "router_stat.get_stat_multi"))})
    partials = {}
    for k, v in ns.items():
        partials[k] = int(v) if isinstance(v, float) and v == int(v) else round(v, 2) if isinstance(v, float) else v   # int-ok: computed
    return JSONResponse({"value": result, "partials": partials})
