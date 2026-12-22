# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_row_history.py -- T1980.
#
# The record "Revision history" merges panel.audit_log with Baserow's
# database_rowhistory. Shapes below are the ones measured on northwind 2026-10-22
# (table 865, row 108): a single-select by option id, a link_row id list with
# labels in fields_metadata.linked_rows, an n8n file replace, and a panel Date
# write that sits in BOTH sources less than a second apart.
#
# Run: python3 backend/scripts/test_row_history.py   (from the repo root)
import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from backend import row_history as RH                      # noqa: E402
from backend.router_audit import _redact_changes           # noqa: E402

FAILS = []


def check(name, got, want):
    if got == want:
        print("  ok   %s" % name)
    else:
        print("  FAIL %s -- got %r, want %r" % (name, got, want))
        FAILS.append(name)


T0 = datetime(2026, 10, 22, 6, 1, 5, tzinfo=timezone.utc)


def at(sec):
    return T0 + timedelta(seconds=sec)


SELECT_ROW = (938997, at(266), "Kowalski Jan", "update_rows",
              {"field_8818": None}, {"field_8818": 3844},
              {"field_8818": {"id": 8818, "type": "single_select",
                              "select_options": {"3844": {"id": 3844, "value": "Sent"}}}})
LINK_ROW = (938851, at(34), "Kowalski Jan", "update_rows",
            {"field_8832": [12]}, {"field_8832": [12, 59]},
            {"field_8832": {"id": 8832, "type": "link_row",
                            "linked_rows": {"59": {"value": "225 | Adaptive cutting speed"},
                                            "12": {"value": "101 | Frame"}}}})
FILE_ROW = (938856, at(42), "n8n automation", "update_rows",
            {"field_8819": [{"name": "abc.pdf", "visible_name": "Offer_20261021.pdf"}]},
            {"field_8819": [{"name": "def.pdf", "visible_name": "Offer_20261022.pdf"}]},
            {"field_8819": {"id": 8819, "type": "file"}})
DATE_ROW = (938842, at(0), "Kowalski Jan", "update_rows",
            {"field_8822": "2026-10-21"}, {"field_8822": "2026-10-22"},
            {"field_8822": {"id": 8822, "type": "date"}})
CREATE_ROW = (900000, at(-30000), "Kowalski Jan", "create_rows",
              {"field_8822": None}, {"field_8822": "2026-10-21"}, {})

print("T1980 -- rowhistory entries in the audit shape")
sel = RH.entry_from_row(SELECT_ROW)
check("single select id -> option label", sel["changes"]["field_8818"],
      {"old": None, "new": {"id": 3844, "value": "Sent"}})
check("entry id cannot collide with an audit id", sel["id"], "h938997")
check("source marks the second source", sel["source"], "baserow")

link = RH.entry_from_row(LINK_ROW)["changes"]["field_8832"]
check("link: added names the row that moved", link["added"], ["225 | Adaptive cutting speed"])
check("link: nothing removed", link["removed"], [])
check("link: new list labelled", [i["value"] for i in link["new"]],
      ["101 | Frame", "225 | Adaptive cutting speed"])
unl = RH.normalize_change(LINK_ROW[6]["field_8832"], [12, 59], [59])
check("unlink: removed names the row", unl["removed"], ["101 | Frame"])
check("unknown linked row falls back to #id", RH.normalize_change(
    {"type": "link_row", "linked_rows": {}}, [], [7])["added"], ["#7"])

f = RH.entry_from_row(FILE_ROW)
check("n8n is marked automation", f["automation"], True)
check("a person is not", sel["automation"], False)
check("file objects pass through for the formatter",
      f["changes"]["field_8819"]["new"][0]["visible_name"], "Offer_20261022.pdf")

c = RH.entry_from_row(CREATE_ROW)
check("create_rows -> create, no field dump", (c["action"], c["changes"]), ("create", {}))

print("T1980 -- merge with panel.audit_log")
audit_date = {"id": 83753, "ts": at(0.7), "actor": "jan.kowalski@example.com",
              "action": "update", "changes": {"field_8822": {"old": "2026-10-21", "new": "2026-10-22"}},
              "source": "panel"}
audit_create = {"id": 83700, "ts": at(-29999.5), "actor": "jan.kowalski@example.com",
                "action": "create", "changes": {"row": {}}, "source": "panel"}
hist = [RH.entry_from_row(r) for r in (SELECT_ROW, FILE_ROW, LINK_ROW, DATE_ROW, CREATE_ROW)]
m = RH.merge([audit_date, audit_create], hist)
ids = [e["id"] for e in m]
check("panel Date write shown ONCE (audit wins)", ("h938842" in ids, 83753 in ids), (False, True))
check("panel create shown once", ("h900000" in ids, 83700 in ids), (False, True))
check("link / file / select survive", all(i in ids for i in ("h938851", "h938856", "h938997")), True)
check("newest first", ids[0], "h938997")
check("total = 2 audit + 3 rowhistory-only", len(m), 5)

# Same request changed Date AND a link: the audit entry only knows the Date.
both = (938843, at(0.2), "Kowalski Jan", "update_rows",
        {"field_8822": "2026-10-21", "field_8832": []},
        {"field_8822": "2026-10-22", "field_8832": [59]},
        {"field_8832": LINK_ROW[6]["field_8832"]})
m2 = RH.merge([audit_date], [RH.entry_from_row(both)])
kept = [e for e in m2 if e["id"] == "h938843"]
check("field the audit entry lacks is kept, the covered one dropped",
      sorted(kept[0]["changes"]) if kept else None, ["field_8832"])

far = dict(audit_date, ts=at(60))
check("outside the window nothing is deduplicated",
      len(RH.merge([far], [RH.entry_from_row(DATE_ROW)])), 2)

legacy = dict(audit_date, changes={"Date": {"old": "a", "new": "b"}})
check("legacy title-keyed audit entry still dedups via current titles",
      len(RH.merge([legacy], [RH.entry_from_row(DATE_ROW)], {"Date": "field_8822"})), 1)

print("T1980 -- permissions")
red = _redact_changes(RH.entry_from_row(LINK_ROW)["changes"], {"field_8832"}, set())
check("hidden link field: value, added and removed all gone", red["field_8832"], {"redacted": True})
kept = RH.only_known_fields([RH.entry_from_row(both)], {"field_8822": "Date"})
check("a field missing from the live schema never leaves",
      sorted(kept[0]["changes"]), ["field_8822"])
check("an update with only unknown fields is dropped whole",
      RH.only_known_fields([RH.entry_from_row(LINK_ROW)], {"field_8822": "Date"}), [])

print("%s -- %d failed" % ("FAIL" if FAILS else "PASS", len(FAILS)))
sys.exit(1 if FAILS else 0)
