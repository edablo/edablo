#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2562: a proposal says when it changes which roles see a page, tab, section or widget.
Pure: no server, no database.   python3 backend/scripts/test_proposal_visibility.py"""
import copy
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
from backend import proposal_describe as pd, proposal_visibility as pv   # noqa: E402

fails = []


def check(label, cond, detail=""):
    print(("  OK   " if cond else "  FAIL ") + label + (" -- %s" % (detail,) if not cond else ""))
    if not cond:
        fails.append(label)


LABELS = {"owner": "Owner", "role1": "Office", "role2": "Driver"}


class Names:
    def role_labels(self):
        return LABELS

    def __getattr__(self, name):
        return lambda *a: None


def item(kind, before, after, **t):
    op = {"kind": kind, "target": t, "payload": after}
    return pd.render(op, pd.gather(op, Names(), before), Names())


def words(*a, **k):
    i = item(*a, **k)
    return "\n".join([i["text"]] + (i.get("details") or []))


MENU = {"sections": [{"id": "s1", "label": "Work", "subs": [
    {"id": "e1", "label": "Orders", "visibleTo": ["role1"]}, {"id": "e2", "label": "Tools"}]}]}
m = copy.deepcopy(MENU)
m["sections"][0]["subs"][0]["visibleTo"] = []
w = words("sidebar.save", MENU, m)
check("a page opened in the menu is named, with the new role", 'Page "Orders": who sees it: every role (before: Office)' in w
      and "NEW after Publish: Driver" in w and "no changes" not in w, w)
m["sections"][0]["subs"][0].update(visibleTo=[], ownerOnly=True)
w = words("sidebar.save", MENU, m)
check("closing it names no new role", "who sees it: only the owner (before: Office)" in w and "NEW" not in w, w)
m = copy.deepcopy(MENU)
m["sections"][0]["visibleTo"] = ["role1"]
w = words("sidebar.save", MENU, m)
check("a limited section is said once, not per page", w.count("who sees it:") == 1 and 'Menu section "Work"' in w, w)
check("the same menu says nothing", words("sidebar.save", MENU, copy.deepcopy(MENU)) == "Menu: no changes")
check("a renamed entry says nothing about roles", "who sees" not in words("sidebar.save", MENU, {"sections": [
    {"id": "s1", "label": "Work", "subs": [{"id": "e1", "label": "Sales", "visibleTo": ["role1"]},
                                         {"id": "e2", "label": "Tools"}]}]}))

GRID = {"id": "w1", "type": "data", "shared": {"title": "Costs", "tableId": 5, "permissions": {"visibleTo": ["role1"]}},
        "views": []}
STAT = {"id": "w2", "type": "stat", "config": {"title": "Total", "ownerOnly": True}}


def page(*secs, **tab):
    return {"_v": 3, "views": [dict({"id": "v1", "name": "Main", "sections": list(secs)}, **tab)]}


def sec(sid, *ws, **header):
    return {"id": sid, "header": dict({"title": sid}, **header), "body": {"kind": "composer", "layout": list(ws)}}


P = page(sec("A", GRID, visibleTo=["role1"]), sec("B", STAT))
q = copy.deepcopy(P)
q["views"][0]["sections"][1]["body"]["layout"][0]["config"]["ownerOnly"] = False
w = words("page.save", P, q, pageId="x")
check("a widget opened from owner only", 'Widget "Total": who sees it: every role (before: only the owner)' in w
      and "Office, Driver" in w, w)
q = page(sec("A", visibleTo=["role1"]), sec("B", STAT, dict(GRID, shared={"title": "Costs", "tableId": 5})))
w = words("page.save", P, q, pageId="x")
check("a widget moved out of a limited section", 'Widget "Costs": who sees it: every role (before: Office)' in w, w)
w = words("page.save", P, page(sec("A", GRID, visibleTo=["role1"]), sec("B", STAT), roles=["role2"]), pageId="x")
check("a tab limited to one role", 'Tab "Main": who sees it: Driver (before: every role)' in w and "NEW" not in w, w)
w = words("page.create", None, P, pageId="x")
check("a new page names only what is limited", 'Section "A" is only for: Office' in w and 'Section "B"' not in
      "\n".join(x for x in w.split("\n") if "only for" in x), w)
big = page(*[sec("s%d" % i, dict(STAT, id="w%d" % i)) for i in range(80)])
big2 = copy.deepcopy(big)
big2["views"][0]["ownerOnly"] = True
for s in big2["views"][0]["sections"]:
    s["header"]["title"] += "!"
check("a long list of changes does not hide it", "Tab" in (item("page.save", big, big2, pageId="x")["details"] or [""])[0])
check("odd shapes do not break the description", pv.changes("page.save", {"views": "x"}, {"views": [None, {"id": 1}]}, LABELS) == [])

print("\n%d failed" % len(fails) if fails else "\nall passed")
sys.exit(1 if fails else 0)
