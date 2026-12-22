# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/pdf_record.py  (T44/T45 / T1179 S2)
# The RECORD document: sections, their visibility conditions, the record context
# and the per-field rendering that a record-detail layout compiles to.
#
# One deliberate cycle-breaker below, and T1481 narrowed it to what is genuinely
# irreducible: `_render_record_widget` needs `_render_view` (a linked section IS a
# view) while the view dispatcher needs this module (a master_detail view IS a
# record). View and record paint each other, so the recursion is in the DOMAIN and
# no arrangement of files removes it -- it is declared once, inside the function
# that needs it. The other three names it used to fetch that way (`_render_text`,
# `_render_stat`, `render_instrument`) were never part of any cycle and are now
# ordinary module-scope imports.
import json
import os

from .collation import DEFAULT_LOCALE as _DEFAULT_LOCALE
from .observability.swallow import swallow
from .router_export import (_cell_chips, _disp, _field_map, _fid_int, _flatten_cell, _fmt_num,
                            _number_field_fmts, _select_option_colors,
)
from .pdf_images import _inline_image, _reset_doc_images, trust_row_files, _attachment_list, pick_signature
# T1440: _synth_linked_state moved to pdf_record_synth (see that module for why THIS
# block and not the condition family). It is re-exported here on purpose: pdf_render
# re-exports it onward under `# noqa: F401`, and _render_record_widget below resolves
# it as a module global, so a test patching pdf_record._synth_linked_state still binds
# the name the caller reads. _CARD_CFG_PX and _backend_filter left with it -- they had
# no other reader here, and check_dead_imports said so on the first run.
from .pdf_record_synth import _synth_linked_state, _SYNTH_COL_LIMIT   # noqa: F401
from .pdf_conditions import _condition_hit, _widget_visible   # T1334
from .pdf_stat import _render_record_stat               # T1342/T1481: the same painter the page path uses
from .pdf_select_modes import multi_select_html   # T2151
from .pdf_common import (_unsupported_placeholder, _esc, hex_color, _placeholder, _nothing_to_print, _render_text, widget_config, widget_id_of, widget_prints, _chrome_html, _ctx_line, _record_header_html, GRID_COLS, _BG_TINTS, _CSS, _MONO_CSS, _REFLECT_COLORS, _PRINT_LOCALE, _PRINT_TZ, _STAT_STYLES)
from .pdf_data import doc_tz, _HOST_RECORD
from .pdf_scope import bind_state   # T2493
from .pdf_limits import PrintError, doc_notes_html, paint_guard   # T2493
from .recordlayout_views import sections_to_show   # T684

# T306 follow-up: hard ceiling on columns a SYNTHESIZED table may print. A widget
# whose designer left every column visible would otherwise hand Chromium a
# hundred-column grid and time the whole document out; the snapshot path is
# unaffected (the client sends exactly what is on screen).

def _pdf_roles(current):
    """The role SET a document is rendered FOR -- permissions.preview_roles, i.e.
    View-As aware (T889). An owner previewing as Office exports Office's document,
    matching the screen section for section; everyone else renders for their real
    roles (preview_roles falls through to effective_roles). This reverses the T238
    stance ("a preview is a way of looking, not a way of authoring a file"): the
    export button sits ON the previewed screen, so a file that silently un-hides
    sections contradicts the very thing View-As promises. Safe to honor here:
    view_as is owner-only and only ever narrows -- content can disappear relative
    to god-mode, never appear. Enforcement (router_pdf's button gate,
    _pdf_export_allowed) deliberately stays on effective_roles."""
    from .permissions import preview_roles
    return preview_roles(current)

def record_sections(layout, roles=None, ctx=None, page_id=None, view_id=None):
    """record layout -> [{id, header, widgets:[{id,type,config,x,y,w,h}]}].

    Two shapes exist and both are live (recordlayout_schema keeps legacy layouts
    untouched -- zero migration): sections-mode ({sections:[{header, body:{grid,
    widgets}}]}) and the legacy flat one ({grid:[], widgets:{}}). Normalize the flat
    one into a single unnamed section so the renderer sees one model. This mirrors
    RecordLayoutEngine.recordSectionsView exactly -- grid carries the geometry, the
    widgets map carries type+config, joined on the grid key `i`.

    T238: when `roles` (a role SET) is given, the
    same visibleTo/ownerOnly gate the screen applies is applied here -- a section
    hidden from the caller's role is dropped whole, and a widget hidden inside a
    visible section is dropped too. Since T889 every caller passes _pdf_roles
    (permissions.preview_roles), so an owner's active View-As narrows the set and
    the document matches the previewed screen; a non-owner renders for their real
    roles either way. Passing
    roles=None keeps the old unfiltered behaviour (used by callers that have already
    gated, e.g. nothing today -- every caller passes roles)."""
    from .permissions import can_access_widget, _widget_perms

    gated = roles is not None

    def _join(grid, widgets):
        out = []
        for g in (grid or []):
            if not isinstance(g, dict):
                continue
            key = str(g.get('i') or '')
            w = (widgets or {}).get(key)
            if not isinstance(w, dict):
                continue
            if gated and not can_access_widget(roles, _widget_perms(w)):
                continue
            out.append({
                'id': key, 'type': w.get('type') or '', 'config': w.get('config') or {},
                'shared': w.get('shared') if isinstance(w.get('shared'), dict) else None,
                'x': int(g.get('x') or 0), 'y': int(g.get('y') or 0),
                'w': int(g.get('w') or 12), 'h': int(g.get('h') or 2),
            })
        return out

    if isinstance(layout.get('sections'), list):
        secs = sections_to_show(layout, view_id)      # T684: tab order, no hidden tabs
        if gated:
            secs = [s for s in secs if can_access_widget(roles, s.get('header') or {})]
        # T1073/T1076: the condition, answered ONCE per section. The old shape
        # asked twice -- harmless while every rule was a dict lookup on a row in
        # memory, a DOUBLED AGGREGATE the moment the stat arm arrived.
        answered = [(s, _section_condition(s.get('header') or {}, ctx, page_id, s.get('id'))) for s in secs]
        return [{'id': s.get('id'), 'header': s.get('header') or {},
                 # 'collapse' prints what a collapsed section shows on screen: the
                 # header, no body. Same answer, same shape, no third rule.
                 'widgets': ([] if v == 'collapse'
                             else _join((s.get('body') or {}).get('grid'), (s.get('body') or {}).get('widgets')))}
                for s, v in answered if v != 'hide']
    return [{'id': None, 'header': {}, 'widgets': _join(layout.get('grid'), layout.get('widgets'))}]

def _stat_section_condition(vw, ctx, page_id, section_id):
    """T1076: the STAT arm, answered on the SERVER. The screen asks
    /api/stat through batchedAggregateGet; this asks the same endpoint function
    directly, so the document and the screen cannot drift into two different
    counts of the same thing.

    `current` is the caller's own identity, so the aggregate is computed under
    the caller's permissions -- a section cannot become a hole through which a
    reader counts rows they may not see. pageId/widgetId are passed whenever the
    caller knows them, which keeps _perm_is_widget_accessible in play; when the
    call site has no page (a record printed outside a page context) the section's
    own role gate above has already run.

    Returns True (show) / False (do not). Any failure returns True -- see the
    fail-open note in _section_condition.
    """
    stat = vw.get('stat') or {}
    rule = vw.get('rule') or {}
    tid = stat.get('tableId')
    if tid is None or ctx is None or getattr(ctx, 'current', None) is None:
        return True
    try:
        from .router_stat import get_stat          # local: avoid import cycle
        kw = {
            'tableId': str(tid),
            'aggregation': str(stat.get('aggregation') or 'count_records'),
            'field': str(stat.get('field') or ''),
            'where': '',
            'filters': json.dumps(stat['filters']) if isinstance(stat.get('filters'), dict) else '',
            'pageId': page_id, 'widgetId': section_id, 'current': ctx.current,
            # T1076 verify: these three MUST be passed, even as None. get_stat is
            # a DECORATED endpoint, so an argument left out does not arrive as
            # None -- it arrives as the FastAPI `Query(None)` default object, and
            # require_table_in_tenant(hostTable, ...) then raises 404 on it. The
            # except below turned that crash into fail-open, so EVERY page section
            # with a stat rule printed unconditionally while the screen hid it,
            # and nothing said a word. Same trap T1111 hit on the pivot export --
            # an in-process caller of a decorated endpoint owns its whole
            # signature.
            'hostTable': None, 'hostRow': None, 'linkField': None,
        }
        link = stat.get('linkField')
        if link and ctx.table_id is not None and ctx.row_id is not None:
            # A link-scoped rule with nothing to scope to must NOT fall back to
            # counting the whole table -- that answers a different and much larger
            # question. Same refusal the client makes in useSectionStatVisibility.
            kw.update(hostTable=str(ctx.table_id), hostRow=str(ctx.row_id),
                      linkField=str(link))
        elif link:
            return True
        value = (json.loads(get_stat(**kw).body) or {}).get('value')
    except Exception:
        # T1300: fail-open for the WHOLE rule is the intent (a print must not
        # 500 over a visibility rule), but "printed unconditionally" is what the
        # T1076 crash looked like too -- so the fallback is counted.
        swallow("pdf_record._stat_section_condition", page_id=page_id, section_id=section_id)
        return True
    return _eval_stat_rule(value, rule)

def _eval_stat_rule(value, rule):
    """Mirror of evalStatRule in hooks/useSectionStatVisibility.js and of
    STAT_RULE_OPS in form_visibility.py. An operator this build does not know
    returns True: unknown means unanswerable, and unanswerable means show."""
    op = (rule or {}).get('operator')
    if not op:
        return True
    if op == 'empty':
        return value is None or value == 0
    if op == 'not_empty':
        return value is not None and value != 0
    try:
        a, b = float(value), float(rule.get('value'))
    except (TypeError, ValueError):
        return True
    return {
        'equal': a == b, 'not_equal': a != b,
        'higher_than': a > b, 'higher_than_or_equal': a >= b,
        'lower_than': a < b, 'lower_than_or_equal': a <= b,
    }.get(op, True)

def _section_condition(header, ctx, page_id=None, section_id=None):
    """'show' | 'collapse' | 'hide' for ONE section header.

    FAIL-OPEN, and the same ways the screen fails open (RecordLayoutEngine,
    useSectionStatVisibility): no rule, nothing evaluable in it, an operator this
    build cannot run, or an aggregate that would not answer all resolve to
    'show'. A section that disappears from a document because its controller
    field was deleted or its query timed out looks like a bug and looks like a
    permission, while being neither -- and unlike the screen, nobody can click to
    find out.
    """
    vw = (header or {}).get('visibleWhen')
    if not isinstance(vw, dict):
        return 'show'
    outcome = 'collapse' if (header or {}).get('visibleWhenMode') == 'collapse' else 'hide'
    if vw.get('source') == 'stat':
        return 'show' if _stat_section_condition(vw, ctx, page_id, section_id) else outcome
    hit = _condition_hit(vw, ctx, "pdf_record._section_condition",
                         page_id=page_id, section_id=section_id)
    return 'show' if (hit is None or hit) else outcome


class _PageCondCtx:
    """T1076 verify: the little that _section_condition needs on a PAGE.

    A page has no mounted record, so `record` is None on purpose -- the record
    arm of a rule then fails open ('show'), which is the same answer the screen
    gives there. Only the stat arm has anything to compute, and it needs the
    caller's identity so the aggregate runs under the caller's permissions.
    """

    __slots__ = ("current", "table_id", "row_id", "record", "fmap")

    def __init__(self, current):
        self.current = current
        self.table_id = None
        self.row_id = None
        self.record = None
        self.fmap = None

class _RecordCtx:
    """Everything the record widgets need, resolved once per document."""

    def __init__(self, table_id, row_id, record, fmap, states, current):
        self.table_id = table_id
        self.row_id = row_id
        self.record = record or {}
        self.fmap = fmap                      # {fid:int -> (name, model)}
        self.states = states or {}
        self.current = current
        self._colors = {}                     # fid -> select option colour map (lazy)
        self._dlabels = None                  # fid -> field_meta displayLabel (lazy)
        self._fmeta = None                    # fid -> whole field_meta entry (lazy, T981)
        self._nfmt = None                     # fid -> number display format (lazy, T1240)
        self._dopts = None                    # fid -> date display opts (lazy, T1326)
        self._dur = None                      # fid -> duration_format (lazy, T1326)

    def colors(self, fid):
        if fid not in self._colors:
            try:
                self._colors[fid] = _select_option_colors(fid)
            except Exception:
                self._colors[fid] = {}
        return self._colors[fid]

    def date_opts(self):
        """T1326: fid -> date display opts (date_display.field_opts) for every
        date-typed field of the table, formulas included. Read once per document,
        the same reader the export uses (T803), so a date prints on paper the way
        the grid shows it -- before T1326 a record field widget printed raw ISO."""
        if self._dopts is None:
            try:
                from .date_display import field_opts
                self._dopts = field_opts([(fid, model) for fid, (_n, model) in self.fmap.items()])
            except Exception:
                swallow('pdf_record.date_opts')
                self._dopts = {}
        return self._dopts

    def duration_formats(self):
        """T1326: fid -> duration_format for the table's duration fields."""
        if self._dur is None:
            fids = [fid for fid, (_n, model) in self.fmap.items() if model == 'durationfield']
            self._dur = {}
            if fids:
                try:
                    from .pg import pg_connect
                    conn = pg_connect()
                    try:
                        cur = conn.cursor()
                        cur.execute("SELECT field_ptr_id, duration_format FROM database_durationfield WHERE field_ptr_id = ANY(%s)", (fids,))
                        self._dur = {r[0]: r[1] for r in cur.fetchall()}
                    finally:
                        conn.close()
                except Exception:
                    swallow('pdf_record.duration_formats')
                    self._dur = {}
        return self._dur

    def number_formats(self):
        """{fid -> (prefix, suffix, decimals, separator)} for the fields that HAVE
        a number display format, read once per document.

        T1240: a field widget printed the raw value, so a price the grid shows as
        "2 287 434,00 EUR" reached paper as "2287434". The TABLE widget on the same
        sheet was already right, because it goes through router_export._build_export,
        where formatting is a separate step (_number_field_fmts + _fmt_num) rather
        than part of _flatten_cell -- and a record field never goes through that path
        at all. So the reader and the formatter are IMPORTED, not reimplemented; a
        second copy of "how a number looks" is exactly how the two would drift.

        One query for the whole layout (same shape as field_meta / display_labels),
        not one per field: a record layout can carry dozens of them.
        """
        if self._nfmt is None:
            try:
                self._nfmt = _number_field_fmts(list(self.fmap.keys()))
            except Exception:
                swallow('pdf_record.number_formats')
                self._nfmt = {}
        return self._nfmt

    def field_meta(self):
        """Whole field_meta overlay for this table, {fid:int -> entry}, read once
        per document. T981 turned the old displayLabel-only reader into this: two
        consumers now (the label chain and the formula selectStyle chip) and the
        next key would have been a third file read of the same JSON. Missing file
        / unreadable JSON -> empty overlay: no presentation detail is worth
        failing a document over."""
        if self._fmeta is None:
            self._fmeta = {}
            try:
                from .tenant_paths import field_meta_dir
                path = os.path.join(field_meta_dir((self.current or {}).get('tenant_id')),
                                    '%d.json' % int(self.table_id))
                with open(path, encoding='utf-8') as f:
                    meta = json.load(f)
                for key, val in ((meta.get('fields') or {}) or {}).items():
                    fid = _fid_int(key)
                    if fid is not None and isinstance(val, dict):
                        self._fmeta[fid] = val
            except Exception:
                pass
        return self._fmeta

    def select_style(self, fid):
        """T981: the formula selectStyle overlay for one field, or None."""
        st = (self.field_meta().get(fid) or {}).get('selectStyle')
        return st if isinstance(st, dict) and st.get('options') else None

    def display_labels(self):
        """field_meta displayLabel overlay for this table, read once per document.

        Third link in FieldWidget's label chain, so a field renamed panel-side
        (not in Baserow) prints under the name the user actually sees."""
        if self._dlabels is None:
            self._dlabels = {}
            for fid, val in self.field_meta().items():
                lbl = (val or {}).get('displayLabel')
                if isinstance(lbl, str) and lbl.strip():
                    self._dlabels[fid] = lbl.strip()
        return self._dlabels

def _as_number(v):
    """The one number in `v`, or None. T1240: `None` means "do not format" -- an
    empty cell keeps its dash instead of becoming "0,00 EUR", and a bool is not a
    quantity even though Python says it is an int."""
    if v is None or isinstance(v, bool) or v == '':
        return None
    if isinstance(v, (int, float)):
        return v
    if isinstance(v, str):
        try:
            return float(v.strip())
        except ValueError:
            return None
    return None


def _render_record_field(w, ctx):
    """One `field` widget: label + the row's value for that field.

    Role-gating is INHERITED, not re-implemented: get_table_data already stripped
    fields the real role may not read, so a gated field is simply absent from the
    record dict -> we render nothing (exactly what the grid does). Values reuse the
    export's own flatten/chip helpers, so a select prints as the same coloured chip
    it shows on screen, and a number with the same formatting."""
    cfg = widget_config(w)
    fid = _fid_int(str(cfg.get('fieldId') or ''))
    if fid is None or fid not in ctx.fmap:
        return ''                                    # field deleted / unknown
    name, model = ctx.fmap[fid]
    if name not in ctx.record:
        return ''                                    # role-stripped -> not on paper
    raw = ctx.record.get(name)

    # Mirror FieldWidget's label resolution EXACTLY:
    #   text  = config.title > config.label > field_meta displayLabel > column name
    #   shown = config.titleMode (legacy fallback: config.labelHidden === true)
    # What was here read `label` / `labelMode` / `hideLabel`. Only `label` is a real
    # key -- `labelMode` and `hideLabel` are written NOWHERE in the frontend, so a
    # custom title never reached the paper and a hidden label always printed. That
    # divergence became load-bearing once titles stopped being baked into config
    # (cefb699a): reading `label` alone would now print the raw column name for
    # every field, ignoring both overrides and panel-side renames.
    fid_label = ctx.display_labels().get(fid)
    label = ((cfg.get('title') or '').strip() or (cfg.get('label') or '').strip()
             or fid_label or name)
    title_mode = cfg.get('titleMode') or ('off' if cfg.get('labelHidden') is True else 'visible')
    # 'tooltip' parks the label behind a hover affordance paper does not have. It is
    # printed rather than dropped, for the same reason section headings print even
    # when header.visible is false: on paper the alternative is a value with no name.
    show_label = title_mode != 'off'

    chips = _cell_chips(raw, model, ctx.colors(fid), ctx.select_style(fid))   # T981: formula selectStyle chip
    _multi = multi_select_html(chips, ctx.colors(fid), cfg) if model == 'multipleselectfield' else None   # T2151
    if _multi is not None:
        value_html = _multi
    elif chips:
        value_html = ''.join(
            '<span class="chip" style="background:%s;color:%s">%s</span>' % (hex_color(bg, '#edf0f4'), hex_color(fg, '#374151'), _esc(txt))
            for (txt, bg, fg) in chips)
    else:
        # T731: an image attachment prints as the PICTURE, not as its file name --
        # the same thing the field shows on screen. The raw value is already in
        # ctx.record (this renderer never went through the flattening export
        # matrix), so no extra query is needed; non-image files keep the name.
        # Applies to plain Attachment fields and to Lookup/Formula envelopes
        # around one, since _inline_image unwraps both.
        img = _inline_image(raw) if model in ('filefield', 'formulafield', 'lookupfield') else None
        if img:
            value_html = '<img class="fld-im" src="%s"/>' % _esc(img)
        else:
            flatv = _flatten_cell(raw)
            # T1240: same number format the grid shows (prefix / suffix / decimals /
            # thousands separator). The export gates this on isinstance(v, (int, float))
            # because its matrix already holds numbers; a record value arrives by
            # another road and a numberfield often turns up as the STRING
            # "2287434.00", so a numeric string counts too. Anything that is not one
            # number -- a lookup's joined list, plain text -- falls through unchanged,
            # and a field with no format has no entry here at all.
            _spec = ctx.number_formats().get(fid)
            _num = _as_number(flatv) if _spec else None
            if _num is not None:
                value_html = _esc(_fmt_num(_num, _spec))
            else:
                # T1326: the same rule for dates and durations -- the field's own
                # display format, read the way the export reads it (T803). Before,
                # a date field widget printed raw ISO and a duration raw seconds,
                # while the token beside it (and the grid) showed them formatted.
                _dfo = ctx.date_opts().get(fid)
                if _dfo and isinstance(raw, str):
                    from .date_display import format_value
                    flat = format_value(raw, _dfo, _PRINT_TZ.get())   # T2512: the reader's zone, as on the screen
                elif model == 'durationfield' and fid in ctx.duration_formats():
                    from .compose_text import format_duration
                    flat = format_duration(flatv, ctx.duration_formats().get(fid))
                else:
                    flat = _disp(flatv)
                value_html = _esc(flat).replace('\n', '<br/>') if flat else '<span class="empty">—</span>'

    # T741 / T763: the field's own Value size reaches paper. The keys are the ones
    # the inspector actually writes -- xsmall / default / large / xlarge / xxlarge
    # (utils/textSizes.js FIELD_SIZE). T741 mapped invented names ('small',
    # 'medium') and knew neither xsmall nor xxlarge, so BOTH ends of the scale fell
    # through to the 10px default: a record title set to XL printed at body size,
    # which is exactly the header that looked wrong.
    # Paper is denser than a screen, so these are not the screen's px; the RATIO
    # between steps is what mirrors FIELD_SIZE (14/14/18/22/26 -> 8/10/13/17/21).
    # Bold from 'large' up, matching the semibold/bold the screen switches on.
    _sz = {'xsmall': 8, 'default': 10, 'large': 13, 'xlarge': 17, 'xxlarge': 21}.get(
        str((widget_config(w) or {}).get('size') or 'default').strip().lower(), 10)
    _vstyle = (' style="font-size:%dpx;font-weight:600"' % _sz) if _sz > 10 else (
        ' style="font-size:%dpx"' % _sz if _sz < 10 else '')
    return ('<div class="fld">'
            + (('<div class="fld-l">' + _esc(label) + '</div>') if show_label else '')
            + '<div class="fld-v"' + _vstyle + '>' + value_html + '</div></div>')

def _render_signature(w, ctx):
    """T1440: the signature widget prints the SIGNATURE.

    It stored a PNG in an attachment field and the record PDF answered
    "Not printed - Signature" -- honest, and the wrong answer for the one widget
    whose content is usually the entire reason the document is printed at all
    (an acceptance protocol, a quote). The picture pipeline it needs was already
    here: the `field` widget has drawn attachment images since T731, with the
    per-document cache and the download ceiling that go with it.

    LAST signature, not first image. The widget appends and shows the most
    recent one on screen (utils/signatureFile.js, twin: pick_signature), so first-image would print a
    signature that is real, in the right place, and not the one the reader is
    looking at -- the failure that leaves no trace. _inline_image resolves the
    FIRST file of whatever it is given, so the choice is made here and one dict
    is handed down.

    A record with no signature yet says so. An empty box would be indistinguishable
    from a widget that failed to print, which is exactly the state T1342 replaced
    with placeholders.
    """
    cfg = widget_config(w)
    fid = _fid_int(str(cfg.get('fieldId') or ''))
    if fid is None or fid not in ctx.fmap:
        return _placeholder('Signature — no attachment field is set in the widget setup')
    if ctx.fmap[fid][0] not in ctx.record:
        return ''                             # T2493 (R2-69): hidden from this role -- not even that it is empty
    raw = ctx.record.get(ctx.fmap[fid][0])
    shot = pick_signature(_attachment_list(raw))   # T2503: a photo beside it is not the signature
    # T1440: a bigger raster than the card budget, on purpose. At the default 128 px
    # the signature reached paper 27.7 x 5.3 mm -- measured, not guessed -- which is
    # present but not what a signature is for. 600 leaves the pad's own 420x140 PNG
    # untouched (thumbnail only shrinks), and one image per sheet cannot repeat the
    # document-size problem the 128 budget exists to prevent.
    img = _inline_image(shot, box=600) if shot else None
    if not img:
        return _placeholder('Not signed')
    label = str(cfg.get('label') or '').strip()
    return ('<div class="sig"><img class="sig-im" src="%s"/>%s</div>'
            % (_esc(img), ('<div class="sig-cap">%s</div>' % _esc(label)) if label else ''))


def _render_record_tabs(w, ctx):
    """`tabs`: one linked field per tab. Printed as the LIST OF LINKED RECORDS per
    tab (their names, as chips), read straight off the host row's link value.

    Deliberately not a full table per tab: only the ACTIVE tab is mounted in the
    browser, so only it could have a print state, and the other tabs' columns are
    not knowable server-side without guessing. Names are what the link actually
    carries, so this is honest and complete -- every tab prints, none is silently
    empty. A full table per tab is a follow-up if it ever proves needed."""
    cfg = widget_config(w)
    tabs = [t for t in (cfg.get('tabs') or []) if isinstance(t, dict)]
    if not tabs:
        return _placeholder('No tabs configured')
    out = []
    for t in tabs:
        fid = _fid_int(str(t.get('fieldId') or ''))
        if fid is None or fid not in ctx.fmap:
            continue
        name, _model = ctx.fmap[fid]
        if name not in ctx.record:
            continue                                  # role-stripped link -> skip the tab
        val = ctx.record.get(name)
        items = val if isinstance(val, list) else ([] if val in (None, '') else [val])
        label = (t.get('label') or '').strip() or name
        body = ''.join(
            '<span class="chip" style="background:#edf0f4;color:#374151">%s</span>'
            % _esc(_disp(it.get('value') if isinstance(it, dict) else it))
            for it in items) or '<span class="empty">—</span>'
        out.append('<div class="tab-b"><div class="fld-l">%s <span class="cnt">(%d)</span></div>'
                   '<div class="fld-v">%s</div></div>' % (_esc(label), len(items), body))
    return ''.join(out) or _placeholder('No linked fields in tabs')

def _compose_text_widget(w, ctx):
    """T1317: a record Text widget's title / description may carry field tokens
    ({{field_12 | unique | sort}}). Resolve them against ctx.record and hand
    _render_text a copy of the widget with the composed copy in place.

    ctx.record is the row get_table_data returned for the REQUESTER, i.e. already
    stripped of every field the real role may not read (the same contract
    _render_record_field relies on) -- so a token naming a masked field composes
    to '' here exactly as it does on screen, and the paper cannot show a value the
    screen would not. Never resolve against a raw PG row.

    No markdown escape on this side: the paper prints the description as plain
    text (_render_text escapes HTML, not markdown), so an escaped `\\*` would show
    its backslash. The screen escapes because it runs the markdown pass after.
    Same grammar both sides -- backend/compose_text.py mirrors
    utils/composeText.js under one fixture."""
    from .compose_text import make_lookup, resolve_tokens
    cfg = widget_config(w)
    keys = [k for k in ('title', 'description', 'content') if '{{' in str(cfg.get(k) or '')]
    if not keys:
        return w
    id_to_title = {'field_%d' % fid: name for fid, (name, _model) in ctx.fmap.items()}
    # T1326: a token reads like the field widget beside it -- the same number
    # spec (_fmt_num), the same date opts (date_display) and the same duration
    # format, keyed by title because that is how the row is keyed.
    from .date_display import format_value
    from .compose_text import format_duration
    nfmt, dopts, dur = ctx.number_formats(), ctx.date_opts(), ctx.duration_formats()
    fmt_by_title = {}
    for fid, (name, model) in ctx.fmap.items():
        if fid in nfmt:
            fmt_by_title[name] = (lambda x, sp=nfmt[fid]: _fmt_num(x, sp) if _as_number(x) is not None else str(x))
        elif fid in dopts:
            fmt_by_title[name] = (lambda x, op=dopts[fid], tz=_PRINT_TZ.get(): format_value(x, op, tz))   # T2512
        elif model == 'durationfield' and fid in dur:
            fmt_by_title[name] = (lambda x, df=dur[fid]: format_duration(x, df))
    lookup = make_lookup(ctx.record, id_to_title, fmt_by_title)
    scalar = lambda x: _flatten_cell(x)          # Location JSON -> address, like cellText on screen
    out = dict(w)
    # T2431: `content` is the HTML body slot (_render_text -> _safe_rich), so a
    # record value composed into it is TEXT and gets HTML-escaped here -- a value
    # typed into an ordinary field must not become markup on paper. `title` and
    # `description` are escaped by _render_text itself, so escaping them here too
    # would print `&amp;`.
    esc = {'content': _esc}
    out['config'] = {**cfg, **{k: resolve_tokens(cfg.get(k), lookup, escape=esc.get(k), scalar_text=scalar)
                               for k in keys}}
    return out


def _render_stages(w, ctx):
    """T1531: the stage path on paper -- the whole path, with the record's own step
    marked. The maintainer chose "past, current and future" for the screen and the paper has
    no reason to disagree; printing only the current stage would make the page say
    less than the screen, which is what check_print_parity exists to prevent.

    The transition BUTTONS are deliberately absent: a control is not content, the
    same rule `buttons` follows two branches below. What a reader needs from paper
    is where the record stands, not what they could have clicked."""
    # T2390: ctx is a _RecordCtx, not a dict. This read ctx.get('field_map'), so every
    # record print with a stage path died with AttributeError (HTTP 500) -- found when
    # the demo video pressed the record's PDF button on a booking.
    cfg = widget_config(w) or {}
    fid = _fid_int(str(cfg.get('fieldId') or ''))
    if fid is None or fid not in ctx.fmap:
        return _placeholder('Stages: no field picked')
    name, _model = ctx.fmap[fid]
    if name not in ctx.record:
        return ''                             # T2460 (R2-16): role-stripped -- its OPTIONS are data too
    opts = list(ctx.colors(fid))              # option titles, in the field's own order
    if not opts:
        return _placeholder('Stages: that field has no options')
    raw = ctx.record.get(name)
    cur = _disp(raw.get('value') if isinstance(raw, dict) else raw)
    cells = []
    for i, label in enumerate(opts, 1):
        here = (label or '').strip() == (cur or '').strip()
        # Weight, not colour: the print stylesheet is monochrome-safe on purpose,
        # so "which one is current" must survive a black-and-white printer.
        style = 'font-weight:600;text-decoration:underline' if here else 'color:#666'
        cells.append('<span style="%s">%d. %s</span>' % (style, i, _esc(label)))
    return '<div style="font-size:11px;line-height:1.6">' + ' &rarr; '.join(cells) + '</div>'


@paint_guard      # T2493
def _render_record_widget(w, ctx, page_id=None):
    # T1481: THE ONE deferred import in the print stack, and it is not debt.
    # pdf_widget dispatches a view, and one of its arms (master_detail) renders a
    # record through this module; this arm renders a view through pdf_widget. The
    # cycle is the domain's, not the layout's -- a section holds a view, a view can
    # be a record -- so it is declared here, at the single call that closes it,
    # rather than pretended away by passing renderers down four call levels.
    from .pdf_widget import _render_view, _INSTRUMENT_VIEW_KINDS   # T1420: the page path's own list, not a second opinion
    # T1481: and a SECOND one, measured rather than assumed. pdf_instruments looks
    # like a leaf from here, so a module-scope import of it reads as safe -- it is
    # not: pdf_instruments imports pdf_form (T1400) and pdf_form imports THIS
    # module for the record context. A real `import backend.pdf_render` is what
    # said so; an import graph two files deep is not visible from either end.
    from .pdf_instruments import render_instrument
    wtype = (w.get('type') or '').lower()
    if wtype == 'field':
        return _render_record_field(w, ctx)
    if wtype == 'linked':
        # The linked grid IS a TableGrid / ListView / Kanban… (ViewRouter, widgetId =
        # recordWidgetId), so its print state is already in the registry: re-fetch
        # server-side with every row, scoped to the host record's links, and paint it
        # in whatever view the user picked (S6).
        # T301: the lookup is STRICT by the layout widget id -- and must stay so.
        # T298 briefly added a config.fieldId fallback; a fieldId is NOT unique per
        # widget (layout 859 shows the same link field in three sections as
        # calendar / table / table), so the fallback matched ONE state for all of
        # them and printed the calendar into every sibling section. A view whose
        # state is genuinely absent prints the honest placeholder instead of a
        # sibling's data.
        # T306 (decyzja the maintainer 2026-07-30): a missing snapshot no longer means a
        # missing printout -- collapsed / never-mounted sections print EXPANDED
        # from the widget's OWN envelope (the per-section PDF exists for printing
        # one section alone). The snapshot, when present, still wins: it carries
        # the user's LIVE filters / sort / cursor, which the config cannot know.
        st, refused = bind_state(w, ctx.states.get(str(widget_id_of(w) or '')) or {})   # T2493 (R2-65)
        if refused:
            return refused
        st = st or _synth_linked_state(w, ctx)
        if not st:
            return _placeholder('Not printed — this linked view was not open')
        # T1420: scheduler and matrix are view types painted from the INSTRUMENT
        # registry (T1373 S2/S3) -- known to the page path, not to this one, so
        # their state fell through to _render_view, was read as a table with no
        # `columns`, and printed "No visible columns": a sentence about the wrong
        # thing (the view has lanes and blocks, not columns). KL-700's family.
        tok = _HOST_RECORD.set(ctx.table_id)      # T2493: the export gate finds a card widget by its card
        try:
            if st.get('kind') in _INSTRUMENT_VIEW_KINDS:
                return _ctx_line(st) + render_instrument(w, st.get('kind'), st, ctx.current, page_id)
            return _ctx_line(st) + _render_view(w, st, ctx.current, page_id)   # T743
        finally:
            _HOST_RECORD.reset(tok)
    if wtype == 'tabs':
        return _render_record_tabs(w, ctx)
    if wtype == 'text':
        return _render_text(_compose_text_widget(w, ctx))
    if wtype == 'history':
        return _placeholder('History is not printed')
    if wtype == 'stat':
        # T1342: the same renderer the PAGE uses, fed the same print state. A stat
        # tile in a record layout is a NUMBER people print (leave left, hours owed);
        # it printed as nothing here only because this dispatch never grew the arm
        # its page twin has had all along. No state (never mounted, or a section
        # printed while collapsed) is not a reason to drop it: the tile answers from
        # its own setup.
        return _render_record_stat(w, ctx, page_id)
    if wtype == 'signature':
        return _render_signature(w, ctx)             # T1440
    if wtype == 'stages':
        return _render_stages(w, ctx)                # T1531
    if wtype == 'buttons':
        return ''                                    # a control, never content
    # T1342: anything else says so, instead of leaving a hole. Printing NOTHING is
    # indistinguishable from "this widget has no data", and the setup panel offers
    # these types an "Include in PDF export" toggle that silently did nothing --
    # a placeholder makes the gap visible to the person holding the paper.
    # `buttons` above is the deliberate exception: a control is not content, so its
    # absence is correct and needs no explanation.
    return _unsupported_placeholder(w, wtype)

def _record_widget_box(w, ctx, page_id=None):
    x = int(w.get('x') or 0)
    span = max(1, min(GRID_COLS, int(w.get('w') or GRID_COLS)))
    x = max(0, min(GRID_COLS - span, x))
    inner = _render_record_widget(w, ctx, page_id)
    if not inner:
        return ''
    # T308: a VIEW inside a tinted section sits on its own white surface, exactly
    # like on screen (the section tint shows around it, not under the grid). Field
    # and stat widgets keep inheriting the tint -- that IS how the modal renders
    # them, so only view-bearing widgets get the card.
    surf = ' wg-surf' if str(w.get('type') or '') in ('linked', 'view', 'table', 'grid') else ''
    return '<div class="wg%s" style="grid-column:%d / span %d;">%s</div>' % (surf, x + 1, span, inner)

def _record_heading_px(header):
    """T741: the printed section heading follows the size chosen in the layout
    (S/M/L/XL in the inspector). Paper used a single 13px for everything, so a
    section styled XL on screen came out looking smaller than its own body text.
    Tolerant of every spelling the config has carried."""
    key = str(header.get('headingSize') or 'sm').strip().lower()
    return {'xs': 11, 's': 12, 'sm': 13, 'm': 16, 'md': 16,
            'l': 20, 'lg': 20, 'xl': 26}.get(key, 13)

def _render_record_section(sec, ctx, page_id=None, skip_title=False):
    header = sec.get('header') or {}
    if header.get('print') is False:                  # S4 flag, same one the browser print obeys
        return ''
    parts = []
    title = (header.get('title') or '').strip()
    # NOTE the deliberate difference from pages: a record section's `header.visible`
    # defaults to FALSE (recordlayout_schema) -- the modal shows the title in the jump
    # bar / designer rather than as a heading above the fields, so almost every real
    # layout has visible=false while still carrying a meaningful title ("Details",
    # "Included", "Options"). Gating the printed heading on `visible` therefore erased
    # EVERY section title from the paper (measured: 0/5 on table 865). Paper has no
    # jump bar, so the heading is the document's only structure -- print it whenever a
    # title exists. `header.print=false` remains the way to drop a section entirely.
    # T741: skip_title when the DOCUMENT is this one section and already carries the
    # same name as its <h1> -- printing it twice, once as the document title and once
    # as the section heading, is pure noise.
    if title and not skip_title:
        parts.append('<h2 class="sec-t" style="font-size:%dpx">%s</h2>'
                     % (_record_heading_px(header), _esc(title)))

    # T1334: two independent gates, and both are the widget's own answer --
    # `print` is the designer's choice about the DOCUMENT, visibleWhen is the
    # record's answer about THIS row. A widget needs to pass both.
    widgets = [w for w in (sec.get('widgets') or [])
               if widget_prints(w) and _widget_visible(w, ctx, page_id)]
    widgets.sort(key=lambda w: (int(w.get('y') or 0), int(w.get('x') or 0)))
    boxes = [b for b in (_record_widget_box(w, ctx, page_id) for w in widgets) if b]
    if not boxes:
        return ''
    parts.append('<div class="grid24">' + ''.join(boxes) + '</div>')

    tint = _BG_TINTS.get(header.get('bgColor') or 'none')
    cls = 'sec' + (' framed' if (header.get('frameStyle') or 'none') in ('border', 'card') else '')
    return '<section class="%s" style="%s">%s</section>' % (
        cls, ('background:%s;' % tint) if tint else '', ''.join(parts))

def build_record_documents(layout, table_id, row_id, record, current,
                           states=None, section_id=None, title=None, colors=False,
                           include_header=None, crumb=None, locale=None, tz=None, view_id=None):
    """-> (index_html, header_html, footer_html, doc_title, landscape).

    `record` is the row ALREADY fetched by the caller through get_table_data (so the
    role strip, field resolution and tenant guard all happened in the one place that
    owns them). Everything else mirrors build_documents: sections stack, widgets sit
    on the same 24-column grid, one section can be printed alone."""
    _REFLECT_COLORS.set(bool(colors))   # T45 S7
    _STAT_STYLES.set({})
    _PRINT_LOCALE.set(locale or _DEFAULT_LOCALE)        # T1111
    _PRINT_TZ.set(doc_tz(tz, states))                   # T2396: the header clock, as on a page print
    _reset_doc_images(current)           # T731/T799: image cache + thumb budget per DOCUMENT
    trust_row_files(record)              # T2493: the caller read this row through get_table_data
    states = states if isinstance(states, dict) else {}
    tid = int(table_id)
    ctx = _RecordCtx(tid, row_id, record, _field_map(tid), states, current)

    secs = record_sections(layout, _pdf_roles(current), ctx, view_id=None if section_id else view_id)
    if section_id:
        secs = [s for s in secs if str(s.get('id')) == str(section_id)]
        if not secs:
            raise PrintError('Section not found in this record layout')

    # The modal's header canvas (headerGrid/headerWidgets) is where the designer puts
    # the record's identity (title field, status). Print it as an unframed lead block.
    # T315: `include_header` decides -- None keeps the original default (lead on a
    # whole-record print, dropped when ONE section was requested, where it would be
    # noise), True/False let the caller override it either way. Wanting the header on
    # a single-section printout is a legitimate choice, so it is no longer hardcoded.
    want_lead = (not section_id) if include_header is None else bool(include_header)
    lead = _record_header_html(layout, ctx) if want_lead else ''

    # T741: printing exactly ONE section whose name already became the document
    # title -> drop the duplicated heading (the maintainer's export showed it twice).
    _solo = bool(section_id) and len(secs) == 1
    _dup = _solo and ((secs[0].get('header') or {}).get('title') or '').strip().casefold() \
        == (title or '').strip().casefold() and bool((title or '').strip())
    body_parts = [p for p in (_render_record_section(s, ctx, None, skip_title=_dup) for s in secs) if p]

    doc_title = (title or '').strip() or _record_title(record, ctx.fmap, tid)
    widest = max([len(st['columns']) for st in states.values()
                  if isinstance(st, dict) and isinstance(st.get('columns'), list)] or [0])
    landscape = widest > 6

    index_html = ('<!DOCTYPE html><html><head><meta charset="utf-8"><style>' + _CSS
                  + (_MONO_CSS if not _REFLECT_COLORS.get() else '')
                  + '</style></head><body' + ('' if _REFLECT_COLORS.get() else ' class="mono"') + '>'
                  # T741: no <h1> on a RECORD printout. The record's name already
                  # appears in the running header on every page, and the header block
                  # right below usually carries the very same title field -- printing
                  # it a third time as a heading was pure repetition (the maintainer, 2026-07-31).
                  # doc_title still drives that running header, the file name and the
                  # PDF Title metadata. Pages keep their <h1>: there the title is the
                  # view's label, not a repeat of anything below it.
                  + lead
                  + (''.join(body_parts) or _nothing_to_print(secs))   # T2171
                  + doc_notes_html()   # T2493
                  + '</body></html>')
    # T745/T748: the running header names the FULL PATH the sheet came from. The
    # client sends the LOCATION ("Prv / Panel Pracownika / View 1"); the last two
    # segments are appended here, because only the server knows the record's title
    # field and the printed section's heading:
    #   Prv / Panel Pracownika / View 1 / Nowak Piotr / Rejestr czasu pracy
    # This is also what keeps the record's NAME on paper at all: T741 dropped the
    # <h1> precisely because the running header carried the name, and T745 then
    # overwrote that header with a crumb that did not contain it.
    _sec_title = ((secs[0].get('header') or {}).get('title') or '').strip() if _solo else ''
    if _sec_title.casefold() == doc_title.strip().casefold():
        _sec_title = ''                      # section named like the record -> say it once
    head_txt = ' / '.join([p for p in [(crumb or '').strip(), doc_title, _sec_title] if p]) or doc_title
    header_html = _chrome_html('header', _esc(head_txt), '<span class="date"></span>')
    footer_html = _chrome_html('footer', '',   # T763: no internal row id on the sheet
                               'Page <span class="pageNumber"></span> / <span class="totalPages"></span>')
    return index_html, header_html, footer_html, doc_title, landscape

def _record_title(record, fmap, table_id):
    """Document title = the record's primary-field value (what the user calls this
    record), falling back to '#<rowId>'. Primary is read from the schema, not guessed
    from position."""
    from .pg import pg_connect
    from .schema_lookup import primary_field   # T1347
    try:
        conn = pg_connect()
        try:
            _pid, pname = primary_field(conn.cursor(), int(table_id))
        finally:
            conn.close()
        if pname and pname in (record or {}):
            v = _disp(_flatten_cell(record.get(pname)))
            if v:
                return v
    except Exception:
        pass
    rid = (record or {}).get('Id')
    return ('#' + str(rid)) if rid is not None else 'Record'