# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/pdf_views.py  (T45 / T1179 S2)
# One renderer per view type -- table, cards, kanban, calendar, timeline -- each
# painting the view the way the SCREEN shows it, from the print state the browser
# published (hooks/usePrintState.js).
#
# Adding a new view type means adding it here AND registering its print state on
# the client; a view with no print state is skipped, never printed unfiltered.
from .router_export import (
    _build_export, _col_align, _disp, _field_map, _fid_int,
)
import datetime as _dt
from .pdf_common import _esc, _placeholder, _cell_html, widget_config, widget_id_of, _PRINT_TZ, _PRINT_LOCALE, _REFLECT_COLORS, _PRINT_DRAFT

from .pdf_paint import _build_row_paint, _paint_css
from .pdf_images import _cell_files_html
from .pdf_data import _raw_cells   # T1481: was a deferred import from the hub, inside _render_table
from .pdf_route import (                             # noqa: F401  (T1481: re-export, KL-546)
    _render_route, _js_round, _fmt_dist, _fmt_dur, _metres, _seconds, _leg_html, _planned_line,
)

# ── column proportions (T774) ────────────────────────────────────────────────
# `table-layout:fixed` with no declared widths means "100%/n per column" -- every
# column equally wide, which matches the screen only by accident. The client sends
# each visible column's on-screen px width; here it becomes a share of the printed
# table. Widths are OPTIONAL: a payload without them (older client, a host with no
# table instance) returns '' and the table keeps the previous equal split.
_MIN_COL_PCT  = 3.0     # below this a chip / date no longer fits on paper

_LEAD_COL_PCT = 4.0     # the row-number column: narrow, fixed, never sent by the client
_TREE_LEAD_COL_PCT = 7.0     # T2151: 'Level' and 2.1.1 wrapped at 4% (seen on the sandbox PDF)

def _colgroup(col_models, cols, lead_pct=_LEAD_COL_PCT):
    """<colgroup> mirroring the grid's proportions, or '' when nothing usable came in.

    `cols` is the client's column list ({fieldId, header, width?}) covering the DATA
    columns only -- the row-number lead is added server-side, so it is matched here
    by col_models and given a fixed narrow share.

    Built by concatenation on purpose: the output contains a literal `%`, and
    %-formatting would read it as a conversion specifier (ValueError trap, see
    INSTRUKCJA Key learnings).
    """
    ncol = len(col_models or [])
    if ncol <= 0:
        return ''
    lead = col_models[0] == '__rownum__'
    px = []
    for c in (cols or []):
        try:
            w = float((c or {}).get('width') or 0)
        except (TypeError, ValueError):
            w = 0.0
        px.append(w if w > 0 else 0.0)
    if len(px) != ncol - (1 if lead else 0) or not any(px):
        return ''                       # widths absent or out of step -> equal columns
    avg = sum(px) / len(px)
    px = [w if w > 0 else avg for w in px]      # a single missing width -> the average

    budget = 100.0 - (lead_pct if lead else 0.0)
    total  = sum(px)
    pcts   = [w / total * budget for w in px]
    floor  = min(_MIN_COL_PCT, budget / len(pcts))   # never let the floor exceed an equal share
    # Lift the too-narrow columns to the floor, taking it back from the wide ones in
    # proportion to how much room they have above it.
    for _ in range(4):
        deficit = sum(floor - p for p in pcts if p < floor)
        if deficit <= 0.001:
            break
        donors = sum(p - floor for p in pcts if p > floor)
        if donors <= 0:
            break
        pcts = [floor if p < floor else p - (p - floor) * (deficit / donors) for p in pcts]
    scale = budget / (sum(pcts) or 1.0)
    pcts = [p * scale for p in pcts]

    parts = ['<colgroup>']
    if lead:
        parts.append('<col style="width:' + ('%.3f' % lead_pct) + '%"/>')
    for p in pcts:
        parts.append('<col style="width:' + ('%.3f' % p) + '%"/>')
    parts.append('</colgroup>')
    return ''.join(parts)

# ── table widget (the whole point of server-side rendering) ──────────────────
def _render_table(w, state, current, page_id):
    wid = widget_id_of(w)
    table_id = state.get('tableId') or ((w.get('shared') or {}).get('tableId')) or widget_config(w).get('tableId')
    if table_id is None:
        return _placeholder('No table selected')

    body = {
        'columns':      state.get('columns') or [],
        'filters':      state.get('filters') or '',
        'groupBy':      state.get('groupBy') or [],
        'aggregations': state.get('aggregations') or [],
        'search':       state.get('search') or '',
        'sort':         state.get('sort') or [],
        'rowOrder':     state.get('rowOrder') or [],
        'rowNumbers':   state.get('rowNumbers') or 'none',
        'hierarchy':    state.get('hierarchy'),   # T2151: backend/export_tree.py
        'pageId':       page_id,
        'widgetId':     state.get('actionWidgetId') or wid,
        'dateDisplay':  True,          # T803: dates as the grid shows them, not ISO
        'tz':           _PRINT_TZ.get(),
        # T882: _build_export resolves the widget through the page config to gate
        # the operation, so it must look in the namespace THIS document is printed
        # from -- otherwise a widget that exists only in the draft (added and not
        # yet published) refuses to print. Same flag the route already set on
        # _PRINT_DRAFT; interface_namespace still gates draft on can_design.
        'draft':        _PRINT_DRAFT.get(),
    }
    if isinstance(state.get('scopeRowIds'), list):
        body['scopeRowIds'] = state['scopeRowIds']
    if not body['columns']:
        return _placeholder('No visible columns')

    # limit=0 inside -> ALL filtered rows, not the ~200 the virtualized grid holds.
    headers, rows, col_models, _grouped = _build_export(table_id, body, current,
                                                        locale=_PRINT_LOCALE.get())   # T1111

    # T288: row colour rules onto paper. need_probe: table chips are positional
    # over VISIBLE columns, so a hidden fromField channel needs its own fetch.
    probe_fid = (body['columns'][0] or {}).get('fieldId')
    paint = _build_row_paint(table_id, state, state.get('colorRules'), current, page_id,
                             body['widgetId'], probe_fid, need_probe=True)

    # T731: image columns print as PICTURES, like everywhere else. The export matrix
    # flattens a file cell to its name, so the raw values for those columns are
    # fetched once for the printed rows; the shared _inline_image cache means a
    # repeated avatar is downloaded a single time per document. Lookup/Formula
    # columns are probed too -- a photo pulled from a linked row (field 9171 on
    # table 868 is exactly that) is a lookup, not a native file field. Non-image
    # values simply resolve to None and fall back to the flattened text.
    fmap_t = _field_map(int(table_id))
    _IMG_MODELS = ('filefield', 'formulafield', 'lookupfield')
    # T777: keyed by the index in the RENDERED row, not in the client's column list.
    # _build_export prepends the row-number lead to cells / chips / headers /
    # col_models, so with '#' on, every data column sits one place to the right of
    # where the client counts it -- without this offset the first column's photo
    # printed inside the row-number cell and the last image column got no picture at
    # all. Same detector as _colgroup and _write_pdf use for the lead (T774).
    _lead = 1 if (col_models and col_models[0] == '__rownum__') else 0
    img_cols = {}
    for i, c in enumerate(body['columns']):
        fid = _fid_int(str((c or {}).get('fieldId') or ''))
        if fid is not None and fmap_t.get(fid, ('', ''))[1] in _IMG_MODELS:
            # T799: the printout follows the SCREEN. A column switched to list mode
            # shows file names in the cell, so it prints them too (the client sends
            # the widget's attachmentDisplayMode per column); anything else -- the
            # default included -- prints the pictures the cell shows.
            if str((c or {}).get('attachmentDisplayMode') or 'thumbnails') == 'list':
                continue
            img_cols[i + _lead] = c.get('fieldId')
    img_raw = _raw_cells(table_id, list(img_cols.values()),
                         [er.get('rowid') for er in rows if er.get('kind') == 'data'],
                         current, page_id, body['widgetId']) if img_cols else {}

    aligns = [_col_align(m) for m in col_models]
    # T774: the printout keeps the SCREEN's column proportions (or falls back to the
    # equal split when the client sent no widths).
    out = ['<table class="grid">', _colgroup(col_models, body['columns'], _TREE_LEAD_COL_PCT if headers[:1] == ['Level'] else _LEAD_COL_PCT), '<thead><tr>']
    for i, h in enumerate(headers):
        out.append('<th class="a-%s">%s</th>' % (aligns[i] if i < len(aligns) else 'left', _esc(h)))
    out.append('</tr></thead><tbody>')

    ncol = len(headers)
    for er in rows:
        kind = er.get('kind')
        cells = er.get('cells') or []
        chips = er.get('chips') or []
        if kind == 'group':
            label = _disp(cells[0] if cells else '')
            out.append('<tr class="grp"><td colspan="%d">%s</td></tr>' % (ncol, _esc(label)))
            continue
        cls = {'subtotal': ' class="sub"', 'grandtotal': ' class="tot"'}.get(kind, '')
        # T288: background+text on the row, the 3px accent on its first cell
        # (a border on <tr> prints unreliably in Chromium).
        p = paint(er.get('rowid')) if (paint and kind == 'data') else None
        bg_css = _paint_css((p[0], p[1], None)) if p else ''
        bd_css = _paint_css((None, None, p[2])) if p else ''
        # T2151: the hierarchy as the screen draws it (T2085): the level is an indent
        # inside the first data cell, a parent is bold, a root parent is shaded unless
        # a colour rule already paints the row.
        tree = er.get('tree') if kind == 'data' else None
        tree_css = ''
        if tree and tree.get('path'):
            # T2274: a path row (an ancestor kept only for a hit under it) prints the
            # way the screen draws it -- muted, and no colour rule paint (Tree widget).
            bg_css = 'color:#9ca3af;'
            bd_css = ''
        if tree:
            tree_css = 'padding-left:%dpx;' % (5 + tree['depth'] * 10)
            if tree['hasKids']:
                tree_css += 'font-weight:600;'
                if tree['depth'] == 0 and 'background' not in bg_css:
                    bg_css += 'background:#f3f4f6;'
        out.append('<tr%s%s>' % (cls, (' style="%s"' % bg_css) if bg_css else ''))
        for ci in range(ncol):
            v = cells[ci] if ci < len(cells) else ''
            ch = chips[ci] if ci < len(chips) else None
            a = aligns[ci] if ci < len(aligns) else 'left'
            if kind == 'data' and ch:
                inner = ''.join(
                    '<span class="chip" style="background:%s;color:%s">%s</span>' % (_esc(bg), _esc(fg), _esc(txt))
                    for (txt, bg, fg) in ch)
            elif kind == 'data' and ci in img_cols:
                # T799: every file in the cell, not just the first -- the flattened
                # text is the fallback for what has no picture at all (a .zip).
                inner = (_cell_files_html((img_raw.get(er.get('rowid')) or {}).get(img_cols[ci]))
                         or _esc(_disp(v)))
            else:
                inner = _esc(_disp(v))
            cell_css = (bd_css if ci == 0 else '') + (tree_css if ci == _lead else '')
            st = (' style="%s"' % cell_css) if cell_css else ''
            out.append('<td class="a-%s"%s>%s</td>' % (a, st, inner))
        out.append('</tr>')
    out.append('</tbody></table>')
    if not rows:
        out.append('<div class="ph">No rows</div>')
    return ''.join(out)

_CARD_LIMIT = 400          # cards on one printout; beyond this the document is unusable

def _card_fields(card):
    """The card's text slots, in render order. v2 = slot1 + slot2Fields; legacy =
    lines[].fields[] (MiniatureCard keeps both alive, so the printout must too)."""
    s1 = card.get('slot1FieldId')
    s2 = [f.get('fieldId') for f in (card.get('slot2Fields') or []) if isinstance(f, dict) and f.get('fieldId')]
    if s1 or s2:
        return s1, [(f.get('fieldId'), (f.get('label') or '')) for f in (card.get('slot2Fields') or [])
                    if isinstance(f, dict) and f.get('fieldId')]
    lines = card.get('lines') or []
    flat = [(f.get('fieldId'), '') for ln in lines for f in (ln.get('fields') or [])
            if isinstance(f, dict) and f.get('fieldId')]
    return (flat[0][0] if flat else None), flat[1:]

# T795/T802: card metrics on paper, derived from the SCREEN metrics the client
# sends (Gallery cardSize S/M/L -> photoHeight 64/128/256 px, minW 150/210/300).
# NOT copied 1:1 -- a printed card runs at roughly 72% of its screen counterpart,
# so ONE named scale carries that relation for both the photo box and the column
# floor; same idea as _EV_PRINT for calendar chips. A view that sends nothing
# (list, kanban) keeps the CSS defaults and prints exactly as before.
_CARD_PRINT_SCALE = 0.72

_PH_PRINT_MIN, _PH_PRINT_MAX = 48, 150

_PH_PRINT_MIN, _PH_PRINT_MAX = 48, 150

_MINW_PRINT_MIN, _MINW_PRINT_MAX = 80, 260

_MINW_PRINT_MIN, _MINW_PRINT_MAX = 80, 260

# Screen card metrics per gallery cardSize -- mirrors CARD_CFG in
# Gallery/index.jsx. Only needed for the SYNTHESIZED state (_synth_linked_state);
# a mounted widget sends its own numbers, so the two cannot silently drift apart.
_CARD_CFG_PX = {'S': {'photoHeight': 64, 'minW': 150},
                'M': {'photoHeight': 128, 'minW': 210},
                'L': {'photoHeight': 256, 'minW': 300}}

def _card_photo_h(card):
    """px for --ph-h, or None when the view does not describe its photo box."""
    try:
        h = float(card.get('photoHeight') or 0)
    except (TypeError, ValueError):
        return None
    if h <= 0:
        return None
    return max(_PH_PRINT_MIN, min(_PH_PRINT_MAX, int(round(h * _CARD_PRINT_SCALE))))

def _card_min_w(card):
    """T802: px for --cd-min, the narrowest a gallery card may get before the grid
    drops a column. The COUNT is deliberately not computed here: auto-fill lets
    Chromium measure the widget's real printed box, so the widget's span and the
    page orientation are honoured without the renderer knowing either."""
    try:
        w = float(card.get('minW') or 0)
    except (TypeError, ValueError):
        return None
    if w <= 0:
        return None
    return max(_MINW_PRINT_MIN, min(_MINW_PRINT_MAX, int(round(w * _CARD_PRINT_SCALE))))

def _card_html(row, card, photos, compact=False, paint=None):
    s1, rest = _card_fields(card)
    side = card.get('photoSide') or 'left'
    img = photos.get(row.get('rowid'))
    ph_h = _card_photo_h(card) if side == 'top' else None
    photo = ('<div class="cd-ph"%s><img src="%s"/></div>'
             % ((' style="--ph-h:%dpx"' % ph_h) if ph_h else '', _esc(img))) if img else ''
    head = ('<div class="cd-1">%s</div>' % _cell_html(row, s1)) if s1 else ''
    body = ''.join('<div class="cd-2">%s%s</div>'
                   % (('<span class="cd-lb">%s</span> ' % _esc(lb)) if lb else '', _cell_html(row, f))
                   for f, lb in rest)
    inner = '<div class="cd-tx">%s%s</div>' % (head, body)
    cls = 'cd' + (' cd-top' if side == 'top' else '') + (' cd-c' if compact else '')
    # T288: card tint + left accent, same channels the screen paints with.
    css = _paint_css(paint(row.get('rowid'), row.get('chips')) if paint else None)
    st = (' style="%s"' % css) if css else ''
    if side == 'right':
        return '<div class="%s"%s>%s%s</div>' % (cls, st, inner, photo)
    return '<div class="%s"%s>%s%s</div>' % (cls, st, photo, inner)

def _render_cards(rows, card, photos, layout='list', paint=None):
    """list = one card per row (stacked); gallery = a grid of cards."""
    out, n = [], 0
    for r in rows:
        if r['kind'] == 'group':
            out.append('<div class="grp-h">%s</div>' % _esc(r['label']))
            continue
        if n >= _CARD_LIMIT:
            break
        out.append(_card_html(r, card, photos, paint=paint))
        n += 1
    if not out:
        return _placeholder('No records')
    wrap = 'cards-grid' if layout == 'gallery' else 'cards-list'
    # T802: the gallery's own column floor rides along, so the printed grid counts
    # its columns the way the screen does (auto-fill) instead of a fixed four.
    min_w = _card_min_w(card) if layout == 'gallery' else None
    wrap_st = (' style="--cd-min:%dpx"' % min_w) if min_w else ''
    more = ('<div class="ph">+ %d more records (not printed)</div>'
            % (len([r for r in rows if r['kind'] == 'data']) - n)) if n >= _CARD_LIMIT else ''
    return '<div class="%s"%s>%s</div>%s' % (wrap, wrap_st, ''.join(out), more)

def _render_tree(rows, tree, card, photos, paint=None):
    """T1395: the tree, on paper, in the ORDER the screen showed it.

    Sequence rides the contract's existing `rowOrder` (router_export applies it
    as a rank map, unlisted rows last) -- _view_rows hands the rows back already
    in that order, so this function does not re-sort. What the client adds is
    only what no query can express: `tree.rows` = {rowid: {depth, path}} from
    its own flattened walk (expansion state and the T1393 keep-the-family filter
    included), and `tree.labels` = {fieldId: label}. The hierarchy is NOT
    rebuilt here: the parent walk, the sibling sort and the role-aware predicate
    live in treeModel/conditionEval, and a copy of each would be the second
    filter semantics pdf_render.py's header forbids. Scope is by id (contract
    `scope`): a row the role may not see never arrives.

    Row height on paper = labels from 2 lines up (rowHeight >= 1), compact card
    at 1 line. The photo box keeps the paper's standard (.cd-ph, 44 px): a
    PX_MAP-sized thumbnail needs a CSS change in pdf_common, and a wrong photo
    size is cheaper than a wrong row order.
    """
    meta = tree.get('rows') or {}
    rh = tree.get('rowHeight')
    try:
        rh = int(rh)
    except (TypeError, ValueError):
        rh = 2
    labels = tree.get('labels') or {}
    # Screen falls back to the field title for an untouched label; paper does
    # not (_card_fields). The client resolves labels; paper obeys rowHeight.
    card2 = dict(card or {})
    s2 = [f for f in (card.get('slot2Fields') or []) if isinstance(f, dict)]
    card2['slot2Fields'] = ([dict(f, label=(f.get('label') or labels.get(str(f.get('fieldId')), ''))) for f in s2]
                            if rh >= 1 else [dict(f, label='') for f in s2])
    out = []
    for r in rows:
        if r.get('kind') != 'data':
            continue
        m = meta.get(str(r.get('rowid'))) or meta.get(r.get('rowid')) or {}
        path = bool(m.get('path'))
        depth = max(0, int(m.get('depth') or 0))
        # A path row keeps its muting and gets NO rule colour -- T1394's decision, mirrored.
        html = _card_html(r, card2, photos, compact=(rh == 0), paint=(None if path else paint))
        out.append('<div class="tr-row%s" style="margin-left:%dpx"%s>%s</div>'
                   % (' tr-path' if path else '', depth * 14, ' data-tree-path="1"' if path else '', html))
    if not out:
        return _placeholder('No records')
    return '<div class="tree">%s</div>' % ''.join(out)


def _render_kanban(rows, kb, card, photos, paint=None):
    """The board, flattened onto paper: the SAME columns the user sees, in the same
    order. The client sends the resolved column list (it already computed it -- option
    order, designer reordering, hidden stacks, hide-empty, Uncategorized), so the
    printout cannot drift from the screen by re-deriving it here from raw config."""
    stack_fid = kb.get('stackFieldId')
    cols = [c for c in (kb.get('columns') or []) if isinstance(c, dict) and c.get('key')]
    if not stack_fid or not cols:
        return _placeholder('Kanban has no columns')

    buckets = {}
    for r in rows:
        if r['kind'] != 'data':
            continue
        key = (r['val'].get(stack_fid) or '').strip() or '__none__'
        buckets.setdefault(key, []).append(r)

    out = []
    for c in cols:
        key = str(c['key'])
        cards = buckets.get(key, [])
        label = c.get('label') or ('Uncategorized' if key == '__none__' else key)
        cnt = (' <span class="cnt">(%d)</span>' % len(cards)) if kb.get('showCount') is not False else ''
        out.append('<div class="kb-col"><div class="kb-h">%s%s</div>%s</div>'
                   % (_esc(label), cnt,
                      ''.join(_card_html(r, card, photos, compact=True, paint=paint) for r in cards[:_CARD_LIMIT])
                      or '<div class="ph">—</div>'))
    return '<div class="kb" style="grid-template-columns:repeat(%d,1fr)">%s</div>' % (len(cols), ''.join(out))

_MONTHS = ['January', 'February', 'March', 'April', 'May', 'June',
           'July', 'August', 'September', 'October', 'November', 'December']

# T744b: print metrics per eventSize, mirroring EVENT_SIZE in Calendar/index.jsx.
# NOT the same pixels -- a sheet of paper is denser than a screen, and M is
# deliberately today's printed chip, so the default output does not shift. What is
# mirrored is the RATIO between the steps: raising eventSize raises the image, the
# line height and (at L/XL, exactly like the screen) the text.
_EV_PRINT = {
    'XS': ('7.5px', '8px', '0px 3px', '9px'),
    'S':  ('8px', '9px', '1px 3px', '10px'),
    'M':  ('8px', '10px', '1px 3px', '11px'),
    'L':  ('9px', '12px', '2px 4px', '14px'),
    'XL': ('9.5px', '14px', '2px 4px', '16px'),
}

def _cal_ev_vars(cal):
    """Inline CSS variables for the day-cell chips. Unknown / absent -> M."""
    fs, img, pad, h = _EV_PRINT.get(str(cal.get('eventSize') or 'M').strip().upper(), _EV_PRINT['M'])
    return ('--cal-ev-fs:%s;--cal-ev-img:%s;--cal-ev-pad:%s;--cal-ev-h:%s;' % (fs, img, pad, h))

# T1811: the span arithmetic lives in its own module -- pure functions, one
# case table shared with the screen's copy. See backend/calendar_spans.py.
from .calendar_spans import _MAX_SPAN_DAYS, _day_key, _span_keys, _span_seg   # noqa: F401
from .pdf_special_days import _special_day_css, _special_day_label   # T2151


def _render_calendar(rows, cal, paint=None, photo_fetch=None, special=None):
    """The month the user is looking at (cursor travels in the print state), as a
    real 7-column month grid with each record on its day -- not a list of dates."""
    import calendar as _cal
    import datetime as _dt
    date_fid = cal.get('dateFieldId')
    # T1811: absent on every calendar today, and absent from the print state until
    # the screen side sends it -- `None` then makes _span_keys return the single
    # start day, i.e. exactly the behaviour this renderer had before.
    end_fid = cal.get('endFieldId')
    if not date_fid:
        return _placeholder('Calendar has no date field')

    # T278: a non-month scale prints as the day strip the user was looking at.
    # The client sends the exact visible day list (weekend mode already applied),
    # so the server never re-derives Monday alignment; spans longer than a week
    # wrap into rows of up to 7 columns to stay printable. Unlike the month grid
    # there is NO per-day event cap -- a day column exists to show everything.
    # T287: one event chip, shared by the month grid and the T278 day strip; an
    # empty title prints '(untitled)' (same fallback as the widget) instead of
    # collapsing into a bare stripe.
    # T288: colour comes from the shared painter (condition rules resolved by the
    # server's filter engine -> pastel mix, then the fromField chips) with the
    # legacy pre-T276 colorByFieldId chips kept as the calendar's own last
    # fallback -- the exact resolution order of the widget's eventStyle().
    color_on = _REFLECT_COLORS.get()
    # T2151: special days (T2050) -- `special(from, to)` -> ({iso: [labels]}, colour).
    # The cell's background plus a short label, never an event; the same drawing on
    # the month grid and the day strip.
    marks, mark_color = {}, None

    def _day_mark(iso):
        labs = marks.get(iso)
        if labs is None:
            return '', ''
        text = ' \u00b7 '.join(l for l in labs if l)
        return (_special_day_css(mark_color) if color_on else ''), _special_day_label(text, mark_color if color_on else None)

    img_side = 'right' if cal.get('labelImageSide') == 'right' else 'left'   # T291
    photos = {}   # T298: filled per branch, for the events that WILL print

    def _cal_event(r, title_fid, key=None, week_start=False):
        # T1811: the two rules that make one run read as one run rather than as
        # N identical events, copied from the screen (Calendar/chips.jsx) so the
        # printout is the same drawing:
        #   * an edge that CONTINUES is square. A chip rounded on all four
        #     corners in the middle of a run says "this ends here", five times.
        #   * the label is written on the first day of the run and again on the
        #     first column of each printed week row, never in between. Repeating
        #     it everywhere makes three days of one meeting look like three
        #     meetings; omitting it entirely leaves a week row whose bar arrives
        #     unnamed. The maintainer chose flat edges over a continuous bar (2026-09-22).
        # ⚠ Paper loses the escape hatch the screen has: there, the hover title
        # still names a middle segment. Here it cannot, which is exactly why the
        # label comes back at every week-row start rather than only once.
        multi, seg_first, seg_last = (
            _span_seg(r['val'].get(date_fid), r['val'].get(end_fid), key)
            if (end_fid and key) else (False, True, True))
        cls = 'cal-e'
        if multi and not seg_first:
            cls += ' cal-e0l'
        if multi and not seg_last:
            cls += ' cal-e0r'

        if multi and not (seg_first or week_start):
            # A continuation cell: the bar, no text. NOT the '(untitled)'
            # fallback below -- that one means "this event has no title", which
            # is a different sentence and would print on every middle day.
            inner = ''
        else:
            inner = _cell_html(r, title_fid) if title_fid else _esc(r['val'].get(date_fid) or '')
            if not inner.strip():
                inner = '<span style="color:#9ca3af;font-style:italic">(untitled)</span>'
        style = _paint_css(paint(r.get('rowid'), r.get('chips')) if paint else None)
        if color_on and 'background' not in style:
            legacy = (r.get('chips') or {}).get(cal.get('colorByFieldId'))
            if legacy:
                _txt, bg, fg = legacy[0]
                style += 'background:%s;color:%s;' % (_esc(bg), _esc(fg))
        # T291: label thumbnail, same side as on screen. The text keeps its own
        # ellipsis span; .cal-e turns flex only when an image is present so the
        # plain-text path renders byte-identically to before.
        img = (photos or {}).get(r.get('rowid'))
        if img:
            im = '<img class="cal-im" src="%s"/>' % _esc(img)
            tx = ('<span class="cal-tx">%s</span>' % inner) if inner else ''
            inner = (tx + im) if img_side == 'right' else (im + tx)
            style += 'display:flex;align-items:center;gap:2px;'
        return '<div class="%s"%s>%s</div>' % (cls, (' style="%s"' % style) if style else '', inner)

    scale = cal.get('scale')
    days = [d for d in (cal.get('days') or []) if isinstance(d, str)]
    if scale and scale != 'month' and days:
        title_fid = cal.get('titleFieldId')
        dayset = set(days)
        if special:
            marks, mark_color = special(days[0], days[-1])
        by_key = {}
        for r in rows:
            if r['kind'] != 'data':
                continue
            # T1811: a run lands in EVERY visible day it crosses, not only its
            # start. `dayset` still decides what is drawable, so a client sending
            # a non-contiguous day list keeps deciding that -- the span only says
            # which days the event WANTS.
            for k in _span_keys(r['val'].get(date_fid),
                                r['val'].get(end_fid) if end_fid else None,
                                days[0], days[-1]):
                if k in dayset:
                    by_key.setdefault(k, []).append(r)
        wd = ('Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun')
        # T298: thumbnails for the events that will actually print (no per-day cap
        # on the strip), fetched in ONE call.
        if photo_fetch:
            # T1811: dedup -- a multi-day run appears in one bucket per day it
            # crosses, and asking the store for the same thumbnail five times is
            # work whose result is thrown away four times.
            _ids = list({r.get('rowid') for evs in by_key.values() for r in evs
                         if r.get('rowid') is not None})
            if _ids:
                photos.update(photo_fetch(_ids) or {})
        tables = []
        for ci in range(0, len(days), 7):
            chunk = days[ci:ci + 7]
            head_cells, body_cells = [], []
            for ii, iso in enumerate(chunk):
                try:
                    d = _dt.date.fromisoformat(iso)
                    lab = wd[d.weekday()] + ' ' + str(d.day) + '.' + str(d.month)
                except ValueError:
                    lab = iso
                mark_css, mark_lab = _day_mark(iso)
                head_cells.append('<th>' + _esc(lab) + mark_lab + '</th>')
                evs = by_key.get(iso, [])
                # T1811: `ii == 0` is the first column of THIS printed row.
                # The strip is chunked into rows of up to 7, so a run wrapping
                # onto the next table re-announces itself there -- the same
                # bargain the month grid strikes at each week row.
                items = ''.join(_cal_event(r, title_fid, iso, ii == 0) for r in evs)
                body_cells.append(('<td style="%s">' % mark_css if mark_css else '<td>') + items + '</td>')
            tables.append('<table class="cal"><thead><tr>' + ''.join(head_cells)
                          + '</tr></thead><tbody><tr>' + ''.join(body_cells) + '</tr></tbody></table>')
        try:
            a = _dt.date.fromisoformat(days[0])
            b = _dt.date.fromisoformat(days[-1])
            span = ('%s %d, %d' % (_MONTHS[a.month - 1], a.day, a.year)) if a == b else \
                   ('%s %d – %s %d, %d' % (_MONTHS[a.month - 1][:3], a.day, _MONTHS[b.month - 1][:3], b.day, b.year))
        except ValueError:
            span = ''
        return ('<div style="%s">' % _cal_ev_vars(cal)
                + '<div class="cal-t">' + _esc(span) + '</div>' + ''.join(tables) + '</div>')

    cur = cal.get('cursor') or {}
    today = _dt.date.today()
    y = int(cur.get('y') or today.year)
    m = int(cur.get('m') if cur.get('m') is not None else today.month - 1) + 1   # cursor.m is 0-based (JS)
    if not 1 <= m <= 12:
        m = today.month

    # T1811: the printed month, as the clamp AND as the membership test. The
    # clamp bounds the walk; the membership test is what keeps the point case
    # byte-identical to before, because a point event ignores the clamp by design
    # (same rule as the screen) and must still be dropped when it falls outside
    # the month being printed.
    _first = _dt.date(y, m, 1)
    _last = _dt.date(y, m, _cal.monthrange(y, m)[1])
    _from, _to = _first.isoformat(), _last.isoformat()
    if special:
        marks, mark_color = special(_from, _to)

    by_day = {}
    for r in rows:
        if r['kind'] != 'data':
            continue
        for k in _span_keys(r['val'].get(date_fid),
                            r['val'].get(end_fid) if end_fid else None,
                            _from, _to):
            if _from <= k <= _to:
                by_day.setdefault(int(k[8:10]), []).append(r)

    title_fid = cal.get('titleFieldId')
    # T744: the day-cell chip budget mirrors the widget's own row-height setting
    # (SIZE_CHIPS in Calendar/index.jsx). 'auto' grows the row and hides NOTHING,
    # so paper prints every event; S/M/L keep their budget and the "+N" line.
    # A fixed 6 silently dropped rows an auto calendar plainly shows on screen.
    _cap = {'s': 2, 'm': 3, 'l': 6}.get(str(cal.get('size') or 'M').strip().lower())
    # T298: thumbnails for the events that will actually print (per-day cap
    # applied first), fetched in ONE call. On a table holding years of events the
    # old whole-query prefetch never overlapped the printed month.
    if photo_fetch:
        # T1811: dedup -- one run now sits in several day buckets.
        _ids = list({r.get('rowid') for evs in by_day.values()
                     for r in (evs if _cap is None else evs[:_cap])
                     if r.get('rowid') is not None})
        if _ids:
            photos.update(photo_fetch(_ids) or {})
    weeks = _cal.Calendar(firstweekday=0).monthdayscalendar(y, m)   # Monday-first, like the UI
    head = ''.join('<th>%s</th>' % d for d in ('Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'))
    body = []
    for wk in weeks:
        tds = []
        # T1811: the first REAL day of this week row. In the first and last rows
        # the row opens with padding zeros, so "column 0" is not a day -- using
        # the index there would put the label on a cell that prints nothing.
        _wk_first = next((d for d in wk if d), None)
        for day in wk:
            if day == 0:
                tds.append('<td class="cal-x"></td>')
                continue
            evs = by_day.get(day, [])
            shown = evs if _cap is None else evs[:_cap]
            _key = '%04d-%02d-%02d' % (y, m, day)
            items = ''.join(_cal_event(r, title_fid, _key, _wk_first == day) for r in shown)
            more = ('<div class="ph">+%d</div>' % (len(evs) - len(shown))) if len(evs) > len(shown) else ''
            mark_css, mark_lab = _day_mark(_key)
            tds.append('<td%s><div class="cal-d">%d%s</div>%s%s</td>'
                       % ((' style="%s"' % mark_css) if mark_css else '', day, mark_lab, items, more))
        body.append('<tr>%s</tr>' % ''.join(tds))
    return ('<div style="%s"><div class="cal-t">%s %d</div>'
            '<table class="cal"><thead><tr>%s</tr></thead><tbody>%s</tbody></table></div>'
            % (_cal_ev_vars(cal), _MONTHS[m - 1], y, head, ''.join(body)))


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
    try:
        return max(0.0, min(100.0, float(str(v).replace('%', '').replace(',', '.').strip() or 0)))
    except (TypeError, ValueError):
        return None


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
    import datetime as _dt
    win = tl.get('window') or {}
    ws = _tl_date(win.get('start'))
    wd = int(win.get('days') or 0)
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
    keys = []
    for g in groups_cfg:
        k = '' if g.get('key') == '__none__' else (g.get('label') or '')
        if k in by_key and k not in {kk for kk, _ in keys}:
            keys.append((k, bool(g.get('collapsed'))))
    listed = {kk for kk, _ in keys}
    keys += [(k, False) for k in sorted(k for k in by_key if k != '' and k not in listed)]
    if '' in by_key and '' not in listed:
        keys.append(('', False))
    for k, collapsed in keys:
        lanes.append(('header', ('No group' if k == '' else k), len(by_key[k]), collapsed))
        if not collapsed:
            lanes.extend(('bar', b) for b in by_key[k])
    return lanes


def _timeline_deps(edges, pos, row_h):
    """The dependency arrows -> [<path>]. Predecessor end to successor start,
    elbowed, and only between two bars that are BOTH placed: an arrow to a bar
    outside the window would point at nothing."""
    out = []
    for pred, succ in edges:
        a, c = pos.get(str(pred)), pos.get(str(succ))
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
    import datetime as _dt
    if not tl.get('startFieldId'):
        return _placeholder('Timeline has no start field')
    grp = tl.get('groupFieldId')          # the lanes are decided here, the bars in _timeline_bars

    bars, unsched = _timeline_bars(rows, tl, paint)
    if not bars:
        return _placeholder('No dated records' + (' (%d unscheduled)' % unsched if unsched else ''))

    ws, wd = _timeline_frame(tl, bars)
    axis = tl.get('axis') or []
    today_pct = tl.get('todayPct')
    groups_cfg = tl.get('groups') or []
    edges = tl.get('edges') or []
    row_h = {'S': 13, 'M': 16, 'L': 20}.get(str(tl.get('rowHeight') or 'M'), 16)

    W, LEFT, HEAD = 760, 0, 14
    def x_of(day):
        return LEFT + (W - LEFT) * ((day - ws).days / wd)

    # Geometry per bar (screen rule: end inclusive, clamp at the edges, hide what
    # lies wholly outside the window).
    visible, outside = [], 0
    for b in bars:
        x1, x2 = x_of(b['s']), x_of(b['e'] + _dt.timedelta(days=1))
        if x2 <= LEFT or x1 >= W:
            outside += 1
            continue
        b['clampL'], b['clampR'] = x1 < LEFT, x2 > W
        b['x1'], b['x2'] = max(LEFT, x1), min(W, x2)
        visible.append(b)
    visible.sort(key=lambda b: b['s'])

    lanes = _timeline_lanes(visible, grp, groups_cfg)

    collapsed_n = sum(c for kind, *rest in lanes if kind == 'header' and rest[2] for c in [rest[1]])
    shown = [l for l in lanes if l[0] == 'bar']
    if len(shown) > _CARD_LIMIT:
        cut = len(shown) - _CARD_LIMIT
        keep, n = [], 0
        for l in lanes:
            if l[0] == 'bar':
                n += 1
                if n > _CARD_LIMIT:
                    continue
            keep.append(l)
        lanes = keep
        outside += cut

    y = HEAD + 6
    pos = {}
    out = []
    # axis ticks + gridlines
    acc = 0.0
    for t in axis:
        xp = LEFT + (W - LEFT) * acc / 100.0
        out.append('<line x1="%.1f" y1="%d" x2="%.1f" y2="__H__" stroke="#e5e7eb" stroke-width="0.5"/>' % (xp, HEAD, xp))
        out.append('<text x="%.1f" y="%d" class="tk">%s</text>' % (xp + 2, HEAD - 4, _esc(str(t.get('label') or ''))))
        acc += float(t.get('widthPct') or 0)
    if not axis:
        out.append('<text x="0" y="%d" class="tk">%s</text>' % (HEAD - 4, _esc(ws.isoformat())))
        out.append('<text x="%d" y="%d" class="tk" text-anchor="end">%s</text>' % (W, HEAD - 4, _esc((ws + _dt.timedelta(days=wd - 1)).isoformat())))
    for l in lanes:
        if l[0] == 'header':
            _, label, count, collapsed = l
            out.append('<rect x="0" y="%d" width="%d" height="%d" fill="#f3f4f6"/>' % (y, W, row_h))
            out.append('<text x="4" y="%d" class="tk" font-weight="bold">%s  %d%s</text>'
                       % (y + row_h - 4, _esc(str(label))[:60], count, ' (collapsed)' if collapsed else ''))
            y += row_h
            continue
        b = l[1]
        col = b['bg'] or '#94a3b8'
        cy = y + row_h / 2.0
        if b['ms']:
            cx = b['x1'] + min(6.0, (b['x2'] - b['x1']) / 2.0)
            r = row_h * 0.32
            out.append('<polygon points="%.1f,%.1f %.1f,%.1f %.1f,%.1f %.1f,%.1f" fill="%s"/>'
                       % (cx, cy - r, cx + r, cy, cx, cy + r, cx - r, cy, col))
            pos[b['id']] = (cx - r, cx + r, cy)
            lx = cx + r + 3
            out.append('<text x="%.1f" y="%.1f" class="tk" fill="#374151">%s</text>' % (lx, cy + 3, _esc(str(b['label']))[:60]))
        else:
            w = max(2.0, b['x2'] - b['x1'])
            out.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="%s" fill="%s"%s/>'
                       % (b['x1'], y + 2, w, row_h - 4, '0' if (b['clampL'] or b['clampR']) else '3', col,
                          ' stroke="#dc2626" stroke-width="1"' if b['bad'] else ''))
            pos[b['id']] = (b['x1'], b['x2'], cy)
            if b.get('progress'):
                out.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="3" fill="#000" fill-opacity="0.18"/>'
                           % (b['x1'], y + 2, w * b['progress'] / 100.0, row_h - 4))
            text = _esc(str(b['label']))[:60] + (' (end before start)' if b['bad'] else '')
            if w >= len(text) * 4.6 + 8:        # fits inside at 8px (tk)
                out.append('<text x="%.1f" y="%.1f" class="tk" fill="#111827">%s</text>' % (b['x1'] + 4, cy + 3, text))
            else:
                out.append('<text x="%.1f" y="%.1f" class="tk" fill="#374151">%s</text>' % (b['x2'] + 3, cy + 3, text))
        y += row_h
    H = y + 12
    # today line
    if today_pct is not None:
        try:
            tx = LEFT + (W - LEFT) * float(today_pct) / 100.0
            out.append('<line x1="%.1f" y1="%d" x2="%.1f" y2="%d" stroke="#dc2626" stroke-width="1"/>' % (tx, HEAD, tx, y))
            out.append('<circle cx="%.1f" cy="%d" r="2" fill="#dc2626"/>' % (tx, HEAD))
        except (TypeError, ValueError):
            pass
    out += _timeline_deps(edges, pos, row_h)
    svg = ''.join(out).replace('__H__', str(y))
    notes = []
    if unsched:
        notes.append('%d unscheduled' % unsched)
    if outside:
        notes.append('%d outside this window' % outside)
    if collapsed_n:
        notes.append('%d in collapsed groups' % collapsed_n)
    foot = ('<div class="tk" style="font-size:8px;color:#6b7280;margin-top:2px">%s</div>' % _esc(' · '.join(notes))) if notes else ''
    return ('<div class="chart"><svg viewBox="0 0 %d %d" preserveAspectRatio="xMidYMid meet">'
            '<defs><marker id="tlarr" viewBox="0 0 6 6" refX="5" refY="3" markerWidth="5" markerHeight="5" orient="auto">'
            '<path d="M0,0 L6,3 L0,6 z" fill="#6b7280"/></marker></defs>%s</svg>%s</div>'
            % (W, H, svg, foot))