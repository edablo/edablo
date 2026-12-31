#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2734 -- copies, pictures, addresses, models and recovery: ordinary use stays, the edges are closed.
    python3 backend/scripts/test_t2734.py
No network and no database: what reaches outside is replaced."""
import asyncio
import datetime
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import zipfile
from contextlib import redirect_stdout
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="t2734-")
os.environ["EDABLO_CAD_DIR"] = os.path.join(TMP, "cad")
os.environ["EDABLO_GEO_CACHE"] = os.path.join(TMP, "geo")
os.environ.setdefault("PANEL_DATA_DIR", os.path.join(TMP, "data"))
from backend.scripts.skip_policy import skip_import      # noqa: E402

try:
    import requests
    from PIL import Image
    from backend import (bootstrap, cad_derivative as cd, copy_import as ci, copy_import_job as job, copy_package as cp,
                         copy_store, demo_site, pdf_images, recovery_manager as rm, recovery_selfhosted as rs,
                         router_copies, router_files, router_geo as geo, router_thumbnail as rt, router_cad)
except ImportError as e:
    skip_import("test_t2734", e)

FAILS = []


def ok(name, fn):
    """One check; an exception is a failure of that check only."""
    try:
        res = fn()
    except Exception as e:  # noqa: BLE001 -- reported as the failure it is
        res = None
        name += "  (%s: %s)" % (type(e).__name__, str(e)[:120])
    print(("  ok   " if res else "  FAIL ") + name)
    if not res:
        FAILS.append(name)


def refused(fn, exc=cp.CopyError):
    try:
        fn()
    except exc as e:
        return str(e) or "refused"
    return ""


# ── copies ───────────────────────────────────────────────────────────────────
def package(tables, kind=zipfile.ZIP_DEFLATED):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", kind) as z:
        z.writestr("schema.json", json.dumps({"tables": tables}))
        for t in tables:
            z.writestr("data/%d.jsonl" % t["id"], "")
        z.writestr("manifest.json", json.dumps({"format": ci.FORMAT, "files": {}, "attachments": {}, "interfaces_included": True,
                                                "tables": [{"id": t["id"], "name": "x", "rows": 0} for t in tables]}))
    buf.seek(0)
    return buf


def table(i, *fields):
    return {"id": i, "database_id": 1, "name": "T%d" % i, "fields": [{"id": f, "name": "F", "kind": "text", "params": {}, "options": []} for f in fields]}


ok("an ordinary copy opens", lambda: ci.Package(package([table(1, 11), table(2, 21)])))
ok("a table number used twice is refused", lambda: refused(lambda: ci.Package(package([table(1, 11), table(1, 21)]))))
ok("a field number used twice is refused", lambda: refused(lambda: ci.Package(package([table(1, 11), table(2, 11)]))))
ok("a kind of packing a copy is not written with is refused", lambda: refused(lambda: ci.Package(package([table(1, 11)], zipfile.ZIP_BZIP2))))


def hooks():
    doc = {"a": "https://n8n.example.com/webhook/x1", "b": "call HTTPS://h.example/webhook-test/y now",
           "c": "https://example.com/page", "d": "/webhook/ alone", "e": "https://a.example /webhook/z"}
    text = json.dumps(cp.without_webhooks(doc))
    return "x1" not in text and "/y" not in text and "example.com/page" in text and "/webhook/ alone" in text and "/webhook/z" in text


def hooks_time():
    t = time.perf_counter()
    cp.without_webhooks({"a": "https://" * 8000})
    return time.perf_counter() - t < 0.5


ok("webhook addresses are found as before", hooks)
ok("a long text is searched in a moment", hooks_time)


def part_space():
    asked = []
    keep = job._get, copy_store.check_space, job._zip
    job._get = lambda *a: ("uploading", 10, None)
    job._zip = lambda i: os.path.join(TMP, "part.zip")
    copy_store.check_space = asked.append
    try:
        job.put_part("a", 1, 0, b"12345")
    finally:
        job._get, copy_store.check_space, job._zip = keep
    return asked == [5]


ok("each part of an upload asks for room", part_space)


def download(steps):
    """Who is written down, for [(login, range)] in turn."""
    last, log = [None], []
    names = {"_owner": lambda c: ("a", c), "_not_demo": lambda c: None, "log_change": lambda *a, **k: log.append(k["current"])}
    store = SimpleNamespace(file_of=lambda *a: (os.path.join(TMP, "x"), datetime.datetime(2026, 1, 1), ""), downloaded_by=lambda i: last[0],
                            mark_downloaded=lambda i, who: last.__setitem__(0, who))
    keep = {k: getattr(router_copies, k) for k in (*names, "store")}
    try:
        for k, v in {**names, "store": store}.items():
            setattr(router_copies, k, v)
        for who, part in steps:
            router_copies.download(1, SimpleNamespace(headers={"range": part} if part else {}), current=who)
    finally:
        for k, v in keep.items():
            setattr(router_copies, k, v)
    return log


ok("a continued download is one download", lambda: download([("ann", ""), ("ann", "bytes=500-")]) == ["ann"])
ok("somebody else's continued download is written down", lambda: download([("ann", ""), ("eve", "bytes=1-")]) == ["ann", "eve"])


def numbers():
    ids = ci.Ids()
    ids.fields = {1: 71}
    lost = set()
    out = ids.rewrite({"field_1": "a", "field_9": "b", "note": "field_1"}, lost)
    return out == {"field_71": "a", "note": "field_71"} and ("field", 9) in lost


def rules():
    got = []
    imp = ci.Importer.__new__(ci.Importer)
    imp.ids, imp.strangers = ci.Ids(), 0
    imp.ids.tables, imp.ids.fields = {1: 5}, {2: 6}
    rule = {"table_id": 1, "date_field_id": 2, "recipient": None}
    imp.pkg = SimpleNamespace(tables=[{"id": 1, "name": "Visits"}], optional=lambda name, d: [{**rule, "offsets": [0, 3]}, {**rule, "offsets": list(range(500))}, {**rule, "offsets": "x"}]
                              if name.endswith("rules.json") else d)
    imp.ops = SimpleNamespace(add_rules=got.extend, add_comments=lambda r: None)
    notes = []
    imp.note = lambda *a: notes.append(a)
    getattr(imp, next(n for n, f in vars(ci.Importer).items() if callable(f) and "add_rules" in f.__code__.co_names))()
    return [r["offsets"] for r in got] == [[3, 0]] and notes == [("reminder_left_out", "Visits")] * 2 + [("rules_off", "1")]


ok("a number the copy does not explain is left out", numbers)
ok("reminders come in only as they could be saved here", rules)


# ── pictures ─────────────────────────────────────────────────────────────────
def picture(kind, size):
    b = io.BytesIO()
    Image.new("L", size, 200).save(b, kind)
    return b.getvalue()


def with_limit(fn):
    keep, Image.MAX_IMAGE_PIXELS = Image.MAX_IMAGE_PIXELS, 50_000
    try:
        return fn()
    finally:
        Image.MAX_IMAGE_PIXELS = keep


ok("a small picture is printed", lambda: pdf_images._shrink_image(picture("PNG", (300, 200)), "image/png")[0])
ok("a very large photo is still printed, small",
   lambda: with_limit(lambda: 0 < len(pdf_images._shrink_image(picture("JPEG", (2400, 1600)), "image/jpeg")[0]) < 30_000))
ok("another picture over the limit is not handed on",
   lambda: with_limit(lambda: pdf_images._shrink_image(picture("PNG", (2400, 1600)), "image/png")[0] == b""))


# ── addresses ────────────────────────────────────────────────────────────────
def geo_case(status):
    """What a refusal of the provider with this status does to the next question."""
    calls = []

    def provider(*a, **k):
        calls.append(1)
        resp = requests.Response()
        resp.status_code = status
        raise requests.HTTPError("x", response=resp)
    geo._down_until.clear()
    for n in ("one", "two"):
        geo._guarded("nominatim", "test|%s" % n, provider, 30, [], "test")
    geo._down_until.clear()
    return len(calls)


ok("no such address: the next one is asked", lambda: geo_case(404) == 2)
ok("the service is down: it is left alone for a while", lambda: geo_case(503) == 1)
WHO = {"tenant_id": "a", "session": {"login": "x"}}


def blank():
    keep, geo._guarded = geo._guarded, lambda *a, **k: 1 / 0
    try:
        return geo.geo_search(q="   ", limit=5, lang="", current=WHO)["results"] == []
    finally:
        geo._guarded = keep


ok("an empty question asks nobody", blank)


def keys():
    seen = []
    keep = geo._guarded
    geo._guarded = lambda provider, ck, *a, **kw: (seen.append(ck), [{"label": "x", "lat": 1, "lng": 1}])[1]
    try:
        geo.geo_search(q="lipowa 1", limit=5, lang="de", current=WHO)
        geo.geo_search(q="lipowa 1|de", limit=5, lang="", current=WHO)
        geo.geo_search(q="lipowa 1", limit=5, lang="", current=WHO)
    finally:
        geo._guarded = keep
    return len(set(seen)) == 3 and seen[2].startswith("s|")


ok("the language is not part of the text; remembered answers stay in use", keys)
ok("one person cannot use up the day of the whole company", lambda: geo._route_new_user.limit < geo._route_new_tenant.limit)

# ── models ───────────────────────────────────────────────────────────────────
for d in (cd.CACHE_DIR, cd.QUEUE_DIR):
    os.makedirs(d)
MODEL, OTHER = "a" * 20 + ".step", "b" * 20 + ".step"
with open(cd.glb_path(MODEL), "wb") as f:
    f.write(b"glTF-model")
with open(os.path.join(TMP, "outside"), "wb") as f:
    f.write(b"other file")
os.symlink(os.path.join(TMP, "outside"), cd.glb_path(OTHER))
os.symlink(os.path.join(TMP, "outside"), cd.thumb_path(OTHER))
with open(cd.thumb_path(MODEL), "wb") as f:
    f.write(b"picture")
router_cad._gate = lambda *a: None


def fetch(name):
    got = []

    async def send(m):
        got.append(m.get("body", b""))

    async def go():
        r = router_cad.derivative_file(name=name, sig="", exp="", current=WHO)
        await r({"type": "http", "method": "GET", "headers": []}, None, send)
    asyncio.run(go())
    return b"".join(got)


def thumb(name):
    res = rt.ensure_thumbnail(name, "", tenant_id="a")
    if res is None:
        return None
    return res[2] if res[2] is not None else open(res[0], "rb").read()


ok("a finished model is sent", lambda: fetch(MODEL) == b"glTF-model")
ok("a link in its place is not", lambda: refused(lambda: fetch(OTHER), router_cad.HTTPException))
ok("the picture of a model is shown", lambda: thumb(MODEL) == b"picture")
ok("a link in its place is not shown", lambda: thumb(OTHER) is None)


def queue():
    keep, cd.refusal = cd.refusal, lambda: None
    try:
        big = cd.MIN_BYTES + 1
        for i in range(cd.MAX_WAITING):
            cd.ensure("m%018d.step" % i, big, owner="a")
        more = cd.ensure("m%018d.step" % 900, big, owner="a")
        full = len(cd.queued_keys())
        other = cd.ensure("m%018d.step" % 901, big, owner="b")
        # T2741: the one that did not get in says so, without a place in the queue
        said = more.get("full") is True and more["position"] is None and "full" not in other
        return said and more["status"] == "queued" and full == cd.MAX_WAITING and other["status"] == "queued" and len(cd.queued_keys()) == full + 1
    finally:
        cd.refusal = keep


ok("one company fills its own places in the queue, another still gets in", queue)


# ── demo files, first start ──────────────────────────────────────────────────
def demo():
    base = tempfile.mkdtemp(dir=TMP)
    keep = tempfile.tempdir, demo_site.build
    tempfile.tempdir, demo_site.build = base, lambda out, *a: None
    try:
        mine = demo_site.fresh_dir("t")
        again = demo_site.fresh_dir("t")
        os.rmdir(mine)
        os.symlink(TMP, mine)
        return mine == again and demo_site.fresh_dir("t") != mine
    finally:
        tempfile.tempdir, demo_site.build = keep


ok("the demo folder is ours, a link in its place is not used", demo)


def signup(users):
    sent = []

    class Br:
        def login(self):
            return True

        def raw(self, method, path, body=None, **k):
            sent.append((path, body))
            return 200, {}
    keep, bootstrap._scalar = bootstrap._scalar, lambda *a: users
    try:
        made = bootstrap.ensure_admin(Br(), None)
    finally:
        bootstrap._scalar = keep
    return made is False and sent


ok("a first start that was cut short closes sign-up on the next one",
   lambda: signup(1) == [("/api/settings/update/", {"allow_new_signups": False})])
ok("a Baserow with people in it keeps its setting", lambda: signup(5) == [])

# ── recovery ─────────────────────────────────────────────────────────────────
ok("sizes of the server leave the sentence, the reason stays",
   lambda: rs.without_sizes("Not enough free disk on the server to open this backup: it needs about 5.0 GB for a while and 4.0 GB is free. Free some space and try again.")
   == "Not enough free disk on the server to open this backup. Free some space and try again."
   and rs.without_sizes("Not enough free memory on the server to open a backup now (120 MB available, 300 MB needed). Try again when the server is less busy.")
   == "Not enough free memory on the server to open a backup now. Try again when the server is less busy."
   and rs.without_sizes("disk (needs about 40 GB, 12 GB free)") == "disk" and rs.without_sizes(None) is None)


def company():
    out = rs.points_for_company({"list": [{"id": "n", "bytes": 5, "refused": ""}], "born": None,
                                 "pitr": {"available": True, "earliest": "e", "enough_disk": True, "restore_bytes": 1, "need_bytes": 2, "free_bytes": 3}})
    return out["list"] == [{"id": "n", "refused": ""}] and out["pitr"] == {"available": True, "earliest": "e", "enough_disk": True}


ok("an owner of one company among many gets the points without sizes", company)


class Cur:
    def __init__(self, nights):
        self.nights, self.sql = nights, ""

    def execute(self, sql, args=()):
        self.sql = sql

    def fetchone(self):
        return (self.nights,) if "count(*)" in self.sql else None


def nights(n, own=False):
    keep, rm._expire_dead_jobs = rm._expire_dead_jobs, lambda cur: None
    try:
        return refused(lambda: rm._refuse_when_busy(Cur(n), "a", "nightly", own), ValueError)
    finally:
        rm._expire_dead_jobs = keep


ok("a second backup may be opened beside another", lambda: nights(1) == "")
ok("a third one waits", lambda: nights(2))
ok("where one worker does the work it decides itself", lambda: nights(9, own=True) == "")



# ── the log and the scripts of the servers ───────────────────────────────────
def log_line():
    keep = router_files._ft.verify, router_files._ft.enforce_mode
    router_files._ft.verify, router_files._ft.enforce_mode = (lambda *a: False), (lambda: False)
    out = io.StringIO()
    try:
        with redirect_stdout(out):
            router_files._check_file_token("a.png\nsecond line", "", "", WHO, "GET /api/file")
    finally:
        router_files._ft.verify, router_files._ft.enforce_mode = keep
    return out.getvalue().count("\n") == 1


def claim(link):
    base = tempfile.mkdtemp(dir=TMP)
    target = os.path.join(base, "target")
    open(target, "w").close()
    os.mkdir(os.path.join(base, "claims"))
    if link:
        os.symlink(target, os.path.join(base, "claims", "t1"))
    r = subprocess.run(["bash", os.path.join(ROOT, "backend/scripts/edablo-measuring"), "start", "--ticket", "T1"], capture_output=True, text=True, timeout=20,
                       env={**os.environ, "EDABLO_SESSION": "t1", "EDABLO_MEASURE_ALLOW_HERE": "1", "EDABLO_MEASURE_DIR": os.path.join(base, "claims")})
    return r.returncode, os.path.getsize(target)


def host_tool(name, path, fn):
    """A check of a script that stands only where our own servers are looked after."""
    if os.path.exists(os.path.join(ROOT, path)):
        ok(name, fn)


def read(path):
    with open(os.path.join(ROOT, path), encoding="utf-8") as f:
        return f.read()


ok("one request, one line in the log", log_line)
host_tool("a claim is made", "backend/scripts/edablo-measuring", lambda: claim(False)[0] == 0)
host_tool("a link in place of a claim is left alone", "backend/scripts/edablo-measuring", lambda: claim(True) == (1, 0))
host_tool("the published flag is moved into place", "backend/scripts/edablo-publish-live", lambda: '> "$RUNTIME_DIR/force_refresh.json"' not in read("backend/scripts/edablo-publish-live"))


def marker(state):
    """T2741: the marker step of the release script itself, in a folder that is fine, holds the
    marker of the release before, or cannot take a new one."""
    src = read("backend/scripts/edablo-publish-live")
    step = src[src.index('if ! { _ff="$(mktemp'):]
    step = step[:step.index("\nfi\n") + 4]
    folder = tempfile.mkdtemp(dir=TMP)
    target = os.path.join(folder, "force_refresh.json")
    with open(target, "w", encoding="utf-8") as f:
        f.write('{"forced": true}')
    fake = "mv() { return 1; }\n" if state == "mv" else "mktemp() { return 1; }\n" if state == "mktemp" else ""
    out = subprocess.run(["bash", "-c", "set -o pipefail\nRUNTIME_DIR=%s FORCED=false\n%s%secho after" % (folder, fake, step)],
                         capture_output=True, text=True, timeout=20)
    left = sorted(os.listdir(folder))
    if state:
        return "WARN: the refresh marker" in out.stdout and out.stdout.endswith("after\n") and left == []
    return out.stdout == "after\n" and left == ["force_refresh.json"] and json.loads(open(target, encoding="utf-8").read()) == {"forced": False}


for _state in ("", "mv", "mktemp"):
    host_tool("the published flag: %s" % (_state + " fails, said and no old one left" if _state else "written"),
              "backend/scripts/edablo-publish-live", lambda s=_state: marker(s))
host_tool("the browser tool has a fixed version", "backend/scripts/chrome-mcp-serve.sh", lambda: re.search(r"chrome-devtools-mcp@\d+\.\d+\.\d+ ", read("backend/scripts/chrome-mcp-serve.sh")))
host_tool("the film recorder checks whose folder it is", "backend/scripts/video/claude-live.cjs", lambda: "[ -O ${DIR} ]" in read("backend/scripts/video/claude-live.cjs"))
host_tool("every package of the documentation has a hash", "docs_site/requirements.txt", lambda: all("--hash=sha256:" in p for p in re.split(r"\n(?=[A-Za-z])", read("docs_site/requirements.txt"))[1:]))
host_tool("opening a backup asks for room before it is loaded", "backend/scripts/recovery_open.sh",
   lambda: 0 < read("backend/scripts/recovery_open.sh").find("not enough disk space to open a backup") < read("backend/scripts/recovery_open.sh").find('createdb -U "$DBUSER" -T template0'))

print("FAILED: %d" % len(FAILS) if FAILS else "all ok")
sys.exit(1 if FAILS else 0)
