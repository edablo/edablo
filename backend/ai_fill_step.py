# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/ai_fill_step.py -- T2580: the data assistant runs the AI fill a designer set up
# (router_ai_fill, the panel's own function) for one record and puts the RESULT on an
# ordinary change card. No new kind of write: the action "ai_fill" becomes an "update" with
# the values the fill gave, so every check, Apply and Undo are those of row.update.
#
# WHAT MAY BE FILLED is what the panel offers this person, never what the model asks for:
#   1. fields with AI fill switched on in the field settings (field_meta.ai_fill);
#   2. fields mapped in the AI Extract of a widget in this person's menu.
# The source, the prompts and the model tier come from that setup, for an owner too. A field
# they may not write, or one that is computed from a field they may not see, is not offered.
# The fill writes nothing by itself; its cost is counted under "fill-fields" as always.
from fastapi import HTTPException

from . import ai_data_tools as dt
from . import ai_file_ops, ai_file_read

ACTION = "ai_fill"
MAX_FILLS = 3    # records per proposal: each one is at least one paid run
MAX_RUNS = 3     # sources per record: a run reads one source


def _enabled(current, tid):
    """{(kind, source field): [field ids]} of the fields with AI fill switched on."""
    from . import ai_fill_guard as guard
    from .permissions import _field_meta_fields
    tenant, out = current["tenant_id"], {}
    unread = guard.unreadable_cols(current, tid)
    for k, e in (_field_meta_fields(tid, tenant) or {}).items():
        af = e.get("ai_fill") if isinstance(e, dict) else None
        if not isinstance(af, dict) or af.get("enabled") is not True:
            continue
        src = af.get("source") if isinstance(af.get("source"), dict) else {}
        kind = str(src.get("kind") or "").strip().lower()
        fid = str(src.get("field_id") or "").strip() if kind == "attachment" else ""
        if guard.group_reads(tenant, tid, {"targets": [k], "kind": kind, "src_fid": fid}) & unread:
            continue
        out.setdefault((kind, fid), []).append(k)
    return out


def _extracts(current, tid):
    """[(pageId, widgetId, [field ids])] of the AI Extract setups in this person's menu."""
    from . import ai_fill_guard as guard
    unread, out = guard.unreadable_cols(current, tid), []
    for pid, widgets in dt.menu_pages_for_table(current, tid):
        for w in widgets:
            wid = w.get("id") or w.get("widgetId") or w.get("i")
            for ax in guard._extract_configs(w) if wid else []:
                ids = [str(m["fieldId"]) for m in ax.get("mapping") or []
                       if isinstance(m, dict) and m.get("fieldId") and str(m.get("label") or "").strip()]
                if ids and not guard.source_cols("attachment", ax.get("sourceFieldId"), "", ax.get("contextFieldIds")) & unread:
                    out.append((pid, str(wid), ids))
    return out


def _runs(current, tid, fields, wanted, where, reasons):
    """[(field ids, place or None)] -- one entry per run -- or None with the reasons."""
    from . import ai_fill_guard as guard
    shown = {str(f["id"]): f["title"] for f in fields}
    may = set(shown) - guard.unwritable_cols(current, tid)
    groups = [([k for k in ids if k in may], None) for ids in _enabled(current, tid).values()]
    have = {k for ids, _p in groups for k in ids}
    for pid, wid, ids in _extracts(current, tid):
        more = [k for k in ids if k in may and k not in have]
        have |= set(more)
        groups.append((more, (pid, wid)))
    if wanted is not None:
        ask, ok = set(), True
        for name in wanted if isinstance(wanted, list) else [wanted]:
            try:
                k = str(dt._field(fields, name)["id"])
            except dt.ToolError:
                k = None
            if k not in have:
                reasons.append("%s: AI fill is not set up for field '%s', or your role may not use it. Set up here: %s"
                               % (where, str(name)[:80], ", ".join(shown[x] for x in shown if x in have) or "no field"))
                ok = False
            ask.add(k)
        if not ok:
            return None
        groups = [([k for k in ids if k in ask], place) for ids, place in groups]
    groups = [g for g in groups if g[0]]
    if not groups:
        reasons.append("%s: no field of this table has AI fill or AI Extract set up that this person may use. "
                       "To take values from a file, read it with %s and use 'update'" % (where, ai_file_read.TOOL_NAME))
    elif len(groups) > MAX_RUNS:
        reasons.append("%s: these fields are filled from %d different sources, more than %d -- name fewer in fields: %s"
                       % (where, len(groups), MAX_RUNS, "; ".join(", ".join(shown[k] for k in ids) for ids, _p in groups)))
    else:
        return groups
    return None


def _run(current, tid, rid, ids, place):
    """One run of the panel's fill, through the route's own gates."""
    from . import ai_fill_guard as guard
    from . import router_ai_fill as eng
    from .row_access import require_fill_access
    req = eng.FillFieldsReq(tableId=tid, rowId=rid, fieldIds=ids)
    if place:
        guard.rate_limit(current)
        req = guard._rebuild_from_widget(current, req.model_copy(update={"pageId": place[0], "widgetId": place[1]}))
    else:
        req = guard.authorize_fill(current, req)
    require_fill_access(current, req, eng._FILL_PLACEHOLDER_RE)
    return eng.run_fill(req, current)


def as_update(current, change, where, reasons):
    """The change of the model -> (an "update" change, {field title: text for the card},
    [fields the fill gave nothing for]), or None with the reasons."""
    from . import ai_fill_guard as guard
    from .ai_data_write import _show
    if change.get("values"):
        reasons.append("%s: ai_fill takes no values -- the AI fill finds them; name the fields in fields" % where)
        return None
    rec = ai_file_ops._record(current, change, where, reasons)
    if rec is None:
        return None
    tid, _title, fields, row, rid, _name = rec
    runs = _runs(current, tid, fields, change.get("fields"), where, reasons)
    if runs is None:
        return None
    title = {str(f["id"]): f["title"] for f in fields}
    values, labels, empty = {}, {}, []
    for ids, place in runs:
        try:
            got = _run(current, tid, rid, ids, place)
        except HTTPException as e:
            reasons.append("%s: the AI fill of %s did not run: %s" % (where, ", ".join(title[k] for k in ids), guard.client_error(e)))
            return None
        for k in ids:
            text = str((got.get("labels") or {}).get(k, ""))
            if k not in (got.get("values") or {}):
                empty.append(title[k])
            elif text != _show(row.get(title[k])):
                values[title[k]], labels[title[k]] = got["values"][k], text
    if not values:
        reasons.append("%s: the AI fill ran and found nothing to change%s" % (where, " (no value for: %s)" % ", ".join(empty) if empty else ""))
        return None
    return {"action": "update", "table": tid, "id": rid, "values": values}, labels, empty
