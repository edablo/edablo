# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/template_dates.py -- T2593 E5: "Move dates to this week".
#
# The sample data of a template is written around the day it was added. Weeks later the
# calendar is empty and everything is overdue. This moves the dates of the sample rows,
# and only of those (by id), by WHOLE WEEKS: a Tuesday stays a Tuesday, so nobody works
# on a Sunday afterwards. A field marked "shift": "month" (first days of months, for
# monthly figures) moves by whole months; "shift": false stays.
#
# A MOVE MUST NOT HAPPEN TWICE. The new values are written into the state file before
# they are sent, so a move that was cut off sends the same values again and goes on.
import calendar
import datetime
from zoneinfo import ZoneInfo

from . import app_template_apply as applier

CHUNK = 200
UTC = datetime.timezone.utc


def date_fields(plan, table_ids, field_ids):
    """{table id: {field id: "week" | "month"}} for the record of an apply."""
    out = {}
    for t in plan['tables']:
        found = {str(field_ids[(t['key'], f['key'])]): f['shift'] for f in t['fields']
                 if f['type'] == 'date' and f['shift']}
        if found:
            out[str(table_ids[t['key']])] = found
    return out


def _zone(name):
    return ZoneInfo(name) if name else UTC


def weeks_behind(record, today=None):
    """How many weeks the sample dates lag; 0 = this week, or nothing to move."""
    if not record.get('anchor') or not record.get('dateFields'):
        return 0
    if not any(record.get('sampleRows', {}).get(t) for t in record['dateFields']):
        return 0
    today = today or datetime.datetime.now(_zone(record.get('tz'))).date()
    at = datetime.date.fromisoformat(record['anchor'])
    return ((today - datetime.timedelta(today.weekday())) - (at - datetime.timedelta(at.weekday()))).days // 7


def _moved(day, kind, weeks, months):
    if kind == 'week':
        return day + datetime.timedelta(weeks=weeks)
    n = day.year * 12 + day.month - 1 + months
    year, month = divmod(n, 12)
    return day.replace(year=year, month=month + 1, day=min(day.day, calendar.monthrange(year, month + 1)[1]))


def shift(value, kind, weeks, months, zone):
    """One stored value, moved; None = not a date (the field was changed since).
    A moment keeps its hour on the wall, also over the change to summer time."""
    text = str(value or '')
    try:
        if len(text) == 10:
            return _moved(datetime.date.fromisoformat(text), kind, weeks, months).isoformat()
        at = datetime.datetime.fromisoformat(text.replace('Z', '+00:00'))
    except ValueError:
        return None
    wall = (at if at.tzinfo else at.replace(tzinfo=UTC)).astimezone(zone).replace(tzinfo=None)
    return _moved(wall, kind, weeks, months).replace(tzinfo=zone).astimezone(UTC).replace(tzinfo=None).isoformat() + 'Z'


def move(tenant_id, ops, apply_id, job=None, today=None):
    """Move one apply's sample dates to this week -> {rows, weeks}. Caller holds the lock."""
    state = applier.load_state(tenant_id)
    record = next((a for a in state['applied'] if a.get('id') == apply_id), None)
    if record is None:
        raise ValueError('This template is no longer known here')
    zone = _zone(record.get('tz'))
    mv = record.get('move')                     # one that was cut off is finished first
    if not mv:
        weeks = weeks_behind(record, today)
        if not weeks:
            return {'rows': 0, 'weeks': 0}
        at = datetime.date.fromisoformat(record['anchor'])
        to = at + datetime.timedelta(weeks=weeks)
        mv = record['move'] = {'to': to.isoformat(), 'weeks': weeks, 'done': {}, 'pending': None,
                               'months': (to.year - at.year) * 12 + to.month - at.month}
    total = sum(len(record['sampleRows'].get(t) or []) for t in record['dateFields'])

    def save():
        state['moving'] = {'job': job, 'progress': {'step': 'move', 'done': sum(mv['done'].values()), 'total': total}}
        applier.save_state(tenant_id, state)

    save()
    for tid, kinds in record['dateFields'].items():
        ids = record['sampleRows'].get(tid) or []
        if not ids or not ops.table_alive(tenant_id, int(tid)):
            continue
        alive = set(ops.date_field_ids(int(tid)))
        fids = [int(f) for f in kinds if int(f) in alive]
        while fids and mv['done'].get(tid, 0) < len(ids):
            at = mv['done'].get(tid, 0)
            chunk = [int(i) for i in ids[at:at + CHUNK]]
            now = ops.read_rows(int(tid), chunk, fids)      # rows deleted by hand are not in it
            if mv['pending'] is None:
                items = []
                for rid, row in now.items():
                    new = {f'field_{f}': shift(v, kinds[str(f)], mv['weeks'], mv['months'], zone)
                           for f, v in row.items() if v}
                    new = {k: v for k, v in new.items() if v}
                    if new:
                        items.append({'id': rid, **new})
                mv['pending'] = items
                save()
            items = [i for i in mv['pending'] if i['id'] in now]
            if items:
                ops.update_rows(int(tid), items)
            mv['done'][tid] = at + len(chunk)
            mv['pending'] = None
            save()
    record['anchor'] = mv['to']
    record.pop('move')
    state.pop('moving', None)
    applier.save_state(tenant_id, state)
    return {'rows': sum(mv['done'].values()), 'weeks': mv['weeks']}
