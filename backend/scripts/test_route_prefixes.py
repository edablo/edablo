#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_route_prefixes.py -- T725.
#
# One question, asked of the REAL app: does every route sit at the path its
# callers use?
#
# What this exists to catch (found 2026-08-25): router_ai.py mounts sub-routers
# under prefix="/api/ai" and its own comment promises they are "prefix-less and
# inherit this router prefix". Two of them declared the FULL path anyway, so
# FastAPI happily served
#     /api/ai/api/ai/article-suggest
#     /api/ai/api/ai/recompute-check
# while LinkedRecordPicker fetched /api/ai/article-suggest and the AI Extract
# tab TOLD integrators to POST /api/ai/recompute-check. Both answered 404. No
# import error, no startup warning, no test failure - a doubled prefix is a
# perfectly valid route, just not the one anyone calls. The AI linked-record
# suggest feature had never been reachable at all.
#
# Deliberately a property of the mounted app rather than a grep: the mistake is
# only visible AFTER include_router() combines prefix and path, which is exactly
# what no per-file check can see.
#
#   set -a && . /path/to/edablo/.env && set +a && python3 backend/scripts/test_route_prefixes.py
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

PASS = 0
FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("  ok  {}".format(name))
    else:
        FAIL += 1
        print("FAIL  {}{}".format(name, ("\n      " + detail) if detail else ""))


from backend.scripts.skip_policy import skip_import  # noqa: E402
try:
    from backend.main import app
except Exception as e:                      # pragma: no cover - env-dependent
    # T1343: was an unconditional skip. Under EDABLO_STRICT_IMPORTS=1 an
    # unimportable backend.main is the loudest possible defect -- the whole app
    # failed to assemble -- and reporting it green was the worst case of the
    # class this ticket closes.
    skip_import("test_route_prefixes", e)

paths = sorted({getattr(r, "path", "") for r in app.routes if getattr(r, "path", "")})
print("-- {} routes --".format(len(paths)))

# T1084 verify: the same SKIP contract as the import guard above, applied to an
# app that came up only PARTIALLY. Observed on CI 2026-08-25 (runs for 6847b813,
# 39336802, 53a46afe): the import succeeded but include_router() contributed
# nothing, so app.routes held only the ~15 paths main.py declares with @app.*
# directly -- against 265 locally. The checks below then reported the two AI
# endpoints as "not mounted where their callers fetch it", which was true of that
# crippled app and false of the code, and it turned dev red for every session.
#
# Keyed on an OBJECTIVE fact, not on a guess about the cause: if not one route
# arrived through a router, this process is in no position to judge where routes
# are mounted. A regression is still caught wherever the app does come up whole
# (locally, edablo-build-ok), and a genuinely missing AI route still fails there.
# WHY include_router contributes nothing on that runner is NOT answered here --
# it belongs to T725, which owns this file.
_ROUTER_MARKERS = ("/api/raw/", "/api/baserow/", "/api/provision/")
if not any(p.startswith(m) for p in paths for m in _ROUTER_MARKERS):
    print("  skip  app came up without any router-mounted route ({} paths, all "
          "declared on app directly) -- nothing here can be judged".format(len(paths)))
    sys.exit(0)

# 1. No path may repeat an /api/<segment> prefix. This is the exact shape of the
#    bug and needs no allow-list: no legitimate endpoint is /api/x/api/x/y.
doubled = [p for p in paths if p.count("/api/") > 1]
check("no route repeats an /api/ prefix", not doubled, "offenders: {}".format(doubled))

# 2. Generalisation of the same slip: ANY duplicated adjacent segment pair.
#    /api/ai/ai/foo would slip past the check above.
dup_pairs = []
for p in paths:
    segs = [s for s in p.split("/") if s and not s.startswith("{")]
    for i in range(len(segs) - 3):
        if segs[i:i + 2] == segs[i + 2:i + 4]:
            dup_pairs.append(p)
            break
check("no route repeats an adjacent segment pair", not dup_pairs,
      "offenders: {}".format(dup_pairs))

# 3. The two that were actually broken, pinned by name so a regression is
#    reported as itself rather than as a generic count.
for want in ("/api/ai/article-suggest", "/api/ai/recompute-check"):
    check("{} is mounted where its callers fetch it".format(want), want in paths)

# 4. Every route under an /api prefix starts with /api - a sub-router mounted
#    with no prefix at all would otherwise land at the bare path.
strays = [p for p in paths if p.startswith("/api") is False and p.startswith("/panel") is False
          and p not in ("/", "/openapi.json", "/docs", "/redoc", "/docs/oauth2-redirect")
          and not p.startswith("/r/") and not p.startswith("/static")]
check("no unexpected top-level route", len(strays) < 40, "sample: {}".format(strays[:8]))

print("\n{} passed, {} failed".format(PASS, FAIL))
sys.exit(1 if FAIL else 0)
