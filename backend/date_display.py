# SPDX-License-Identifier: AGPL-3.0-or-later
"""
Date display options + formatter -- ONE source for "how does this date field
render", shared by the schema endpoint (which hands the options to the grid) and
by the PDF writers (which have no browser to do it for them).

Baserow keeps those options in FOUR places, and that is the whole reason this
module exists:
    datefield          -> database_datefield
    createdonfield     -> database_createdonfield
    lastmodifiedfield  -> database_lastmodifiedfield
    formula / rollup / lookup with a DATE result -> database_formulafield
The list has already drifted once: T183 fixed exactly this symptom (raw ISO on
screen) for date-result formulas, because a lookup that walked only the three
native tables never reached them. Anyone adding a fifth home for date options
edits _OPT_TABLES here and every consumer follows.

format_value() is the Python mirror of columnHelpers.fmtDateTimeCell(): same
inputs (date_format EU/US/ISO, date_include_time, date_time_format 12/24,
date_force_timezone, date_show_tzinfo), same output string. The screen converts
into the BROWSER's zone; the server has none, so the caller passes the zone the
client reported and a field-level date_force_timezone still wins over it --
exactly the precedence fmtDateTimeCell applies.
"""
import datetime as _dt

from .pg import pg_connect

# field model -> table holding the five display columns. THE canonical map.
_OPT_TABLES = {
    "datefield":         "database_datefield",
    "createdonfield":    "database_createdonfield",
    "lastmodifiedfield": "database_lastmodifiedfield",
}
OPT_TABLES = _OPT_TABLES          # re-export: router_baserow_schema reads it

# formula / rollup / lookup carry the same five columns on database_formulafield,
# but only when the RESULT is a date. array_formula_type wins over formula_type
# for a lookup -- mirrors router_baserow_schema's `effective`.
_FORMULA_MODELS = ("formulafield", "rollupfield", "lookupfield")

# CreatedOn / LastModified always print their time, even when date_include_time
# is off: the grid gives them uidt CreatedTime / LastModifiedTime and FieldDisplay
# calls fmtDateTimeCell(..., true) unconditionally for those two. Mirroring the
# SCREEN is the requirement here, not mirroring Baserow's own default.
_ALWAYS_TIME_MODELS = ("createdonfield", "lastmodifiedfield")

_COLS = ("date_format, date_include_time, date_time_format, "
         "date_show_tzinfo, date_force_timezone")


def _opts(row, force_time=False):
    return {
        "date_format":         row[0] or "",
        "date_include_time":   bool(row[1]) or force_time,
        "date_time_format":    row[2] or "",
        "date_show_tzinfo":    bool(row[3]),
        "date_force_timezone": row[4] or "",
    }


def field_opts(fid_models):
    """[(fid, model)] -> {fid: opts}. Fields that are not dates -- and formulas
    whose result is not a date -- are simply ABSENT, so `fid in opts` doubles as
    the "is this column a date" test. One query per storage table, never one per
    field."""
    by_table, formula_fids, force = {}, [], set()
    for fid, model in (fid_models or []):
        if fid is None:
            continue
        tbl = _OPT_TABLES.get(model)
        if tbl:
            by_table.setdefault(tbl, []).append(fid)
            if model in _ALWAYS_TIME_MODELS:
                force.add(fid)
        elif model in _FORMULA_MODELS:
            formula_fids.append(fid)
    if not by_table and not formula_fids:
        return {}
    out = {}
    conn = pg_connect()
    try:
        cur = conn.cursor()
        for tbl, fids in by_table.items():
            # tbl comes from the literal map above, never from a request.
            cur.execute("SELECT field_ptr_id, " + _COLS + " FROM " + tbl +
                        " WHERE field_ptr_id = ANY(%s)", (fids,))
            for row in cur.fetchall():
                out[row[0]] = _opts(row[1:], row[0] in force)
        if formula_fids:
            cur.execute("SELECT field_ptr_id, formula_type, array_formula_type, " + _COLS +
                        " FROM database_formulafield WHERE field_ptr_id = ANY(%s)",
                        (formula_fids,))
            for row in cur.fetchall():
                if ((row[2] or "") or (row[1] or "")) != "date":
                    continue
                out[row[0]] = _opts(row[3:])
    finally:
        conn.close()
    return out


def _apply_date_format(ymd, fmt):
    """YYYY-MM-DD -> the field's date_format. Mirrors columnHelpers.applyDateFormat
    through _BR_DATE_FMT (EU = dmy_slash, US = mdy_slash, ISO = iso); an unset
    format keeps YYYY-MM-DD, which is what the grid shows in that case too."""
    if not ymd or len(ymd) < 10:
        return ymd
    y, mo, d = ymd[0:4], ymd[5:7], ymd[8:10]
    f = (fmt or "").upper()
    if f == "EU":
        return d + "/" + mo + "/" + y
    if f == "US":
        return mo + "/" + d + "/" + y
    return y + "-" + mo + "-" + d


def _zone(name):
    if not name:
        return None
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(str(name))
    except Exception:
        return None                 # unknown zone -> caller falls back to UTC


def format_value(value, opts, tz=None):
    """One date cell, rendered the way the grid renders it. `tz` = the IANA zone
    the CLIENT reported; date_force_timezone on the field wins over it. Anything
    unparseable falls back to the raw string and never raises -- a whole document
    must not fail over one odd cell."""
    if value is None or value == "":
        return ""
    s = str(value)
    if not opts:
        return s
    if not opts.get("date_include_time"):
        return _apply_date_format(s[:10], opts.get("date_format"))
    try:
        d = _dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return s[:16].replace("T", " ")
    if d.tzinfo is None:
        d = d.replace(tzinfo=_dt.timezone.utc)      # Baserow stores UTC
    d = d.astimezone(_zone(opts.get("date_force_timezone")) or _zone(tz) or _dt.timezone.utc)
    date_str = _apply_date_format(d.strftime("%Y-%m-%d"), opts.get("date_format"))
    time_str = d.strftime("%I:%M %p") if str(opts.get("date_time_format") or "") == "12" \
        else d.strftime("%H:%M")
    if opts.get("date_show_tzinfo"):
        label = d.strftime("%Z")
        if label:
            return date_str + " " + time_str + " " + label
    return date_str + " " + time_str
