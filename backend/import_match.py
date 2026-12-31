# SPDX-License-Identifier: AGPL-3.0-or-later
"""What an import does with rows that already exist (T1166, widened in T2433).

T1166 gave bulk-create one key column and one behaviour (update a match, insert
the rest). T2433 adds two modes and lets the import window ASK before it writes:
which rows of the file are already in the table, and what those rows hold now,
so that undo can put the old values back. The checks are the same for the
question and for the write, which is why they live here and not in either
endpoint: a preview that accepts a file the import then refuses is worse than no
preview.
"""
from fastapi import HTTPException

from . import sql_ident as _sid
from . import upsert as _ups
from .baserow_rows_common import _require_rows_in_scope
from .pg import pg_connect
from .schema_lookup import field_catalog, link_meta_many

# upsert = update a match, insert the rest (T1166, and the default for a caller
# that names only a key); update = matches only; create = new rows only.
MODES = ("upsert", "update", "create")
_SNAPSHOT_CHUNK = 500


def norm_mode(raw, has_key):
    """The import mode of a request, or 422. A mode without a key column is
    refused rather than ignored: "only update existing" read as a plain append
    would insert every row the caller asked not to insert."""
    mode = str(raw or "").strip() or "upsert"
    if mode not in MODES:
        raise HTTPException(status_code=422, detail="importMode must be one of: " + ", ".join(MODES))
    if mode != "upsert" and not has_key:
        raise HTTPException(status_code=422, detail="Choose the column to match rows on first.")
    return mode


def skips(mode, hit):
    """True when a row is deliberately left out. `hit` is the list of matching
    row ids, or None/[] when nothing matched."""
    return (mode == "update" and not hit) or (mode == "create" and bool(hit))


def write_matched(current, tid, matched, links, updated, failures):
    """T2728: the update half of one chunk, [(index in the file, row id, values)], in one
    write; every row still has its own checks, history and failure. True = no answer came:
    the caller ends the run, as after new rows without an answer (T2605)."""
    from . import row_batch
    from .bulk_outcome import ROW_UNKNOWN, not_sent
    # slot=False: the import holds the heavy write slot for its whole run.
    rows, stopped = row_batch.write_rows(tid, [(rid, values) for _i, rid, values in matched], current, links=links, slot=False)
    left = []
    for (idx, rid, _v), r in zip(matched, rows):
        if r["status"] == "ok":
            updated.append(rid)
        elif r["status"] == "refused":
            failures.append({"index": idx, "msg": r["detail"] if isinstance(r["detail"], str) else str(r["detail"])})
        elif r["status"] == "unknown":
            failures.insert(0, {"index": idx, "msg": ROW_UNKNOWN, "unknown": True})   # first: the list may be cut
        else:
            left.append(idx)
    not_sent(failures, left)
    return stopped == "unknown"


def ambiguity(key_map, title):
    """The refusal for keys the TABLE already holds more than once, or None.
    There is no single row to update, and picking one would silently write into
    an arbitrary record."""
    dup_keys = sorted(k for k, v in key_map.items() if len(v) > 1)
    if not dup_keys:
        return None
    shown = ", ".join(dup_keys[:5]) + (" ..." if len(dup_keys) > 5 else "")
    return (f'The table already has more than one row for these "{title}" '
            f"values: {shown}. Fix those duplicates first - nothing was imported.")


def preflight(tid, key_fid, current, rows=None, values=None, numbers=None, fold=False):
    """Every verdict on the WHOLE file that a key column brings with it, raised
    in front of the person who started the import (T1166, T1764).

    Pass `rows` (dicts keyed by field title) or the bare key `values`. `numbers`
    are the sheet rows to name in a message; without them the position counts.
    `fold` ignores letter case, in the file and in the table alike.
    Returns (field, {normalized key -> [row id, ...]}, values)."""
    fld = _ups.resolve_key_field(tid, key_fid)
    if fld is _ups.REFUSE:
        raise HTTPException(status_code=503,
            detail="Could not read the table schema. Nothing was imported; try again.")
    if fld is None:
        raise HTTPException(status_code=422,
            detail="That column cannot be used to match rows. Pick a text, number, "
                   "email, URL or phone column, or import without matching.")
    title = fld.get("title")
    if values is None:
        values = [r.get(title) if isinstance(r, dict) else None for r in (rows or [])]

    def _no(i):
        return numbers[i] if numbers and i < len(numbers) else i + 1

    seen, dupes = {}, []
    for i, raw in enumerate(values):
        nv = _ups.norm_value(fld.get("model"), raw, fold)
        if nv is None:
            continue          # a blank key is a plain insert, never a match
        if nv in seen:
            dupes.append((nv, seen[nv], i))
        else:
            seen[nv] = i
    if dupes:
        # "Last one wins" is the silent outcome T1166 names as the worst
        # available: the file itself is ambiguous, so say which value and
        # which rows, and import nothing.
        shown = "; ".join(f'"{v}" (rows {_no(a)} and {_no(b)})' for v, a, b in dupes[:5])
        raise HTTPException(status_code=422,
            detail=f'The file has the same "{title}" more than once: {shown}'
                   + (" and more" if len(dupes) > 5 else "")
                   + ". Nothing was imported - remove the repeats and try again.")
    # T1764 (the maintainer, 2026-09-19): a key landing on a row the caller may not see.
    # The message states the collision and the key the caller typed; never the
    # row it hit.
    found = _ups.match_ids_bulk(tid, fld, values, current=current, fold=fold)
    if found is _ups.REFUSE:
        raise HTTPException(status_code=503,
            detail="Could not read the key column. Nothing was imported; try again.")
    out = sorted(k for k, v in found.items() if v is _ups.OUT_OF_SCOPE)
    if out:
        raise HTTPException(status_code=422,
            detail=f'A record with this "{title}" already exists outside the rows you '
                   f'can see: {", ".join(out[:5])}'
                   + (" and more" if len(out) > 5 else "")
                   + ". Nothing was imported.")
    return fld, found, values


def matched_ids(fld, found, values, fold=False):
    """One entry per value: the id of the row it matches, or None."""
    out = []
    for raw in values:
        hit = found.get(_ups.norm_value(fld.get("model"), raw, fold) or "")
        out.append(hit[0] if hit else None)
    return out


def snapshot(tid, ids, titles, current):
    """{row id: {title: value}} in the shape bulk-patch WRITES, so undo can send
    it straight back. Not the grid's read shape: that one carries option labels
    and floats, and a label is not an identity.

    The caller owns the field gate; the row boundary is checked here, because
    this hands out row content. Raises on a failed read: a snapshot with holes
    would restore holes."""
    ids = sorted({int(i) for i in ids if i is not None})
    out = {i: {} for i in ids}
    if not ids or not titles:
        return out
    _require_rows_in_scope(current, tid, ids)
    conn = pg_connect()
    try:
        cur = conn.cursor()
        by_name = {name: (fid, model) for fid, name, model in field_catalog(cur, tid)}
        wanted = [(t, *by_name[t]) for t in titles if t in by_name]
        plain = [(t, fid, m) for t, fid, m in wanted
                 if m not in ("linkrowfield", "multipleselectfield", "multiplecollaboratorsfield")]
        links = {fid: t for t, fid, m in wanted if m == "linkrowfield"}
        multi = {fid: t for t, fid, m in wanted if m == "multipleselectfield"}
        people = {fid: t for t, fid, m in wanted if m == "multiplecollaboratorsfield"}   # T2579
        # A number travels as text: to_json would hand it over as a float.
        exprs = [f'"{_sid.col(fid)}"::text' if m == "numberfield" else f'to_json("{_sid.col(fid)}")'
                 for _t, fid, m in plain]
        pairs = []   # (title, table, source column, target column, linked table or None)
        if links:
            meta = link_meta_many(cur, list(links))
            for fid, title in links.items():
                rtid, rel_id, related_fid = meta[fid][:3]
                src, dst = _sid.link_relation_cols(tid, rtid, fid, related_fid)
                pairs.append((title, _sid.rel(rel_id), src, dst, rtid))
        for fid, title in multi.items():
            pairs.append((title, _sid.mselect(fid), *_sid.mselect_cols(fid, tid), None))
        for fid, title in people.items():
            pairs.append((title, _sid.mcollab(fid), *_sid.mcollab_cols(fid, tid), None))
        for start in range(0, len(ids), _SNAPSHOT_CHUNK):
            part = ids[start:start + _SNAPSHOT_CHUNK]
            if plain:
                cur.execute(f'SELECT id, {", ".join(exprs)} FROM {_sid.tbl(tid)} '
                            "WHERE trashed = false AND id = ANY(%s)", (part,))
                for rid, *vals in cur.fetchall():
                    out[rid].update({p[0]: v for p, v in zip(plain, vals)})
            for title, table, src, dst, linked in pairs:
                for rid in part:
                    out[rid][title] = []
                # T2579: a link to a record in the trash is not shown (T1156) and is refused
                # when it is written, so it is no part of what an undo sends.
                live = f' AND EXISTS (SELECT 1 FROM {_sid.tbl(linked)} ch WHERE ch.id = "{dst}" AND NOT ch.trashed)' \
                    if linked else ""
                cur.execute(f'SELECT "{src}", "{dst}" FROM "{table}" '
                            f'WHERE "{src}" = ANY(%s){live} ORDER BY id', (part,))
                for rid, target in cur.fetchall():
                    out[rid][title].append(target)
        return out
    finally:
        conn.close()
