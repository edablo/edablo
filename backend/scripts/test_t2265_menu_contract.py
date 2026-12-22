#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2265: a "menu button" in a section header is the dropdown layout of T2057 S3
(header.dropdowns[] + button.dropdown), and the contract says so out loud.

Guarded:
  1. every JSON example in backend/ai_docs/buttons.md (edablo://docs/buttons)
     passes the STRICT contract both as a page section header (page.section.save)
     and as a record-card section header (record_layout.save) -- a document whose
     example the connector refuses teaches the model to be refused;
  2. the example's menu is really a dropdown: a `dropdowns` entry, rows pointing
     at it, each row with its own n8n action;
  3. the shape a model reaches for first ({kind: "menu", menu: [...]}) is still
     refused, and the refusal carries ONE hint naming dropdowns + dropdown and
     the docs resource;
  4. a refusal that has nothing to do with menus carries no hint; a plain button
     list is accepted exactly as before.

Pure: backend modules that need no DB.
Run: python3 backend/scripts/test_t2265_menu_contract.py   (exit 0 = all passed)
"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend import builder_schema as B          # noqa: E402
from backend import ai_docs                       # noqa: E402

FAILS = []


def check(name, cond, detail=''):
    print(('PASS ' if cond else 'FAIL ') + name + (('  -- ' + str(detail)[:300]) if (detail and not cond) else ''))
    if not cond:
        FAILS.append(name)


def page_section(header):
    return {"id": "sec_x", "header": header, "body": {"kind": "composer", "layout": []}}


def record_layout(header):
    return {"_v": 1, "tableId": 900, "layouts": [{"layoutId": "l1", "sections": [
        {"id": "sec_x", "header": header, "body": {"kind": "composer"}}]}]}


# -- 1/2. the docs examples ----------------------------------------------------
rel, _meta, sections = ai_docs._index()["edablo://docs/buttons"]
for lang in ai_docs.LANGS:
    blocks = re.findall(r"```json\n(.*?)```", sections[lang], re.S)
    check("%s: buttons.md has a JSON example" % lang, len(blocks) >= 1)
    for n, blk in enumerate(blocks):
        header = json.loads("{" + blk + "}")["header"]
        header.pop("title", None)   # the title key is the text_block's, spelled per surface
        r = B.validate_strict("section", page_section(header))
        check("%s example %d passes page.section strictly" % (lang, n), r["ok"], r["errors"])
        r = B.validate_strict("record_layout", record_layout(header))
        check("%s example %d passes record_layout strictly" % (lang, n), r["ok"], r["errors"])
        dd = {d["id"] for d in header.get("dropdowns") or []}
        rows = [b for b in header["buttons"] if b.get("dropdown") in dd]
        check("%s example %d: a dropdown with at least two rows" % (lang, n), len(dd) == 1 and len(rows) >= 2)
        check("%s example %d: every row has its own n8n action" % (lang, n),
              all((b.get("action") or {}).get("kind") == "n8n" and b["action"].get("url") for b in rows))
        check("%s example %d: no row carries kind/menu" % (lang, n),
              not any("kind" in b or "menu" in b for b in header["buttons"]))

# -- 3. the invented shape: refused, with the hint ------------------------------
menu = {"buttonId": "btn_gen", "label": "Generate document", "icon": "FilePlus2", "kind": "menu",
        "menu": [{"buttonId": "btn_a", "label": "A", "action": {"kind": "n8n", "url": "https://n8n.example.com/a"}}]}
for kind, value in (("section", page_section({"buttons": [menu]})),
                    ("record_layout", record_layout({"buttons": [menu]}))):
    r = B.validate_strict(kind, value)
    hints = [e for e in r["errors"] if e.startswith("hint:")]
    check("%s: kind/menu is refused" % kind, not r["ok"])
    check("%s: the refusal still names the offending keys" % kind,
          any(e.endswith("kind: not allowed") for e in r["errors"])
          and any(e.endswith("menu: not allowed") for e in r["errors"]), r["errors"])
    check("%s: exactly one hint" % kind, len(hints) == 1, r["errors"])
    check("%s: the hint names dropdowns, dropdown and the docs" % kind,
          bool(hints) and "`dropdowns`" in hints[0] and "dropdown:" in hints[0] and "edablo://docs/buttons" in hints[0], hints)

# -- 4. no hint where it does not belong; plain buttons unchanged --------------
r = B.validate_strict("section", page_section({"buttons": [{"label": "No action"}]}))
check("an unrelated refusal carries no hint", not r["ok"] and not any(e.startswith("hint:") for e in r["errors"]), r["errors"])
plain = {"buttons": [{"buttonId": "b1", "label": "Run", "action": {"kind": "n8n", "url": "https://n8n.example.com/x",
                                                                   "method": "POST", "awaitResult": True},
                      "confirm": {"required": True, "message": "Sure?"}, "roles": ["office"], "ownerOnly": False}]}
r = B.validate_strict("section", page_section(plain))
check("a plain n8n button is accepted as before", r["ok"], r["errors"])

print()
if FAILS:
    print("FAILED %d:" % len(FAILS))
    for f in FAILS:
        print("  - " + f)
    sys.exit(1)
print("T2265 menu contract passed")
