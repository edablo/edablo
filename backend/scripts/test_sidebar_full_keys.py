#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_sidebar_full_keys.py -- T1350.
#
# POST /api/sidebar/config/full used to persist the request body verbatim, so a
# top-level key an OLD client once sent survived every later save AND rode through
# every publish into live and into versions/. Measured 2026-09-02 on sandbox: a key
# literally named "null" (a section id that stringified) holding a section for the
# page `x_t676cal`, which does not exist -- present in draft, in live and in 20 of
# the versions/ snapshots. Nothing in the pipeline had an opinion about it, so it was
# copied forward 22 times.
#
# The guard is a whitelist, and its risk is the opposite of the bug: a whitelist that
# forgets a key the client really sends would silently DROP a live setting on every
# save. So this test pins the whitelist to what the two writers actually send, by
# reading the FRONTEND sources -- not by restating the list.
#
# Pure stdlib, no DB, no network (see the standing requirement in test_upsert_form.py):
#   python3 backend/scripts/test_sidebar_full_keys.py
import ast, os, re, sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
BACKEND = os.path.join(ROOT, "backend", "router_sidebar.py")
WRITERS = [
    os.path.join(ROOT, "frontend", "src", "state", "sidebarEditStore.js"),
    os.path.join(ROOT, "frontend", "src", "components", "SidebarSetupModal.jsx"),
]

fails = []
def check(name, cond, detail=""):
    if not cond:
        fails.append(f"{name}{(' :: ' + detail) if detail else ''}")

src = open(BACKEND, encoding="utf-8").read()

# 1. the whitelist exists and is a literal tuple/list of plain strings
tree = ast.parse(src)
allowed = None
for node in ast.walk(tree):
    if isinstance(node, ast.Assign):
        for t in node.targets:
            if isinstance(t, ast.Name) and t.id == "_FULL_KEYS":
                allowed = [e.value for e in node.value.elts if isinstance(e, ast.Constant)]
check("_FULL_KEYS is a literal collection of strings", isinstance(allowed, list) and allowed,
      repr(allowed))

# 2. save_full_config actually filters by it (not just declares it)
fn = next((n for n in ast.walk(tree)
           if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == "save_full_config"), None)
check("save_full_config exists", fn is not None)
if fn is not None:
    body_src = ast.get_source_segment(src, fn) or ""
    check("save_full_config filters on _FULL_KEYS", "_FULL_KEYS" in body_src)
    # the filter must run BEFORE the write, or it guards nothing
    check("the filter runs before _write",
          "_FULL_KEYS" in body_src and body_src.index("_FULL_KEYS") < body_src.rindex("_write("))

# 3. every key the frontend writers send is allowed -- a forgotten one would be
#    silently dropped on every save, which is worse than the junk it removes.
# ⚠ ANCHORED ON THE PAYLOAD, NOT ON THE FUNCTION NAME. This used to search for
# the literal `saveSidebarFull({`, and T1782 renamed both call sites to
# `saveSidebarWithRev(` -- a rename that reads as pure tidying. The scan then
# found ZERO writers, `sent` was empty, and the gate reported every whitelisted
# key as "a key no writer sends": it went red for the opposite of the real
# reason, and a reader following the message would have DELETED the whitelist.
# A gate whose subject is a function name loses its subject to any refactor, so
# the subject is now the thing it is actually about -- a call whose payload
# carries `sections:`.
sent = set()
for w in WRITERS:
    t = open(w, encoding="utf-8").read()
    for m in re.finditer(r"[A-Za-z_][A-Za-z0-9_]*\(\{", t):
        end = t.find("});", m.start())
        if end == -1:
            continue
        chunk = t[m.start():end + 3]
        if "sections:" not in chunk:
            continue                      # not a full-config payload
        sent.update(re.findall(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*:", chunk, re.M))
check("found the writers' payload keys", len(sent) >= 5, repr(sorted(sent)))
# ⚠ AND STOP IF THERE ARE NONE. When the scan found zero writers, the two
# comparisons below still ran and `set(allowed) - sent` was EVERYTHING, so the
# gate announced "the whitelist has no key no writer sends" and listed all six
# -- a confident, actionable, WRONG instruction: follow it and you delete the
# whitelist. An empty subject set is a broken gate, not a finding about the
# code, and the difference has to be said before any verdict is derived from it.
if not sent:
    print("  (no writers found -- the checks below would compare against an "
          "empty set and accuse the whitelist; skipped on purpose)")
elif allowed:
    missing = sorted(sent - set(allowed))
    check("every key the client sends is whitelisted", not missing, "missing: " + repr(missing))
    # and nothing is whitelisted that no writer sends (dead permission)
    extra = sorted(set(allowed) - sent)
    check("the whitelist has no key no writer sends", not extra, "extra: " + repr(extra))

# 4. the shape the bug produced is rejected
if allowed:
    check("the observed junk key is not allowed", "null" not in allowed)

print(f"test_sidebar_full_keys: {4 + 4 - len(fails)} check(s) passed, {len(fails)} failed")
for f in fails:
    print("  FAIL: " + f)
sys.exit(1 if fails else 0)
