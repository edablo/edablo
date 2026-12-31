# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/ai_file_ops.py -- T2575: the data assistant (Ask mode) copies files between
# records and removes them, through the same card with Apply and Undo as any value.
#
# The model names files; it never sends a file value. A change here becomes a row.update
# whose payload is the WHOLE new list of the file field (that is how a file cell is
# written), plus `target.files`: the steps the list was made from
#     [{field, add: [{name, visible_name}], from: {tableId, rowId, field}} | {field, remove: [name]}
#      | {field, add: [...], upload: true}   -- attached in the chat (T2578, ai_chat_files)
#      | {field, rename: [{name, visible_name}]} | {field, order: [name]}]
# The list alone would be wrong by the time somebody clicks Apply: a file added to the
# record meanwhile would be dropped by it. So when the proposal takes the lock, refresh()
# reads the records again and makes the list anew from the steps.
#
# The steps of a proposal POSTed by a designer or a connector are not trusted: checked()
# holds them to the same rules and makes their lists the same way when it is proposed.
#
# RIGHTS are those of the person: both records are read the way the assistant reads
# (their tables, their fields, their rows), the target field must be one they may edit,
# and a field they do not see gets the sentence of a field that does not exist. The write
# is the panel's PATCH in their browser, which asks all of it again.
#
# A copy refers to the same stored file, as a file cell always does; nothing removes a
# stored file, so taking it out of one record leaves the other's in place and Undo can
# always put it back.
import copy
import re

from fastapi import HTTPException

from .file_size_limits import judge, limits_of, stored_sizes
from . import ai_chat_files
from . import ai_data_tools as dt
from .ai_data_tools import ToolError
from .proposal_files import MAX_NAME, file_name, number, reason as shape_reason

ACTIONS = ("attach_files", "copy_files", "remove_files", "rename_file", "order_files")   # T2578: the first
MAX_FILES = 100
_ENDING = re.compile(r"\.[A-Za-z][A-Za-z0-9]{0,4}$")   # .pdf, .xlsx -- not the ".2" of "report v1.2"
_STORED = re.compile(r"^[^_]+_([0-9a-f]{64})(\.[^.]*)?$")


def cell(v):
    """A file cell as it is READ -> as it is WRITTEN."""
    return [{"name": x["name"], "visible_name": x.get("visible_name") or x["name"]}
            for x in v if isinstance(x, dict) and x.get("name")] if isinstance(v, list) else []


def content_key(name):
    """What makes two files the same: the hash of the content in the stored name."""
    m = _STORED.match(str(name))
    return m.group(1) if m else str(name)


def merged(now, steps):
    """The list of a file field after `steps`: what is there stays, nothing comes twice;
    files an `order` does not name follow, in the order they had."""
    out = list(now)
    for st in steps:
        gone = set(st.get("remove") or [])
        out = [f for f in out if f["name"] not in gone]
        have = {content_key(f["name"]) for f in out}
        for f in st.get("add") or []:
            if content_key(f["name"]) not in have:
                have.add(content_key(f["name"]))
                out.append(dict(f))
        called = {f["name"]: f["visible_name"] for f in st.get("rename") or []}
        if called:
            out = [dict(f, visible_name=called.get(f["name"], f["visible_name"])) for f in out]
        if st.get("order"):
            at = {n: i for i, n in enumerate(st["order"])}
            out.sort(key=lambda f: at.get(f["name"], len(at)))
    return out


def max_files(current, tid, field):
    """The most files this field may hold (field settings), or None."""
    from . import ai_proposals
    from .proposal_inverse import BaserowProbe
    fid = str(field.get("id")).replace("field_", "")
    meta = BaserowProbe(current.get("tenant_id"), ai_proposals._conn).field_meta(tid, int(fid)) or {}
    return meta.get("maxFiles")


def _limit_reason(current, tid, field, count, was):
    top = max_files(current, tid, field)
    if top and count > top and count > was:
        return "field '%s' takes at most %d file(s), this would make %d" % (field["title"], top, count)
    return None


def _size_reason(current, tid, field, will, now):
    """T2705: the size limits for the card; validate_write judges again at Apply."""
    from . import ai_proposals
    from .proposal_inverse import BaserowProbe
    from .pg import pg_connect
    fid = int(str(field.get("id")).replace("field_", ""))
    limits = limits_of(BaserowProbe(current.get("tenant_id"), ai_proposals._conn).field_meta(tid, fid))
    added = {f["name"] for f in will} - {f["name"] for f in now}
    if not limits or not added:
        return None
    conn = pg_connect()
    try:
        err = judge(limits, will, added, stored_sizes(conn.cursor(), [f["name"] for f in will]))
    finally:
        conn.close()
    if not err:
        return None
    p = err["params"]
    if err["code"] == "too_many_files":
        return "field '%s' takes at most %d file(s), this would make %d" % (field["title"], p["limit"], p["total"])
    if err["code"] == "file_too_large":
        return "file '%s' is %s MB; field '%s' takes up to %d MB per file" % (p["name"], p["size"], field["title"], p["limit"])
    return "field '%s' takes up to %d MB in total, this would make %s MB" % (field["title"], p["limit"], p["size"])


def _file_field(fields, name, title, where, reasons):
    """The file field `name` of a table, or None with a reason. A hidden field and one
    that does not exist read the same."""
    try:
        f = dt._field(fields, name)
    except ToolError:
        reasons.append("%s: field '%s' does not exist in %s or is hidden for your role" % (where, name, title))
        return None
    if f.get("uidt") != "Attachment":
        reasons.append("%s: field '%s' does not hold files" % (where, f.get("title")))
        return None
    return f


def _record(current, ref, where, reasons):
    """(table id, table title, fields, row, record name) of {table, id}, or None."""
    from .ai_data_write import _read_row, _show
    try:
        tid, title = dt._table(current, ref.get("table"))
    except ToolError as e:
        reasons.append("%s: %s" % (where, e))
        return None
    try:
        rid = int(ref.get("id"))
    except (TypeError, ValueError):
        reasons.append("%s: id must be the record's number (from edablo_search)" % where)
        return None
    fields = dt._fields(current, tid)
    row = _read_row(current, tid, title, rid, where, reasons)
    if row is None:
        return None
    prim = dt._primary(fields)
    return tid, title, fields, row, rid, (_show(row.get(prim.get("title"))) if prim else "") or "#%d" % rid


def _pick(have, wanted, everything, where, field, reasons):
    """The files of `have` the model named (visible or stored name), or None."""
    if wanted in (None, "all"):
        if wanted is None and not everything:
            reasons.append("%s: files must name the files to remove (or \"all\")" % where)
            return None
        if not have:
            reasons.append("%s: field '%s' holds no files" % (where, field))
            return None
        return have
    names = [wanted] if isinstance(wanted, str) else wanted
    if not isinstance(names, list) or not names or len(names) > MAX_FILES:
        reasons.append("%s: files must be a list of 1 to %d file names" % (where, MAX_FILES))
        return None
    out, ok = [], True
    for n in names:
        n = str(n).strip()
        hits = [f for f in have if f["name"] == n] or \
               [f for f in have if f["visible_name"].casefold() == n.casefold()]
        if len({f["name"] for f in hits}) == 1:
            out += [f for f in hits[:1] if f not in out]
            continue
        ok = False
        reasons.append("%s: %s" % (where, "field '%s' holds %d files named '%s' -- name the one you mean by its `file` "
                                          "value from edablo_record" % (field, len(hits), n) if hits else
                                   "there is no file '%s' in field '%s'; it holds: %s"
                                   % (n, field, ", ".join(f["visible_name"] for f in have[:20]) or "nothing")))
    return out if ok else None


def _arrange(change, have, ftitle, where, reasons):
    """(step, card line) of a rename_file / order_files, or None."""
    if change["action"] == "order_files":
        files = _pick(have, change.get("files"), False, where, ftitle, reasons)
        return files and ({"field": ftitle, "order": [x["name"] for x in files]}, {"field": ftitle, "order": []})
    named = change.get("file")
    files = _pick(have, [named] if isinstance(named, str) else [], False, where, ftitle, reasons)
    if files is None:
        return None
    new, old = str(change.get("name") or "").strip(), files[0]["visible_name"]
    ending = _ENDING.search(old)
    if new and ending and not _ENDING.search(new):
        new += ending.group(0)   # without it the downloaded file would not open
    if not file_name(new):
        reasons.append("%s: name must be the new name of the file, one line of at most %d characters" % (where, MAX_NAME))
        return None
    return ({"field": ftitle, "rename": [{"name": files[0]["name"], "visible_name": new}]},
            {"field": ftitle, "rename": [{"was": old, "will": new}]})


def step(current, change, where, reasons):
    """One file action of the model -> {tid, rid, title, record, field,
    step, line, row} or None with the reasons."""
    from .permissions import edit_blocked_cols_for_request
    target = _record(current, change, where, reasons)
    if target is None:
        return None
    tid, title, fields, row, rid, record = target
    f = _file_field(fields, change.get("field"), title, where, reasons)
    if f is None:
        return None
    ftitle = f["title"]
    if str(f.get("id")) in (edit_blocked_cols_for_request(current, tid) or set()):
        reasons.append("%s: field '%s' is read-only for your role" % (where, ftitle))
        return None
    out = {"tid": tid, "rid": rid, "title": title, "record": record, "field": f, "row": row}
    if change["action"] == "remove_files":
        files = _pick(cell(row.get(ftitle)), change.get("files"), False, where, ftitle, reasons)
        if files is None:
            return None
        out["step"] = {"field": ftitle, "remove": [x["name"] for x in files]}
        out["line"] = {"field": ftitle, "remove": [x["visible_name"] for x in files]}
        return out
    if change["action"] in ("rename_file", "order_files"):   # T2577
        made = _arrange(change, cell(row.get(ftitle)), ftitle, where, reasons)
        if not made:
            return None
        out["step"], out["line"] = made
        return out
    if change["action"] == "attach_files":   # T2578
        files = ai_chat_files.pick(current, change.get("files"), where, reasons)
        if files is None:
            return None
        out["step"] = {"field": ftitle, "add": files, "upload": True}
        out["line"] = {"field": ftitle, "add": [x["visible_name"] for x in files], "upload": True}
        return out
    src = change.get("from")
    if not isinstance(src, dict):
        reasons.append("%s: from must be {table, id, field}: the record the files are in" % where)
        return None
    source = _record(current, src, where + ".from", reasons)
    if source is None:
        return None
    stid, stitle, sfields, srow, srid, srecord = source
    sf = _file_field(sfields, src.get("field"), stitle, where + ".from", reasons)
    if sf is None:
        return None
    files = _pick(cell(srow.get(sf["title"])), change.get("files"), True, where + ".from", sf["title"], reasons)
    if files is None:
        return None
    out["step"] = {"field": ftitle, "add": [dict(x) for x in files],
                   "from": {"tableId": stid, "rowId": srid, "field": sf["title"]}}
    out["line"] = {"field": ftitle, "add": [x["visible_name"] for x in files],
                   "from": {"table": stitle, "record": srecord, "field": sf["title"],
                            "link": dt.record_link(current, stid, srid)}}
    return out


def add_to(ops, lines, current, got, where, reasons, endpoint):
    """Put one step() into the op of its record -- several changes of one record's files
    are ONE write -- with its line for the card. Refuses a change that changes nothing."""
    tid, rid, ftitle = got["tid"], got["rid"], got["field"]["title"]
    at = next((i for i, o in enumerate(ops) if (o["target"].get("tableId"), o["target"].get("rowId")) == (tid, rid)
               and o["target"].get("files")), None)
    now = cell(got["row"].get(ftitle))
    was = ops[at]["payload"].get(ftitle, now) if at is not None else now
    will = merged(was, [got["step"]])
    if will == was:
        reasons.append("%s: nothing would change: %s field '%s' of %s" % (
            where, "every one of these files is already in" if got["step"].get("add") else "that is already so in",
            ftitle, got["record"]))
        return
    why = (_limit_reason(current, tid, got["field"], len(will), len(now))
           or _size_reason(current, tid, got["field"], will, now))
    if why:
        reasons.append("%s: %s" % (where, why))
        return
    if "order" in got["line"]:
        got["line"]["order"] = [f["visible_name"] for f in will]
    if got["line"].get("add"):
        new = {f["name"] for f in will} - {f["name"] for f in was}
        got["line"]["add"] = [f["visible_name"] for f in got["step"]["add"] if f["name"] in new]
        there = [f["visible_name"] for f in got["step"]["add"] if f["name"] not in new]
        if there:
            got["line"]["there"] = there
    if at is None:
        ops.append({"kind": "row.update", "method": "PATCH", "endpoint": endpoint,
                    "target": {"tableId": tid, "rowId": rid, "before": {}, "files": []}, "payload": {}})
        lines.append({"action": "files", "table": got["title"], "tableId": tid, "rowId": rid,
                      "record": got["record"], "link": dt.record_link(current, tid, rid), "fields": [], "files": []})
        at = len(ops) - 1
    ops[at]["target"]["before"].setdefault(ftitle, now)
    ops[at]["target"]["files"].append(got["step"])
    ops[at]["payload"][ftitle] = will
    lines[at]["files"].append(got["line"])


def _writes(ops):
    """{(table id, row id): [[payload keys] per row.update]} of a proposal."""
    out = {}
    for op in ops:
        t, p = op.get("target") or {}, op.get("payload")
        if op.get("kind") == "row.update" and isinstance(p, dict):
            key = number(t.get("tableId", t.get("table_id"))), number(t.get("rowId", t.get("row_id")))
            out.setdefault(key, []).append(set(p))
    return out


def _target_field(current, rec, title, reasons):
    """The field a file step writes: one this person sees, holding files, editable."""
    from .permissions import edit_blocked_cols_for_request
    f = _file_field(rec[2], title, rec[1], "file change", reasons)
    if f is None:
        return None
    if f["title"] != title:
        reasons.append("file change: write the field as '%s'" % f["title"])
        return None
    if str(f.get("id")) in (edit_blocked_cols_for_request(current, rec[0]) or set()):
        reasons.append("file change: field '%s' is read-only for your role" % title)
        return None
    return f


def _remake(current, proposal, new):
    """(the proposal with the lists of its file changes made from the records of NOW,
    reasons against it). ONLY the fields its steps name are touched. `new` = it is being
    proposed: then the file names of the steps are taken from the records too, and a step
    that would change nothing is refused -- the description must be what Apply does."""
    out, reasons, read = copy.deepcopy(proposal), [], {}
    writes = _writes(out["ops"])

    def row_of(tid, rid):
        key = number(tid), number(rid)
        if key not in read:
            read[key] = _record(current, {"table": key[0], "id": key[1]}, "record", reasons)
        return read[key]

    def uploaded(st):
        have = ai_chat_files.owned(current, [x["name"] for x in st["add"]])
        gone = [str(x.get("visible_name") or x["name"]) for x in st["add"] if x["name"] not in have]
        if gone:
            reasons.append("%s: you did not attach this file in the chat" % ", ".join(gone))
        elif new:
            st["add"] = [have[x["name"]] for x in st["add"]]

    def add_step(st):
        if st.get("upload"):
            return uploaded(st)
        src = st["from"]
        srow = row_of(src["tableId"], src["rowId"])
        f = _file_field(srow[2], src["field"], srow[1], "file change", reasons) if srow else None
        if f is None:
            return
        have = {x["name"]: x for x in cell(srow[3].get(f["title"]))}
        gone = [str(x.get("visible_name") or x["name"]) for x in st["add"] if x["name"] not in have]
        if gone:
            reasons.append("%s no longer in %s, field '%s'" % (", ".join(gone), srow[5], f["title"]))
        elif new:
            st["add"] = [dict(have[x["name"]]) for x in st["add"]]
    for op in out["ops"]:
        t = op.get("target") or {}
        if "files" not in t:
            continue
        why = shape_reason(op.get("kind"), t, op.get("payload"))
        if why:
            reasons.append(why)
            continue
        rec = row_of(t["tableId"], t["rowId"])
        if rec is None:
            continue
        for st in t["files"]:
            if "add" in st:
                add_step(st)
        for ftitle in dict.fromkeys(s["field"] for s in t["files"]):
            f = _target_field(current, rec, ftitle, reasons)
            if f is None:
                continue
            fid = str(f.get("id")).replace("field_", "")   # a payload may name a field by its id too
            by_id = {fid, "field_" + fid}
            if sum(1 for keys in writes[(rec[0], rec[4])] if keys & ({ftitle} | by_id)) > 1 or by_id & set(op["payload"]):
                reasons.append("file change: field '%s' of %s is written twice -- put its changes in one row.update"
                               % (ftitle, rec[5]))
                continue
            now, steps = cell(rec[3].get(ftitle)), [s for s in t["files"] if s["field"] == ftitle]
            will = merged(now, steps)
            limit = _limit_reason(current, rec[0], f, len(will), len(now))
            if limit:
                reasons.append(limit)
            there = {x["name"] for s in [{"add": now}] + steps for x in s.get("add") or []}
            renamed = [f["name"] for s in steps for f in s.get("rename") or []]
            if any(n not in there for n in renamed):   # also at Apply: the card promised that name
                reasons.append("a file to rename is no longer in %s, field '%s'" % (rec[5], ftitle))
            elif new and any(n not in there for s in steps for n in (s.get("remove") or []) + (s.get("order") or [])):
                reasons.append("file change: a file it names is not in field '%s' of %s" % (ftitle, rec[5]))
            elif new and will == now:
                reasons.append("file change: nothing would change in field '%s' of %s" % (ftitle, rec[5]))
            if not isinstance(t.get("before"), dict):
                t["before"] = {}
            t["before"][ftitle], op["payload"][ftitle] = now, will
    return out, list(dict.fromkeys(reasons))


def _has_files(proposal):
    return any(isinstance(o, dict) and "files" in (o.get("target") or {}) for o in (proposal or {}).get("ops") or [])


def checked(current, proposal, package=False):
    """T2575: a proposal somebody POSTed, with its file changes as the records say they
    are, or a 422 with every reason. A proposal without file changes comes back as it is."""
    if not _has_files(proposal):
        return proposal
    if package:   # its steps are kept as a template and written back, not made anew
        reasons = ["file changes go in a proposal of their own, without steps that name earlier steps"]
    else:
        proposal, reasons = _remake(current, proposal, True)
    if reasons:
        raise HTTPException(422, {"error": "proposal_rejected", "reasons": reasons, "applied": 0})
    return proposal


def refresh(current, proposal):
    """The proposal with the lists of its file changes made anew from the records as they
    are NOW, or None when it changes no files. Raises TransitionError when a file to copy
    is gone, a record cannot be opened any more, or a step is not one checked() lets in
    (a proposal stored before that check)."""
    from .ai_proposals import TransitionError
    if not _has_files(proposal):
        return None
    out, reasons = _remake(current, proposal, False)
    if reasons:
        raise TransitionError("Not applied, nothing was changed: " + "; ".join(reasons) + ".")
    return out
