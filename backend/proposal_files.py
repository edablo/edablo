# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/proposal_files.py -- T2575: the shape of `target.files`, the file steps of a
# row.update (ai_file_ops says what they are for). ai_file_ops.step builds them for the
# assistant, but a designer or a connector may POST a proposal of their own, so every
# proposal is held to this shape before anything reads it. Whether the fields hold files,
# and whether this person may see and edit them, is asked next: ai_file_ops.checked.
MAX_STEPS = 100
MAX_NAME = 255
_KINDS = ("add", "remove", "rename", "order")   # a step does one of these (T2577: the last two)
_KEYS = {"field", "from", "upload", *_KINDS}   # upload (T2578): the files came from the chat, not from a record


def number(v):
    """An id as an int, or None."""
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v if v > 0 else None
    return int(v) if isinstance(v, str) and v.isascii() and v.isdigit() and int(v) > 0 else None


def _text(v):
    return isinstance(v, str) and bool(v.strip())


def file_name(v):
    """May this be the name people see on a file?"""
    return _text(v) and len(v) <= MAX_NAME and v.isprintable()


def _list(v):
    return isinstance(v, list) and 0 < len(v) <= MAX_STEPS


def _step_reason(s, payload):
    if not isinstance(s, dict) or set(s) - _KEYS:
        return "must be {field, add, from}, {field, add, upload: true}, {field, remove}, {field, rename} or {field, order}"
    if not _text(s.get("field")) or s["field"] not in payload:
        return "field must name a field of the payload"
    if sum(k in s for k in _KINDS) != 1:
        return "needs one of add, remove, rename, order"
    if ("from" in s or "upload" in s) and "add" not in s:
        return "from and upload go with add"
    if "rename" in s:
        ok = _list(s["rename"]) and all(isinstance(f, dict) and set(f) == {"name", "visible_name"} and _text(f["name"])
                                        and file_name(f["visible_name"]) for f in s["rename"])
        return None if ok and len({f["name"] for f in s["rename"]}) == len(s["rename"]) else \
            "rename must be a list of {name, visible_name}: a stored file name, once, and its new name"
    if "order" in s:
        ok = _list(s["order"]) and all(_text(n) for n in s["order"])
        return None if ok and len(set(s["order"])) == len(s["order"]) else \
            "order must be a list of 1 to %d stored file names, each once" % MAX_STEPS
    if "remove" in s:
        return None if _list(s["remove"]) and all(_text(n) for n in s["remove"]) else \
            "remove must be a list of 1 to %d stored file names" % MAX_STEPS
    if not _list(s["add"]) or not all(isinstance(f, dict) and _text(f.get("name")) for f in s["add"]):
        return "add must be a list of 1 to %d files, each with its stored name" % MAX_STEPS
    if "upload" in s:
        return None if s["upload"] is True and "from" not in s else \
            "upload must be true and stands instead of from: the files were attached in the chat"
    src = s.get("from")
    if not isinstance(src, dict) or number(src.get("tableId")) is None or number(src.get("rowId")) is None \
            or not _text(src.get("field")):
        return "from must be {tableId, rowId, field}: the record the files are in"
    return None


def reason(kind, target, payload):
    """Why `target.files` of an op cannot be read, or None."""
    if kind != "row.update":
        return "target.files goes with row.update only"
    if number(target.get("tableId")) is None or number(target.get("rowId")) is None or not isinstance(payload, dict):
        return "target.files needs target.tableId, target.rowId and an object payload"
    if not _list(target["files"]):
        return "target.files must be a list of 1 to %d steps" % MAX_STEPS
    for i, s in enumerate(target["files"]):
        why = _step_reason(s, payload)
        if why:
            return "target.files[%d]: %s" % (i, why)
    return None


def check(kind, target, payload, where):
    """validate_op's question: OpError (a 422) with the reason."""
    from .proposal import OpError
    why = reason(kind, target, payload)
    if why:
        raise OpError("%s: %s" % (where, why))
