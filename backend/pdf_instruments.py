# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/pdf_instruments.py -- the printed INSTRUMENT widgets, and the registry
# that reaches them.
#
# T1399. An "instrument" here is a widget that is not a view over rows: the
# viewer works it (types numbers, scans, starts a timer) and what it shows is
# its own state, not a query result. They all used to fall off the end of
# `pdf_render._render_widget` into `_unsupported_placeholder`.
#
# WHY A REGISTRY IN ITS OWN FILE, and not one more `if` in that dispatch:
# `pdf_render.py` sits at 1032 lines against a size ratchet of 1034, and T1390
# promises eight more printing widgets. A four-line arm each fails on the third,
# and the ratchet counts the FILE, not the diff, so the failure lands on whoever
# pushes -- not on whoever spent the headroom. Here the dispatch tail delegates
# once and every future instrument costs pdf_render ZERO lines. (Design worked
# out with the session holding T1397/T1401-T1403; the earlier plan, a table
# INSIDE pdf_render, was dropped because it also had to flatten the
# data/table/master_detail/tree/map arm, whose two special cases -- map's "no
# plan" placeholder and the `state['kind'] == 'chart'` reroute -- a flat table
# drops SILENTLY, failing only for a chart-shaped view inside a data widget.)
#
# Each entry decides its own no-state behaviour, because the instruments differ:
# a scanner's hit log exists nowhere but the browser, so no state means nothing
# to print, while a calculator could in principle be recomputed from its
# designer defaults. The maintainer's rule for this family (2026-09-04) settles it the
# same way for all of them so far -- "niech drukują to, co widzę na ekranie",
# i.e. paper reproduces the viewer's screen and no screen means a placeholder.
import re
import datetime as _dt

from .pdf_common import (
    _esc, _placeholder, _unsupported_placeholder, widget_config, widget_id_of, _PRINT_TZ,
)
from .observability.swallow import swallow
from .pdf_limits import MAX_LINES, as_dict, cut, dicts, safe_float, safe_int   # T2493
from .pdf_paint import _build_row_paint, _paint_css   # T1413: one way to colour a printed row
from .pdf_data import _view_rows   # T1481: the export matrix is a LEAF now, not a reach back into the hub
from .router_export import _fmt_num, _disp
from .pdf_form import _render_wizard   # T1400: the multi-step form's painter lives in its own module


class _Instrument:
    """painter + what an absent print state means for THIS widget."""

    __slots__ = ('painter', 'needs_state', 'no_state')

    def __init__(self, painter, needs_state=True, no_state=''):
        self.painter = painter
        self.needs_state = needs_state
        self.no_state = no_state


def render_instrument(w, wtype, state, current, page_id):
    """The tail of pdf_render._render_widget: an instrument, or the unsupported
    placeholder for a widget nobody has taught to print yet."""
    ent = _INSTRUMENTS.get(wtype)
    if ent is None:
        return _unsupported_placeholder(w, wtype)
    if ent.needs_state and not state:
        return _placeholder('Not printed — ' + ent.no_state)
    return ent.painter(w, state or {}, current, page_id)


# ── calculator ───────────────────────────────────────────────────────────────
# The print state carries ONLY what the viewer typed. The formulas live in the
# widget's own config, which the server already has, and `router_calc.evaluate`
# is pure -- so paper RE-RUNS the calculation instead of trusting numbers sent
# by a browser. That is the print contract's rule ("never send VALUES, only the
# query", pdf_render.py:14-28) honoured literally rather than by exception:
# here the viewer's inputs ARE the query, and they exist nowhere else.

# Mirrors the widget's own test for "does this read as a number" (Calculator/
# index.jsx::fmtResult) -- a formula may return text, and text prints as text.
_NUMERIC = re.compile(r'^[\s\d.,\-]+$')


def _fmt_value(value, out):
    """The screen's fmtResult, on paper: prefix + grouped number + suffix, with
    the same default of 0 decimals for a whole number and 2 otherwise."""
    if value is None or value == '':
        return '—'
    s = str(value)
    if not s.strip() or not _NUMERIC.match(s):
        return s
    try:
        n = float(s.replace(' ', '').replace(' ', '').replace(',', '.'))
    except ValueError:
        return s
    dec = out.get('decimals')
    if dec is None or dec == '':
        dec = 0 if float(n).is_integer() else 2
    sep = out.get('separator')   # T2396: '' = no thousands sign, absent = the old fixed format
    return _fmt_num(n, (str(out.get('prefix') or ''), str(out.get('suffix') or ''),
                        safe_int(dec, 2, 0, 10), 'SPACE_COMMA' if sep is None else str(sep)))


def _fmt_input(value):
    """What the viewer sees in the input box: the number as typed, not grouped."""
    if value is None or value == '':
        return '—'
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, (int, float)):
        return str(int(value)) if float(value).is_integer() else str(value)
    return str(value)


def _render_calculator(w, state, current, page_id):
    from .router_calc import CalcFormula, evaluate   # local: pure, and keeps the cycle open

    cfg = widget_config(w)
    inputs = cfg.get('inputs') or []
    outputs = cfg.get('outputs') or []
    if not inputs and not outputs:
        return _placeholder('Not printed — this calculator has no inputs and no formulas')

    # The browser keys its inputs by LABEL (Calculator/index.jsx), which is also
    # what field('...') reads, so the row goes straight in. An input the viewer
    # never touched -- added to the config after the page was opened -- falls
    # back to its designer default rather than dropping out of the row and
    # turning every formula that reads it into "Unknown field".
    typed = {k: (v[:2000] + '…' if isinstance(v, str) and len(v) > 2000 else v)
             for k, v in as_dict(state.get('values')).items()}
    row, shown = {}, []
    for i in inputs:
        label = str(i.get('label') or i.get('key') or '').strip()
        if not label:
            continue
        if label in typed:
            val = typed[label]
        else:
            val = i.get('default')
            if val is None:
                val = '' if i.get('kind') == 'select' else 0
        row[label] = val
        shown.append((label, val))

    formulas, bad = [], []
    for o in outputs:
        key = str(o.get('key') or '')
        if not key:
            continue
        try:
            formulas.append(CalcFormula(key=key[:64],
                                        formula=str(o.get('formula') or '')[:2000],
                                        label=str(o.get('label') or '')[:120]))
        except ValueError:                   # a config the widget itself could not evaluate
            swallow('pdf_instruments._render_calculator', widget_id=widget_id_of(w), key=key)
            bad.append((key, 'This formula could not be read'))      # T2493 (R2-71)
    results = evaluate(row, formulas) if formulas else {}

    html = []
    if shown:
        html.append('<table class="grid"><thead><tr><th style="width:60%">Input</th>'
                    '<th>Value</th></tr></thead><tbody>')
        for label, val in shown:
            html.append('<tr><td>' + _esc(label) + '</td><td>' + _esc(_fmt_input(val)) + '</td></tr>')
        html.append('</tbody></table>')

    if outputs:
        if shown:
            html.append('<div style="height:6px"></div>')
        html.append('<table class="grid"><thead><tr><th style="width:35%">Result</th>'
                    '<th style="width:40%">Formula</th><th>Value</th></tr></thead><tbody>')
        for o in outputs:
            key = str(o.get('key') or '')
            label = str(o.get('label') or key)
            r = results.get(key) or {}
            err = r.get('error') or dict(bad).get(key)
            cell = ('<span class="ph">' + _esc(err) + '</span>') if err \
                else _esc(_fmt_value(r.get('value'), o))
            html.append('<tr><td>' + _esc(label) + '</td><td>'
                        + _esc(str(o.get('formula') or '')) + '</td><td>' + cell + '</td></tr>')
        html.append('</tbody></table>')
    return ''.join(html)


# ── T1397: scanner ───────────────────────────────────────────────────────────
_SCAN_WORD = {'added': 'added', 'many': 'several', 'missing': 'not found'}


def _scan_line(r):
    """One log row as the screen writes it: a FOUND scan shows the row's label,
    every other outcome shows the outcome. Mirrors statusOf()/the ternary in
    widgets/Scanner/index.jsx:292 -- if that line changes, this one changes."""
    st = str(r.get('status') or '').lower()
    return r.get('label') or '' if st == 'found' else _SCAN_WORD.get(st, 'not found')


def _scan_record(r):
    """T2311: one found record with the fields the designer put on the hit card --
    label: value pairs, already text (the card's own number / date format)."""
    pairs = [f for f in (r.get('fields') or []) if isinstance(f, dict)]
    return ('<div class="sc-row"><span class="sc-code">%s</span><span class="sc-st">%s</span></div>'
            % (_esc(r.get('label') or ''),
               ' &middot; '.join('%s: %s' % (_esc(f.get('label') or ''), _esc(f.get('text') or '-')) for f in pairs)))


def _render_scanner(w, state, current, page_id):
    """T1397: the camera is not paper -- the hit LOG is.

    The scanner's screen state is browser-only history (which codes this viewer
    scanned, in scan order, and what each resolved to). Nothing on the server
    recomputes it, so unlike a data view this state is not a set of row ids to
    re-fetch: the sub-object IS the state. That is the distinction T1395/T1396
    drew -- rows go through _view_rows, instruments carry their own shape.

    Paper prints what the screen shows and nothing more. In particular `at` is
    published but NOT painted: the widget renders no timestamp column, and a
    print that quietly adds one stops being a copy of the screen. `status`
    likewise never appears as the word "found" -- a found scan shows the row's
    LABEL there, exactly as on screen.

    No scans and no open card -> placeholder. An empty sheet would read as a
    scanning session that found nothing, which is a different claim.
    """
    sc = (state or {}).get('scanner') or {}
    recent = [r for r in (sc.get('recent') or []) if isinstance(r, dict)]
    hit = sc.get('hit') if isinstance(sc.get('hit'), dict) else None
    if not recent and not hit:
        return _placeholder('Not printed — nothing had been scanned on screen')
    out = ['<div class="scan">']
    if hit:
        n = safe_int(hit.get('count'), 0, 0)
        records, more = cut(dicts(hit.get('records')), MAX_LINES, 'records')
        out.append('<div class="sc-row sc-hit"><span class="sc-code">%s</span><span class="sc-st">%s</span></div>'
                   % (_esc(hit.get('code') or ''),
                      _esc('1 match' if n == 1 else '%d matches' % n if n else 'no match')))
        out.extend(_scan_record(r) for r in records)
        out.append(more)
    if recent:
        out.append('<div class="sc-cap">Recent scans</div>')
        for r in recent:
            st = str(r.get('status') or '').lower()
            out.append('<div class="sc-row"><span class="sc-code">%s</span><span class="sc-st%s">%s</span></div>'
                       % (_esc(r.get('code') or ''),
                          ' sc-dim' if st not in ('found', 'added', 'many') else (' sc-add' if st == 'added' else ''),
                          _esc(_scan_line(r))))
    out.append('</div>')
    return ''.join(out)


# ── timer ────────────────────────────────────────────────────────────────────
def _render_timer(w, state, current, page_id):
    """T1398: the day's stretches, as the clock lists them under itself.

    The timer is the one instrument here whose screen state IS rows -- each
    stretch is a table row -- so unlike the scanner it goes through `_view_rows`
    and the server re-fetches role-gated. What rides in the sub-object is only
    what no query can express: which column plays which part, and which row is
    still running.

    Two properties this painter must not quietly lose:
      * the INDIVIDUAL stretches print, never the collapsed groups. Grouping is a
        view (T1377); print groups and the day total stops reconciling with the
        table it was summed from.
      * the total comes from the SCREEN, not from re-adding the printed lines. A
        running stretch has no end yet, so paper can only add what has closed --
        and a footer that disagreed with the clock above it would be read as the
        clock being wrong.
    """
    tm = (state or {}).get('timer') or {}
    cols = as_dict(tm.get('cols'))
    rows, _groups = _view_rows(state, current, page_id, widget_id_of(w))
    rows, more = cut(rows, MAX_LINES, 'entries')
    if not rows:
        return _placeholder('Not printed — nothing was logged on screen for this day')

    get = lambda r, key: (r.get('val') or {}).get(str(cols.get(key) or ''), '')
    running_id = tm.get('runningRowId')
    # T1413: entry rows carry the table's colour rules, exactly as the screen
    # paints them since T1404. Same machinery as the tree and the route, not a
    # second way to colour a row. `chips` come from _view_rows, so no probe
    # fetch is needed -- and the publisher widens fieldIds to the rules' own
    # columns, without which a rule reading an unmapped field would find it
    # missing from the row and quietly match nothing.
    paint = _row_paint(w, state, current, page_id)
    out = ['<div class="tmr">']
    for r in rows:
        if r.get('kind') != 'data':
            continue
        live = running_id is not None and r.get('rowid') == running_id
        label = get(r, 'note') or r.get('label') or ''
        link, start, end = get(r, 'link'), get(r, 'start'), get(r, 'end')
        span = get(r, 'dur') if cols.get('dur') else ''
        # The screen's list shows CLOCK TIMES ("11:57 - 12:30"); the export matrix
        # hands back the field's full display value ("2026-09-04 11:57"). The day
        # is already the sheet's subject, so repeating it on every line is noise
        # the screen does not have -- and "paper prints what the screen shows"
        # (the maintainer, 2026-09-04) is the whole rule for this family. Trimmed here and
        # not by reformatting an instant, because the string is the field's own
        # rendering and only its redundant prefix is being dropped.
        start, end = _clock(start), _clock(end)
        when = start + (' – ' + end if end else ' – ' + ('now' if live else 'open'))
        css = _paint_css(paint(r.get('rowid'), r.get('chips')) if paint else None, border_px=2)
        out.append('<div class="tmr-row%s"%s><span class="tmr-tx"><span class="tmr-lb">%s</span>'
                   '<span class="tmr-sub">%s%s</span></span><span class="tmr-dur">%s</span></div>'
                   % (' tmr-live' if live else '', (' style="%s"' % css) if css else '', _esc(label),
                      (_esc(link) + ' · ') if link and link != label else '', _esc(when),
                      _esc(span or ('—' if not end and not live else ''))))
    out.append(more)
    secs = safe_float(tm.get('totalSeconds'), None)
    if secs is not None:
        out.append('<div class="tmr-total">Total today: %s</div>' % _esc(_fmt_span(secs)))
    out.append('</div>')
    return ''.join(out)


# ── T1401: scheduler ─────────────────────────────────────────────────────────
_LANE_PX, _ROW_PAD = 22, 3


def _sched_dt(ms):
    """Epoch ms -> aware datetime in the DOCUMENT's timezone (_PRINT_TZ), so the
    printed clock reads like the screen's rather than the server's."""
    try:
        ms = float(ms)
    except (TypeError, ValueError):
        return None
    tz = None
    try:
        from zoneinfo import ZoneInfo
        name = _PRINT_TZ.get()
        tz = ZoneInfo(name) if name else None
    except Exception:                      # noqa: BLE001
        tz = None                          # silent-ok: an unknown tz name prints UTC, never nothing
    try:
        return _dt.datetime.fromtimestamp(ms / 1000.0, tz or _dt.timezone.utc)
    except (OverflowError, OSError, ValueError):       # T2493: a time outside the calendar, or NaN
        return None


def _sched_when(ms):
    d = _sched_dt(ms)
    return d.strftime('%Y-%m-%d %H:%M') if d else ''


def _sched_span(start, end):
    """A block's time as the SCREEN writes it: clock only.

    Scheduler/index.jsx:53 formats a block's hours with `hhmm` (hour+minute, no
    date) and the lane band above already carries the day, so repeating the date
    on every block is text the widget never shows. Measured on real paper first
    (T1401 E2E): the printed board read "2026-09-02 08:00-10:00" three times
    under a header that already said 2026-09-02.

    The one place the date stays is a block that CROSSES MIDNIGHT: "23:00-01:00"
    on a run sheet is ambiguous in a way the screen can afford (it has a
    position on a timeline) and paper cannot.
    """
    a, b = _sched_dt(start), _sched_dt(end)
    if not a:
        return ''
    if not b:
        return a.strftime('%H:%M')
    if a.date() == b.date():
        return a.strftime('%H:%M') + '\u2013' + b.strftime('%H:%M')
    return a.strftime('%Y-%m-%d %H:%M') + '\u2013' + b.strftime('%Y-%m-%d %H:%M')

def _row_paint(w, state, current, page_id):
    """T1420: how an instrument reaches the SHARED row painter -- one call site
    for the whole family instead of a copy per painter.

    Timer (T1413), scheduler and matrix all colour a table ROW they published by
    id, so they ask pdf_paint the same question with the same arguments: the
    probe field is the first published column, and the chips ride on the rows
    _view_rows already returned (no probe fetch). Centralised because the
    ARGUMENT LIST is where a caller gets this silently wrong -- pass the wrong
    fieldIds entry or forget colorRules and every row prints plain, correct in
    appearance and wrong in fact.

    A state without a tableId cannot be painted at all (nothing to resolve rules
    against), and says so by painting nothing rather than by raising.
    """
    tid = state.get('tableId')
    if tid is None:
        return None
    return _build_row_paint(int(tid), state, state.get('colorRules'), current, page_id,
                            widget_id_of(w), (state.get('fieldIds') or [None])[0])


def _sched_rows(state, w, current, page_id):
    """Rows for the blocks on screen, re-fetched ROLE-GATED from the ids the
    client published. T1481: the matrix now comes from pdf_data at module scope.
    It used to be a deferred `from .pdf_render import _view_rows` inside this
    function, because the hub imported this module -- "cycle-safe by
    construction", which was true and still cost a cycle nobody could see at
    import time."""
    rows, _grouped = _view_rows(state, current, page_id, widget_id_of(w))
    return {str(r.get('rowid')): r for r in (rows or []) if r.get('kind') == 'data'}


_CARD_CHARS = 1000   # T2695: one cell's text on a card or a block, repeated once per card


def _card_text(value):
    s = _disp(value)
    return s if len(s) <= _CARD_CHARS else s[:_CARD_CHARS] + '\u2026'


def _one_per_key(lanes):
    """T2695: a lane is painted once; a second lane with its key would repeat every card in it."""
    out = {}
    for l in lanes:
        out.setdefault(str(l.get('key')), l)
    return list(out.values())


def _render_scheduler(w, state, current, page_id):
    """T1401: the board as the window shows it -- lanes down, time across.

    A block IS a table row, so this follows the data half of the contract: the
    client sent WHICH rows (scopeRowIds) and in what order (rowOrder), and the
    labels come from the server's own role-gated re-fetch, never from the
    browser. What no query expresses -- which lane, which resource, where the
    window starts -- arrives in `scheduler` as shape.

    Times come from the state rather than the row on purpose: after a drag the
    screen is showing an optimistic position the row may not carry yet, and
    paper has to match the screen, not the database.

    Empty window is a REAL state, not a missing one: the lanes are on screen
    with nothing in them, so it prints the lanes and says so. Only an
    unconfigured or unloaded widget publishes nothing at all.
    """
    sc = (state or {}).get('scheduler') or {}
    lanes = _one_per_key([l for l in (sc.get('lanes') or []) if isinstance(l, dict)])
    blocks = [b for b in (sc.get('blocks') or []) if isinstance(b, dict)]
    if not lanes:
        return _placeholder('Not printed — the board was not on screen')
    by_row = _sched_rows(state, w, current, page_id) if blocks else {}
    fids = [str(f) for f in (state.get('fieldIds') or []) if f]
    label_fid = fids[0] if fids else ''
    # T1420: a block is a row, and on screen it is coloured by the table's rules
    # (T1404). Paper carried none of it, so a board whose colour IS the meaning
    # ("red = overdue") printed as an undifferentiated list. Same machinery as
    # the timer and the tree, keyed on the row the SERVER fetched -- a block
    # whose row did not come back is left unpainted rather than guessed at.
    paint = _row_paint(w, state, current, page_id)
    per_lane = {}
    for b in blocks:
        per_lane.setdefault(str(b.get('key')), []).append(b)
    out = ['<div class="sched">']
    win = as_dict(sc.get('win'))
    out.append('<div class="sd-win">%s &mdash; %s</div>'
               % (_esc(_sched_when(win.get('start'))), _esc(_sched_when(win.get('end')))))
    for ln in lanes:
        mine = sorted(per_lane.get(str(ln.get('key')), []),
                      key=lambda b: (safe_float(b.get('lane')), safe_float(b.get('start'))))
        out.append('<div class="sd-lane"><div class="sd-name%s">%s</div>'
                   % (' sd-un' if ln.get('unassigned') else '', _esc(str(ln.get('label') or ''))))
        if not mine:
            out.append('<div class="sd-empty">&mdash;</div>')
        for b in mine:
            row = by_row.get(str(b.get('rowid'))) or {}
            label = (row.get('val') or {}).get(label_fid) or ''
            css = _paint_css(paint(row.get('rowid'), row.get('chips')) if paint else None, border_px=2)
            out.append('<div class="sd-blk"%s><span class="sd-tm">%s</span><span class="sd-lb">%s</span></div>'
                       % ((' style="%s"' % css) if css else '',
                          _esc(_sched_span(b.get('start'), b.get('end'))),
                          _esc(_card_text(label) if label else '#' + str(b.get('rowid'))[:40])))
        out.append('</div>')
    out.append('</div>')
    return ''.join(out)


_DATED = re.compile(r'^\d{4}-\d{2}-\d{2}[ T](\d{1,2}:\d{2})')


def _clock(v):
    """'2026-09-04 11:57' -> '11:57'; anything else is returned untouched, so a
    field formatted some other way still prints exactly as the grid renders it."""
    m = _DATED.match(str(v or ''))
    return m.group(1) if m else str(v or '')


def _fmt_span(sec):
    """The screen's fmtSpan (timerModel.js), on paper -- one shape in two places."""
    s = max(0, int(sec or 0))
    m = int(round(s / 60.0))
    if m < 1:
        return '< 1 min'
    if m < 60:
        return '%d min' % m
    h, rest = divmod(m, 60)
    return '%d h%s' % (h, (' %02d min' % rest) if rest else '')



# ── T1402: matrix ────────────────────────────────────────────────────────────
def _render_matrix(w, state, current, page_id):
    """T1402: the two-axis board as a real grid -- row lanes down, column lanes
    across, cards in the cell the screen puts them in.

    Cards are table rows, so the labels come from the server's own role-gated
    re-fetch (_view_rows via _sched_rows) and never from the browser. Only the
    PLACEMENT travels: `cells` is a list of (rowid, row, col) because a card on
    a multi-select axis legitimately appears in more than one cell, and the row
    is fetched once for all of them.

    An empty grid PRINTS. The axes are on screen with nothing in them, which is
    a state the reader can act on ("nothing is in Blocked"), unlike a widget
    that was never open. Only a matrix without axes has nothing to say.
    """
    mx = (state or {}).get('matrix') or {}
    rlanes = _one_per_key([l for l in (mx.get('rows') or []) if isinstance(l, dict)])
    clanes = _one_per_key([l for l in (mx.get('cols') or []) if isinstance(l, dict)])
    cells = [c for c in (mx.get('cells') or []) if isinstance(c, dict)]
    if not rlanes or not clanes:
        return _placeholder('Not printed — the grid was not on screen')
    by_row = _sched_rows(state, w, current, page_id) if cells else {}
    fids = [str(f) for f in (state.get('fieldIds') or []) if f]
    label_fid = fids[0] if fids else ''
    extra_fid = fids[1] if len(fids) > 1 else ''
    # T1420: the card's colour is the screen's colour (T1404's rules), not a
    # decoration -- a matrix is READ by colour as often as by position.
    paint = _row_paint(w, state, current, page_id)
    bucket = {}
    for c in cells:
        bucket.setdefault((str(c.get('row')), str(c.get('col'))), []).append(c)
    out = ['<table class="grid mx"><thead><tr><th></th>']
    for cl in clanes:
        out.append('<th%s>%s</th>' % (' class="mx-none"' if cl.get('none') else '',
                                      _esc(str(cl.get('label') or ''))))
    out.append('</tr></thead><tbody>')
    for rl in rlanes:
        out.append('<tr><th%s>%s</th>' % (' class="mx-none"' if rl.get('none') else '',
                                          _esc(str(rl.get('label') or ''))))
        for cl in clanes:
            here = bucket.get((str(rl.get('key')), str(cl.get('key')))) or []
            out.append('<td>')
            for c in here:
                row = by_row.get(str(c.get('rowid'))) or {}
                val = row.get('val') or {}
                label = val.get(label_fid) or ''
                extra = val.get(extra_fid) if extra_fid else ''
                css = _paint_css(paint(row.get('rowid'), row.get('chips')) if paint else None, border_px=2)
                out.append('<div class="mx-card"%s>%s%s</div>'
                           % ((' style="%s"' % css) if css else '',
                              _esc(_card_text(label) if label else '#' + str(c.get('rowid'))[:40]),
                              ('<span class="mx-ex">' + _esc(_card_text(extra)) + '</span>') if extra else ''))
            out.append('</td>')
        out.append('</tr>')
    out.append('</tbody></table>')
    return ''.join(out)



# ── T1403: alert board ───────────────────────────────────────────────────────
def _render_alerts(w, state, current, page_id):
    """T1403: the rules with the number each one was showing, and whether it
    crossed.

    Not a view over rows: an alert board is a set of OBSERVATIONS, so the values
    arrive in the state and are printed as they stood. That is the one place
    this family deliberately differs from the calculator (T1399), which re-runs
    its formulas server-side because they are pure -- an alert's number comes
    from a live aggregate, and re-running it at print time would put a figure on
    paper that the reader never saw. The printout is a record of what was on
    screen, not a fresh reading.

    Firing rules keep the order the screen sorted them into (firing first, then
    severity); the painter does not re-sort. A rule whose aggregate FAILED
    prints its error rather than a blank or a zero -- a zero would read as a
    measured value and is the one wrong answer here.
    """
    al = (state or {}).get('alerts') or {}
    rules = [r for r in (al.get('rules') or []) if isinstance(r, dict)]
    if not rules:
        return _placeholder('Not printed — no rules were on screen')
    firing = al.get('firing')
    total = al.get('total')
    unchecked = al.get('unchecked')   # T2549: a rule without a table, or whose check failed, is not quiet
    head = (('%s of %s need a reaction' % (firing, total)) if firing
            else ('%s of %s not checked' % (unchecked, total)) if unchecked else 'All quiet')
    out = ['<div class="alerts"><div class="al-sum%s">%s</div>'
           % (' al-hot' if firing else '', _esc(head))]
    for r in rules:
        hot = bool(r.get('firing'))
        err = str(r.get('error') or '')
        if err:
            note = err
        elif hot:
            note = 'Threshold %s %s' % (str(r.get('op') or '>'), _alert_num(r.get('threshold')))
        else:
            note = str(r.get('quietLabel') or 'Within limits')
        out.append('<div class="al-row%s"><div class="al-tx"><div class="al-lb">%s</div>'
                   '<div class="al-nt">%s</div></div><span class="al-v">%s</span></div>'
                   % (' al-hot' if hot else '', _esc(str(r.get('label') or r.get('key') or '')),
                      _esc(note), _esc('—' if err else _alert_num(r.get('value')))))
    out.append('</div>')
    return ''.join(out)


def _alert_num(v):
    """A rule's number exactly as the pill shows it: AlertBoard/index.jsx:31 is
    `fmtNumber(v, isInteger ? 0 : 2, 'space_comma')` for a finite number, an em
    dash for null, and the plain string for anything else. Mirrored here rather
    than approximated -- a printout that rounds differently from the screen is
    a different claim about the same measurement."""
    if v is None:
        return '—'
    if isinstance(v, bool) or not isinstance(v, (int, float)) or safe_float(v, None) is None:
        return str(v)
    dec = 0 if float(v).is_integer() else 2
    return _fmt_num(v, ('', '', dec, 'space_comma'))


_INSTRUMENTS = {
    'calculator': _Instrument(_render_calculator, needs_state=True,
                              no_state='calculator state unavailable (the widget was not on screen)'),
    'wizard': _Instrument(_render_wizard, needs_state=True, no_state='the form was not open'),   # T1400
    'scanner': _Instrument(_render_scanner, needs_state=True,
                           no_state='nothing was scanned on screen'),
    'timer': _Instrument(_render_timer, needs_state=True, no_state='the clock was not on screen'),   # T1398
    'scheduler': _Instrument(_render_scheduler, needs_state=True,
                             no_state='the board was not on screen'),
    'matrix': _Instrument(_render_matrix, needs_state=True,
                          no_state='the grid was not on screen'),
    'alerts': _Instrument(_render_alerts, needs_state=True,
                          no_state='no rules were on screen'),
}
