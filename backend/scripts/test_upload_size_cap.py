#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# T1223 regression: the general upload proxy must refuse an oversized file
# BEFORE the whole body is resident in memory.
#
# Why this test is worth having: every other file entrance in the panel already
# had a ceiling (avatars, sidebar logos, provisioning -- all 2 MiB), and
# /api/upload-file was the one that did not. Nothing failed loudly when the cap
# was missing; the endpoint simply buffered whatever it was handed. So the
# thing under test is a REFUSAL, and a refusal only counts if the same input
# passes once the limit is lifted -- both directions are asserted below.
#
# Headless & network-free: exercises the cap helper directly, no server, no
# Baserow. Auto-discovered by edablo-build-ok (backend/scripts/test_*.py).
import asyncio
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from fastapi import HTTPException  # noqa: E402
from backend import router_files as rf  # noqa: E402

FAILS = []


def check(label, cond):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        FAILS.append(label)


class FakeUpload:
    """Minimal UploadFile stand-in: hands out `size` bytes in read(n) slices."""

    def __init__(self, size):
        self._left = size
        self.reads = 0

    async def read(self, n=-1):
        self.reads += 1
        if self._left <= 0:
            return b""
        take = self._left if n is None or n < 0 else min(n, self._left)
        self._left -= take
        return b"\0" * take


def run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


# ── under the limit: passes, bytes intact ────────────────────────
limit = 4 * 1024 * 1024
up = FakeUpload(1024 * 1024)
data = run(rf._read_capped(up, limit))
check("under limit returns the full body", len(data) == 1024 * 1024)

# ── over the limit: refused with 413 ─────────────────────────────
raised = None
try:
    run(rf._read_capped(FakeUpload(limit + 1), limit))
except HTTPException as e:
    raised = e
check("over limit raises HTTPException", isinstance(raised, HTTPException))
check("over limit is 413, not a generic 500", getattr(raised, "status_code", None) == 413)

# ── the point of the fix: it stops EARLY, not after buffering ────
# A 64x-oversized upload must not be read to completion first. With a 1 MiB
# chunk it should abort a couple of reads in, never `limit/chunk` reads later.
big = FakeUpload(limit * 64)
try:
    run(rf._read_capped(big, limit))
except HTTPException:
    pass
check("aborts early instead of draining the upload", big.reads <= (limit // (1024 * 1024)) + 2)

# ── CONTROL: with the limit lifted, the same input is accepted ───
# Without this, a cap that rejects everything would score green above.
huge = run(rf._read_capped(FakeUpload(limit + 1), limit * 4))
check("control -- same body passes under a higher limit", len(huge) == limit + 1)

# ── the configured default is a real number, and not the 2 MiB one ──
check("default cap is configured from MAX_UPLOAD_MB", rf._MAX_UPLOAD_BYTES > 0)
check("default cap is not the 2 MiB avatar limit", rf._MAX_UPLOAD_BYTES != 2 * 1024 * 1024)


# ══ T2322: the endpoint itself, end to end, without holding the file in RAM ══
# The helper above is still what the PUBLIC upload uses (small cap, in memory on
# purpose). The panel route no longer goes through it: the body is spooled to
# disk by the parser, capped on the raw stream, and streamed on to Baserow. So
# the tests below drive the real `upload_user_file` with a fake ASGI body and a
# fake Baserow, and assert three things: bytes arrive intact, an oversized body
# is stopped while it streams (also with no Content-Length), and peak RSS stays
# far below the file size. The RSS check is the regression that matters: the
# old code held the file 2-3 times over, which is why the cap had to be 64 MB.
import resource            # noqa: E402
import zlib                # noqa: E402
import requests            # noqa: E402
from fastapi import Request  # noqa: E402

BOUNDARY = "t2322boundary"
CHUNK = 256 * 1024


def multipart_parts(size, head=b"STEP-FILE"):
    """Yield the multipart body for one file of `size` bytes, in CHUNK pieces."""
    yield (f"--{BOUNDARY}\r\nContent-Disposition: form-data; name=\"file\"; "
           f"filename=\"big \\\"model\\\".step\"\r\nContent-Type: application/step\r\n\r\n").encode()
    block = (head + bytes(range(256)) * (CHUNK // 256))[:CHUNK]
    left = size
    while left > 0:
        take = min(left, CHUNK)
        yield block[:take]
        left -= take
    yield f"\r\n--{BOUNDARY}--\r\n".encode()


def make_request(size, with_length=True):
    pieces = multipart_parts(size)
    total = None
    if with_length:
        total = sum(len(p) for p in multipart_parts(size))
    headers = [(b"content-type", f"multipart/form-data; boundary={BOUNDARY}".encode())]
    if total is not None:
        headers.append((b"content-length", str(total).encode()))
    state = {"sent": 0}

    async def receive():
        try:
            p = next(pieces)
        except StopIteration:
            return {"type": "http.request", "body": b"", "more_body": False}
        state["sent"] += len(p)
        return {"type": "http.request", "body": p, "more_body": True}
    scope = {"type": "http", "method": "POST", "path": "/api/upload-file",
             "headers": headers, "query_string": b""}
    return Request(scope, receive), state


class FakeBaserow:
    """Stands in for requests.post: consumes the streamed body like a socket."""

    def __init__(self):
        self.calls = []

    def post(self, url, headers=None, data=None, files=None, timeout=None):
        assert files is None, "the file must not be handed over as an in-memory files= tuple"
        n, crc, first = 0, 0, b""
        declared = len(data)
        for piece in data:
            if not first:
                first = piece
            n += len(piece)
            crc = zlib.crc32(piece, crc)
        self.calls.append(dict(url=url, headers=headers, declared=declared, sent=n,
                               first=first, timeout=timeout))

        class R:
            ok, status_code, text = True, 200, "{}"

            @staticmethod
            def json():
                return {"name": "x", "size": n}
        return R()


fake = FakeBaserow()
requests.post = fake.post
rf._require_upload_right = lambda request, current: None
rf._br_internal_url = lambda: "http://baserow.invalid"
rf._ft.enrich_files = lambda out, tenant: None
CURRENT = {"tenant_id": "sandbox"}

# ── a file well over the old 64 MB cap goes through, byte-exact, streamed ──
SIZE = int(os.environ.get("T2322_TEST_MB", "160")) * 1024 * 1024
rss0 = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024
req, st = make_request(SIZE)
try:
    resp = run(rf.upload_user_file(req, CURRENT))
except HTTPException as e:   # e.g. the old in-memory path, refused by FakeBaserow
    print(f"     upload raised {e.status_code}: {e.detail}")
    resp = None
rss1 = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024
call = fake.calls[-1] if fake.calls else {}
check("big upload answers 200", getattr(resp, "status_code", None) == 200)
check("Baserow got a Content-Length equal to what was streamed",
      call.get("declared") == call.get("sent") and call.get("sent", 0) > SIZE)
check("Content-Type carries our boundary",
      "multipart/form-data; boundary=" in (call.get("headers") or {}).get("Content-Type", ""))
check("filename quote is escaped, not a header break",
      b'filename="big %22model%22.step"' in call.get("first", b""))
check("stored type comes from the declared one (no magic match)",
      b"Content-Type: application/step" in call.get("first", b""))
grew = rss1 - rss0
print(f"     peak RSS before {rss0} MB, after {rss1} MB, grew {grew} MB for a {SIZE >> 20} MB file")
check("peak RSS grew by less than a quarter of the file (old code: 2-3x the file)",
      grew < (SIZE >> 20) // 4)

# ── over the cap, with an honest Content-Length: refused before the body ──
saved = rf._MAX_UPLOAD_BYTES
rf._MAX_UPLOAD_BYTES = 8 * 1024 * 1024
req, st = make_request(64 * 1024 * 1024)
err = None
try:
    run(rf.upload_user_file(req, CURRENT))
except HTTPException as e:
    err = e
check("declared oversize -> 413", getattr(err, "status_code", None) == 413)
check("declared oversize read none of the body", st["sent"] == 0)

# ── over the cap, chunked (no Content-Length): stopped WHILE streaming ──
req, st = make_request(64 * 1024 * 1024, with_length=False)
err = None
n_calls = len(fake.calls)
try:
    run(rf.upload_user_file(req, CURRENT))
except HTTPException as e:
    err = e
check("chunked oversize -> 413", getattr(err, "status_code", None) == 413)
check("chunked oversize stopped near the cap, not at the end of the body",
      st["sent"] <= rf._MAX_UPLOAD_BYTES + rf._MULTIPART_SLACK + 2 * CHUNK)
check("chunked oversize never reached Baserow", len(fake.calls) == n_calls)

# ── CONTROL: the same chunked body passes once the cap is above it ──
rf._MAX_UPLOAD_BYTES = 128 * 1024 * 1024
req, st = make_request(64 * 1024 * 1024, with_length=False)
resp = run(rf.upload_user_file(req, CURRENT))
check("control -- chunked body under the cap is accepted",
      getattr(resp, "status_code", None) == 200 and fake.calls[-1]["sent"] > 64 * 1024 * 1024)
rf._MAX_UPLOAD_BYTES = saved

# ── the env default is the 3D preview's ceiling, not the old 64 ──
check("default MAX_UPLOAD_MB is 600 when the env is unset",
      "MAX_UPLOAD_MB" in os.environ or saved == 600 * 1024 * 1024)

print()
if FAILS:
    print("FAILED: %d" % len(FAILS))
    for f in FAILS:
        print("  - " + f)
    sys.exit(1)
print("all upload size-cap checks passed")
