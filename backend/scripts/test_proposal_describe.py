#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_proposal_describe.py -- T2248: a proposal said in plain
# sentences by the server. Pins: every op kind of the contract has a describer (a new
# kind without one fails HERE, not on a review page); an unknown kind is never silent;
# the sentences carry names, never ids; the before/after difference of a page and of a
# record card; live names win, the propose-time snapshot is the fallback.
import os
import re
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from backend import proposal as pr  # noqa: E402
from backend import proposal_describe as pd  # noqa: E402

FAILS = []


def check(name, cond, detail=None):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond or detail is None else "  -> %r" % (detail,)))
    if not cond:
        FAILS.append(name)


class Names:
    """A workspace: two tables, a few fields, one page."""
    T = {"938": "Baza projektów", "940": "Kontrahenci"}
    F = {("938", "11"): ("Status", "single_select"), ("938", "12"): ("Numer seryjny maszyny", "text"),
         ("938", "13"): ("Tabliczka znamionowa", "file"), ("938", "21"): ("Current", "number"),
         ("938", "22"): ("Voltage", "number"), ("938", "23"): ("Main fuse", "text")}
    P = {"x_real": "Realizacja test"}
    O = {("938", "11"): ["W produkcji", "Zrealizowane"]}

    def role_labels(self):   # T2562
        return {"owner": "Owner", "role1": "Office"}

    def table(self, tid):
        return self.T.get(str(tid))

    def field(self, tid, fid):
        hit = self.F.get((str(tid), str(fid).replace("field_", "")))
        return {"name": hit[0], "type": hit[1]} if hit else None

    def options(self, tid, fid):
        return self.O.get((str(tid), str(fid).replace("field_", "")))

    def option_list(self, tid, fid):
        had = self.options(tid, fid)
        return None if had is None else [{"id": i + 1, "value": v} for i, v in enumerate(had)]

    def field_type(self, tid, fid):
        hit = self.F.get((str(tid), str(fid).replace("field_", "")))
        return hit[1] if hit else None

    def page(self, pid):
        return self.P.get(str(pid))


class Gone(Names):
    """The same workspace after everything was deleted: nothing has a name."""
    T, F, P, O = {}, {}, {}, {}


N = Names()
ID_RE = re.compile(r"field_\d+|\btable \d+|\bfield \d+|\btbl\w*\d+|\b938\b|\b940\b|x_real|sec_\w+|w_\w+")


def one(op, before=None, label=None, names=N, read=None):
    facts = pd.gather(op, names, before, label)
    return pd.render(op, facts, read or names)


def fw(fid):
    return {"type": "field", "config": {"fieldId": "field_%s" % fid, "editable": True}}


def card(sections):
    return {"layouts": [{"layoutId": "rl_default", "name": "Default", "sections": sections}], "tableId": 938}


def csec(sid, title, widgets):
    return {"id": sid, "header": {"title": title, "visible": True}, "body": {"kind": "composer", "widgets": widgets}}


print("[1] every op kind has a describer; an unknown kind is never silent (Verify 1)")
missing = [k for k in pr.KINDS if k not in pd.DESCRIBERS]
check("every kind in proposal.KINDS has a describer (%s)" % (missing or "all %d" % len(pr.KINDS)), not missing)
extra = [k for k in pd.DESCRIBERS if k not in pr.KINDS]
check("no describer for a kind the contract does not accept (%s)" % (extra or "none"), not extra)
for kind in pr.KINDS:
    it = pd.render({"kind": kind, "target": {"tableId": 938, "fieldId": "field_11", "pageId": "x_real"}, "payload": {}}, {}, N)
    if not (it.get("text") and it.get("kind") == kind and it.get("icon")):
        check("%s renders on an empty payload" % kind, False, it)
check("every kind renders something on an empty payload", True)
unk = pd.render({"kind": "widget.teleport", "target": {"tableId": 938}}, {}, N)
check('unknown kind -> "<kind> on <target>"', unk["text"] == 'widget.teleport on table "Baza projektów"' and unk["icon"] == "other", unk)
unk2 = pd.render({"kind": "widget.teleport", "target": {}}, {}, N)
check("unknown kind with no target still says the kind", unk2["text"] == "widget.teleport on this workspace", unk2)
check("a non-dict op does not raise", pd.render(None, None, N)["text"].startswith("(no kind)"))

print("[2] structure")
it = one({"kind": "field.create", "target": {"tableId": 938},
          "payload": {"name": "Tabliczka - status", "type": "single_select",
                      "select_options": [{"value": "A"}, {"value": "B"}, {"value": "C"}]}})
check("field.create (single select: A, B, C)",
      it["text"] == 'Table "Baza projektów" → new field "Tabliczka - status" (single select: A, B, C)', it["text"])
it = one({"kind": "field.create", "target": {"tableId": 938}, "payload": {"name": "Klient", "type": "link_row", "link_row_table_id": 940}})
check("field.create link names the other table",
      it["text"] == 'Table "Baza projektów" → new field "Klient" (link to "Kontrahenci")', it["text"])
it = one({"kind": "field.update", "target": {"tableId": 938, "fieldId": "field_11"},
          "payload": {"name": "Stan", "select_options": [{"value": "W produkcji"}, {"value": "Wstrzymane"}]}})
check("field.update: rename + options added / removed, under the OLD name",
      it["text"] == 'Table "Baza projektów" → field "Status": renamed to "Stan"; adds option "Wstrzymane"; removes option "Zrealizowane"', it["text"])
it = one({"kind": "field.type_change", "target": {"tableId": 938, "fieldId": 12}, "payload": {"type": "long_text"}})
check("field.type_change says from and to, and is high risk",
      "changes TYPE from text to long text" in it["text"] and it.get("highRisk") is True, it)
it = one({"kind": "field.delete", "target": {"tableId": 938, "fieldId": 12}})
check("field.delete", it["text"] == 'Table "Baza projektów" → DELETES field "Numer seryjny maszyny" with every value in it', it["text"])
it = one({"kind": "table.delete", "target": {"tableId": 940}})
check("table.delete", it["text"] == 'DELETES table "Kontrahenci" with all its fields and records', it["text"])
it = one({"kind": "field_meta.save", "target": {"tableId": 938, "fieldId": 12}, "payload": {"location": True, "unique": None}})
check("field_meta.save", it["text"] == 'Table "Baza projektów" → field "Numer seryjny maszyny": settings location, unique off', it["text"])
it = one({"kind": "table.create", "target": {"new": True}, "payload": {"name": "Zgłoszenia"}})
check("table.create", it["text"] == 'New table "Zgłoszenia"', it["text"])
check("table.create says that only the owner sees it, and where to open it (T2561)",
      "Only the owner" in it["details"][0] and "Who can see this table" in it["details"][0], it)

print("[3] a record card: what changes INSIDE it (the measured case, prp_1c7f563ddbea)")
BEFORE = card([csec("sec_det", "Szczegóły", {"w1": fw(11), "w2": fw(12), "w3": fw(13)})])
AFTER = card([csec("sec_det", "Szczegóły", {"w1": fw(11)}),
              csec("sec_tab", "Tabliczka znamionowa", {"w4": fw(21), "w5": fw(22), "w6": fw(23)})])
op = {"kind": "record_layout.save", "target": {"tableId": 938}, "payload": AFTER}
it = one(op, BEFORE)
check("two changes -> a count and one line each", it["text"] == 'Record card of "Baza projektów" → 2 changes', it["text"])
check("removed fields are named",
      'section "Szczegóły": removes fields "Numer seryjny maszyny", "Tabliczka znamionowa"' in it["details"], it["details"])
check("the new section is named with its fields",
      'new section "Tabliczka znamionowa" with fields "Current", "Voltage", "Main fuse"' in it["details"], it["details"])
check("marks: added / changed ids for the preview",
      it["marks"]["added"] == ["sec_tab"] and "sec_det" in it["marks"]["changed"] and set(it["marks"]["removed"]) == {"w2", "w3"}, it["marks"])
part = dict(op, target={"tableId": 938, "partial": {"kind": "record_layout.section.save", "id": "sec_tab"}})
it = one(part, BEFORE)
check("a one-section op says ONLY that section, in one sentence",
      it["text"] == 'Record card of "Baza projektów" → new section "Tabliczka znamionowa" with fields "Current", "Voltage", "Main fuse"', it)
rem = {"kind": "record_layout.save", "payload": BEFORE,
       "target": {"tableId": 938, "partial": {"kind": "record_layout.section.save", "id": "sec_tab", "remove": True}}}
it = one(rem, AFTER)
check("removing a section names what goes with it",
      it["text"] == 'Record card of "Baza projektów" → removes section "Tabliczka znamionowa" (with fields "Current", "Voltage", "Main fuse")', it["text"])
it = one(op, AFTER)
check("the same config again -> said as no visible change", "no visible change" in it["text"], it["text"])
it = pd.render(op, {}, N)
check("no stored facts (a proposal older than T2248) -> the old sentence, still with the name",
      it["text"] == 'Record card of "Baza projektów" is rewritten', it["text"])

print("[4] a page")


def page(views):
    return {"pageId": "x_real", "views": views}


def psec(sid, title, layout):
    return {"id": sid, "header": {"title": title}, "body": {"kind": "composer", "layout": layout}}


W_TBL = {"id": "w_tbl", "type": "data", "config": {}, "shared": {"tableId": "938"}, "views": [{"viewId": "v", "name": "Lista", "type": "table"}]}
W_CAL = {"id": "w_cal", "type": "data", "config": {"title": "Terminy"}, "shared": {"tableId": "938"}, "views": [{"viewId": "c", "name": "Cal", "type": "calendar"}]}
P_BEFORE = page([{"id": "v1", "label": "Realizacja test", "sections": [psec("sec_a", "Lista", [W_TBL])]}])
P_AFTER = page([{"id": "v1", "label": "Realizacja test", "sections": [psec("sec_a", "Lista", [W_TBL, W_CAL])]}])
it = one({"kind": "page.save", "target": {"pageId": "x_real"}, "payload": P_AFTER}, P_BEFORE)
check("page.save: a widget added to a section, with its table",
      it["text"] == 'Page "Realizacja test" → section "Lista": adds calendar "Terminy" of "Baza projektów"', it["text"])
check("page item carries pageId and marks", it.get("pageId") == "x_real" and it["marks"]["added"] == ["w_cal"], it)
it = one({"kind": "page.create", "target": {"pageId": "x_new"}, "payload": dict(P_AFTER, pageId="x_new")}, None, names=N)
check("page.create without a title or menu entry: 'New unlisted page', widget count, sections as details",
      it["text"] == 'New unlisted page — 2 widgets' and len(it["details"]) == 1 and it["details"][0].startswith('new section "Lista" with table'), it)
check("...and the view label ('Realizacja test' here) is never used as the page's name (T2260)", "Realizacja" not in it["text"], it["text"])
it = one({"kind": "page.create", "target": {"pageId": "x_new"}, "payload": dict(P_AFTER, pageId="x_new", title="Nowa")}, None, names=N)
check("page.create with a title in the payload: named by it", it["text"].startswith('New page "Nowa" — '), it["text"])

print("[4b] unlisted page (T2260)")
class Unlisted(Names):
    def page(self, pid):
        return "" if str(pid) == "x_hid" else Names.page(self, pid)
it = one({"kind": "page.save", "target": {"pageId": "x_hid"}, "payload": P_AFTER}, P_BEFORE, names=Unlisted())
check("page.save on a page with no menu entry: 'An unlisted page', never its view label",
      it["text"].startswith("An unlisted page → ") and "Realizacja" not in it["text"] and it.get("pageTitle") is None, it)
it = one({"kind": "page.delete", "target": {"pageId": "x_hid"}}, names=Unlisted())
check("page.delete of an unlisted page", it["text"].startswith("DELETES an unlisted page"), it["text"])
facts = pd.gather_all({"ops": [{"kind": "page.save", "target": {"pageId": "x_hid"}, "payload": P_AFTER},
                               {"kind": "sidebar.save", "target": {"menu": True},
                                "payload": {"sections": [{"id": "s1", "label": "Main", "subs": [{"id": "x_hid", "label": "Ukryta"}]}]}}]},
                      Unlisted(), befores={0: P_BEFORE})
it = pd.render({"kind": "page.save", "target": {"pageId": "x_hid"}, "payload": P_AFTER}, facts[0], Unlisted())
check("a page the SAME proposal puts in the menu is named by that entry", it["text"].startswith('Page "Ukryta" → ') and it.get("pageTitle") == "Ukryta", it)
it = pd.render({"kind": "page.save", "target": {"pageId": "x_hid"}, "payload": P_AFTER},
               {"names": {"p:x_hid": "View 1"}}, Unlisted())
check("an old snapshot holding the view label loses to the live 'unlisted'", it["text"].startswith("An unlisted page"), it["text"])
it = one({"kind": "page.save", "target": {"pageId": "x_real"}, "payload": P_AFTER}, P_BEFORE)
check("a listed page item carries pageTitle", it.get("pageTitle") == "Realizacja test", it)
it = one({"kind": "page.delete", "target": {"pageId": "x_real"}})
check("page.delete names the page", it["text"].startswith('DELETES page "Realizacja test"') and it.get("highRisk"), it["text"])
MENU_B = {"sections": [{"id": "s1", "label": "Main", "subs": [{"id": "x_real", "label": "Realizacja test"}]}]}
MENU_A = {"sections": [{"id": "s1", "label": "Main", "subs": [{"id": "x_real", "label": "Realizacja"}, {"id": "x_new", "label": "Nowa"}]}]}
it = one({"kind": "sidebar.save", "target": {"menu": True}, "payload": MENU_A}, MENU_B)
check("sidebar.save: the menu change in words",
      it["text"] == 'Menu: entry "Realizacja test" renamed to "Realizacja"; entry "Nowa" added in section "Main"', it["text"])

print("[5] records")
it = one({"kind": "row.update", "target": {"tableId": 938, "rowId": 21, "before": {"Status": "W produkcji"}},
          "payload": {"Status": "Zrealizowane"}}, label="B02")
check("row.update: record by its name, was -> will",
      it["text"] == '"Baza projektów" → record "B02" → "Status": "W produkcji" → "Zrealizowane"', it["text"])
it = one({"kind": "row.update", "target": {"tableId": 938, "rowId": 21}, "payload": {"field_11": {"value": "Zrealizowane"}}})
check("row.update keyed by field id: the field is named, no label -> 'one record', never the row number",
      it["text"] == '"Baza projektów" → one record → "Status": "Zrealizowane"', it["text"])
it = one({"kind": "row.create", "target": {"tableId": 938}, "payload": {"Nazwa": "B03", "Aktywny": True, "Uwagi": None, "Tagi": ["a", "b"]}})
check("row.create with more than three values lists them",
      it["text"] == '"Baza projektów" → new record with 4 values'
      and it["details"] == ['"Nazwa": "B03"', '"Aktywny": yes', '"Uwagi": (empty)', '"Tagi": "a", "b"'], it)

print("[6] names: never an id; live first, snapshot second")
ALL = [
    {"kind": "field.create", "target": {"tableId": 938}, "payload": {"name": "X", "type": "text"}},
    {"kind": "field.update", "target": {"tableId": 938, "fieldId": "field_11"}, "payload": {"description": "d"}},
    {"kind": "field.delete", "target": {"tableId": 938, "fieldId": "field_12"}},
    {"kind": "record_layout.save", "target": {"tableId": 938}, "payload": AFTER},
    {"kind": "page.save", "target": {"pageId": "x_real"}, "payload": P_AFTER},
    {"kind": "row.update", "target": {"tableId": 938, "rowId": 21}, "payload": {"field_11": "Z"}},
    {"kind": "table.delete", "target": {"tableId": 940}},
]
BEF = {3: BEFORE, 4: P_BEFORE}
facts = pd.gather_all({"ops": ALL}, N, BEF, {})
items = pd.describe({"ops": ALL}, facts, N)
text = "\n".join(pd.lines(items))
check("no raw id in any sentence while the names resolve", not ID_RE.search(text), ID_RE.findall(text))
gone = "\n".join(pd.lines(pd.describe({"ops": ALL}, facts, Gone())))
check("everything deleted since: the SAME sentences from the snapshot", gone == text, gone)
bare = "\n".join(pd.lines(pd.describe({"ops": ALL}, None, Gone())))
check("no names anywhere (no facts, nothing live): plain phrases, still no id",
      not ID_RE.search(bare) and pd.GONE_TABLE in bare and pd.GONE_FIELD in bare, bare)


class Renamed(Names):
    T = dict(Names.T, **{"938": "Projekty"})


check("a table renamed since the proposal reads with its CURRENT name",
      'Table "Projekty"' in pd.describe({"ops": ALL[:1]}, facts[:1], Renamed())[0]["text"])
pub = pd.public(pd.describe({"ops": ALL}, facts, N))
check("public(): only the keys a client may read (no facts, no change structure)",
      all(set(it) <= set(pd._PUBLIC_KEYS) for it in pub) and "change" not in str(pub[3].keys()))
many = card([csec("s%d" % i, "Sekcja %d" % i, {"w%d" % i: fw(11)}) for i in range(20)])
it = one({"kind": "record_layout.save", "target": {"tableId": 938}, "payload": many}, card([]))
check("a long list is cut and SAYS so", len(it["details"]) == pd.MAX_DETAILS + 1 and it["details"][-1] == "… and 8 more", it["details"][-1])

print()
if FAILS:
    print("%d FAILED" % len(FAILS))
    sys.exit(1)
print("proposal describe OK")
