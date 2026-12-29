# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/export_xlsx.py -- the XLSX writer of POST /api/export/table (T2411 p.3, moved out of
router_export.py). A write-only workbook: see write_xlsx."""
import datetime as _dt
import io
import re

_ISO_DT = re.compile(r"^\d{4}-\d{2}-\d{2}T")
_ISO_D  = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_GROUP_HEX  = "EEF1F5"          # light gray tint for group-header rows
_TOTAL_HEX  = "F3F4F6"          # light gray for the grand-total row
_HEADER_HEX      = "F3F4F6"     # light gray header background (mirrors the on-screen header)
_HEADER_TEXT_HEX = "111827"     # near-black header text
# Column alignment, mirroring frontend TableGrid.colAlign: numbers + dates right,
# boolean centre, the rest left (rating is deliberately absent: left on screen).
_NUM_RIGHT_MODELS   = frozenset({"numberfield", "countfield", "rollupfield", "durationfield", "autonumberfield"})
_DATE_RIGHT_MODELS  = frozenset({"datefield", "createdonfield", "lastmodifiedfield"})


def _col_align(model):
    """Baserow field model -> 'left' | 'right' | 'center' (matches the grid)."""
    if model == "__rownum__" or model in _NUM_RIGHT_MODELS or model in _DATE_RIGHT_MODELS:
        return "right"
    if model == "booleanfield":
        return "center"
    return "left"


def clean_text(v):
    """T2718: XLSX holds no control characters (openpyxl refuses the whole workbook)."""
    if not isinstance(v, str):
        return v
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    return ILLEGAL_CHARACTERS_RE.sub("", v)


def write_xlsx(headers, export_rows, col_models, sheet_title) -> bytes:
    """T2411 p.3: a WRITE-ONLY workbook -- every row is built, appended and forgotten,
    so what is held in memory is the row matrix the export already owns, not a second
    copy of it as one openpyxl cell object per cell (about half a kilobyte each)."""
    from openpyxl import Workbook
    from openpyxl.cell import WriteOnlyCell
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter

    wb = Workbook(write_only=True)
    ws = wb.create_sheet((re.sub(r"[\[\]\*\?/\\:]", " ", clean_text(sheet_title or "Export"))[:31]).strip() or "Export")
    ncol = len(headers)

    hdr_fill   = PatternFill("solid", fgColor=_HEADER_HEX)
    hdr_font   = Font(bold=True, color=_HEADER_TEXT_HEX)
    grp_fill   = PatternFill("solid", fgColor=_GROUP_HEX)
    tot_fill   = PatternFill("solid", fgColor=_TOTAL_HEX)
    bold       = Font(bold=True)
    top_border = Border(top=Side(style="thin", color="D1D5DB"))
    muted_font, no_fill = Font(color="9CA3AF", italic=True), PatternFill(fill_type=None)
    left_mid = Alignment(horizontal="left", vertical="center")
    _aligns = {}   # one Alignment per (horizontal, indent): styles are shared, never one per cell
    def _align(h, indent=0):
        k = (h, indent)
        if k not in _aligns:
            _aligns[k] = Alignment(horizontal=h, vertical="center", indent=indent)
        return _aligns[k]
    _fills, _fonts = {}, {}
    def _fill(hex_):
        if hex_ not in _fills:
            _fills[hex_] = PatternFill("solid", fgColor=hex_)
        return _fills[hex_]
    def _font(hex_):
        if hex_ not in _fonts:
            _fonts[hex_] = Font(color=hex_)
        return _fonts[hex_]

    # Column widths and the frozen header are sheet properties written BEFORE the rows.
    for ci, h in enumerate(headers, start=1):
        maxlen = len(str(h))
        for er in export_rows[:200]:
            v = er["cells"][ci - 1] if ci - 1 < len(er["cells"]) else ""
            if v not in (None, ""):
                maxlen = max(maxlen, len(str(v)))
        ws.column_dimensions[get_column_letter(ci)].width = min(max(maxlen + 2, 8), 50)
    ws.freeze_panes = "A2"

    hdr_cells = []
    for h in headers:
        c = WriteOnlyCell(ws, value=clean_text(h))
        if isinstance(h, str):
            c.data_type = "s"   # T2411 p.1: a header the designer or user typed is text too
        c.fill = hdr_fill; c.font = hdr_font; c.alignment = left_mid
        hdr_cells.append(c)
    ws.append(hdr_cells)

    r = 2
    for er in export_rows:
        kind = er["kind"]
        cells = er["cells"]
        chips = er.get("chips") or []
        tree = er.get("tree")
        first_col = 2 if (col_models and col_models[0] == "__rownum__") else 1
        row_cells = []
        for ci, val in enumerate(cells, start=1):
            val = clean_text(val)
            cell = WriteOnlyCell(ws)
            model = col_models[ci - 1] if ci - 1 < len(col_models) else ""
            horiz = _col_align(model)
            font = fill = border = None
            if isinstance(val, bool):
                cell.value = "Yes" if val else "No"
            elif isinstance(val, (int, float)):
                cell.value = val
            elif isinstance(val, str) and val and model == "datefield" and _ISO_D.match(val):
                try:
                    cell.value = _dt.date.fromisoformat(val); cell.number_format = "yyyy-mm-dd"
                except Exception:
                    cell.value = val
            elif isinstance(val, str) and val and _ISO_DT.match(val):
                try:
                    cell.value = _dt.datetime.fromisoformat(val.replace("Z", "+00:00")).replace(tzinfo=None)
                    cell.number_format = "yyyy-mm-dd hh:mm"
                except Exception:
                    cell.value = val
            else:
                cell.value = val
            if isinstance(cell.value, str):
                cell.data_type = "s"   # T2411 p.1: a text starting with "=" is TEXT, never a live formula
            ch = chips[ci - 1] if ci - 1 < len(chips) else None
            if kind == "data" and ch and len(ch) == 1:
                _t, _bg, _fg = ch[0]
                fill, font = _fill(_bg.lstrip("#").upper()), _font(_fg.lstrip("#").upper())
            indent = 0
            if tree and ci == first_col:       # T2151: the level as Excel's own indent, in the first data column
                indent = tree["depth"]
                if tree["hasKids"]:
                    font = bold
            if tree and tree.get("path"):       # T2274: a path row, muted as on screen
                font, fill = muted_font, no_fill
            if kind == "group":
                if ci == 1:
                    fill, font, horiz = grp_fill, bold, "left"
            elif kind == "subtotal":
                font, border = bold, top_border
            elif kind == "grandtotal":
                font, fill, border = bold, tot_fill, top_border
            cell.alignment = _align(horiz, indent)
            if font is not None: cell.font = font
            if fill is not None: cell.fill = fill
            if border is not None: cell.border = border
            row_cells.append(cell)
        ws.append(row_cells)
        if kind == "group" and ncol > 1:
            ws.merged_cells.add("A%d:%s%d" % (r, get_column_letter(ncol), r))
        r += 1

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
