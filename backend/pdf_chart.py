# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/pdf_chart.py  (T1481)
# The chart painter: a widget's chart print state -> one inline SVG.
#
# It lived in pdf_render.py, the hub, and pdf_widget reached back into the hub for
# it with a deferred import inside render_widget -- one of the six two-node cycles
# T1481 cut. Nothing here depends on a painter above it: the aggregation comes
# from router_chart (deferred, because that router imports the print stack) and
# the drawing from pdf_svg, so pdf_widget can now import this module normally.

import json

from .observability.swallow import swallowed
from .pdf_common import _placeholder, widget_id_of, _PRINT_LOCALE
from .pdf_limits import MAX_CHART_PX, safe_int
from .pdf_svg import (_svg_bar, _svg_line, _svg_area, _svg_scatter, _svg_funnel,
                      _svg_pie, _series_fills, _chart_legend)
from .pdf_progress import bar_tone, render_progress   # T2169

def _render_chart(w, state, current, page_id):
    from .router_chart import _chart_aggregate               # local: avoid import cycle
    wid = widget_id_of(w)
    table_id = state.get('tableId')
    body = dict(state.get('chartBody') or {})
    if table_id is None or not body.get('x'):
        return _placeholder('Chart not configured')
    body['pageId'] = page_id
    body['widgetId'] = wid
    try:
        # T1111: the CORE, not the endpoint -- there is no Request in a print.
        data = json.loads(_chart_aggregate(str(table_id), body, current, _PRINT_LOCALE.get()).body) or {}
    except Exception:
        return swallowed('pdf_render._render_chart', _placeholder('Chart data unavailable'), table_id=table_id)

    cats = data.get('categories') or []
    series = [s for s in (data.get('series') or []) if isinstance(s, dict)]
    if not cats or not series:
        return _placeholder('No chart data')

    ctype = str(state.get('chartType') or 'bar').lower()
    # T2169: the progress bar has no axes and its own block (bar + legend with
    # counts), so it answers before the axis-chart geometry below is computed.
    if ctype == 'progress':
        return render_progress(data, state, wid)

    grouped = bool((data.get('meta') or {}).get('grouped'))
    if ctype == 'scatter':   # T2396: a pastel dot vanishes on white paper, as on the screen
        series = [dict(s, color=bar_tone(s['color'])) if s.get('color') else s for s in series]
    fills = _series_fills(series, state, grouped)

    horizontal = str(state.get('orientation') or 'vertical').lower() == 'horizontal'
    stacked = str(state.get('stacking') or 'none').lower() != 'none'
    vw, vh = 640, safe_int(state.get('heightPx') or 260, 260, 220, MAX_CHART_PX)      # T2493 (R2-67)

    # T1527: every type the screen offers has an arm here, and the `else` is now
    # reachable only by a type that does not exist. It used to catch `scatter`, which
    # the config panel has offered since S5 -- so a scatter chart printed as BARS: not
    # a blank box somebody reports on day one, but a wrong chart that looks right.
    # check_chart_type_parity.py compares the dropdown's options, the screen arms in
    # Chart/chartInner.jsx and this dispatch, so a type cannot reach the screen without
    # reaching paper.
    if ctype in ('pie', 'donut'):
        inner = _svg_pie(cats, series, vw, vh, donut=(ctype == 'donut'))
        legend = ''
    elif ctype == 'funnel':
        inner = _svg_funnel(cats, series, vw, vh, fills=fills)
        legend = ''
    elif ctype == 'area':
        inner = _svg_area(cats, series, vw, vh, fills=fills, y2type=state.get('y2Type'))
        legend = _chart_legend(series, fills)
    elif ctype == 'scatter':
        inner = _svg_scatter(cats, series, vw, vh, fills=fills, y2type=state.get('y2Type'))
        legend = _chart_legend(series, fills)
    elif ctype == 'line':
        inner = _svg_line(cats, series, vw, vh, fills=fills, y2type=state.get('y2Type'))
        legend = _chart_legend(series, fills)
    else:
        inner = _svg_bar(cats, series, vw, vh, horizontal=horizontal, stacked=stacked, fills=fills, y2type=state.get('y2Type'))
        legend = _chart_legend(series, fills)
    return ('<div class="chart"><svg viewBox="0 0 %d %d" preserveAspectRatio="xMidYMid meet">%s</svg>%s</div>'
            % (vw, vh, inner, legend))
