#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_templates_route.py -- T1542: the apply endpoint checks
WHO is asking and WHOSE table it was handed, before it validates or writes.
    python3 backend/scripts/test_templates_route.py

Structural (pure text, no server): the properties below are about the ORDER and
PRESENCE of guards, which is what a later edit would quietly disturb.

WHY THE TENANT GUARD IS NOT OPTIONAL HERE. The mapping arrives from the client by
construction -- a designer picks the tables in a dropdown -- so nothing stops a
request naming a table id belonging to ANOTHER tenant. Without require_table_in_tenant
the template would render a page pointed at it, and the page would then read it
through the ordinary data path. The guard must run for EVERY mapped table and it
must run BEFORE validation, because validate_mapping reads that table's field
catalogue: asking "does this table have a single-select" about a table from
another tenant is already the leak.
"""
import os, sys
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
SRC = os.path.join(ROOT, "backend", "router_templates.py")

passed = failed = 0
def ok(label, cond, extra=''):
    global passed, failed
    passed += bool(cond); failed += (not cond)
    print(("PASS" if cond else "FAIL") + "  " + label + (("  => " + str(extra)) if (extra and not cond) else ""))

src = open(SRC, encoding="utf-8").read()
# T2294: bounded to the function -- the app-template routes below it list the
# picker catalogue for the gallery, which is not apply_template inheriting it.
apply_src = src[src.index("def apply_template("):src.index("def _lang(")]
code = "\n".join(l for l in apply_src.split("\n") if not l.strip().startswith("#"))

print("== who may ask ==")
ok("both routes require the designer capability",
   src.count("_require_designer(user)") >= 2, src.count("_require_designer(user)"))
ok("the gate is the CAPABILITY, not 'is owner' (T63)", "can_design" in src and "== 'owner'" not in src)

print("\n== whose table ==")
ok("every mapped table goes through require_table_in_tenant", "require_table_in_tenant(" in code)
i_guard = code.index("require_table_in_tenant(")
ok("...inside the loop over the mapping's tables",
   code.index("for key, tid in tables.items()") < i_guard)
ok("...BEFORE validate_mapping reads its field catalogue",
   i_guard < code.index("validate_mapping("))
ok("...and before anything is written",
   i_guard < code.index("write_json_atomic("))
ok("a non-numeric table id is refused rather than coerced", "Invalid table id" in code)

print("\n== what is written, and where ==")
ok("refusal carries the LIST of problems, not just the first",
   "'problems': problems" in code)
ok("refusal is 422 (the mapping is unusable, not the request malformed)",
   "status_code=422" in code)
ok("the page id is sanitised before it becomes a file name",
   "isalnum()" in code and "Invalid pageId" in code)
ok("the config is schema-validated before it lands", 
   code.index("validate_page_config(") < code.index("write_json_atomic("))
ok("an invalid rendered config is OUR bug -> 500, not a silent page",
   "status_code=500" in code)
ok("writes go to the DRAFT namespace (live is published-only, T58)",
   "NS_DRAFT" in code and "NS_LIVE" not in code)
ok("pageId is stamped on the config (the save path's identity guard)",
   "cfg['pageId']" in code)

print("\n== the catalogue route leaks nothing extra ==")
list_src = src[src.index("def list_templates("):src.index("def apply_template(")]
ok("listing returns the catalogue helper, not raw files", "picker_catalog()" in list_src)
# T2090: the picker's list hides ai_only templates; apply must NOT inherit that
# filter -- the AI builder applies those templates by id (proposal.py allows it).
# T2294: bounded to the function -- the app-template routes below it list the
# picker catalogue for the gallery, which is not apply_template inheriting it.
apply_src = src[src.index("def apply_template("):src.index("def _lang(")]
ok("apply does not filter by picker visibility", "picker_catalog" not in apply_src and "visibility" not in apply_src)
ok("listing does not read pageConfig bodies", "pageConfig" not in list_src)

print("\n== T2296: the public app-apply route carries no test switch ==")
import re as _re
app_src = src[src.index("def apply_app_template("):]
app_src = app_src[:app_src.index("\n@router.")]
code_only = "\n".join(l for l in app_src.splitlines() if not l.strip().startswith(("#", "`")))
ok("apply_app_template never reads failAfter / fail_after",
   not _re.search(r"body\.get\(['\"]fail|fail_after\s*=", code_only))
print("\n%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
