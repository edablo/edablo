# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2513 -- fit a workbook's sheets to one page wide before it becomes a PDF.

One function for the preview (router_thumbnail) and the hourly warm-up
(thumbnail_prewarm), which had a copy of its own without the size cap. A leaf with no
package import: the warm-up runs as a bare script and never boots the app stack (T801).
"""
import io
import zipfile

# T2406: uncompressed size of the workbook parts above which width fitting is skipped.
XLSX_FIT_MAX_BYTES = 150 * 1024 * 1024


def fit_spreadsheet_width(data: bytes, on_fallback) -> bytes:
    """If `data` is an xlsx/xlsm workbook, set every sheet to fit-to-one-page-wide so
    the PDF preview doesn't spill columns onto extra pages (LibreOffice honours the
    xlsx fit-to-page flags on export). Returns re-serialised bytes, or the ORIGINAL
    bytes unchanged when it isn't a workbook, contains charts (openpyxl would drop
    them on save), or anything else goes wrong. Never raises; `on_fallback(exc)` is
    called when something did go wrong, so the fallback is counted."""
    # T1967: every office file comes through here, and a .docx/.pptx is a valid OOXML
    # zip without a workbook part -- openpyxl then raises "File contains no valid
    # workbook part", which was reported to GlitchTip on every Word or PowerPoint
    # preview. "Not a workbook" is this function's documented no-op, not a fallback,
    # so it returns before openpyxl and is not counted.
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            if "xl/workbook.xml" not in zf.namelist():
                return data
            # T2406: openpyxl builds the whole workbook in memory, and a few MB of zip
            # can unpack to gigabytes. Past this size the preview keeps its own page
            # width (the original bytes), which is all fitting ever changed.
            if sum(i.file_size for i in zf.infolist()) > XLSX_FIT_MAX_BYTES:
                return data
    except zipfile.BadZipFile:
        return data                          # .doc/.xls/.rtf/... -- not OOXML at all
    try:
        import openpyxl
        from openpyxl.worksheet.properties import PageSetupProperties
        wb = openpyxl.load_workbook(io.BytesIO(data))
        if any(getattr(ws, "_charts", None) for ws in wb.worksheets):
            return data                      # keep charts intact; skip re-scaling
        for ws in wb.worksheets:
            ws.page_setup.paperSize = 9      # A4
            ws.page_setup.fitToWidth = 1     # all columns onto one page wide
            ws.page_setup.fitToHeight = 0    # rows may still flow onto more pages
            ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue()
    except Exception as e:
        # T1300: openpyxl refuses odd workbooks in too many shapes to name (KeyError,
        # AttributeError, InvalidFileException...). The original bytes still render,
        # only wider than the page.
        on_fallback(e)
        return data
