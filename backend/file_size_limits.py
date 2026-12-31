# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/file_size_limits.py -- T2705, T2713: the limits of a file field
# (field_meta maxFiles, and maxFileMb / maxTotalMb in MB; absent = no limit of its own).
#
# Judged when a write ADDS a file to a cell: a record already over a limit can
# be opened and have files removed. The size is the stored file's own
# (core_userfile), never a number the caller sent. Called from
# validate.validate_write and from the assistant's file steps.
import re

from .permissions_common import refuse_unreadable

MB = 1024 * 1024
_STORED = re.compile(r"^([A-Za-z0-9]+)_([0-9a-f]{64})\.")


def limits_of(meta):
    """{maxFiles?, maxFileMb?, maxTotalMb?} of one field_meta entry; positive whole numbers only."""
    out = {}
    for key in ("maxFiles", "maxFileMb", "maxTotalMb"):
        v = (meta or {}).get(key)
        if isinstance(v, int) and not isinstance(v, bool) and v >= 1:
            out[key] = v
    return out


def stored_sizes(cur, names):
    """{stored name: bytes} from the file registry."""
    keys = {}
    for n in names:
        m = _STORED.match(n)
        if m:
            keys[(m.group(1), m.group(2))] = n
    if not keys:
        return {}
    cur.execute('SELECT "unique", sha256_hash, size FROM public.core_userfile '
                'WHERE "unique" = ANY(%s) AND sha256_hash = ANY(%s)',
                ([k[0] for k in keys], [k[1] for k in keys]))
    return {keys[(u, h)]: int(s or 0) for u, h, s in cur.fetchall() if (u, h) in keys}


def _mb(size):
    """Bytes as MB for a sentence, rounded UP to one decimal: never reads as inside the limit."""
    tenths = -(-size * 10 // MB)
    return tenths // 10 if tenths % 10 == 0 else tenths / 10


def judge(limits, value, added, sizes):
    """{code, params} when adding `added` (stored names) to make the cell `value`
    ([{name, visible_name?}]) breaks a limit, else None."""
    if not limits or not added:
        return None
    most = limits.get("maxFiles")
    if most and len(value) > most:
        return {"code": "too_many_files", "params": {"total": len(value), "limit": most}}
    one = limits.get("maxFileMb")
    for item in value:
        name = item["name"]
        if one and name in added and sizes.get(name, 0) > one * MB:
            return {"code": "file_too_large",
                    "params": {"name": str(item.get("visible_name") or name),
                               "size": _mb(sizes[name]), "limit": one}}
    top = limits.get("maxTotalMb")
    total = sum(sizes.get(item["name"], 0) for item in value)
    if top and total > top * MB:
        return {"code": "files_total_too_large", "params": {"size": _mb(total), "limit": top}}
    return None


def check(cur, table_id, row_id, cells):
    """`cells` = {field title: (field id, limits, value in list form)} of one row
    write -> {field title: {code, params}}. A file the server copied itself (a
    duplicated record) adds nothing new. An unreadable registry refuses."""
    cells = {t: c for t, c in cells.items() if c[1] and c[2]}
    if not cells:
        return {}
    from .file_cell_guard import _cells_now, _server_made
    try:
        have = _cells_now(cur, int(table_id), row_id, sorted({c[0] for c in cells.values()})) if row_id else {}
        made = _server_made.get() or set()
        errors = {}
        for title, (fid, limits, value) in cells.items():
            added = {i["name"] for i in value} - have.get(fid, set()) - made
            if not added:
                continue
            err = judge(limits, value, added, stored_sizes(cur, [i["name"] for i in value]))
            if err:
                errors[title] = err
        return errors
    except Exception:
        refuse_unreadable("file_size_limits.check", table=table_id, row=row_id)
