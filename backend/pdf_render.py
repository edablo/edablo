# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/pdf_render.py
# T45 S1 -- print-HTML renderer: page config + live view state -> ONE self-contained
# HTML document that Chromium (pdf_gotenberg) turns into a paginated PDF.
#
# ── The rule that shapes this file ───────────────────────────────────────────
# The PDF is rendered from DATA, never from the DOM. Row virtualization (F13)
# keeps only the visible window (~30 of N rows) in the browser, so a DOM/screenshot
# capture would silently drop most of a table. Here every table widget is re-fetched
# server-side with limit=0 through router_export._build_export -- the SAME data layer
# T27's CSV/XLSX/PDF export uses. That means we inherit, for free and without a
# second copy: role-gated field resolution (get_table_data strips columns the real
# role may not see), select/link/collaborator flattening, number formatting,
# grouping + per-group subtotals + grand total, and chip colours.
#
# ── What the client supplies, and why ────────────────────────────────────────
# The client sends a per-widget "print state": the SAME payload it already builds
# for /api/export/table (columns, filters, sort, group, search, rowOrder, scope),
# for charts the SAME body it posts to chart-aggregate, for stat tiles the SAME
# aggregate query. It never sends VALUES -- only the query. The server re-runs it.
#
# A data widget with no print state is SKIPPED (with a visible placeholder), never
# rendered "unfiltered": the developer filter lives in the FilterControl envelope,
# which only the frontend can serialize into the where-string the SQL layer wants
# (utils.toWhereString). Rendering without it would print rows the widget never
# shows -- a correctness/permission bug, not a cosmetic one. Porting toWhereString
# to Python would create a second copy of filter semantics (the exact dept
# INSTRUKCJA forbids), so the honest answer is: no state -> no rows.
#
# Layout: sections stack vertically; a composer body becomes a 24-column CSS grid
# (the same COLS as react-grid-layout), each widget placed at `grid-column: x+1 /
# span w` and ordered by (y, x). Heights are content-driven (a table must be free to
# grow onto the next page) except for stat/chart/image, which keep a min-height
# derived from their grid `h` so proportions survive.


from .permissions import is_widget_accessible as _perm_is_widget_accessible
from .collation import DEFAULT_LOCALE as _DEFAULT_LOCALE   # T1111: fallback for print
from .pdf_widget_scope import _find_page_widget, _record_surface_widget, drill_leads_to, require_section_prints   # T1301: the widget resolvers live there now
# --- DATA LAYER REUSE (T27). Not a copy: the same functions the file export runs.

# HOW THE SPLIT WAS VERIFIED, since a silent failure here is a blank or wrong
# DOCUMENT rather than an exception: the same three pages were rendered to PDF on
# the deployed pre-split build and again on the split one, and compared. Byte
# sizes identical (24571 / 19310 / 31938); extracted text identical except the
# generation time in the print footer, which differs because the two runs were
# four minutes apart. Two of 110 pre-split names are the only ones this hub does
# not re-export, and both are deliberate -- see the modules that own them.
#
# T1179 S2: pdf_render.py was 3180 lines, the largest file in the repo. It is now
# the HUB -- document assembly and the four build_* entry points -- over a dozen
# modules holding what it used to inline.
#
# T1481: the hub stopped being a LAYER and became a ROOF. Until then it still
# owned the data layer (_view_rows / _raw_cells / _photo_map) and both dispatches,
# so five modules underneath it reached BACK up with `from .pdf_render import ...`
# inside a function body -- six two-node cycles, invisible at import time, failing
# only on the first render of one widget type (a blank PDF, not an exception).
# The data went DOWN to pdf_data, the chart and image painters to pdf_chart and
# pdf_images, and the view dispatch to pdf_widget next to the widget dispatch.
# Nothing below imports this file any more; it imports everything and assembles.
# Keep it that way: code that a painter needs does not belong here. The
# imports below are RE-EXPORTS: router_pdf reaches these names through
# `pdf_render`, and so do the regression tests, so a split that moved them out of
# this namespace would break callers that never asked for it. pdf_common comes
# first because every other module stands on it.
from .pdf_conditions import _page_widget_visible, _page_section_visible   # T1342
from .pdf_common import (                                    # noqa: F401
    _esc, _placeholder, _nothing_to_print, widget_id_of, widget_config, widget_prints, _render_text,
    _widget_title, _widget_title_html, _cell_html, _ctx_line, _chrome_html, _backend_filter,
    _record_header_html, _active_view, GRID_COLS, _BG_TINTS, _CSS, _MONO_CSS,
    _IMG_CACHE, _PALETTE, _PRINT_DRAFT, _PRINT_LOCALE, _PRINT_TZ,
    _REFLECT_COLORS, _STAT_STYLES, _OP_TO_BACKEND,
)
from .pdf_limits import PrintError, doc_notes_html   # T2493
from .pdf_scope import as_int, bind_state   # T2493
from .pdf_widget import (                             # noqa: F401
    render_widget, _render_view, _render_master_record,   # T1415 / T1481: BOTH dispatches live outside this file
)
from .pdf_chart import _render_chart                  # noqa: F401  (T1481)
from .pdf_data import (                               # noqa: F401  (T1481)
    _view_rows, _raw_cells, _photo_map, doc_tz, _PAGE_STATES, _HOST_RECORD,
)
from .pdf_svg import (                                    # noqa: F401
    _svg_bar, _svg_line, _svg_pie, _series_fills, _chart_legend,
)
from .pdf_stat import _render_stat, _HEADING_PX          # noqa: F401  (T1354)
from .pdf_pivot import _render_pivot                     # noqa: F401  (T1355)
from .pdf_paint import (                                    # noqa: F401
    _rule_lum, _eval_color_rule, _mix_white, _text_on, _color_rule_sets,
    _chip_probe, _build_row_paint, _paint_css,
)
from .pdf_images import (                                    # noqa: F401
    _render_image, _unwrap_file, _shrink_image, _inline_image, _reset_doc_images,
    _inline_thumb, _is_image_file, _attachment_list, _cell_files_html,
    _CELL_SCAN, _CELL_THUMBS, _PHOTO_LIMIT, _THUMB_MAX_BYTES, _THUMB_RENDERS,
    _THUMB_RENDER_LIMIT,
)
from .pdf_views import (                                    # noqa: F401
    _render_cards, _render_kanban, _cal_ev_vars, _render_calendar,
    _render_timeline, _card_fields, _card_photo_h, _card_min_w, _card_html,
    _render_table, _colgroup, _CARD_LIMIT, _CARD_PRINT_SCALE, _EV_PRINT,
    _MONTHS, _MIN_COL_PCT, _LEAD_COL_PCT, _PH_PRINT_MIN, _PH_PRINT_MAX,
    _MINW_PRINT_MIN, _MINW_PRINT_MAX, _CARD_CFG_PX, _render_tree, _render_route)
from .pdf_record import (                                    # noqa: F401
    _pdf_roles, record_sections, _stat_section_condition, _eval_stat_rule,
    _section_condition, _PageCondCtx, _RecordCtx, _render_record_field,
    _synth_linked_state, _render_record_tabs, _render_record_widget,
    _record_widget_box, _record_heading_px, _render_record_section,
    build_record_documents, _record_title, _SYNTH_COL_LIMIT,
)

# Vertical grid pitch in px at _gridRes 2: ROW_HEIGHT (6) + MARGIN[1] (8). Mirrors
# DisplayTabs.GRID_UNIT -- used only to give fixed-ish widgets a sane min-height.
GRID_PITCH = 14

























# ── stat tile ────────────────────────────────────────────────────────────────


































































def _render_widget(w, states, current, page_id):
    return render_widget(w, states, current, page_id)   # T1415: the type dispatch lives in pdf_widget.py; this name stays for callers and tests


def _widget_box(w, states, current, page_id, y0=None):
    """One grid cell: title + body, placed by the widget's stored (x, w) and ordered
    by (y, x). `h` only seeds a min-height for fixed-ish widgets -- a table must be
    free to grow (and break) across pages.

    T2306: with `y0` (a page section) the cell is also placed on the ROW axis --
    `grid-row: y-y0+1 / span h` on auto-sized rows. Without it the browser's
    auto-placement packed cells by (y, x) order, and its cursor never moves back:
    a widget stacked under a tall one on the left (Calculator under Pivot) went
    below whatever had been placed to the right in the meantime (the Alert board),
    i.e. the stacking on paper differed from the preview (tester #49). Rows are
    content-sized, so a table still grows and breaks across pages; empty grid rows
    collapse to zero."""
    x = int(w.get('x') or 0)
    span = max(1, min(GRID_COLS, int(w.get('w') or GRID_COLS)))
    x = max(0, min(GRID_COLS - span, x))
    wtype = (w.get('type') or '').lower()
    state = (states or {}).get(widget_id_of(w)) or {}

    inner = _render_widget(w, states, current, page_id)
    if not inner:
        return ''
    row = ''
    if y0 is not None:
        row = 'grid-row:%d / span %d;' % (max(0, int(w.get('y') or 0) - y0) + 1, max(1, int(w.get('h') or 1)))
    min_h = ''
    if wtype in ('stat', 'chart', 'image'):
        h = int(w.get('h') or 0)
        if h > 0:
            min_h = 'min-height:%dpx;' % max(60, h * GRID_PITCH - 8)
    # T45 S7: a colour-reflecting stat tile stashed its background in _render_stat;
    # paint it on the whole cell so the tint wraps title + value + description.
    tile_bg = ''
    if wtype == 'stat':
        _styles = _STAT_STYLES.get()
        if _styles:
            tile_bg = _styles.get(widget_id_of(w), '') or ''
    return ('<div class="wg" style="grid-column:%d / span %d;%s%s%s">%s%s</div>'
            % (x + 1, span, row, min_h, tile_bg, _widget_title_html(w, state), inner))


# ── sections ─────────────────────────────────────────────────────────────────
def _render_section(sec, states, current, page_id, skip_title=False):
    header = sec.get('header') or {}
    # T45 S4: the section-level Print flag (already authored in T44's SectionHeaderCfg,
    # and honoured by the browser print via `print:hidden`) now also gates the PDF --
    # ONE flag, two print paths.
    if header.get('print') is False:
        return ''
    if not _page_section_visible(header, current, page_id, sec.get('id')):   # T1342
        return ''
    body = sec.get('body') or {}
    parts = []

    title = (header.get('title') or '').strip()
    # T741: same rule as the record path -- a one-section document already names
    # itself in the <h1>, so repeating the name as a heading is noise. Heading size
    # follows the layout's own S/M/L/XL instead of a fixed 13px.
    if title and not skip_title and (header.get('titleMode') or 'visible') != 'off' and header.get('visible') is not False:
        parts.append('<h2 class="sec-t" style="font-size:%dpx">%s</h2>'
                     % (_record_heading_px(header), _esc(title)))

    # T1142 S8: T743 one level up. A section filter narrows the rows of every
    # widget it governs (its WHERE travels into each widget's effectiveFilters and
    # from there into the print state), so a section narrowed to one contractor
    # printed exactly like an unfiltered section over a quiet month -- and nothing
    # on paper said which. The header registers a context under the SECTION id;
    # printed here, above the widgets it explains. Deliberately OUTSIDE the title
    # branch: a titleless section (or a solo document that skipped its own title)
    # narrows its rows just the same, and that is precisely when the reader has
    # the least else to go on.
    sec_ctx = _ctx_line((states or {}).get(str(sec.get('id')) or '') or {})

    if body.get('kind') == 'full_bleed':
        w = body.get('widget')
        if isinstance(w, dict) and widget_prints(w) and _perm_is_widget_accessible(current, page_id, widget_id_of(w)) \
                and _page_widget_visible(w, current, page_id):      # T1342
            inner = _render_widget(w, states, current, page_id)
            if inner:
                parts.append('<div class="wg full">' + _widget_title_html(w, (states or {}).get(widget_id_of(w)) or {}) + inner + '</div>')
    else:
        widgets = [w for w in (body.get('layout') or []) if isinstance(w, dict)]
        widgets = [w for w in widgets if widget_prints(w)]
        widgets = [w for w in widgets if _perm_is_widget_accessible(current, page_id, widget_id_of(w))]
        # T1342: the condition runs LAST -- it is the only gate that may issue a
        # query, so it sees only what the flag and the role cascade let through.
        widgets = [w for w in widgets if _page_widget_visible(w, current, page_id)]
        widgets.sort(key=lambda w: (int(w.get('y') or 0), int(w.get('x') or 0)))
        y0 = min((int(w.get('y') or 0) for w in widgets), default=0)
        boxes = [b for b in (_widget_box(w, states, current, page_id, y0=y0) for w in widgets) if b]
        if boxes:
            parts.append('<div class="grid24 rows">' + ''.join(boxes) + '</div>')   # T2306: placed on rows too

    if not parts:
        return ''
    # Only once there IS content: a context line above an empty section would be
    # a caption for nothing.
    if sec_ctx:
        parts.insert(1 if (parts and parts[0].startswith('<h2')) else 0, sec_ctx)
    tint = _BG_TINTS.get(header.get('bgColor') or 'none')
    frame = (header.get('frameStyle') or 'none')
    cls = 'sec' + (' framed' if frame in ('border', 'card') else '')
    style = ('background:%s;' % tint) if tint else ''
    return '<section class="%s" style="%s">%s</section>' % (cls, style, ''.join(parts))







def build_documents(page_cfg, page_id, current, view_id=None, section_id=None,
                    states=None, title=None, colors=False, draft=False, crumb=None,
                    locale=None, tz=None):
    """-> (index_html, header_html, footer_html, doc_title, landscape).

    Landscape is decided from CONTENT, not from a guess: a table wider than 6
    columns reads far better across the long edge, and that is exactly the case a
    portrait A4 would squeeze into unreadable slivers. An explicit orientation from
    the caller overrides this (router_pdf).
    """
    # T45 S7: 'reflect colors' flag lives in ContextVars for the render helpers.
    _REFLECT_COLORS.set(bool(colors))
    _STAT_STYLES.set({})
    _reset_doc_images(current)           # T731/T799: image cache + thumb budget per DOCUMENT
    _PRINT_DRAFT.set(bool(draft))                       # T297
    _PAGE_STATES.set(states if isinstance(states, dict) else {})   # T297
    _PRINT_TZ.set(doc_tz(tz, states))                   # T803, T2396
    _PRINT_LOCALE.set(locale or _DEFAULT_LOCALE)        # T1111
    states = states if isinstance(states, dict) else {}
    views = [v for v in (page_cfg.get('views') or []) if isinstance(v, dict)]
    view = None
    if view_id:
        view = next((v for v in views if str(v.get('id') or v.get('viewId')) == str(view_id)), None)
    view = view or (views[0] if views else None)
    if not view:
        raise PrintError('Page has no view to print')

    secs = [s for s in (view.get('sections') or []) if isinstance(s, dict)]
    # T1141: a section the caller's roles exclude is dropped WHOLE, before its
    # heading is written. Gating only its widgets (which is_widget_accessible now
    # does for free, through the same section cascade) would still print the
    # section's TITLE over an empty frame -- and the title is the one thing the
    # allowlist was hiding. Same rule, same shape as record_sections above; the
    # roles come from preview_roles, so an owner's View-As narrows the document
    # exactly as it narrows the screen.
    from .permissions import can_access_widget   # local, like record_sections below
    _sec_roles = _pdf_roles(current)
    secs = [s for s in secs if can_access_widget(_sec_roles, s.get('header') or {})]
    if section_id:
        secs = [s for s in secs if str(s.get('id')) == str(section_id)]
        if not secs:
            raise PrintError('Section not found on this page')

    # T1076 verify: the CONDITION, on the page path too. S3 wired
    # _section_condition into record_sections and stopped there, so a page
    # section -- which is what this ticket is about -- was filtered by ROLE only
    # and printed whatever its rule said. Measured on sandbox: a section whose
    # aggregate counts 0 was absent from the screen and present in the document.
    # Same call, same three outcomes, same fail-open as the record path; the ctx
    # carries only an identity, because a page has no mounted record and the
    # record arm already fails open when ctx.record is None.
    _cond_ctx = _PageCondCtx(current)
    _answered = [(s, _section_condition(s.get('header') or {}, _cond_ctx, page_id, s.get('id')))
                 for s in secs]
    secs = []
    for _s, _v in _answered:
        if _v == 'hide':
            continue
        if _v == 'collapse':
            # 'collapse' prints what a collapsed section shows on screen: the
            # header, no body. Copied shallowly so the caller's config is not
            # mutated -- the same page object is reused for the running header.
            _s = dict(_s)
            _b = dict(_s.get('body') or {})
            _b['layout'] = []
            _b['grid'] = []
            _b['widgets'] = {}
            _s['body'] = _b
        secs.append(_s)

    # T741: same de-duplication as the record path -- one printed section whose
    # name is already the document title should not repeat it as a heading.
    _solo = bool(section_id) and len(secs) == 1
    _dup = _solo and bool((title or '').strip()) and \
        ((secs[0].get('header') or {}).get('title') or '').strip().casefold() == (title or '').strip().casefold()
    body_parts = [p for p in (_render_section(s, states, current, page_id, skip_title=_dup) for s in secs) if p]
    doc_title = (title or view.get('label') or page_id or 'Page').strip()

    # Content-driven orientation: widest printed table decides.
    widest = 0
    for st in states.values():
        if isinstance(st, dict) and isinstance(st.get('columns'), list):
            widest = max(widest, len(st['columns']))
    landscape = widest > 6

    index_html = ('<!DOCTYPE html><html><head><meta charset="utf-8"><style>' + _CSS
                  + (_MONO_CSS if not _REFLECT_COLORS.get() else '')
                  + '</style></head><body' + ('' if _REFLECT_COLORS.get() else ' class="mono"') + '>'
                  # T741: no <h1> here either. The view's name is already in the
                  # running header on every page, so repeating it as a heading only
                  # cost vertical space -- and dropping it makes a page printout and
                  # a record printout read the same way (the maintainer, 2026-07-31).
                  # doc_title still drives the running header, the file name and the
                  # PDF Title metadata (T736).
                  + (''.join(body_parts) or _nothing_to_print(secs))   # T2171
                  + doc_notes_html()   # T2493
                  + '</body></html>')
    # T745: the running header names the FULL PATH ("Prv / Panel Pracownika / View 1")
    # when the client sends it, so a printed sheet says where it came from.
    header_html = _chrome_html('header', _esc((crumb or '').strip() or doc_title), '<span class="date"></span>')
    # T763: the left cell used to carry the raw page id ('pg_5678b7'), internal
    # plumbing on a sheet a customer may end up holding. The running header
    # already names the document; the page counter stays on the right.
    footer_html = _chrome_html('footer', '',
                               'Page <span class="pageNumber"></span> / <span class="totalPages"></span>')
    return index_html, header_html, footer_html, doc_title, landscape


# ═══════════════════════════════════════════════════════════════════════════════
# T797 -- DRILL panel (StatTile / chart drill), the third print root.
#
# A drill is not a page and not a record: it is "the widget you clicked, plus the
# list it opened", assembled at click time. Nothing about it lives in a config of
# its own, so there is no file to load -- the SPAWNING widget is read from the
# page config (server-side, perm-gated like any page print) and the drill's list
# travels the same way every printed grid does: as the client's registered view
# payload, with the ROWS re-fetched server-side through get_table_data (role
# strip, tenant guard). Same trust model as build_documents, one document:
# widget block on top, the list under it.

def drill_panel_pdf_allowed(current, w, w_state=None) -> bool:
    """T1929 -- listTable.allowPanelPdf (default ON) + allowPanelPdfPerms on the
    SPAWNING widget's drill config. A chart keeps listTable on the active view's
    typeConfig, a stat tile on its flat config (InterfacePage.patchDrillHostConfig);
    the first one found answers. Absent key = allowed, exactly as before."""
    from .permissions import can_access_widget, gate_roles
    for src in ((_active_view(w, w_state) or {}).get('typeConfig'), widget_config(w)):
        lt = (src or {}).get('listTable') if isinstance(src, dict) else None
        if isinstance(lt, dict):
            if lt.get('allowPanelPdf') is False:
                return False
            perms = lt.get('allowPanelPdfPerms')
            return not isinstance(perms, dict) or can_access_widget(gate_roles(current), perms)
    return True


def _drill_list_html(w, table_key, tbl_state, current, page_id):
    tid = as_int(tbl_state.get('tableId') if tbl_state.get('tableId') is not None else table_key)
    if not drill_leads_to(current, w, tid):
        return _placeholder('Not printed — this list does not belong to the widget it was opened from')
    synth = {'id': widget_id_of(w), 'type': 'table', 'config': {'tableId': tid}}
    st, refused = bind_state(synth, tbl_state)
    return refused or (_ctx_line(st) + _render_view(synth, st, current, page_id))


def build_drill_documents(page_cfg, page_id, widget_id, table_key, current,
                          states=None, title=None, colors=False, draft=False,
                          crumb=None, locale=None, tz=None):
    """-> (index_html, header_html, footer_html, doc_title, landscape).

    `widget_id` names the spawning stat/chart on the page; its render state comes
    from `states` exactly as on a page print (the page is still mounted under the
    drill overlay, so its print registry is live). `table_key` names the drill
    grid's own registry entry -- in the drill the grid registers under
    String(tableId), because ListPanel's TableWidget carries no widget/action id.
    The table is rendered through a SYNTHETIC widget dict: _render_view reads
    everything from the state payload and only falls back to the widget for an id.
    """
    _REFLECT_COLORS.set(bool(colors))
    _STAT_STYLES.set({})
    _reset_doc_images(current)           # T2493 (R2-71): the fourth builder; it cleared the cache and kept the tenant and the render budget
    _PRINT_DRAFT.set(bool(draft))
    _PAGE_STATES.set(states if isinstance(states, dict) else {})
    _PRINT_TZ.set(doc_tz(tz, states))                   # T803, T2396
    _PRINT_LOCALE.set(locale or _DEFAULT_LOCALE)        # T1111
    states = states if isinstance(states, dict) else {}

    w = _find_page_widget(page_cfg, widget_id)
    if not isinstance(w, dict):
        raise PrintError('Widget not found on this page')
    if not _perm_is_widget_accessible(current, str(page_id), widget_id_of(w)):
        raise PrintError('Widget not found on this page')       # same 404 as unseen
    # The house rule (T782, the maintainer): what is excluded from print does not export.
    # A tile with Print=off keeps its drill off paper too -- the drill document IS
    # that tile, enlarged.
    if not widget_prints(w):
        raise PrintError('This tile is excluded from print / PDF')
    require_section_prints(page_cfg, widget_id_of(w), current, page_id, own_switch=True)     # T2493 (R2-76)
    w_state = states.get(widget_id_of(w)) or {}
    # T1929: the drill's own switch "Print / PDF of this list". The header icon
    # is hidden client-side; this is the half that makes it a rule.
    if not drill_panel_pdf_allowed(current, w, w_state):
        raise PrintError('Print / PDF of this list is turned off')

    parts = []
    inner = _render_widget(w, states, current, str(page_id))
    if inner:
        wtype = (w.get('type') or '').lower()
        tile_bg = ''
        if wtype == 'stat':                       # tint stashed by _render_stat
            tile_bg = (_STAT_STYLES.get() or {}).get(widget_id_of(w), '') or ''
        w_title = _widget_title(w, w_state)
        parts.append('<div class="wg full" style="%s">%s%s</div>'
                     % (tile_bg,
                        _widget_title_html(w, w_state, w_title or ''),   # T2306: screen size/align
                        inner))

    tbl_state = states.get(str(table_key)) if table_key is not None else None
    if isinstance(tbl_state, dict) and tbl_state:
        # T838's export gate resolves body['widgetId'] against the page config and
        # REFUSES when nothing resolves. The drill grid's own key is String(tableId)
        # (ListPanel's TableWidget carries no widget id), which is never a page
        # widget -- so every stat-tile drill PDF came back 403 "no widget context".
        # A chart drill happened to survive only because its clicked segment ships
        # scopeRowIds, which the gate accepts as its second shape.
        # The widget that AUTHORISES this document is the spawning tile, already
        # resolved, role-gated and Print-gated above, so name it as the context
        # rather than leaving the gate nothing to resolve. This is not a loosening:
        # the id travels server-side, from a widget this request already passed.
        # T2493 (R2-65): and it is named ALWAYS, whatever the state says, on a table the
        # tile shows or leads to -- the list used to print any table of the tenant.
        parts.append('<div class="wg full">'
                     + _drill_list_html(w, table_key, tbl_state, current, str(page_id)) + '</div>')
    else:
        parts.append(_placeholder('Not printed — the drill list state was not sent'))

    doc_title = (title or _widget_title(w, w_state) or 'Drill').strip() or 'Drill'

    widest = 0
    if isinstance(tbl_state, dict) and isinstance(tbl_state.get('columns'), list):
        widest = len(tbl_state['columns'])
    landscape = widest > 6

    index_html = ('<!DOCTYPE html><html><head><meta charset="utf-8"><style>' + _CSS
                  + (_MONO_CSS if not _REFLECT_COLORS.get() else '')
                  + '</style></head><body' + ('' if _REFLECT_COLORS.get() else ' class="mono"') + '>'
                  + ''.join(parts) + doc_notes_html()
                  + '</body></html>')
    header_html = _chrome_html('header', _esc((crumb or '').strip() or doc_title), '<span class="date"></span>')
    footer_html = _chrome_html('footer', '',
                               'Page <span class="pageNumber"></span> / <span class="totalPages"></span>')
    return index_html, header_html, footer_html, doc_title, landscape


# ═══════════════════════════════════════════════════════════════════════════════
# T839 -- ONE WIDGET, the fourth print root.
#
# The scope that was missing. PdfButton could print a page, a section, a record or
# a drill -- so a table sharing a section with other widgets had no way to reach
# paper ALONE, and that gap was the only reason the toolbar's ReportLab export
# still earned its place (see the T27-vs-T45 note in INSTRUKCJA "Key learnings").
# With this root the two renderers collapse into one: `_render_widget` is the same
# function a page print calls per cell, so a widget printed alone and the same
# widget printed inside its page are the SAME paint by construction, not by two
# implementations kept in step by hand.
#
# Nothing new in the trust model: the widget is read from the page config
# server-side, gated by _perm_is_widget_accessible against the REAL role, and
# Print=off is honoured -- identical to build_drill_documents, which this is the
# simpler sibling of (one block instead of "spawning tile + its list").

def build_widget_documents(page_cfg, page_id, widget_id, current,
                           states=None, title=None, colors=False, draft=False,
                           crumb=None, locale=None, tz=None, record_table_id=None):
    """-> (index_html, header_html, footer_html, doc_title, landscape).

    `widget_id` names any printable widget on the page; its render state comes from
    `states` exactly as on a page print -- the page is mounted, so its print
    registry is live and carries the user's filters / sort / visible columns while
    the ROWS are re-fetched server-side (the grid is virtualized).

    T1275: `record_table_id` names the RECORD LAYOUT surface. A widget sitting in a
    record layout (a linked grid, a pivot on a record sheet) sends the HOST PAGE's
    pageId with a widget id the page config has never heard of, so _find_page_widget
    can only miss -- and this route answered 404 'Widget not found on this page' for
    every one of them, which the caller swallowed into a dead button. The id comes
    from the same registry the write routes already read (state/recordOpCtx, T1243),
    and it is a HINT in exactly the same sense: the layout is re-read server-side and
    is_record_widget_accessible applies the stored allowlist, so a wrong table can
    only fail to resolve, never widen a gate.
    """
    _REFLECT_COLORS.set(bool(colors))
    _STAT_STYLES.set({})
    _reset_doc_images(current)           # T731/T799: image cache + thumb budget per DOCUMENT
    _PRINT_DRAFT.set(bool(draft))
    _PAGE_STATES.set(states if isinstance(states, dict) else {})
    _PRINT_TZ.set(doc_tz(tz, states))                   # T803, T2396
    _PRINT_LOCALE.set(locale or _DEFAULT_LOCALE)        # T1111
    states = states if isinstance(states, dict) else {}

    w = _find_page_widget(page_cfg, widget_id)
    from_record = False
    if isinstance(w, dict):
        if not _perm_is_widget_accessible(current, str(page_id), widget_id_of(w)):
            raise PrintError('Widget not found on this page')    # same 404 as unseen
        require_section_prints(page_cfg, widget_id_of(w), current, page_id)     # T2493 (R2-76)
    elif record_table_id is not None:
        w = _record_surface_widget(current, record_table_id, widget_id, draft)
        from_record = w is not None
    if not isinstance(w, dict):
        raise PrintError('Widget not found on this page')
    # The house rule (T782, the maintainer): what is excluded from print does not export.
    if not widget_prints(w):
        raise PrintError('This widget is excluded from print / PDF')

    # A record-layout widget carries no id of its own (the layout keys the map by
    # it), so the state is looked up by the REQUESTED id -- widget_id_of would
    # return '' here and silently print the placeholder.
    w_state = states.get(str(widget_id) if from_record else widget_id_of(w)) or {}
    if from_record:
        w = {**w, 'id': str(widget_id)}
        # The record surface's own renderer branch, verbatim: a `linked` widget IS
        # whatever view the user picked (ViewRouter), so it paints through
        # _render_view off the registered state -- one paint with the section and
        # record exports. No _synth_linked_state fallback: this button lives ON the
        # widget, so the widget is mounted and its state is registered.
        w_state, refused = bind_state(w, w_state)     # T2493 (R2-65)
        tok = _HOST_RECORD.set(as_int(record_table_id))
        try:
            inner = refused or ((_ctx_line(w_state) + _render_view(w, w_state, current, str(page_id))) if w_state
                                else _placeholder('Not printed \u2014 this view was not open (its filters could not be reproduced)'))
        finally:
            _HOST_RECORD.reset(tok)
    else:
        inner = _render_widget(w, states, current, str(page_id))
    doc_title = (title or _widget_title(w, w_state) or 'Export').strip() or 'Export'

    # T741 de-duplication, one widget deep: the running header already names the
    # document, so a heading repeating that same name only costs vertical space.
    # A widget title that DIFFERS (designer typed an explicit doc title) still
    # prints -- it is then genuinely new information.
    wtype = (w.get('type') or '').lower()
    w_title = (_widget_title(w, w_state) or '').strip()
    show_title = bool(w_title) and wtype != 'stat' and \
        w_title.casefold() != doc_title.casefold()
    tile_bg = ''
    if wtype == 'stat':                       # tint stashed by _render_stat
        tile_bg = (_STAT_STYLES.get() or {}).get(widget_id_of(w), '') or ''

    body = ('<div class="wg full" style="%s">%s%s</div>'
            % (tile_bg,
               _widget_title_html(w, w_state, w_title) if show_title else '',   # T2306: screen size/align
               inner)) if inner else _placeholder(
        'Not printed — this widget sent no view state')

    # Content-driven orientation, same rule as a page: only THIS widget's state
    # counts, so a wide neighbour cannot turn a two-column export sideways.
    cols = w_state.get('columns')
    landscape = len(cols) > 6 if isinstance(cols, list) else False

    index_html = ('<!DOCTYPE html><html><head><meta charset="utf-8"><style>' + _CSS
                  + (_MONO_CSS if not _REFLECT_COLORS.get() else '')
                  + '</style></head><body' + ('' if _REFLECT_COLORS.get() else ' class="mono"') + '>'
                  + body + doc_notes_html()
                  + '</body></html>')
    header_html = _chrome_html('header', _esc((crumb or '').strip() or doc_title), '<span class="date"></span>')
    footer_html = _chrome_html('footer', '',
                               'Page <span class="pageNumber"></span> / <span class="totalPages"></span>')
    return index_html, header_html, footer_html, doc_title, landscape


# ═══════════════════════════════════════════════════════════════════════════════
# T45 S5 -- RECORD layouts (record_layouts/{tableId}.json), the other print root.
#
# Same engine, different model. A page is views -> sections -> widgets bound to a
# TABLE; a record layout is one layout -> sections -> widgets bound to ONE ROW.
# What carries over untouched:
#   * sections + header.print (recordlayout_schema already stores the flag, and the
#     runtime already honours it -- RecordLayoutEngine adapts record sections into
#     the page-section shape and renders them through the same SectionedCanvas);
#   * per-widget print flag (InterfaceCanvas is shared, so `print:hidden` applies);
#   * the linked-records grid: it renders through ViewRouter -> TableGrid with
#     widgetId = recordWidgetId, so it ALREADY registers its print state (S1). The
#     renderer below just looks it up and calls _render_table -- zero new frontend.
# What is genuinely new: `field` widgets (label + one cell of one row) and `tabs`.
# What is deliberately NOT printed: `buttons` (a control, not content) and `history`
# (an audit timeline -- a different document; it would dwarf the record).
# ═══════════════════════════════════════════════════════════════════════════════































