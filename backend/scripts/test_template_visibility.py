#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2090 / T2294: a template can be kept OUT of the gallery and stay appliable.

HISTORY, because the two tickets pull in opposite directions and the next reader
will meet both. T2090 (the maintainer, 2026-10-29) marked three industry page templates
`"visibility": "ai_only"` -- Catering deliveries, Service tickets, Warehouse
stock -- so only the AI builder could propose them until the pilot. T2294
(2026-11-28) ships the template gallery and names all six page templates as
part of it, along with app templates for the same three industries, which
reuse exactly those pages. So the three files no longer carry the flag.

THE MECHANISM STAYS, and this test now guards it with a template of its own
instead of those three: the next template that must be AI-only needs the same
two halves to hold together, and each half alone looks finished --

  * hidden -- page_templates.picker_catalog(), which the gallery lists, does
    not contain it (server-side, not a UI filter);
  * still appliable -- load_catalog() and load_template() still see it, so
    POST /api/templates/{id}/apply and the AI docs keep working. A filter that
    also reached load_template would turn the AI's template.apply into a 404
    without any test of the picker noticing.

And the guard against the quiet failure of a flag: a misspelt value ("ai-only",
"AI_ONLY") would not match and the template would SHOW in every customer's
gallery. Every visibility value in the shipped files must be one this module
knows.

Pure stdlib. Run: python3 backend/scripts/test_template_visibility.py
"""
import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from backend import page_templates as pt   # noqa: E402

KNOWN = {"all"} | pt.PICKER_HIDDEN
SHIPPED = {"catering-dostawy", "magazyn-stany", "panel-pracownika",
           "pulpit-wlasciciela", "serwis-zgloszenia", "zlecenia",
           "rentals", "appointments"}

passed = failed = 0


def ok(name, cond, detail=None):
    global passed, failed
    if cond:
        passed += 1
        print("PASS " + name)
    else:
        failed += 1
        print("FAIL " + name + ("" if detail is None else "  -> %s" % (detail,)))


# ---- the shipped catalogue (T2294: all six are in the gallery) --------------
picker = {t["id"] for t in pt.picker_catalog()}
ok("T2294: every shipped page template is offered in the gallery", SHIPPED <= picker, sorted(SHIPPED - picker))
bad = []
for name in sorted(os.listdir(pt.TEMPLATES_DIR)):
    if name.endswith(".json"):
        with open(os.path.join(pt.TEMPLATES_DIR, name), encoding="utf-8") as f:
            v = json.load(f).get("visibility", "all")
        if v not in KNOWN:
            bad.append("%s: %r" % (name, v))
ok("every visibility value is known (a typo would show the template to customers)", not bad, bad)

# ---- the mechanism, on a template of our own -------------------------------
real_dir = pt.TEMPLATES_DIR
tmp = tempfile.mkdtemp(prefix="tplvis_")
try:
    for name in ("zlecenia.json",):
        shutil.copy(os.path.join(real_dir, name), os.path.join(tmp, name))
    hidden = json.load(open(os.path.join(real_dir, "zlecenia.json"), encoding="utf-8"))
    hidden["id"] = "only-for-ai"
    hidden["visibility"] = "ai_only"
    json.dump(hidden, open(os.path.join(tmp, "only-for-ai.json"), "w", encoding="utf-8"))
    pt.TEMPLATES_DIR = tmp
    full = {t["id"] for t in pt.load_catalog()}
    shown = {t["id"] for t in pt.picker_catalog()}
    ok("an ai_only template is in the full catalogue", "only-for-ai" in full, sorted(full))
    ok("...and NOT in the gallery's catalogue", "only-for-ai" not in shown, sorted(shown))
    ok("...while the others still are (a vacuous filter would pass the line above)", shown == {"zlecenia"}, sorted(shown))
    ok("...and load_template still returns it (apply and the AI path)", bool(pt.load_template("only-for-ai")))
    ok("the localized gallery catalogue hides it too", "only-for-ai" not in {t["id"] for t in pt.picker_catalog("pl")})
finally:
    pt.TEMPLATES_DIR = real_dir
    shutil.rmtree(tmp, ignore_errors=True)

# ---- T2294: the template's own words in Polish ------------------------------
for tid in sorted(SHIPPED):
    en, pl = pt.load_template(tid), pt.localized(pt.load_template(tid), "pl")
    ok("%s: has a category for the gallery filter" % tid, bool(en.get("category")))
    ok("%s: label and description are translated" % tid,
       pl["label"] != en["label"] and pl["description"] != en["description"], pl["label"])
    ok("%s: every requirement label is translated" % tid,
       all(a["label"] != b["label"] for a, b in zip(en["requires"], pl["requires"])),
       [b["label"] for b in pl["requires"]])
    raw_en, raw_pl = json.dumps(en["pageConfig"], sort_keys=True), json.dumps(pl["pageConfig"], sort_keys=True)
    ok("%s: the page texts change and NOTHING else does (same placeholders, same ids)" % tid,
       raw_en != raw_pl
       and sorted(__import__("re").findall(r"\{\{[^}]+\}\}", raw_en)) == sorted(__import__("re").findall(r"\{\{[^}]+\}\}", raw_pl))
       and sorted(__import__("re").findall(r'"(?:id|viewId|type|operator)": "[^"]*"', raw_en))
       == sorted(__import__("re").findall(r'"(?:id|viewId|type|operator)": "[^"]*"', raw_pl)))
    ok("%s: every listed text exists in the page (a stale translation is dead weight)" % tid,
       all(('"%s"' % k) in json.dumps(en["pageConfig"], ensure_ascii=False) for k in en["pl"].get("texts", {})),
       [k for k in en["pl"].get("texts", {}) if ('"%s"' % k) not in json.dumps(en["pageConfig"], ensure_ascii=False)])
    ok("%s: English stays the fallback for an unknown language" % tid, pt.localized(en, "xx") is en)

print("\n%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
