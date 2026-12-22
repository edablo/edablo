# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/pdf_svg.py  (T45 / T1179 S2)
# Chart geometry as inline SVG: bars, lines, pies, series colours and the legend.
# No app state -- these take numbers and return markup, which is why they were the
# cleanest thing to lift out of pdf_render first.

import math

from .router_export import (_disp,
)
from .categorical_colors import categorical_tone   # T954
from .pdf_common import _esc, hex_color, _PALETTE

# ── T1363: the SECOND Y axis ─────────────────────────────────────────────────
# The aggregate marks its y2 series `axis: "right"` (router_chart.py:466) and
# appends it LAST. Nothing here used to look at that key, so a combo chart was
# wrong on paper in two ways at once, and both were silent:
#   * ONE vmax was taken across every series, so a second series on a different
#     order of magnitude either flattened itself along the axis or squashed the
#     primary bars to nothing. Flat-along-the-bottom is the dangerous one -- it
#     reads as data, not as a bug.
#   * under `stacked`, the y2 values were ADDED INTO the stack totals, so every
#     bar was too tall by the second series. On screen T1190 keeps y2 out of the
#     stack (it is drawn with no stackId, on its own scale); paper disagreed.
# The pie path is unaffected: _svg_pie reads series[0] and y2 is appended last.
def _split_axes(series, fills):
    """(left, left_fills, right, right_fills) -- fills keep their series index."""
    left, lf, right, rf = [], [], [], []
    for i, s in enumerate(series or []):
        col = fills[i] if fills and i < len(fills) else None
        if (s.get('axis') or 'left') == 'right':
            right.append(s); rf.append(col)
        else:
            left.append(s); lf.append(col)
    return left, lf, right, rf


def _vmax_of(series):
    vals = [v for s in series for v in s['data'] if isinstance(v, (int, float))]
    m = max(vals) if vals else 0
    return m if m > 0 else 1


def _y2_marks(right, rfills, cats, y2type, geom):
    """The right-axis series drawn on their OWN scale, plus that scale's ticks.

    `geom` is (pad_l, pad_t, iw, ih, horizontal). Sideways the second scale is
    the TOP edge, not the right one -- once the chart is on its side "right" has
    stopped meaning anything, which is the same call the screen makes (T1362).
    """
    pad_l, pad_t, iw, ih, horizontal = geom
    if not right:
        return []
    vmax2 = _vmax_of(right)
    out, n = [], max(1, len(cats))
    for k in range(5):
        gv = vmax2 * k / 4.0
        if horizontal:
            gx = pad_l + iw * k / 4.0
            out.append('<text x="%.1f" y="%d" class="tk" text-anchor="middle">%s</text>' % (gx, pad_t - 4, _esc(_disp(round(gv, 2)))))
        else:
            gy = pad_t + ih - ih * k / 4.0
            out.append('<text x="%d" y="%.1f" class="tk" text-anchor="start">%s</text>' % (pad_l + iw + 6, gy + 3, _esc(_disp(round(gv, 2)))))
    step = iw / max(1, n - 1) if n > 1 else iw
    band = (ih if horizontal else iw) / n
    for si, s in enumerate(right):
        col = rfills[si] if si < len(rfills) and rfills[si] else _PALETTE[(len(_PALETTE) - 1 - si) % len(_PALETTE)]
        pts = []
        for ci in range(n):
            v = s['data'][ci] if ci < len(s['data']) else None
            if not isinstance(v, (int, float)):
                continue
            if horizontal:
                x, y = pad_l + iw * v / vmax2, pad_t + band * ci + band / 2.0
            else:
                x, y = pad_l + (step * ci if n > 1 else iw / 2.0), pad_t + ih - ih * v / vmax2
            if y2type == 'bar':
                out.append('<rect x="%.1f" y="%.1f" width="4" height="%.1f" fill="%s"/>'
                           % (x - 2, min(y, pad_t + ih), abs(pad_t + ih - y), col))
            elif y2type == 'scatter':
                out.append('<circle cx="%.1f" cy="%.1f" r="3" fill="%s"/>' % (x, y, col))
            pts.append('%.1f,%.1f' % (x, y))
        if pts and y2type not in ('bar', 'scatter'):
            out.append('<polyline points="%s" fill="none" stroke="%s" stroke-width="2"/>' % (' '.join(pts), col))
    return out

# ── chart: server-side SVG from the SAME aggregate the widget renders ────────
def _svg_bar(cats, series, w, h, horizontal=False, stacked=False, fills=None, y2type=None):
    series, fills, right, rfills = _split_axes(series, fills)   # T1363: y2 has its own scale
    pad_l, pad_r, pad_t, pad_b = (54, 12, 10, 46) if not horizontal else (110, 24, 10, 26)
    if right:                                                   # room for the second scale's ticks
        pad_t += 14 if horizontal else 0
        pad_r += 0 if horizontal else 42
    iw, ih = max(40, w - pad_l - pad_r), max(40, h - pad_t - pad_b)
    vals = [v for s in series for v in s['data'] if isinstance(v, (int, float))]
    if stacked:
        totals = []
        for i in range(len(cats)):
            t = 0.0
            for s in series:
                v = s['data'][i] if i < len(s['data']) else 0
                if isinstance(v, (int, float)):
                    t += v
            totals.append(t)
        vmax = max(totals) if totals else 0
    else:
        vmax = max(vals) if vals else 0
    vmax = vmax if vmax > 0 else 1
    n, m = max(1, len(cats)), max(1, len(series))
    out = []
    # axes
    out.append('<line x1="%d" y1="%d" x2="%d" y2="%d" class="ax"/>' % (pad_l, pad_t, pad_l, pad_t + ih))
    out.append('<line x1="%d" y1="%d" x2="%d" y2="%d" class="ax"/>' % (pad_l, pad_t + ih, pad_l + iw, pad_t + ih))
    # gridlines + value ticks
    for k in range(5):
        gv = vmax * k / 4.0
        if horizontal:
            gx = pad_l + iw * k / 4.0
            out.append('<line x1="%.1f" y1="%d" x2="%.1f" y2="%d" class="gl"/>' % (gx, pad_t, gx, pad_t + ih))
            out.append('<text x="%.1f" y="%d" class="tk" text-anchor="middle">%s</text>' % (gx, pad_t + ih + 14, _esc(_disp(round(gv, 2)))))
        else:
            gy = pad_t + ih - ih * k / 4.0
            out.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" class="gl"/>' % (pad_l, gy, pad_l + iw, gy))
            out.append('<text x="%d" y="%.1f" class="tk" text-anchor="end">%s</text>' % (pad_l - 6, gy + 3, _esc(_disp(round(gv, 2)))))

    band = (ih if horizontal else iw) / n
    bw = band * 0.7 / (1 if stacked else m)
    for ci, cat in enumerate(cats):
        base = band * ci + band * 0.15
        acc = 0.0
        for si, s in enumerate(series):
            v = s['data'][ci] if ci < len(s['data']) else None
            v = v if isinstance(v, (int, float)) else 0
            col = fills[si] if fills and si < len(fills) else _PALETTE[si % len(_PALETTE)]
            if horizontal:
                y = pad_t + base + (0 if stacked else bw * si)
                x = pad_l + (iw * acc / vmax if stacked else 0)
                ln = iw * v / vmax
                out.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s"/>' % (x, y, max(0.0, ln), bw, col))
            else:
                ln = ih * v / vmax
                x = pad_l + base + (0 if stacked else bw * si)
                y = pad_t + ih - ln - (ih * acc / vmax if stacked else 0)
                out.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s"/>' % (x, y, bw, max(0.0, ln), col))
            if stacked:
                acc += v
        lbl = _esc(str(cat)[:18])
        if horizontal:
            out.append('<text x="%d" y="%.1f" class="tk" text-anchor="end">%s</text>' % (pad_l - 6, pad_t + base + band * 0.35 + 3, lbl))
        else:
            cx = pad_l + band * ci + band / 2.0
            out.append('<text x="%.1f" y="%d" class="tk" text-anchor="end" transform="rotate(-35 %.1f %d)">%s</text>'
                       % (cx, pad_t + ih + 14, cx, pad_t + ih + 14, lbl))
    out += _y2_marks(right, rfills, cats, y2type, (pad_l, pad_t, iw, ih, horizontal))
    return ''.join(out)

def _numeric_cats(cats):
    """T2396: the X values as numbers when EVERY category is one, else None.
    MIRROR of numericX in frontend/src/widgets/Chart/chartMath.js."""
    if len(cats) < 2:
        return None
    try:
        nums = [float(str(c).strip()) for c in cats]
    except ValueError:
        return None
    return nums if all(math.isfinite(v) for v in nums) and max(nums) > min(nums) else None


def _svg_line(cats, series, w, h, fills=None, y2type=None, mark='line'):
    """XY chart on a category axis. `mark` picks what is DRAWN over the shared
    scaffolding -- 'line' a polyline, 'area' the same polyline over a filled band
    down to the baseline, 'points' a dot per value and no connecting stroke.

    T1527: area and scatter are this painter with a different mark, not painters of
    their own. The axes, gridlines, tick labels, category labels and the y2 marks are
    identical for all three; only the series mark differs, so a copy would have been
    three chances to fix a bug twice. Callers use the _svg_area / _svg_scatter
    wrappers below, so the call site still says which chart it is asking for."""
    series, fills, right, rfills = _split_axes(series, fills)   # T1363: y2 has its own scale
    pad_l, pad_r, pad_t, pad_b = 54, (54 if right else 12), 10, 46
    iw, ih = max(40, w - pad_l - pad_r), max(40, h - pad_t - pad_b)
    vals = [v for s in series for v in s['data'] if isinstance(v, (int, float))]
    vmax = max(vals or [0]) or 1
    n = max(1, len(cats))
    step = iw / max(1, n - 1) if n > 1 else iw
    nums = _numeric_cats(cats) if mark == 'points' else None
    lo, hi = (min(nums), max(nums)) if nums else (0, 1)
    def x_at(ci):
        return pad_l + (iw * (nums[ci] - lo) / (hi - lo) if nums else step * ci)
    out = ['<line x1="%d" y1="%d" x2="%d" y2="%d" class="ax"/>' % (pad_l, pad_t, pad_l, pad_t + ih),
           '<line x1="%d" y1="%d" x2="%d" y2="%d" class="ax"/>' % (pad_l, pad_t + ih, pad_l + iw, pad_t + ih)]
    for k in range(5):
        gy = pad_t + ih - ih * k / 4.0
        out.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" class="gl"/>' % (pad_l, gy, pad_l + iw, gy))
        out.append('<text x="%d" y="%.1f" class="tk" text-anchor="end">%s</text>' % (pad_l - 6, gy + 3, _esc(_disp(round(vmax * k / 4.0, 2)))))
    for si, s in enumerate(series):
        col = fills[si] if fills and si < len(fills) else _PALETTE[si % len(_PALETTE)]
        pts = []
        for ci in range(n):
            v = s['data'][ci] if ci < len(s['data']) else None
            if not isinstance(v, (int, float)):
                continue
            pts.append('%.1f,%.1f' % (x_at(ci), pad_t + ih - ih * v / vmax))
        if pts:
            if mark == 'points':
                for p in pts:
                    px, py = p.split(',')
                    out.append('<circle cx="%s" cy="%s" r="3" fill="%s"/>' % (px, py, col))
            else:
                if mark == 'area':
                    # Close the polyline down to the baseline and back. Same points,
                    # so the band can never disagree with the stroke drawn over it.
                    x0 = pts[0].split(',')[0]
                    xn = pts[-1].split(',')[0]
                    base = pad_t + ih
                    out.append('<polygon points="%s %s,%.1f %s,%.1f" fill="%s" fill-opacity="0.25"/>'
                               % (' '.join(pts), xn, base, x0, base, col))
                out.append('<polyline points="%s" fill="none" stroke="%s" stroke-width="2"/>' % (' '.join(pts), col))
    for k in range(5) if nums else ():
        out.append('<text x="%.1f" y="%d" class="tk" text-anchor="middle">%s</text>'
                   % (pad_l + iw * k / 4.0, pad_t + ih + 14, _esc(_disp(round(lo + (hi - lo) * k / 4.0)))))
    for ci, cat in enumerate(() if nums else cats):
        x = pad_l + step * ci
        out.append('<text x="%.1f" y="%d" class="tk" text-anchor="end" transform="rotate(-35 %.1f %d)">%s</text>'
                   % (x, pad_t + ih + 14, x, pad_t + ih + 14, _esc(str(cat)[:18])))
    out += _y2_marks(right, rfills, cats, y2type, (pad_l, pad_t, iw, ih, False))
    return ''.join(out)

def _svg_area(cats, series, w, h, fills=None, y2type=None):
    """Area chart: the line painter with a filled band under each series (T1527)."""
    return _svg_line(cats, series, w, h, fills=fills, y2type=y2type, mark='area')


def _svg_scatter(cats, series, w, h, fills=None, y2type=None):
    """Scatter: the line painter with dots and no connecting stroke (T1527).

    This is the branch whose ABSENCE was the bug. `scatter` has been offered on
    screen since S5 while pdf_chart.py had no arm for it, so it fell through to
    _svg_bar and printed as BARS -- a wrong chart that looks like a right one,
    which survives far longer than a blank box would."""
    return _svg_line(cats, series, w, h, fills=fills, y2type=y2type, mark='points')


# T2172: MIRROR of FUNNEL_* in frontend/src/widgets/Chart/chartInner.jsx.
_FUNNEL_MARGIN = 5          # recharts' default chart margin
_FUNNEL_SHARE = 0.6         # the funnel's share of the plot width; labels take the rest
_FUNNEL_LABEL_GAP = 12

def _svg_funnel(cats, series, w, h, fills=None):
    """Funnel: one band per category, width proportional to its value (T1527).

    Reads the FIRST series only, like _svg_pie -- a funnel compares stages of one
    measure, so a second series has nowhere to go. Stages keep the order they arrive
    in: sorting them by value would silently turn a funnel that widens (a real and
    interesting result) into one that always narrows.

    T2172: the GEOMETRY is recharts' own Funnel (computeFunnelTrapezoids), as the
    screen draws it in Chart/chartInner.jsx -- a 5 px chart margin, the funnel in the
    left FUNNEL_SHARE of the plot centred on its own column, bands touching with no
    gap, the last stage a RECTANGLE (lastShapeType="rectangle" on screen), stage i in
    _PALETTE[i], and a label column "name  value" right of the funnel. Until then the
    paper drew its own funnel (other centre, a 2 px gap, the first stage in the
    series' accent fill) and the screen's labels sat right of each stage, where the
    widest one fell off the edge, so the two read as different charts (tester #40).
    `fills` is accepted and ignored: series fills are per SERIES, a funnel's colours
    are per STAGE."""
    vals = [(series[0]['data'][i] if i < len(series[0]['data']) else 0) for i in range(len(cats))] if series else []
    vals = [v if isinstance(v, (int, float)) else 0 for v in vals]
    vmax = max(vals or [0]) or 1
    m = _FUNNEL_MARGIN
    real_w = (w - 2 * m) * _FUNNEL_SHARE
    cx = m + real_w / 2.0
    band = (h - 2 * m) / max(1, len(cats))
    lx = m + real_w + _FUNNEL_LABEL_GAP
    out = []
    for i, v in enumerate(vals):
        col = _PALETTE[i % len(_PALETTE)]
        y = m + band * i
        wt = real_w * (v / vmax) / 2.0
        nxt = vals[i + 1] if i + 1 < len(vals) else v
        wb = real_w * (nxt / vmax) / 2.0
        out.append('<polygon points="%.1f,%.1f %.1f,%.1f %.1f,%.1f %.1f,%.1f" fill="%s"/>'
                   % (cx - wt, y, cx + wt, y, cx + wb, y + band, cx - wb, y + band, col))
        out.append('<text x="%.1f" y="%.1f" class="tk" dominant-baseline="middle">%s</text>'
                   % (lx, y + band / 2.0, _esc('%s  %s' % (str(cats[i])[:18], _disp(v)))))
    return ''.join(out)


def _svg_pie(cats, series, w, h, donut=False):
    import math
    vals = [(series[0]['data'][i] if i < len(series[0]['data']) else 0) for i in range(len(cats))] if series else []
    vals = [v if isinstance(v, (int, float)) else 0 for v in vals]
    total = sum(vals)
    cx, cy = w * 0.34, h / 2.0
    r = max(20.0, min(w * 0.30, h * 0.42))
    out = []
    if total <= 0:
        return '<text x="%d" y="%d" class="tk">No data</text>' % (int(cx), int(cy))
    ang = -math.pi / 2
    for i, v in enumerate(vals):
        frac = v / total
        a2 = ang + frac * 2 * math.pi
        col = _PALETTE[i % len(_PALETTE)]
        if frac >= 0.9999:                      # full circle: arc path degenerates
            out.append('<circle cx="%.1f" cy="%.1f" r="%.1f" fill="%s"/>' % (cx, cy, r, col))
        else:
            x1, y1 = cx + r * math.cos(ang), cy + r * math.sin(ang)
            x2, y2 = cx + r * math.cos(a2), cy + r * math.sin(a2)
            large = 1 if frac > 0.5 else 0
            out.append('<path d="M %.1f %.1f L %.1f %.1f A %.1f %.1f 0 %d 1 %.1f %.1f Z" fill="%s"/>'
                       % (cx, cy, x1, y1, r, r, large, x2, y2, col))
        ang = a2
    if donut:
        out.append('<circle cx="%.1f" cy="%.1f" r="%.1f" fill="#ffffff"/>' % (cx, cy, r * 0.55))
    # legend on the right
    ly = cy - min(len(cats), 8) * 8
    for i, cat in enumerate(cats[:8]):
        col = _PALETTE[i % len(_PALETTE)]
        pct = (vals[i] / total * 100) if total else 0
        out.append('<rect x="%.1f" y="%.1f" width="8" height="8" fill="%s"/>' % (w * 0.68, ly + i * 16, col))
        out.append('<text x="%.1f" y="%.1f" class="tk">%s (%.0f%%)</text>' % (w * 0.68 + 12, ly + i * 16 + 8, _esc(str(cat)[:16]), pct))
    return ''.join(out)

def _series_fills(series, state, grouped):
    """T1035: mirror the widget's fill precedence (Chart/index.jsx colorFor):
    per-series override (state.colors) -> per-chart barColor (ungrouped primary
    series) -> option chip hex from the aggregate (select groups) -> accent
    (ungrouped primary; literal hex shipped in the print state) -> _PALETTE."""
    ov = state.get('colors') if isinstance(state.get('colors'), dict) else {}
    bar_color = categorical_tone(hex_color(state.get('barColor')))
    accent = hex_color(state.get('accent'), _PALETTE[0])
    fills = []
    left_seen = 0
    for i, s in enumerate(series):
        name = s.get('name') or ''
        primary = (s.get('axis') != 'right') and left_seen == 0
        c, own = categorical_tone(hex_color(ov.get(name))), hex_color(s.get('color'))
        if not c and primary and not grouped:
            c = bar_color or own or accent
        if not c:
            c = own or _PALETTE[i % len(_PALETTE)]
        fills.append(c)
        if s.get('axis') != 'right':
            left_seen += 1
    return fills

def _chart_legend(series, fills=None):
    if len(series) < 2:
        return ''
    items = ''.join(
        '<span class="lg"><i style="background:%s"></i>%s</span>'
        % ((fills[i] if fills and i < len(fills) else _PALETTE[i % len(_PALETTE)]), _esc(s.get('name') or ''))
        for i, s in enumerate(series))
    return '<div class="legend">' + items + '</div>'