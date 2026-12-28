# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2513 -- fit a workbook's sheets to one page wide before it becomes a PDF.

One function for the preview (router_thumbnail, which ai_file_read uses too) and the
hourly warm-up (thumbnail_prewarm). A leaf with no package import: the warm-up runs as a
bare script and never boots the app stack (T801).

T2672: openpyxl runs in a child process (scripts/xlsx_fit_child.py) with a memory limit
and a timeout, like the DXF renderer. Past any limit the preview keeps the workbook's own
page width, which is all that fitting ever changes.
"""
import io
import os
import subprocess
import sys
import zipfile

# Unpacked size of the workbook above which fitting is skipped. Measured 2026-12-28 on
# ordinary sheets (16 columns of text, numbers and dates): 6000 rows = 4 MB and 3 s, so
# this is about 17000 rows.
XLSX_FIT_MAX_BYTES = 12 * 1024 * 1024
# The same sheets take about 13 times their XML, plus 130 MB for Python and openpyxl.
XLSX_FIT_MEMORY_MB = 768
XLSX_FIT_TIMEOUT = 20
_CHILD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "scripts", "xlsx_fit_child.py")
_KEEP_ORIGINAL = (3, 4)          # xlsx_fit_child.EXIT_CHARTS, EXIT_MEMORY


def fit_spreadsheet_width(data: bytes, on_fallback) -> bytes:
    """If `data` is an xlsx/xlsm workbook, set every sheet to fit-to-one-page-wide so
    the PDF preview doesn't spill columns onto extra pages (LibreOffice honours the
    xlsx fit-to-page flags on export). Returns re-serialised bytes, or the ORIGINAL
    bytes unchanged when it isn't a workbook, contains charts, is past a limit, or
    anything else goes wrong. Never raises; `on_fallback(exc)` is called when something
    did go wrong, so the fallback is counted. A limit is an answer, not a fault."""
    # T1967: every office file comes through here, and a .docx/.pptx is a valid OOXML
    # zip without a workbook part. "Not a workbook" is this function's documented no-op,
    # not a fallback, so it returns before openpyxl and is not counted.
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            if "xl/workbook.xml" not in zf.namelist():
                return data
            if sum(i.file_size for i in zf.infolist()) > XLSX_FIT_MAX_BYTES:
                return data
    except zipfile.BadZipFile:
        return data                          # .doc/.xls/.rtf/... -- not OOXML at all
    try:
        proc = subprocess.run(
            [sys.executable, _CHILD, str(XLSX_FIT_MEMORY_MB)],
            input=data, capture_output=True, timeout=XLSX_FIT_TIMEOUT,
            # numpy, when installed, reserves address space for every core otherwise
            env=dict(os.environ, OPENBLAS_NUM_THREADS="1"),
        )
        if proc.returncode == 0 and proc.stdout.startswith(b"PK"):
            return proc.stdout
        if proc.returncode in _KEEP_ORIGINAL:
            return data
        raise RuntimeError("fit-to-width: exit %s: %s" % (
            proc.returncode, proc.stderr.decode(errors="replace").strip()[-160:]))
    except subprocess.TimeoutExpired:
        return data
    except Exception as e:
        # T1300: openpyxl refuses odd workbooks in too many shapes to name. The original
        # bytes still render, only wider than the page.
        on_fallback(e)
        return data
