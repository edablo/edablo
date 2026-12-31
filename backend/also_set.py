# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/also_set.py -- T2602: "Also set in linked records".
#
# One press or one submit that concerns two records: a machine is handed over, and
# its booking becomes Out. A set-values button (action.alsoSet) and a record form
# (form.alsoSet) may name values for the records their record links to:
#
#   {"field_<link field>": {"field_<field there>": value, ...}, ...}
#
# `value` is what a set-values button may write: a plain value or
# {"mode": "dynamic", "src": ...}. Absent or empty = nothing happens, as before.
#
# TRUST. The setting is read from the stored button or form, never from a request.
# The person who clicks needs the same rights as for editing those records by hand:
# resolve() runs the table, row, field and value gates of an ordinary row edit, for
# EVERY linked record, BEFORE anything is written. One refusal refuses the whole
# press. The writes themselves use the ordinary row edit (audit, live updates).
import json

from fastapi import HTTPException

CAP = 50        # linked records of one press; more is a bulk job, not a side effect


def _fid(key):
    text = str(key).replace('field_', '')
    return int(text) if text.isdigit() else None


def has(config):
    also = (config or {}).get('alsoSet')
    return isinstance(also, dict) and any(isinstance(v, dict) and v for v in also.values())


def _ids(cell):
    """Row ids of a link value: [{'id': 3, ..}] as read, [3] as a form sends it."""
    out = []
    for item in cell if isinstance(cell, list) else []:
        item = item.get('id') if isinstance(item, dict) else item
        if str(item).isdigit():
            out.append(int(item))
    return list(dict.fromkeys(out))


def _check(user, tid, row_id, values):
    """The gates of an ordinary row edit, without the edit."""
    from .baserow_rows_common import _reject_hidden_write, _require_rows_in_scope, _require_table_reach
    from .permissions import gate_roles
    from .validate import validate_write
    _require_table_reach(user, tid)
    _require_rows_in_scope(user, tid, [row_id])
    _reject_hidden_write(user, None, None, tid, list(values))
    problem = validate_write(tid, values, user.get('tenant_id'), row_id, roles=gate_roles(user), current=user)
    if problem:
        raise HTTPException(status_code=422, detail=problem)


def resolve(also, table_id, row, user, right=False):
    """[{tableId, rowId, values}] of the linked records, every one of them checked.
    `row` is the record itself, keyed by field title. `right` (T2700): a button of the
    rule "who may press may do all of it" asks, so the roles of the fields do not matter;
    write() must then be given the same answer."""
    if not right:
        out = targets(also, table_id, row, user)
        for t in out:
            _check(user, int(t['tableId']), t['rowId'], t['values'])
        return out
    from . import button_press
    out = targets(also, table_id, row, user, reader=button_press.whole_row)
    for t in out:
        button_press.seen(user, t['tableId'], [t['rowId']])
    button_press.judge_all(user, out)
    return out


def targets(also, table_id, row, user, reader=None):
    """resolve() without the checks: which records, which values. `reader(table, row, user)`
    reads a linked record for a value computed from it (default: as the person sees it).
    A record reached through two link fields stands here ONCE, with the values of both; for
    one field named twice the later link wins."""
    from .action_dynamic_values import _resolve_dynamic_value, base_value
    from .pg import pg_connect
    from .schema_lookup import field_catalog, link_meta
    from .tenant_context import require_table_in_tenant
    conn = pg_connect()
    try:
        cur = conn.cursor()
        here = {fid: name for fid, name, _m in field_catalog(cur, int(table_id))}
        plan = []
        for via, values in also.items():
            if not isinstance(values, dict) or not values:
                continue
            fid = _fid(via)
            meta = link_meta(cur, fid) if fid in here else None
            there = {f: name for f, name, _m in field_catalog(cur, meta[0])} if meta else {}
            if not meta or any(_fid(k) not in there for k in values):
                raise HTTPException(status_code=422, detail='This also changes a linked record, but the link or '
                                                            'a field there no longer exists. Nothing was changed.')
            plan.append((meta[0], here[fid], {there[_fid(k)]: v for k, v in values.items()}, there))
    finally:
        conn.close()
    out = {}
    for target, title, values, there in plan:
        ids = _ids((row or {}).get(title))
        if len(ids) > CAP:
            raise HTTPException(status_code=422, detail=f'More than {CAP} linked records. Nothing was changed.')
        if ids:
            require_table_in_tenant(target, user.get('tenant_id'))
        for rid in ids:
            now = {}
            if any(isinstance(v, dict) for v in values.values()):
                now = (reader or read)(target, rid, user)
            new = {t: _resolve_dynamic_value(v, user, base_value(v, t, now, there)) for t, v in values.items()}
            out.setdefault((int(target), rid), {'tableId': str(target), 'rowId': rid, 'values': {}})['values'].update(new)
    return list(out.values())


def read(table_id, row_id, user):
    """One record through the ordinary scoped read."""
    from .router_baserow import get_table_record
    resp = get_table_record(table_id=str(table_id), row_id=row_id, pageId=None, widgetId=None, current=user)
    body = resp.body
    return json.loads(body.decode('utf-8') if isinstance(body, (bytes, bytearray)) else body)


def write(targets, user, right=None):
    """Write what resolve() returned. True when every record was changed. The record of
    the form exists by now, so a failure is REPORTED: an error would invite a second
    submit, and with it a duplicate."""
    from .observability.swallow import swallow
    from .link_targets import SERVER
    from . import row_batch
    done = True
    if right:   # T2700: `right` = the name of the button that opened the form
        from .button_press import Right
        right = Right({(t['tableId'], t['rowId']): t['values'] for t in targets}, right)
    tables = {}
    for t in targets:
        tables.setdefault(int(t['tableId']), []).append((t['rowId'], t['values']))
    for tid, rows in tables.items():   # T2728: the records of one table in one write
        try:
            answers, _stopped = row_batch.write_rows(tid, rows, user, links=SERVER, press=right)   # T2673: stored settings, not input
            done = done and all(a['status'] == 'ok' for a in answers)
        except Exception:
            swallow('also_set.write', table_id=tid, rows=len(rows))
            done = False
    return done


def after_submit(response, targets, user, right=None):
    """The answer of a form submit, after the linked records were written."""
    if not targets or getattr(response, 'status_code', 200) >= 400:
        return response
    if write(targets, user, right):
        return response
    from fastapi.responses import JSONResponse
    body = json.loads(response.body) if hasattr(response, 'body') else dict(response)
    return JSONResponse({**body, 'linkedFailed': True})


def problems(also, where):
    """Shape problems of a stored setting, for the checks at save."""
    if also is None:
        return []
    if not isinstance(also, dict):
        return [f'{where}: alsoSet must be an object {{link field: {{field: value}}}}']
    return [f'{where}: alsoSet.{k} must be an object {{field: value}} under a link field'
            for k, v in also.items() if _fid(k) is None or not isinstance(v, dict) or any(_fid(f) is None for f in v)]


def form_problems(cfg):
    forms = cfg.get('forms') if isinstance(cfg, dict) else None
    return [p for i, f in enumerate(forms if isinstance(forms, list) else []) if isinstance(f, dict)
            for p in problems(f.get('alsoSet'), f"form '{f.get('formId') or i}'")]
