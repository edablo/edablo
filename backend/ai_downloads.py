# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/ai_downloads.py -- T2580: the data assistant offers a FILE: the PDF of a record (to
# print or save) or the rows of a table as XLSX, CSV or PDF. Nothing in the data changes. The
# file is made when the PERSON presses the button, never before.
#
# The button carries only WHAT was asked for (`ref`: table, record or question, format). The
# press sends that back and `make` works everything out again as the person pressing: the
# table, the fields, the filter, and the page that lets them export. So a changed `ref` gets
# only what the same person could have asked the assistant for.
#
# RIGHTS. Rows: read with the assistant's own marker (widget_scope.ask_current), so the file
# holds the rows the assistant may name and no others. Export: a table view in the person's
# menu that has the Export switch (or its PDF switch) on for them, through the export route's
# own gates; an owner may also export from Raw Data. Record PDF: a layout of the LIVE card
# whose PDF button is on for them. The files come from the panel's own routes.
import hashlib
import json
from contextlib import contextmanager

from fastapi import HTTPException

from . import ai_data_tools as dt
from . import ai_file_ops
from .ai_tool_base import ToolError
from .observability.swallow import swallow

TOOL_NAME = "edablo_download"
FORMATS = ("xlsx", "csv", "pdf")
RAW = ("__raw", "__raw")
MAX_COLUMNS = 200        # router_export._MAX_EXPORT_COLUMNS
MAX_REF_CHARS = 20_000
_KEYS = ("table", "id", "layout", "format", "query", "filters", "fields", "sort")

TOOL = {
    "name": TOOL_NAME,
    "description": (
        "A file for the person to download. With `id`: the PDF of ONE record as its card prints it (the person can print "
        "or save it). Without `id`: the records of a table as xlsx, csv or pdf -- the same query/filters/sort as "
        "edablo_search, ALL records found (no limit of rows), `fields` = the columns in this order (none = all fields). "
        "The result is a button in the chat under your answer; the PERSON presses it and the file is made then. You never "
        "make, send or open the file, and never say that it was downloaded. Search first when you are not sure that the "
        "filter finds the right records: the answer here says how many the file will hold."),
    "input_schema": {
        "type": "object",
        "properties": {
            "table": {"type": "string", "description": "Table id or name."},
            "id": {"type": "integer", "description": "Record id, for the PDF of one record."},
            "layout": {"type": "string", "description": "Name of the card layout to print, when a record has several."},
            "format": {"type": "string", "enum": list(FORMATS), "description": "File of a table. A record is always pdf."},
            "query": {"type": "string", "description": "As in edablo_search."},
            "filters": {"type": "array", "items": {"type": "object"}, "description": "As in edablo_search."},
            "fields": {"type": "array", "items": {"type": "string"}, "description": "Names of the columns, in order."},
            "sort": {"type": "string", "description": "As in edablo_search, e.g. '-Date, Name'."}},
        "required": ["table"], "additionalProperties": False},
}


# ---------------------------------------------------------------- the PDF switch of a place
def _pdf_settings(cfg, legacy=()):
    """{orientation, colors, header, filename} when the PDF button is switched ON here, with
    its role gate in `perms`; None when it is off (utils/pdfConfig.js: off unless switched on)."""
    cfg = cfg if isinstance(cfg, dict) else {}
    pdf = cfg.get("pdf") if isinstance(cfg.get("pdf"), dict) else {}
    on = pdf.get("enabled")
    for key in legacy:
        if on is None:
            on = cfg.get(key)
    if on is None or on is False:
        return None
    return {"orientation": pdf.get("orientation") or cfg.get("pdfOrientation") or "auto",
            "colors": pdf.get("colors", cfg.get("pdfColors")) is not False,
            "header": pdf.get("header") is not False,
            "filename": pdf.get("filename") or cfg.get("pdfFilename") or None, "perms": pdf}


def _allowed(current, settings):
    from .permissions_common import can_access_widget, gate_roles
    return settings is not None and can_access_widget(gate_roles(current), settings["perms"])


# ---------------------------------------------------------------- one record
def _record_layouts(current, tid):
    """[(layout, pdf settings)] of the live card's layouts this person may print, default first."""
    from .ai_buttons import _layouts
    from .recordlayout_perms import strip_record_layouts_for_role
    cfg = strip_record_layouts_for_role({"layouts": _layouts(current["tenant_id"], tid)}, current)
    out = []
    for lay in cfg.get("layouts") or []:
        if not isinstance(lay, dict) or not lay.get("layoutId"):
            continue
        pdf = _pdf_settings(lay.get("toolbarConfig"), ("showPdf", "showPrint"))
        if _allowed(current, pdf):
            out.append((lay, pdf))
    return sorted(out, key=lambda x: not x[0].get("default"))


def _record_plan(current, ref, tid, title):
    if ref["format"] not in (None, "pdf"):
        raise ToolError("one record comes as PDF only; for xlsx or csv leave out id and filter the table")
    reasons = []
    rec = ai_file_ops._record(current, {"table": tid, "id": ref["id"]}, "record", reasons)
    if rec is None:
        raise ToolError("; ".join(reasons))
    have = _record_layouts(current, tid)
    if not have:
        raise ToolError("the card of %s has no PDF button for this person (a designer switches it on in the record "
                        "layout). Offer the table as xlsx instead, if that helps." % title)
    names = [str(lay.get("name") or "").strip() for lay, _p in have]
    want = str(ref["layout"] or "").strip().casefold()
    hit = next((i for i, n in enumerate(names) if n.casefold() == want), None) if want else 0
    if hit is None:
        raise ToolError("no layout called '%s'. Layouts with a PDF: %s" % (ref["layout"], ", ".join(filter(None, names))))
    lay, pdf = have[hit]
    head = {"table": title, "record": rec[5], "link": dt.record_link(current, tid, rec[4]), "format": "pdf"}
    if len(have) > 1:
        head["layout"] = names[hit]
    body = {"tableId": tid, "rowId": rec[4], "layoutId": lay["layoutId"], "orientation": pdf["orientation"],
            "colors": pdf["colors"], "includeHeader": pdf["header"], "filename": pdf["filename"], "widgetStates": {}}
    return head, ("record", body), [n for n in names if n and n != names[hit]]


# ---------------------------------------------------------------- the rows of a table
def _table_views(w):
    """(settings, view id) of every TABLE view of a widget: the only view with an Export button."""
    from .pdf_scope import widget_views
    from .pdf_common import widget_config
    views = widget_views(w)
    if views:
        return [(v.get("typeConfig") if isinstance(v.get("typeConfig"), dict) else {}, v.get("viewId"))
                for v in views if str(v.get("type") or "table").lower() == "table"]
    return [(widget_config(w), None)] if str(w.get("type") or "").lower() == "table" else []


def _offer(current, w, tid, fmt):
    """The settings of a table view of `w` that gives this person the button for `fmt`, or None."""
    from .pdf_common import widget_prints
    from .permissions import _widget_table_id, widget_op_allowed
    if str(_widget_table_id(w)) != str(tid):
        return None
    for cfg, view_id in _table_views(w):
        pdf = _pdf_settings(cfg) if fmt == "pdf" else None
        shown = (widget_prints(w) and _allowed(current, pdf)) if fmt == "pdf" else cfg.get("allowExport") is not False
        if shown and widget_op_allowed(current, w, "allowExport", None, view_id):
            return dict(pdf or {}, viewId=view_id)
    return None


def _place(current, tid, title, fmt):
    """((pageId, widgetId), settings) of the view the file is made from."""
    from .ai_data_write import widget_context
    from .router_export import _require_export_context
    from .table_reach import unrestricted
    found = {}

    def offers(w):
        got = _offer(current, w, tid, fmt)
        if got:
            found[str(w.get("id") or w.get("widgetId") or w.get("i"))] = got
        return got is not None
    place = widget_context(current, tid, [("allowExport", None)], offers)
    if place:
        return place, found[place[1]]
    if fmt != "pdf" and unrestricted(current):
        try:
            _require_export_context(current, {"pageId": RAW[0], "widgetId": RAW[1]}, tid)
            return RAW, {}
        except HTTPException as e:
            if e.status_code >= 500:
                raise
    if fmt == "pdf":
        raise ToolError("no list of %s in this person's menu has its PDF button switched on. Offer xlsx or csv." % title)
    raise ToolError("no page in this person's menu lets them export %s (a designer switches Export on in the list's "
                    "settings)" % title)


def _columns(current, tid, fs, ref, place, fmt):
    from .permissions import hidden_cols_for_request
    hidden = hidden_cols_for_request(current, *place) if place != RAW else set()
    if ref["fields"]:
        shown = [dt._field(fs, x) for x in ref["fields"]]
        gone = [f["title"] for f in shown if f["id"] in hidden]
        if gone:
            raise ToolError("where this person may export, these fields are not shown to them: %s" % ", ".join(gone))
    elif fmt == "pdf":
        shown = dt.summary_fields(fs)
    else:
        twins = dt._html_twins(fs)
        shown = [f for f in fs if f.get("title") not in twins and not dt._technical(f)]
    shown = list({f["id"]: f for f in shown if f["id"] not in hidden}.values())
    if not shown:
        raise ToolError("there is no field to put into the file")
    if len(shown) > MAX_COLUMNS:
        raise ToolError("a file has at most %d columns: name the ones that matter in fields" % MAX_COLUMNS)
    return [{"fieldId": f["id"], "header": f["title"]} for f in shown]


def _table_plan(current, ref, tid, title):
    fmt = ref["format"] or "xlsx"
    if ref["layout"]:
        raise ToolError("layout is for the PDF of one record (with id)")
    fs = dt._fields(current, tid)
    found = dt.search(current, tid, ref["query"] or "", ref["filters"], [dt._primary(fs)["title"]] if dt._primary(fs) else None,
                      1, 0, ref["sort"] or "")
    if not found["total"]:
        raise ToolError("no record of %s matches, so there is nothing to put into a file" % title)
    place, settings = _place(current, tid, title, fmt)
    conds = [dt.compile_condition(fs, c) for c in ref["filters"] or []]
    if str(ref["query"] or "").strip():
        conds.extend(dt._query_conditions(fs, str(ref["query"]).strip()))
    order, _by = dt._sort_order(fs, ref["sort"])
    view = {"tableId": tid, "columns": _columns(current, tid, fs, ref, place, fmt),
            "filters": json.dumps({"logicalOperator": "and", "conditions": conds}) if conds else "",
            "sort": [{"fieldId": k.lstrip("-"), "desc": k.startswith("-")} for k in order.split(",") if k and k.lstrip("-") != "id"]}
    head = {"table": title, "format": fmt, "count": found["total"], "columns": len(view["columns"])}
    if fmt == "pdf":
        state = dict(view, kind="view", viewType="table", viewId=settings["viewId"])
        return head, ("widget", {"pageId": place[0], "widgetId": place[1], "orientation": settings["orientation"],
                                 "colors": settings["colors"], "filename": settings["filename"], "title": title,
                                 "widgetStates": {place[1]: state}}), []
    return head, ("table", dict(view, format=fmt, pageId=place[0], widgetId=place[1])), []


# ---------------------------------------------------------------- one question, both ways
def _bad(what):
    return HTTPException(422, "This download is not readable: %s" % what)


def clean(raw):
    """The `ref` from the model, the conversation or the browser, in one shape. 422 when it is none."""
    if not isinstance(raw, dict) or set(raw) - set(_KEYS):
        raise _bad("unknown keys")
    if len(json.dumps(raw, default=str)) > MAX_REF_CHARS:
        raise _bad("too long")
    ref = {k: raw.get(k) for k in _KEYS}
    if isinstance(ref["table"], bool) or not isinstance(ref["table"], (str, int)) or not str(ref["table"]).strip():
        raise _bad("table")
    if ref["id"] is not None and (isinstance(ref["id"], bool) or not str(ref["id"]).isdigit()):
        raise _bad("id")
    ref["id"] = int(ref["id"]) if ref["id"] is not None else None
    for k in ("layout", "format", "query", "sort"):
        if ref[k] is not None and not isinstance(ref[k], str):
            raise _bad(k)
    if ref["format"] is not None and ref["format"] not in FORMATS:
        raise _bad("format")
    for k, kind in (("filters", dict), ("fields", str)):
        v = ref[k]
        if v is not None and not (isinstance(v, list) and all(isinstance(x, kind) for x in v)):
            raise _bad(k)
    return ref


def plan(current, raw):
    """(what the chat shows, (route, its body), other layouts). A ToolError says why not."""
    ref = clean(raw)
    tid, title = dt._table(current, ref["table"])
    dt._widget_gate(current, tid, title)
    head, job, others = (_record_plan if ref["id"] is not None else _table_plan)(current, ref, tid, title)
    kept = {k: v for k, v in dict(ref, table=tid).items() if v not in (None, "", [])}
    return dict(head, ref=kept), job, others


def read(current, args):
    """edablo_download."""
    try:
        head, _job, others = plan(current, {k: v for k, v in (args or {}).items() if v is not None})
    except HTTPException as e:
        if e.status_code >= 500:
            raise
        raise ToolError(e.detail if isinstance(e.detail, str) else "this file cannot be made here")
    out = dict(head, next="The button is now in the chat under your answer. Say what the file holds and that the person "
                          "presses the button. The file is NOT made yet.")
    if others:
        out["other_layouts"] = others
    return out


def events(result):
    """What the chat gets of an answer that offers a file."""
    if not isinstance(result, dict) or not isinstance(result.get("ref"), dict):
        return []
    shown = {k: result[k] for k in ("table", "record", "link", "format", "layout", "count", "columns", "ref") if k in result}
    key = json.dumps(result["ref"], sort_keys=True, ensure_ascii=False)
    return [dict(shown, id=hashlib.sha256(key.encode()).hexdigest()[:16])]


def again(current, refs, seen):
    """The files of a stored answer this person can still get; `seen` = one cache per request."""
    out = []
    for ref in refs or []:
        key = json.dumps(ref, sort_keys=True, default=str)
        if key not in seen:
            try:
                seen[key] = events(plan(current, ref)[0])
            except ToolError:
                seen[key] = []   # deny-ok: gone or no longer theirs, so no button
            except HTTPException:
                swallow("ai_downloads.again")
                seen[key] = []   # deny-ok: the conversation still opens
        out.extend(seen[key])
    return out


def make(request, current, raw):
    """The file itself, from the panel's own route."""
    from . import router_export, router_pdf
    from .widget_scope import ask_current
    try:
        _head, (route, body), _o = plan(current, raw)
    except ToolError as e:
        raise HTTPException(409, "This file cannot be made any more: %s" % e)
    if route == "table":
        return router_export.export_table(request, body, ask_current(current))
    with contextmanager(router_pdf._pdf_slot)(current):
        if route == "record":
            return router_pdf.pdf_record(request, body, current)
        return router_pdf.pdf_widget(request, body, ask_current(current))
