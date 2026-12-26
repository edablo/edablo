# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/action_dynamic_values.py -- the DYNAMIC values a set-values button may write.
#
# T2009: moved out of router_actions.py (file-size cap, 900 lines) when the
# calendar sources tomorrow / nextMonday / firstOfNextMonth were added. The
# seam is real: this block reads nothing from router_actions -- only the
# clock, the session (`current`) and baserow_client._acting_login -- and
# router_actions re-imports the three names, so callers and tests that import
# them from router_actions keep working.
#
# ⚠ frontend/scripts/check_setvalues_sources.cjs reads _DYNAMIC_SOURCES and the
# resolver branches from THIS file and compares them with SetValuesFields.jsx.

from fastapi import HTTPException
from datetime import datetime as _dt          # T1528: {today}/{now} dynamic values


# T1528: the DYNAMIC value sources a set-values button may use.
#
# Deliberately the SAME vocabulary the record form already speaks
# (router_recordform: mode 'dynamic' + src 'today'/'now'/'currentUser'), not a
# second one. The ticket asked for "tokeny {dzis}/{ja}"; that named the
# capability, not the encoding, and the panel already had an encoding for
# exactly this. Two spellings of one idea is the duplication the project rule
# forbids -- and worse here than usual, because a designer meets both screens.
_DYNAMIC_SOURCES = ('today', 'tomorrow', 'nextMonday', 'inOneWeek', 'firstOfNextMonth', 'inOneMonth',
                    'nextFridayAfterValue', 'oneWeekAfterValue', 'twoWeeksAfterValue', 'fourWeeksAfterValue',
                    'otherField', 'now', 'currentUser')

# T2035: the one source that reads the RECORD, not only the clock. "Extend to the
# next Friday" pressed on Monday must not SHORTEN a diet that already ends next
# week, so the base is max(today, the field's current value). Callers that resolve
# it must pass the target field's current value (router_actions reads the row
# through the ordinary scoped read, get_table_record).
# T2607: the same for whole weeks ("extend by 2 weeks"): a weekday stays that weekday.
VALUE_SOURCES = ('nextFridayAfterValue', 'oneWeekAfterValue', 'twoWeeksAfterValue', 'fourWeeksAfterValue', 'otherField')


def base_value(val, title, row, titles):
    """The value of the record a source counts from: the field it writes, or for
    `otherField` (T2624: "paid" takes "amount") the field it names. `row` comes from the
    scoped read, so a field hidden from the person who presses is not in it: refused,
    never copied and never written as empty. `titles` = {field id: title}."""
    if not (isinstance(val, dict) and val.get('src') == 'otherField'):
        return row.get(title)
    fid = str(val.get('field') or '').replace('field_', '')
    source = titles.get(int(fid)) if fid.isdigit() else None
    if source is None or source not in row:
        raise HTTPException(status_code=422, detail='This button copies the value of a field that is no longer '
                                                    'in the table, or that you cannot see. Nothing was changed.')
    return row[source]


def _weeks_after_value(current_value, weeks, today):
    """`weeks` after max(today, the field's date): an order that is already over is
    extended from today, never into the past."""
    from datetime import timedelta as _td
    cur = _value_date(current_value)
    return (max(cur or today, today) + _td(days=7 * weeks)).strftime('%Y-%m-%d')


def _next_weekday_after(base, weekday):
    """The first `weekday` (Mon=0..Sun=6) STRICTLY after `base` (a date): on that
    weekday itself it is a week later -- pressing "next Friday" on a record that
    already ends on Friday moves it by seven days."""
    from datetime import timedelta as _td
    return base + _td(days=(weekday - base.weekday() - 1) % 7 + 1)


def _value_date(v):
    """A Date cell as a date, or None (empty, or not a YYYY-MM-DD prefix)."""
    s = str(v or '').strip()[:10]
    try:
        return _dt.strptime(s, '%Y-%m-%d').date()
    except ValueError:
        return None


def _relative_ymd(which, today):
    """T2009: the calendar sources, as a pure function of `today` (a date).

    the maintainer 2026-10-23: plain calendar dates -- no working days, no holidays, no
    time of day (a postponed task comes back at midnight through the table's own
    formula, so the hour would mean nothing). Kept pure so the test can pin the
    edges (Monday, Sunday, December, end of month) without touching the clock.

      tomorrow         today + 1 day
      nextMonday       the first Monday AFTER today (on a Monday: a week later,
                       because "postpone to next week" pressed on Monday must move)
      firstOfNextMonth day 1 of the following month (December -> January)
      inOneWeek        today + 7 days
      inOneMonth       the same day next month; a day the next month does not
                       have falls back to its last day (31.01 -> 28/29.02)
    """
    # The parameter is NOT named `src` on purpose: check_setvalues_sources.cjs
    # reads every equality test on `src` as a resolver branch, and these would
    # be counted twice.
    from datetime import timedelta as _td
    if which == 'tomorrow':
        d = today + _td(days=1)
    elif which == 'nextMonday':
        d = today + _td(days=7 - today.weekday())
    elif which == 'firstOfNextMonth':
        d = today.replace(year=today.year + today.month // 12, month=today.month % 12 + 1, day=1)
    elif which == 'inOneWeek':
        d = today + _td(days=7)
    elif which == 'inOneMonth':
        import calendar as _cal
        y, m = today.year + today.month // 12, today.month % 12 + 1
        d = today.replace(year=y, month=m, day=min(today.day, _cal.monthrange(y, m)[1]))
    else:
        raise ValueError('not a calendar source: %r' % (which,))
    return d.strftime('%Y-%m-%d')


def _resolve_dynamic_value(val, current, current_value=None):
    """A literal passes through; a {mode:'dynamic', src:...} is resolved HERE.

    `currentUser` is the reason this runs server-side and can never move. The
    client is already not trusted with the action's internals (`values` comes
    from the server-resolved button, never from the request body), and identity
    is the sharpest case of that rule: resolved on the client, "me" stops being
    a token and becomes whichever user the caller names. It is read off the
    SESSION the dependency already validated, exactly like every other write.

    An unknown src REFUSES. Passing it through would write the raw dict into the
    field -- a button reporting success while storing '{...}' as the customer's
    name -- and dropping it would write nothing while still reporting success.
    Both are silent; the refusal is not.

    `today`/`now` use the server's local clock, matching router_recordform
    rather than being cleverer in one place. ⚠ That means a press at 23:30 in a
    browser far from the server's zone can land on the server's date instead of
    the user's. One convention, one defect if it ever bites, one place to fix
    it -- against two conventions that disagree only sometimes.
    """
    if not isinstance(val, dict):
        return val
    if val.get('mode') != 'dynamic':
        # A dict that is not a dynamic value has no meaning for a settable field
        # (the screen only writes scalars), so it is refused rather than passed
        # to the row PATCH to fail further away from its cause.
        raise HTTPException(status_code=422,
                            detail='Set-values action has a value that is neither a literal nor a dynamic source')
    src = val.get('src')
    if src == 'today':
        return _dt.now().strftime('%Y-%m-%d')
    # T2009: postpone buttons ("Odłóż do jutra / następnego tygodnia / miesiąca").
    if src == 'tomorrow':
        return _relative_ymd('tomorrow', _dt.now().date())
    if src == 'nextMonday':
        return _relative_ymd('nextMonday', _dt.now().date())
    if src == 'firstOfNextMonth':
        return _relative_ymd('firstOfNextMonth', _dt.now().date())
    if src == 'inOneWeek':
        return _relative_ymd('inOneWeek', _dt.now().date())
    if src == 'inOneMonth':
        return _relative_ymd('inOneMonth', _dt.now().date())
    if src == 'nextFridayAfterValue':
        today = _dt.now().date()
        cur_d = _value_date(current_value)
        base = cur_d if (cur_d and cur_d > today) else today
        return _next_weekday_after(base, 4).strftime('%Y-%m-%d')
    if src == 'oneWeekAfterValue':
        return _weeks_after_value(current_value, 1, _dt.now().date())
    if src == 'twoWeeksAfterValue':
        return _weeks_after_value(current_value, 2, _dt.now().date())
    if src == 'fourWeeksAfterValue':
        return _weeks_after_value(current_value, 4, _dt.now().date())
    if src == 'otherField':
        if isinstance(current_value, (list, dict)):
            raise HTTPException(status_code=422, detail='A button can copy a number, a text or a date, not a list')
        # a number of a formula arrives as 3.0; a number field without decimals takes 3
        whole = isinstance(current_value, float) and current_value.is_integer()
        return int(current_value) if whole else current_value
    if src == 'now':
        return _dt.now().strftime('%Y-%m-%dT%H:%M')
    if src == 'currentUser':
        from .baserow_client import _acting_login
        login = _acting_login(current)
        if not login:
            # Fail closed, like the record form's currentUser: better a button
            # that says it cannot run than one that writes an empty author.
            raise HTTPException(status_code=503,
                                detail='No signed-in user to resolve the current-user value')
        return login
    raise HTTPException(status_code=422, detail={
        'error': 'This button uses a dynamic value this server does not know',
        'source': str(src), 'known': list(_DYNAMIC_SOURCES)})
