#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2477: limits of the MCP server (mcp/server.py, mcp/builder.py), in-process.
 1 a spreadsheet / PDF / document that unpacks or iterates without end is cut, a normal one is read,
 2 a decompression-bomb picture is refused, never sent back as raw bytes,
 3 edablo_history_many has ONE request budget per call; a record it could not read back is `unknown`,
 4 a field id that is not a number never reaches a URL,
 5 a token edablo refuses gets 401 before initialize / tools/list (short cache, no request per call),
 6 the start log warns while EDABLO_MCP_ALLOWED_HOSTS is unset.
"""
import asyncio
import contextlib
import importlib.util
import io
import os
import signal
import sys
import time
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
from skip_policy import skip_import  # noqa: E402

for k in ("EDABLO_TOKEN", "EDABLO_TOKEN_FILE", "EDABLO_MCP_ALLOWED_HOSTS", "EDABLO_MCP_SECRET"):
    os.environ.pop(k, None)
os.environ.update(EDABLO_URL="http://127.0.0.1:1", EDABLO_MCP_TRANSPORT="http")
try:
    sys.path.insert(0, os.path.join(ROOT, "mcp"))
    import builder  # noqa: E402
    spec = importlib.util.spec_from_file_location("edablo_mcp_server", os.path.join(ROOT, "mcp", "server.py"))
    srv = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(srv)
except Exception as e:  # noqa: BLE001
    skip_import("test_mcp_t2477", e)

passed = failed = 0
STEP_S = 8


def check(name, ok, detail=""):
    global passed, failed
    passed += bool(ok)
    failed += not ok
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  -- {str(detail)[:300]}"))


def refused(fn, *a):
    """The EbError / SelectRefused text, or None when the call went through."""
    try:
        fn(*a)
    except (srv.EbError, builder.SelectRefused) as e:
        return str(e) or "refused"
    return None


# ---- 1. files
NS = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'


def xlsx(sheet, shared=""):
    """The smallest workbook openpyxl opens, with the given sheet XML."""
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        ct = "http://schemas.openxmlformats.org/package/2006/content-types"
        ss = "application/vnd.openxmlformats-officedocument.spreadsheetml."
        z.writestr("[Content_Types].xml", f'<Types xmlns="{ct}"><Default Extension="rels" ContentType='
                   '"application/vnd.openxmlformats-package.relationships+xml"/><Override PartName="/xl/workbook.xml" '
                   f'ContentType="{ss}sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" '
                   f'ContentType="{ss}worksheet+xml"/></Types>')
        rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
        prel = "http://schemas.openxmlformats.org/package/2006/relationships"
        z.writestr("_rels/.rels", f'<Relationships xmlns="{prel}"><Relationship Id="r1" '
                   f'Type="{rel}/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr("xl/workbook.xml", f'<workbook {NS} xmlns:r="{rel}"><sheets><sheet name="S" sheetId="1" '
                   'r:id="r1"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", f'<Relationships xmlns="{prel}"><Relationship Id="r1" '
                   f'Type="{rel}/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr("xl/worksheets/sheet1.xml", f"<worksheet {NS}><sheetData>{sheet}</sheetData></worksheet>")
        if shared:
            z.writestr("xl/extra.xml", shared)
    return b.getvalue()


class Hung(BaseException):
    """Not an Exception: the code under test catches those."""


def _alarm(*_a):
    raise Hung()


signal.signal(signal.SIGALRM, _alarm)


def timed(fn, *a):
    """(result, seconds). A call that runs over STEP_S is stopped and is a failure of that
    check, not a test that never ends."""
    t = time.time()
    signal.alarm(STEP_S)
    try:
        r = fn(*a)
    except Hung:
        r = f"[stopped after {STEP_S} s]"
    finally:
        signal.alarm(0)
    return r, time.time() - t


def cell(r, v):
    return f'<row r="{r}"><c r="A{r}" t="inlineStr"><is><t>{v}</t></is></c></row>'


try:
    import openpyxl  # noqa: F401
    t = srv._as_text(xlsx(cell(1, "Bolt") + cell(2, "Nut")), "", "a.xlsx")
    check("CONTROL a normal sheet is read whole", t == "## S\nBolt\nNut", t)
    bomb = xlsx(cell(1, "x"), shared=" " * (80 * 1024 * 1024))
    check("the zip bomb is small on the wire", len(bomb) < 200_000, len(bomb))
    t = srv._as_text(bomb, "", "a.xlsx")
    check("a workbook that unpacks over the cap is refused unread", "too large" in t, t)
    many = "".join(cell(i, "x" * 50) for i in range(1, 60_001))
    t, dt = timed(srv._as_text, xlsx(many), "", "a.xlsx")
    check("a long sheet stops at the text cap", srv.TEXT_MAX < len(t) < srv.TEXT_MAX * 2, len(t))
    t, dt = timed(srv._as_text, xlsx(cell(1, "first") + cell(1048576, "last")), "", "a.xlsx")
    check("a sheet of a million empty rows stops, and the answer says so",
          "first" in t and "last" not in t and "only" in t, (t[:200], dt))
except ImportError:
    print("SKIP xlsx (no openpyxl)")


def docx(xml):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", xml)
    return b.getvalue()


t = srv._as_text(docx('<w:p w:a="1"><w:r><w:t>A</w:t><w:tab/><w:t xml:space="preserve"> b</w:t></w:r></w:p><w:p><w:t>C</w:t></w:p>'),
                 "", "a.docx")
check("CONTROL a normal document is read", t == "A b\nC", t)
t, dt = timed(srv._as_text, docx("<w:p>" * 60_000), "", "a.docx")
check("a document of unclosed paragraphs is read in linear time", dt < 1.5, f"{dt:.1f}s")


def pdf(pages, line="Hello page"):
    """A PDF of N one-line pages, written by hand (no PDF library in the test)."""
    objs = ["<</Type/Catalog/Pages 2 0 R>>",
            "<</Type/Pages/Count %d/Kids[%s]>>" % (pages, " ".join(f"{4 + 2 * i} 0 R" for i in range(pages))),
            "<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    for i in range(pages):
        s = f"BT /F1 12 Tf 20 100 Td ({line} {i + 1}) Tj ET"
        objs += [f"<</Type/Page/Parent 2 0 R/MediaBox[0 0 600 200]/Contents {5 + 2 * i} 0 R"
                 "/Resources<</Font<</F1 3 0 R>>>>>>", f"<</Length {len(s)}>>stream\n{s}\nendstream"]
    out, off = "%PDF-1.4\n", []
    for n, o in enumerate(objs, 1):
        off.append(len(out))
        out += f"{n} 0 obj\n{o}\nendobj\n"
    x = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n" + "".join(f"{o:010d} 00000 n \n" for o in off)
    return (out + f"trailer\n<</Size {len(objs) + 1}/Root 1 0 R>>\nstartxref\n{x}\n%%EOF").encode()


t = srv._as_text(pdf(2), "application/pdf", "a.pdf")
if "Hello" in (t or ""):
    check("CONTROL a normal PDF is read", "Hello page 1" in t and "Hello page 2" in t and "only" not in t, t)
    t = srv._as_text(pdf(1200, "Page"), "application/pdf", "a.pdf")
    check("a PDF of many pages stops at the page cap, and the answer says so",
          "Page 1\n" in t and "Page 1200" not in t and "only" in t, t[-200:])
    t = srv._as_text(pdf(300, "word " * 60), "application/pdf", "a.pdf")
    check("a PDF of much text stops at the text cap", srv.TEXT_MAX < len(t) <= srv.TEXT_MAX * 5, len(t))
else:
    print("SKIP pdf (neither pdftotext nor pypdf here):", (t or "")[:80])

t = srv._as_text(b"a" * (srv.MAX_FILE // 4), "text/plain", "a.txt")
check("a long text file is cut before it is decoded", srv.TEXT_MAX < len(t) <= srv.TEXT_MAX * 5, len(t))

# ---- 2. pictures
try:
    from PIL import Image as PI
    b = io.BytesIO()
    PI.new("1", (20000, 20000)).save(b, "PNG")
    check("a decompression-bomb picture is refused, not sent raw",
          "pixels" in (refused(srv._as_image, b.getvalue(), "image/png") or ""))
    check("a large unreadable picture is refused, not sent raw",
          refused(srv._as_image, b"\0" * (8 * 1024 * 1024), "image/heic") is not None)
    check("CONTROL a small picture this server cannot re-encode is still sent",
          refused(srv._as_image, b"<svg/>", "image/svg+xml") is None)
    b = io.BytesIO()
    PI.new("RGB", (40, 30)).save(b, "PNG")
    check("CONTROL a normal picture is shown", refused(srv._as_image, b.getvalue(), "image/png") is None)
except ImportError:
    print("SKIP pictures (no Pillow)")

# ---- 3. history of many records
real_api = srv._api
audits = []


def endless(method, path, params=None, **kw):
    """A fake edablo whose records have an endless history newer than any moment."""
    if path == "/api/audit/record":
        audits.append(params["row_id"])
        more = params["row_id"] != 1
        return {"entries": [{"ts": "2026-12-01T10:00:00Z", "action": "update",
                             "changes": {"Name": {"old": "before", "new": "after"}}}] * (200 if more else 1),
                "has_more": more}
    return {"id": 1, "Name": "now"}


srv._api = endless
srv._table, srv._field = (lambda t: (7, "Orders")), (lambda t, f: {"id": "field_1", "title": "Name"})
r = srv.edablo_history_many("7", list(range(1, 201)), ["Name"], "2020-01-01 00:00")
check("200 records with endless history: one budget, not 4000 requests", len(audits) <= 400, len(audits))
check("every record is asked at least once", set(audits) == set(range(1, 201)))
src = {x["id"]: x["source"]["Name"] for x in r["records"]}
check("a history that was not read back to the moment is `unknown`, without a value",
      all(src[i] == "unknown" for i in range(2, 201)) and "Name" not in r["records"][150]["values"], src[2])
check("CONTROL a history read whole still gives the value", src[1] == "next_change", src[1])
srv._api = real_api

# ---- 4. field id
for bad in ("../../../../api/auth/me", "field_1/../../x", "Name", "", None, "-1", "\u00b2"):
    check(f"field id {bad!r} is refused", refused(builder._fid, bad) is not None)
check("CONTROL numeric ids pass", [builder._fid(x) for x in (5, "5", "field_5")] == [5, 5, 5])
asked = []
prop = {"ops": [{"kind": "field.select_option.add", "target": {"tableId": 1, "fieldId": "../../../../api/auth/me"},
                 "payload": {"value": "x"}}]}
err = refused(builder.prepare_ops, lambda *a, **k: asked.append(a) or {}, prop)
check("a proposal with a path as fieldId is refused before any request", err and not asked, (err, asked))

# ---- 5. the gate
GOOD, BAD, LIMITED, DOWN, NO2FA = ("edpat_" + c * 12 + "_" + c * 32 for c in "abcde")
asked, reached = [], []


def who(method, path, **kw):
    tok = srv._token()
    asked.append(tok)
    if tok == GOOD:
        return {}
    raise srv.EbError("x", status={BAD: 401, LIMITED: 429, NO2FA: 403}.get(tok))


async def inner(scope, receive, send):
    reached.append(1)
    await send({"type": "http.response.start", "status": 200, "headers": []})
    await send({"type": "http.response.body", "body": b""})


def through(gate, tok):
    got = []

    async def send(m):
        if m["type"] == "http.response.start":
            got.append(m["status"])

    async def go():
        await gate({"type": "http", "path": "/mcp", "client": ("203.0.113.9", 1),
                    "headers": [(b"authorization", b"Bearer " + tok.encode())]}, None, send)
    asyncio.run(go())
    return got[0]


srv._api = who
gate = srv._Gate(inner)
check("the server under test lets every client send its own token", srv.PASS_THROUGH)
check("a token edablo refuses: 401 before the MCP layer", through(gate, BAD) == 401 and not reached, reached)
check("a wrong token again: still 401, answered from the cache", through(gate, BAD) == 401 and asked == [BAD], asked)
check("edablo limits the caller: 429", through(gate, LIMITED) == 429 and not reached)
check("edablo does not answer: 503, nothing is offered", through(gate, DOWN) == 503 and not reached)
asked.clear()
check("edablo answers again after 503: not cached", through(gate, DOWN) == 503 and asked == [DOWN], asked)
asked.clear()
check("CONTROL a valid token passes", through(gate, GOOD) == 200 and len(reached) == 1)
check("CONTROL the next call asks edablo nothing", through(gate, GOOD) == 200 and asked == [GOOD], asked)
check("a token that is valid but held (403) passes; the tools answer for it", through(gate, NO2FA) == 200)
# T2719: large bodies are held in memory, so only so many at a time
async def large_ones():
    gate_, hold, seen = srv._Gate(None), asyncio.Event(), []

    async def slow(scope, receive, send):
        await hold.wait()

    async def send(m):
        if m["type"] == "http.response.start":
            seen.append(m["status"])

    def post(size):
        return gate_._bounded("t", {b"content-length": [size]} if size else {}, {"method": "POST"}, None, send)

    gate_.app = slow
    running = [asyncio.ensure_future(post(b"9000000")) for _ in range(srv.LARGE_PER_TOKEN)]
    await asyncio.sleep(0)
    await post(None)
    check("one more large request of a person waits outside: 429", seen == [429], seen)
    small = asyncio.ensure_future(post(b"100"))
    await asyncio.sleep(0)
    check("a small one is not held back", seen == [429] and not small.done())
    hold.set()
    await asyncio.gather(*running, small)
    check("the places are free again", gate_.large == {}, gate_.large)


asyncio.run(large_ones())
for i in range(3000):
    getattr(srv, "_remember_token", lambda *a: None)(str(i), 401)
check("the cache is bounded and holds no token", len(getattr(srv, "_TOKEN_SEEN", range(9999))) <= 1000
      and not any("edpat_" in str(k) for k in getattr(srv, "_TOKEN_SEEN", ["edpat_"])))
srv._api = real_api

# ---- T2501: the request limit of the SDK fits the largest file, and there is one
limit = srv.mcp.settings.max_request_body_size
check("the request limit lets a file of MAX_FILE through as base64",
      srv.MAX_FILE * 4 // 3 + 100_000 < limit < srv.MAX_FILE * 2, limit)

# ---- 6. the start log
def start_log(hosts):
    import uvicorn
    keep, uvicorn.run = uvicorn.run, lambda *a, **k: None
    os.environ["EDABLO_MCP_ALLOWED_HOSTS"] = hosts
    err = io.StringIO()
    try:
        with contextlib.redirect_stderr(err):
            srv.main()
    finally:
        uvicorn.run = keep
        os.environ.pop("EDABLO_MCP_ALLOWED_HOSTS")
    return err.getvalue()


check("no allowed hosts: the start log warns", "EDABLO_MCP_ALLOWED_HOSTS" in start_log(""))
check("CONTROL hosts set, or * on purpose: no warning",
      "EDABLO_MCP_ALLOWED_HOSTS" not in start_log("mcp.example.com") + start_log("*"))

print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
