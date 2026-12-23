# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/pdf_route.py  (T1481)
# The route view on paper: the planned line, its legs, the stop list and the map
# image the plan composites into.
#
# It was written into pdf_views.py (T1396) the day after pdf_instruments.py gave
# instruments a registry, and grew that file by 190 lines in a week -- 17 short of
# its size ratchet. It does NOT move to pdf_instruments: a route is a VIEW of the
# same rows a table shows, not an instrument with its own state, and that split is
# a decision this file is not allowed to quietly undo. Its own module is the third
# answer: pdf_views keeps its headroom and the route keeps its layer.
#
# pdf_views re-exports every name below (KL-546), so pdf_render, pdf_widget and the
# tests reach them exactly where they always did.

import datetime as _dt
import math

from .observability.swallow import swallowed
from .pdf_common import _esc, _placeholder, _cell_html, hex_color, _PRINT_TZ
from .pdf_limits import MAX_STOPS, as_dict, cut, dicts, safe_float   # T2493
from .pdf_paint import _paint_css
from .pdf_map import route_map_data_uri   # T1406: the route's map, composited server-side


def _js_round(x):
    """JS Math.round: halves go UP. Python's round() goes to even (150 s -> 2 min on paper, 3 on screen)."""
    return int(x + 0.5) if x >= 0 else -int(-x + 0.5)

def _fmt_dist(m):
    """routeLinks.fmtDistance, mirrored: under 950 m in metres, under 10 km one decimal, else whole km."""
    if not isinstance(m, (int, float)) or isinstance(m, bool) or not math.isfinite(m):
        return ''
    if m < 950:
        return '%d m' % _js_round(m)
    km = m / 1000.0
    return ('%.1f km' % km) if km < 10 else ('%d km' % _js_round(km))

def _fmt_dur(sec):
    """routeLinks.fmtDuration, mirrored: minutes under an hour, else 'h h MM min'."""
    if not isinstance(sec, (int, float)) or isinstance(sec, bool) or not math.isfinite(sec):
        return ''
    mins = _js_round(sec / 60.0)
    if mins < 60:
        return '%d min' % mins
    h, rest = divmod(mins, 60)
    return ('%d h' % h) + ((' %02d min' % rest) if rest else '')

def _metres(obj, m_key, km_key):
    """The publisher speaks km/min (T1396 4e116313), the response m/s: accept either, format in metres/seconds."""
    v = obj.get(m_key)
    if v is None and obj.get(km_key) is not None:
        v = safe_float(obj[km_key], None)
        v = v * 1000.0 if v is not None else None
    return v

def _seconds(obj, s_key, min_key):
    v = obj.get(s_key)
    if v is None and obj.get(min_key) is not None:
        v = safe_float(obj[min_key], None)
        v = v * 60.0 if v is not None else None
    return v

def _leg_html(leg):
    """The screen's leg line under a stop: '+12.3 km · 18 min'; no time = no dot (local engine)."""
    if not isinstance(leg, dict):
        return ''
    d = _fmt_dist(_metres(leg, 'distance_m', 'km'))
    if not d:
        return ''
    sec = _seconds(leg, 'duration_s', 'min')
    t = _fmt_dur(sec) if sec is not None else ''
    return '<div class="rt-leg">+%s%s</div>' % (_esc(d), (' · ' + _esc(t)) if t else '')

def _planned_line(ms):
    """T1372 S2 -> T1396: `route.computedAt` (epoch ms) = when THIS ordering was
    settled (re-solving to the same order keeps it). Present only while the run
    on screen IS the saved one (the widget gates it), so the date needs no
    hedge; absent -> nothing printed. Formatted in the sheet's own timezone."""
    if ms is None:
        return ''
    try:
        ms = float(ms)
    except (TypeError, ValueError):
        return ''
    tz = None
    try:
        from zoneinfo import ZoneInfo
        name = _PRINT_TZ.get()
        tz = ZoneInfo(name) if name else None
    except Exception:   # noqa: BLE001 -- an unknown zone name prints in UTC rather than not at all
        tz = swallowed('pdf_route._planned_line.tz', None, tz=_PRINT_TZ.get())
    try:
        dt = _dt.datetime.fromtimestamp(ms / 1000.0, tz or _dt.timezone.utc)
    except (OverflowError, OSError, ValueError):
        return ''
    return '<div class="rt-planned">Planned %s</div>' % _esc(dt.strftime('%-d %b %Y, %H:%M'))


def _legend_html(groups):
    """T2151: what the pin colours mean (RouteLegend.jsx): the map printed in colour
    has to say what the colours are. [{kind, title, opts: [{title, color}]}]."""
    groups = [g for g in (groups if isinstance(groups, list) else []) if isinstance(g, dict)]
    both = len(groups) > 1
    out = []
    for g in groups:
        ring = g.get('kind') == 'ring'
        items = []
        for o in dicts(g.get('opts'))[:100]:
            if not hex_color(o.get('color')):
                continue
            dot = ('border:2px solid %s' if (ring and both) else 'background:%s') % o['color']
            items.append('<span style="display:inline-flex;align-items:center;gap:3px;margin-right:8px">'
                         '<span style="display:inline-block;width:9px;height:9px;border-radius:50%%;box-sizing:border-box;%s"></span>%s</span>'
                         % (dot, _esc(o.get('title') or '')))
        if items:
            name = 'Pin outline' if (ring and both) else 'Pin colour'
            out.append('<div class="rt-planned">%s: %s &nbsp; %s</div>' % (name, _esc(g.get('title') or ''), ''.join(items)))
    return ''.join(out)


def _render_route(rows, route, field_ids=None, paint=None):
    """T1396: the planned run, on paper, in the ORDER the pins carry.

    Sequence rides the contract's `rowOrder` exactly like the tree (T1395):
    _view_rows hands the stops back in plan order, this function does not
    re-sort. `route` is the widget's plan as the screen shows it, not values:
    `stops` = [{rowid, n}] (n = the number on the pin -- kept per rowid so a stop
    the role may not see, which never arrives, does not renumber the ones after
    it), `legs` = [{from, to, distance_m, duration_s}] counting ARCS, not stops
    (41 stops round trip = 42 legs, the closing leg home included -- measured
    by the Route map session), `start`/`end` = the configured addresses,
    `engine` = 'osrm' | 'local', legs/totals in km+min (the publisher's units) or
    metres+seconds (the response's) -- both accepted, one formatter.
    Label and address come from the FETCHED row (role-gated; the address is the
    Location cell already flattened by router_export._flatten_cell).

    A leg is matched by where it ARRIVES (`to`), never by position: any shape
    that implies leg[i] belongs to stop[i] puts the wrong distance next to
    every customer and ships green. `engine == 'local'` is printed as TEXT --
    straight-line legs, no driving times -- because a driver reads crow-flies
    kilometres as road kilometres otherwise. No map image: tiles would need a
    fetch the print server does not do; the ticket says so in plain words.
    No plan on screen = no print state = the widget is a placeholder, never an
    unplanned list called a route.
    """
    legs = dicts(route.get('legs'))
    stops = dicts(route.get('stops'))
    arriving = {str(l.get('to')): l for l in legs}
    nmap = {str(s.get('rowid')): s.get('n') for s in stops}
    fills = {str(s.get('rowid')): s.get('fill') for s in stops if hex_color(s.get('fill'))}
    # Field ids: explicit in `route` when given, else the contract's fieldIds as the
    # publisher orders them -- [label, location]; a lone id is the Location field.
    fids = [str(f) for f in (field_ids or []) if f]
    label_fid = str(route.get('labelFieldId') or (fids[0] if len(fids) >= 2 else ''))
    loc_fid = str(route.get('locationFieldId') or (fids[-1] if fids else ''))
    start, end = as_dict(route.get('start')), as_dict(route.get('end'))
    rows, more = cut([r for r in rows if r.get('kind') == 'data'], MAX_STOPS, 'stops')     # T2493 (R2-68)
    points = bool(route.get('points'))   # T2126: pins only -- no start, numbers, legs or totals
    out = [_planned_line(route.get('computedAt'))]
    _map = route_map_data_uri(route)          # T1406: '' without geometry -> the list alone, as before
    if _map:
        out.append('<div class="rt-map"><img src="%s" alt="Route map"/></div>' % _map)
    out.append(_legend_html(route.get('legend')))
    if route.get('engine') == 'local':
        out.append('<div class="rt-note">Straight-line order (%s) '
                   '&mdash; distances are as the crow flies, no driving times.</div>'
                   % ('the route service has no roads near a stop' if route.get('reason') == 'no_roads'
                      else 'routing server unavailable'))
    if not points:
        out.append('<div class="rt-row rt-end"><span class="rt-flag">Start</span><div class="rt-tx"><div class="rt-lb">%s</div></div></div>'
                   % _esc(start.get('label') or start.get('address') or ''))
    n = 0
    for r in rows:
        if r.get('kind') != 'data':
            continue
        n += 1
        rid = str(r.get('rowid'))
        addr = ((r.get('val') or {}).get(loc_fid) or '') if loc_fid else ''
        # T1437: the same two channels the screen paints the stop row with. The
        # background and the left border ride inline, exactly as the table and the
        # cards do -- a rule that colours a stop on the map has to colour it here,
        # or the paper quietly disagrees with the screen (the T1413 shape).
        _p = paint(rid) if paint else None
        _sty = _paint_css(_p) if _p else ''
        _dot = fills.get(rid)
        out.append('<div class="rt-row"%s><span class="rt-n"%s>%s</span><div class="rt-tx"><div class="rt-lb">%s</div>%s%s</div></div>'
                   % ((' style="%s"' % _sty) if _sty else '', (' style="background:%s"' % _dot) if _dot else '',
                      '' if points else _esc(str(nmap.get(rid) or n)), _cell_html(r, label_fid) if label_fid else '',
                      ('<div class="rt-ad">%s</div>' % _esc(addr)) if addr else '', _leg_html(arriving.get(rid))))
    if n == 0:
        return _placeholder('No stops')
    out.append(more)
    closing = arriving.get('end')
    if closing:
        lbl = 'Back to start' if end.get('mode') == 'same' else (end.get('label') or end.get('address') or 'End')
        out.append('<div class="rt-row rt-end"><span class="rt-flag">End</span><div class="rt-tx"><div class="rt-lb">%s</div>%s</div></div>'
                   % (_esc(lbl), _leg_html(closing)))
    totals = dict(as_dict(route.get('totals')), **{k: route[k] for k in ('total_distance_m', 'total_duration_s') if route.get(k) is not None})
    tot = _fmt_dist(_metres(totals, 'total_distance_m', 'km'))
    if tot:
        tsec = _seconds(totals, 'total_duration_s', 'min')
        td = _fmt_dur(tsec) if tsec is not None else ''
        out.append('<div class="rt-total">Total: %s%s</div>' % (_esc(tot), (' &middot; ' + _esc(td)) if td else ''))
    return '<div class="route">%s</div>' % ''.join(out)
