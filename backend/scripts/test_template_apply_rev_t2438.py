#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_template_apply_rev_t2438.py -- T2438 (Gemini audit part 27).
#
# POST /api/templates/{id}/apply without addToMenu REPLACES an existing draft
# page. It used to write the file straight over the old one: no revision check,
# no .history copy, so a stale tab or a second designer lost a page in silence.
# Now it follows the page save's rules (router_pageconfig, T1767):
#   A. a first write creates the page and stamps a revision;
#   B. a second write over it keeps the old file in .history/<pageId>/ and
#      bumps the revision;
#   C. a write based on a revision the page has moved past is 409 and the file
#      is left as it was;
#   D. no _rev at all still writes (the T1025 rule: staleness cannot be proven),
#      with the .history copy;
#   E. a designer token never reaches these routes: neither template route is on
#      personal_tokens' designer allowlist (refused in deps, before the route).
# Pure: template catalogue, mapping validation and render are stubbed; the
# files go to a temporary directory.
#
#   python3 backend/scripts/test_template_apply_rev_t2438.py
import json
import os
import sys
import time
import tempfile

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from fastapi import HTTPException  # noqa: E402

from backend import router_templates as rt  # noqa: E402
from backend import personal_tokens as pt  # noqa: E402

FAILS = []


def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        FAILS.append(name)


TMP = tempfile.mkdtemp(prefix="t2438tpl_")
rt._require_designer = lambda user: None
rt.load_template = lambda tid: {"id": tid, "label": "T"}
rt.localized = lambda tpl, lang: tpl
rt.validate_mapping = lambda *a, **k: []
rt.people_map.mapping_for = lambda tid: {}
N = {"v": 0}


def render(tpl, mapping, field_models=None):
    N["v"] += 1
    return {"_v": 3, "views": [{"id": "v", "label": "Main", "n": N["v"]}]}


rt.render = render
rt.validate_page_config = lambda cfg: []
rt.page_configs_dir = lambda tenant_id, ns: TMP
USER = {"tenant_id": "sandbox", "session": {"login": "o@x"}}
PATH = os.path.join(TMP, "x_t2438tpl.json")
HIST = os.path.join(TMP, ".history", "x_t2438tpl")


def apply(**extra):
    time.sleep(0.002)   # a .history file is named by the millisecond; two writes in one are one file
    body = dict({"pageId": "x_t2438tpl", "mapping": {"tables": {}}}, **extra)
    try:
        rt.apply_template("tpl", body, user=USER)
        return 200
    except HTTPException as e:
        return e.status_code


def stored():
    with open(PATH) as f:
        return json.load(f)


def hist_count():
    return len([e for e in os.listdir(HIST) if e.endswith(".json")]) if os.path.isdir(HIST) else 0


check("A. first write -> 200", apply() == 200)
r1 = stored().get("_rev")
check("A. revision stamped", r1 is not None)
check("B. second write on the current rev -> 200", apply(_rev=r1) == 200)
check("B. old file kept in .history", hist_count() == 1)
r2 = stored().get("_rev")
check("B. revision bumped", r2 is not None and r2 != r1)
before = stored()
check("C. write on a revision the page moved past -> 409", apply(_rev=r1) == 409)
check("C. file unchanged after the refusal", stored() == before)
check("D. no _rev -> still written (T1025)", apply() == 200)
check("D. ... with a .history copy", hist_count() == 2)
for m, p in (("POST", "/api/templates/tpl_crm/apply"), ("POST", "/api/templates/sample-data/remove"),
             ("POST", "/api/templates/app/crm/apply")):
    check("E. designer token cannot reach %s %s" % (m, p), not pt.path_allowed(m, p, "designer"))

import shutil  # noqa: E402
shutil.rmtree(TMP, ignore_errors=True)
print(f"\n{'OK' if not FAILS else 'FAILED'}: {len(FAILS)} failure(s)")
sys.exit(1 if FAILS else 0)
