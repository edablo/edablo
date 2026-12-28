#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2672 -- the work of xlsx_fit.fit_spreadsheet_width, in a process of its own.

stdin = a workbook, stdout = the same workbook with every sheet set to one page wide.
    xlsx_fit_child.py <address space limit in MB>
Exit: 0 = stdout holds the workbook, 3 = it has charts (openpyxl would drop them, so it
stays as it is), 4 = it needs more memory than allowed, 1 = openpyxl refused it.
"""
import io
import resource
import sys

EXIT_CHARTS = 3
EXIT_MEMORY = 4


def fit(data):
    """The re-saved workbook, or None when it has charts."""
    import openpyxl
    from openpyxl.worksheet.properties import PageSetupProperties
    wb = openpyxl.load_workbook(io.BytesIO(data))
    if any(getattr(ws, "_charts", None) for ws in wb.worksheets):
        return None
    for ws in wb.worksheets:
        ws.page_setup.paperSize = 9      # A4
        ws.page_setup.fitToWidth = 1     # all columns onto one page wide
        ws.page_setup.fitToHeight = 0    # rows may still flow onto more pages
        ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def main():
    limit = int(sys.argv[1]) * 1024 * 1024
    resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
    try:
        out = fit(sys.stdin.buffer.read())
    except MemoryError:
        return EXIT_MEMORY
    if out is None:
        return EXIT_CHARTS
    sys.stdout.buffer.write(out)
    sys.stdout.buffer.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
