# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/pdf_common.py  (T27/T45 / T1179 S2)
# The floor every PDF renderer stands on: HTML escaping, the widget accessors,
# the document-wide ContextVars, and the two CSS blobs.
#
# WHY IT EXISTS. pdf_render.py was 3180 lines -- the largest file in the repo --
# and split into six. `_esc` alone has 33 callers across four of them; add
# `_placeholder`, the widget accessors and the print ContextVars and every leaf
# needs the same floor. Without it each leaf would import the hub while the hub
# imports the leaves, which is an import cycle.
#
# THE CONTEXTVARS MUST BE DEFINED HERE AND ONLY HERE. They carry per-document
# state (locale, timezone, draft flag, colour reflection, the image cache) across
# a whole render. Two modules each defining their own `_cv.ContextVar` would get
# two independent contexts: one half of the document would read a default the
# other half never wrote, and nothing would raise.
import html as _html
import re
import contextvars as _cv

from .collation import DEFAULT_LOCALE as _DEFAULT_LOCALE
from . import filter_ops as _fops
from .categorical_colors import SERIES
from .observability.swallow import swallowed
from .pdf_sanitize import sanitize_rich_html   # T2431
from .router_export import (_fid_int,
)

GRID_COLS = 24

_PALETTE = SERIES   # T954

# Section background tints -- MIRROR of the `sectionBg` column in
# frontend/src/components/sidebarColors.js (print-safe 50-level tints).
# Kept in sync by scripts/check_palette_sync.py; run it after touching either side.
# Before T752 this map had drifted: 8 of the 18 palette colours were missing, so
# their section backgrounds silently printed white.
_BG_TINTS = {
    'none': None,
    'orange': '#fff7ed', 'amber': '#fffbeb', 'yellow': '#fefce8',
    'lime': '#f7fee7', 'green': '#f0fdf4', 'emerald': '#ecfdf5',
    'teal': '#f0fdfa', 'cyan': '#ecfeff', 'sky': '#f0f9ff', 'blue': '#eff6ff',
    'indigo': '#eef2ff', 'violet': '#f5f3ff', 'purple': '#faf5ff',
    'fuchsia': '#fdf4ff', 'pink': '#fdf2f8', 'rose': '#fff1f2',
    'red': '#fef2f2', 'slate': '#f8fafc', 'gold': '#fffaf6',
    'chartreuse': '#fffaef', 'fern': '#fbfde6', 'grass': '#f1feef',
    'jade': '#eefdf4', 'seafoam': '#edfdf8', 'turquoise': '#eefdff',
    'azure': '#f2faff', 'periwinkle': '#f2f2ff', 'magenta': '#fbf5ff',
    'cerise': '#fff3f9', 'brown': '#fef6f1', 'sand': '#fbf7f0',
    'olive': '#f7f9f1', 'sage': '#f4f9f5', 'stone': '#faf7f5',
    'zinc': '#f6f8fb', 'graphite': '#f8f8f7', 'navy': '#f5f8fb',
    'petrol': '#f3f9f9', 'bordeaux': '#fcf6f7', 'plum': '#faf7fb',
    # Legacy id, never in the picker but possibly persisted on old widgets.
    'gray': '#f3f4f6',
}

def _esc(v) -> str:
    return _html.escape('' if v is None else str(v), quote=True)

# ── widget helpers ───────────────────────────────────────────────────────────
def widget_id_of(w) -> str:
    return str((w or {}).get('id') or (w or {}).get('widgetId') or (w or {}).get('i') or '')

def widget_config(w) -> dict:
    c = (w or {}).get('config')
    return c if isinstance(c, dict) else {}

def widget_prints(w) -> bool:
    """T45 S3 -- per-widget "Print: include/exclude" flag. Default TRUE (a widget
    the designer never touched prints). Lives on the WIDGET, not the view: whether
    a tile belongs on paper is a property of the tile, not of which view tab happens
    to be active. Enveloped ('data') widgets keep it in `shared` (same place as
    frameStyle/bgColor -- see envelopeMachinery), flat widgets in `config`."""
    shared = (w or {}).get('shared')
    if isinstance(shared, dict) and 'print' in shared:
        return shared.get('print') is not False
    return widget_config(w).get('print') is not False

def _active_view(w, state):
    """The view a data widget should print: the one the user is looking at (state),
    else the widget's default, else the first."""
    views = [v for v in ((w or {}).get('views') or []) if isinstance(v, dict)]
    if not views:
        return None
    want = (state or {}).get('viewId')
    if want:
        for v in views:
            if str(v.get('viewId')) == str(want):
                return v
    default_id = (((w or {}).get('viewAccess')) or {}).get('defaultViewId')
    for v in views:
        if default_id and str(v.get('viewId')) == str(default_id):
            return v
    return views[0]

def _widget_title(w, state=None):
    """Title shown above a widget on the printout: the live view's label wins (that
    is what the user sees), then the widget's own title."""
    view = _active_view(w, state)
    tc = (view or {}).get('typeConfig') or {}
    cfg = widget_config(w)
    for src in (tc, cfg):
        if (src.get('titleMode') or 'visible') == 'off':
            continue
        t = (src.get('title') or '').strip()
        if t:
            return t
    return ''

# T2306: the title above a widget is drawn the way the screen draws it -- the same
# S/M/L/XL size (`headingSize`) and the same left/center/right (`align`), read from
# the same place the title itself came from. Until then every title printed at a
# fixed 11px, left, whatever the designer chose (tester #49: "widget titles in
# the pdf are not in the same position as on the widget"). Screen defaults per
# widget: Table (a data widget) falls back to L (`HEADING_SIZE[..] ?? 'text-lg'`),
# Pivot / Alert board / Calculator and the rest to S. Paper sizes are the Text
# widget's scale below (_TEXT_TITLE_PX), so a Text heading and a widget title of
# the same size letter print alike.
_TITLE_DEFAULT_SIZE = {'data': 'lg', 'table': 'lg', 'master_detail': 'lg'}


def _widget_title_style(w, state=None):
    """(size, weight, align) for the title above widget `w` on paper."""
    view = _active_view(w, state)
    tc = (view or {}).get('typeConfig') or {}
    cfg = widget_config(w)
    srcs = [tc, cfg]
    # the source that GAVE the title decides first (it is the one the designer edited)
    for i, src in enumerate((tc, cfg)):
        if (src.get('titleMode') or 'visible') != 'off' and str(src.get('title') or '').strip():
            srcs = [src] + [s for j, s in enumerate((tc, cfg)) if j != i]
            break
    size = next((str(s.get('headingSize')).lower() for s in srcs if s.get('headingSize')), None)
    if size not in _TEXT_TITLE_PX:
        size = _TITLE_DEFAULT_SIZE.get((w.get('type') or '').lower(), 'sm')
    align = next((str(s.get('align')).lower() for s in srcs if s.get('align')), 'left')
    if align not in ('left', 'center', 'right'):
        align = 'left'
    return _TEXT_TITLE_PX[size], _TEXT_TITLE_WEIGHT[size], align


def _widget_title_html(w, state=None, title=None):
    """The `.wg-t` line above a widget, or '' when the widget prints no title of its
    own there. Stat tiles carry their title inside the tile; a Text widget prints
    its title inside its own body (_render_text) -- drawing it here as well printed
    it TWICE (T2306)."""
    wtype = (w.get('type') or '').lower()
    if wtype in ('stat', 'text'):
        return ''
    t = _widget_title(w, state) if title is None else title
    if not t:
        return ''
    px, weight, align = _widget_title_style(w, state)
    return ('<div class="wg-t" style="font-size:%dpx;font-weight:%d;text-align:%s">%s</div>'
            % (px, weight, align, _esc(t)))


_HEX6 = re.compile(r'#[0-9a-fA-F]{6}')


def hex_color(v, fallback=''):
    """T2493 (R2-63/66/74): the ONE rule for a colour that lands in a style or an SVG
    attribute -- #rrggbb or `fallback`. A colour out of a print state is text a browser
    wrote; `red" onload=...` is one too. Every stored colour that prints is #rrggbb
    (measured over 925 page and layout files), so nothing real is lost."""
    return v if isinstance(v, str) and _HEX6.fullmatch(v) else fallback


def _placeholder(msg):
    return '<div class="ph">' + _esc(msg) + '</div>'

def _nothing_to_print(secs):
    """T2171: the empty document says WHY when the reason is a setting the reader
    can change. A page whose only section had Export: Exclude printed a bare
    "Nothing to print", read as a bug (the maintainer, 2026-11-11). `secs` = the sections
    that survived the role and condition gates."""
    if secs and all((s.get('header') or {}).get('print') is False for s in secs if isinstance(s, dict)):
        return _placeholder('Nothing to print — every section is set to Export: Exclude '
                            '(Section settings → PDF)')
    return _placeholder('Nothing to print')

# T45 S7: 'reflect colors' -- when a PDF button is configured to preserve on-screen
# colour, the stat tiles carry their colour-rule result (number colour + tile tint)
# onto paper, mirroring StatTile/index.jsx. Threaded via ContextVars (set once per
# build) so the render helpers keep their signatures. _STAT_STYLES stashes each
# tile's computed background keyed by widget id: _render_stat computes it (it already
# fetches the value) and _widget_box applies it to the whole .wg cell (the tile's
# title sits on .wg, above the stat body, so the tint must wrap the cell -- not just
# the number).
_REFLECT_COLORS = _cv.ContextVar('pdf_reflect_colors', default=False)

_STAT_STYLES = _cv.ContextVar('pdf_stat_styles', default=None)

# T297: page-scope print context for renderers that need more than their own
# state -- the draft flag (a master_detail cell reads its record layout from the
# SAME namespace the page config came from) and the full widgetStates map (the
# linked grids inside a printed record layout registered under their own ids).
_PRINT_DRAFT = _cv.ContextVar('pdf_print_draft', default=False)

# T803: the IANA zone the CLIENT reported, so a printed date lands in the same
# hour the user reads on screen. Document-scope on purpose: every widget state in
# one document comes from the same browser, and the SYNTHESIZED states (linked
# widgets, record layouts) carry no tz of their own -- a per-widget lookup would
# leave exactly those printing UTC.
_PRINT_TZ = _cv.ContextVar('pdf_print_tz', default='')

# T1111: the reader's collation locale, document-scope for exactly the reasons
# _PRINT_TZ is -- Chromium renders with no live Request, and the SYNTHESIZED
# widget states (linked grids, record layouts) carry no locale of their own. The
# /api/pdf/* entry points read it off the originating request and set it here;
# every aggregate core and export build below takes it from this var, so a
# printed axis, matrix and grid order the same way the screen does.
_PRINT_LOCALE = _cv.ContextVar('pdf_print_locale', default=_DEFAULT_LOCALE)

# T308 / T1341: operator names as SAVED by FilterControl ("equal") vs the short
# names filters_sql compiles ("eq"). T308 solved that with a PRIVATE map here --
# 28 of the 52 rows of `OP_TO_BACKEND` in FilterControl/utils.js -- and T1173,
# which merged ten such maps into `filter_ops`, did not see this one because it
# was private. It had drifted exactly the way every one of those ten drifted:
# `multiple_select_has_not` -> 'unlike', which on a MultiSelect field compiles to
# `NOT (... so.value ILIKE %s)` with ONE glued pattern `%A,B%`. No single option
# label contains "A,B", so the NOT is true for every row and a "has none of"
# filter excluded NOTHING -- the PDF printed rows the widget on screen hides.
# The other 24 names were simply absent, and absent means the whole synthesis
# bails out, i.e. the widget prints as a "Not printed" placeholder.
#
# There is NOTHING to rename here. `filters_sql` canonicalizes every operator
# name once, in `split_named_operand`, before it dispatches (see its module
# docstring, "Operator NAMES are canonicalized once"), so the raw FilterControl
# name compiles correctly on its own. What this module still owes the caller is
# a CHECK, not a translation: an operator no vocabulary knows must not reach the
# compiler, because there it is DROPPED (loudly, `warn_dropped`) and a dropped
# condition makes the printed set WIDER than the widget's. `_backend_filter`
# answers False for it instead and the caller prints the honest placeholder.
#
# Still refused below, on purpose: a STRUCTURED value (dict/list), because the
# T111 dynamic references resolve against a source record the printer has not
# got. Date tokens are no longer refused -- `filters_sql` resolves them itself
# through `date_tokens`, the same way every other server-side reader of a saved
# filter does; the residual difference is that "today" is the SERVER's day, so a
# reader in a distant timezone can see a one-day-different edge on a period
# token. Printing that beats refusing to print the widget at all.
def _known_op(op):
    """True when any of the three filter vocabularies knows this name (canonical,
    aliased, or one of the two whose operand hides in the name). Deliberately the
    same predicate `backend/scripts/test_filter_op_coverage.py` asserts with."""
    return (op in _fops.CANONICAL_OPS or op in _fops.OP_ALIASES
            or op in _fops.NAME_CARRIES_VALUE)


# Back-compat name only -- `pdf_render` re-exports it (T1179 S2 kept that
# module's import list as the package's public surface) and that file is owned by
# another ticket right now. It is no longer a private opinion: it IS the merged
# alias table, so it cannot drift again. Drop this line together with the
# re-export in pdf_render.py when that file is free.
_OP_TO_BACKEND = _fops.OP_ALIASES

def _backend_filter(node, fmap):
    """FilterControl node -> the {filter_type, filters:[…]} shape filters_sql
    compiles. Returns None for 'nothing to filter' and False for 'cannot be
    translated faithfully' (the caller then refuses to synthesize)."""
    if not isinstance(node, dict):
        return None
    conds = []
    for c in (node.get('conditions') or node.get('filters') or []):
        if not isinstance(c, dict):
            continue
        if c.get('type') == 'group':
            sub = _backend_filter(c, fmap)
            if sub is False:
                return False
            if sub:
                conds.append({**sub, 'type': 'group', 'conditions': sub['filters']})
            continue
        op = c.get('operator') or c.get('type')
        if op in ('always_true', 'always_false'):
            conds.append({'field': c.get('field') or '', 'type': op, 'value': ''})
            continue
        val = c.get('value')
        fid = _fid_int(str(c.get('field') or ''))
        if (not _known_op(op) or isinstance(val, (dict, list))
                or fid is None or fid not in fmap):
            return False
        # The name travels UNCHANGED: filters_sql canonicalizes it, and rewriting
        # it here is what let this module hold an opinion that could disagree.
        conds.append({'field': 'field_%d' % fid, 'type': op,
                      'value': '' if val is None else val,
                      'fieldUidt': c.get('fieldUidt') or ''})
    if not conds:
        return None
    return {'filter_type': 'OR' if str(node.get('logicalOperator') or 'and').lower() == 'or' else 'AND',
            'filters': conds}

_IMG_CACHE = _cv.ContextVar('pdf_img_cache', default=None)

CARD_CHARS = 1000   # T2695: one value's text on a card, block or calendar entry, repeated per item


def card_clip(s):
    s = str(s)
    return s if len(s) <= CARD_CHARS else s[:CARD_CHARS] + '\u2026'


def _cell_html(row, fid):
    """One field of one card: coloured chips when the grid shows chips, else text."""
    ch = (row['chips'] or {}).get(fid)
    if ch:
        return ''.join('<span class="chip" style="background:%s;color:%s">%s</span>'
                       % (hex_color(bg, '#edf0f4'), hex_color(fg, '#374151'), _esc(card_clip(txt))) for (txt, bg, fg) in ch)
    return _esc(card_clip((row['val'] or {}).get(fid) or ''))

def _record_header_html(layout, ctx):
    """T315: the modal's header canvas (headerGrid/headerWidgets) -- where the
    designer puts the record's identity (title field, photo, status) -- as an
    unframed lead block. Shared by BOTH print paths so a record prints the same
    whether it is reached through /api/pdf/record or through a master-detail
    cell on a page (T297), which previously printed the sections alone."""
    # Deferred: pdf_record imports THIS module, so a top-level import would be a
    # cycle. Same pattern as pdf_record's own deferred import of pdf_render.
    from .pdf_record import record_sections, _pdf_roles, _record_widget_box
    try:
        secs = record_sections({'grid': layout.get('headerGrid'),
                                'widgets': layout.get('headerWidgets')},
                               _pdf_roles(ctx.current))
    except Exception as exc:
        # T1340: '' removes the record header from the document silently -- the page
        # still prints, just without the block naming what it is about.
        return swallowed('pdf_common.record_header_failed', '',
                         error=type(exc).__name__)
    if not secs:
        return ''
    ws = [w for w in secs[0]['widgets'] if widget_prints(w)]
    ws.sort(key=lambda w: (int(w.get('y') or 0), int(w.get('x') or 0)))
    boxes = [b for b in (_record_widget_box(w, ctx) for w in ws) if b]
    return ('<section class="sec"><div class="grid24">' + ''.join(boxes) + '</div></section>') if boxes else ''

def _ctx_line(state):
    """T743: one grey line naming the user's active narrowing ("Braki",
    "Pracownik: Nowak Piotr"). The rows were always filtered correctly --
    this says WHY, so a filtered printout cannot be mistaken for a complete one.
    Absent when nothing narrows the data, keeping clean printouts clean."""
    txt = (state or {}).get('__ctx')
    return ('<div class="ctx">%s</div>' % _esc(str(txt).strip())) if isinstance(txt, str) and txt.strip() else ''

# ── document ─────────────────────────────────────────────────────────────────
# T763: "Colors: off" means the sheet is black on white -- ALL of it. The flag
# used to gate only the three renderers that opt into colour (stat tints, grid
# colour rules, card chips), so section background tints, select chips and
# calendar events still printed in colour and the toggle looked broken.
# Chasing every call site is a losing game -- most colour arrives as an INLINE
# style computed deep in a renderer. One override in the stylesheet wins instead:
# an !important author rule beats an inline declaration, so class="mono" on the
# body flattens whatever the renderers produced, including anything added later.
# Images are left alone on purpose: a photo is content, not colour styling.
_MONO_CSS = """
body.mono, body.mono *, body.mono *::before, body.mono *::after{
  background:#fff !important; background-image:none !important;
  color:#111 !important; box-shadow:none !important;
}
body.mono .chip{border:1px solid #999 !important;}
body.mono td, body.mono th, body.mono .sec, body.mono .wg{border-color:#999 !important;}
"""

_CSS = """
*{box-sizing:border-box}
body{margin:0;font-family:'DejaVu Sans','Liberation Sans',Arial,sans-serif;font-size:10px;color:#111827;-webkit-print-color-adjust:exact;print-color-adjust:exact}
h1.doc{font-size:17px;font-weight:700;margin:0 0 10px}
section.sec{margin:0 0 14px;padding:0}
section.framed{border:1px solid #e5e7eb;border-radius:6px;padding:8px 10px}
h2.sec-t{font-size:13px;font-weight:700;margin:0 0 8px;color:#111827}
.grid24{display:grid;grid-template-columns:repeat(24,1fr);gap:8px}
.grid24.rows{row-gap:0;grid-auto-rows:auto}   /* T2306: cells sit on grid rows (y/h); the gap lives on the cell, else every empty row added 8px */
.grid24.rows>.wg{margin-bottom:8px}
.wg-surf{background:#fff;border:1px solid #e5e7eb;border-radius:6px;padding:6px}   /* T308 */
.wg{min-width:0;break-inside:auto;page-break-inside:auto}
.wg.full{width:100%}
.wg-t{font-size:11px;font-weight:600;margin:0 0 4px;color:#374151;break-after:avoid;page-break-after:avoid}
.ph{font-size:9px;color:#9ca3af;font-style:italic;padding:4px 0}
table.grid{border-collapse:collapse;width:100%;table-layout:fixed}
table.grid th,table.grid td{border:1px solid #e5e7eb;padding:3px 5px;vertical-align:top;word-wrap:break-word;overflow-wrap:anywhere}
table.grid th{background:#f3f4f6;color:#111827;font-weight:600;text-align:left}
table.grid thead{display:table-header-group}
table.grid tr{break-inside:avoid;page-break-inside:avoid}
tr.grp td{background:#eef1f5;font-weight:700}
tr.sub td{font-weight:700;border-top:1px solid #9ca3af}
tr.tot td{background:#f3f4f6;font-weight:700;border-top:1px solid #9ca3af}
.a-right{text-align:right}.a-center{text-align:center}.a-left{text-align:left}
.chip{display:inline-block;border-radius:3px;padding:1px 5px;margin:0 2px 2px 0;font-size:9px;line-height:1.5}   /* T763: a rounded RECTANGLE, like the app. 9px on a ~15px-tall chip was a full pill -- the screen's `rounded` is 4px on ~20px, so 3px keeps that ratio. Padding follows: a pill needs side room a rectangle does not. */
.stat{display:flex;flex-direction:column;justify-content:center;height:100%}
.stat-v{font-weight:700;line-height:1.15;color:#111827}
.stat-d{font-size:9px;color:#6b7280;margin-top:2px}
.stat-t{font-size:11px;font-weight:600;color:#374151;line-height:1.2;margin-top:3px}
.chart{break-inside:avoid;page-break-inside:avoid}
.chart svg{width:100%;height:auto}
.chart .ax{stroke:#9ca3af;stroke-width:1}
.chart .gl{stroke:#e5e7eb;stroke-width:0.5}
.chart .tk{font-size:8px;fill:#6b7280;font-family:'DejaVu Sans',sans-serif}
.chart .pgl{display:flex;justify-content:space-between;gap:8px;font-size:9px;line-height:1.3;color:#374151;margin:3px 0 1px}   /* T2556 */
.chart .pgl span{min-width:0;overflow-wrap:anywhere}.chart .pgl b{white-space:nowrap}
.legend{display:flex;flex-wrap:wrap;gap:8px;margin-top:4px}
.legend .lg{font-size:9px;color:#374151;display:inline-flex;align-items:center;gap:3px}
.legend i{width:8px;height:8px;border-radius:2px;display:inline-block}
.img{display:flex;width:100%}
.img img{max-width:100%;max-height:100%}
.rich{font-size:10px;line-height:1.45;color:#374151}
.rich h1,.rich h2,.rich h3{margin:0 0 4px;color:#111827}
.rich p{margin:0 0 4px}
.fld{display:flex;flex-direction:column;gap:1px;padding:2px 0;break-inside:avoid;page-break-inside:avoid}
.fld-l{font-size:8.5px;font-weight:600;color:#6b7280;text-transform:uppercase;letter-spacing:0.03em}
.fld-v{font-size:10px;color:#111827;line-height:1.4;word-wrap:break-word;overflow-wrap:anywhere}
.fld-v .empty{color:#9ca3af}
.ctx{font-size:8.5px;color:#6b7280;font-style:italic;margin:0 0 3px}   /* T743: active filter */
.tab-b{padding:3px 0;break-inside:avoid;page-break-inside:avoid}
.tab-b .cnt{color:#9ca3af;font-weight:400}
/* ── S6: card views (list / gallery / kanban / calendar / timeline) ── */
.cards-list{display:flex;flex-direction:column;gap:5px}
/* T802: columns are COUNTED, not decreed. The screen runs auto-fill against the
   card's min width (CARD_CFG minW 150/210/300 for S/M/L); paper used to hard-code
   four columns, so neither cardSize nor the widget's span nor landscape changed
   anything. --cd-min carries the paper-scaled floor (see _card_min_w) and
   Chromium does the counting against the real printed box. Default 151px = the
   M card, i.e. still four columns across a full-width portrait page. */
/* T1530: the label sheet. Millimetres, not pixels -- a label is a physical
   rectangle and the reader buys sheets by the millimetre. `break-inside:avoid`
   on the cell is the whole reason this is a grid of fixed boxes rather than a
   flowing list: a label split across a page boundary is a wasted sticker. */
.lb-sheet{display:grid;grid-template-columns:repeat(var(--lb-cols,3),var(--lb-w,70mm));gap:var(--lb-gap,2mm);padding:var(--lb-margin,8mm);justify-content:start}
.lb{width:var(--lb-w,70mm);height:var(--lb-h,37mm);display:flex;flex-direction:column;align-items:center;justify-content:center;gap:1mm;overflow:hidden;break-inside:avoid;page-break-inside:avoid}
.lb-q{height:auto;max-height:70%;max-width:70%;image-rendering:pixelated}
.lb-t{font-size:8px;text-align:center;max-width:96%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.lb-x{font-size:8px;color:#6b7280}
.cards-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(var(--cd-min,151px),1fr));gap:6px}
.grp-h{font-size:10px;font-weight:700;color:#374151;background:#eef1f5;padding:3px 6px;border-radius:4px;margin:4px 0 1px;break-after:avoid;page-break-after:avoid}
.cd{display:flex;gap:6px;align-items:flex-start;border:1px solid #e5e7eb;border-radius:6px;padding:5px 6px;background:#fff;break-inside:avoid;page-break-inside:avoid}
.cd-top{flex-direction:column;gap:4px}
.cd-c{padding:4px 5px}
.tree .tr-row{margin-bottom:3px}
.tree .tr-path{opacity:.5}
.tree .tr-note{font-size:9px;color:#6b7280;margin-top:4px}   /* T1395 */
.route .rt-row{display:flex;gap:6px;align-items:flex-start;padding:3px 0;border-bottom:1px solid #e5e7eb}   /* T1396 */
.route .rt-n{flex:0 0 16px;height:16px;border-radius:8px;background:#111827;color:#fff;font-size:9px;font-weight:600;text-align:center;line-height:16px}
.route .rt-flag{flex:0 0 auto;font-size:9px;color:#6b7280;text-transform:uppercase;padding-top:2px}
.route .rt-tx{min-width:0;flex:1}.route .rt-lb{font-size:10.5px;font-weight:600;color:#111827}.route .rt-ad,.route .rt-leg{font-size:9px;color:#6b7280}
.route .rt-map{margin:0 0 6px}.route .rt-map img{display:block;width:100%;max-height:85mm;object-fit:contain;border:1px solid #e5e7eb;border-radius:4px}   /* T1406 */
.route .rt-planned{font-size:9px;color:#6b7280;margin-bottom:4px}.route .rt-note{font-size:9px;color:#b45309;margin-bottom:4px}.route .rt-total{font-size:10px;font-weight:600;margin-top:4px}
.wizard .wz-steps{display:flex;flex-wrap:wrap;gap:10px;margin:0 0 8px;font-size:9.5px;color:#6b7280}   /* T1400 */
.wizard .wz-step .wz-n{display:inline-block;width:14px;height:14px;border-radius:7px;border:1px solid #9ca3af;text-align:center;line-height:13px;font-size:8.5px;margin-right:4px}.wizard .wz-cur{color:#111827;font-weight:600}.wizard .wz-cur .wz-n{background:#111827;color:#fff;border-color:#111827}
.scan .sc-row{display:flex;gap:6px;align-items:baseline;padding:2px 0;border-bottom:1px solid #e5e7eb}   /* T1397 */
.scan .sc-hit{border-bottom-width:2px;border-bottom-color:#111827;padding-bottom:3px;margin-bottom:3px}
.scan .sc-code{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:10px;color:#111827;flex:1;min-width:0;word-break:break-all}
.scan .sc-st{flex:0 0 auto;font-size:9px;color:#374151;text-align:right}
.scan .sc-st.sc-dim{color:#9ca3af}.scan .sc-st.sc-add{font-weight:600;color:#111827}
.scan .sc-cap{font-size:9px;color:#6b7280;text-transform:uppercase;letter-spacing:.03em;margin:4px 0 2px}
.tmr .tmr-row{display:flex;gap:6px;align-items:baseline;padding:2px 0;border-bottom:1px solid #e5e7eb}   /* T1398 */
.tmr .tmr-live{border-left:2px solid #111827;padding-left:4px}
.tmr .tmr-tx{flex:1;min-width:0}.tmr .tmr-lb{display:block;font-size:10.5px;color:#111827}
.tmr .tmr-sub{display:block;font-size:9px;color:#6b7280}
.tmr .tmr-dur{flex:0 0 auto;font-size:9.5px;color:#374151;text-align:right}
.tmr .tmr-total{font-size:10px;font-weight:600;margin-top:4px}
.sched .sd-win{font-size:9px;color:#6b7280;margin-bottom:4px}   /* T1401 */
.sched .sd-lane{border-top:1px solid #e5e7eb;padding:3px 0}
.sched .sd-name{font-size:9.5px;font-weight:600;color:#111827;margin-bottom:1px}.sched .sd-name.sd-un{color:#9ca3af;font-weight:400}
.sched .sd-blk{display:flex;gap:6px;align-items:baseline;padding:1px 0 1px 10px}
.sched .sd-tm{flex:0 0 auto;font-size:9px;color:#6b7280;font-variant-numeric:tabular-nums}
.sched .sd-lb{font-size:10px;color:#111827;min-width:0}
.sched .sd-empty{font-size:9px;color:#9ca3af;padding-left:10px}
table.mx th{font-size:9px;color:#374151;font-weight:600;vertical-align:bottom}   /* T1402 */
table.mx th.mx-none{color:#9ca3af;font-weight:400}
table.mx td{vertical-align:top}
table.mx .mx-card{font-size:9.5px;color:#111827;padding:1px 0;border-bottom:1px solid #f3f4f6}
table.mx .mx-ex{color:#6b7280;margin-left:4px}
.alerts .al-sum{font-size:9.5px;color:#6b7280;margin-bottom:3px}   /* T1403 */
.alerts .al-sum.al-hot{color:#b91c1c;font-weight:600}
.alerts .al-row{display:flex;gap:6px;align-items:center;padding:2px 0;border-bottom:1px solid #e5e7eb;border-left:2px solid transparent;padding-left:4px}
.alerts .al-row.al-hot{border-left-color:#b91c1c}
.alerts .al-tx{min-width:0;flex:1}.alerts .al-lb{font-size:10px;color:#111827}.alerts .al-row.al-hot .al-lb{font-weight:600}
.alerts .al-nt{font-size:9px;color:#6b7280}
.alerts .al-v{flex:0 0 auto;font-size:10px;font-weight:600;font-variant-numeric:tabular-nums;color:#111827}
/* T795: the photo box mirrors MiniatureCard -- object-CONTAIN on a tinted box
   (CardPhotoImg does exactly this on screen), never cover. A printed gallery card
   is ~158px wide against a 74px-tall box, so cover cropped every portrait to a
   horizontal band across the face while the same card on screen showed the whole
   picture. --ph-h carries the box height the view actually uses (see
   _card_photo_h); absent -> today's 74px, so list / kanban print unchanged. */
.cd-ph{flex:0 0 auto;width:44px;height:44px;overflow:hidden;border-radius:4px;background:#f3f4f6}
.cd-top .cd-ph{width:100%;height:var(--ph-h,74px)}
.cd-ph img{width:100%;height:100%;object-fit:contain}
.cd-fill img{object-fit:cover}
.cd-tx{min-width:0;flex:1 1 auto}
.cd-1{font-size:10.5px;font-weight:600;color:#111827;line-height:1.3;word-wrap:break-word;overflow-wrap:anywhere}
.cd-2{font-size:9px;color:#4b5563;line-height:1.35;word-wrap:break-word;overflow-wrap:anywhere}
.cd-lb{color:#9ca3af}
.kb{display:grid;gap:6px;align-items:start}
.kb-col{min-width:0;background:#f8fafc;border:1px solid #e5e7eb;border-radius:6px;padding:4px}
.kb-h{font-size:9.5px;font-weight:700;color:#374151;padding:2px 3px 5px;break-after:avoid;page-break-after:avoid}
.kb-h .cnt{color:#9ca3af;font-weight:400}
.kb-col .cd{margin-bottom:4px}
.cal-t{font-size:12px;font-weight:700;margin:0 0 5px;color:#111827}
table.cal{border-collapse:collapse;width:100%;table-layout:fixed}
table.cal th{background:#f3f4f6;border:1px solid #e5e7eb;padding:2px;font-size:8.5px;color:#374151}
table.cal td{border:1px solid #e5e7eb;vertical-align:top;height:62px;padding:2px;overflow:hidden}
table.cal td.cal-x{background:#fafafa}
.cal-d{font-size:8.5px;font-weight:700;color:#6b7280;margin-bottom:1px}
.cal-e{font-size:var(--cal-ev-fs,8px);line-height:var(--cal-ev-h,11px);min-height:var(--cal-ev-h,11px);color:#111827;background:#eef2ff;border-radius:3px;padding:var(--cal-ev-pad,1px 3px);margin-bottom:1px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
/* T1811: an edge that CONTINUES into the next day is square, so a run reads as one
   run and not as N identical events. Mirrors roundL/roundR in Calendar/chips.jsx;
   the maintainer chose flat edges over a continuous bar (2026-09-22). Modifier classes rather
   than inline style: the chip already carries an inline `style` for its colour, and a
   second source of truth for its shape is how the two drift. */
.cal-e0l{border-top-left-radius:0;border-bottom-left-radius:0}
.cal-e0r{border-top-right-radius:0;border-bottom-right-radius:0}
.cal-tx{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;min-width:0;flex:1}     /* T291 */
.cal-im{width:var(--cal-ev-img,10px);height:var(--cal-ev-img,10px);object-fit:cover;border-radius:2px;flex:none}   /* T291 / T744b */
/* T735: scale to the OWN cell, never to a fixed pixel width. The header photo of
   layout 859 sits at x=22 w=2 -- roughly 65px of an A4 column -- so the T731
   max-width:120px overflowed it and the picture was clipped at the page edge. */
.fld-im{max-width:100%;max-height:90px;object-fit:contain;border-radius:4px}
/* T1440: a signature is READ, not glanced at, so it gets more room than a field
   thumbnail -- and a caption under it, the way a signed line reads on paper.
   Still capped: an over-tall PNG must not push the rest of the sheet off the page. */
.sig{margin:2px 0}
.sig-im{max-width:260px;max-height:110px;object-fit:contain}   /* ~69 x 29 mm: a signature's size on paper */
.sig-cap{font-size:9px;color:#6b7280;margin-top:2px}
.cell-im{width:22px;height:22px;object-fit:cover;border-radius:3px;vertical-align:middle;margin-right:2px} /* T731 */
/* T799: a DOCUMENT thumbnail (PDF/office page 1, DXF drawing) is not an avatar --
   cover would print the middle of an A4 sheet, so it keeps its own ratio inside a
   fixed height, exactly like the cell's thumbnail tile. */
.cell-doc{width:auto;height:26px;max-width:100%;object-fit:contain;border:1px solid #e5e7eb;border-radius:2px;background:#fff;vertical-align:middle;margin-right:2px}
.cell-more{font-size:8px;font-weight:600;color:#6b7280;vertical-align:middle}
"""

DATE_SPAN = '<span class="date"></span>'


def doc_now_text():
    """T1396 finding: Chromium fills `.date` in the header template from ITS OWN
    clock (the Gotenberg container, UTC), so a page printed at 00:05 CEST said
    "9/4/26, 10:05 PM" -- a different DAY than the screen after midnight, and
    than the 'Planned' line the same sheet now prints in the document's zone.
    The header date is produced here instead, in _PRINT_TZ, same spelling as
    the other clocks on the sheet."""
    import datetime as _dt
    tz = None
    name = _PRINT_TZ.get()
    if name:
        try:
            from zoneinfo import ZoneInfo
            tz = ZoneInfo(name)
        except Exception:   # noqa: BLE001 -- an unknown zone name falls back to UTC, the pre-T1396 behaviour
            tz = None
    return _dt.datetime.now(tz or _dt.timezone.utc).strftime('%-d %b %Y, %H:%M')


def _chrome_html(kind, left, right):
    """Gotenberg header/footer are standalone documents: no inherited CSS, and
    Chromium substitutes .pageNumber / .totalPages / .date. Built by concatenation,
    NOT %-formatting -- the CSS contains `width:100%`, which %-formatting would try
    to read as a conversion specifier (ValueError)."""
    color = '#6b7280' if kind == 'header' else '#9ca3af'
    if right == DATE_SPAN:
        right = _esc(doc_now_text())        # the document's zone, not the container's (T1396)
    return ('<html><head><meta charset="utf-8"><style>'
            "body{box-sizing:border-box;font-family:'DejaVu Sans',sans-serif;font-size:8px;margin:0;padding:0 12mm;"
            'width:100%;color:' + color + ';}'
            '.row{display:flex;justify-content:space-between;width:100%;align-items:center;gap:6mm;}'
            # T748: a full breadcrumb is now the longest thing in this bar. The left
            # cell truncates instead of pushing the date / page numbers off the sheet
            # -- the same failure box-sizing fixed once already, just from content.
            '.l{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}'
            '.r{flex:none;white-space:nowrap;}'
            '</style></head><body><div class="row"><span class="l">' + left + '</span>'
            '<span class="r">' + right + '</span></div></body></html>')


# ── Text widget (T1332) ──────────────────────────────────────────────────────
# Lives HERE, not in pdf_render, for two reasons: its helpers (_esc,
# widget_config) are already in this module, and pdf_render has been over its
# recorded size cap since deb08fe2 -- putting a growing renderer back into the
# repo's largest file is the move the size gate exists to stop.
def _safe_rich(html_str: str) -> str:
    """Rich-text passthrough for the print document. T2431: an allow-list
    sanitiser (pdf_sanitize), not the two regexes this used to be -- those let
    single-quoted / unquoted on* handlers and style="background:url(...)" through,
    and Gotenberg's Chromium DOES have network, so the claim "no network" this
    docstring made was wrong. The body may also carry record values composed in by
    pdf_record._compose_text_widget, which escapes them first."""
    return sanitize_rich_html(html_str)


# T1332: title ladder ON PAPER. Not the screen's absolute px (14/16/18/20) --
# those sit on a 14px body while `.rich` is 10px, so copying them would double a
# title instead of the ~1.3x chosen. The RATIO carries: screen size / 14 * 10.
_TEXT_TITLE_PX     = {'sm': 10, 'md': 11, 'lg': 13, 'xl': 14}
_TEXT_TITLE_WEIGHT = {'sm': 500, 'md': 600, 'lg': 600, 'xl': 700}

def _render_text(w):
    """T1332: print BOTH slots, aligned -- `config.title` never reached paper, so
    a widget whose copy lived there printed as nothing (northwind layout 868), and
    every widget printed left regardless of `align`.

    Show/hide is COPIED from widgets/Text/index.jsx + WidgetHeader so paper and
    screen cannot drift: title shows iff titleMode=='visible' (default visible);
    body shows iff descriptionMode=='visible' (default: visible when there IS
    copy). 'tooltip' prints nothing -- paper has no hover. That rule is why this
    is not simply "also print the title": 868 holds title='Heading' with
    titleMode='off', which must stay off paper as it is off screen.

    Tokens are already resolved by pdf_record._compose_text_widget (T1317), which
    composes `title` too. The title is a plain-text slot on screen (no markdown),
    hence _esc not _safe_rich. Guarded by scripts/test_pdf_text_widget.py."""
    cfg = widget_config(w)
    body = cfg.get('html') or cfg.get('richText') or cfg.get('content') or cfg.get('body') or ''
    desc = cfg.get('description') or ''
    title = str(cfg.get('title') or '').strip()
    title_mode = str(cfg.get('titleMode') or 'visible').strip().lower()
    desc_mode = str(cfg.get('descriptionMode') or ('visible' if (body or desc) else 'off')).strip().lower()
    align = str(cfg.get('align') or 'left').strip().lower()
    if align not in ('left', 'center', 'right'):
        align = 'left'
    size = str(cfg.get('headingSize') or 'lg').strip().lower()
    parts = []
    if title and title_mode == 'visible':
        parts.append('<p style="font-size:%dpx;font-weight:%d;color:#111827;'
                     'margin:0 0 3px;line-height:1.25">%s</p>'
                     % (_TEXT_TITLE_PX.get(size, 13), _TEXT_TITLE_WEIGHT.get(size, 600), _esc(title)))
    if desc_mode == 'visible':
        if body:
            parts.append(_safe_rich(str(body)))
        elif desc:
            parts.append(_esc(str(desc)).replace('\n', '<br/>'))
    if not parts:
        return ''
    # .a-left/.a-center/.a-right already exist in the stylesheet, unused until now.
    return '<div class="rich a-%s">%s</div>' % (align, ''.join(parts))


# T1342: labels for the widget types the PDF renderers have no painter for. There
# is no backend registry, so this is a MIRROR of widgets/registry.js (page) and
# recordWidgets/registry.js (record). It lives HERE, not in either renderer,
# because both print trees read it -- putting it in one would make the other a
# copy. A type missing from the map falls back to its own key prettified, so a
# widget added tomorrow still announces itself instead of vanishing.
_WIDGET_LABELS = {
    'map': 'Route map', 'scanner': 'Scanner', 'timer': 'Timer',
    'calculator': 'Calculator', 'wizard': 'Multi-step form',
    'scheduler': 'Scheduler', 'tree': 'Tree', 'matrix': 'Matrix',
    'alerts': 'Alert board', 'comments': 'Comments', 'signature': 'Signature',
}


def _unsupported_placeholder(w, wtype):
    """T1342: a widget with no PDF painter says so instead of leaving a hole.

    The class is T1031 S12fx2's, found again by the 2026-09-02 parity matrix:
    ten page types and three record types returned '' from the dispatch tail, so
    a document simply lacked them and nothing on paper distinguished "this
    widget prints nothing" from "this widget was never there". The reader cannot
    tell, and neither could the designer, who was being offered an Export toggle
    for it all along.

    Two types are excluded ON PURPOSE, and both are chrome rather than content:
    `buttons` is a control (pdf_record has said so since T45) and
    `section_header` carries the SECTION's own print flag instead of a widget one
    -- WidgetConfigPanel does not even offer it the Export toggle. Announcing
    either would put a box into every document that has one.

    The caller's `print` filter runs FIRST (widget_prints in _render_section /
    _render_record_section), so a designer who switched Export off still gets
    nothing at all -- which is what makes the toggle honest rather than merely
    present.
    """
    if wtype in ('section_header', 'buttons'):
        return ''
    label = _WIDGET_LABELS.get(wtype) or (wtype or 'widget').replace('_', ' ').capitalize()
    return _placeholder('Not printed — %s' % label)
