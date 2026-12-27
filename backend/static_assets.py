# SPDX-License-Identifier: AGPL-3.0-or-later
"""static_assets.py -- the files of a frontend build under /panel/assets.

Everything Vite emits there carries a content hash in its filename
(index-<hash>.js, occt-import-js-<hash>.wasm, ...), so every build changes the URL --
safe to cache hard + immutable. Starlette's StaticFiles sets only etag/last-modified by
default, which left the 7.6 MB occt WASM doing a conditional round-trip on every
CAD-viewer open (T222).

T2647: the build leaves a brotli copy next to each file (frontend/scripts/precompress.cjs).
A browser that takes brotli gets that copy; the gzip layer in main.py and `encode` in
Caddy both leave an answer alone that already has a Content-Encoding. No copy, or a
browser without brotli: exactly as before.
"""
import mimetypes
import os

from fastapi.staticfiles import StaticFiles
from starlette.datastructures import Headers

FOREVER = "public, max-age=31536000, immutable"


def takes_brotli(accept_encoding: str) -> bool:
    """Does this Accept-Encoding header name `br` (and not with q=0)?"""
    for part in (accept_encoding or "").lower().split(","):
        name, *params = [p.strip() for p in part.split(";")]
        if name == "br":
            return not any(p.replace(" ", "") in ("q=0", "q=0.0", "q=0.00", "q=0.000") for p in params)
    return False


class BuildFiles(StaticFiles):
    async def get_response(self, path, scope):
        headers = Headers(scope=scope)
        brotli = False
        # A Range counts bytes of the plain file, so it is answered from the plain file.
        if not path.endswith(".br") and "range" not in headers and takes_brotli(headers.get("accept-encoding", "")):
            brotli = os.path.isfile(self.lookup_path(path + ".br")[0])
        response = await super().get_response(path + ".br" if brotli else path, scope)
        if response.status_code not in (200, 304):
            return response
        if response.status_code == 200:
            response.headers["Cache-Control"] = FOREVER
        if brotli:
            response.headers["Vary"] = "Accept-Encoding"
            if response.status_code == 200:
                response.headers["Content-Encoding"] = "br"
                kind = mimetypes.guess_type(path)[0] or "application/octet-stream"
                response.headers["Content-Type"] = kind + ("; charset=utf-8" if kind.startswith("text/") else "")
        return response
