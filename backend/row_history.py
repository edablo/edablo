# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/row_history.py
# T1980: Baserow's own row history (database_rowhistory) as a second source for
# the record "Revision history".
#
# panel.audit_log sees only what passes through log_change() in this backend.
# Measured 2026-10-22 on northwind offer 20261022-0124 (table 865, row 108): 63
# rowhistory entries against 2 audit entries -- every link change made in the
# panel (router_links never logs), every n8n write (straight to Baserow) and
# every assistant write were invisible. The maintainer's decision the same day: the
# timeline MERGES both sources instead of routing every writer through log_change.
#
# Pure functions (no I/O) except read_row_history, so the shape and the
# deduplication are unit-testable (backend/scripts/test_row_history.py).
#
# Shape produced = the audit entry shape the widget already renders
# ({id, ts, actor, action, changes, source}), so redaction (router_audit.
# _redact_changes, keyed by field_XXXX -- the same keys rowhistory uses) and the
# value formatter (utils/historyValue.js) apply unchanged.

import re
from bisect import bisect_left, bisect_right

# A record's whole history is read at once and paginated in Python: measured on
# northwind 2026-10-22, p99.9 = 219 entries per row and the maximum 3219, so exact
# dedup + exact totals cost one indexed read
# (database_ro_table_i_5044cd_idx: table_id, row_id, action_timestamp DESC).
MAX_ROWS = 5000

# A panel write lands in BOTH sources: Baserow stamps its row first, log_change
# runs after the PATCH returns. Measured gap on a matched pair: <1 s
# (audit 83753 vs rowhistory 938842); 5 s leaves room for a slow request.
DEDUP_WINDOW_S = 5.0

_ACTION = {
    'create_row': 'create', 'create_rows': 'create',
    'delete_row': 'delete', 'delete_rows': 'delete',
    'update_rows': 'update', 'update_row': 'update',
    'restore_from_trash': 'restore',
}

# Baserow users that are machines, not people. Matched on the display name
# because that is all rowhistory carries besides an opaque id.
_AUTOMATION_RE = re.compile(r'\b(n8n|automation|bot)\b', re.IGNORECASE)


def is_automation(user_name):
    return bool(_AUTOMATION_RE.search(str(user_name or '')))


def _options(meta):
    opts = (meta or {}).get('select_options') or {}
    return opts if isinstance(opts, dict) else {}


def _linked(meta):
    rows = (meta or {}).get('linked_rows') or {}
    return rows if isinstance(rows, dict) else {}


def _opt(opts, oid):
    o = opts.get(str(oid))
    if isinstance(o, dict):
        return {'id': oid, 'value': o.get('value')}
    return {'id': oid, 'value': '#%s' % oid}


def _link_label(rows, rid):
    r = rows.get(str(rid))
    if isinstance(r, dict) and r.get('value') not in (None, ''):
        return str(r.get('value'))
    return '#%s' % rid


def _ids(v):
    """A link/multi-select value as a list of ids. Baserow writes ids, but an
    older payload may carry {id, value} objects -- accept both."""
    if not isinstance(v, list):
        return []
    out = []
    for i in v:
        if isinstance(i, dict):
            i = i.get('id')
        if i is not None:
            out.append(i)
    return out


def normalize_change(meta, old, new):
    """One field's before/after as the {old, new} the widget renders.

    single/multiple select: option id(s) -> {id, value} with the option label.
    link_row: id lists -> [{id, value}] labelled from fields_metadata.linked_rows,
              plus `added` / `removed` label lists, because a link change read
              as two full lists hides which row actually moved.
    everything else (text, number, date, boolean, file objects) passes through;
    utils/historyValue.js already formats files by visible_name.
    """
    ftype = (meta or {}).get('type')
    if ftype == 'single_select':
        opts = _options(meta)
        return {'old': None if old is None else _opt(opts, old),
                'new': None if new is None else _opt(opts, new)}
    if ftype == 'multiple_select':
        opts = _options(meta)
        return {'old': [_opt(opts, i) for i in _ids(old)],
                'new': [_opt(opts, i) for i in _ids(new)]}
    if ftype == 'link_row':
        rows = _linked(meta)
        o, n = _ids(old), _ids(new)
        so, sn = set(map(str, o)), set(map(str, n))
        return {
            'old': [{'id': i, 'value': _link_label(rows, i)} for i in o],
            'new': [{'id': i, 'value': _link_label(rows, i)} for i in n],
            'added':   [_link_label(rows, i) for i in n if str(i) not in so],
            'removed': [_link_label(rows, i) for i in o if str(i) not in sn],
        }
    return {'old': old, 'new': new}


def entry_from_row(r):
    """One database_rowhistory row -> an audit-shaped timeline entry.

    r = (id, action_timestamp, user_name, action_type, before, after, metadata).
    create/delete carry no field payload: the audit side keeps the row snapshot
    for those, and a rowhistory create would otherwise dump every field of the
    new row into the timeline."""
    hid, ts, user_name, action_type, before, after, meta = r
    action = _ACTION.get(action_type, action_type)
    changes = {}
    if action == 'update':
        before = before if isinstance(before, dict) else {}
        after = after if isinstance(after, dict) else {}
        meta = meta if isinstance(meta, dict) else {}
        for key in sorted(set(before) | set(after)):
            changes[key] = normalize_change(meta.get(key), before.get(key), after.get(key))
    return {
        'id':         'h%s' % hid,
        'ts':         ts,
        'actor':      user_name,
        'action':     action,
        'changes':    changes,
        'source':     'baserow',
        'automation': is_automation(user_name),
    }


def _epoch(ts):
    try:
        return ts.timestamp()
    except AttributeError:
        return None


def _audit_keys(changes, title_to_key):
    """Field keys an audit entry touched, as field_XXXX (legacy title keys are
    mapped through the CURRENT titles -- best effort, same as redaction)."""
    keys = set()
    if not isinstance(changes, dict):
        return keys
    for k in changes:
        if k in ('row', '__pruned__', '__origin__', '__button__', 'duplicated_from'):   # __origin__: T2071 provenance, not a field
            continue
        keys.add(k if k.startswith('field_') else title_to_key.get(k, k))
    return keys


def merge(audit_entries, history_entries, title_to_key=None):
    """Audit entries + rowhistory entries, newest first, with every panel write
    shown ONCE.

    The audit entry wins a duplicate: it names the person by login (resolved to
    name + photo by the widget) and is the record the panel itself wrote. A
    rowhistory update is dropped field by field -- a field the audit entry within
    DEDUP_WINDOW_S already reports goes, a field it does not (a link changed in
    the same request) stays. A rowhistory create/delete/restore goes when an
    audit entry of the same action sits inside the window.

    Both inputs carry datetime `ts`; the caller serialises afterwards."""
    title_to_key = title_to_key or {}
    audit = [(e, _epoch(e['ts']), _audit_keys(e.get('changes'), title_to_key))
             for e in audit_entries]
    out = [e for e, _, _ in audit]
    timed = sorted((a for a in audit if a[1] is not None), key=lambda a: a[1])
    times = [a[1] for a in timed]
    for h in history_entries:
        t = _epoch(h['ts'])
        near = [] if t is None else [
            (e, keys) for e, _at, keys in timed[bisect_left(times, t - DEDUP_WINDOW_S):
                                                bisect_right(times, t + DEDUP_WINDOW_S)]]
        if h['action'] == 'update':
            covered = set()
            for e, keys in near:
                if e.get('action') == 'update':
                    covered |= keys
            rest = {k: v for k, v in h['changes'].items() if k not in covered}
            if not rest:
                continue
            h = dict(h, changes=rest)
        elif any(e.get('action') == h['action'] for e, _ in near):
            continue
        out.append(h)
    out.sort(key=lambda e: (_epoch(e['ts']) or 0), reverse=True)
    return out


def only_known_fields(history_entries, field_titles):
    """Drop rowhistory changes for fields absent from the live schema (trashed or
    deleted). Their field_meta is gone, so nothing can say whether the caller may
    see them -- dropping is the only answer that cannot leak. An update left with
    no field is dropped whole; create/delete/restore carry no fields and stay."""
    out = []
    for h in history_entries:
        if h['action'] != 'update':
            out.append(h)
            continue
        rest = {k: v for k, v in h['changes'].items() if k in field_titles}
        if rest:
            out.append(dict(h, changes=rest))
    return out


# T2704: the text one source may bring into memory for one record, newest first. Ordinary
# records hold a few MB at most.
MAX_BYTES = 32 * 1024 * 1024


def read_row_history(cur, table_id, row_id, limit=MAX_ROWS):
    """The record's rowhistory, newest first, as timeline entries. A Baserow
    without the table (or a role without SELECT on it) answers with the audit
    side alone -- the caller logs; the panel's own history must not go dark
    because the second source did."""
    cur.execute(
        """
        SELECT id, action_timestamp, user_name, action_type,
               before_values, after_values, fields_metadata
        FROM (SELECT h.*, octet_length(concat(before_values, after_values, fields_metadata)) AS size,
                     sum(octet_length(concat(before_values, after_values, fields_metadata)))
                         OVER (ORDER BY action_timestamp DESC, id DESC) AS upto
              FROM (SELECT * FROM database_rowhistory
                    WHERE table_id=%s AND row_id=%s
                    ORDER BY action_timestamp DESC, id DESC
                    LIMIT %s) h) sized
        WHERE upto - size < %s
        ORDER BY action_timestamp DESC, id DESC
        """,
        (table_id, row_id, limit, MAX_BYTES),
    )
    return [entry_from_row(r) for r in cur.fetchall()]


__all__ = ['merge', 'only_known_fields', 'read_row_history', 'entry_from_row', 'normalize_change',
           'is_automation', 'MAX_ROWS', 'DEDUP_WINDOW_S']
