# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/ai_data_write.py -- T2135 (AI Builder H3, "Ask" mode): the in-panel data
# assistant PROPOSES changes to records; a person applies them from a card in the chat.
#
# the maintainer 2026-11-03: the data assistant may also WRITE ("mark the order as delivered",
# "add a note to the project"), but only after the person confirms -- the way the team
# connector does it (EB_CONFIRM, T2061). The epic's invariant stays whole: the model
# never applies anything. What this module adds is the Ask-mode executor of
# edablo_propose:
#
#   * the model speaks a small vocabulary -- {action: update|create, table, id, values}
#     with tables and fields by NAME -- and this module turns it into the Proposal
#     contract's row.update / row.create ops (ALLOWED_OPS, T1754). Nothing else: no
#     structure (that is Designer mode). Duplicating and deleting a record:
#     ai_record_ops.py (T2577). Comments: ai_comments.py (T2578);
#   * every gate the panel's own row writes hold is asked HERE, before anything is
#     stored, so a change the person could not make by hand is refused with its reason
#     instead of failing later on Apply: the table must be one this user reaches
#     (T1953), a field one they see (roleAccess incl. transitive, T1100) and may write
#     (editRoles, T112), not computed (files: ai_file_ops.py, T2575); an updated row must be inside the
#     user's row boundary (T1744, read through get_table_record = 404 otherwise); a new
#     record needs a widget in the user's menu that lets them add records (the same
#     _require_widget_op the POST /rows route runs, T1102) -- its page/widget travel
#     with the op, so Apply is judged by exactly that widget; and the values go through
#     validate_write (select options, required, unique, stage transitions T1756);
#   * the BEFORE values of an update are read now, as this user, and stored in the op's
#     target (execRowUpdate's contract): they are what the card shows as "was" and what
#     Undo writes back. The card re-reads the record just before Apply, so a value that
#     moved in between is shown and restored as it really was (DataProposalCard.jsx);
#   * the proposal is stored by router_ai_builder.propose_core -- the one door every
#     proposal goes through -- with data_only=True: the single relaxation of its
#     designer gate, for a proposal made of row ops alone. The status routes apply the
#     matching rule (a non-designer drives only their OWN data proposals).
#
# The writes themselves happen in the person's browser through the panel's row routes
# (state/proposalApply.js), with their session, their role and the AI provenance
# headers -- so the record history reads "<user> via AI" and the gates above are asked
# a second time by the routes that really write.

import hashlib

from fastapi import HTTPException

from . import ai_data_tools as dt
from . import ai_comments, ai_file_ops, ai_fill_step, ai_record_ops, ai_row_many, ai_row_move, ai_row_shift, proposal_comments, proposal_row_many, proposal_row_move
from . import row_exact
from .proposal_row_ops import MAX_TRASH
from .ai_data_tools import ToolError

DATA_KINDS = ("row.update", "row.create")
MAX_CHANGES = 10
_UPDATE_EP = "/api/baserow/tables/{table_id}/data/{row_id}"
_CREATE_EP = "/api/baserow/tables/{table_id}/rows"
_ADD_OPS = [("allowAddRow", "allowAdd"), ("allowCreateRecord", "allowAdd")]
_NO_DELETE = ("tables, fields and pages are not deleted here; a RECORD is deleted with "
              "proposal.changes [{action:'delete', table, id}]")
_ACTIONS = ("update", "create", ai_row_many.ACTION, ai_row_shift.ACTION, ai_row_move.ACTION, ai_fill_step.ACTION) + ai_record_ops.ACTIONS + ai_file_ops.ACTIONS + ai_comments.ACTIONS
_MANY = {ai_row_many.ACTION: ai_row_many, ai_row_shift.ACTION: ai_row_shift, ai_row_move.ACTION: ai_row_move}   # alone on their card
_NO_STRUCTURE = ("only records can be changed here (action " + ", ".join(repr(x) for x in _ACTIONS) + "); tables, fields, "
                 "pages and the menu are changed in the assistant's Designer mode, by a designer")
NEXT = ("Nothing was changed yet. The person sees a card in this chat listing every change "
        "(was -> will be) and applies or rejects it there. Tell them so in one sentence; "
        "never say the change was made.")

# What the model reads as the Ask-mode description of edablo_propose -- the panel's
# own door (the connector's description, for structure, stays in ai_tools.json).
DESCRIPTION = (
    "Proposes a change to RECORDS -- executes NOTHING. The person sees a card in the chat "
    "with each change (was -> will be) and applies or rejects it there; you never apply. "
    "proposal = {summary: one short sentence in the person's language, changes: [ "
    "{action:'update', table:<name or id>, id:<record id from edablo_search>, values:{<field name>: <new value>}} "
    "| {action:'create', table:<name or id>, values:{<field name>: <value>}} "
    "(a new record may take before:<record id>, after:<record id> or place:'first'|'last') "
    "| {action:'move', table:<name or id>, id:<record id>, before:<record id> | after:<record id> | place:'first'|'last'} "
    "| {action:'update_many', table:<name or id>, ids:[<record id>, ...], values:{<field name>: <new value>}} "
    "| {action:'ai_fill', table:<name or id>, id:<record id>, fields:[<field name>, ...]?} "
    "| {action:'shift', table:<name or id>, id:<record id>, days:<whole number, negative = earlier>} "
    "| {action:'attach_files', table, id, field:<file field that gets them>, files:[<file name>, ...]}: files the person "
    "attached in this chat "
    "| {action:'copy_files', table, id, field:<file field that gets them>, from:{table, id, field}, "
    "files:[<file name>, ...] or left out for all of them} "
    "| {action:'remove_files', table, id, field, files:[<file name>, ...] or 'all'} "
    "| {action:'rename_file', table, id, field, file:<its name now>, name:<new name>} "
    "| {action:'order_files', table, id, field, files:[<file name>, ...] in the wanted order; files left out follow} "
    "| {action:'duplicate', table, id} | {action:'delete', table, id} "
    "| {action:'comment', table, id, text:<plain text>, mention:[<name>, ...] or left out, reply_to:<comment id> or left out} "
    "| {action:'resolve_comment', table, id, comment:<comment id>, resolved:true|false} ]}, at most %d changes. "
    "Values: text and numbers as is; a select by its option text; a date as YYYY-MM-DD; a checkbox "
    "true/false; a link field as a list of record ids of the linked table. Only fields edablo_tables "
    "shows without read_only; a file field only with the file actions (files already there "
    "stay, none is added twice; to move files, copy and remove them in one proposal; a new file "
    "comes from the chat, where the person attaches it; for a record that does not exist yet, propose the record first). duplicate copies the record as it is, files and links "
    "included; the card names the fields that stay empty; to change the copy, propose that after the person "
    "applied it. update_many writes the SAME values into up to %d records on one card, with one Undo: use it for "
    "more than a few records, alone in its proposal; the ids are ones you got from edablo_search for exactly what the "
    "person asked (page through ALL of them with offset, never a part without saying so). shift moves the dates of ONE record by that many days together with the records that "
    "depend on it, by the rule of the Timeline in the person's menu, alone in its proposal; the card lists every record "
    "that moves. Work out the days from the record's date now. "
    "move puts ONE record at another place in the table's own order (above = before, below = after), alone in its "
    "proposal. "
    "ai_fill runs the AI fill / AI Extract a designer set up on the table (it reads the record's file or fields, costs one "
    "run) and puts the values it finds on the card; without fields it fills all that are set up. delete: one entry per record, at most %d on one card and never with other actions; "
    "the records go to the trash and Undo brings them back. Delete only records the person asked to delete, and "
    "read them first. comment writes a comment on the record in the person's name; mention only the people the "
    "person asked to tell: each gets a notification, so such a comment is a proposal of its own, one per proposal. "
    "Comment ids come from edablo_comments. Changing tables, fields, pages or the menu is refused here. Read the record first (edablo_search / edablo_record), so the person "
    "sees the right one. If the answer lists reasons, fix them and propose again. "
    "user_request = the person's words (only their sha256 is kept)." % (MAX_CHANGES, proposal_row_many.MAX_ROWS, MAX_TRASH))


def _show(v):
    """A cell value as one line of text for the card: option text, link names, a date as is."""
    if v is None or v == "" or v == [] or v == {}:
        return ""
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, dict):
        for k in ("value", "name", "title", "visible_name", "id"):
            if v.get(k) not in (None, ""):
                return str(v[k])
        return ""
    if isinstance(v, list):
        return ", ".join(s for s in (_show(x) for x in v) if s)
    return str(_whole(v))


def _will(fields, title, v):
    """The new value on the card; an option sent by its number is shown by its name (T2579)."""
    f = next((x for x in fields if x.get("title") == title), {})
    if f.get("uidt") not in ("SingleSelect", "MultiSelect"):
        return _show(v)
    names = {str(o.get("id")): o.get("title") or o.get("value") for o in f.get("options") or [] if isinstance(o, dict)}
    return ", ".join(_show(names.get(str(x)) or x) for x in (v if isinstance(v, list) else [v]))


def _whole(v):
    """T2579: a number is read as 3.0 also from a field without decimals, and written back
    like that it is refused ("too many decimals"). A whole number is a whole number."""
    return int(v) if isinstance(v, float) and v.is_integer() else v


def write_shape(uidt, v):
    """A value as the record route READS it -> the shape a PATCH WRITES back (Undo's
    restore): a select option by its id, links and multi-selects as id lists, people as
    [{id}]. `v` is a cell of row_exact.exact (T2579): the plain read has no option ids.
    Mirrored in state/proposalProbe.js (writeShape)."""
    v = _whole(v)
    if uidt == "SingleSelect":
        return v.get("id") if isinstance(v, dict) else v
    if uidt in ("MultiSelect", "LinkToAnotherRecord"):
        if isinstance(v, list):
            return [x.get("id") if isinstance(x, dict) else x for x in v]
        return [] if v in (None, "") else v
    if uidt == "Attachment":
        return ai_file_ops.cell(v)   # T2575
    if uidt in ("User", "Collaborator", "MultipleCollaborators"):
        if isinstance(v, list):
            return [{"id": x.get("id")} if isinstance(x, dict) else {"id": x} for x in v]
    return v


def _err_text(err):
    """validate_write's {code, params} -> a short sentence for the model."""
    if not isinstance(err, dict):
        return str(err)
    code = err.get("code") or "invalid"
    params = err.get("params") or {}
    return code + ("" if not params else " (%s)" % ", ".join("%s=%s" % kv for kv in sorted(params.items())))


def widget_context(current, tid, ops, offers=None, prefer=None):
    """(pageId, widgetId) of a widget in THIS user's menu that shows table `tid` and lets
    them do one of `ops` -- asked with the row route's own gates -- or None. `offers(w)`
    narrows it further (ai_record_ops). `prefer(place)`: among several, the first it says yes to."""
    from .baserow_rows_common import _require_widget_access, _require_widget_op
    first = None
    for pid, widgets in dt.menu_pages_for_table(current, tid):
        for w in widgets:
            wid = w.get("id") or w.get("widgetId") or w.get("i")
            if not wid or (offers and not offers(w)):
                continue
            try:
                _require_widget_access(current, pid, str(wid))
                _require_widget_op(current, pid, str(wid), ops=ops, table_id=tid)
            except HTTPException:
                continue
            if prefer is None or prefer((pid, str(wid))):
                return pid, str(wid)
            first = first or (pid, str(wid))
    return first


def _resolve_values(current, tid, title, fields, values, where, reasons):
    """{field name -> value} from the model -> {field TITLE -> value} the row routes
    take, or None with the reasons appended. Every refusal names its field."""
    from .permissions import edit_blocked_cols_for_request
    if not isinstance(values, dict) or not values:
        reasons.append("%s: values must name at least one field and its new value" % where)
        return None
    blocked = edit_blocked_cols_for_request(current, tid) or set()
    out, ok = {}, True
    for name, v in values.items():
        try:
            f = dt._field(fields, name)
        except ToolError:
            reasons.append("%s: field '%s' does not exist in %s or is hidden for your role"
                           % (where, name, title))
            ok = False
            continue
        ftitle, uidt = f.get("title"), f.get("uidt")
        if uidt in dt.READ_ONLY_UIDT:
            reasons.append("%s: field '%s' is computed (%s) and cannot be written" % (where, ftitle, uidt))
            ok = False
        elif uidt == "Attachment":
            reasons.append("%s: field '%s' holds files -- use action %s"
                           % (where, ftitle, " / ".join("'%s'" % a for a in ai_file_ops.ACTIONS)))
            ok = False
        elif str(f.get("id")) in blocked:
            reasons.append("%s: field '%s' is read-only for your role" % (where, ftitle))
            ok = False
        else:
            out[ftitle] = v
    return out if ok else None


def _validate(current, tid, payload, row_id, where, reasons):
    from .permissions_common import gate_roles
    from .link_targets import LinkCheck
    from .validate import validate_write
    errs = (validate_write(tid, payload, current.get("tenant_id"), row_id, roles=gate_roles(current), current=current)
            or LinkCheck(current, tid).errors(payload, row_id))   # T2673: said on the card, not after Accept
    for ftitle, e in sorted((errs or {}).items()):
        reasons.append("%s: %s: %s" % (where, "the table" if ftitle == "_table" else "field '%s'" % ftitle,
                                       _err_text(e)))
    return not errs


def _read_row(current, tid, title, rid, where, reasons):
    """The row as THIS user sees it (get_table_record: tenant, reach, row boundary,
    field strip), or None with a reason -- the same 404 the panel gives.

    T2147 (audit 2026-11-04, S-2): read with the Ask marker, like search() and
    record() in ai_data_tools. Without it this was the one assistant read that
    skipped the widget boundary (T2144): a worker naming a row id got the row's
    current values back in the card's "was" column for a record none of their
    widgets shows."""
    from .router_baserow import get_table_record
    from .widget_scope import ask_current
    try:
        return dt._json(get_table_record(table_id=str(tid), row_id=rid, pageId=None, widgetId=None,
                                         current=ask_current(current)))
    except HTTPException as e:
        if e.status_code in (403, 404):
            reasons.append("%s: %s record %d does not exist or is outside what you may see"
                           % (where, title, rid))
            return None   # deny-ok: the reason above refuses the proposal
        raise


def _action(c):
    return str(c.get("action") or "").strip().lower() if isinstance(c, dict) else ""


def _changes_of(prop):
    """The model's changes[] list, or a ToolError saying why this is not a record proposal."""
    if not isinstance(prop, dict):
        raise ToolError("proposal must be an object {summary, changes[]}")
    changes = prop.get("changes")
    if changes is None and isinstance(prop.get("ops"), list):
        # The builder's contract (Designer mode). Its row kinds are translatable in
        # principle, but a model that sends endpoints here has misread the mode.
        kinds = sorted({str((o or {}).get("kind")) for o in prop["ops"]})
        if any(k.endswith(".delete") for k in kinds):
            raise ToolError("Not proposed: " + _NO_DELETE + ".")
        if any(k not in DATA_KINDS for k in kinds):
            raise ToolError("Not proposed: " + _NO_STRUCTURE + ".")
        raise ToolError("Not proposed: in Ask mode send proposal.changes "
                        "[{action, table, id, values}], not ops.")
    if not isinstance(changes, list) or not changes:
        raise ToolError("proposal.changes must be a non-empty list of {action, table, id?, values}")
    gone = [_action(c) == "delete" for c in changes]
    if any(gone) and not all(gone):
        raise ToolError("Not proposed: " + ai_record_ops.ALONE + ".")
    if len(changes) > 1 and any(_action(c) in _MANY for c in changes):   # T2579
        moves = any(_action(c) == ai_row_move.ACTION for c in changes)
        raise ToolError("Not proposed: " + (proposal_row_move.ALONE if moves else proposal_row_many.ALONE) + ".")
    if sum(_action(c) == ai_fill_step.ACTION for c in changes) > ai_fill_step.MAX_FILLS:   # T2580
        raise ToolError("Not proposed: AI fill for at most %d records at a time." % ai_fill_step.MAX_FILLS)
    top = MAX_TRASH if any(gone) else MAX_CHANGES
    if len(changes) > top:
        raise ToolError("Not proposed: %d changes is more than %d -- propose fewer at a time."
                        % (len(changes), top))
    return changes


def build(current, prop):
    """The model's {summary, changes[]} -> (contract ops, card lines). Raises ToolError
    listing EVERY reason when anything is refused: the proposal is whole or not at all."""
    changes = _changes_of(prop)
    reasons, ops, lines = [], [], []
    for i, c in enumerate(changes):
        where = "changes[%d]" % i
        if not isinstance(c, dict):
            reasons.append("%s: not an object" % where)
            continue
        action = _action(c)
        if action in ai_record_ops.ACTIONS:   # T2577
            made = ai_record_ops.step(current, dict(c, action=action), where, reasons)
            if made and any(o["kind"] == "row.trash" and o["target"] == made[0]["target"] for o in ops):
                reasons.append("%s: %s is named twice" % (where, made[1]["record"]))
            elif made:
                ops.append(made[0])
                lines.append(made[1])
            continue
        if action in _MANY:   # T2579, T2580: alone (_changes_of)
            made = _MANY[action].step(current, c, where, reasons)
            if made:
                ops.append(made[0])
                lines.append(made[1])
            continue
        if action in ai_comments.ACTIONS:   # T2578
            made = ai_comments.step(current, dict(c, action=action), where, reasons)
            if made and ai_comments.goes_out(made[0]) and len(changes) > 1:
                reasons.append("%s: %s" % (where, proposal_comments.ALONE))
            elif made and any(o == made[0] for o in ops):
                reasons.append("%s: the same comment twice" % where)
            elif made:
                ops.append(made[0])
                lines.append(made[1])
            continue
        if action in ai_file_ops.ACTIONS:   # T2575
            got = ai_file_ops.step(current, dict(c, action=action), where, reasons)
            if got:
                ai_file_ops.add_to(ops, lines, current, got, where, reasons, _UPDATE_EP)
            continue
        filled = None
        if action == ai_fill_step.ACTION:   # T2580: its result is an ordinary update
            filled = ai_fill_step.as_update(current, c, where, reasons)
            if filled is None:
                continue
            c, action = filled[0], "update"
        if action not in ("update", "create"):
            reasons.append("%s: action %r -- %s" % (where, c.get("action"), _NO_STRUCTURE))
            continue
        try:
            tid, title = dt._table(current, c.get("table"))
        except ToolError as e:
            reasons.append("%s: %s" % (where, e))
            continue
        fields = dt._fields(current, tid)
        payload = _resolve_values(current, tid, title, fields, c.get("values"), where, reasons)
        if payload is None:
            continue
        if action == "update":
            try:
                rid = int(c.get("id"))
            except (TypeError, ValueError):
                reasons.append("%s: id must be the record's number (from edablo_search)" % where)
                continue
            row = _read_row(current, tid, title, rid, where, reasons)
            if row is None:
                continue
            uidt = {f.get("title"): f.get("uidt") for f in fields}
            row_exact.exact(current, tid, [f for f in fields if f.get("title") in payload], [row])   # T2579
            dark = ai_row_many._dark(uidt, payload, [row], where)
            if dark:
                reasons.extend(dark)
                continue
            shown = {k: row.get(k) for k in payload}
            before = {k: write_shape(uidt.get(k), shown[k]) for k in payload}
            if not _validate(current, tid, payload, rid, where, reasons):
                continue
            prim = dt._primary(fields)
            name = _show(row.get(prim.get("title"))) if prim else ""
            ops.append({"kind": "row.update", "method": "PATCH", "endpoint": _UPDATE_EP,
                        "target": {"tableId": tid, "rowId": rid, "before": before},
                        "payload": payload})
            lines.append({"action": "update", "table": title, "tableId": tid, "rowId": rid,
                          "record": name or "#%d" % rid, "link": dt.record_link(current, tid, rid),
                          "fields": [{"field": k, "was": _show(shown.get(k)),
                                      "will": filled[1].get(k) if filled else _will(fields, k, v)} for k, v in payload.items()]})
            if filled:
                lines[-1].update(ai_filled=True, no_value=filled[2])
        else:
            where_ctx = (widget_context(current, tid, _ADD_OPS, prefer=lambda p: ai_record_ops.undo_allowed(current, tid, p))
                         or ai_record_ops.raw_context(current, tid, _ADD_OPS))   # the owner needs no page
            if where_ctx is None:
                reasons.append("%s: you cannot add records to %s in the panel (no page in your menu "
                               "lets your role add them)" % (where, title))
                continue
            if not _validate(current, tid, payload, None, where, reasons):
                continue
            at = ai_row_move.new_at(current, tid, c, where, reasons) if ai_row_move.asks(c) else None   # T2580
            if at is None and ai_row_move.asks(c):
                continue
            pid, wid = where_ctx
            ops.append({"kind": "row.create", "method": "POST", "endpoint": _CREATE_EP,
                        "target": {"tableId": tid, "pageId": pid, "widgetId": wid},
                        "payload": payload})
            lines.append({"action": "create", "table": title, "tableId": tid,
                          "fields": [{"field": k, "was": "", "will": _show(v)} for k, v in payload.items()]})
            if at:
                ops[-1]["target"].update(place=at[0], beforeId=at[1])
                lines[-1]["place"] = ai_row_move.card_place(current, tid, at[0])
            if not ai_record_ops.undo_allowed(current, tid, where_ctx):
                lines[-1]["no_undo"] = True   # T2578
    for op, ln in zip(ops, lines):
        if ln["action"] == "files":   # the record as a whole: stage rules, locks
            _validate(current, op["target"]["tableId"], op["payload"], op["target"]["rowId"],
                      "%s %s" % (ln["table"], ln["record"]), reasons)
    if reasons:
        raise ToolError("Not proposed -- nothing was stored. Reasons:\n- " + "\n- ".join(reasons))
    return ops, lines


def propose(current, a):
    """edablo_propose in Ask mode. Stores the proposal (status `proposed`) and returns
    what the chat card shows; changes nothing."""
    from . import ai_tools
    from . import router_ai_builder as rb
    prop = a.get("proposal")
    ops, lines = build(current, prop)
    origin = {"kind": "ai", "feature": "data", "instance": "panel-assistant"}
    ur = str(a.get("user_request") or "").strip()
    if ur:
        origin["promptHash"] = hashlib.sha256(ur.encode("utf-8")).hexdigest()
    summary = ai_record_ops.headline(lines) or str(prop.get("summary") or "").strip()[:200] or "Change %d record(s)" % len(ops)
    body = {"summary": summary, "risk": "low", "ops": ops, "origin": origin, "source": "assistant"}
    try:
        # T2248: the record names read above go with the proposal, so the review page says
        # record "B02" and not a row number (ops and lines are built in step, one each).
        labels = {i: ln.get("record") for i, ln in enumerate(lines) if ln.get("record")}
        r = ai_tools._run(rb.propose_core(body, current, lambda pid: rb.PREVIEW_PATH + pid, data_only=True,
                                          row_labels=labels))
    except HTTPException as e:
        d = e.detail if isinstance(e.detail, dict) else {}
        if e.status_code == 422 and d.get("reasons"):
            raise ToolError("Not proposed -- nothing was stored. Reasons:\n- " + "\n- ".join(d["reasons"]))
        raise
    return {"proposal_id": r["id"], "status": r["status"], "risk": r.get("risk"),
            "summary": r.get("summary"), "kind": "data", "changes": lines, "next": NEXT}


def handlers(current):
    """The Ask-mode override: router_ai_chat swaps the builder's edablo_propose for this."""
    return {"edablo_propose": lambda a: propose(current, a)}
