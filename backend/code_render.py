# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/code_render.py -- machine-readable codes as markup. T1530.
#
# The Scanner (T1303) reads codes; nothing produced them, so half of the
# warehouse loop (assign -> print -> stick -> scan) lived in Excel. This is the
# producing half, and it is a LEAF: pure functions over text, no app state, no
# database. That is deliberate -- two callers need it (the record/table display
# and the label sheet PDF) and a shared leaf is the only shape that cannot drift
# between them. The same reasoning as pdf_svg.py, which takes numbers and returns
# markup for exactly that reason.
#
# WHY QR AND NOT Code128/EAN, for now: `segno` is already installed and already
# used (router_twofa.py:68 draws the 2FA enrolment code with it), so QR costs
# ZERO new dependencies. Nothing in this repo can draw a 1-D barcode -- neither
# Python (`import barcode` -> ModuleNotFoundError) nor the frontend (no jsbarcode,
# no bwip in package.json). The Scanner reads both symbologies, so the loop
# closes on QR alone; a 1-D symbology is a separate ticket and a new dependency,
# not a footnote here.
#
# WHY IT RAISES INSTEAD OF RETURNING A PLACEHOLDER: a label that prints blank is
# indistinguishable from a label whose code did not fit, and both get stuck onto
# a physical object where the error surfaces months later at the scanner. Every
# failure below is loud and named.
import base64
import io
import re

import barcode as pybarcode
from barcode.writer import SVGWriter
import segno
from segno import DataOverflowError

# Error correction. 'm' recovers ~15% of a damaged symbol and is what the 2FA
# path already uses; a warehouse label is the case the higher levels exist for
# (dust, tape, a torn corner), which is why 'q' (~25%) is the default HERE and
# the caller may raise it to 'h' (~30%) for labels that live on rough surfaces.
# Higher correction costs capacity, hence the shrinking limits below.
ERROR_LEVELS = ('l', 'm', 'q', 'h')
DEFAULT_ERROR = 'q'

# A guard BEFORE segno, so an oversized payload is refused by us with a message
# naming the limit, rather than surfacing as a library exception the caller has
# to interpret. The number is deliberately below the theoretical maximum of a
# version-40 symbol: a code that only fits at version 40 is ~177 modules across
# and unreadable from a label at any realistic sticker size, so accepting it
# would trade a clear error for a code that scans nowhere.
MAX_TEXT = 512

# Rendering. `scale` is pixels per module in the SVG viewport; `border` is the
# quiet zone in modules. The QR specification requires a quiet zone of FOUR
# modules and scanners genuinely fail without it, so `border` is floored at 4
# rather than trusted from the caller -- a caller trimming the margin to fit more
# labels per sheet would produce a sheet that looks denser and scans worse.
MIN_BORDER = 4
DEFAULT_SCALE = 4


class CodeError(ValueError):
    """Refused input. The message is meant to reach the user unchanged."""


def _check(text, error, border, scale):
    if not isinstance(text, str):
        raise CodeError('code content must be text, got %s' % type(text).__name__)
    # A code for an empty cell is not an edge case to paper over: it means the
    # source field or formula produced nothing, and a blank sticker on a part is
    # worse than no sticker, because it looks like the part was labelled.
    if not text.strip():
        raise CodeError('nothing to encode -- the code source is empty')
    if len(text) > MAX_TEXT:
        raise CodeError('code content is %d characters; the limit is %d '
                        '(longer codes stop scanning at label size)'
                        % (len(text), MAX_TEXT))
    if error not in ERROR_LEVELS:
        raise CodeError('unknown error-correction level %r (expected one of %s)'
                        % (error, ', '.join(ERROR_LEVELS)))
    if not isinstance(scale, int) or scale < 1:
        raise CodeError('scale must be a positive whole number, got %r' % (scale,))
    if not isinstance(border, int) or border < 0:
        raise CodeError('border must be a whole number of modules, got %r' % (border,))


def qr_data_uri(text, error=DEFAULT_ERROR, scale=DEFAULT_SCALE, border=MIN_BORDER):
    """One QR symbol as an SVG `data:` URI, ready for an <img src>.

    A data URI (rather than inline <svg>) because the two callers embed it in
    different documents -- a React tree and a Gotenberg HTML page -- and an <img>
    behaves identically in both, while inline SVG inherits surrounding CSS and
    can have its ids collide with the host document's.
    """
    _check(text, error, border, scale)
    try:
        return segno.make(text, error=error).svg_data_uri(
            scale=scale, border=max(border, MIN_BORDER))
    except DataOverflowError as exc:
        # Reachable below MAX_TEXT: capacity depends on the CHARACTER SET, not
        # just the length (byte mode holds far less than numeric mode), so the
        # length guard above cannot be exact. Name the real cause.
        raise CodeError('this content does not fit in a QR symbol at error '
                        'level %r -- shorten it or lower the correction level'
                        % error) from exc


def qr_batch(items, error=DEFAULT_ERROR, scale=DEFAULT_SCALE, border=MIN_BORDER):
    """Many codes in one call, for a table column: [{'id':.., 'text':..}] in,
    [{'id':.., 'uri':..}] or [{'id':.., 'error':..}] out.

    Per-item failure does NOT abort the batch, and this is the one place a
    failure is not raised: a table with two hundred rows, one of which has an
    empty code field, must still render the other hundred and ninety-nine. The
    failed row carries its own message so the cell can say WHY it is blank
    instead of merely being blank -- which is the distinction this whole module
    exists to preserve.
    """
    out = []
    for it in items:
        rid = it.get('id')
        try:
            out.append({'id': rid, 'uri': qr_data_uri(it.get('text'), error, scale, border)})
        except CodeError as exc:
            out.append({'id': rid, 'error': str(exc)})
    return out

# ── 1-D symbologies (T1530, the maintainer 2026-09-12) ───────────────────────────────
# WHY HERE AND NOT IN THE BROWSER: the same reason QR is here. Two callers need
# identical output -- the table cell and the label sheet -- and drawing in the
# browser would mean TWO implementations of one symbol, with paper and screen
# agreeing only by a test nobody wrote. The maintainer was offered the browser variant
# explicitly and rejected it.
#
# `python-barcode` draws these; `segno` cannot. That dependency is why this was
# a separate decision rather than a footnote, and it went to the maintainer because both
# services share one interpreter (T1335) -- the same one the 2FA enrolment path
# draws its code in.
SYMBOLOGIES = ('qr', 'code128', 'ean13')

_EAN13_DIGITS = re.compile(r'^\d{12,13}$')


def _ean13_payload(text):
    """EAN-13 takes 12 digits and computes the 13th, or 13 whose last one AGREES.

    Both halves are refusals on purpose. A wrong check digit is the one error a
    barcode cannot report: the scanner simply reads a different number, and the
    part is now labelled as a different product. Letting the library silently
    recompute it would turn a typo into a plausible wrong answer.
    """
    if not _EAN13_DIGITS.match(text):
        raise CodeError('EAN-13 takes 12 or 13 digits and nothing else, got %r' % text[:24])
    body = text[:12]
    checked = pybarcode.get('ean13', body).get_fullcode()
    if len(text) == 13 and text != checked:
        raise CodeError('EAN-13 check digit does not match: %s expects %s, not %s'
                        % (body, checked[-1], text[-1]))
    return body


def _svg_data_uri(writer_out):
    return 'data:image/svg+xml;base64,' + base64.b64encode(writer_out).decode('ascii')


def linear_data_uri(text, kind, scale=DEFAULT_SCALE, border=MIN_BORDER):
    """One 1-D symbol as an SVG data URI. Same envelope as `qr_data_uri`."""
    if kind not in ('code128', 'ean13'):
        raise CodeError('unknown symbology %r -- known: %s' % (kind, ', '.join(SYMBOLOGIES)))
    if not isinstance(text, str):
        raise CodeError('code content must be text, got %s' % type(text).__name__)
    if not text.strip():
        raise CodeError('nothing to encode -- the source field or formula produced no value')
    if len(text) > MAX_TEXT:
        raise CodeError('code content is %d characters, over the %d limit' % (len(text), MAX_TEXT))

    payload = _ean13_payload(text) if kind == 'ean13' else text
    buf = io.BytesIO()
    try:
        pybarcode.get(kind, payload, writer=SVGWriter()).write(
            buf, options={'module_height': 12.0, 'quiet_zone': max(float(border), 1.0),
                          'write_text': False})
    except Exception as exc:   # noqa: BLE001 -- narrowed into a named refusal below
        # python-barcode raises several unrelated types for "this content cannot
        # be drawn as this symbology". The caller gets ONE named refusal instead
        # of a library's vocabulary; silently returning nothing is what this
        # module exists to prevent.
        raise CodeError('%s cannot encode %r (%s)' % (kind, text[:24], exc)) from exc
    return _svg_data_uri(buf.getvalue())


def code_data_uri(text, kind='qr', error=DEFAULT_ERROR, scale=DEFAULT_SCALE, border=MIN_BORDER):
    """The one entry point: any known symbology, one envelope, one error type."""
    if kind == 'qr':
        return qr_data_uri(text, error, scale, border)
    return linear_data_uri(text, kind, scale, border)


def code_batch(items, kind='qr', error=DEFAULT_ERROR, scale=DEFAULT_SCALE, border=MIN_BORDER):
    """`qr_batch` for any symbology -- per-item failure still never aborts the run."""
    out = []
    for it in items:
        rid = it.get('id')
        try:
            out.append({'id': rid, 'uri': code_data_uri(it.get('text'), kind, error, scale, border)})
        except CodeError as exc:
            out.append({'id': rid, 'error': str(exc)})
    return out
