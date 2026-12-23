#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_interface_diff.py -- T2165: the Publish dialog says WHAT
changed, not only WHICH file.

The file-level summary ("Pages: A, B") cannot tell a moved widget from a rewritten
filter, so the designer published blind. interface_diff names the change per
widget / section / navigation entry and, for a per-table file, the pages showing
that table. This guards the three properties the dialog relies on:

  * every kind of edit gets its own line (added / removed / changed / moved);
  * a file that differs ONLY in the save counter is reported as such -- opening
    the Designer bumps `_rev`, and a dialog listing that as a change would teach
    the designer to ignore the list;
  * a change the module cannot name is still REPORTED ("Other settings changed"),
    never dropped -- silence would read as "nothing else changed".

Pure python, no server: PANEL_DATA_DIR points at a tmpdir and the tenant tree is
built by hand.
    python3 backend/scripts/test_interface_diff.py
"""
import copy
import json
import os
import shutil
import sys
import tempfile

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from backend.scripts.skip_policy import skip_import  # noqa: E402

_DIR = tempfile.mkdtemp(prefix="ifdiff_")
os.environ["PANEL_DATA_DIR"] = _DIR

try:
    from backend import gone_tables
    from backend import interface_diff as D
    from backend import interface_versions as IV
    from backend.tenant_paths import interface_dir, NS_DRAFT, NS_LIVE
except Exception as e:   # noqa: BLE001 -- a missing dependency is a skip, not a failure
    skip_import("test_interface_diff", e)

TENANT = "t2165"
gone_tables._files = lambda _t: {}   # T2550: no database here; deleted tables have test_gone_tables.py
passed = failed = 0


def ok(label, cond, extra=''):
    global passed, failed
    passed += bool(cond)
    failed += (not cond)
    print(("PASS" if cond else "FAIL") + "  " + label + (("  => " + str(extra)) if (extra and not cond) else ""))


def write(ns, sub, name, obj):
    path = os.path.join(interface_dir(TENANT, sub, ns), name)
    os.makedirs(os.path.dirname(path), exist_ok=True)      # T2466: a read makes no folder
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f)


def widget(wid, title, x=0, table="938", flt=None):
    return {"id": wid, "type": "data", "x": x, "y": 0, "w": 12, "h": 8,
            "config": {"title": title},
            "shared": {"tableId": table, "developerFilter": flt or {"conditions": []}},
            "views": [{"viewId": wid + "_v", "type": "table", "sort": []}]}


def page(pid, widgets, sec_title="Main", rev=None):
    doc = {"pageId": pid, "_v": 3, "_gridRes": 2,
           "views": [{"id": "view_main", "label": "Main", "sections": [
               {"id": "sec_a", "header": {"title": sec_title, "buttons": []},
                "body": {"kind": "composer", "layout": widgets}}]}]}
    if rev is not None:
        doc["_rev"] = rev
    return doc


def layout(widgets):
    return {"layouts": [{"layoutId": "rl_default", "name": "Default", "sections": [
        {"id": "sec_root", "header": {"title": ""},
         "body": {"kind": "composer",
                  "grid": [{"i": w, "x": 0, "y": i, "w": 6, "h": 1} for i, w in enumerate(widgets)],
                  "widgets": {w: {"type": "field", "config": {"lastKnownTitle": w}} for w in widgets}}}]}]}


def nav(entries, extra=None):
    doc = {"sections": [{"id": "sec1", "label": "Sales",
                         "subs": [{"id": i, "label": l} for i, l in entries]}]}
    doc.update(extra or {})
    return doc


# ---------------------------------------------------------------- one document
base = page("p1", [widget("w1", "Orders"), widget("w2", "Clients", x=12)])

same = copy.deepcopy(base); same["_rev"] = 7
ok("a save-counter-only difference is named as such, not as a change",
   D.describe_doc(dict(base, _rev=3), same) == ["Saved again, no content change"],
   D.describe_doc(dict(base, _rev=3), same))

added = page("p1", [widget("w1", "Orders"), widget("w2", "Clients", x=12), widget("w3", "Stock")])
ok("an added widget is named with its title and view type",
   D.describe_doc(base, added) == ['Added widget: "Stock" (table)'], D.describe_doc(base, added))
ok("a removed widget is named (the same pair, reversed)",
   D.describe_doc(added, base) == ['Removed widget: "Stock" (table)'], D.describe_doc(added, base))

moved = page("p1", [widget("w1", "Orders", x=6), widget("w2", "Clients", x=12)])
ok("a pure move is 'Moved or resized', not a settings change",
   D.describe_doc(base, moved) == ['Moved or resized: "Orders" (table)'], D.describe_doc(base, moved))

flt = page("p1", [widget("w1", "Orders", x=6, flt={"conditions": [{"field": "f1", "value": "A"}]}),
                  widget("w2", "Clients", x=12)])
ok("a filter edit plus a move reads 'filter, position' on ONE line",
   D.describe_doc(base, flt) == ['Changed widget "Orders" (table): filter, position'],
   D.describe_doc(base, flt))

ren = page("p1", [widget("w1", "Orders"), widget("w2", "Clients", x=12)], sec_title="Overview")
ok("a section rename is a rename, with no second 'changed' line for the same edit",
   D.describe_doc(base, ren) == ['Renamed section: "Main" to "Overview"'], D.describe_doc(base, ren))

odd = copy.deepcopy(base); odd["kiosk"] = {"on": True}
ok("a change the module cannot name is still reported, by key",
   D.describe_doc(base, odd) == ["Other settings changed: kiosk"], D.describe_doc(base, odd))

many = page("p1", [widget("w%d" % i, "W%d" % i) for i in range(30)])
got = D.describe_doc(page("p1", []), many)
ok("a long list is capped and says how much it hides",
   len(got) == D._MAX_LINES + 1 and got[-1] == "+%d more changes" % (30 - D._MAX_LINES), got[-2:])

# The record-layout shape: positions live in `grid`, widgets in a map.
ok("record layout: an added field widget is found in the widgets MAP",
   D.describe_doc(layout(["a"]), layout(["a", "b"])) == ['Added widget: "b" (field)'],
   D.describe_doc(layout(["a"]), layout(["a", "b"])))
ok("record layout: a reorder in `grid` alone is a move",
   D.describe_doc(layout(["a", "b"]), layout(["b", "a"])) == ['Moved or resized: "a" (field), "b" (field)'],
   D.describe_doc(layout(["a", "b"]), layout(["b", "a"])))

# ---------------------------------------------------------------- navigation
n0 = nav([("p1", "Orders"), ("p2", "Clients")])
ok("nav: rename", D.describe_nav(n0, nav([("p1", "Orders"), ("p2", "Customers")]))
   == ['Renamed entry: "Clients" to "Customers"'])
ok("nav: add + remove",
   D.describe_nav(n0, nav([("p1", "Orders"), ("p3", "Stock")]))
   == ['Removed entry: "Clients"', 'Added entry: "Stock"'],
   D.describe_nav(n0, nav([("p1", "Orders"), ("p3", "Stock")])))
ok("nav: reorder only", D.describe_nav(n0, nav([("p2", "Clients"), ("p1", "Orders")])) == ["Reordered entries"],
   D.describe_nav(n0, nav([("p2", "Clients"), ("p1", "Orders")])))
ok("nav: a global setting is reported by key",
   D.describe_nav(n0, nav([("p1", "Orders"), ("p2", "Clients")], {"accentColor": "#123456"}))
   == ["Appearance or role settings changed: accentColor"])
ok("nav: counter-only", D.describe_nav(dict(n0, _rev=1), dict(n0, _rev=2)) == ["Saved again, no content change"])

# ---------------------------------------------------------------- the tenant tree
for ns in (NS_LIVE, NS_DRAFT):
    write(ns, "page_configs", "p1.json", base)
    write(ns, "page_configs", "p2.json", page("p2", [widget("w9", "Other", table="1000")]))
    write(ns, "sidebar_config", "full_config.json", n0)
    write(ns, "record_layouts", "938.json", layout(["a"]))

ok("CONTROL: identical trees yield no items", IV.detail_draft_vs_live(TENANT) == [],
   IV.detail_draft_vs_live(TENANT))

write(NS_DRAFT, "page_configs", "p1.json", added)
write(NS_DRAFT, "page_configs", "p3.json", page("p3", [widget("w5", "New", table="938")]))
write(NS_DRAFT, "sidebar_config", "full_config.json", nav([("p1", "Orders"), ("p2", "Clients"), ("p3", "Stock")]))
write(NS_DRAFT, "record_layouts", "938.json", layout(["a", "b"]))
os.remove(os.path.join(interface_dir(TENANT, "page_configs", NS_DRAFT), "p2.json"))

items = IV.detail_draft_vs_live(TENANT)
kinds = [(i["kind"], i["id"], i["status"]) for i in items]
ok("cross-page items come first, then navigation, then pages by name",
   kinds == [("layout", "938", "changed"), ("nav", "sidebar", "changed"),
             ("page", "p2", "removed"), ("page", "p1", "changed"), ("page", "p3", "added")], kinds)
lay = items[0]
ok("the record layout lists the pages showing its table, named from the DRAFT sidebar",
   lay["used_on"] == ["Orders", "Stock"] and lay["lines"] == ['Added widget: "b" (field)'], lay)
ok("a new page says how much it brings",
   items[-1]["label"] == "Stock" and items[-1]["lines"] == ["New page with 1 widget"], items[-1])
ok("a removed page keeps the name it had while it was live",
   items[2]["label"] == "Clients", items[2])
ok("table ids of the detail list reach table_names_for in the shape it reads",
   IV.table_ids_in_details(items) == {"layouts": ["938"], "forms": [], "cards": []})

# ---------------------------------------------------------------- version history
first = IV.record_publish_version(TENANT, title="v1")           # freezes the ORIGINAL live
for sub in ("page_configs", "sidebar_config", "record_layouts"):
    shutil.rmtree(interface_dir(TENANT, sub, NS_LIVE))
    # interface_dir() re-creates the directory it names, hence dirs_exist_ok.
    shutil.copytree(interface_dir(TENANT, sub, NS_DRAFT), interface_dir(TENANT, sub, NS_LIVE),
                    dirs_exist_ok=True)
second = IV.record_publish_version(TENANT, title="v2")          # freezes the promoted draft

hist = IV.detail_version_changes(TENANT, second["version_id"])
ok("a published version describes itself against the one before it -- the same list",
   [(i["kind"], i["id"], i["status"]) for i in (hist or [])] == kinds, hist)
ok("the oldest retained version has nothing to compare with: [] (not None)",
   IV.detail_version_changes(TENANT, first["version_id"]) == [])
ok("an unknown version id is None, so the endpoint can answer 404",
   IV.detail_version_changes(TENANT, "nope") is None)
ok("CONTROL: after the promotion the draft matches live again",
   IV.detail_draft_vs_live(TENANT) == [], IV.detail_draft_vs_live(TENANT))

# ---------------------------------------------------------------- T2494 a logo is a change too
def logo(name, data=None):
    path = os.path.join(interface_dir(TENANT, "sidebar_config", NS_DRAFT), name)
    if data is None:
        os.remove(path)
    else:
        with open(path, "wb") as f:
            f.write(data)
    return (IV.diff_draft_vs_live(TENANT)["sidebar"],
            [(i["kind"], i["lines"]) for i in IV.detail_draft_vs_live(TENANT)])


got = logo("logo.svg", b"<svg/>")
ok("a new logo alone can be published, and the dialog says so", got == (True, [("nav", ["Logo added"])]), got)
got = logo("logo_dark.png", b"png")
ok("the dark logo has its own line", got == (True, [("nav", ["Logo added", "Dark logo added"])]), got)
shutil.copytree(interface_dir(TENANT, "sidebar_config", NS_DRAFT),
                interface_dir(TENANT, "sidebar_config", NS_LIVE), dirs_exist_ok=True)
third = IV.record_publish_version(TENANT, title="v3")
hist = IV.detail_version_changes(TENANT, third["version_id"])
ok("the version history names the logo", [i["lines"] for i in hist] == [["Logo added", "Dark logo added"]], hist)
got = logo("logo.svg", b"<svg></svg>")
ok("a replaced logo is a change", got == (True, [("nav", ["Logo changed"])]), got)
logo("logo.svg", b"<svg/>")
got = logo("logo_dark.png")
ok("a removed logo is a change", got == (True, [("nav", ["Dark logo removed"])]), got)
got = logo("logo_dark.png", b"png")
ok("CONTROL: the same logos again leave nothing to publish", got == (False, []), got)

# ---------------------------------------------------------------- T2179 sourceless widgets
src_dir = tempfile.mkdtemp(prefix="ifsrc_", dir=_DIR)
nosrc = widget("w9", "Empty", table="")
stat_new = {"id": "w8", "type": "stat", "x": 0, "y": 0, "w": 6, "h": 8, "config": {"stat": {"tableId": None}}}
text_w = {"id": "w7", "type": "text", "x": 0, "y": 0, "w": 6, "h": 4, "config": {"title": "Hello"}}
for name, doc in (("pa.json", page("pa", [widget("w1", "Orders"), nosrc, stat_new, text_w])),
                  ("pb.json", page("pb", [widget("w2", "Clients")]))):
    with open(os.path.join(src_dir, name), "w", encoding="utf-8") as f:
        json.dump(doc, f)
srcl = D.sourceless_widgets(src_dir, lambda stem: {"pa": "Dashboard", "pb": "Clients"}[stem])
ok("a widget with no table is listed under its page; a text widget never is",
   srcl == [{"id": "pa", "label": "Dashboard", "widgets": ['"Empty" (table)', "untitled stat"]}], srcl)
ok("a page whose widgets all have a source is not listed",
   all(p["id"] != "pb" for p in srcl), srcl)
ok("CONTROL: an empty directory lists nothing",
   D.sourceless_widgets(tempfile.mkdtemp(dir=_DIR), lambda s: s) == [])

print("\n%d passed, %d failed" % (passed, failed))
shutil.rmtree(_DIR, ignore_errors=True)
sys.exit(1 if failed else 0)
