#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2404 / T2406 / T2410: caps answer with a clear refusal, and the cleanups really clean.
No database, no network.  python3 backend/scripts/test_limits_t2404.py"""
import asyncio, os, subprocess, sys, tempfile, threading

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)
from fastapi import HTTPException

FAIL = []
def ok(label, cond, extra=""):
    print(("PASS  " if cond else "FAIL  ") + label + ("" if cond else "  => " + str(extra)))
    if not cond: FAIL.append(label)

def status(fn, *a, **k):
    try:
        fn(*a, **k); return 200
    except HTTPException as e:
        return e.status_code

CUR = {"tenant_id": "t", "session": {"login": "ann"}}

# ── ui-prefs ─────────────────────────────────────────────────────────────────
from backend import router_ui_prefs as rp, ui_prefs
ui_prefs.get_all = lambda t, l: {f"k{i}": 1 for i in range(rp.MAX_KEYS)}
ui_prefs.set_pref = lambda *a: True
ok("ui-prefs: key of 129 characters -> 422", status(rp.put_pref, "x" * 129, rp.PrefIn(value=1), CUR) == 422)
ok("ui-prefs: 40 KB value -> 413", status(rp.put_pref, "a", rp.PrefIn(value="x" * 40000), CUR) == 413)
ok("ui-prefs: 201st key -> 422", status(rp.put_pref, "new", rp.PrefIn(value=1), CUR) == 422)
ok("ui-prefs: an existing key can still be changed at the limit", status(rp.put_pref, "k1", rp.PrefIn(value=2), CUR) == 200)

# ── notification prefs ───────────────────────────────────────────────────────
from backend import router_notifications as rn, notif_email
notif_email.set_prefs = lambda *a, **k: {}
ok("muted kinds: 21 -> 422", status(rn.put_prefs, rn.PrefsIn(muted_kinds=[f"k{i}" for i in range(21)]), CUR) == 422)
ok("muted kinds: 20 pass", status(rn.put_prefs, rn.PrefsIn(muted_kinds=[f"k{i}" for i in range(20)]), CUR) == 200)

# ── aggregate caps ───────────────────────────────────────────────────────────
from backend import router_aggregate as ra
from backend.tenant_ids import row_ids
ok("scopeRowIds above the cap -> 422", status(row_ids, list(range(ra.MAX_SCOPE_ROWS + 1)), ra.MAX_SCOPE_ROWS) == 422)
ok("cap is above the biggest LIVE table (34,308 rows)", ra.MAX_SCOPE_ROWS > 34308 * 5)
ok("aggregation cap is above the widest LIVE table (248 fields)", ra.MAX_AGGREGATIONS > 248 * 3)

# ── sse ──────────────────────────────────────────────────────────────────────
from backend import sse
async def first_chunk(pid):
    g = sse.event_stream(pid, [], asyncio.Queue())
    return await g.__anext__()
chunk = asyncio.run(first_chunk('a"b\nevent: x'))
ok("page id with quote and newline stays inside one JSON frame", chunk.count("\n") == 3 and "\\n" in chunk and chunk.endswith("\n\n"), repr(chunk))
q = sse.register("p1", ["7"], "t"); sse.unregister("p1", ["7"], q, "t")
ok("unregister leaves no empty keys", ("t", "p1") not in sse._subscribers and "7" not in sse._table_pages)

# ── atomic bytes ─────────────────────────────────────────────────────────────
from backend.atomic_json import write_bytes_atomic
d = tempfile.mkdtemp(); p = os.path.join(d, "x.jpg"); errs = []
def w(i):
    try:
        for _ in range(50): write_bytes_atomic(p, bytes([i]) * 4096)
    except Exception as e: errs.append(repr(e))
ts = [threading.Thread(target=w, args=(i,)) for i in range(8)]
[t.start() for t in ts]; [t.join() for t in ts]
data = open(p, "rb").read()
ok("8 writers of one file: no error, never a mix", not errs and len(set(data)) == 1 and len(data) == 4096, errs[:2])
ok("no temp files left", os.listdir(d) == ["x.jpg"], os.listdir(d))

# ── thumbnails ───────────────────────────────────────────────────────────────
from backend import router_thumbnail as th
from backend.router_thumbnail import _ThumbCapture, capture_thumbnail
th._check_thumb_token = lambda *a, **k: None
img = "data:image/jpeg;base64,/9j/4AAQSkZJRg=="
ok("capture of a .pdf name -> 400", status(capture_thumbnail, _ThumbCapture(name="abcdefghijkl_0123456789.pdf", image=img), CUR) == 400)
th._CACHE = tempfile.mkdtemp()
import base64
good = "data:image/jpeg;base64," + base64.b64encode(b"\xff\xd8\xff" + b"0" * 20).decode()
r1 = capture_thumbnail(_ThumbCapture(name="abcdefghijkl_0123456789.step", image=good), CUR)
r2 = capture_thumbnail(_ThumbCapture(name="abcdefghijkl_0123456789.step", image=good), CUR)
ok("first capture stored, second kept", r1.get("ok") and not r1.get("kept") and r2.get("kept"), (r1, r2))

# ── pdf slots ────────────────────────────────────────────────────────────────
from backend import router_pdf
gens = [router_pdf._pdf_slot(CUR) for _ in range(2)]
[next(g) for g in gens]
third = router_pdf._pdf_slot(CUR)
ok("third export of one person at once -> 429", status(next, third) == 429)
[g.close() for g in gens]
ok("slots are free after the exports end", status(next, router_pdf._pdf_slot(CUR)) == 200)

# ── map tiles ────────────────────────────────────────────────────────────────
from backend import router_map_tiles as mt
mt._counts.clear()
mt.imagery_ok = lambda: True   # T2470: /map/layers asks the provider; no network here
for _ in range(mt.TILES_PER_TENANT_PER_DAY): mt.count_tile("t")
os.environ["GOOGLE_MAP_TILES_API_KEY"] = "x"
ok("tenant at its daily cap -> 429 with a message", status(mt.map_tile, "satellite", 3, 1, 1, CUR) == 429)
ok("/map/layers says capped", mt.map_layers(CUR)["capped"] is True)
mt._counts.clear()

# ── view-as ──────────────────────────────────────────────────────────────────
from backend import router_system as rs
class Req:  # minimal request
    def __init__(self, site): self.headers = {"sec-fetch-site": site} if site else {}
ok("GET set-view-as from another site -> 403", status(rs._view_as_from_get, "role1", "", Req("cross-site"), CUR) == 403)
ok("GET set-view-as typed into the address bar (none) -> 403", status(rs._view_as_from_get, "role1", "", Req("none"), CUR) == 403)

# ── cad converter range ──────────────────────────────────────────────────────
r = subprocess.run([sys.executable, os.path.join(ROOT, "backend/scripts/cad_step_to_glb.py"), "a", "b", "0.0001", "0.3"],
                   capture_output=True)
ok("deflection 0.0001 mm is refused before OCP loads", r.returncode == 2 and b"out of range" in r.stderr, r.stderr[:100])

print(f"\n{'FAIL' if FAIL else 'OK'}: {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
