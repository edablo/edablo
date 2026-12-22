# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/pdf_timeline.py -- the Gantt on paper, moved out of pdf_views.py by T2493
# (that file sat 4 lines under its size cap). pdf_views re-exports _render_timeline.
import datetime as _dt

from .pdf_common import _esc, _placeholder, hex_color
from .pdf_limits import (safe_float, safe_int, dicts, as_dict, as_list, cut,
                         MAX_TIMELINE_DAYS, MAX_AXIS, MAX_EDGES, MAX_LANES, MAX_CARDS)

# ── the timeline, in four steps ──────────────────────────────────────────────
# T1481: _render_timeline was 200 lines, the longest function in the print stack,
# and its four steps were separated only by blank lines and a comment. They are
# separated by NAME now, in the order the Gantt is actually built: rows become
# dated bars, the state becomes a frame, visible bars become swimlanes, and the
# edges become arrows between bars already placed. Nothing moved but the lines --
# test_pdf_timeline.py passes unchanged, which is the whole claim.


def _tl_date(v):
    """A date cell -> date, or None. Timeline values arrive as text."""
    try:
        return _dt.date.fromisoformat(str(v or '')[:10])
    except ValueError:
        return None


def _tl_pct(v):
    """A progress cell -> 0..100, or None."""
    return safe_float(str(v).replace('%', '').replace(',', '.').strip() or 0, None, 0.0, 100.0)


def _timeline_bars(rows, tl, paint):
    """The dated rows as bars, before any geometry. -> (bars, unscheduled_count).
    A row with no start is COUNTED as unscheduled rather than dropped, and an End
    before its Start is kept and flagged (`bad`) -- hiding it would hide the data
    error the person holding the paper needs to see."""
    sf, ef = tl.get('startFieldId'), tl.get('endFieldId')
    lab, grp = tl.get('labelFieldId'), tl.get('groupFieldId')
    prog = tl.get('progressFieldId')   # T1322: 0-100 -> the bar's left share, darker
    bars, unsched = [], 0
    for r in rows:
        if r['kind'] != 'data':
            continue
        s = _tl_date(r['val'].get(sf))
        if s is None:
            unsched += 1
            continue
        e = _tl_date(r['val'].get(ef)) if ef else None
        bad = bool(e and e < s)
        milestone = bool(ef) and e is None
        p = paint(r.get('rowid'), r.get('chips')) if paint else None
        bars.append({'id': str(r.get('rowid')), 's': s, 'e': (s if (e is None or bad) else e), 'bad': bad, 'ms': milestone,
                     'label': (r['val'].get(lab) or r['val'].get(sf) or ''), 'group': (r['val'].get(grp) or ''),
                     'bg': (p[0] if p else None), 'progress': _tl_pct(r['val'].get(prog)) if prog else None})
    return bars, unsched


def _timeline_frame(tl, bars):
    """The window the bars are laid into -> (start_date, days). From the SCREEN
    when the print state carries one, else the data's own span: an old bundle
    still prints, it simply scales to its rows the way it did before T1321."""
    win = as_dict(tl.get('window'))
    ws = _tl_date(win.get('start'))
    wd = safe_int(win.get('days'), 0, 0, MAX_TIMELINE_DAYS)
    if ws is None or wd <= 0:
        lo = min(b['s'] for b in bars) if bars else _dt.date.today()
        hi = max(b['e'] for b in bars) if bars else lo
        ws, wd = lo, max(1, (hi - lo).days + 1)
    return ws, wd


def _timeline_lanes(visible, grp, groups_cfg):
    """Bars grouped into swimlanes in the SCREEN's order -> [('header', label,
    count, collapsed) | ('bar', bar)]. Groups the screen did not list (a value
    that arrived after the print state was built) go alphabetical after it, and
    "No group" is always last. No group field -> one line per bar, no headers."""
    if not grp:
        return [('bar', b) for b in visible]
    lanes = []
    by_key = {}
    for b in visible:
        by_key.setdefault(b['group'], []).append(b)
    # The screen's order (its "No group" lane is keyed '__none__'); groups the
    # screen did not list (a value that arrived after the print state was
    # built) go alphabetical after it; "No group" always last.
    keys, listed = [], set()
    for g in groups_cfg:
        k = '' if g.get('key') == '__none__' else str(g.get('label') or '')
        if k in by_key and k not in listed:
            listed.add(k)
            keys.append((k, bool(g.get('collapsed'))))
    keys += [(k, False) for k in sorted(k for k in by_key if k != '' and k not in listed)]
    if '' in by_key and '' not in listed:
        keys.append(('', False))
    for k, collapsed in keys:
        lanes.append(('header', ('No group' if k == '' else k), len(by_key[k]), collapsed))
        if not collapsed:
            lanes.extend(('bar', b) for b in by_key[k])
    return lanes


def _tl_last(ws, wd):
    try:
        return ws + _dt.timedelta(days=wd - 1)
    except OverflowError:
        return _dt.date.max


def _tl_cut_lanes(lanes):
    """At most MAX_CARDS bars and MAX_LANES headers -> (lanes, bars left out)."""
    keep, bars, heads, over = [], 0, 0, 0
    for l in lanes:
        if l[0] == 'bar':
            bars += 1
            if bars > MAX_CARDS or heads > MAX_LANES:
                over += 1
                continue
        else:
            heads += 1
            if heads > MAX_LANES:
                continue          # its bars are counted below; a collapsed one is in the footer already
        keep.append(l)
    return keep, over


def _timeline_deps(edges, pos, row_h):
    """The dependency arrows -> [<path>]. Predecessor end to successor start,
    elbowed, and only between two bars that are BOTH placed: an arrow to a bar
    outside the window would point at nothing."""
    out = []
    for e in edges:
        if not (isinstance(e, (list, tuple)) and len(e) == 2):
            continue
        a, c = pos.get(str(e[0])), pos.get(str(e[1]))
        if not a or not c:
            continue
        x1, y1, x2, y2 = a[1], a[2], c[0], c[2]
        if x2 - x1 >= 6:
            mx = x1 + max(6.0, (x2 - x1) / 2.0)
            d = 'M%.1f,%.1f H%.1f V%.1f H%.1f' % (x1, y1, mx, y2, x2)
        else:
            dy = row_h / 2.0 if y2 >= y1 else -row_h / 2.0
            d = 'M%.1f,%.1f H%.1f V%.1f H%.1f V%.1f H%.1f' % (x1, y1, x1 + 6, y1 + dy, x2 - 6, y2, x2)
        out.append('<path d="%s" fill="none" stroke="#6b7280" stroke-width="0.8" marker-end="url(#tlarr)"/>' % d)
    return out

def _render_timeline(rows, tl, paint=None):
    """T1321: the Gantt as the screen shows it. The client's print state carries
    the FRAME -- window (start, days, zoom), axis ticks, the Today line, swimlane
    order with collapsed state, dependency edges -- and this lays the fetched rows
    into it: bars clamped at the window edges, milestones (an End field but no
    End) as diamonds, an End before its Start flagged, labels beside bars too
    short to hold them, arrows predecessor-end -> successor-start, and a footer
    counting what the frame does not show (unscheduled / outside the window /
    collapsed). Pre-T1321 this scaled to the data's whole span (one year-long row
    squashed a project to 5% of the width) with no ticks, no Today, no lanes.
    Falls back to the data span when the state carries no window (old bundles)."""
    if not tl.get('startFieldId'):
        return _placeholder('Timeline has no start field')
    grp = tl.get('groupFieldId')          # the lanes are decided here, the bars in _timeline_bars

    bars, unsched = _timeline_bars(rows, tl, paint)
    if not bars:
        return _placeholder('No dated records' + (' (%d unscheduled)' % unsched if unsched else ''))

    ws, wd = _timeline_frame(tl, bars)
    axis = dicts(tl.get('axis'))[:MAX_AXIS]          # ticks: a finer ruler carries no data
    today_pct = safe_float(tl.get('todayPct'), None)
    groups_cfg = dicts(tl.get('groups'))
    edges, edges_note = cut(as_list(tl.get('edges')), MAX_EDGES, 'dependency arrows')
    row_h = {'S': 13, 'M': 16, 'L': 20}.get(str(tl.get('rowHeight') or 'M'), 16)

    W, LEFT, HEAD = 760, 0, 14
    def x_of(day):
        return LEFT + (W - LEFT) * ((day - ws).days / wd)

    # Geometry per bar (screen rule: end inclusive, clamp at the edges, hide what
    # lies wholly outside the window).
    visible, outside = [], 0
    for b in bars:
        x1, x2 = x_of(b['s']), x_of(b['e']) + (W - LEFT) / wd     # end inclusive; no date arithmetic past year 9999
        if x2 <= LEFT or x1 >= W:
            outside += 1
            continue
        b['clampL'], b['clampR'] = x1 < LEFT, x2 > W
        b['x1'], b['x2'] = max(LEFT, x1), min(W, x2)
        visible.append(b)
    visible.sort(key=lambda b: b['s'])

    lanes = _timeline_lanes(visible, grp, groups_cfg)

    collapsed_n = sum(l[2] for l in lanes if l[0] == 'header' and l[3])
    lanes, over = _tl_cut_lanes(lanes)

    y = HEAD + 6
    pos = {}
    out = []
    # axis ticks + gridlines
    acc, ticks = 0.0, []
    for t in axis:
        xp = LEFT + (W - LEFT) * acc / 100.0
        ticks.append(xp)
        out.append('<text x="%.1f" y="%d" class="tk">%s</text>' % (xp + 2, HEAD - 4, _esc(str(t.get('label') or '')[:60])))
        acc = min(100.0, acc + safe_float(t.get('widthPct'), 0.0, 0.0, 100.0))
    if not axis:
        out.append('<text x="0" y="%d" class="tk">%s</text>' % (HEAD - 4, _esc(ws.isoformat())))
        out.append('<text x="%d" y="%d" class="tk" text-anchor="end">%s</text>' % (W, HEAD - 4, _esc(_tl_last(ws, wd).isoformat())))
    for l in lanes:
        if l[0] == 'header':
            _, label, count, collapsed = l
            out.append('<rect x="0" y="%d" width="%d" height="%d" fill="#f3f4f6"/>' % (y, W, row_h))
            out.append('<text x="4" y="%d" class="tk" font-weight="bold">%s  %d%s</text>'
                       % (y + row_h - 4, _esc(str(label)[:60]), count, ' (collapsed)' if collapsed else ''))
            y += row_h
            continue
        b = l[1]
        col = hex_color(b['bg'], '#94a3b8')
        cy = y + row_h / 2.0
        if b['ms']:
            cx = b['x1'] + min(6.0, (b['x2'] - b['x1']) / 2.0)
            r = row_h * 0.32
            out.append('<polygon points="%.1f,%.1f %.1f,%.1f %.1f,%.1f %.1f,%.1f" fill="%s"/>'
                       % (cx, cy - r, cx + r, cy, cx, cy + r, cx - r, cy, col))
            pos[b['id']] = (cx - r, cx + r, cy)
            lx = cx + r + 3
            out.append('<text x="%.1f" y="%.1f" class="tk" fill="#374151">%s</text>' % (lx, cy + 3, _esc(str(b['label'])[:60])))
        else:
            w = max(2.0, b['x2'] - b['x1'])
            out.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="%s" fill="%s"%s/>'
                       % (b['x1'], y + 2, w, row_h - 4, '0' if (b['clampL'] or b['clampR']) else '3', col,
                          ' stroke="#dc2626" stroke-width="1"' if b['bad'] else ''))
            pos[b['id']] = (b['x1'], b['x2'], cy)
            if b.get('progress'):
                out.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="3" fill="#000" fill-opacity="0.18"/>'
                           % (b['x1'], y + 2, w * b['progress'] / 100.0, row_h - 4))
            raw = str(b['label'])[:60] + (' (end before start)' if b['bad'] else '')
            text = _esc(raw)
            if w >= len(raw) * 4.6 + 8:        # fits inside at 8px (tk)
                out.append('<text x="%.1f" y="%.1f" class="tk" fill="#111827">%s</text>' % (b['x1'] + 4, cy + 3, text))
            else:
                out.append('<text x="%.1f" y="%.1f" class="tk" fill="#374151">%s</text>' % (b['x2'] + 3, cy + 3, text))
        y += row_h
    H = y + 12
    # today line
    if today_pct is not None and 0.0 <= today_pct <= 100.0:
        tx = LEFT + (W - LEFT) * today_pct / 100.0
        out.append('<line x1="%.1f" y1="%d" x2="%.1f" y2="%d" stroke="#dc2626" stroke-width="1"/>' % (tx, HEAD, tx, y))
        out.append('<circle cx="%.1f" cy="%d" r="2" fill="#dc2626"/>' % (tx, HEAD))
    out += _timeline_deps(edges, pos, row_h)
    # The gridlines run the full height, known only now. They were a '__H__' token replaced
    # over the finished SVG, i.e. inside every record's label as well.
    svg = ''.join('<line x1="%.1f" y1="%d" x2="%.1f" y2="%d" stroke="#e5e7eb" stroke-width="0.5"/>' % (t, HEAD, t, y)
                  for t in ticks) + ''.join(out)
    notes = []
    if unsched:
        notes.append('%d unscheduled' % unsched)
    if outside:
        notes.append('%d outside this window' % outside)
    if over:
        notes.append('%d more not printed (too many for one document)' % over)
    if edges_note:
        notes.append('some dependency arrows not printed')
    if collapsed_n:
        notes.append('%d in collapsed groups' % collapsed_n)
    foot = ('<div class="tk" style="font-size:8px;color:#6b7280;margin-top:2px">%s</div>' % _esc(' · '.join(notes))) if notes else ''
    return ('<div class="chart"><svg viewBox="0 0 %d %d" preserveAspectRatio="xMidYMid meet">'
            '<defs><marker id="tlarr" viewBox="0 0 6 6" refX="5" refY="3" markerWidth="5" markerHeight="5" orient="auto">'
            '<path d="M0,0 L6,3 L0,6 z" fill="#6b7280"/></marker></defs>%s</svg>%s</div>'
            % (W, H, svg, foot))
