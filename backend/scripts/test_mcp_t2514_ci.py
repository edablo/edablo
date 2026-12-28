#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2514 (security audit R3, packs 14 and 15): the MCP server, the compose file, the workflows.
 1 a page id that is not one never reaches a URL,
 2 the values of a choice field are read up to a limit; old copies of them are removed,
 3 a proposal is applied only when edablo says that it is the caller's,
 4 a repeated header: two Authorization = 400, every X-Forwarded-For is passed on,
 5 compose gives the MCP server its host names, by default EDABLO_DOMAIN,
 6 actions are pinned by commit; only the job that pushes the image may write packages.
And R3-15-01, which was rejected: a zip entry that lies about its size stays harmless.
The backup and restore scripts: test_selfhosted_scripts.py.
"""
import asyncio
import glob
import importlib.util
import io
import os
import re
import struct
import sys
import tempfile
import time
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
from skip_policy import skip_import  # noqa: E402

for k in ("EDABLO_TOKEN", "EDABLO_TOKEN_FILE", "EDABLO_MCP_ALLOWED_HOSTS", "EDABLO_MCP_SECRET"):
    os.environ.pop(k, None)
os.environ.update(EDABLO_URL="http://127.0.0.1:1", EDABLO_MCP_TRANSPORT="http", EDABLO_MCP_SCOPE="designer")
try:
    import yaml
    sys.path.insert(0, os.path.join(ROOT, "mcp"))
    import builder  # noqa: E402
    spec = importlib.util.spec_from_file_location("edablo_mcp_server", os.path.join(ROOT, "mcp", "server.py"))
    srv = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(srv)
except Exception as e:  # noqa: BLE001
    skip_import("test_mcp_t2514_ci", e)

failed = 0


def check(name, ok, detail=""):
    global failed
    failed += not ok
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  -- {str(detail)[:300]}"))


def read(p):
    with open(os.path.join(ROOT, p), encoding="utf-8") as f:
        return f.read()


# ---- 1. page ids
calls = []


def api(method, path, body=None, params=None, headers=None):
    calls.append((method, path))
    return {"_rev": 1}


for bad in ("../sidebar/config", "a/b", "a?x=1", "a%2Fb", "a b", "a\n", ""):
    for name, fn in (("page.save", lambda: builder._page_save(api, {"target": {"pageId": bad}, "payload": {}}, {})),
                     ("undo", lambda: builder.check_inverse(api, {"kind": "page.delete_orphan", "pageId": bad, "rev": 1}))):
        calls.clear()
        try:
            fn()
            stopped = False
        except builder.SelectRefused:
            stopped = True
        check(f"page id {bad!r} is refused before any request ({name})", stopped and not calls, calls)
check("a real page id passes", builder._page({"pageId": "x_t2514-A"}) == "x_t2514-A")

# ---- 2. values of a choice field
asked = []


def big(method, path, body=None, params=None, headers=None):
    asked.append(params["offset"])
    n = params["offset"]
    return {"total": 1_000_000, "list": [{"id": n + i + 1, "F": "a"} for i in range(100)]} if n < 1000 else {"list": [], "total": 1000}


try:
    builder.field_values(big, 1, "F", cap=50_000)
    got = "read"
except (builder.SelectRefused, TypeError) as e:
    got = type(e).__name__
check("a table over the limit is refused after one request", got == "SelectRefused" and len(asked) == 1, (got, len(asked)))
check("both reads before a change have the limit", read("mcp/builder.py").count("cap=MAX_VALUE_ROWS)") == 2)

with tempfile.TemporaryDirectory() as d:
    builder.BACKUP_DIR = d
    for name, age in (("old_1_2.json", 91), ("young_1_2.json", 10), ("notes.txt", 400)):
        open(os.path.join(d, name), "w").close()
        os.utime(os.path.join(d, name), (time.time() - age * 86400,) * 2)
    builder._save_backup("prp_1", 1, 2, "F", {1: "a"})
    check("a copy older than 90 days goes, the rest stays", sorted(os.listdir(d)) == ["notes.txt", "prp_1_1_2.json", "young_1_2.json"],
          os.listdir(d))
    builder.BACKUP_DIR = None

# ---- 3. whose proposal
for val, want in ((True, False), (False, True), (None, True), ("yes", True)):
    row = {"id": "p"} if val is None else {"id": "p", "ownedByCaller": val}
    try:
        srv._own_or_refuse(row)
        refused = False
    except srv.EbError:
        refused = True
    check(f"ownedByCaller={val!r} -> {'refused' if want else 'allowed'}", refused is want)

# ---- 4. repeated headers
srv._token_status = lambda tok: 200


def request(headers):
    seen, sent = {}, []

    async def app(scope, receive, send):
        seen.update(token=srv._request_token.get(), hops=srv._request_hops.get())

    async def send(m):
        sent.append(m)
    asyncio.run(srv._Gate(app)({"type": "http", "path": "/mcp", "headers": headers, "client": ("10.0.0.9", 1)}, None, send))
    return seen, (sent[0]["status"] if sent else None)


A, B = (b"authorization", b"Bearer edpat_a"), (b"authorization", b"Bearer edpat_b")
seen, status = request([A, B])
check("two Authorization headers: 400, no tool runs", status == 400 and not seen, (status, seen))
seen, status = request([A, (b"x-forwarded-for", b"1.1.1.1"), (b"x-forwarded-for", b"2.2.2.2, 3.3.3.3")])
check("one passes, and every forwarded address is passed on in order",
      seen == {"token": "edpat_a", "hops": "1.1.1.1, 2.2.2.2, 3.3.3.3, 10.0.0.9"}, seen)
check("the copy read from the request joins them too", 'getlist("x-forwarded-for")' in read("mcp/server.py"))

# ---- R3-15-01, rejected: an entry that lies about its size. Kept so that a change of library is noticed.
def liar(name):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(name, "a" * 50_000_000)
    raw, size = b.getvalue(), struct.pack("<I", 50_000_000)
    return raw.replace(size, struct.pack("<I", 1000))


bomb, most = liar("word/document.xml"), 0
with zipfile.ZipFile(io.BytesIO(bomb)) as zf:
    check("the header says 1000 bytes", zf.infolist()[0].file_size == 1000)
    try:
        with zf.open("word/document.xml") as zx:
            while part := zx.read(65536):
                most += len(part)
        ended = "read to the end"
    except zipfile.BadZipFile:
        ended = "BadZipFile"
check("zipfile never gives more than the declared size, then fails", most <= 1000 and ended == "BadZipFile", (most, ended))
try:
    text = srv._as_text(bomb, "", "a.docx")
except Exception as e:  # noqa: BLE001 - any refusal will do, 50 MB of text will not
    text = type(e).__name__
check("the docx reader does not unpack it", len(str(text)) < 2000, len(str(text)))

# ---- 5. compose
env = yaml.safe_load(read("selfhosted/docker-compose.yml"))["services"]["mcp"]["environment"]
check("compose passes the host names, by default the domain",
      env.get("EDABLO_MCP_ALLOWED_HOSTS") == "${EDABLO_MCP_ALLOWED_HOSTS:-${EDABLO_DOMAIN:-}}", env)
check(".env.example names it", re.search(r"^EDABLO_MCP_ALLOWED_HOSTS=$", read("selfhosted/.env.example"), re.M))

# ---- 6. workflows
# The public repository has its own workflows except this one (edablo-public-sync), and no INSTRUKCJA.md.
OURS = "*.y*ml" if os.path.exists(os.path.join(ROOT, "INSTRUKCJA.md")) else "release-image.yml"
for path in sorted(glob.glob(os.path.join(ROOT, ".github", "workflows", OURS))):
    name = os.path.basename(path)
    loose = [u for u in re.findall(r"uses:\s*(\S+(?:[ \t]+#.*)?)", read(path))
             if not re.fullmatch(r"[\w./-]+@[0-9a-f]{40}\s+# v\d+\.\d+\.\d+", u.strip()) and not u.startswith("./")]
    check(f"{name}: actions pinned by commit, the version in a comment", not loose, loose)
text = read(".github/workflows/release-image.yml")
jobs = yaml.safe_load(text)["jobs"]
writers = [j for j, v in jobs.items() if "write" in str((v.get("permissions") or {}).get("packages"))]
steps = str(jobs[writers[0]]["steps"]) if len(writers) == 1 else ""
check("one job writes packages, and it neither checks out nor builds", steps and "actions/checkout" not in steps
      # `docker buildx imagetools inspect` reads a digest from the registry; it builds nothing (T2657)
      and not re.search(r"docker\s+build(?!x imagetools inspect )", steps), writers)
got = re.search(r'\[\[ "\$version" =~ (\S+) \]\]', text)
rule = re.compile(got.group(1) if got else "")
check("VERSION is checked as a version number", got and rule.search("1.20.3")
      and not any(rule.search(v) for v in ("1.0", "01.0.0", '1.0.0"; id #', "1.0.0\n2", "$(id)")))
runs = [s.get("run", "") for s in jobs.get("build", {}).get("steps", [{"run": "${{"}])]
check("the build job puts no ${{ }} into a shell command", not any("${{" in r for r in runs))

print("all passed" if not failed else f"{failed} failed")
sys.exit(1 if failed else 0)
