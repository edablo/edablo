# SPDX-License-Identifier: AGPL-3.0-or-later
"""
Table export (T27) -- CSV / XLSX / PDF of the current table view.
Endpoint: POST /api/export/table

Single source of truth for rows: this reuses get_table_data (router_baserow),
which already resolves every field type (single/multi select -> label, link ->
related-row primary, collaborators -> names, dates -> ISO) AND strips columns
the REAL role may not see (hidden_cols_for_request | blocked_cols_for_request).
Permissions are therefore enforced ONCE, in the data layer -- the export never
re-implements field resolution and cannot leak a role-blocked column.

The client sends the visible columns (ordered, with the on-screen header label and,
since T774, the on-screen px `width`) plus the same effectiveFilters string the grid
uses. The export reflects the
FULL filtered dataset (limit=0), not just the <=200 rows the grid keeps loaded
in the default (non-grouped) case.

GROUPING + SUBTOTALS (cz.2): when the view is grouped the client also sends
`groupBy` ([{fieldId,desc}], the active grouping) and `aggregations`
([{fieldId,aggType}], the footer "Summarize" config). The server then groups the
fetched rows -- replicating the grid's group ORDER exactly (value-sorted:
date/number/locale, empty last, desc reverses, see useTableSortGroup.buildGroupTree)
-- and interleaves a group-header row + the group's data rows + a per-group
SUBTOTAL row, plus a grand-total row. Subtotals reuse the footer aggType per
column; with no footer config it defaults to SUM of numeric columns.

Cell flattening mirrors frontend/src/utils/exportTable.js::flattenCell.
"""
import csv
import io
import json
import logging
import os
import re
import threading
import datetime as _dt

from fastapi import APIRouter, Depends, HTTPException, Body, Request
from fastapi.responses import Response

from .filter_tree_shape import filter_text   # T2659
from .deps import get_current_user
from .schema_lookup import field_catalog, select_options   # T1347
from .checklist_value import checklist_text   # T701: Checklist cells export as lines with a box sign
from .location_value import location_text   # T829 S4: Location cells export as their address
from .turn_gates import EXPORT, turn   # T2718
from .collation import sort_key as _label_key, locale_from_headers   # T1090/T1101: group keys order like the grid, in the reader's alphabet
from .pg import pg_connect, PgError
# T1485: chip saturation + the white mix live in ONE place; the local copy here
# said 0.6 under a comment claiming it equalled chipColors.js, which had been 0.72
# since 2026-07-30 -- five weeks of paler chips in every export.
from .chip_colors import mix_white as _mix_white
from .tenant_context import require_table_in_tenant
from .tenant_ids import row_ids, MAX_SCOPE_ROWS   # T2513
from .permissions import (is_widget_accessible as _perm_is_widget_accessible,
                          resolve_op_context as _perm_resolve_op_context,
                          widget_op_allowed as _perm_widget_op_allowed,
                          record_op_allowed as _perm_record_op_allowed,   # T2455
                          _field_meta_fields)   # T981: selectStyle overlay on formula fields
from .export_xlsx import write_xlsx as _write_xlsx, _col_align   # noqa: F401  T2411 p.3 (_col_align: the PDF writer and tests import it here)
from .pdf_name_tokens import (resolve_name_template as _resolve_name_template,   # T839
                              has_tokens as _has_tokens, safe_filename as _safe_filename)   # T2274: moved there, re-exported
from .router_baserow import get_table_data, role_columns
from .widget_context import require_export_table as _require_export_table   # T2444
from .widget_context import require_host_leads_to as _require_host_leads_to   # T2417 follow-up
from .export_tree import apply_lead_column as _apply_lead_column, tree_fetch_fids, tree_plan   # T2151
from .export_tree import family_extend, family_order   # T2274
from .date_display import field_opts as _date_field_opts, format_value as _fmt_date
from .number_format import fetch_number_formats   # T1188: one reader of a field's number format

router = APIRouter()

_FORMATS = frozenset({"csv", "xlsx"})

# Baserow field models whose values are numeric / temporal (for group sort +
# default-SUM subtotal targeting). Mirrors useTableSortGroup _BGN / _BGD.
_NUMERIC_MODELS = frozenset({"numberfield", "ratingfield", "durationfield", "autonumberfield", "countfield"})
_DATE_MODELS    = frozenset({"datefield", "createdonfield", "lastmodifiedfield"})



# ── chip colours (port of frontend utils/chipColors.js) ──────────────────────
# Baserow select-option colour name -> raw hex (kept in sync with chipColors.js).
_BR_HEX = {
    "light-blue": "#f0f4fc", "blue": "#dae4fd", "dark-blue": "#acc8f8", "darker-blue": "#689ef1",
    "light-green": "#ecfcf1", "green": "#d0f6dc", "dark-green": "#a0eeba", "darker-green": "#41dd75", "deep-dark-green": "#1db954",
    "light-red": "#fff2f0", "red": "#ffdeda", "dark-red": "#ffbdb4", "darker-red": "#ff7b69",
    "light-orange": "#fffbf0", "orange": "#fff4da", "dark-orange": "#ffe9b4", "darker-orange": "#ffd269",
    "light-yellow": "#fffbf0", "yellow": "#ffe9b4", "dark-yellow": "#ffdd8f", "darker-yellow": "#ffd269",
    "light-purple": "#f9f1fd", "purple": "#dfb9f7", "dark-purple": "#cf96f2", "darker-purple": "#bf73ee",
    "light-pink": "#f7e1f2", "pink": "#f7b2e7", "dark-pink": "#f285d9", "darker-pink": "#ff6dde",
    "light-cyan": "#cff5fa", "cyan": "#a0ebf5", "dark-cyan": "#70e0ef", "darker-cyan": "#41d6ea",
    "light-brown": "#f5e6dc", "brown": "#f5ceb0", "dark-brown": "#f5c098", "darker-brown": "#f5a96e",
    "light-gray": "#f5f5f5", "gray": "#d7d8d9", "dark-gray": "#b5b5b7", "darker-gray": "#b5b5b7",
}
_NEUTRAL_CHIP_BG = "#edf0f4"            # link / collaborator / created-by chips (gray)
_CHIP_FG_DARK    = "#374151"
_CHIP_FG_LIGHT   = "#ffffff"
_PERSON_STR_MODELS = frozenset({"createdbyfield", "lastmodifiedbyfield"})


def _is_light(hex6):
    if not hex6 or len(hex6) < 7:
        return True
    r = int(hex6[1:3], 16) / 255.0
    g = int(hex6[3:5], 16) / 255.0
    b = int(hex6[5:7], 16) / 255.0
    return (0.299 * r + 0.587 * g + 0.114 * b) > 0.55


def _br_to_hex(color):
    if not color:
        return None
    raw = color if color.startswith("#") else _BR_HEX.get(color)
    return _mix_white(raw) if raw else None


def _chip(text, color):
    """(text, bg_hex, fg_hex) for one chip. Unknown/None colour -> neutral gray."""
    t = (text or "")[:80]
    bg = _br_to_hex(color) or _NEUTRAL_CHIP_BG
    fg = _CHIP_FG_DARK if _is_light(bg) else _CHIP_FG_LIGHT
    return (t, bg, fg)


def _select_option_colors(fid):
    """value -> Baserow colour name for one single-select field (get_table_data
    strips colour and returns only option text, so resolve it here)."""
    conn = pg_connect()
    try:
        cur = conn.cursor()
        return {v: c for _i, v, c in select_options(cur, fid)}   # T1347
    except Exception:
        return {}
    finally:
        conn.close()


def _formula_select_chip(v, style):
    """T981: one chip for a FORMULA field carrying a panel-side `selectStyle`
    overlay (field_meta) -- Airtable's "format the text result as a single
    select", which Baserow has no field attribute for.

    TWIN of frontend/src/utils/selectStyle.js::resolveSelectChip -- keep the
    matching rules in sync (same arrangement as _flatten_cell /
    exportTable.js::flattenCell). Exact match on the trimmed string form, then
    the configured fallback option (an EMPTY result matches no option, which is
    precisely what the fallback is for), else None -> the cell prints as plain
    text, exactly as it did before the overlay existed."""
    opts = style.get("options") if isinstance(style, dict) else None
    if not isinstance(opts, list) or not opts:
        return None
    val = v
    if isinstance(val, list):
        val = val[0] if val else None
    if isinstance(val, dict):
        val = val.get("value") or val.get("title") or val.get("name")
    s = "" if val is None else str(val).strip()

    def _find(target):
        return next((o for o in opts
                     if isinstance(o, dict) and str(o.get("value") or "").strip() == target), None)

    hit = _find(s) if s else None
    if hit is None:
        fb = style.get("fallback")
        if isinstance(fb, str) and fb.strip():
            hit = _find(fb.strip())
    if hit is None:
        return None
    return [_chip(str(hit.get("value") or ""), hit.get("color"))]


def _cell_chips(v, model, color_map, select_style=None):
    """Coloured-chip metadata for a cell (mirrors the grid); None means the cell
    renders as plain wrapping text. Chips are used only for short categorical /
    person / short categorical values: single-select + multi-select carry the
    option colour; collaborator / created-by / last-modified-by are neutral gray.
    linkrowfield and filefield return None so long names / filenames wrap as text
    instead of overflowing the cell.

    T981: `select_style` is the field_meta selectStyle overlay for a FORMULA
    field. It is consulted LAST, after every native chip-owning model, so it can
    only ever affect a cell that would otherwise have printed as plain text --
    a hand-written overlay on a select field cannot hijack the real options."""
    if model == "singleselectfield":
        txt = v if isinstance(v, str) else ""
        return [_chip(txt, (color_map or {}).get(txt))] if txt else None
    if model == "multipleselectfield":
        if isinstance(v, list) and v:
            out = [_chip(str(it.get("value") or ""), it.get("color"))
                   for it in v if isinstance(it, dict) and it.get("value")]
            return out or None
        return None
    if model in _PERSON_STR_MODELS:                       # created-by / last-modified-by
        txt = v if isinstance(v, str) else ""
        return [_chip(txt, None)] if txt else None
    if model == "multiplecollaboratorsfield":
        if isinstance(v, list) and v:
            out = [_chip(str(it.get("name") or it.get("value") or "").strip(), None)
                   for it in v if isinstance(it, dict) and (it.get("name") or it.get("value"))]
            return out or None
        return None
    if select_style:
        return _formula_select_chip(v, select_style)
    return None


# ── helpers ──────────────────────────────────────────────────────────────────
def _fid_int(raw):
    """'field_123' | '123' | 123 -> 123, else None."""
    s = str(raw)
    s = s[6:] if s.startswith("field_") else s
    try:
        return int(s)
    except (TypeError, ValueError):
        return None


def _flatten_cell(v):
    """get_table_data row value -> export scalar. Returns native int/float/bool
    where possible so XLSX can write typed cells; CSV/PDF stringify downstream.
    Mirrors utils/exportTable.js::flattenCell (join rules must stay in sync)."""
    if v is None:
        return ""
    if isinstance(v, bool):
        return "Yes" if v else "No"
    if isinstance(v, (int, float)):
        return v
    if isinstance(v, list):
        parts = []
        for it in v:
            if isinstance(it, dict):
                parts.append(str(it.get("visible_name") or it.get("value") or it.get("name") or it.get("title") or "").strip())
            elif it is not None:
                parts.append(str(it).strip())
        return ", ".join(p for p in parts if p)
    if isinstance(v, dict):
        return str(v.get("label") or v.get("value") or v.get("name") or v.get("url") or "").strip()
    s = str(v)
    # T829 S4: a Location cell is a plain string holding JSON, so CSV/XLSX/PDF
    # showed the raw object. Flatten it to the address (or the coordinates when
    # there is none). location_text is deliberately strict -- unrelated JSON in
    # an ordinary text column falls through and is exported verbatim.
    if s[:1] == "{":
        loc = location_text(s)
        if loc is not None:
            return loc
    if s.lstrip()[:1] == "[":
        items = checklist_text(s)   # T701, strict in the same way
        if items is not None:
            return items
    return s


def _num_out(x):
    """Numeric aggregate -> int when whole, else 2dp (mirrors router_aggregate)."""
    try:
        f = float(x)
    except (TypeError, ValueError):
        return x
    return int(f) if f == int(f) else round(f, 2)


def _disp(v):
    """Scalar -> display string for CSV / PDF (whole floats without trailing .0)."""
    if v is None or v == "":
        return ""
    if isinstance(v, bool):
        return "Yes" if v else "No"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


# ── number display formatting (mirrors grid fmtNumber + renderNumberAffix) ────
_VALUE_AGGS = frozenset({"sum", "avg", "min", "max", "median"})


def _group_number(f, d, sep):
    """Format float f with d decimals + thousands/decimal separators, matching the
    grid's fmtNumber (SPACE_COMMA / SPACE_PERIOD / COMMA_PERIOD / PERIOD_COMMA;
    anything else = no grouping)."""
    s = (sep or "").upper()
    if s in ("SPACE_COMMA", "SPACE_PERIOD", "COMMA_PERIOD", "PERIOD_COMMA"):
        base = "{:,.{d}f}".format(f, d=d)            # 1,234.50 (comma/period)
        if s == "COMMA_PERIOD":
            return base
        if s == "SPACE_PERIOD":
            return base.replace(",", " ")
        if s == "SPACE_COMMA":
            return base.replace(",", "\x00").replace(".", ",").replace("\x00", " ")
        return base.replace(",", "\x00").replace(".", ",").replace("\x00", ".")  # PERIOD_COMMA
    return "{:.{d}f}".format(f, d=d)


def _fmt_num(x, spec):
    """(prefix, suffix, decimals, separator) -> formatted number string with affix
    (mirrors fmtNumber + renderNumberAffix)."""
    prefix, suffix, decimals, sep = spec
    try:
        f = float(x)
    except (TypeError, ValueError):
        return str(x)
    num = _group_number(f, decimals if decimals is not None else 2, sep)
    return " ".join(p for p in (prefix, num, suffix) if p)


def _number_field_fmts(fids):
    """field id -> (prefix, suffix, decimals, separator) for fields whose number
    format is worth rendering.

    T1188: the READ is `number_format.fetch_number_formats` -- the one module
    that knows a number format lives in TWO tables. Reading only
    `database_numberfield` (as this did) meant a numeric formula / rollup /
    lookup lost its prefix and suffix in CSV, XLSX and -- through
    `_build_export`, which `pdf_render` imports -- on the PDF, while the grid,
    the pivot and the chart printed it. That is the same bug T1031 S16 fixed in
    the pivot alone.

    The two rules below stay HERE, at the export boundary, and deliberately do
    NOT move into the shared reader:

    * Plain columns are dropped. A column with no prefix, no suffix, 0 decimals
      and no thousands separator has nothing to render, and handing it a display
      STRING would demote a real number in XLSX to text -- no sorting, no
      arithmetic in the file the client opens. Chart and pivot want the format
      even at `decimals: 0`, so this predicate is export POLICY, not a property
      of the format.
    * Affixes are stripped. Baserow only trims them on some paths (see the note
      in `conditional_rollup.py`), so an untrimmed suffix prints "8  h" with a
      double space in CSV. Presentation again -- the shared reader returns the
      raw stored value on purpose.
    """
    if not [f for f in (fids or []) if f is not None]:
        return {}                       # no columns -> no connection to open
    conn = pg_connect()
    try:
        cur = conn.cursor()
        raw = fetch_number_formats(cur, fids)
    finally:
        conn.close()
    out = {}
    for fid, f in raw.items():
        pre = (f.get("prefix") or "").strip()
        suf = (f.get("suffix") or "").strip()
        sep = (f.get("separator") or "").upper()
        dec = int(f.get("decimals") or 0)
        if pre or suf or dec or sep not in ("", "NONE"):
            out[fid] = (pre, suf, dec, sep)
    return out


def _table_name(tid: int) -> str:
    conn = pg_connect()
    try:
        cur = conn.cursor()
        cur.execute("SELECT name FROM database_table WHERE id = %s", (tid,))
        r = cur.fetchone()
        return (r[0] if r and r[0] else ("table_" + str(tid)))
    except PgError:   # T1300: a failed lookup names the file table_<id>; a code defect must not
        return "table_" + str(tid)
    finally:
        conn.close()


def _field_map(tid: int):
    """id -> (name, model) for every live field of the table."""
    conn = pg_connect()
    try:
        cur = conn.cursor()
        return {fid: (fname, fmodel) for fid, fname, fmodel in field_catalog(cur, tid)}   # T1347
    finally:
        conn.close()


# ── per-group / grand-total aggregation (over already-fetched, flattened rows) ─
def _aggregate(values, agg_type):
    """Aggregate a column's flattened cells. Numeric aggs only count native
    int/float cells (so a string year column isn't summed). Reuses the footer
    aggType vocabulary (router_aggregate); returns a cell value ('' when N/A)."""
    at = (agg_type or "").lower()
    nums = [float(v) for v in values if isinstance(v, (int, float)) and not isinstance(v, bool)]
    non_empty = [v for v in values if v not in (None, "")]
    if at == "sum":    return _num_out(sum(nums)) if nums else ""
    if at == "avg":    return _num_out(sum(nums) / len(nums)) if nums else ""
    if at == "min":    return _num_out(min(nums)) if nums else ""
    if at == "max":    return _num_out(max(nums)) if nums else ""
    if at == "median":
        if not nums:
            return ""
        s = sorted(nums); n = len(s)
        return _num_out(s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2)
    if at in ("filled", "count"):   return len(non_empty)
    if at == "empty":               return len(values) - len(non_empty)
    if at == "unique":              return len({str(v) for v in non_empty})
    if at == "checked":             return sum(1 for v in values if v == "Yes")
    if at == "unchecked":           return sum(1 for v in values if v == "No")
    if at == "pct_filled":          return (round(len(non_empty) / len(values) * 100, 1) if values else 0)
    if at == "pct_empty":           return (round((len(values) - len(non_empty)) / len(values) * 100, 1) if values else 0)
    if at == "earliest":            return min((v for v in non_empty if isinstance(v, str)), default="")
    if at == "latest":              return max((v for v in non_empty if isinstance(v, str)), default="")
    # default / unknown -> sum when numeric, else blank
    return _num_out(sum(nums)) if nums else ""


def _grp_sorted(keys, model, desc, locale=None):
    """Group-key order matching the grid (buildGroupTree): empty ('') always
    last; numeric/date/locale compare; desc reverses non-empty only."""
    def kf(k):
        if k == "":
            return (1, 0)
        if model in _NUMERIC_MODELS:
            try:
                return (0, float(k))
            except (TypeError, ValueError):
                return (0, 0.0)
        if model in _DATE_MODELS:
            return (0, k)                # ISO sorts lexically
        # T1090 S2: .lower() is not a collation -- it leaves L-with-stroke at
        # U+0141, i.e. after Z, so a grouped export disagreed with the grid it
        # was exported from. _label_key is the same key the grid's collator and
        # the pivot already use.
        return (0, _label_key(k, locale))
    s = sorted(keys, key=kf)
    if desc:
        non_empty = [k for k in s if k != ""]
        empty = [k for k in s if k == ""]
        non_empty.reverse()
        s = non_empty + empty
    return s


def _apply_sort(order, sort_spec, data_matrix, fid_to_col, col_models):
    """Reorder row indices by the grid's sort state (sort_spec=[{fieldId,desc}]).
    'nr' -> original Baserow 'order' (the fetch order); field columns -> type-aware
    value compare (numeric / date / locale); empties always last regardless of
    direction (mirrors TanStack sortUndefined). Unknown columns are skipped.
    Stable multi-level: least-significant level applied first."""
    levels, seen = [], set()
    for s in (sort_spec or []):
        raw = str(s.get("fieldId", ""))
        desc = bool(s.get("desc"))
        if raw == "nr":
            if "nr" not in seen:
                seen.add("nr")
                levels.append(("nr", None, None, desc))
            continue
        fid = _fid_int(raw)
        # A column sorts once: its first level decides, a repeat changes nothing.
        if fid is not None and fid in fid_to_col and fid not in seen:
            seen.add(fid)
            ci = fid_to_col[fid]
            levels.append(("col", ci, col_models[ci], desc))
    if not levels:
        return order
    out = list(order)
    for kind, ci, model, desc in reversed(levels):
        if kind == "nr":
            out = sorted(out, key=lambda i: i, reverse=desc)
            continue

        def _val(i, ci=ci, model=model):
            v = data_matrix[i][ci]
            if model in _NUMERIC_MODELS:
                try:
                    return float(v)
                except (TypeError, ValueError):
                    return 0.0
            if model in _DATE_MODELS:
                return str(v)
            return str(v).lower()

        ne = [i for i in out if data_matrix[i][ci] not in (None, "")]
        em = [i for i in out if data_matrix[i][ci] in (None, "")]
        ne.sort(key=_val, reverse=desc)
        out = ne + em          # empties always last, regardless of direction
    return out


def _row_id(r):
    return r.get("id") or r.get("Id") or r.get("_id") or ""


def _host_export_gate(current, body, page_id, table_id):
    """T2448 p2: a drill-list panel exports through the placeholder widget '__linked__' and now sends
    `hostWidgetId`, the widget it was opened from. True = that id resolved to a real widget of the
    page and its allowExport switch ALLOWS this caller (a denial raises 403). False = nothing
    to judge (no id, or it resolves nowhere): the caller falls back to the legacy rule.
    T2417 follow-up (release review): the host counts ONLY for widgetId '__linked__', and only for
    a table the host shows or its card leads to (a link field) -- before, any allowExport widget
    of the page could stand in for any table.
    T2455 (R2-11): a drill opened from a widget of a RECORD CARD names a host the page does not
    hold. It is looked up the way every other card widget id is (widget_context.locate: only what
    this role can open), so that drill keeps exporting now that the legacy rule is off. A section
    header is not a host: it has no Export switch."""
    host = body.get("hostWidgetId")
    if not host or not page_id or body.get("widgetId") != "__linked__":
        return False
    hk, hw = _perm_resolve_op_context(current, page_id, host, scoped=False, draft=bool(body.get("draft")))
    hosts = [hw] if hk == 'widget' else []
    if not hosts:
        from .widget_context import locate as _locate
        hosts = [w for _k, w in _locate(current, page_id, host)
                 if isinstance(w, dict) and not w.get('_section_header')]
    if not hosts:
        return False
    for hw in hosts:
        if not _perm_widget_op_allowed(current, hw, 'allowExport'):
            raise HTTPException(status_code=403, detail="Your role is not allowed to export this view")
        _require_host_leads_to(current, hw, table_id)
    return True


def _export_off(w):
    """Every view of the widget has Export switched off."""
    cfg = (w or {}).get("config") or {}
    env = cfg.get("envelope") or {}
    base = (env.get("shared") or {}).get("allowExport", cfg.get("allowExport"))
    views = [v for v in ((w or {}).get("views") or env.get("views") or []) if isinstance(v, dict)]
    return all((v.get("typeConfig") or {}).get("allowExport", base) is False for v in views) if views else base is False


def _require_export_on(current, widgets):
    """T2717: the plain Export switch, for everybody but the owner and a designer."""
    from .table_reach import unrestricted
    if not unrestricted(current) and any(_export_off(w) for w in widgets or [] if isinstance(w, dict)):
        raise HTTPException(status_code=403, detail="Export is switched off for this view")

def _require_export_context(current, body, table_id):
    """Which widget does this export speak for, and does that widget let this role
    export THIS table? One gate for the table export and the pivot export (T2455:
    the pivot had a copy that had drifted -- it never asked about a named
    placeholder with a row list).

    T838: the context must RESOLVE to a known shape; "no context" is refused, never
    read as "the whole table" -- the same rule the PDF renderer already follows
    ("no print state -> no rows", never rendered unfiltered).
    T882: `draft` travels with the request so the context resolves in the SAME
    namespace the caller is looking at (a designer in Designer/View-As reads the
    draft page config). Gated server-side by interface_namespace -- an end user
    sending draft:true still resolves against live."""
    tid = int(table_id)
    page_id, widget_id = body.get("pageId"), body.get("widgetId")
    kind, _w = _perm_resolve_op_context(current, page_id, widget_id,
                                        scoped=isinstance(body.get("scopeRowIds"), list),
                                        draft=bool(body.get("draft")),
                                        record_table_id=body.get("recordTableId"))   # T2411 p.2: a record-card grid resolves to ITS widget
    if kind is None:
        raise HTTPException(
            status_code=403,
            detail="This export has no widget context \u2014 open the view and export from it")
    if kind == 'widget':
        if not _perm_widget_op_allowed(current, _w, 'allowExport'):
            raise HTTPException(status_code=403, detail="Your role is not allowed to export this view")
        _require_export_on(current, [_w])
        _require_export_table(current, _w, tid)   # T2444: the export switch of THIS table's widget, not a borrowed one
    elif kind == 'record':
        # T2411 p.2: 'record' was never asked. T2455 (R2-11): and when it was, a
        # section header id passed as "never narrowed", and nothing tied the card
        # widget to the table exported or asked whether the role can open that card.
        if not _perm_record_op_allowed(current, _w, 'allowExport'):
            raise HTTPException(status_code=403, detail="Your role is not allowed to export this view")
        _require_export_on(current, _w)
        _require_record_export_table(current, _w, tid, body.get("recordTableId"), widget_id)
    elif kind == 'scoped' and not widget_id:
        # T2411 p.2: scopeRowIds with no widget named reads no allowExport switch at
        # all -- omitting two body keys skipped the gate. Fail closed: only a caller
        # no widget switch binds (owner, designer, API token) may export without one.
        from .bulk_guard import create_open_without_widget as _open_without_widget
        if not _open_without_widget(current):
            raise HTTPException(status_code=403, detail="Exporting needs the view it is done from")
    elif kind == 'scoped' and _host_export_gate(current, body, page_id, tid):
        pass      # T2448 p2: the panel named the widget it was opened from and THAT widget's switch decided
    elif kind == 'scoped':
        # T2411 p.2 (made-up widget id): a NAMED widget that resolves nowhere is not a context.
        # A record-card grid sends recordTableId and resolves to its own widget ('record'
        # above); a drill list sends hostWidgetId (T2448). What still lands here is a
        # hand-made id -- or a tab opened before 2026-12-17, which is why T2411 let the
        # shape through and counted it in the log.
        # T2455 (R2-11): that allowance was the hole -- '__linked__' plus any row list
        # exported with no Export switch read at all. It is OFF by default now (the log on
        # production had no hit); EXPORT_LEGACY_SCOPED=1 in .env turns it back on.
        from .bulk_guard import create_open_without_widget as _open_without_widget
        if not _open_without_widget(current):
            legacy = os.environ.get("EXPORT_LEGACY_SCOPED", "0") == "1"
            if body.get("recordTableId") not in (None, "") or not legacy:
                raise HTTPException(status_code=403, detail="Exporting needs the view it is done from")
            logging.getLogger('uvicorn.error').warning(
                "export legacy scoped: widgetId=%s page=%s table=%s (old tab, no recordTableId)", widget_id, page_id, tid)


def _require_record_export_table(current, widgets, table_id, record_table_id, widget_id):
    """T2455 (R2-11): the record-card twin of require_export_table. The card's
    table is the client's word (recordTableId), so the card has to be one this
    role can open, and the widget named has to SHOW the table being exported."""
    from .table_reach import unrestricted
    from .widget_context import reads_table, record_widget_open
    if unrestricted(current):
        return
    for w in widgets or []:
        if not record_widget_open(current, record_table_id, widget_id, w):
            raise HTTPException(status_code=403, detail="Your role is not allowed to access this widget")
        if not reads_table(w, table_id):
            raise HTTPException(status_code=403, detail="This widget does not show the table you are exporting")


# ── matrix build (flat or grouped) ───────────────────────────────────────────
def _build_export(table_id, body, current, locale=None):
    """-> (headers, export_rows, col_models, grouped:bool).
    export_rows = [{'kind':'data'|'group'|'subtotal'|'grandtotal', 'cells':[...]}]."""
    tid = int(table_id)
    require_table_in_tenant(tid, current["tenant_id"])
    page_id   = body.get("pageId")
    widget_id = body.get("widgetId")
    if not _perm_is_widget_accessible(current, page_id, widget_id):
        raise HTTPException(status_code=403, detail="Your role is not allowed to access this widget")

    # T838: the widget gate above is opt-in -- it allows whenever the caller does
    # not name a widget, and the name comes from the caller. On a READ that is a
    # tolerable default (field-level roleAccess still strips blocked columns); on
    # an EXPORT it meant that omitting two body keys turned a filtered grid into a
    # full-table dump, because `filters` is passed through from the client
    # verbatim. So the export now demands that its context RESOLVE to one of three
    # known shapes, and refuses otherwise -- the same rule the PDF renderer
    # already follows ("no print state -> no rows", never rendered unfiltered).
    # T882: `draft` travels with the request so the context resolves in the SAME
    # namespace the caller is looking at (a designer in Designer/View-As reads the
    # draft page config). Gated server-side by interface_namespace -- an end user
    # sending draft:true still resolves against live.
    _require_export_context(current, body, tid)

    hidden = role_columns(current, tid, page_id, widget_id)[0]   # no header, group level or total either
    fmap = {fid: v for fid, v in _field_map(tid).items() if "field_%d" % fid not in hidden}

    # Output columns (ordered, on-screen labels); drop unknown/trashed fids.
    norm = []
    _cols_in = body.get("columns") or []
    _grp_in = body.get("groupBy") or []
    if not all(isinstance(p, list) and all(isinstance(c, dict) for c in p) for p in (_cols_in, _grp_in)):
        raise HTTPException(status_code=400, detail="columns and groupBy must be lists of objects")
    if len(_cols_in) > _MAX_EXPORT_COLUMNS or len(_grp_in) > _MAX_EXPORT_GROUPS:   # T2411 p.3 + part 25
        raise HTTPException(status_code=422, detail=f"An export has at most {_MAX_EXPORT_COLUMNS} columns and {_MAX_EXPORT_GROUPS} group levels")
    for c in _cols_in:
        fid = _fid_int(c.get("fieldId", ""))
        if fid is None or fid not in fmap:
            continue
        norm.append((fid, str(c.get("header") or fmap[fid][0]), fmap[fid][0], fmap[fid][1]))
    if not norm:
        raise HTTPException(status_code=400, detail="No valid columns to export")

    # Group-by levels (may reference fields NOT in the output columns -> still
    # fetched so we can read their value for grouping/headers).
    levels = []
    for g in _grp_in:
        fid = _fid_int(g.get("fieldId", ""))
        if fid is None or fid not in fmap:
            continue
        levels.append({"fid": fid, "title": fmap[fid][0], "model": fmap[fid][1], "desc": bool(g.get("desc"))})

    # Fetch: output columns + any group-only fields. Same data the grid shows
    # (all rows, same filters, role-stripped).
    fetch_fids = ([fid for fid, _h, _n, _m in norm] + [_fid_int_for_title(fmap, lv["title"]) for lv in levels]
                  + ([] if levels else tree_fetch_fids(body, fmap, _fid_int)))   # T2151: the parent may not be a column
    fetch_fids = [f for f in fetch_fids if f is not None]
    fields_param = ",".join("field_" + str(f) for f in dict.fromkeys(fetch_fids))
    filters = filter_text(body.get("filters"))
    # E1 S7a: when this table is EMBEDDED in a linked-records widget the grid only
    # shows the rows linked to the host record (scopeRowIds). Mirror that here so
    # the export covers exactly those rows -- not the whole table. Semantics match
    # useTableData: scope as a list restricts (empty / all-invalid -> zero rows,
    # NEVER the full table); scope absent (None) -> no restriction (export all
    # filtered rows, the standalone-table behaviour).
    _scope = body.get("scopeRowIds")
    _scoped = isinstance(_scope, list)
    _scope_ids = row_ids(_scope, MAX_SCOPE_ROWS, "scopeRowIds") if _scoped else []   # T2513: the footer's own cap
    _scope_set = set(_scope_ids)
    if _scoped and not _scope_ids:
        rows = []                                   # scoped to nothing -> empty export
    else:
        resp = get_table_data(
            table_id=str(tid), limit=0, fields=fields_param, filters=filters,
            row_ids=(",".join(str(i) for i in _scope_ids) if _scoped else ""),
            pageId=page_id, widgetId=widget_id, current=current,
        )
        rows = json.loads(resp.body).get("list", [])

    def _fam_fetch(base, want):   # T2274: ancestors a viewer layer dropped, under the base WHERE
        want = [w for w in want if not _scoped or int(w) in _scope_set]
        return json.loads(get_table_data(table_id=str(tid), limit=0, fields=fields_param, filters=base, row_ids=",".join(want),
                                         pageId=page_id, widgetId=widget_id, current=current).body).get("list", []) if want else []
    if len(rows) > _MAX_EXPORT_ROWS:   # T2411 p.3: say so instead of building a workbook that never fits
        raise HTTPException(status_code=413, detail=f"This export has more than {_MAX_EXPORT_ROWS} rows. Narrow the filter and export again.")
    rows, _fam_title, _server_path = (rows, None, set()) if levels else family_extend(body, rows, fmap, _fid_int, _row_id, _fam_fetch)
    headers    = [h for _f, h, _n, _m in norm]
    col_names  = [n for _f, _h, n, _m in norm]
    col_models = [m for _f, _h, _n, m in norm]
    data_matrix = [[_flatten_cell(r.get(n)) for n in col_names] for r in rows]
    ncol = len(headers)

    # Number-field display formatting (prefix/suffix/decimals/separator) mirroring
    # the grid. data_matrix stays raw (aggregation needs numbers); rendered cells
    # use disp_matrix. Plain integer columns are skipped (stay numeric in XLSX).
    # T1188: NO model gate here. It used to read `if m == "numberfield"`, the
    # second half of a double gate (model AND query) that shut formula / rollup /
    # lookup columns out of formatting entirely. _number_field_fmts returns
    # nothing for a field that has no number format, so the gate has nothing
    # left to protect against.
    number_fids = [fid for fid, _h, _n, _m in norm]
    nf_by_fid = _number_field_fmts(number_fids)
    num_fmt = {i: nf_by_fid[fid] for i, (fid, _h, _n, _m) in enumerate(norm) if fid in nf_by_fid}

    # T803: date columns render the way the GRID renders them (field date_format /
    # 12-24h / timezone), not as the raw ISO this layer hands over. Display-only and
    # OPT-IN via body["dateDisplay"] -- the two PDF writers ask for it, CSV and XLSX
    # must NOT get it: _write_xlsx recognises an ISO cell and writes a REAL date with
    # a number_format, and a pre-formatted string would demote that to text (no
    # sorting, no arithmetic). data_matrix stays ISO either way, so sort order, group
    # order and the earliest/latest aggregates are untouched. Group levels are
    # resolved too -- a table grouped BY a date otherwise prints ISO in its headers,
    # which is the same bug one row up.
    _tz = str(body.get("tz") or "")
    _dopts = _date_field_opts(
        [(fid, m) for fid, _h, _n, m in norm] + [(lv["fid"], lv["model"]) for lv in levels]
    ) if body.get("dateDisplay") else {}
    date_fmt = {i: _dopts[fid] for i, (fid, _h, _n, _m) in enumerate(norm) if fid in _dopts}

    def _disp_cell(i, j):
        v = data_matrix[i][j]
        if j in num_fmt and isinstance(v, (int, float)) and not isinstance(v, bool):
            return _fmt_num(v, num_fmt[j])
        if j in date_fmt and isinstance(v, str) and v:
            return _fmt_date(v, date_fmt[j], _tz)
        return v
    disp_matrix = [[_disp_cell(i, j) for j in range(ncol)] for i in range(len(data_matrix))]

    # Per-cell chip metadata (colours) so PDF/XLSX match the grid's coloured
    # pills. single-select colour is fetched here (get_table_data strips it);
    # multi-select carries colour inline; link/collaborator/created-by -> gray.
    sel_colors = {n: _select_option_colors(f) for f, _h, n, m in norm if m == "singleselectfield"}
    # T981: a formula field can carry a panel-side selectStyle overlay (field_meta)
    # that renders its TEXT result as a coloured chip. Read once per export and
    # keyed by column NAME like sel_colors above; _cell_chips consults it last, so
    # only cells that would otherwise print as plain text are affected.
    _fm_all = _field_meta_fields(tid, current.get("tenant_id")) or {}
    fml_styles = {}
    for _f, _h, _n, _m in norm:
        _st = (_fm_all.get("field_%d" % _f) or {}).get("selectStyle")
        if isinstance(_st, dict) and _st.get("options"):
            fml_styles[_n] = _st
    chip_matrix = [[_cell_chips(r.get(n), m, sel_colors.get(n), fml_styles.get(n))
                    for n, m in zip(col_names, col_models)] for r in rows]
    _blank_chips = [None] * ncol
    lead_mode = str(body.get("rowNumbers") or "none").lower()

    # Footer "Summarize" config -> {output col idx: aggType}. Explicit config drives
    # the flat-table summary row AND grouped subtotals; grouped exports additionally
    # default to SUM on numeric columns when the footer is unset.
    fid_to_col = {fid: i for i, (fid, _h, _n, _m) in enumerate(norm)}
    footer_agg = {}
    for a in (body.get("aggregations") or []):
        fid = _fid_int(a.get("fieldId", ""))
        at  = str(a.get("aggType", "")).lower()
        if fid in fid_to_col and at and at != "none":
            footer_agg[fid_to_col[fid]] = at

    # Visible order: client text-search (substring across rendered cells, mirrors
    # the grid's default global filter) then the on-screen row order.
    order = list(range(len(rows)))
    _search = str(body.get("search") or "").strip().lower()
    _is_hit = lambda i: i not in _server_path and (not _search or any(_search in _disp(c).lower() for c in disp_matrix[i]))  # noqa: E731  T2274
    order = order if (_fam_title or not _search) else [i for i in order if _is_hit(i)]
    # Sort: prefer the grid's ACTUAL rendered sequence (rowOrder = the exact
    # on-screen order, so the export matches the table byte-for-byte incl.
    # TanStack's alphanumeric / locale collation we don't otherwise replicate).
    # Rows beyond the grid's loaded window fall back to the re-implemented
    # type-aware sort and follow after the rendered ones.
    _sorted = _apply_sort(order, body.get("sort") or [], data_matrix, fid_to_col, col_models)
    _row_order = body.get("rowOrder") or []
    if _row_order:
        _rank = {str(rid): p for p, rid in enumerate(_row_order)}
        _big = len(_rank) + 1
        order = sorted(_sorted, key=lambda i: _rank.get(str(_row_id(rows[i])), _big))
    else:
        order = _sorted

    def _summary_cells(row_idxs, agg_map):
        cells = ["" for _ in range(ncol)]
        for ci, at in agg_map.items():
            raw = _aggregate([data_matrix[r][ci] for r in row_idxs], at)
            if at in _VALUE_AGGS and ci in num_fmt and isinstance(raw, (int, float)) and not isinstance(raw, bool):
                cells[ci] = _fmt_num(raw, num_fmt[ci])
            else:
                cells[ci] = raw
        return cells

    if not levels:
        # T2151: a hierarchy reorders and folds what prints; the footer below still
        # totals `order`, every row, because the screen's footer does not fold either.
        order, _path_ids = family_order(order, rows, _fam_title, _row_id, _is_hit) if _fam_title else (order, frozenset())   # T2274
        _hits = [i for i in order if str(_row_id(rows[i])) not in _path_ids]
        shown, tree_meta, tree_lead = tree_plan(body, rows, order, fmap, _fid_int, _row_id, _path_ids)
        export_rows = [{"kind": "data", "cells": disp_matrix[i], "chips": chip_matrix[i], "rowid": _row_id(rows[i]),
                        "tree": tree_meta.get(str(_row_id(rows[i])))} for i in shown]
        if footer_agg:                                  # footer on -> table-summary row
            scells = _summary_cells(_hits, footer_agg)
            if 0 not in footer_agg:
                scells[0] = "Total"
            export_rows.append({"kind": "grandtotal", "cells": scells, "chips": _blank_chips})
        headers, col_models = _apply_lead_column(headers, col_models, export_rows, tree_lead or lead_mode)
        return headers, export_rows, col_models, False

    # grouped path: footer config, else default SUM on numeric output columns.
    agg_by_idx = dict(footer_agg)
    if not agg_by_idx:
        for i, m in enumerate(col_models):
            if m in _NUMERIC_MODELS:
                agg_by_idx[i] = "sum"

    def _blank_row():
        return ["" for _ in range(ncol)]

    def _group_header(level, value_key, count, depth):
        cells = _blank_row()
        shown = value_key
        if shown != "" and level["fid"] in _dopts:
            shown = _fmt_date(shown, _dopts[level["fid"]], _tz)   # T803: header, not the sort key
        label = "%s: %s (%d)" % (level["title"], shown if shown != "" else "(empty)", count)
        cells[0] = ("    " * depth) + label
        return cells

    def _subtotal(row_idxs, depth, label):
        cells = _summary_cells(row_idxs, agg_by_idx)
        cells[0] = ("    " * depth) + label    # label wins col 0
        return cells

    export_rows = []

    def recurse(idxs, lv_list, depth):
        if not lv_list:
            for r in idxs:
                export_rows.append({"kind": "data", "cells": disp_matrix[r], "chips": chip_matrix[r], "rowid": _row_id(rows[r])})
            return
        level, rest = lv_list[0], lv_list[1:]
        groups, order = {}, []
        for r in idxs:
            k = _flatten_cell(rows[r].get(level["title"]))
            ks = "" if k == "" else str(k)
            if ks not in groups:
                groups[ks] = []
                order.append(ks)
            groups[ks].append(r)
        for ks in _grp_sorted(order, level["model"], level["desc"], locale):
            g = groups[ks]
            export_rows.append({"kind": "group", "cells": _group_header(level, ks, len(g), depth), "chips": _blank_chips})
            recurse(g, rest, depth + 1)
            if agg_by_idx:
                export_rows.append({"kind": "subtotal", "cells": _subtotal(g, depth, "Subtotal"), "chips": _blank_chips})

    recurse(order, levels, 0)
    if agg_by_idx and export_rows:
        export_rows.append({"kind": "grandtotal", "cells": _subtotal(order, 0, "Total"), "chips": _blank_chips})
    headers, col_models = _apply_lead_column(headers, col_models, export_rows, lead_mode)
    return headers, export_rows, col_models, True


def _fid_int_for_title(fmap, title):
    for fid, (name, _model) in fmap.items():
        if name == title:
            return fid
    return None


# ── format writers ───────────────────────────────────────────────────────────
_MAX_EXPORT_COLUMNS = 200
_MAX_EXPORT_ROWS = 100000
_EXPORT_SEM = threading.BoundedSemaphore(3)   # T2411 p.3: at most three workbooks in RAM at once
_MAX_EXPORT_GROUPS = 5
_FORMULA_LEAD = ("=", "@", "\t", "\r", "+", "-")
# "+48 000 100 200", "-5", "(12) 345-67": digits and phone punctuation only. Such a
# text can never be a formula that does anything (no function name, no `|`, no
# second operator), and a phone number must stay a phone number in the file.
_PLAIN_NUMBERISH = re.compile(r"[+-]?[\d\s().,/-]+")
_DIGIT = re.compile(r"\d")
# T2718: a spreadsheet whose list separator is ";" starts a new cell inside our value,
# so the same rule holds after ";", a tab or a line break. There only what reads as a
# formula counts ("- buy milk" on a second line stays as typed).
_INNER_FORMULA = re.compile(r"([;\t\r\n][ ]*)(?=[=@]|[+-](?:[^;\t\r\n|(]|(?<![\w.])\()*(?:\||(?<=[\w.])\())")


def _csv_safe(v):
    """T2411 p.1: a TEXT cell that Excel/LibreOffice would run as a formula gets a
    leading apostrophe. Real numbers (int/float) never pass through here as text,
    and a numberish string (-5, +48 ...) is left alone."""
    if not isinstance(v, str):
        return v
    v = _INNER_FORMULA.sub(lambda m: m.group(1) + "'", v)
    if v[:1] in _FORMULA_LEAD:
        if v[:1] in ("+", "-") and _PLAIN_NUMBERISH.fullmatch(v) and _DIGIT.search(v):
            return v
        return "'" + v
    return v


def _write_csv(headers, export_rows) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([_csv_safe(h) if isinstance(h, str) else h for h in headers])
    for er in export_rows:
        w.writerow([_csv_safe(v) if isinstance(v, str) else _disp(v) for v in er["cells"]])
    return buf.getvalue().encode("utf-8-sig")   # BOM -> Excel reads non-ASCII


# ── endpoint ─────────────────────────────────────────────────────────────────
@router.post("/api/export/table", dependencies=[turn(EXPORT)])
def export_table(request: Request, body: dict = Body(...), current=Depends(get_current_user)):
    """Export the current table view. Body: {tableId, format:'csv'|'xlsx',
    columns:[{fieldId, header, width?}], filters, groupBy?:[{fieldId,desc}],
    aggregations?:[{fieldId,aggType}], search?, sort?:[{fieldId,desc}],
    rowOrder?:[id...], scopeRowIds?:[id...], pageId?, widgetId?, draft?, title?,
    filename?, names?}.
    scopeRowIds (optional) restricts the export to a set of row ids -- used when
    the grid is embedded in a linked-records widget so the file matches what the
    record shows, not the whole table.

    T839: PDF left this endpoint. It used to be a third format here, written with
    ReportLab, while the page / section / record exports painted the same table
    with Chromium -- two renderers for one artefact, so every display feature
    (T774 column widths, T288 colour rules, T799 attachment mode, T803 dates) had
    to be built twice and could drift. A table now prints through
    POST /api/pdf/widget like every other scope, and this endpoint keeps the two
    formats ReportLab was never involved in."""
    fmt = str(body.get("format", "csv")).lower()
    if fmt not in _FORMATS:
        raise HTTPException(status_code=400, detail="format must be csv | xlsx")
    table_id = body.get("tableId")
    if table_id is None:
        raise HTTPException(status_code=400, detail="tableId is required")

    # T1101: group headers are ordered server-side, so a grouped export has to
    # use the same alphabet as the grid it was taken from -- the reader's.
    _loc = locale_from_headers(request.headers.get("x-collation-locale"),
                               request.headers.get("accept-language"))
    if not _EXPORT_SEM.acquire(blocking=False):
        raise HTTPException(status_code=503, detail="Other exports are running. Try again in a moment.")
    try:
        return _export_table_run(fmt, table_id, body, current, _loc)
    finally:
        _EXPORT_SEM.release()


def _export_table_run(fmt, table_id, body, current, _loc):
    headers, export_rows, col_models, _grouped = _build_export(table_id, body, current, _loc)

    # T839: the designer's file-name template resolves HERE, with the same engine
    # and the same hole-collapsing rules the PDF routes use -- one vocabulary for
    # every export, so "Zamowienia_{today:YYYY-MM}" means the same thing whether
    # it lands on a spreadsheet or on paper. Only the tokens that can RESOLVE for
    # a table export are fed: {today} / {now} / {view} / {section} / {widget}.
    # {record} and {field_*} are deliberately absent -- an export is N rows, so
    # there is no "the" record to read them off, and a token with no value would
    # silently vanish together with its separator.
    _names = body.get("names") if isinstance(body.get("names"), dict) else {}
    _names = {k: str(v) for k, v in _names.items()
              if k in ("section", "view", "widget") and isinstance(v, (str, int, float))}
    title = _resolve_name_template(body.get("title"), names=_names) or \
        (body.get("title") if not _has_tokens(body.get("title")) else "") or \
        _table_name(int(table_id))
    _fname_tpl = _resolve_name_template(body.get("filename"), names=_names) or \
        (body.get("filename") if not _has_tokens(body.get("filename")) else "")
    fname_base = _fname_tpl or (title + "_" + _dt.date.today().isoformat())

    if fmt == "csv":
        content = _write_csv(headers, export_rows)
        media = "text/csv; charset=utf-8"
        fn = _safe_filename(fname_base, "csv")
    else:
        content = _write_xlsx(headers, export_rows, col_models, title)
        media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        fn = _safe_filename(fname_base, "xlsx")

    from urllib.parse import quote
    ascii_fn = (fn.encode("ascii", "ignore").decode().strip()) or ("export." + fmt)
    cd = "attachment; filename=\"%s\"; filename*=UTF-8''%s" % (ascii_fn, quote(fn))
    return Response(
        content=content,
        media_type=media,
        headers={"Content-Disposition": cd},
    )
