# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/pdf_labels.py -- T1530 S2: the label sheet.
#
# WHY THIS IS A MODE AND NOT A FOURTH PRINT INSTRUMENT (the maintainer, 2026-09-12):
# a sheet of labels is the SAME rows as the view, laid out differently. Entering
# through `_render_view` after `_view_rows()` means the scope the reader chose --
# selected rows / the whole view / the active filter -- plus sorting and colour
# rules are already resolved, by the code that resolves them for every other
# printed view. A separate instrument would have had to repeat `_view_rows`, and
# would have added a fourth surface to the print-parity matrix for a layout, not
# for a kind of content.
#
# The codes come from `code_render` -- the SAME renderer the screen column uses.
# One implementation of the symbol, so paper and screen match by construction
# rather than by a test nobody wrote (assumption Z2, router_codes).
#
# T1530: the SYMBOLOGY travels with the sheet. This module used to call
# `qr_batch` unconditionally, so a column drawn as Code 128 on screen printed as
# QR on paper -- the two disagreeing quietly, which is precisely the failure the
# single-renderer decision was taken to prevent. An unknown value falls back to
# 'qr' rather than raising: a sheet is printed by someone standing at a printer.
from .code_render import SYMBOLOGIES, code_batch

# Mirrors router_codes.MAX_ITEMS, and for the same reason -- but the consequence
# here is sharper. A REQUEST that quietly stops at 500 costs a retry; a SHEET that
# quietly stops prints a box of labels with a gap, and the gap is discovered weeks
# later by the parts that turn up unlabelled. So over the cap this refuses and
# says the number, and prints NOTHING: a partial sheet is the one output that must
# not exist.
MAX_LABELS = 500

# Paper, not pixels: a label is a physical rectangle and the reader buys sheets
# by the millimetre. Defaults match the commonest A4 sheet (3 x 8 of 70 x 37 mm).
DEFAULTS = {'cols': 3, 'wMm': 70, 'hMm': 37, 'gapMm': 2, 'marginMm': 8, 'showText': True}


def _esc(v):
    return (str('' if v is None else v)
            .replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;'))


def _num(cfg, key, lo, hi):
    """A dimension the caller may have sent as a string, or not at all."""
    try:
        v = float(cfg.get(key, DEFAULTS[key]))
    except (TypeError, ValueError):
        v = DEFAULTS[key]
    if v != v:                      # NaN passes float() and every comparison (T2493)
        v = DEFAULTS[key]
    # Clamped rather than rejected: a nonsensical width is a slider dragged too
    # far, not an attack, and a sheet that refuses to print because a margin says
    # 900 helps nobody. The clamp is what the paper can actually hold.
    return max(lo, min(hi, v))


def label_geometry(cfg=None):
    """The sheet's shape, separated from the drawing so it can be asserted."""
    cfg = cfg or {}
    cols = int(_num(cfg, 'cols', 1, 12))
    return {
        'cols': cols,
        'wMm': _num(cfg, 'wMm', 10, 210),
        'hMm': _num(cfg, 'hMm', 10, 297),
        'gapMm': _num(cfg, 'gapMm', 0, 30),
        'marginMm': _num(cfg, 'marginMm', 0, 40),
        'showText': cfg.get('showText', DEFAULTS['showText']) is not False,
    }


def _fid_num(f):
    """'field_9161' / '9161' / 9161 -> '9161'. The designer stores the prefixed
    form (getBrFields), the table's print state may carry either."""
    s = str('' if f is None else f).strip()
    return s[6:] if s.startswith('field_') else s


def label_state(state, cfg):
    """T2055: the print state the label path fetches with. The code column the
    designer PRESET need not be a visible column, and `_view_rows` only fetches
    `state.fieldIds` -- so a preset outside them would print '(empty)' on every
    label. Append it (in the state's own spelling of ids) when it is missing;
    never mutate the caller's state."""
    fid = (cfg or {}).get('codeFieldId')
    ids = list((state or {}).get('fieldIds') or [])
    if not fid:
        return state
    want = _fid_num(fid)
    if any(_fid_num(f) == want for f in ids):
        return state
    sample = next(iter(ids), None)
    spelled = ('field_' + want) if (isinstance(sample, str) and sample.startswith('field_')) else (
        int(want) if isinstance(sample, int) and want.isdigit() else want)
    return {**state, 'fieldIds': ids + [spelled]}


def label_texts(rows, field_id):
    """What each printed row encodes. Rows without a value are KEPT with an empty
    text: dropping them would shift every later label into the wrong box on the
    sheet, and a sheet whose positions have moved is worse than one with a blank
    in it -- the reader peels by position.

    T2055: `_view_rows` hands rows over as {'val': {fieldId: text}} -- this read
    'cells', a key those rows never carry, so every reachable label came out
    '(empty)'. The test built its fake rows with 'cells' too and agreed with the
    bug. The field is matched by NUMBER: the designer stores 'field_N', the
    state's fieldIds may be spelled either way."""
    want = _fid_num(field_id)
    out = []
    for r in rows or []:
        if r.get('kind') != 'data':
            continue
        vals = r.get('val') or {}
        v = vals.get(field_id)
        if v is None:
            v = next((x for k, x in vals.items() if _fid_num(k) == want), None)
        out.append('' if v is None else str(v))
    return out


def label_kind(cfg=None):
    """Which symbology this sheet asks for. Unknown or absent means 'qr' -- the
    answer every caller written before 1-D codes existed already relies on."""
    k = (cfg or {}).get('kind')
    return k if k in SYMBOLOGIES else 'qr'


def render_labels(rows, cfg=None, qr=None):
    """rows -> one HTML sheet. `qr` is injectable so the layout can be tested
    without drawing a single square."""
    cfg = cfg or {}
    draw = qr if qr is not None else (lambda items: code_batch(items, label_kind(cfg)))
    geo = label_geometry(cfg)
    field_id = cfg.get('codeFieldId')
    if not field_id:
        return '<div class="ph">No field chosen to encode — pick one in the print setup</div>'

    texts = label_texts(rows, field_id)
    if not texts:
        return '<div class="ph">No records</div>'
    if len(texts) > MAX_LABELS:
        return ('<div class="ph">%d labels is over the %d-label sheet limit. '
                'Narrow the filter or print a selection — a sheet is not '
                'truncated silently.</div>' % (len(texts), MAX_LABELS))

    # One call for the whole sheet, deduplicated: repeated part numbers are the
    # normal case in a warehouse, and the renderer is the expensive half.
    uniq = []
    seen = set()
    for t in texts:
        if t and t not in seen:
            seen.add(t)
            uniq.append(t)
    drawn = {}
    for entry in draw([{'id': t, 'text': t} for t in uniq]):
        if entry.get('uri'):
            drawn[entry['id']] = entry['uri']

    cells = []
    for t in texts:
        uri = drawn.get(t)
        # Three distinguishable states on paper, for the same reason the screen
        # cell has three: an empty field, a value that could not be encoded, and
        # a drawn code mean different things to whoever is holding the sheet.
        if not t:
            img = '<div class="lb-x">(empty)</div>'
        elif not uri:
            img = '<div class="lb-x">(cannot encode)</div>'
        else:
            img = '<img class="lb-q" src="%s" alt="%s"/>' % (_esc(uri), _esc(t))
        cap = ('<div class="lb-t">%s</div>' % _esc(t)) if (geo['showText'] and t) else ''
        cells.append('<div class="lb">%s%s</div>' % (img, cap))

    style = ('--lb-cols:%d;--lb-w:%gmm;--lb-h:%gmm;--lb-gap:%gmm;--lb-margin:%gmm'
             % (geo['cols'], geo['wMm'], geo['hMm'], geo['gapMm'], geo['marginMm']))
    return '<div class="lb-sheet" style="%s">%s</div>' % (style, ''.join(cells))
