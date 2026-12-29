#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_url_upload_errors.py -- T2197 (GlitchTip #214).

A link Baserow cannot fetch is the person's data, not a server fault. It used
to come back as 502 "Baserow upload-via-url error 400: {...JSON...}" -- a
GlitchTip issue on every bad paste and raw JSON in the toast. Pinned here:
known Baserow refusals map to a readable sentence (the route answers 422),
short enough for the callers' 80-character toast; anything else maps to None
(the route keeps its 502, because an unknown answer can still be ours).

Run: python3 backend/scripts/test_url_upload_errors.py
"""
import json
import os
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

_STRICT = os.environ.get("EDABLO_STRICT_IMPORTS") == "1"
try:
    from backend.router_files import url_upload_user_error, _URL_UPLOAD_USER_ERRORS, link_kind_refused
except Exception as e:                                  # noqa: BLE001
    print(f"{'FAIL' if _STRICT else 'SKIP'} test_url_upload_errors: backend import unavailable ({e})")
    sys.exit(1 if _STRICT else 0)

FAILS = []


def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        FAILS.append(name)


reach = json.dumps({"error": "ERROR_FILE_URL_COULD_NOT_BE_REACHED",
                    "detail": "The provided URL could not be reached."})
msg = url_upload_user_error(400, reach)
check("unreachable link -> readable sentence", bool(msg) and "ERROR_" not in msg and "{" not in msg)
check("invalid URL mapped", bool(url_upload_user_error(400, '{"error":"ERROR_INVALID_FILE_URL"}')))
check("too large mapped", bool(url_upload_user_error(413, '{"error":"ERROR_FILE_SIZE_TOO_LARGE"}')))
check("every message fits the 80-char toast", all(len(m) <= 80 for m in _URL_UPLOAD_USER_ERRORS.values()))
check("unknown 400 code -> None (stays 502)", url_upload_user_error(400, '{"error":"ERROR_SOMETHING_ELSE"}') is None)
check("5xx -> None even with a known code", url_upload_user_error(500, reach) is None)
check("non-JSON body -> None", url_upload_user_error(400, "<html>bad gateway</html>") is None)
check("JSON that is not an object -> None", url_upload_user_error(400, "[1, 2]") is None)
check("empty body -> None", url_upload_user_error(400, "") is None)

for u in ("https://x.test/a.html", "https://x.test/a.SVG", "https://x.test/feed.xml?page=2",
          "https://x.test/get?file=a.svg", "https://x.test/a.htm#top"):
    check(f"refused from a link: {u}", link_kind_refused(u))
for u in ("https://x.test/a.pdf", "https://x.test/photo.jpg?w=200", "https://x.test/", "https://example.com"):
    check(f"taken from a link: {u}", not link_kind_refused(u))
check("refused by the answer", link_kind_refused("https://x.test/d", {"mime_type": "image/svg+xml"}))
check("a picture answer is taken", not link_kind_refused("https://x.test/d", {"name": "a.png", "mime_type": "image/png"}))

print(f"\n{'FAIL' if FAILS else 'OK'} test_url_upload_errors ({len(FAILS)} failing)")
sys.exit(1 if FAILS else 0)
