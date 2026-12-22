#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_map_tiles.py -- T2282: the satellite tile proxy.
#
# Offline: Google is replaced by a fake transport, so this runs in CI without a
# key and without network. What it pins down:
#   1. feature-off: no key -> /map/layers says satellite:false, tiles and
#      viewport answer 404 (the frontend hides the option; nothing breaks);
#   2. the key never leaves the server: absent from every response body/header;
#   3. the session is created once, reused, and renewed before expiry;
#   4. a session Google retired early (403) is renewed once and retried;
#   5. tile range checks; a HOLE in Google's coverage (404 while the parent
#      exists, measured in central Warsaw) is filled from the parent's quarter,
#      and no imagery at any level gives a transparent tile, never an error;
#   6. Google's Cache-Control is passed through (no caching of our own);
#   7. the per-tenant/day counter;
#   8. maxZoomRects -> the highest zoom with imagery in the view;
#   9. the outbound adapter binds IPv4 (the key is restricted to the IPv4 address).
import os
import sys
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

PASS = FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("  ok  " + name)
    else:
        FAIL += 1
        print("FAIL  " + name + (("\n      " + str(detail)) if detail else ""))


from fastapi import FastAPI                     # noqa: E402
from fastapi.testclient import TestClient       # noqa: E402

from backend import router_map_tiles as M       # noqa: E402
from backend.deps import get_current_user       # noqa: E402

KEY = "TESTKEY_do_not_leak_123"


class FakeResp:
    def __init__(self, status=200, json_body=None, content=b"", headers=None, text=""):
        self.status_code = status
        self._json = json_body
        self.content = content
        self.headers = headers or {}
        self.text = text

    def json(self):
        return self._json


class FakeHttp:
    def __init__(self):
        self.sessions_made = 0
        self.tile_calls = []
        self.tile_status = []      # queue of statuses for the next tile calls
        self.tile_body = None
        self.expiry = time.time() + 14 * 86400

    def post(self, url, params=None, json=None, timeout=None):
        assert url.endswith("/v1/createSession")
        self.sessions_made += 1
        return FakeResp(200, {"session": "S%d" % self.sessions_made, "expiry": str(int(self.expiry)),
                              "tileWidth": 256, "imageFormat": "jpeg"})

    def get(self, url, params=None, timeout=None):
        if "/v1/2dtiles/" in url:
            self.tile_calls.append((url, dict(params)))
            st = self.tile_status.pop(0) if self.tile_status else 200
            return FakeResp(st, content=(self.tile_body or b"JPEGDATA") if st == 200 else b"",
                            headers={"Content-Type": "image/jpeg",
                                     "Cache-Control": "private, max-age=86400"})
        if "/tile/v1/viewport" in url:
            return FakeResp(200, {"copyright": "Imagery (c)2026 Maxar",
                                  "maxZoomRects": [
                                      {"maxZoom": 19, "north": 90, "south": -90, "east": 180, "west": -180},
                                      {"maxZoom": 21, "north": 52.5, "south": 52.2, "east": 14.8, "west": 14.4},
                                      {"maxZoom": 22, "north": 10, "south": 9, "east": 10, "west": 9}]})
        raise AssertionError(url)


def fresh():
    fake = FakeHttp()
    M._http = fake
    M._sessions.clear()
    M._counts.clear()
    M._vp_cache.clear()
    M._verdicts.clear()
    return fake


app = FastAPI()
app.include_router(M.router, prefix="/api")
app.dependency_overrides[get_current_user] = lambda: {"tenant_id": "sandbox", "user": "t"}
c = TestClient(app)

print("[1] feature off")
os.environ.pop(M.ENV_KEY, None)
fresh()
r = c.get("/api/map/layers")
check("layers says satellite:false", r.status_code == 200 and r.json()["satellite"] is False, r.text)
check("tile 404 without key", c.get("/api/map/tiles/satellite/1/0/0").status_code == 404)
check("viewport 404 without key",
      c.get("/api/map/viewport/satellite?zoom=3&north=1&south=0&east=1&west=0").status_code == 404)

print("[2..6] feature on")
os.environ[M.ENV_KEY] = KEY
fake = fresh()
r = c.get("/api/map/layers")
check("layers says satellite:true with both variants",
      r.json()["satellite"] is True and set(r.json()["variants"]) == {"satellite", "hybrid"}, r.text)
r = c.get("/api/map/tiles/satellite/18/141200/84300")
check("tile 200 passes the bytes", r.status_code == 200 and r.content == b"JPEGDATA", r.status_code)
check("Google Cache-Control passed through", r.headers.get("cache-control") == "private, max-age=86400",
      r.headers.get("cache-control"))
check("key absent from the response", KEY not in r.text and all(KEY not in v for v in r.headers.values()))
check("key sent to Google as a param, not in the path",
      fake.tile_calls[-1][1].get("key") == KEY and KEY not in fake.tile_calls[-1][0])
c.get("/api/map/tiles/satellite/18/141201/84300")
check("session reused across tiles", fake.sessions_made == 1, fake.sessions_made)
c.get("/api/map/tiles/hybrid/18/141201/84300")
check("each variant has its own session", fake.sessions_made == 2, fake.sessions_made)

M._sessions["satellite"]["expiry"] = time.time() + 60    # inside the renew margin
c.get("/api/map/tiles/satellite/18/141202/84300")
check("session renewed before expiry", fake.sessions_made == 3, fake.sessions_made)

fake.tile_status = [403, 200]
r = c.get("/api/map/tiles/satellite/18/141203/84300")
check("403 -> new session, one retry, 200", r.status_code == 200 and fake.sessions_made == 4,
      (r.status_code, fake.sessions_made))

from io import BytesIO                                   # noqa: E402
from PIL import Image                                    # noqa: E402
# A parent whose four quadrants have four colours, so the crop is checkable.
par = Image.new("RGB", (256, 256))
for i, col in enumerate([(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0)]):
    par.paste(col, ((i % 2) * 128, (i // 2) * 128, (i % 2) * 128 + 128, (i // 2) * 128 + 128))
buf = BytesIO(); par.save(buf, "JPEG", quality=95)
fake.tile_body = buf.getvalue()
fake.tile_status = [404, 200]                  # tile missing, parent present
before = len(fake.tile_calls)
r = c.get("/api/map/tiles/satellite/15/18295/10790")   # x odd, y even -> top-right quadrant
check("hole -> 200 from the parent", r.status_code == 200 and r.headers["content-type"] == "image/jpeg", r.status_code)
check("parent asked at z-1 with x>>1, y>>1", fake.tile_calls[-1][0].endswith("/14/9147/5395"), fake.tile_calls[-1][0])
im = Image.open(BytesIO(r.content)).convert("RGB")
px = im.getpixel((128, 128))
check("the right quadrant, scaled to 256", im.size == (256, 256) and px[1] > 200 and px[0] < 60 and px[2] < 60, (im.size, px))
check("two upstream calls for one hole", len(fake.tile_calls) - before == 2)
fake.tile_body = None
fake.tile_status = [404, 404, 404, 404]
r = c.get("/api/map/tiles/satellite/22/0/0")
check("no imagery at any level -> transparent PNG, not an error",
      r.status_code == 200 and r.headers["content-type"] == "image/png" and r.content == M._EMPTY_PNG, r.status_code)
check("x out of range -> 400", c.get("/api/map/tiles/satellite/2/4/0").status_code == 400)
check("z above the ceiling -> 400", c.get("/api/map/tiles/satellite/23/0/0").status_code == 400)
check("unknown variant -> 404", c.get("/api/map/tiles/roadmap/1/0/0").status_code == 404)

print("[7] counter")
fresh()
for _ in range(3):
    c.get("/api/map/tiles/satellite/3/1/1")
check("3 tiles counted for sandbox today", sum(v for (t, _d), v in M._counts.items() if t == "sandbox") == 3,
      M._counts)
fake = fresh()
fake.tile_status = [404, 404, 404, 404]
c.get("/api/map/tiles/satellite/3/1/1")
check("404 answers are not counted", not M._counts, M._counts)

import contextlib, io                                   # noqa: E402,E401
# T2284: the journal keeps what is printed; log.info never got there.
def usage_printed(name, call):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        call()
    check("usage line printed for the first tile (%s)" % name,
          "[map_tiles] usage tenant=sandbox" in out.getvalue() and "tiles=1" in out.getvalue(), out.getvalue())


fresh()
usage_printed("google", lambda: c.get("/api/map/tiles/satellite/3/1/1"))
fresh()
real = (M.provider, M.map_esri.get_tile)
M.provider = lambda: ("esri", "ESRI_test_key")
M.map_esri.get_tile = lambda *a: (b"ESRI", "image/jpeg", "private, max-age=60")
usage_printed("esri", lambda: M.fetch_tile("satellite", 3, 1, 1, tenant="sandbox"))
M.provider, M.map_esri.get_tile = real

print("[8] viewport / maxZoom")
fresh()
r = c.get("/api/map/viewport/satellite?zoom=18&north=52.36&south=52.34&east=14.55&west=14.52")
check("viewport returns the copyright", r.json().get("copyright") == "Imagery (c)2026 Maxar", r.text)
check("maxZoom = best rect intersecting the view (21, not the far-away 22)", r.json().get("maxZoom") == 21, r.text)
check("rect outside the view ignored", M.max_zoom_for([{"maxZoom": 22, "north": 10, "south": 9, "east": 10, "west": 9}],
                                                      52.36, 52.34, 14.55, 14.52) is None)
check("antimeridian rect counts", M.max_zoom_for([{"maxZoom": 20, "north": 10, "south": -10, "east": -170, "west": 170}],
                                                 5, 0, 179, 175) == 20)
check("malformed rect skipped", M.max_zoom_for([{"north": 1}], 1, 0, 1, 0) is None)

print("[9] IPv4 binding")
a = M._IPv4Adapter()
check("pool manager binds 0.0.0.0", a.poolmanager.connection_pool_kw.get("source_address") == ("0.0.0.0", 0),
      a.poolmanager.connection_pool_kw)

print("\n%d passed, %d failed" % (PASS, FAIL))
sys.exit(1 if FAIL else 0)
