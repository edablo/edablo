#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2672 -- previews: fitting a workbook runs apart and within limits, "Office is switched
off" also holds for the real kind of a file, and a failure is remembered for a while.
    python3 backend/scripts/test_preview_limits.py
"""
import io
import os
import re
import subprocess
import sys
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
os.environ["THUMB_CACHE_DIR"] = tempfile.mkdtemp(prefix="previews-")
for k in ("EDABLO_SELF_HOSTED", "COMPOSE_PROFILES", "OFFICE_CONVERT_URL"):
    os.environ.pop(k, None)

from backend.scripts.skip_policy import skip_import   # noqa: E402

try:
    import openpyxl
    from fastapi import HTTPException
    from openpyxl.chart import BarChart, Reference
    from backend import router_thumbnail as RT, thumbnail_prewarm as TP, xlsx_fit as XF
except ImportError as e:
    skip_import("test_preview_limits", e)

FAILS = []


def ok(name, cond, detail=""):
    print(("  ok   " if cond else "  FAIL ") + name + ("" if cond else "  " + repr(detail)[:300]))
    if not cond:
        FAILS.append(name)


def dense(cells):
    """A sheet with this many empty cells."""
    src, out = zipfile.ZipFile(io.BytesIO(workbook(0))), io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name in src.namelist():
            part = src.read(name).decode()
            if name.endswith("sheet1.xml"):
                head, tail = re.split(r"<sheetData ?/>|<sheetData></sheetData>", part)
                part = head + "<sheetData>" + ("<row>" + "<c/>" * 1000 + "</row>") * (cells // 1000) + "</sheetData>" + tail
            z.writestr(name, part)
    return out.getvalue()


def workbook(rows=3, chart=False):
    wb = openpyxl.Workbook()
    for i in range(rows):
        wb.active.append(["Part %d" % i, i, i * 1.5])
    if chart:
        c = BarChart()
        c.add_data(Reference(wb.active, min_col=2, min_row=1, max_row=rows))
        wb.active.add_chart(c, "E2")
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


print("1. fitting")
notes = []
data = workbook()
real_load = openpyxl.load_workbook
openpyxl.load_workbook = lambda *a, **k: notes.append("read in this process") or real_load(*a, **k)
out = XF.fit_spreadsheet_width(data, notes.append)
openpyxl.load_workbook = real_load
ok("the workbook is read in a process of its own", not notes, notes)
ws = openpyxl.load_workbook(io.BytesIO(out)).active
ok("an ordinary workbook is one page wide", ws.sheet_properties.pageSetUpPr.fitToPage and ws.page_setup.fitToWidth == 1
   and not ws.page_setup.fitToHeight)
ok("its cells are the same", [c.value for c in ws[2]] == ["Part 1", 1, 1.5], [c.value for c in ws[2]])
ok("the preview and the warm-up both use it", all(f(data) != data for f in (RT._fit_spreadsheet_width, TP._fit_spreadsheet_width)))
charts = workbook(chart=True)
ok("a workbook with charts stays as it is", XF.fit_spreadsheet_width(charts, notes.append) == charts and not notes, notes)


def with_limit(book=None, **kw):
    old = {k: getattr(XF, k, None) for k in kw}
    for k, v in kw.items():
        setattr(XF, k, v)
    try:
        return XF.fit_spreadsheet_width(book or big, notes.append) == (book or big)
    finally:
        for k, v in old.items():
            setattr(XF, k, v)


big = workbook(4000)
ok("within the limits it is fitted", XF.fit_spreadsheet_width(big, notes.append) != big and not notes, notes)
ok("past the memory limit the original is shown", with_limit(dense(400_000), XLSX_FIT_MEMORY_MB=200), notes)
ok("past the time limit the original is shown", with_limit(XLSX_FIT_TIMEOUT=0.05), notes)
ok("past the size limit the original is shown", with_limit(XLSX_FIT_MAX_BYTES=1000), notes)
ok("a limit is not reported as a fault", not notes, notes)
ok("the size limit is 10 to 15 MB", 10 <= XF.XLSX_FIT_MAX_BYTES / 1048576 <= 15)
b = io.BytesIO()
with zipfile.ZipFile(b, "w") as z:
    z.writestr("xl/workbook.xml", "not a workbook")
ok("a broken workbook: the original, and it is counted",
   XF.fit_spreadsheet_width(b.getvalue(), notes.append) == b.getvalue() and len(notes) == 1, notes)

print("2. Office switched off")
SHA = "a" * 64
fetched, converted = [], []
RT._fetch_media = lambda name, cap: fetched.append(name) or b"PK\x03\x04 a document"
real_convert, RT._render_office = RT._render_office, lambda *a, **k: converted.append(a)
os.environ.update(EDABLO_SELF_HOSTED="1", COMPOSE_PROFILES="")
ok("a document named .pdf has no picture", RT.ensure_thumbnail("named_%s.pdf" % SHA, "application/pdf") is None
   and not converted, converted)
os.environ.update(COMPOSE_PROFILES="office")
RT.ensure_thumbnail("named_%s.pdf" % SHA, "application/pdf")
ok("switched on, it is converted", len(converted) == 1, converted)
RT._render_office = real_convert
os.environ.pop("EDABLO_SELF_HOSTED"), os.environ.pop("COMPOSE_PROFILES")

print("3. a failure is remembered")


def status(fn):
    try:
        fn()
        return 200
    except HTTPException as exc:
        return exc.status_code


tries = []


def pdf_refused(data, dest):
    tries.append(dest)
    raise subprocess.CalledProcessError(1, "pdftoppm", stderr=b"broken")


RT._render_pdf = pdf_refused
RT._fetch_media = lambda name, cap: fetched.append(name) or b"%PDF-1.4"
BAD = "broken_%s.pdf" % SHA
fetched.clear()
got = [status(lambda: RT.ensure_thumbnail(BAD, "application/pdf")) for _ in range(3)]
ok("a broken PDF is drawn once, answered three times", got == [422] * 3 and len(tries) == 1 and len(fetched) == 1, (got, tries))
got = status(lambda: RT.ensure_thumbnail("other_%s.pdf" % SHA, "application/pdf"))
ok("another file has its own try", got == 422 and len(tries) == 2, (got, tries))
if hasattr(RT, "_FAILED"):
    RT._FAILED.clear()
status(lambda: RT.ensure_thumbnail(BAD, "application/pdf"))
ok("after a while it is tried again", len(tries) == 3, tries)

runs = []
real_run = subprocess.run
answers = {"code": 1}


def run(cmd, **kw):
    if cmd[0] != RT._UNOCONVERT:
        return real_run(cmd, **kw)
    runs.append(cmd)
    if answers["code"] == "away":
        raise FileNotFoundError(cmd[0])
    return subprocess.CompletedProcess(cmd, answers["code"], b"%PDF-1.4", b"")


RT.subprocess.run = run
RT._check_thumb_token = lambda *a, **k: None
RT._fetch_media = lambda name, cap: b"\xd0\xcf an old document"
DOC, MIME = "broken_%s.doc" % SHA, "application/msword"


def preview(name):
    return status(lambda: RT.get_office_preview(name, MIME, "", "", {}))


got = [preview(DOC), preview(DOC), status(lambda: RT.ensure_thumbnail(DOC, MIME))]
ok("a refused document is converted once, for the preview and the picture", got == [500] * 3 and len(runs) == 1, (got, runs))
answers["code"] = "away"
got = [preview("later_%s.doc" % SHA)]
answers["code"] = 0
got.append(preview("later_%s.doc" % SHA))
ok("a service that was away for a moment is asked again", got == [503, 200], got)
RT.subprocess.run = real_run

print("FAILED: %d" % len(FAILS) if FAILS else "all ok")
sys.exit(1 if FAILS else 0)
