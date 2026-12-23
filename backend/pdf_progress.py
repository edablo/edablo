# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/pdf_progress.py  (T2169)
# The progress bar on paper: a chart-aggregate response + the widget's `progress`
# settings -> one inline SVG plus a legend with counts.
#
# MIRROR of frontend/src/widgets/Chart/progressModel.js (buildProgress,
# progressLabel). Both read the SAME aggregate response, so the screen and the
# paper agree on the numbers by construction; what has to be kept in step by hand
# is the arithmetic below -- roles, the "done grows from the left" order of a list
# row, the "most left to do first" sort -- and test_pdf_chart_types.py pins it.
#
# Its own module, not an arm inside pdf_svg.py: that file is the axis-chart
# geometry, and a bar with no axes shares nothing with it but the palette.

from .router_export import _disp
from .categorical_colors import categorical_tone   # T954
from .pdf_common import _esc, hex_color, _PALETTE

ROLES = ('done', 'total', 'skip')
ROLE_DEFAULT = 'total'
MIN_SEG = 6.0        # px of 640 -- a status with 1 record out of 50 stays visible
GAP = 2.0
# T2169 S5/S6: MIRROR of progressModel.PROGRESS_THICKNESS -- the bar's thickness is a
# setting (progress.thickness), the same three steps on paper as on screen.
THICKNESS = {'thin': 8, 'medium': 16, 'thick': 28}
THICKNESS_DEFAULT = 'medium'


def bar_px(thickness):
    return THICKNESS.get(str(thickness)) or THICKNESS[THICKNESS_DEFAULT]


def bar_tone(hexcol):
    """MIRROR of progressModel.barTone: a chip-background-pale option colour keeps
    its hue at mid lightness; grey stays grey; strong colours pass unchanged."""
    import colorsys
    s = hex_color(hexcol)
    if not s:
        return ''
    r, g, b = (int(s[i:i + 2], 16) / 255.0 for i in (1, 3, 5))
    h, l, s0 = colorsys.rgb_to_hls(r, g, b)
    if l <= 0.8:
        return hexcol
    grey = s0 < 0.15
    r2, g2, b2 = colorsys.hls_to_rgb(h, 0.68 if grey else 0.52, 0.0 if grey else max(s0, 0.55))
    return '#%02x%02x%02x' % tuple(int(round(v * 255)) for v in (r2, g2, b2))


def role_of(roles, name):
    r = (roles or {}).get(name) if isinstance(roles, dict) else None
    return r if r in ROLES else ROLE_DEFAULT


DONE_VALUE_DEFAULT = 100


def threshold_of(done_value, own):
    """T2556, MIRROR of progressModel.thresholdOf: an unset number is the 100 the setup shows,
    except for a status with a colour of its own (an option of a select field) or roles
    written by hand."""
    return done_value if own or (done_value is not None and str(done_value).strip()) else DONE_VALUE_DEFAULT


def role_for(roles, name, done_value=None):
    """T2217, MIRROR of progressModel.roleFor: an explicit role wins; otherwise a
    status whose name reads as the number `done_value` is Done."""
    r = (roles or {}).get(name) if isinstance(roles, dict) else None
    if r in ROLES:
        return r
    if done_value is None or str(done_value).strip() == '' or str(name).strip() == '':
        return ROLE_DEFAULT
    try:
        return 'done' if float(name) == float(done_value) else ROLE_DEFAULT
    except (TypeError, ValueError):
        return ROLE_DEFAULT


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else 0


def build_progress(data, progress=None, colors=None):
    """(grouped, bars, legend) -- the same shapes as progressModel.buildProgress."""
    progress = progress if isinstance(progress, dict) else {}
    roles = progress.get('roles') or {}
    colors = colors if isinstance(colors, dict) else {}
    cats = data.get('categories') or []
    keys = data.get('categoryKeys') or []
    ccol = data.get('categoryColors') or []
    series = [s for s in (data.get('series') or []) if isinstance(s, dict) and s.get('axis') != 'right']
    grouped = bool((data.get('meta') or {}).get('grouped'))

    done_value = progress.get('doneValue')
    done_color = categorical_tone(hex_color(progress.get('doneColor')))
    other_color = categorical_tone(hex_color(progress.get('otherColor')))

    def pick(name, own, idx, role):
        return (categorical_tone(hex_color(colors.get(name))) or (done_color if role == 'done' else other_color)
                or bar_tone(own) or _PALETTE[idx % len(_PALETTE)])

    def tally(segs):
        done = sum(s['value'] for s in segs if s['role'] == 'done')
        return done, sum(s['value'] for s in segs)

    if not grouped:
        first = (series[0].get('data') or []) if series else []
        segs = []
        for i, c in enumerate(cats):
            name = str(c)
            role = role_for(roles, name, threshold_of(done_value, roles or (ccol[i] if i < len(ccol) else None)))
            seg = {'name': name, 'value': _num(first[i] if i < len(first) else 0),
                   'color': pick(name, ccol[i] if i < len(ccol) else None, i, role), 'role': role}
            if seg['role'] != 'skip':
                segs.append(seg)
        done, total = tally(segs)
        bars = [{'label': None, 'segments': [s for s in segs if s['value'] > 0], 'done': done, 'total': total}]
        legend = [{'name': s['name'], 'value': s['value'], 'color': s['color']} for s in segs]
        return grouped, bars, legend

    live = []
    for idx, s in enumerate(series):
        r = role_for(roles, s.get('name') or '', threshold_of(done_value, roles or s.get('color')))
        if r != 'skip':
            live.append((s, r, pick(s.get('name') or '', s.get('color'), idx, r)))
    bars = []
    for i, c in enumerate(cats):
        segs = []
        for s, r, col in live:
            d = s.get('data') or []
            segs.append({'name': s.get('name') or '', 'role': r, 'color': col, 'value': _num(d[i] if i < len(d) else 0)})
        done, total = tally(segs)
        ordered = [x for x in segs if x['role'] == 'done'] + [x for x in segs if x['role'] != 'done']
        bars.append({'label': str(c), 'segments': [x for x in ordered if x['value'] > 0], 'done': done, 'total': total})
    legend = [{'name': s.get('name') or '', 'color': col, 'value': sum(_num(v) for v in (s.get('data') or []))}
              for s, _r, col in live]
    if progress.get('sort') == 'remaining':
        bars = [b for _i, b in sorted(enumerate(bars), key=lambda p: (-(p[1]['total'] - p[1]['done']), p[0]))]
    return grouped, bars, legend


def progress_label(done, total, mode):
    if mode == 'none':
        return ''
    if mode == 'percent':
        return '%d%%' % (int(round(done * 100.0 / total)) if total > 0 else 0)
    return '%s of %s' % (_disp(done), _disp(total))


def _track(x, y, w, h, segments, cid):
    """A pill-ended track; segments laid side by side, the ends rounded by a clip."""
    r = h / 2.0
    out = ['<clipPath id="%s"><rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="%.1f"/></clipPath>' % (cid, x, y, w, h, r),
           '<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="%.1f" fill="#eef0f3"/>' % (x, y, w, h, r)]
    if not segments:
        return ''.join(out)
    total = float(sum(s['value'] for s in segments)) or 1.0
    avail = w - GAP * (len(segments) - 1)
    widths = [max(MIN_SEG, avail * s['value'] / total) for s in segments]
    over = sum(widths) - avail
    if over > 0:                     # minimum widths borrowed from the wide segments
        big = [i for i, ww in enumerate(widths) if ww > MIN_SEG]
        room = sum(widths[i] - MIN_SEG for i in big) or 1.0
        for i in big:
            widths[i] -= over * (widths[i] - MIN_SEG) / room
    out.append('<g clip-path="url(#%s)">' % cid)
    cx = x
    for s, ww in zip(segments, widths):
        out.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s"/>' % (cx, y, ww, h, s['color']))
        cx += ww + GAP
    out.append('</g>')
    return ''.join(out)


def render_progress(data, state, wid='w'):
    """The `<div class="chart">` block for a progress-bar print state."""
    progress = state.get('progress') if isinstance(state.get('progress'), dict) else {}
    mode = progress.get('label') or 'count'
    grouped, bars, legend = build_progress(data, progress, state.get('colors') or {})
    vw = 640
    bar_h = bar_px(progress.get('thickness'))
    cid = 'pg' + ''.join(ch for ch in str(wid) if ch.isalnum())[:24]
    # T2556: name and count are page text, not text inside the drawing: a bar in half a column
    # shrinks the drawing by half, and "2 of 4" came out at 3 pt.
    out = []
    for i, b in enumerate(bars if grouped else bars[:1]):
        lbl = progress_label(b['done'], b['total'], mode)
        name = str(b['label'])[:60] if grouped else ''
        if name or lbl:
            out.append('<div class="pgl"><span>%s</span><b>%s</b></div>' % (_esc(name), _esc(lbl or '')))
        out.append('<svg viewBox="0 0 %d %d" preserveAspectRatio="xMidYMid meet">%s</svg>'
                   % (vw, bar_h + 2, _track(0, 1, vw, bar_h, b['segments'], '%s_%d' % (cid, i))))
    pos = state.get('legend') or 'bottom'
    leg = ''
    if pos != 'hidden' and legend:
        leg = '<div class="legend">' + ''.join(
            '<span class="lg"><i style="background:%s"></i>%s %s</span>' % (it['color'], _esc(it['name']), _esc(_disp(it['value'])))
            for it in legend) + '</div>'
    return '<div class="chart">%s%s%s</div>' % (leg if pos == 'top' else '', ''.join(out), leg if pos != 'top' else '')
