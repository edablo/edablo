#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2531: previews of Office files and of large STEP files as optional services of a
self-hosted installation, and the unchanged way on our own servers. No network, no Docker.

Run: python3 backend/scripts/test_optional_previews.py"""
import os
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="previews-")
os.environ["THUMB_CACHE_DIR"] = os.path.join(TMP, "thumbs")
os.environ["EDABLO_CAD_DIR"] = os.path.join(TMP, "cad")
for n in ("EDABLO_SELF_HOSTED", "COMPOSE_PROFILES", "OFFICE_CONVERT_URL", "EDABLO_CAD_TOOLS"):
    os.environ.pop(n, None)

from fastapi import HTTPException  # noqa: E402
import requests  # noqa: E402
from backend import cad_convert_worker as worker, cad_derivative as cd, compose_profiles  # noqa: E402
from backend import router_thumbnail as th  # noqa: E402

failed = 0
SHA = "a" * 64
DOC, STEP = "docx1_%s." % SHA, "step1_%s.step" % SHA
MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def check(what, ok, detail=""):
    global failed
    print("%s  %s%s" % ("PASS" if ok else "FAIL", what, "" if ok else "\n      " + str(detail)))
    failed += 0 if ok else 1


def put(**kw):
    for k, v in kw.items():
        os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)


def answer(fn):
    try:
        return fn()
    except HTTPException as e:
        return e.status_code, e.detail


for d in ("cache", "queue", "work"):
    os.makedirs(os.path.join(cd.CAD_DIR, d))

# -- our servers: nothing is "off", the tools on the machine decide, unoconvert is called
put(COMPOSE_PROFILES="pdf")
check("ours: nothing is reported as switched off", compose_profiles.previews_off() == [])
check("ours: without the tools the answer is still `unavailable`", cd.ensure(STEP, 50 * cd.MB)["status"] == "unavailable")
called = []


class Proc:
    returncode, stdout, stderr = 0, b"%PDF-ours", b""


real_run, th.subprocess.run = th.subprocess.run, lambda cmd, **kw: called.append(cmd) or Proc
try:
    path = th._ensure_office_pdf(DOC, b"x")
finally:
    th.subprocess.run = real_run
check("ours: a document goes to unoconvert", called == [["unoconvert", "--convert-to", "pdf", "-", "-"]], called)
os.remove(path)

# -- self-hosted, profiles off
put(EDABLO_SELF_HOSTED="1", OFFICE_CONVERT_URL="http://office-gate:3000")
fetched = []
real_fetch, th._fetch_media = th._fetch_media, lambda *a: fetched.append(a) or b"x"
check("off: both are listed", compose_profiles.previews_off() == ["office", "cad"])
check("off: no thumbnail, and the file is not even read", th.ensure_thumbnail(DOC, MIME) is None and not fetched)
real_tok, th._check_thumb_token = th._check_thumb_token, lambda *a, **k: None
got = answer(lambda: th.get_office_preview(DOC, MIME, "", "", {}))
check("off: the preview says that it is switched off", got[0] == 404 and "switched off" in got[1], got)
check("off: a large model is `disabled` and not queued", cd.ensure(STEP, 50 * cd.MB)["status"] == "disabled" and not cd.queued_keys())

# -- profiles on
put(COMPOSE_PROFILES="pdf, office ,cad")
check("on: nothing is off", compose_profiles.previews_off() == [])
check("on, converter not running: `down`, not queued", cd.ensure(STEP, 50 * cd.MB)["status"] == "down" and not cd.queued_keys())
open(cd.HEARTBEAT, "w").close()
check("on: a large model is queued", cd.ensure(STEP, 50 * cd.MB)["status"] == "queued")
os.utime(cd.HEARTBEAT, (time.time() - 999,) * 2)
check("a silent converter is noticed", not cd.worker_alive())
sent = {}


class R:
    status_code, content, text = 200, b"%PDF-1.7", ""


def post(url, files=None, data=None, timeout=None):
    sent.update(url=url, name=files["files"][0])
    return R


real_post, requests.post = requests.post, post
try:
    for name, mime, ext in ((DOC, MIME, ".docx"), ("a_%s.XLSM" % SHA, "", ".xlsm"), ("b_%s" % SHA, "application/rtf", ".rtf")):
        r = th.get_office_preview(name, mime, "", "", {})
        check("on: %s is sent as %s" % (mime[-20:] or name[-5:], ext),
              sent == {"url": "http://office-gate:3000/forms/libreoffice/convert", "name": "document" + ext}
              and open(r.path, "rb").read() == b"%PDF-1.7", sent)
    for code, want in ((400, 422), (502, 503), (503, 503)):
        R.status_code, R.text = code, "http://office:3000 secret detail"
        got = answer(lambda: th.get_office_preview("c%d_%s.docx" % (code, SHA), MIME, "", "", {}))
        check("service answers %d: we answer %d without its text" % (code, want), got[0] == want and "secret" not in got[1], got)

    def refuse(*a, **k):
        raise requests.ConnectionError("http://office-gate:3000")
    requests.post = refuse
    got = answer(lambda: th.get_office_preview("d_%s.docx" % SHA, MIME, "", "", {}))
    check("service not running: 503 without its address", got[0] == 503 and "gate" not in got[1], got)
    requests.post = lambda *a, **k: (_ for _ in ()).throw(requests.ReadTimeout("x"))
    check("too slow: 504", answer(lambda: th.get_office_preview("e_%s.docx" % SHA, MIME, "", "", {}))[0] == 504)
finally:
    requests.post, th._fetch_media, th._check_thumb_token = real_post, real_fetch, real_tok
put(COMPOSE_PROFILES="")
check("switched off again: a document converted before still opens", th.get_office_preview.__name__ and os.path.exists(th._office_pdf_path(DOC))
      and th.ensure_thumbnail.__name__ and compose_profiles.previews_off() == ["office", "cad"])

# -- the converter's own housekeeping
now = time.time()
for i in range(4):
    p = os.path.join(cd.CACHE_DIR, "%032x-v1" % i)
    for ext in (".glb", ".json"):
        with open(p + ext, "wb") as f:
            f.write(b"0" * (100 if ext == ".glb" else 1))
        os.utime(p + ext, (now - 100 + i, now - 100 + i))
check("cache under its limit: nothing goes", cd.trim_cache(400) == 0)
check("cache over its limit: the oldest go, with their state", cd.trim_cache(250) == 2 and sorted(
    f for f in os.listdir(cd.CACHE_DIR) if f.endswith(".glb")) == ["%032x-v1.glb" % i for i in (2, 3)]
    and not os.path.exists(os.path.join(cd.CACHE_DIR, "%032x-v1.json" % 0)))
check("one model larger than the limit stays", cd.trim_cache(1) == 1 and len([f for f in os.listdir(cd.CACHE_DIR) if f.endswith(".glb")]) == 1)
check("no browser in the converter: no thumbnail, no error", (setattr(worker, "THUMB_RENDERER", TMP + "/none"), worker._render_thumb("a", "b"))[1] is False)

# -- work/ and cache/ are separate mounts under the systemd sandbox: a rename between them is EXDEV
done, real_replace = os.path.join(cd.WORK_DIR, "done.glb"), os.replace
os.makedirs(cd.WORK_DIR, exist_ok=True)
with open(done, "wb") as f:
    f.write(b"glTF")


def replace_like_two_mounts(a, b, **kw):
    if os.path.dirname(a) != os.path.dirname(b):
        raise OSError(18, "Invalid cross-device link")
    return real_replace(a, b, **kw)


os.replace = replace_like_two_mounts
try:
    try:
        os.replace(done, os.path.join(cd.CACHE_DIR, "x.glb"))
        crossed = True
    except OSError:
        crossed = False
    check("CONTROL: a plain rename between the two fails", not crossed)
    worker._publish(done, os.path.join(cd.CACHE_DIR, "x.glb"))
finally:
    os.replace = real_replace
check("a finished model gets into the cache, nothing half-written stays", open(os.path.join(cd.CACHE_DIR, "x.glb"), "rb").read() == b"glTF"
      and not [f for f in os.listdir(cd.CACHE_DIR) if f.endswith(".part")])

print("\n%s" % ("%d FAILED" % failed if failed else "all passed"))
sys.exit(1 if failed else 0)
