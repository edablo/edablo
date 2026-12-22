#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_geo_search_fallback.py -- T2330: /api/geo/search when the
Photon prefix helper hangs.

9.12 (tenant wingtip) photon.komoot.io timed out five times in two minutes
at 8 s each; the Location editor showed late or empty suggestions and the typed
address was lost. Nailed down here:

  * Photon is asked with a short timeout (<= 3 s), not the provider default;
  * a Photon failure sets a cooldown, so the next query does not pay it again;
  * an empty answer caused by a failed helper carries degraded=True (the editor
    says "suggestions unavailable, type and press Enter"), a genuine "no such
    address" does not;
  * the flat number ("24/10") is cut before ANY geocoder sees it, also on the
    Photon and street fallback paths, and normalized=True tells the editor to
    keep the typed text as the address.

T2336 (11.12, wingtip, GlitchTip 362): the PRIMARY provider timed out and the
search answered 502 "Geocoder unavailable". Nailed down here too:

  * the primary provider failing (timeout, connection error) gives 200 with
    results=[] and degraded=True, never an HTTPException; a cooldown follows;
  * a cached answer is still served during the cooldown;
  * /geo/reverse degrades the same way ({label: None, degraded: True});
  * the primary adapters ask with the short _PROVIDER_TIMEOUT, not 8 s;
  * a degradation logs no ERROR record (ERROR = a GlitchTip issue).

No network: the provider adapters are replaced by callables, the cache is a tmpdir.
    python3 backend/scripts/test_geo_search_fallback.py
"""
import os
import sys
import tempfile

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from backend.scripts.skip_policy import skip_import  # noqa: E402

try:
    import requests
    from backend import router_geo as rg
except Exception as e:   # noqa: BLE001 -- a missing dependency is a skip, not a failure
    skip_import("test_geo_search_fallback", e)

passed = failed = 0


def ok(label, cond, extra=''):
    global passed, failed
    passed += bool(cond)
    failed += (not cond)
    print(("PASS" if cond else "FAIL") + "  " + label + (("  => " + str(extra)) if (extra and not cond) else ""))


tmp = tempfile.mkdtemp(prefix="t2330geo_")
rg._CACHE_DIR = tmp
os.environ.pop("GEO_PROVIDER", None)

asked = {"nominatim": [], "photon": []}
mode = {"photon": "timeout", "nominatim_hits": {}}


def fake_nominatim(q, limit, key):
    asked["nominatim"].append(q)
    return mode["nominatim_hits"].get(q, [])


timeouts = []


def fake_get(provider, url, params, timeout=8):
    timeouts.append((provider, timeout))
    asked["photon"].append(params["q"])
    if mode["photon"] == "timeout":
        raise requests.ReadTimeout("simulated")
    return {"features": [{"geometry": {"coordinates": [14.56, 52.35]},
                          "properties": {"street": "Plac Zielony", "housenumber": "24", "city": "Testowo"}}]}


real_get = rg._get
rg._PROVIDERS["nominatim"]["search"] = fake_nominatim
rg._get = fake_get


def search(q):
    return rg.geo_search(q=q, limit=5, current={"tenant_id": "sandbox"})


# 1. Photon times out, nothing anywhere -> degraded, flat cut everywhere.
rg._down_until.clear()
r = search("Testowo, Plac Zielony 24/10")
ok("photon asked with a short timeout", timeouts and timeouts[-1] == ("photon", rg._PHOTON_TIMEOUT)
   and rg._PHOTON_TIMEOUT <= 3, timeouts)
ok("empty after a helper failure is degraded", r["degraded"] is True and r["results"] == [], r)
ok("no geocoder ever saw the flat number",
   all("24/10" not in q for q in asked["nominatim"] + asked["photon"]), asked)
ok("the street fallback was tried without the house number",
   "Testowo, Plac Zielony" in asked["nominatim"], asked["nominatim"])

# 2. Cooldown: the next query does not call Photon at all.
n_before = len(asked["photon"])
r = search("Testowo, Plac Zielony 25")
ok("cooldown skips the network call", len(asked["photon"]) == n_before, asked["photon"])
ok("...and still reports degraded", r["degraded"] is True, r)

# 3. Street fallback answers while Photon is down -> results, not degraded.
mode["nominatim_hits"]["Testowo, Ulica Testowa"] = [{"label": "Ulica Testowa, Testowo", "lat": 52.35, "lng": 14.56}]
r = search("Testowo, Ulica Testowa 7/3")
ok("street fallback fills the gap", len(r["results"]) == 1 and r["results"][0].get("approx"), r)
ok("results present -> not degraded", r["degraded"] is False, r)
ok("normalized, so the editor keeps the typed '7/3'", r["normalized"] is True, r)

# 4. Photon healthy again: prefix answer, flat cut, not degraded.
rg._down_until.clear()
mode["photon"] = "ok"
r = search("Testowo, Plac Zielony 24/10")
ok("photon answer comes through", len(r["results"]) == 1 and r["results"][0]["lat"] == 52.35, r)
ok("healthy path is not degraded", r["degraded"] is False, r)
ok("query sent was the flat-less one", r["query"] == "Testowo, Plac Zielony 24" and r["normalized"], r)

# 5. A genuine miss with every helper healthy is NOT degraded.
mode["photon"] = "ok"
rg._get = lambda provider, url, params, timeout=8: {"features": []}
r = search("Nieistniejaca 1, Nigdzie")
ok("genuine no-match is not degraded", r["degraded"] is False and r["results"] == [], r)

# ── T2336: the PRIMARY provider fails ──────────────────────────────────────
import logging  # noqa: E402


class _Rec(logging.Handler):
    def __init__(self):
        super().__init__(level=logging.DEBUG)
        self.records = []

    def emit(self, record):
        self.records.append(record)


rec = _Rec()
logging.getLogger().addHandler(rec)
logging.getLogger().setLevel(logging.DEBUG)

prim = {"mode": "timeout", "calls": 0}


def flaky_nominatim(q, limit, key):
    prim["calls"] += 1
    if prim["mode"] == "timeout":
        raise requests.ReadTimeout("simulated primary")
    if prim["mode"] == "conn":
        raise requests.ConnectionError("simulated primary")
    return [{"label": "Ulica Glowna 1, Testowo", "lat": 52.35, "lng": 14.56}]


rg._PROVIDERS["nominatim"]["search"] = flaky_nominatim
rg._get = lambda provider, url, params, timeout=8: {"features": []}   # Photon healthy, empty
rg._down_until.clear()
rec.records.clear()
try:
    r = search("Testowo, Ulica Glowna 1")
    raised = None
except Exception as e:   # noqa: BLE001 -- the assertion below is the point
    r, raised = None, e
ok("primary timeout raises nothing (was HTTPException 502)", raised is None, repr(raised))
ok("primary timeout -> results=[] and degraded=True",
   r and r["results"] == [] and r["degraded"] is True, r)
ok("primary timeout starts a cooldown", rg._down_until.get("nominatim", 0) > 0, rg._down_until)
ok("degradation logged below ERROR (no GlitchTip issue)",
   not [x for x in rec.records if x.levelno >= logging.ERROR],
   [(x.levelno, x.getMessage()) for x in rec.records])
ok("...but it IS logged (warning)",
   any(x.levelno == logging.WARNING and "geo_search" in x.getMessage() for x in rec.records),
   [x.getMessage() for x in rec.records])

n = prim["calls"]
r = search("Testowo, Ulica Glowna 2")
ok("cooldown: primary not asked over the network again", prim["calls"] == n, prim)
ok("cooldown answer is degraded too", r["degraded"] is True and r["results"] == [], r)

# A cached answer is still served during the cooldown.
rg._down_until.clear()
prim["mode"] = "ok"
r = search("Testowo, Ulica Glowna 1")
ok("healthy primary answers, not degraded", len(r["results"]) == 1 and r["degraded"] is False, r)
prim["mode"] = "conn"
r = search("Testowo, Ulica Glowna 9")
ok("connection error degrades as well", r["degraded"] is True and r["results"] == [], r)
n = prim["calls"]
r = search("Testowo, Ulica Glowna 1")
ok("cooldown serves the cached answer without the network",
   len(r["results"]) == 1 and r["degraded"] is False and prim["calls"] == n, (r, prim))

# Photon rescues a down primary: suggestions instead of nothing.
rg._down_until.clear()
prim["mode"] = "timeout"
rg._get = lambda provider, url, params, timeout=8: {"features": [
    {"geometry": {"coordinates": [14.5, 52.3]}, "properties": {"street": "Rynek", "city": "Testowo"}}]}
r = search("Testowo, Rynek")
ok("primary down, Photon answers -> results, not degraded",
   len(r["results"]) == 1 and r["degraded"] is False, r)

# /geo/reverse
rg._down_until.clear()
rev = {"mode": "timeout"}


def flaky_reverse(lat, lng, key):
    if rev["mode"] == "timeout":
        raise requests.ReadTimeout("simulated reverse")
    return "Plac Zielony 24, Testowo"


rg._PROVIDERS["nominatim"]["reverse"] = flaky_reverse
rec.records.clear()
try:
    rr = rg.geo_reverse(lat=52.111, lng=14.222, current={"tenant_id": "sandbox"})
    raised = None
except Exception as e:   # noqa: BLE001
    rr, raised = None, e
ok("reverse timeout raises nothing", raised is None, repr(raised))
ok("reverse timeout -> label None, degraded", rr == {"label": None, "degraded": True}, rr)
ok("reverse degradation logs no ERROR",
   not [x for x in rec.records if x.levelno >= logging.ERROR], [x.getMessage() for x in rec.records])
rg._down_until.clear()
rev["mode"] = "ok"
rr = rg.geo_reverse(lat=52.111, lng=14.222, current={"tenant_id": "sandbox"})
ok("degraded reverse was not cached; healthy answer comes through",
   rr == {"label": "Plac Zielony 24, Testowo"}, rr)

# The real adapters ask with the short primary timeout.
seen = []
rg._get = lambda provider, url, params, timeout=8: seen.append((provider, timeout)) or []
rg._nominatim_search("x y", 5, "")
rg._get = lambda provider, url, params, timeout=8: seen.append((provider, timeout)) or {}
rg._nominatim_reverse(1.0, 2.0, "")
rg._geoapify_search("x y", 5, "k")
rg._locationiq_reverse(1.0, 2.0, "k")
ok("adapters use _PROVIDER_TIMEOUT (< 8 s)",
   seen and all(t == rg._PROVIDER_TIMEOUT for _p, t in seen) and rg._PROVIDER_TIMEOUT < 8, seen)

# T2505: the answers follow the language of the panel; without one nothing changes.
got = []


class _Answer:
    raise_for_status = staticmethod(lambda: None)
    json = staticmethod(lambda: [])


rg._get = real_get
rg.pace = lambda *a, **k: 0
rg.requests.get = lambda url, params=None, timeout=0, headers=None: got.append((url, params, headers["Accept-Language"])) or _Answer()
rg._PROVIDERS["nominatim"]["search"] = rg._nominatim_search
rg._down_until.clear()
who = {"tenant_id": "sandbox"}
rg.geo_search(q="Berlin Allee", limit=5, lang="en", current=who)
ok("an English panel asks in English, Photon too", [g[2] for g in got] == ["en", "en"] and got[-1][1].get("lang") == "en", got)
got.clear()
rg.geo_search(q="Berlin Allee", limit=5, lang="pl", current=who)
ok("a Polish panel asks as before, and never gets the English answer from the cache",
   [g[2] for g in got] == ["pl,en", "pl,en"] and got[-1][1].get("lang") == "default", got)
got.clear()
rg.geo_search(q="Berlin Allee", limit=5, current=who)
ok("no language = the server's own, from the same cache", got == [], got)
rg.geo_search(q="Berlin Weg", limit=5, lang="xx' OR", current=who)
ok("an unknown language is ignored", got and got[0][2] == rg.LANG, got)
got.clear()
os.environ["GEO_LANGUAGE"] = "fr"
rg.geo_search(q="Berlin Platz", limit=5, lang="en", current=who)
ok("GEO_LANGUAGE of the operator wins", got and got[0][2] == rg.LANG, got)
del os.environ["GEO_LANGUAGE"]

print("\n%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
